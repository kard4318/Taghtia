"""Classement des lieux prioritaires situés en zone blanche / grise.

Lieux (OSM, extrait Geofabrik) :

* écoles : ``amenity`` ∈ {school, kindergarten, college, university} ;
* santé : ``amenity`` ∈ {hospital, clinic, doctors} ou ``healthcare=*`` ;
* routes principales : ``highway`` ∈ {motorway, trunk, primary, secondary} ;
* forêts : ``landuse=forest`` ou ``natural=wood``.

Score = poids du type × sévérité (zone blanche 1.0, grise 0.5) × (1 + log10(1 + population servie)).
Population servie = population des tuiles à moins de 2 km (écoles, santé), longueur
(km) en zone faible pour les routes, surface (km²) pour les forêts.
"""
from __future__ import annotations

from pathlib import Path

import numpy as np
import pandas as pd

from .config import CRS_PROJ

DEFAULT_WEIGHTS = {"ecole": 1.0, "sante": 1.5, "route_principale": 0.8, "foret": 0.6}
SEVERITY = {"zone blanche": 1.0, "zone grise": 0.5, "couvert": 0.0}

_SCHOOL = ("school", "kindergarten", "college", "university")
_HEALTH = ("hospital", "clinic", "doctors", "health_post", "pharmacy")
_ROADS = ("motorway", "trunk", "primary", "secondary")


def _tag(other_tags: pd.Series, key: str) -> pd.Series:
    return other_tags.fillna("").str.extract(rf'"{key}"=>"([^"]*)"')[0]


def load_places(pbf_path: Path | str, boundary) -> "gpd.GeoDataFrame":
    """Charge les lieux d'intérêt de l'emprise (points + centroïdes de polygones pour écoles/santé,
    lignes pour les routes, polygones pour les forêts). Résultat en EPSG:32632."""
    import geopandas as gpd

    bb = tuple(boundary.to_crs("EPSG:4326").total_bounds)
    rd = lambda layer, cols: gpd.read_file(pbf_path, layer=layer, engine="pyogrio", bbox=bb, columns=cols)
    pts = rd("points", ["osm_id", "name", "other_tags"])
    pol = rd("multipolygons", ["osm_id", "osm_way_id", "name", "amenity", "landuse", "natural", "other_tags"])
    lines = rd("lines", ["osm_id", "name", "highway"])

    pts["amenity"] = _tag(pts["other_tags"], "amenity")
    pts["healthcare"] = _tag(pts["other_tags"], "healthcare")
    pol["healthcare"] = _tag(pol["other_tags"], "healthcare")
    parts = []
    for src in (pts, pol):
        is_school = src["amenity"].isin(_SCHOOL)
        is_health = src["amenity"].isin(_HEALTH) | src["healthcare"].notna()
        for mask, typ in ((is_school, "ecole"), (is_health & ~is_school, "sante")):
            d = src[mask].copy()
            d["geometry"] = d.to_crs(CRS_PROJ).geometry.representative_point().to_crs(d.crs)
            d["place_type"] = typ
            d["subtype"] = d["amenity"].fillna(d["healthcare"])
            d["osm_id"] = d["osm_id"].fillna(d.get("osm_way_id")) if "osm_way_id" in d else d["osm_id"]
            parts.append(d[["osm_id", "name", "place_type", "subtype", "geometry"]])
    roads = lines[lines["highway"].isin(_ROADS)].assign(place_type="route_principale").rename(columns={"highway": "subtype"})
    forest = pol[(pol["landuse"] == "forest") | (pol["natural"] == "wood")].copy()
    forest["place_type"] = "foret"; forest["subtype"] = forest["landuse"].fillna(forest["natural"])
    forest["osm_id"] = forest["osm_id"].fillna(forest["osm_way_id"])
    parts += [roads[["osm_id", "name", "place_type", "subtype", "geometry"]],
              forest[["osm_id", "name", "place_type", "subtype", "geometry"]]]
    places = gpd.GeoDataFrame(pd.concat(parts, ignore_index=True), crs="EPSG:4326").to_crs(CRS_PROJ)
    clip = boundary.union_all()
    places = places[places.intersects(clip)].copy()
    places["geometry"] = places.geometry.intersection(clip)
    # doublons OSM (même établissement saisi en point et en polygone, ou plusieurs fois) :
    # même type, même nom, à moins de ~200 m -> on n'en garde qu'un
    pt = places.geom_type == "Point"
    rp = places.geometry.representative_point()
    key = pd.DataFrame({"t": places["place_type"], "n": places["name"].fillna("").str.strip().str.lower(),
                        "x": rp.x // 200, "y": rp.y // 200})
    dup = pt & key["n"].ne("") & key.duplicated(["t", "n", "x", "y"])
    return places[~dup].reset_index(drop=True)


def attach_coverage(places, tiles, pop_radius_m: float = 2000):
    """Jointure lieu ↔ tuiles prédites.

    * points (écoles, santé) : tuile contenant le point -> ``dl_mbps_pred``, ``coverage_class`` ;
      ``pop_served`` = population des tuiles à < ``pop_radius_m`` ;
    * lignes (routes) / polygones (forêts) : part (%) en zone blanche et grise,
      longueur (km) ou surface (km²) en zone faible, débit moyen.
    """
    import geopandas as gpd
    from scipy.spatial import cKDTree

    t = tiles[["tile_id", "dl_mbps_pred", "coverage_class", "pop", "geometry"]]
    pt_mask = places.geom_type == "Point"
    out_pts = gpd.sjoin(places[pt_mask], t, how="left", predicate="within").drop(columns="index_right")
    tree = cKDTree(np.column_stack([tiles["cx"], tiles["cy"]]))  # (tiles.cx = indexeur geopandas)
    idx = tree.query_ball_point(np.column_stack([out_pts.geometry.x, out_pts.geometry.y]), pop_radius_m)
    popv = tiles["pop"].fillna(0).to_numpy()
    out_pts["pop_served"] = [popv[i].sum() for i in idx]
    out_pts["size"] = 1.0

    other = places[~pt_mask].reset_index(names="pid")
    # overlay par type de géométrie (geopandas refuse les géométries mixtes)
    pieces = []
    for kind in ("Line", "Polygon"):
        part = other[other.geom_type.str.contains(kind)]
        if len(part):
            pieces.append(gpd.overlay(part, t, how="intersection", keep_geom_type=True))
    inter = gpd.GeoDataFrame(pd.concat(pieces, ignore_index=True), crs=places.crs)
    other = other.set_index("pid")
    is_line = inter.geom_type.str.contains("Line")
    inter["size"] = np.where(is_line, inter.length / 1000, inter.area / 1e6)
    weak = inter["coverage_class"].isin(["zone blanche", "zone grise"])
    agg = inter.assign(size_weak=inter["size"] * weak,
                       size_blanche=inter["size"] * (inter["coverage_class"] == "zone blanche"),
                       dlw=inter["dl_mbps_pred"] * inter["size"]).groupby("pid").agg(
        size=("size", "sum"), size_weak=("size_weak", "sum"), size_blanche=("size_blanche", "sum"), dlw=("dlw", "sum"))
    o = other.join(agg)
    o["dl_mbps_pred"] = o["dlw"] / o["size"]
    o["pct_blanche"] = 100 * o["size_blanche"] / o["size"]
    o["pct_faible"] = 100 * o["size_weak"] / o["size"]
    o["coverage_class"] = np.where(o["pct_blanche"] >= 50, "zone blanche",
                                   np.where(o["pct_faible"] >= 50, "zone grise", "couvert"))
    o["pop_served"] = 0.0
    o = o.drop(columns=["dlw"])
    return gpd.GeoDataFrame(pd.concat([out_pts, o], ignore_index=True), crs=places.crs)


def priority_score(places, weights: dict | None = None):
    """Ajoute ``priority_score`` et ``rank`` (1 = plus prioritaire), par type et global."""
    w = weights or DEFAULT_WEIGHTS
    p = places.copy()
    sev = p["coverage_class"].map(SEVERITY).fillna(0)
    # sévérité continue pour lignes/polygones : part en zone blanche + 0.5 × part en grise
    lin = p["pct_faible"].notna()
    sev[lin] = (p.loc[lin, "pct_blanche"] + 0.5 * (p.loc[lin, "pct_faible"] - p.loc[lin, "pct_blanche"])) / 100
    magnitude = np.where(p["place_type"].isin(["ecole", "sante"]), np.log10(1 + p["pop_served"].fillna(0)),
                         np.log10(1 + 10 * p["size_weak"].fillna(0)))
    p["priority_score"] = p["place_type"].map(w).fillna(0) * sev * (1 + magnitude)
    p["rank_global"] = p["priority_score"].rank(ascending=False, method="min").astype(int)
    p["rank_in_type"] = p.groupby("place_type")["priority_score"].rank(ascending=False, method="min").astype(int)
    return p.sort_values("priority_score", ascending=False)


def export_for_arcgis(places, out_path: Path | str, layer: str = "priority_places"):
    """Exporte en GeoPackage (EPSG:4326 pour ArcGIS Online), une couche par géométrie."""
    out_path = Path(out_path)
    p = places.to_crs("EPSG:4326")
    for gt, suffix in (("Point", "points"), ("Line", "lignes"), ("Polygon", "polygones")):
        d = p[p.geom_type.str.contains(gt)]
        if len(d):
            d.to_file(out_path, layer=f"{layer}_{suffix}", driver="GPKG")
    return out_path
