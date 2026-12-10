"""Positions des sites radio et géolocalisation **synthétique** des sites OSS.

Contexte : les exports KPI OSS (``Dataset/``) sont anonymisés et n'ont **aucune
coordonnée**, et la table de correspondance réelle n'est pas disponible. Pour
pouvoir cartographier ces KPI, on **affecte** chaque site OSS à une position
d'antenne **réelle** issue d'OpenCelliD :

1. ``load_opencellid`` : cellules OpenCelliD de Tunisie (MCC 605), LTE + NR ;
2. ``build_real_sites`` : regroupement des cellules en sites (eNB pour le LTE,
   proximité < 300 m pour le NR) ;
3. ``assign_synthetic`` : affectation optimale (algorithme hongrois) qui associe
   les sites OSS les plus chargés aux sites réels les plus peuplés, avec un
   nombre de cellules comparable.

⚠️ Les positions des antennes sont réelles, mais **l'association site OSS ↔ position
est fictive** (plausible, pas vraie). Toutes les sorties portent
``coord_source = "synthetique_opencellid"`` et ne doivent servir qu'à la
**visualisation** des KPI OSS. Les variables du modèle (distance et nombre d'antennes)
doivent être calculées à partir des sites réels (``build_real_sites``), pas à partir des sites OSS.
"""
from __future__ import annotations

from pathlib import Path

import numpy as np
import pandas as pd

from .config import TUNISIA_BBOX

COORD_SOURCE = "synthetique_opencellid"
OCID_COLUMNS = ["radio", "mcc", "net", "area", "cell", "unit", "lon", "lat", "range",
                "samples", "changeable", "created", "updated", "averageSignal"]


# --------------------------------------------------------------------------
# OpenCelliD
# --------------------------------------------------------------------------
def load_opencellid(path: Path | str, mcc: int = 605, radios=("LTE", "NR")) -> pd.DataFrame:
    """Lit un export OpenCelliD (``605.csv.gz`` ou ``cell_towers.csv.gz``).

    Gère les fichiers avec ou sans en-tête. Filtre sur ``mcc``, les technologies
    ``radios`` et l'emprise de la Tunisie.
    """
    path = Path(path)
    with pd.io.common.get_handle(path, "r", compression="infer") as h:
        first = h.handle.readline()
    has_header = first.lower().startswith("radio")
    df = pd.read_csv(path, header=0 if has_header else None,
                     names=None if has_header else OCID_COLUMNS, compression="infer")
    df = df[(df["mcc"] == mcc) & df["radio"].isin(radios)]
    b = TUNISIA_BBOX
    df = df[df["lat"].between(b["lat_min"], b["lat_max"]) & df["lon"].between(b["lon_min"], b["lon_max"])]
    return df.reset_index(drop=True)


def operator_summary(ocid: pd.DataFrame) -> pd.DataFrame:
    """Nombre de cellules et de eNB LTE par opérateur (``net`` = MNC)."""
    lte = ocid[ocid["radio"] == "LTE"]
    return pd.DataFrame({
        "cells_lte": lte.groupby("net").size(),
        "enb_lte": lte.assign(enb=lte["cell"] // 256).groupby("net")["enb"].nunique(),
        "cells_nr": ocid[ocid["radio"] == "NR"].groupby("net").size(),
    }).fillna(0).astype(int).sort_values("enb_lte", ascending=False)


def choose_operator(ocid: pd.DataFrame, n_target_sites: int, mnc: int | str = "auto") -> int:
    """Choisit le MNC : valeur explicite, sinon celui dont le nombre d'eNB LTE est
    le plus proche du nombre de sites 4G OSS (``n_target_sites``)."""
    if mnc != "auto":
        return int(mnc)
    s = operator_summary(ocid)["enb_lte"]
    return int((s - n_target_sites).abs().idxmin())


def build_real_sites(ocid: pd.DataFrame, net: int, nr_merge_m: float = 300.0) -> pd.DataFrame:
    """Regroupe les cellules OpenCelliD d'un opérateur en sites physiques.

    * LTE : site = eNB (``cell // 256``), position = médiane des cellules ;
    * NR : rattaché au site LTE le plus proche s'il est à moins de ``nr_merge_m`` m,
      sinon nouveau site NR seul.

    Colonnes : ``real_site_id``, ``lon``, ``lat``, ``n_cells_lte``, ``n_cells_nr``,
    ``has_nr``, ``samples``.
    """
    from scipy.spatial import cKDTree

    op = ocid[ocid["net"] == net]
    lte = op[op["radio"] == "LTE"].assign(enb=lambda d: d["cell"] // 256)
    sites = (lte.groupby(["area", "enb"])
                .agg(lon=("lon", "median"), lat=("lat", "median"),
                     n_cells_lte=("cell", "size"), samples=("samples", "sum"))
                .reset_index())
    sites["n_cells_nr"] = 0
    nr = op[op["radio"] == "NR"]
    if len(nr) and len(sites):
        xy_s = _to_xy(sites["lon"].to_numpy(), sites["lat"].to_numpy())
        xy_n = _to_xy(nr["lon"].to_numpy(), nr["lat"].to_numpy())
        d, idx = cKDTree(xy_s).query(xy_n)
        near = d <= nr_merge_m
        np.add.at(sites["n_cells_nr"].to_numpy(), idx[near], 1)
        orphan = nr[~near]
        if len(orphan):
            # NR sans LTE proche : regroupement grossier sur une grille de 300 m
            xy_o = xy_n[~near]
            key = np.floor(xy_o / nr_merge_m).astype(int)
            g = orphan.assign(k0=key[:, 0], k1=key[:, 1]).groupby(["k0", "k1"])
            extra = g.agg(lon=("lon", "median"), lat=("lat", "median"),
                          n_cells_nr=("cell", "size"), samples=("samples", "sum")).reset_index(drop=True)
            extra["n_cells_lte"] = 0
            sites = pd.concat([sites, extra], ignore_index=True)
    sites["has_nr"] = sites["n_cells_nr"] > 0
    sites.insert(0, "real_site_id", [f"ocid_{net}_{i:05d}" for i in range(len(sites))])
    return sites[["real_site_id", "lon", "lat", "n_cells_lte", "n_cells_nr", "has_nr", "samples"]]


def _to_xy(lon: np.ndarray, lat: np.ndarray) -> np.ndarray:
    """Projection EPSG:32632 (mètres)."""
    from pyproj import Transformer
    t = Transformer.from_crs("EPSG:4326", "EPSG:32632", always_xy=True)
    x, y = t.transform(lon, lat)
    return np.column_stack([x, y])


# --------------------------------------------------------------------------
# Contexte de population autour des sites réels
# --------------------------------------------------------------------------
def population_around(lon: np.ndarray, lat: np.ndarray, worldpop_tif: Path | str, radius_px: int = 2) -> np.ndarray:
    """Population dans une fenêtre de (2*radius_px+1)² pixels autour de chaque point
    (WorldPop 1 km -> ~5 x 5 km pour ``radius_px=2``)."""
    import rasterio
    from scipy.ndimage import uniform_filter

    with rasterio.open(worldpop_tif) as src:
        arr = src.read(1, masked=True).filled(0).astype("float64")
        k = 2 * radius_px + 1
        summed = uniform_filter(arr, size=k, mode="constant") * k * k
        rows, cols = rasterio.transform.rowcol(src.transform, np.asarray(lon), np.asarray(lat))
    rows = np.clip(np.asarray(rows, dtype=int), 0, arr.shape[0] - 1)
    cols = np.clip(np.asarray(cols, dtype=int), 0, arr.shape[1] - 1)
    return summed[rows, cols]


# --------------------------------------------------------------------------
# Sites OSS et affectation synthétique
# --------------------------------------------------------------------------
def oss_site_table(cells: pd.DataFrame) -> pd.DataFrame:
    """Résumé par site OSS à partir de ``data/interim/cells_{tech}.parquet``.

    ``traffic_per_hour`` = trafic DL moyen par heure de présence. On utilise une moyenne
    horaire plutôt que la somme, parce que les cellules n'ont pas la même durée
    d'observation (tranches d'export).
    """
    g = cells.groupby("site")
    out = pd.DataFrame({
        "n_cells": g.size(),
        "dl_traffic_gb_sum": g["dl_traffic_gb_sum"].sum(),
        "hours": g["n_hours"].max(),
        "dl_thp_mbps": g["dl_thp_traffic_weighted"].median(),
        "cqi_mean": g["cqi_mean"].mean(),
        "prb_dl_pct": g["prb_dl_pct_mean"].mean(),
        "users_rrc": g["users_rrc_mean"].sum(),
    })
    out["traffic_per_hour"] = out["dl_traffic_gb_sum"] / out["hours"].clip(lower=1)
    return out.reset_index()


def _pct_rank(x) -> np.ndarray:
    return pd.Series(np.asarray(x, dtype=float)).rank(pct=True, method="average").to_numpy()


def assign_synthetic(oss: pd.DataFrame, real: pd.DataFrame, tech: str = "4G",
                     w_traffic: float = 1.0, w_cells: float = 0.5, w_nr: float = 1.0,
                     rank_noise: float = 0.15, seed: int = 42) -> pd.DataFrame:
    """Affecte chaque site OSS à un site réel (affectation optimale, 1 site réel max par site OSS).

    Coût = w_traffic·|rang trafic OSS − rang population réelle|
         + w_cells·|rang nb cellules OSS − rang nb cellules réel|
         + w_nr·(site OSS 5G placé sur un site réel sans NR).
    ``rank_noise`` : écart-type d'un bruit gaussien ajouté au rang de trafic OSS, pour
    éviter un appariement parfait (trafic ↔ population) irréaliste. Avec 0.15, la
    corrélation de Spearman est d'environ 0.88 (0.25 -> ~0.74). Graine ``seed`` -> résultat reproductible.

    Si les sites réels sont moins nombreux que les sites OSS, chaque site réel est
    dupliqué autant de fois que nécessaire (``shared_position = True``).

    ``real`` doit contenir ``pop_5km`` (voir ``population_around``).
    """
    from scipy.optimize import linear_sum_assignment

    rng = np.random.default_rng(seed)
    n_oss, n_real = len(oss), len(real)
    reps = int(np.ceil(n_oss / n_real)) if n_real else 0
    if reps == 0:
        raise ValueError("Aucun site réel disponible")
    R = pd.concat([real] * reps, ignore_index=True)
    R["_copy"] = np.repeat(np.arange(reps), n_real)

    r_traf = (_pct_rank(oss["traffic_per_hour"]) + rng.normal(0, rank_noise, n_oss))[:, None]
    r_pop = _pct_rank(R["pop_5km"])[None, :]
    r_nc_o = _pct_rank(oss["n_cells"])[:, None]
    ncol = "n_cells_nr" if tech == "5G" else "n_cells_lte"
    r_nc_r = _pct_rank(R[ncol].where(R[ncol] > 0, R["n_cells_lte"]))[None, :]
    cost = w_traffic * np.abs(r_traf - r_pop) + w_cells * np.abs(r_nc_o - r_nc_r)
    if tech == "5G":
        cost = cost + w_nr * (~R["has_nr"].to_numpy())[None, :]
    cost = cost + 0.3 * R["_copy"].to_numpy()[None, :]   # n'utiliser les copies qu'en dernier recours
    cost = cost + rng.uniform(0, 1e-3, size=cost.shape)
    rows, cols = linear_sum_assignment(cost)

    out = oss.iloc[rows].reset_index(drop=True)
    m = R.iloc[cols].reset_index(drop=True)
    out["real_site_id"] = m["real_site_id"].to_numpy()
    out["lon"] = m["lon"].to_numpy()
    out["lat"] = m["lat"].to_numpy()
    out["pop_5km"] = m["pop_5km"].to_numpy()
    out["shared_position"] = m["_copy"].to_numpy() > 0
    out["assign_cost"] = cost[rows, cols]
    out["tech"] = tech
    out["coord_source"] = COORD_SOURCE
    return out


def attach_governorate(df: pd.DataFrame, adm1_path: Path | str) -> pd.DataFrame:
    """Ajoute le gouvernorat (``shapeName`` geoBoundaries ADM1) par jointure spatiale."""
    import geopandas as gpd

    adm = gpd.read_file(adm1_path)[["shapeName", "geometry"]].rename(columns={"shapeName": "governorate"})
    pts = gpd.GeoDataFrame(df, geometry=gpd.points_from_xy(df["lon"], df["lat"]), crs="EPSG:4326")
    j = gpd.sjoin(pts, adm.to_crs("EPSG:4326"), how="left", predicate="within").drop(columns="index_right")
    return j


# --------------------------------------------------------------------------
# Repli sans OpenCelliD : pylônes OSM + positions candidates pondérées par la population
# --------------------------------------------------------------------------
def load_osm_towers(pbf_path: Path | str) -> pd.DataFrame:
    """Pylônes/mâts de télécommunication cartographiés dans OSM (positions réelles).

    Retient ``man_made`` ∈ {mast, tower, communications_tower} avec une étiquette
    de télécommunication (``tower:type=communication``, ``communication:*``) ; les
    ``man_made=communications_tower`` sont toujours retenus.
    """
    import geopandas as gpd

    pts = gpd.read_file(pbf_path, layer="points", engine="pyogrio",
                        where="man_made IN ('mast','tower','communications_tower')")
    tags = pts["other_tags"].fillna("")
    keep = (pts["man_made"] == "communications_tower") | tags.str.contains(
        r'"tower:type"=>"communication|"communication:', regex=True)
    t = pts[keep]
    out = pd.DataFrame({"lon": t.geometry.x, "lat": t.geometry.y, "osm_id": t["osm_id"]}).reset_index(drop=True)
    b = TUNISIA_BBOX
    out = out[out.lat.between(b["lat_min"], b["lat_max"]) & out.lon.between(b["lon_min"], b["lon_max"])]
    return out.reset_index(drop=True)


def population_candidates(n: int, worldpop_tif: Path | str, exclude_xy: np.ndarray | None = None,
                          alpha: float = 0.9, min_spacing_m: float = 300.0, seed: int = 42) -> pd.DataFrame:
    """Tire ``n`` positions candidates de sites, avec une probabilité ∝ population^alpha.

    ``alpha`` < 1 étale les sites vers le rural, comme un réseau réel qui couvre aussi
    les zones peu denses. Calibrage (24 gouvernorats) : alpha=0.6 -> corrélation part de sites /
    part de population 0.27 (trop rural) ; 0.85 -> 0.90 ; 1.0 -> 0.99. Défaut retenu : 0.9. Position aléatoire dans le pixel de 1 km ; une distance minimale
    est imposée entre sites (et aux points ``exclude_xy``, en EPSG:32632).
    Ces positions sont **synthétiques** (aucune antenne réelle connue à cet endroit).
    """
    import rasterio
    from scipy.spatial import cKDTree

    rng = np.random.default_rng(seed)
    with rasterio.open(worldpop_tif) as src:
        arr = src.read(1, masked=True).filled(0).astype("float64")
        tr = src.transform
    w = np.clip(arr, 0, None) ** alpha
    flat = w.ravel() / w.sum()
    chosen_xy, chosen_ll = [], []
    tree_pts = [] if exclude_xy is None else list(exclude_xy)
    tree = cKDTree(np.asarray(tree_pts)) if tree_pts else None
    while len(chosen_ll) < n:
        k = (n - len(chosen_ll)) * 3
        idx = rng.choice(flat.size, size=k, p=flat)
        r, c = np.unravel_index(idx, arr.shape)
        lon = tr.c + (c + rng.random(k)) * tr.a
        lat = tr.f + (r + rng.random(k)) * tr.e
        xy = _to_xy(lon, lat)
        for i in range(k):
            if tree is not None and tree.query(xy[i])[0] < min_spacing_m:
                continue
            if chosen_xy and np.min(np.hypot(*(np.asarray(chosen_xy) - xy[i]).T)) < min_spacing_m:
                continue
            chosen_xy.append(xy[i]); chosen_ll.append((lon[i], lat[i]))
            if len(chosen_ll) >= n:
                break
    ll = np.asarray(chosen_ll)
    return pd.DataFrame({"lon": ll[:, 0], "lat": ll[:, 1]})


def build_fallback_sites(n_needed: int, osm_pbf: Path | str | None, worldpop_tif: Path | str,
                         nr_share: float = 0.4, alpha: float = 0.9, min_spacing_m: float = 300.0,
                         seed: int = 42) -> pd.DataFrame:
    """Sites « réels » de repli quand OpenCelliD est absent.

    1. pylônes télécom OSM (``position_source = "osm_reel"``) ;
    2. complétés jusqu'à ``n_needed`` par ``population_candidates``
       (``position_source = "synthetique_population"``).

    ``n_cells_lte`` est tiré selon la population locale (plus de secteurs/porteuses en
    ville) ; ``has_nr`` est attribué aux ``nr_share`` sites les plus peuplés.
    Même schéma de sortie que ``build_real_sites`` (+ ``position_source``).
    """
    rng = np.random.default_rng(seed)
    parts = []
    if osm_pbf is not None and Path(osm_pbf).exists():
        osm = load_osm_towers(osm_pbf)
        osm["position_source"] = "osm_reel"
        parts.append(osm[["lon", "lat", "position_source"]])
    n_osm = sum(len(p) for p in parts)
    if n_osm < n_needed:
        excl = _to_xy(parts[0].lon.to_numpy(), parts[0].lat.to_numpy()) if n_osm else None
        cand = population_candidates(n_needed - n_osm, worldpop_tif, exclude_xy=excl, alpha=alpha,
                                     min_spacing_m=min_spacing_m, seed=seed)
        cand["position_source"] = "synthetique_population"
        parts.append(cand)
    s = pd.concat(parts, ignore_index=True)
    s["pop_5km"] = population_around(s.lon.to_numpy(), s.lat.to_numpy(), worldpop_tif)
    r = _pct_rank(s["pop_5km"])
    s["n_cells_lte"] = np.clip(np.round(3 + 9 * r + rng.normal(0, 2, len(s))), 1, 41).astype(int)
    s["has_nr"] = r >= 1 - nr_share
    s["n_cells_nr"] = np.where(s["has_nr"], 3, 0)
    s["samples"] = 0
    s.insert(0, "real_site_id", [f"fb_{i:05d}" for i in range(len(s))])
    return s


# --------------------------------------------------------------------------
# Antennes réelles, tous opérateurs (variables du modèle)
# --------------------------------------------------------------------------
def build_all_operator_sites(ocid: pd.DataFrame, osm_towers: pd.DataFrame | None = None,
                             merge_m: float = 150.0, osm_min_sep_m: float = 300.0) -> pd.DataFrame:
    """Positions d'antennes **réelles** de tous les opérateurs et de toutes les technologies.

    Ookla mesure tous les réseaux : pour modéliser la couverture, on utilise toutes les
    antennes connues. Les cellules OpenCelliD sont regroupées sur une grille de ``merge_m`` m
    (une position = un site approximatif). On ajoute les pylônes OSM à plus de ``osm_min_sep_m`` m
    d'un site OpenCelliD.

    Remarque : la position OpenCelliD est estimée à partir des mesures des utilisateurs
    (barycentre), pas relevée sur le pylône : précision de quelques centaines de mètres.
    """
    from scipy.spatial import cKDTree

    xy = _to_xy(ocid["lon"].to_numpy(), ocid["lat"].to_numpy())
    k = np.floor(xy / merge_m).astype(np.int64)
    d = ocid.assign(k0=k[:, 0], k1=k[:, 1], is_lte=ocid["radio"].eq("LTE"), is_nr=ocid["radio"].eq("NR"))
    g = d.groupby(["k0", "k1"])
    s = g.agg(lon=("lon", "median"), lat=("lat", "median"), n_cells=("cell", "size"),
              n_cells_lte=("is_lte", "sum"), n_cells_nr=("is_nr", "sum"),
              nets=("net", lambda x: ",".join(map(str, sorted(set(x)))))).reset_index(drop=True)
    s["position_source"] = "opencellid"
    if osm_towers is not None and len(osm_towers):
        tree = cKDTree(_to_xy(s["lon"].to_numpy(), s["lat"].to_numpy()))
        dist, _ = tree.query(_to_xy(osm_towers["lon"].to_numpy(), osm_towers["lat"].to_numpy()))
        extra = osm_towers.loc[dist > osm_min_sep_m, ["lon", "lat"]].assign(
            n_cells=0, n_cells_lte=0, n_cells_nr=0, nets="", position_source="osm_reel")
        s = pd.concat([s, extra], ignore_index=True)
    s["has_nr"] = s["n_cells_nr"] > 0
    s.insert(0, "real_site_id", [f"real_{i:05d}" for i in range(len(s))])
    return s


def complete_with_population(base: pd.DataFrame, n_needed: int, worldpop_tif: Path | str,
                             alpha: float = 0.9, min_spacing_m: float = 300.0, nr_share: float = 0.4,
                             seed: int = 42) -> pd.DataFrame:
    """Complète des positions réelles (``base``, schéma ``build_real_sites``) avec des positions
    synthétiques tirées selon la population, jusqu'à ``n_needed`` positions."""
    rng = np.random.default_rng(seed)
    base = base.copy()
    base["pop_5km"] = population_around(base.lon.to_numpy(), base.lat.to_numpy(), worldpop_tif)
    n_missing = n_needed - len(base)
    if n_missing <= 0:
        return base
    cand = population_candidates(n_missing, worldpop_tif, exclude_xy=_to_xy(base.lon.to_numpy(), base.lat.to_numpy()),
                                 alpha=alpha, min_spacing_m=min_spacing_m, seed=seed)
    cand["pop_5km"] = population_around(cand.lon.to_numpy(), cand.lat.to_numpy(), worldpop_tif)
    r = _pct_rank(cand["pop_5km"])
    cand["n_cells_lte"] = np.clip(np.round(3 + 9 * r + rng.normal(0, 2, len(cand))), 1, 41).astype(int)
    cand["has_nr"] = r >= 1 - nr_share
    cand["n_cells_nr"] = np.where(cand["has_nr"], 3, 0)
    cand["samples"] = 0
    cand["position_source"] = "synthetique_population"
    cand["real_site_id"] = [f"pop_{i:05d}" for i in range(len(cand))]
    return pd.concat([base, cand[base.columns.intersection(cand.columns)]], ignore_index=True)
