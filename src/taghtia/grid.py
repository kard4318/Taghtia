"""Grille de tuiles couvrant la zone pilote.

Deux options (``grid.type`` dans ``config.yaml``) :

* ``ookla_z16`` (**recommandé**) : tuiles Web-Mercator zoom 16 (quadkey), identiques
  aux tuiles Ookla Open Data (~610 m à l'équateur, ~490 m en Tunisie). Jointure
  directe avec la cible Ookla, sans ré-échantillonnage ;
* ``fixed`` : maille carrée de ``grid.cell_size_m`` mètres en EPSG:32632.

Toutes les grilles sont renvoyées en EPSG:32632 avec ``tile_id``, ``cx``/``cy``
(centroïde projeté) et ``lon``/``lat`` (centroïde WGS84).
"""
from __future__ import annotations

import math
from pathlib import Path

import numpy as np
import pandas as pd

from .config import CFG, CRS_PROJ


def load_pilot_boundary(governorate: str | list[str], adm1_path: Path | str | None = None,
                        buffer_km: float = 0.0):
    """Polygone du (des) gouvernorat(s) pilote(s), en EPSG:32632, avec un buffer optionnel."""
    import geopandas as gpd

    path = adm1_path or (Path(__file__).resolve().parents[2] / CFG["external"]["boundaries_adm1"])
    adm = gpd.read_file(path).rename(columns={"shapeName": "governorate"})
    names = [governorate] if isinstance(governorate, str) else list(governorate)
    if len(names) == 1 and names[0].lower() in ("tunisie", "tunisia", "all", "national"):
        sel = adm  # pays entier
    else:
        sel = adm[adm["governorate"].isin(names)]
    if sel.empty:
        raise ValueError(f"Gouvernorat introuvable : {names}. Disponibles : {sorted(adm.governorate)}")
    poly = sel.to_crs(CRS_PROJ).dissolve()
    if buffer_km:
        poly["geometry"] = poly.buffer(buffer_km * 1000)
    return poly[["geometry"]].assign(name="+".join(names))


def _add_centroids(g):
    import geopandas as gpd

    c = g.geometry.centroid
    g["cx"], g["cy"] = c.x, c.y
    ll = gpd.GeoSeries(c, crs=g.crs).to_crs("EPSG:4326")
    g["lon"], g["lat"] = ll.x, ll.y
    return g


def make_fixed_grid(boundary, cell_size_m: float = 600.0):
    """Grille carrée régulière (EPSG:32632) intersectant ``boundary``."""
    import geopandas as gpd
    from shapely import box

    xmin, ymin, xmax, ymax = boundary.total_bounds
    xs = np.arange(math.floor(xmin / cell_size_m) * cell_size_m, xmax, cell_size_m)
    ys = np.arange(math.floor(ymin / cell_size_m) * cell_size_m, ymax, cell_size_m)
    X, Y = np.meshgrid(xs, ys)
    geoms = box(X.ravel(), Y.ravel(), X.ravel() + cell_size_m, Y.ravel() + cell_size_m)
    g = gpd.GeoDataFrame({"tile_id": [f"{int(x)}_{int(y)}" for x, y in zip(X.ravel(), Y.ravel())]},
                         geometry=geoms, crs=CRS_PROJ)
    g = g[g.intersects(boundary.union_all())].reset_index(drop=True)
    return _add_centroids(g)


# --- tuiles Web-Mercator / quadkeys ------------------------------------------------
def lonlat_to_tile(lon, lat, zoom: int):
    lat = np.clip(np.asarray(lat, dtype=float), -85.05112878, 85.05112878)
    n = 2 ** zoom
    x = np.floor((np.asarray(lon, dtype=float) + 180.0) / 360.0 * n).astype(np.int64)
    y = np.floor((1.0 - np.arcsinh(np.tan(np.radians(lat))) / np.pi) / 2.0 * n).astype(np.int64)
    return x, y


def tile_bounds(x, y, zoom: int):
    n = 2.0 ** zoom
    lon0 = x / n * 360.0 - 180.0
    lon1 = (x + 1) / n * 360.0 - 180.0
    lat0 = np.degrees(np.arctan(np.sinh(np.pi * (1 - 2 * (y + 1) / n))))
    lat1 = np.degrees(np.arctan(np.sinh(np.pi * (1 - 2 * y / n))))
    return lon0, lat0, lon1, lat1


def tile_to_quadkey(x: int, y: int, zoom: int) -> str:
    q = []
    for i in range(zoom, 0, -1):
        mask = 1 << (i - 1)
        q.append(str((1 if x & mask else 0) + (2 if y & mask else 0)))
    return "".join(q)


def make_quadkey_grid(boundary, zoom: int = 16):
    """Tuiles zoom ``zoom`` (quadkey Ookla) intersectant ``boundary``, en EPSG:32632."""
    import geopandas as gpd
    from shapely import box

    b4326 = boundary.to_crs("EPSG:4326")
    lon0, lat0, lon1, lat1 = b4326.total_bounds
    x0, y1 = lonlat_to_tile(lon0, lat0, zoom)
    x1, y0 = lonlat_to_tile(lon1, lat1, zoom)
    X, Y = np.meshgrid(np.arange(x0, x1 + 1), np.arange(y0, y1 + 1))
    X, Y = X.ravel(), Y.ravel()
    a, b, c, d = tile_bounds(X, Y, zoom)
    g = gpd.GeoDataFrame({"tile_x_idx": X, "tile_y_idx": Y}, geometry=box(a, b, c, d), crs="EPSG:4326")
    g = g[g.intersects(b4326.union_all())].reset_index(drop=True)
    g.insert(0, "tile_id", [tile_to_quadkey(int(x), int(y), zoom) for x, y in zip(g.tile_x_idx, g.tile_y_idx)])
    g = g.to_crs(CRS_PROJ)
    return _add_centroids(g)


def make_grid(boundary, cfg: dict | None = None):
    """Choisit ``make_quadkey_grid`` ou ``make_fixed_grid`` selon ``cfg['grid']['type']``."""
    gcfg = (cfg or CFG)["grid"]
    if gcfg["type"] == "ookla_z16":
        return make_quadkey_grid(boundary, 16)
    return make_fixed_grid(boundary, gcfg.get("cell_size_m", 600))
