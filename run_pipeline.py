"""Exécute les notebooks du pipeline Taghtia dans l'ordre (résultats écrits dans les notebooks).

Exemples (depuis la racine du projet, environnement .venv activé) :
    python run_pipeline.py              # tout : 01 -> 06
    python run_pipeline.py 03 04 05     # seulement certaines étapes
    python run_pipeline.py --from 04    # de l'étape 04 jusqu'à la fin

La zone d'étude est fixée par ``config.yaml -> study_area`` (« Tunisie » ou un gouvernorat).
"""
from __future__ import annotations

import argparse
import sys
import time
from pathlib import Path

import nbformat
from nbconvert.preprocessors import CellExecutionError, ExecutePreprocessor

ROOT = Path(__file__).resolve().parent
NB_DIR = ROOT / "notebooks"


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("steps", nargs="*", help="numéros d'étapes (01 … 06) ; vide = toutes")
    ap.add_argument("--from", dest="start", help="démarrer à cette étape")
    a = ap.parse_args()

    nbs = sorted(NB_DIR.glob("[0-9][0-9]_*.ipynb"))
    if a.steps:
        nbs = [n for n in nbs if n.name[:2] in {s.zfill(2) for s in a.steps}]
    if a.start:
        nbs = [n for n in nbs if n.name[:2] >= a.start.zfill(2)]
    if not nbs:
        print("aucun notebook sélectionné"); return 1

    for nb_path in nbs:
        t0 = time.time()
        print(f"▶ {nb_path.name} …", flush=True)
        nb = nbformat.read(nb_path, as_version=4)
        try:
            ExecutePreprocessor(timeout=-1, kernel_name="python3").preprocess(nb, {"metadata": {"path": str(NB_DIR)}})
        except CellExecutionError as e:
            nbformat.write(nb, nb_path)
            print(f"✖ échec dans {nb_path.name} (sortie enregistrée dans le notebook)\n{str(e)[:1500]}")
            return 1
        nbformat.write(nb, nb_path)
        print(f"✔ {nb_path.name} ({time.time() - t0:.0f} s)", flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
