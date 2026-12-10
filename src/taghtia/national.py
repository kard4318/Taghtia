"""Échelle nationale : variables par tuile pour les 24 gouvernorats.

Le calcul est fait gouvernorat par gouvernorat (rasters de taille raisonnable, reprise possible) :
chaque résultat est mis en cache dans ``data/processed/gov/<slug>.parquet``, puis les gouvernorats
sont concaténés (une tuile à cheval sur deux gouvernorats n'est gardée qu'une fois).

La visibilité des antennes (ligne de vue sur le MNT) n'est pas calculée à l'échelle nationale :
coûteuse, et sans gain mesuré sur Nabeul. Les variables d'antennes nationales sont la distance et
le nombre d'antennes réelles à 2 et 5 km.
"""
from __future__ import annotations

import time
from pathlib import Path

import numpy as np
import pandas as pd

from .config import CFG, CRS_PROJ, PATHS

GOV_DIR = PATHS.processed / "gov"
ALL_NAMES = ("tunisie", "tunisia", "all", "national")


def slugify(name: str) -> str:
    import unicodedata

    s = unicodedata.normalize("NFKD", name).encode("ascii", "ignore").decode().lower()
    return "".join(c for c in s if c.isalnum())


def list_governorates(adm1_path: Path | str | None = None) -> list[str]:
    import geopandas as gpd

    path = adm1_path or (Path(__file__).resolve().parents[2] / CFG["external"]["boundaries_adm1"])
    return sorted(gpd.read_file(path)["shapeName"])


def governorate_features(gov: str, ant_real: pd.DataFrame, ookla: pd.DataFrame, osm_pbf: Path | str,
                         radii_km=(2, 5), force: bool = False) -> Path:
    """Tuiles z16 + variables (environnement, antennes réelles, cible Ookla) d'un gouvernorat."""
    from . import features, grid

    GOV_DIR.mkdir(parents=True, exist_ok=True)
    out = GOV_DIR / f"{slugify(gov)}.parquet"
    if out.exists() and not force:
        return out
    t0 = time.time()
    boundary = grid.load_pilot_boundary(gov)
    tiles = grid.make_grid(boundary)
    R = features.fetch_pilot_rasters(boundary, slugify(gov))
    parts = [features.terrain(tiles, R["dem"]), features.population(tiles, R["worldpop"]),
             features.land_cover(tiles, R["worldcover"])]
    if len(ant_real) >= 2:
        parts += [features.antenna_distance(tiles, ant_real, "real"),
                  features.antenna_counts(tiles, ant_real, radii_km, "real")]
    roads = features.load_osm_roads(osm_pbf, boundary)
    parts.append(features.road_density(tiles, roads))
    feat = features.build_feature_table(tiles, parts)
    feat = feat.join(ookla[["avg_d_mbps", "avg_u_mbps", "avg_lat_ms", "tests", "devices", "n_quarters"]])
    T = tiles.set_index("tile_id").join(feat).reset_index()
    T["governorate"] = gov
    T.to_parquet(out)
    print(f"  {gov:<12} {len(T):>7,} tuiles | {int(T.avg_d_mbps.notna().sum()):>5,} mesurées | {time.time() - t0:5.0f} s", flush=True)
    return out


def build_national(ant_real: pd.DataFrame, ookla: pd.DataFrame, osm_pbf: Path | str,
                   governorates: list[str] | None = None, radii_km=(2, 5)):
    """Boucle sur les gouvernorats (cache) puis concatène ; une tuile frontalière est gardée une fois."""
    import geopandas as gpd

    govs = governorates or list_governorates()
    paths = [governorate_features(g, ant_real, ookla, osm_pbf, radii_km) for g in govs]
    T = pd.concat([gpd.read_parquet(p) for p in paths], ignore_index=True)
    # tuile partagée : on garde la version du gouvernorat qui contient son centroïde
    adm = gpd.read_file(Path(__file__).resolve().parents[2] / CFG["external"]["boundaries_adm1"])[["shapeName", "geometry"]]
    pts = gpd.GeoDataFrame(T[["tile_id", "governorate"]], geometry=gpd.points_from_xy(T.lon, T.lat), crs="EPSG:4326")
    j = gpd.sjoin(pts, adm, how="left", predicate="within")
    own = j[~j.index.duplicated()]["shapeName"].reindex(T.index)
    T["_own"] = (own == T["governorate"]).astype(int)
    T = (T.sort_values("_own", ascending=False).drop_duplicates("tile_id")
          .drop(columns="_own").sort_index().reset_index(drop=True))
    return gpd.GeoDataFrame(T, geometry="geometry", crs=CRS_PROJ)
