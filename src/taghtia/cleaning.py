"""Règles de validation et de nettoyage des KPI OSS (4G/5G).

Les règles découlent de l'exploration (``notebooks/01_exploration.ipynb``,
``reports/01_data_report.md``) :

* les fichiers sont des **compteurs de cellules agrégés à l'heure** : aucune
  mesure terminal (pas de RSRP/RSRQ/SINR) et aucune coordonnée ;
* ``NIL`` / vide = KPI non calculable (souvent cellule sans trafic) -> NaN ;
* 5G : débits en kbit/s -> convertis en Mbit/s ;
* une heure est « active » si la cellule a transporté du trafic DL ;
* ``Integrity`` < 100 % = heure incomplète (collecte partielle).

Utilisation typique (par morceaux) ::

    from taghtia.io import iter_kpi_chunks
    from taghtia.cleaning import clean_chunk, aggregate_cells
    cells = aggregate_cells(clean_chunk(c, "4G") for c in iter_kpi_chunks("4G"))
"""
from __future__ import annotations

from typing import Iterable

import numpy as np
import pandas as pd

# (min, max) plausibles, bornes incluses. None = pas de borne.
# Les noms sont les noms courts définis dans ``taghtia.io.RENAME``.
_PCT = (0.0, 100.0)
RULES: dict[str, dict[str, tuple[float | None, float | None]]] = {
    "4G": {
        "cqi": (0.0, 15.0),
        "dl_user_thp_mbps": (0.0, 1000.0),   # LTE-A CA réaliste < 1 Gbit/s
        "dl_cell_thp_mbps": (0.0, 1000.0),
        "ul_user_thp_mbps": (0.0, 200.0),
        "ul_cell_thp_mbps": (0.0, 200.0),
        "users_rrc": (0.0, 2000.0),
        "prb_dl_pct": _PCT,
        "prb_ul_pct": _PCT,
        "ul_interf_dbm": (-130.0, -60.0),
        "dl_delay_ms": (0.0, 5000.0),
        "dl_traffic_gb": (0.0, None),
        "ul_traffic_gb": (0.0, None),
        "cssr_pct": _PCT,
        "drop_rate_pct": _PCT,
        "rrc_sr_pct": _PCT,
        "erab_sr_pct": _PCT,
        "congestion_pct": _PCT,
    },
    "5G": {
        "cqi": (0.0, 15.0),
        "dl_user_thp_mbps": (0.0, 5000.0),   # NR 100 MHz : quelques Gbit/s max
        "ul_user_thp_mbps": (0.0, 1000.0),
        "users_nsa": (0.0, 2000.0),
        "users_rrc": (0.0, 2000.0),
        "prb_dl_pct": _PCT,
        "prb_ul_pct": _PCT,
        "ul_interf_dbm": (-130.0, -60.0),
        "dl_traffic_gb": (0.0, None),
        "ul_traffic_gb": (0.0, None),
        "drop_rate_pct": _PCT,
        "drb_sr_pct": _PCT,
        "sgnb_add_sr_pct": _PCT,
    },
}

# Clé unique d'une cellule : en 4G, 23 noms de cellule sont partagés par deux
# cellules physiques (LocalCell Id différents) -> le nom seul ne suffit pas.
CELL_KEYS = ["site", "cell", "local_cell_id", "nr_cell_id"]

# KPI conservés dans les agrégats par cellule
CELL_AGG_KPIS = [
    "dl_user_thp_mbps", "ul_user_thp_mbps", "cqi", "prb_dl_pct", "prb_ul_pct",
    "users_rrc", "ul_interf_dbm", "dl_traffic_gb", "ul_traffic_gb",
]


def add_derived(df: pd.DataFrame, tech: str) -> pd.DataFrame:
    """Ajoute les colonnes dérivées (unités homogènes, indicateurs d'activité)."""
    if tech == "5G":
        for d in ("dl", "ul"):
            k = f"{d}_user_thp_kbps"
            if k in df:
                df[f"{d}_user_thp_mbps"] = (df[k] / 1000.0).astype("float32")
    if "dl_traffic_gb" in df:
        df["active"] = df["dl_traffic_gb"].fillna(0) > 0
    return df


def flag_invalid(df: pd.DataFrame, tech: str) -> pd.DataFrame:
    """Renvoie un DataFrame booléen : True = valeur hors plage plausible.

    Les NaN ne sont pas comptés comme invalides (ils sont traités à part).
    """
    flags = {}
    for col, (lo, hi) in RULES[tech].items():
        if col not in df:
            continue
        s = df[col]
        bad = pd.Series(False, index=df.index)
        if lo is not None:
            bad |= s < lo
        if hi is not None:
            bad |= s > hi
        flags[col] = bad
    return pd.DataFrame(flags, index=df.index)


def clean_chunk(
    df: pd.DataFrame,
    tech: str,
    min_integrity: float = 100.0,
    drop_incomplete: bool = False,
) -> pd.DataFrame:
    """Nettoie un morceau : dérivées, valeurs impossibles -> NaN, intégrité.

    * ``drop_incomplete`` : supprime les heures avec ``integrity < min_integrity``
      (sinon elles sont seulement marquées par ``incomplete``).
    * le débit utilisateur n'a de sens que si la cellule est active : il est
      mis à NaN pour les heures sans trafic.
    """
    df = add_derived(df, tech)
    bad = flag_invalid(df, tech)
    for col in bad.columns:
        df.loc[bad[col], col] = np.nan
    if "integrity" in df:
        df["incomplete"] = df["integrity"] < min_integrity
        if drop_incomplete:
            df = df.loc[~df["incomplete"]]
    if "active" in df:
        for c in ("dl_user_thp_mbps", "ul_user_thp_mbps", "cqi"):
            if c in df:
                df.loc[~df["active"], c] = np.nan
    return df


def aggregate_cells(chunks: Iterable[pd.DataFrame], kpis: list[str] | None = None) -> pd.DataFrame:
    """Agrège des morceaux (déjà nettoyés) en un résumé mensuel **par cellule**.

    Colonnes produites : ``n_hours``, ``n_active_hours``, ``first_time``,
    ``last_time`` et, pour chaque KPI, la moyenne horaire ``<kpi>_mean``.
    ``dl_traffic_gb`` / ``ul_traffic_gb`` sont aussi sommés (``<kpi>_sum``).
    Le débit DL pondéré par le trafic (``dl_thp_traffic_weighted``) est plus
    représentatif de l'expérience utilisateur que la moyenne simple.
    """
    parts = []
    for df in chunks:
        k = [c for c in (kpis or CELL_AGG_KPIS) if c in df]
        keys = [c for c in CELL_KEYS if c in df]
        g = df.assign(
            _one=1,
            _act=df.get("active", False).astype("int32"),
            _w=df["dl_traffic_gb"].where(df["dl_user_thp_mbps"].notna()),
            _wx=df["dl_traffic_gb"] * df["dl_user_thp_mbps"],
        ).groupby(keys, observed=True)
        agg = pd.concat(
            [
                g["_one"].sum().rename("n_hours"),
                g["_act"].sum().rename("n_active_hours"),
                g["time"].min().rename("first_time"),
                g["time"].max().rename("last_time"),
                g[k].sum().add_suffix("__sum"),
                g[k].count().add_suffix("__cnt"),
                g["_w"].sum().rename("_w"),
                g["_wx"].sum().rename("_wx"),
            ],
            axis=1,
        )
        parts.append(agg)
    allp = pd.concat(parts)
    g = allp.groupby(level=list(allp.index.names))
    out = g[["n_hours", "n_active_hours", "_w", "_wx"]].sum()
    out["first_time"] = g["first_time"].min()
    out["last_time"] = g["last_time"].max()
    sums = g[[c for c in allp.columns if c.endswith("__sum")]].sum()
    cnts = g[[c for c in allp.columns if c.endswith("__cnt")]].sum()
    for c in [s[:-5] for s in sums.columns]:
        out[f"{c}_mean"] = sums[f"{c}__sum"] / cnts[f"{c}__cnt"].replace(0, np.nan)
        if c.endswith("traffic_gb"):
            out[f"{c}_sum"] = sums[f"{c}__sum"]
    out["dl_thp_traffic_weighted"] = out["_wx"] / out["_w"].replace(0, np.nan)
    return out.drop(columns=["_w", "_wx"]).reset_index()
