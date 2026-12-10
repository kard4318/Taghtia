# Taghtia — zones blanches de la téléphonie mobile en Tunisie

Projet universitaire SIG (ArcGIS Online + apprentissage automatique).

**Objectif** : prédire la qualité du réseau mobile (surtout le **débit descendant**) pour chaque tuile
d'environ 490 m de **toute la Tunisie** (24 gouvernorats, ~700 000 tuiles), y compris les tuiles sans mesure. On classe ensuite chaque tuile en
*couverte* (≥ 20 Mbit/s), *zone grise* (5–20 Mbit/s) ou *zone blanche* (< 5 Mbit/s ou pas de couverture).
Enfin, on classe les lieux prioritaires situés dans ces zones (écoles, centres de santé, routes principales,
forêts). Les résultats seront publiés sur ArcGIS Online : cartes web, Dashboard, simulateur Experience Builder
et Survey123.

> ⚠️ Les données fournies (`Dataset/Dataset/`) sont des **KPI horaires par cellule issus de l'OSS d'un opérateur**,
> anonymisés et **sans coordonnées** ([`reports/01_data_report.md`](reports/01_data_report.md)). Comme la vraie
> correspondance n'est pas disponible, les sites OSS sont **géolocalisés de façon synthétique** (`src/taghtia/sites.py`) :
> ces positions ne servent qu'à la visualisation. Le modèle est entraîné sur des données réelles : cible Ookla,
> relief, population, occupation du sol, routes. Voir [`reports/02_pipeline_report.md`](reports/02_pipeline_report.md).

## Pipeline

| Phase | Contenu | Notebook / module | État |
|---|---|---|---|
| 0 | Exploration des KPI OSS bruts | `01_exploration.ipynb`, `io.py`, `cleaning.py` | ✅ |
| 1 | Données ouvertes : Ookla (4 trimestres, lecture S3), limites geoBoundaries, WorldPop, OSM Geofabrik, MNT Copernicus et WorldCover (lecture à distance) | `io.py`, `features.py` | ✅ (OpenCelliD intégré ; VIIRS : compte requis) |
| 2 | Préparation : cible Ookla par tuile, statistiques par gouvernorat, choix de la zone pilote, sites synthétiques | `02_preparation.ipynb`, `sites.py` | ✅ |
| 3 | Grille Ookla z16 et variables par tuile, gouvernorat par gouvernorat (cache `data/processed/gov/`) | `03_features.ipynb`, `national.py`, `grid.py`, `features.py` | ✅ |
| 4 | Forêt aléatoire, validation croisée spatiale, prédiction, classification blanche / grise / couverte | `04_model.ipynb`, `model.py` | ✅ |
| 5 | Score de priorité des lieux (écoles, santé, routes, forêts), checklist terrain et formulaire Survey123 | `05_scoring_places.ipynb`, `scoring.py`, `survey.py` | ✅ |
| 6 | Publication ArcGIS Online (cartes web, Dashboard, Experience Builder) | `arcgis/README.md`, `outputs/` | ⏳ manuel |
| 7 | Validation terrain (Survey123) et itération du modèle | `arcgis/` | ⏳ |

### Zone d'étude

`config.yaml → study_area` : `Tunisie` (par défaut, 24 gouvernorats) ou le nom d'un gouvernorat (par exemple `Nabeul`) pour
une analyse locale plus rapide. Les fichiers produits portent le nom de la zone (`*_tunisie.*`, `*_nabeul.*`).
Le premier calcul national télécharge les rasters (MNT, WorldCover) gouvernorat par gouvernorat ; les suivants
réutilisent le cache.

### OpenCelliD

L'export Tunisie (`605.csv.gz`, 2 908 cellules) est dans `data/external/opencellid/` et utilisé par les notebooks 02 → 05 :
positions réelles de l'opérateur pour les sites OSS (complétées par des positions synthétiques), et antennes réelles de tous
les opérateurs pour les variables du modèle. Pour une version plus récente : remplacer le fichier et relancer 02 → 05.

## Arborescence

```
Taghtia/
├── Dataset/Dataset/          # fichiers bruts OSS (4G 5,7 Go, 5G 0,76 Go) — jamais modifiés
├── data/
│   ├── external/             # données ouvertes : ookla/ boundaries/ worldpop/ osm/ opencellid/ (+ dem/ viirs/ worldcover/ réservés)
│   ├── interim/              # cells_*.parquet, ookla_tiles_tun.parquet, antenna_positions.*, sites_oss_synthetic.parquet, rasters/
│   └── processed/            # grille finale avec variables et prédictions
├── notebooks/                # 01 à 05, tous exécutables
├── src/taghtia/              # config, io, cleaning, sites, grid, features, model, scoring
├── arcgis/                   # projet Pro et notes de publication AGOL
├── reports/                  # 01_data_report.md, figures/, tables/
├── outputs/                  # couches prêtes pour ArcGIS Online
├── config.yaml               # paramètres éditables (seuils, CRS, zone pilote…)
└── requirements.txt
```

## Installation et exécution

```powershell
py -3.12 -m venv .venv
.venv\Scripts\python -m pip install -r requirements.txt

# Rejouer le pipeline (01 : ~15 min ; 02 : ~3 min ; 03-05 : ~5 min ; téléchargements la 1re fois)
cd notebooks
foreach ($nb in "01_exploration","02_preparation","03_features","04_model","05_scoring_places") {
  ..\.venv\Scripts\jupyter nbconvert --to notebook --execute --inplace --ExecutePreprocessor.timeout=-1 "$nb.ipynb"
}
```

Lecture rapide en Python :

```python
import sys; sys.path.insert(0, "src")
from taghtia.io import iter_kpi_chunks, read_kpi_sample
from taghtia.cleaning import clean_chunk
df = read_kpi_sample("4G", nrows=100_000)          # aperçu
for chunk in iter_kpi_chunks("5G"):                # fichier complet, par morceaux
    chunk = clean_chunk(chunk, "5G")
```

Tous les paramètres (chemins, seuils 5 / 20 Mbit/s, CRS, taille de maille, gouvernorat pilote) sont dans
`config.yaml`.
