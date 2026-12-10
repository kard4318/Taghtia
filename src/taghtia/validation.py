"""Validation terrain : comparaison des mesures Survey123 avec les prédictions du modèle.

Entrée : export CSV de Survey123 (formulaire ``arcgis/survey123/taghtia_terrain_*.xlsx``).
Colonnes utilisées : ``id_terrain``, ``debit_dl`` et la position (``x``/``y`` dans l'export CSV de
Survey123, ou ``lon``/``lat``). Plusieurs relevés d'un même lieu (plusieurs tests, plusieurs
opérateurs) sont résumés par la **médiane** du débit.
"""
from __future__ import annotations

from pathlib import Path

import numpy as np
import pandas as pd

from .model import COVERAGE_LABELS, classify_coverage


def load_survey(path: Path | str) -> pd.DataFrame:
    """Lit l'export Survey123 et normalise les colonnes utiles."""
    d = pd.read_csv(path)
    d.columns = [c.strip() for c in d.columns]
    ren = {"x": "lon", "y": "lat", "Longitude": "lon", "Latitude": "lat"}
    d = d.rename(columns={k: v for k, v in ren.items() if k in d.columns and v not in d.columns})
    if "debit_dl" not in d.columns:
        raise ValueError(f"colonne 'debit_dl' absente de l'export ; colonnes : {list(d.columns)}")
    d["debit_dl"] = pd.to_numeric(d["debit_dl"], errors="coerce")
    return d.dropna(subset=["debit_dl"])


def summarize_places(survey: pd.DataFrame) -> pd.DataFrame:
    """Un lieu = médiane des débits mesurés ; classe terrain recalculée avec les seuils du projet."""
    key = survey["id_terrain"].where(survey["id_terrain"].ne("autre"),
                                     "autre_" + survey.index.astype(str)) if "id_terrain" in survey else survey.index.astype(str)
    agg = {"debit_dl": "median"}
    for c in ("lon", "lat"):
        if c in survey:
            agg[c] = "median"
    g = survey.assign(_k=key).groupby("_k").agg({**agg}).join(survey.assign(_k=key).groupby("_k").size().rename("n_releves"))
    g.index.name = "id_terrain"
    g["classe_terrain"] = classify_coverage(g["debit_dl"].to_numpy())
    return g.reset_index()


def attach_predictions(places: pd.DataFrame, checklist: pd.DataFrame | None, tiles_pred) -> pd.DataFrame:
    """Classe prédite pour chaque lieu : via la checklist (``id_terrain``) ou, à défaut, la tuile
    qui contient la position GPS."""
    import geopandas as gpd

    out = places.copy()
    if checklist is not None and "coverage_class" in checklist:
        ck = checklist.set_index("id_terrain")
        out["classe_predite"] = out["id_terrain"].map(ck["coverage_class"])
        out["dl_mbps_pred"] = out["id_terrain"].map(ck.get("dl_mbps_pred"))
    else:
        out["classe_predite"] = np.nan
    miss = out["classe_predite"].isna() & out.get("lon", pd.Series(index=out.index)).notna()
    if miss.any() and tiles_pred is not None:
        pts = gpd.GeoDataFrame(out[miss], geometry=gpd.points_from_xy(out.loc[miss, "lon"], out.loc[miss, "lat"]),
                               crs="EPSG:4326").to_crs(tiles_pred.crs)
        j = gpd.sjoin(pts, tiles_pred[["coverage_class", "dl_mbps_pred", "geometry"]], how="left", predicate="within")
        j = j[~j.index.duplicated()]
        out.loc[miss, "classe_predite"] = j["coverage_class"]
        out.loc[miss, "dl_mbps_pred"] = j["dl_mbps_pred_right"] if "dl_mbps_pred_right" in j else j["dl_mbps_pred"]
    return out


def compare(places: pd.DataFrame) -> dict:
    """Matrice de confusion terrain × modèle et indicateurs simples."""
    d = places.dropna(subset=["classe_predite"])
    labels = list(COVERAGE_LABELS)
    conf = pd.crosstab(pd.Categorical(d["classe_terrain"], labels), pd.Categorical(d["classe_predite"], labels),
                       rownames=["terrain"], colnames=["modèle"], dropna=False)
    faible_t = d["classe_terrain"].ne("couvert")
    faible_p = d["classe_predite"].ne("couvert")
    return {
        "n_lieux": int(len(d)),
        "exactitude": float((d["classe_terrain"] == d["classe_predite"]).mean()) if len(d) else np.nan,
        "accord_faible_vs_couvert": float((faible_t == faible_p).mean()) if len(d) else np.nan,
        "part_terrain_faible": float(faible_t.mean()) if len(d) else np.nan,
        "confusion": conf,
    }
