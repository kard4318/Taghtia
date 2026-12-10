"""Ingénierie des variables explicatives par tuile.

Toutes les fonctions prennent la grille (GeoDataFrame EPSG:32632 avec ``tile_id``,
``cx``, ``cy``, ``lon``, ``lat``) et renvoient un DataFrame indexé par ``tile_id``.

Rasters lus **à distance** (COG, lecture de la seule fenêtre de la zone pilote) :

* MNT Copernicus GLO-30 (bucket public ``copernicus-dem-30m``) ;
* ESA WorldCover 2021 10 m (bucket public ``esa-worldcover``) ;
* WorldPop 2020 100 m (data.worldpop.org).

Les rasters découpés sont mis en cache dans ``data/interim/rasters/``.
VIIRS (lumières nocturnes) nécessite un compte EOG/NASA : ``night_lights`` reste à brancher.
"""
from __future__ import annotations

import math
from pathlib import Path

import numpy as np
import pandas as pd

from .config import CRS_PROJ, PATHS

RASTER_CACHE = PATHS.interim / "rasters"

WORLDCOVER_CLASSES = {10: "arbres", 20: "arbustes", 30: "prairie", 40: "cultures", 50: "bati",
                      60: "sol_nu", 70: "neige", 80: "eau", 90: "zone_humide", 95: "mangrove", 100: "mousse"}


# --------------------------------------------------------------------------
# Rasters : téléchargement par fenêtre + reprojection sur une grille 32632
# --------------------------------------------------------------------------
def _cop_dem_urls(lon0, lat0, lon1, lat1):
    urls = []
    for la in range(math.floor(lat0), math.floor(lat1) + 1):
        for lo in range(math.floor(lon0), math.floor(lon1) + 1):
            ns, ew = ("N" if la >= 0 else "S"), ("E" if lo >= 0 else "W")
            name = f"Copernicus_DSM_COG_10_{ns}{abs(la):02d}_00_{ew}{abs(lo):03d}_00_DEM"
            urls.append(f"/vsicurl/https://copernicus-dem-30m.s3.amazonaws.com/{name}/{name}.tif")
    return urls


def _worldcover_urls(lon0, lat0, lon1, lat1):
    urls = []
    for la in range(math.floor(lat0 / 3) * 3, math.floor(lat1 / 3) * 3 + 1, 3):
        for lo in range(math.floor(lon0 / 3) * 3, math.floor(lon1 / 3) * 3 + 1, 3):
            ns, ew = ("N" if la >= 0 else "S"), ("E" if lo >= 0 else "W")
            urls.append("/vsicurl/https://esa-worldcover.s3.eu-central-1.amazonaws.com/v200/2021/map/"
                        f"ESA_WorldCover_10m_2021_v200_{ns}{abs(la):02d}{ew}{abs(lo):03d}_Map.tif")
    return urls


# WorldPop 2020 « constrained » 100 m (5,8 Mo, téléchargé dans data/external/worldpop/)
WORLDPOP_100M = str(PATHS.external / "worldpop" / "tun_ppp_2020_constrained.tif")


def fetch_raster(name: str, urls: list[str], boundary, res_m: float, resampling: str = "bilinear",
                 nodata: float | None = None, dtype: str = "float32") -> Path:
    """Mosaïque + reprojection en EPSG:32632 (résolution ``res_m``) des ``urls`` sur l'emprise
    de ``boundary`` ; résultat mis en cache (``data/interim/rasters/<name>.tif``)."""
    import rasterio
    from rasterio.enums import Resampling
    from rasterio.vrt import WarpedVRT
    from rasterio.transform import from_origin
    from rasterio.warp import reproject

    RASTER_CACHE.mkdir(parents=True, exist_ok=True)
    out = RASTER_CACHE / f"{name}.tif"
    if out.exists():
        return out
    xmin, ymin, xmax, ymax = boundary.total_bounds
    xmin, ymin = math.floor(xmin / res_m) * res_m, math.floor(ymin / res_m) * res_m
    w, h = int(math.ceil((xmax - xmin) / res_m)), int(math.ceil((ymax - ymin) / res_m))
    transform = from_origin(xmin, ymin + h * res_m, res_m, res_m)
    dst = np.full((h, w), np.nan if nodata is None else nodata, dtype=dtype)
    rs = getattr(Resampling, resampling)
    with rasterio.Env(GDAL_DISABLE_READDIR_ON_OPEN="EMPTY_DIR", CPL_VSIL_CURL_ALLOWED_EXTENSIONS=".tif",
                      GDAL_HTTP_MAX_RETRY="3", GDAL_HTTP_RETRY_DELAY="2"):
        for u in urls:
            try:
                src = rasterio.open(u)
            except Exception:  # tuile absente (mer, hors couverture)
                continue
            # Valeur de remplissage explicite : hors de l'emprise d'une tuile source, la VRT
            # renvoie FILL (et non 0), pour qu'une tuile n'écrase pas les données de la précédente.
            fill = 0 if np.dtype(dtype).kind == "u" else -32768.0
            with src, WarpedVRT(src, crs=CRS_PROJ, transform=transform, width=w, height=h,
                                resampling=rs, src_nodata=src.nodata, nodata=fill) as vrt:
                arr = vrt.read(1, out_dtype=dtype)
                m = arr != fill
                dst[m] = arr[m]
    with rasterio.open(out, "w", driver="GTiff", height=h, width=w, count=1, dtype=dtype, crs=CRS_PROJ,
                       transform=transform, nodata=np.nan if nodata is None else nodata,
                       compress="deflate", tiled=True) as ds:
        ds.write(dst, 1)
    return out


def fetch_pilot_rasters(boundary, prefix: str) -> dict:
    """Télécharge (fenêtre pilote) MNT 30 m, WorldCover 10 m (rééchantillonné à 20 m), WorldPop 100 m."""
    b4326 = boundary.to_crs("EPSG:4326").total_bounds
    return {
        "dem": fetch_raster(f"{prefix}_dem30", _cop_dem_urls(*b4326), boundary, 30, "bilinear"),
        "worldcover": fetch_raster(f"{prefix}_worldcover20", _worldcover_urls(*b4326), boundary, 20,
                                   "mode", nodata=0, dtype="uint8"),
        "worldpop": fetch_raster(f"{prefix}_worldpop100", [WORLDPOP_100M], boundary, 100, "nearest"),
    }


# --------------------------------------------------------------------------
# Statistiques zonales (tuiles = polygones) via rasterisation des identifiants
# --------------------------------------------------------------------------
def _tile_index_raster(grid, raster_path):
    import rasterio
    from rasterio.features import rasterize

    with rasterio.open(raster_path) as src:
        idx = rasterize(((geom, i + 1) for i, geom in enumerate(grid.geometry)), out_shape=src.shape,
                        transform=src.transform, fill=0, dtype="int32", all_touched=False)
        arr = src.read(1)
        res = src.res[0]
    return idx, arr, res


def _zonal(grid, idx, values, how="mean"):
    n = len(grid)
    m = (idx > 0) & np.isfinite(values)
    k = idx[m] - 1
    v = values[m].astype("float64")
    cnt = np.bincount(k, minlength=n)
    s = np.bincount(k, weights=v, minlength=n)
    if how == "sum":
        return s
    mean = np.divide(s, cnt, out=np.full(n, np.nan), where=cnt > 0)
    if how == "mean":
        return mean
    if how == "std":
        s2 = np.bincount(k, weights=v * v, minlength=n)
        var = np.divide(s2, cnt, out=np.full(n, np.nan), where=cnt > 0) - mean ** 2
        return np.sqrt(np.clip(var, 0, None))
    raise ValueError(how)


def terrain(grid, dem_path):
    """Altitude moyenne, rugosité (écart-type) et pente moyenne (degrés) par tuile."""
    idx, dem, res = _tile_index_raster(grid, dem_path)
    gy, gx = np.gradient(dem.astype("float64"), res)
    slope = np.degrees(np.arctan(np.hypot(gx, gy)))
    return pd.DataFrame({"elev_mean": _zonal(grid, idx, dem), "elev_std": _zonal(grid, idx, dem, "std"),
                         "slope_mean": _zonal(grid, idx, slope)}, index=grid.tile_id)


def population(grid, worldpop_path):
    """Population par tuile (somme des pixels WorldPop 100 m, ``all_touched=False``)."""
    import rasterio
    from rasterio.features import rasterize

    with rasterio.open(worldpop_path) as src:
        arr = src.read(1)
        # les tuiles (~0.24 km²) contiennent ~24 pixels : attribution par centre de pixel
        idx = rasterize(((g, i + 1) for i, g in enumerate(grid.geometry)), out_shape=src.shape,
                        transform=src.transform, fill=0, dtype="int32")
    pop = _zonal(grid, idx, np.nan_to_num(arr, nan=0.0), "sum")
    return pd.DataFrame({"pop": pop, "pop_density_km2": pop / (grid.area.to_numpy() / 1e6)}, index=grid.tile_id)


def land_cover(grid, worldcover_path):
    """Part (%) de chaque classe ESA WorldCover par tuile -> ``lc_<classe>_pct``."""
    idx, arr, _ = _tile_index_raster(grid, worldcover_path)
    n = len(grid)
    m = (idx > 0) & (arr > 0)
    tot = np.bincount(idx[m] - 1, minlength=n).astype(float)
    out = {}
    for code, name in WORLDCOVER_CLASSES.items():
        mc = m & (arr == code)
        if mc.any():
            out[f"lc_{name}_pct"] = 100 * np.divide(np.bincount(idx[mc] - 1, minlength=n), tot,
                                                    out=np.zeros(n), where=tot > 0)
    return pd.DataFrame(out, index=grid.tile_id)


def night_lights(grid, viirs_path):
    """Radiance VIIRS moyenne par tuile. TODO : nécessite un compte EOG (VNL annuel) ou NASA Earthdata."""
    raise NotImplementedError("VIIRS : téléchargement soumis à authentification (EOG/Earthdata)")


# --------------------------------------------------------------------------
# Antennes
# --------------------------------------------------------------------------
def _site_xy(sites_df):
    from pyproj import Transformer
    t = Transformer.from_crs("EPSG:4326", CRS_PROJ, always_xy=True)
    x, y = t.transform(sites_df["lon"].to_numpy(), sites_df["lat"].to_numpy())
    return np.column_stack([x, y])


def antenna_distance(grid, sites_df, prefix: str = "site"):
    """Distance (m) du centroïde de la tuile au site le plus proche (+ 2e plus proche)."""
    from scipy.spatial import cKDTree

    d, _ = cKDTree(_site_xy(sites_df)).query(grid[["cx", "cy"]].to_numpy(), k=2)
    return pd.DataFrame({f"dist_{prefix}_m": d[:, 0], f"dist_{prefix}2_m": d[:, 1]}, index=grid.tile_id)


def antenna_counts(grid, sites_df, radii_km=(2, 5), prefix: str = "site"):
    """Nombre de sites à moins de 2 et 5 km du centroïde."""
    from scipy.spatial import cKDTree

    tree = cKDTree(_site_xy(sites_df))
    xy = grid[["cx", "cy"]].to_numpy()
    return pd.DataFrame({f"n_{prefix}_{r}km": np.array([len(i) for i in tree.query_ball_point(xy, r * 1000)])
                         for r in radii_km}, index=grid.tile_id)


def antenna_visibility(grid, sites_df, dem_path, max_dist_km: float = 15.0, h_tx: float = 30.0,
                       h_rx: float = 1.5, n_samples: int = 64, prefix: str = "site"):
    """Visibilité radio (ligne de vue sur le MNT) entre chaque tuile et les sites à < ``max_dist_km``.

    Pour chaque couple (tuile, site), on échantillonne ``n_samples`` points du profil :
    le site est visible si aucun point du terrain ne dépasse la ligne
    émetteur (sol + ``h_tx``) -> récepteur (sol + ``h_rx``), avec la correction de
    courbure terrestre (rayon effectif 4/3). Sorties : ``n_visible_<prefix>``,
    ``visible_nearest_<prefix>`` (le plus proche est-il visible ?), ``dist_visible_<prefix>_m``.
    """
    import rasterio
    from scipy.spatial import cKDTree

    with rasterio.open(dem_path) as src:
        dem = src.read(1).astype("float32")
        inv = ~src.transform
    dem = np.where(np.isfinite(dem), dem, 0)
    H, W = dem.shape

    def z_at(x, y):
        c, r = inv * (x, y)
        r = np.clip(np.round(r).astype(int), 0, H - 1)
        c = np.clip(np.round(c).astype(int), 0, W - 1)
        return dem[r, c]

    sxy = _site_xy(sites_df)
    txy = grid[["cx", "cy"]].to_numpy()
    s_ground = z_at(sxy[:, 0], sxy[:, 1])
    t_ground = z_at(txy[:, 0], txy[:, 1])
    n_vis = np.zeros(len(txy), dtype=int)
    nearest_vis = np.zeros(len(txy), dtype=bool)
    dist_vis = np.full(len(txy), np.nan)
    _, nearest = cKDTree(sxy).query(txy)
    tree_t = cKDTree(txy)
    k_eff = 4 / 3 * 6_371_000
    frac = np.linspace(0, 1, n_samples)[1:-1]
    for j in range(len(sxy)):
        ti = np.array(tree_t.query_ball_point(sxy[j], max_dist_km * 1000))
        if not len(ti):
            continue
        dx = txy[ti, 0] - sxy[j, 0]
        dy = txy[ti, 1] - sxy[j, 1]
        D = np.hypot(dx, dy)
        px = sxy[j, 0] + np.outer(dx, frac)
        py = sxy[j, 1] + np.outer(dy, frac)
        zt = z_at(px.ravel(), py.ravel()).reshape(px.shape)
        d1 = np.outer(D, frac)
        bulge = d1 * (D[:, None] - d1) / (2 * k_eff)
        z_line = (s_ground[j] + h_tx) + np.outer((t_ground[ti] + h_rx) - (s_ground[j] + h_tx), frac)
        vis = ~np.any(zt + bulge > z_line, axis=1)
        n_vis[ti] += vis
        nearest_vis[ti] |= vis & (nearest[ti] == j)
        dv = np.where(vis, D, np.nan)
        dist_vis[ti] = np.fmin(dist_vis[ti], dv)
    return pd.DataFrame({f"n_visible_{prefix}": n_vis, f"visible_nearest_{prefix}": nearest_vis,
                         f"dist_visible_{prefix}_m": np.nan_to_num(dist_vis, nan=max_dist_km * 1000 * 1.5)},
                        index=grid.tile_id)


# --------------------------------------------------------------------------
# OSM : routes et POI
# --------------------------------------------------------------------------
MAIN_ROADS = ("motorway", "trunk", "primary", "secondary", "motorway_link", "trunk_link", "primary_link")


def load_osm_roads(pbf_path, boundary):
    """Routes OSM (couche ``lines``, ``highway`` non nul) dans l'emprise, en EPSG:32632."""
    import geopandas as gpd

    bb = tuple(boundary.to_crs("EPSG:4326").total_bounds)
    r = gpd.read_file(pbf_path, layer="lines", engine="pyogrio", bbox=bb, columns=["osm_id", "name", "highway"])
    r = r[r["highway"].notna()].to_crs(CRS_PROJ)
    return r


def road_density(grid, roads):
    """Longueur de routes (km) par km² de tuile : toutes routes et routes principales."""
    import geopandas as gpd

    inter = gpd.overlay(roads[["highway", "geometry"]], grid[["tile_id", "geometry"]], how="intersection",
                        keep_geom_type=True)
    inter["km"] = inter.length / 1000
    tot = inter.groupby("tile_id")["km"].sum()
    main = inter[inter.highway.isin(MAIN_ROADS)].groupby("tile_id")["km"].sum()
    area = pd.Series(grid.area.to_numpy() / 1e6, index=grid.tile_id)
    return pd.DataFrame({"road_km_per_km2": tot.reindex(grid.tile_id).fillna(0) / area,
                         "main_road_km_per_km2": main.reindex(grid.tile_id).fillna(0) / area})


def cell_kpi_features(grid, oss_sites_synthetic):
    """KPI OSS du site **synthétique** le plus proche (débit, CQI, charge PRB).

    ⚠️ Positions synthétiques : n'utiliser que pour la visualisation ou en analyse de
    sensibilité, pas comme variable du modèle principal.
    """
    from scipy.spatial import cKDTree

    s = oss_sites_synthetic
    _, i = cKDTree(_site_xy(s)).query(grid[["cx", "cy"]].to_numpy())
    cols = ["dl_thp_mbps", "cqi_mean", "prb_dl_pct"]
    return pd.DataFrame(s[cols].to_numpy()[i], columns=[f"oss_{c}" for c in cols], index=grid.tile_id)


def build_feature_table(grid, parts: list[pd.DataFrame]) -> pd.DataFrame:
    """Joint toutes les tables de variables sur ``tile_id``."""
    out = pd.DataFrame(index=pd.Index(grid.tile_id, name="tile_id"))
    for p in parts:
        out = out.join(p)
    return out
