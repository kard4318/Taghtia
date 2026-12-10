"""Lecture des exports KPI bruts (OSS opérateur, format Huawei PRS/U2020).

Structure des fichiers ``Output_ALL_4G_KPI.csv`` / ``Output_ALL_5G_KPI.csv`` :

* encodage UTF-8 avec BOM ;
* 6 lignes de préambule (titre du rapport, "Save Time", "User Name") ;
* ligne 7 : en-tête des colonnes (le 5G contient des noms dupliqués) ;
* une ligne par (heure, cellule) ;
* dernière ligne : ``Total N Records,...`` (à ignorer) ;
* valeurs manquantes codées ``""`` ou ``NIL`` ; ``Integrity`` vaut ``"100%"``.

Les fichiers font plusieurs Go : on les lit **par morceaux** (``iter_kpi_chunks``).
Les fichiers bruts ne sont jamais modifiés.
"""
from __future__ import annotations

import re
from collections import Counter
from pathlib import Path
from typing import Iterator, Literal

import pandas as pd

from .config import CFG, PATHS

Tech = Literal["4G", "5G"]

TIME_FORMAT = "%m-%d-%Y %H:%M"

# --------------------------------------------------------------------------
# Noms courts pour les colonnes utiles (les autres gardent leur nom brut)
# --------------------------------------------------------------------------
ID_COLUMNS_4G = {
    "Time": "time",
    "site1_": "site",
    "Cell FDD TDD Indication": "duplex",
    "site2___": "cell",
    "LocalCell Id": "local_cell_id",
    "site3_": "site_3",
    "Integrity": "integrity",
}
KPI_COLUMNS_4G = {
    "FT_4G/LTE AVERAGE REPORTED CQI": "cqi",
    "FT_AVE 4G/LTE DL USER THRPUT without Last TTI(ALL) (MBPS)(Mbit/s)": "dl_user_thp_mbps",
    "FT_AVE 4G/LTE DL THRPUT (ALL) (MBITS/SEC)(Mbit/s)": "dl_cell_thp_mbps",
    "FT_Ave 4G/LTE UL User Thrput (ALL) (mbps)(Mbit/s)": "ul_user_thp_mbps",
    "FT_AVE 4G/LTE UL THRPUT (ALL) (MBITS/SEC)(Mbit/s)": "ul_cell_thp_mbps",
    "FT_AVE 4G/LTE DL USER THRPUT (ALL) (KBPS)(kB/s)": "dl_user_thp_kbps_all",
    "FT_AVE 4G/LTE DL USER THRPUT without Last TTI(ALL) (KBPS)(kbit/s)": "dl_user_thp_kbps",
    "FT_AVERAGE NB OF USERS (UEs RRC CONNECTED)": "users_rrc",
    "FT_PHYSICAL RESOURCE BLOCKS LOAD DL(%)": "prb_dl_pct",
    "FT_PHYSICAL RESOURCE BLOCKS LOAD UL": "prb_ul_pct",
    "FT_UL.Interference": "ul_interf_dbm",
    "FT_4G/LTE RADIO DOWNLINK DELAY(ms)": "dl_delay_ms",
    "FT_4G/LTE DL TRAFFIC VOLUME (GBYTES)": "dl_traffic_gb",
    "FT_4G/LTE UL TRAFFIC VOLUME (GBYTES)": "ul_traffic_gb",
    "FT_4G/LTE CALL SETUP SUCCESS RATE": "cssr_pct",
    "FT_4G/LTE DROP CALL RATE": "drop_rate_pct",
    "FT_RRC SUCCESS RATE": "rrc_sr_pct",
    "FT_ERAB SETUP SUCCESS RATE": "erab_sr_pct",
    "FT_4G/LTE CONGESTED CELLS RATE": "congestion_pct",
}
ID_COLUMNS_5G = {
    "Time": "time",
    "site1_": "site",
    "site2___": "cell",
    "NR Cell ID": "nr_cell_id",
    "site3_": "site_3",
    "Integrity": "integrity",
}
KPI_COLUMNS_5G = {
    "FT_Average Reported CQI": "cqi",
    "FT_AVE 5G/NR DL USER THRPUT (KBPS)(kbit/s)": "dl_user_thp_kbps",
    "FT_AVE 5G/NR UL USER THRPUT (KBPS(kbit/s)": "ul_user_thp_kbps",
    "User Downlink Average Throughput (DU)": "dl_user_thp_du_mbps",
    "FT_AVERAGE NB OF NSA DC USERS(number)": "users_nsa",
    "FT_RRC_Mean": "users_rrc",
    "FT_Total DL PRB Load(%)": "prb_dl_pct",
    "FT_Total UL PRB Load": "prb_ul_pct",
    "FT_Interference": "ul_interf_dbm",
    "service delay": "service_delay",
    "FT_5G/NR DL TRAFFIC VOLUME (GBYTES)(GB)": "dl_traffic_gb",
    "FT_5G/NR UL TRAFFIC VOLUME (GBYTES)(GB)": "ul_traffic_gb",
    "FT_NSA DRB Drop Rate(%)": "drop_rate_pct",
    "FT_NSA DRB Establishment SR": "drb_sr_pct",
    "SgNB Addition Success Rate": "sgnb_add_sr_pct",
}
RENAME = {
    "4G": {**ID_COLUMNS_4G, **KPI_COLUMNS_4G},
    "5G": {**ID_COLUMNS_5G, **KPI_COLUMNS_5G},
}
ID_COLUMNS = {"4G": list(ID_COLUMNS_4G), "5G": list(ID_COLUMNS_5G)}


def raw_path(tech: Tech) -> Path:
    """Chemin du fichier brut pour la technologie donnée."""
    return PATHS.raw_4g if tech == "4G" else PATHS.raw_5g


def _dedupe(names: list[str]) -> list[str]:
    """Rend les noms de colonnes uniques (``x``, ``x__dup1``, ...)."""
    seen: Counter = Counter()
    out = []
    for n in names:
        out.append(n if seen[n] == 0 else f"{n}__dup{seen[n]}")
        seen[n] += 1
    return out


def read_header(path: Path | str, header_line: int | None = None) -> list[str]:
    """Renvoie la liste (dédupliquée) des noms de colonnes bruts."""
    header_line = header_line or CFG["raw_csv"]["header_line"]
    with open(path, encoding="utf-8-sig") as f:
        for i, line in enumerate(f, start=1):
            if i == header_line:
                return _dedupe([c.strip() for c in line.rstrip("\r\n").split(",")])
    raise ValueError(f"En-tête introuvable ligne {header_line} dans {path}")


def read_preamble(path: Path | str, n: int | None = None) -> list[str]:
    """Renvoie les lignes du préambule (titre, date d'export, utilisateur)."""
    n = (n or CFG["raw_csv"]["header_line"]) - 1
    with open(path, encoding="utf-8-sig") as f:
        return [next(f).strip() for _ in range(n)]


def _postprocess(df: pd.DataFrame, rename: bool) -> pd.DataFrame:
    """Parse le temps, retire la ligne 'Total', convertit Integrity en float."""
    t = pd.to_datetime(df["Time"], format=TIME_FORMAT, errors="coerce")
    df = df.loc[t.notna()].copy()
    df["Time"] = t[t.notna()]
    if "Integrity" in df:
        df["Integrity"] = pd.to_numeric(
            df["Integrity"].astype(str).str.rstrip("%"), errors="coerce"
        ).astype("float32")
    if rename:
        df = df.rename(columns=_rename_map(df.columns))
    return df


def _rename_map(columns) -> dict:
    tech = "5G" if "NR Cell ID" in columns else "4G"
    return {k: v for k, v in RENAME[tech].items() if k in columns}


def iter_kpi_chunks(
    tech: Tech,
    usecols: list[str] | None = None,
    chunksize: int | None = None,
    rename: bool = True,
    path: Path | str | None = None,
    nrows: int | None = None,
) -> Iterator[pd.DataFrame]:
    """Itère sur un export KPI brut par morceaux de ``chunksize`` lignes.

    Parameters
    ----------
    tech : "4G" ou "5G"
    usecols : noms **bruts** des colonnes à lire (None = toutes). Les colonnes
        d'identification sont toujours ajoutées.
    rename : applique les noms courts (``RENAME``) si True.
    nrows : limite le nombre de lignes lues (pour les tests).

    Les identifiants sont lus en ``str``, les KPI en ``float32``. Les valeurs
    non numériques (``NIL``...) deviennent ``NaN``.
    """
    path = Path(path) if path else raw_path(tech)
    rc = CFG["raw_csv"]
    names = read_header(path)
    ids = [c for c in ID_COLUMNS[tech] if c in names]
    if usecols is not None:
        keep = set(ids) | set(usecols)
        usecols = [c for c in names if c in keep]
    cols = usecols or names
    kpis = [c for c in cols if c not in ids]
    reader = pd.read_csv(
        path,
        skiprows=rc["header_line"],
        header=None,
        names=names,
        usecols=cols,
        # Seul jeton non numérique observé dans les KPI : "NIL" (vérifié sur les
        # deux fichiers complets) -> lecture directe en float32.
        dtype={**{c: "string" for c in ids}, **{c: "float32" for c in kpis}},
        na_values=rc["na_values"],
        keep_default_na=True,
        encoding="utf-8-sig",
        chunksize=chunksize or rc["chunksize"],
        nrows=nrows,
    )
    for chunk in reader:
        yield _postprocess(chunk, rename)


def read_kpi_sample(tech: Tech, nrows: int = 100_000, **kw) -> pd.DataFrame:
    """Lit les ``nrows`` premières lignes (aperçu rapide)."""
    return pd.concat(iter_kpi_chunks(tech, nrows=nrows, chunksize=nrows, **kw))


# --------------------------------------------------------------------------
# Décomposition des noms de site / cellule (anonymisés)
# --------------------------------------------------------------------------
_SITE_RE = re.compile(r"^site(?P<code>\d+)_(?P<num>\d+)(?:_(?P<suffix>.+))?$")


def parse_site(site: pd.Series) -> pd.DataFrame:
    """Décompose ``siteXXXX_YYYY_SUFFIX`` -> code, num, suffix (hypothèse de nommage)."""
    return site.astype("string").str.extract(_SITE_RE)


def parse_cell(cell: pd.Series) -> pd.DataFrame:
    """Décompose le nom de cellule ``<site>__C02_309_h3``.

    Renvoie ``sector`` (C02), ``mid`` (309, sens à confirmer) et ``carrier`` (h3).
    """
    tail = cell.astype("string").str.split("__", n=1).str[1]
    parts = tail.str.extract(r"^(?P<sector>[A-Z]+\d*)?_?(?P<mid>[^_]+)?_(?P<carrier>[a-z]+\d*)$")
    return parts


# --------------------------------------------------------------------------
# Ookla Open Data (tuiles mobiles zoom 16)
# --------------------------------------------------------------------------
def _quadkey_to_lonlat(qk: pd.Series) -> pd.DataFrame:
    """Centre (lon, lat) d'une tuile Web-Mercator à partir de son quadkey."""
    import numpy as np

    z = qk.str.len().to_numpy()
    x = np.zeros(len(qk), dtype=np.int64); y = np.zeros(len(qk), dtype=np.int64)
    arr = np.array([list(map(int, s)) for s in qk])
    for i in range(arr.shape[1]):
        d = arr[:, i]
        x = (x << 1) | (d & 1); y = (y << 1) | ((d >> 1) & 1)
    n = 2.0 ** z
    lon = (x + 0.5) / n * 360.0 - 180.0
    lat = np.degrees(np.arctan(np.sinh(np.pi * (1 - 2 * (y + 0.5) / n))))
    return pd.DataFrame({"tile_x": lon, "tile_y": lat}, index=qk.index)


def extract_ookla(global_parquet: Path | str, bbox: dict | None = None) -> pd.DataFrame:
    """Extrait les tuiles Ookla (mobile) dont le centre est dans ``bbox`` (Tunisie par défaut).

    Colonnes : quadkey, tile (WKT), tile_x/tile_y (centre lon/lat), avg_d_kbps,
    avg_u_kbps, avg_lat_ms, tests, devices, + ``avg_d_mbps``.
    """
    import pyarrow.dataset as ds

    b = bbox or CFG["tunisia_bbox"]
    d = ds.dataset(str(global_parquet), format="parquet")
    names = d.schema.names
    if "tile_x" in names:
        f = ((ds.field("tile_x") >= b["lon_min"]) & (ds.field("tile_x") <= b["lon_max"])
             & (ds.field("tile_y") >= b["lat_min"]) & (ds.field("tile_y") <= b["lat_max"]))
        df = d.to_table(filter=f).to_pandas()
    else:  # anciens fichiers sans tile_x/tile_y
        df = d.to_table().to_pandas()
        df = df.join(_quadkey_to_lonlat(df["quadkey"]))
        df = df[df.tile_x.between(b["lon_min"], b["lon_max"]) & df.tile_y.between(b["lat_min"], b["lat_max"])]
    df["avg_d_mbps"] = df["avg_d_kbps"] / 1000.0
    df["avg_u_mbps"] = df["avg_u_kbps"] / 1000.0
    return df.reset_index(drop=True)


OOKLA_COLUMNS = ["quadkey", "tile_x", "tile_y", "avg_d_kbps", "avg_u_kbps", "avg_lat_ms", "tests", "devices"]


def extract_ookla_s3(year: int, quarter: int, bbox: dict | None = None, kind: str = "mobile") -> pd.DataFrame:
    """Lit directement sur S3 (bucket public ``ookla-open-data``) un trimestre Ookla et
    ne garde que les tuiles de ``bbox``. Pas de téléchargement du fichier mondial :
    on lit seulement les colonnes utiles (sans la géométrie WKT ``tile``, ~60 % du volume),
    groupe de lignes par groupe de lignes.
    """
    import pyarrow.compute as pc
    import pyarrow.fs as pafs
    import pyarrow.parquet as pq

    b = bbox or CFG["tunisia_bbox"]
    month = {1: "01", 2: "04", 3: "07", 4: "10"}[quarter]
    key = (f"ookla-open-data/parquet/performance/type={kind}/year={year}/quarter={quarter}/"
           f"{year}-{month}-01_performance_{kind}_tiles.parquet")
    s3 = pafs.S3FileSystem(anonymous=True, region="us-west-2")
    f = pq.ParquetFile(key, filesystem=s3, pre_buffer=True)
    parts = []
    for i in range(f.metadata.num_row_groups):
        t = f.read_row_group(i, columns=OOKLA_COLUMNS)
        m = pc.and_(pc.and_(pc.greater_equal(t["tile_x"], b["lon_min"]), pc.less_equal(t["tile_x"], b["lon_max"])),
                    pc.and_(pc.greater_equal(t["tile_y"], b["lat_min"]), pc.less_equal(t["tile_y"], b["lat_max"])))
        parts.append(t.filter(m).to_pandas())
    df = pd.concat(parts, ignore_index=True)
    df["avg_d_mbps"] = df["avg_d_kbps"] / 1000.0
    df["avg_u_mbps"] = df["avg_u_kbps"] / 1000.0
    df["quarter"] = f"{year}-{month}-01"
    return df
