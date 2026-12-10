"""Configuration centrale du projet Taghtia.

Lit ``config.yaml`` à la racine du projet et expose des chemins absolus
(``pathlib.Path``) et les paramètres (CRS, seuils, zone pilote...).

Usage::

    from taghtia.config import CFG, PATHS
    PATHS.raw_4g            # Path vers le CSV 4G brut
    CFG["thresholds"]       # dict des seuils de débit
"""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

import yaml

PROJECT_ROOT = Path(__file__).resolve().parents[2]
CONFIG_FILE = PROJECT_ROOT / "config.yaml"


def load_config(path: Path | str = CONFIG_FILE) -> dict:
    """Charge le fichier YAML de configuration et le renvoie sous forme de dict."""
    with open(path, encoding="utf-8") as f:
        return yaml.safe_load(f)


CFG: dict = load_config()


@dataclass(frozen=True)
class Paths:
    root: Path
    raw_dir: Path
    raw_4g: Path
    raw_5g: Path
    external: Path
    interim: Path
    processed: Path
    figures: Path
    outputs: Path

    def ensure(self) -> None:
        """Crée les dossiers de sortie s'ils n'existent pas (jamais le dossier brut)."""
        for p in (self.external, self.interim, self.processed, self.figures, self.outputs):
            p.mkdir(parents=True, exist_ok=True)


def _build_paths(cfg: dict, root: Path = PROJECT_ROOT) -> Paths:
    p = cfg["paths"]
    raw_dir = root / p["raw_dir"]
    return Paths(
        root=root,
        raw_dir=raw_dir,
        raw_4g=raw_dir / p["raw_4g"],
        raw_5g=raw_dir / p["raw_5g"],
        external=root / p["external_dir"],
        interim=root / p["interim_dir"],
        processed=root / p["processed_dir"],
        figures=root / p["figures_dir"],
        outputs=root / p["outputs_dir"],
    )


PATHS: Paths = _build_paths(CFG)

# Raccourcis fréquemment utilisés
CRS_GEO: str = CFG["crs"]["geographic"]
CRS_PROJ: str = CFG["crs"]["projected"]
TUNISIA_BBOX: dict = CFG["tunisia_bbox"]
THRESHOLDS: dict = CFG["thresholds"]
GRID: dict = CFG["grid"]
PILOT_AREA: dict = CFG["pilot_area"]
