# Taghtia — zones blanches de la téléphonie mobile en Tunisie.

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

**Pour la soutenance** : [`reports/03_guide_presentation.md`](reports/03_guide_presentation.md) explique l'origine des données,
le modèle d'IA (forêts aléatoires), la validation, les résultats, les limites, un plan de diapositives et les questions probables.

## Pipeline

| Phase | Contenu | Notebook / module | État |
|---|---|---|---|
| 0 | Exploration des KPI OSS bruts | `01_exploration.ipynb`, `io.py`, `cleaning.py` | ✅ |
| 1 | Données ouvertes : Ookla (4 trimestres, lecture S3), limites geoBoundaries, WorldPop, OSM Geofabrik, MNT Copernicus et WorldCover (lecture à distance) | `io.py`, `features.py` | ✅ (OpenCelliD intégré ; VIIRS : compte requis) |
| 2 | Préparation : cible Ookla par tuile, statistiques par gouvernorat, choix de la zone pilote, sites synthétiques | `02_preparation.ipynb`, `sites.py` | ✅ |
| 3 | Grille Ookla z16 et variables par tuile, gouvernorat par gouvernorat (cache `data/processed/gov/`) | `03_features.ipynb`, `national.py`, `grid.py`, `features.py` | ✅ |
| 4 | Forêts aléatoires (classifieur + régression), validation croisée spatiale, explicabilité, prédiction nationale, sauvegarde du modèle (`models/`) | `04_model.ipynb`, `model.py` | ✅ |
| 5 | Score de priorité des lieux (écoles, santé, routes, forêts), checklist terrain et formulaire Survey123 | `05_scoring_places.ipynb`, `scoring.py`, `survey.py` | ✅ |
| 6 | Publication ArcGIS Online (cartes web, Dashboard, Experience Builder) | `arcgis/README.md`, `outputs/` | ⏳ manuel |
| 7 | Validation terrain : comparaison mesures Survey123 ↔ prédictions | `06_validation_terrain.ipynb`, `validation.py` | ✅ code prêt, ⏳ mesures |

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
│   ├── external/             # données ouvertes : ookla/ boundaries/ worldpop/ osm/ opencellid/ survey123/ …
│   ├── interim/              # parquet intermédiaires, antennes, rasters/ (cache)
│   └── processed/            # gov/ (cache par gouvernorat), variables et prédictions par tuile
├── notebooks/                # 01 à 06, tous exécutables (run_pipeline.py)
├── src/taghtia/              # config, io, cleaning, sites, grid, features, national, model, scoring, survey, validation
├── models/                   # modèle entraîné (.joblib, non versionné) + fiche .json
├── tests/                    # tests unitaires (pytest)
├── arcgis/                   # notes de publication ArcGIS Online, formulaires Survey123
├── reports/                  # rapports 01-03, figures/, tables/
├── outputs/                  # couches prêtes pour ArcGIS Online
├── run_pipeline.py           # exécute les notebooks dans l'ordre
├── config.yaml               # paramètres éditables (seuils, CRS, zone d'étude…)
└── requirements.txt
```

## Installation et exécution

```powershell
py -3.12 -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt

python run_pipeline.py            # tout le pipeline (01 -> 06) ; ~1 h la 1re fois (téléchargements)
python run_pipeline.py 04 05      # seulement certaines étapes
python run_pipeline.py --from 03  # de l'étape 03 à la fin
python -m pytest -q               # tests unitaires (tests/)
```

Réutiliser le modèle entraîné sans réentraîner :

```python
import sys; sys.path.insert(0, "src")
import pandas as pd
from taghtia import model
bundle = model.load_bundle("models/taghtia_rf_tunisie.joblib")      # fiche lisible : models/taghtia_rf_tunisie.json
T = pd.read_parquet("data/processed/tiles_features_tunisie.parquet")
pred = model.predict_with_bundle(bundle, T)                         # classe, probabilités, débit estimé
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

Tous les paramètres (chemins, seuils 5 / 20 Mbit/s, CRS, zone d'étude, gouvernorat pilote) sont dans
`config.yaml`.
