# 02 — Pipeline complet : données ouvertes, sites synthétiques, modèle, lieux prioritaires

*Projet Taghtia — 10/12/2026. Notebooks `02_preparation` → `05_scoring_places` ; tables dans `reports/tables/`,
figures dans `reports/figures/`, couches ArcGIS dans `outputs/`.*

## 1. En bref

- **Cible** : débit DL **Ookla Open Data** (tuiles mobiles zoom 16, 4 trimestres de 2025 T4 à 2026 T3) :
  17 105 tuiles mesurées en Tunisie.
- **Zone pilote : Nabeul** (12 166 tuiles, 2 827 km², 1 699 tuiles mesurées). C'est le meilleur compromis entre
  volume de mesures et part de tuiles faibles (42 %).
- **Sites OSS** : géolocalisation **synthétique** (pas de coordonnées dans les données, pas de correspondance disponible).
  Les KPI sont réels mais les positions sont fictives : elles servent **uniquement à la visualisation**.
- **Modèle** : forêts aléatoires sur des données réelles seulement (relief, population, occupation du sol, routes), validées par blocs spatiaux.
  - Classifieur : AUC 0,80 pour « zone blanche », 0,75 pour « couverture faible ».
  - Régression du débit : R²(log) 0,29.
  - Les antennes réelles OpenCelliD (2 908 cellules) ont été testées : elles n'améliorent pas le modèle (§6).
- **Résultat Nabeul** :
  - 71,9 % de la population en zone couverte, 26,9 % en zone grise, 1,2 % en zone blanche ;
  - lieux en zone blanche ou grise : 32 écoles, 9 établissements de santé, 187 tronçons de routes principales et 35 forêts.

- **Extension à toute la Tunisie** (§11) : 611 966 tuiles sur les 24 gouvernorats, modèle national entraîné sur 9 426 tuiles
  Ookla (AUC 0,79 « zone blanche », 0,76 « faible »). **80,5 % de la population en zone couverte, 18,1 % en zone grise, 1,3 % en
  zone blanche** ; 824 écoles et 171 structures de santé en zone faible. 64 % du territoire (désert, zones sans habitant ni route)
  est marqué « non évalué ».

## 2. Données ouvertes intégrées

| Source | Contenu | Accès | Emplacement |
|---|---|---|---|
| Ookla Open Data (mobile) | débit DL/UL, latence, nb de tests par tuile z16, 4 trimestres | S3 public, lecture des seules colonnes utiles (`io.extract_ookla_s3`) | `data/external/ookla/` |
| geoBoundaries (OSM) | frontière + 24 gouvernorats (ODbL) | API publique | `data/external/boundaries/` |
| WorldPop 2020 | population 1 km (UN-adj.) et 100 m (constrained) | téléchargement | `data/external/worldpop/` |
| OpenStreetMap (Geofabrik) | routes, écoles, santé, forêts, pylônes télécom | `tunisia-latest.osm.pbf` (85 Mo) | `data/external/osm/` |
| Copernicus DEM GLO-30 | altitude 30 m | COG S3 public, fenêtre pilote seulement | `data/interim/rasters/` |
| ESA WorldCover 2021 | occupation du sol 10 m (rééchantillonnée à 20 m) | COG S3 public, fenêtre pilote | `data/interim/rasters/` |
| OpenCelliD | 2 908 cellules (GSM/UMTS/LTE, 3 opérateurs), positions estimées à partir des mesures des utilisateurs | export Tunisie `605.csv.gz` | `data/external/opencellid/` |
| VIIRS | lumières nocturnes | **compte EOG/NASA requis — non intégré** | — |

## 3. Ookla et choix de la zone pilote

| Trimestre | Tuiles | Tests | Débit DL médian (Mbit/s) |
|---|---|---|---|
| 2025 T4 | 8 839 | 57 328 | 36,4 |
| 2026 T1 | 8 767 | 57 197 | 36,4 |
| 2026 T2 | 9 445 | 62 474 | 38,6 |
| 2026 T3 | 9 487 | 60 321 | 32,8 |

Tuiles agrégées sur 4 trimestres (moyenne pondérée par les tests) : 17 105 tuiles, dont 10,6 % < 5 Mbit/s et
23,6 % entre 5 et 20 Mbit/s (`06_ookla_carte_tunisie.png`). Les mesures couvrent surtout le littoral et les villes :
61,6 % de la surface de Tunis est mesurée, contre 0,2 % de celle de Tataouine.

**Score pilote** : moyenne du rang du nombre de tuiles mesurées et du rang de la part de tuiles faibles (`ookla_par_gouvernorat.csv`).

| Gouvernorat | Tuiles | Tests | Débit médian | % blanche | % grise | Score |
|---|---|---|---|---|---|---|
| **Nabeul** | 1 683 | 20 791 | 26,1 | 13,3 | 28,6 | 0,875 |
| Mahdia | 908 | 9 004 | 26,1 | 14,3 | 30,4 | 0,875 |
| Sidi Bouzid | 713 | 3 929 | 19,5 | 21,9 | 28,9 | 0,812 |
| Médenine | 1 485 | 11 519 | 30,8 | 10,1 | 25,9 | 0,771 |
| Jendouba | 816 | 7 656 | 28,8 | 12,1 | 26,2 | 0,729 |

Nabeul est à égalité avec Mahdia, avec deux fois plus de mesures ; il combine littoral urbain, intérieur agricole, relief
(Cap Bon) et forêts. Il remplace la suggestion initiale (Jendouba), qui reste une bonne alternative « forêts / montagne ».
Pour changer de zone, modifier `config.yaml → pilot_area.governorate` puis relancer les notebooks 03 à 05.

## 4. Géolocalisation synthétique des sites OSS (`src/taghtia/sites.py`)

1. **Positions candidates** : les **552 sites LTE réels** d'un opérateur OpenCelliD (MNC 02, cellules regroupées par eNB),
   complétés par **2 271 positions tirées selon la population WorldPop** (probabilité ∝ population^0,9, 300 m minimum entre deux
   sites), car OpenCelliD ne recense qu'une partie des sites.
   - **L'opérateur des fichiers OSS est inconnu** (noms anonymisés). `mnc: auto` choisit le MNC dont le nombre d'eNB est le plus
     proche du nombre de sites OSS (2 823). Si l'opérateur est connu, fixer `synthetic_sites.mnc` dans `config.yaml`
     (correspondance MNC ↔ opérateur à vérifier).
   - Sans OpenCelliD, le pipeline se rabat sur les 174 pylônes OSM et des positions tirées selon la population.

   Calibrage : avec l'exposant 0,9, la part de sites par gouvernorat suit la part de population (corrélation ≈ 0,9), avec un minimum de couverture rurale.
2. **Affectation optimale** (algorithme hongrois) : les sites OSS les plus chargés vont aux positions les plus peuplées, avec un nombre de
   cellules comparable. Les sites 5G vont de préférence sur les positions avec NR. Un bruit contrôlé (`rank_noise = 0.15`) évite un
   appariement parfait irréaliste : la corrélation de Spearman trafic ↔ population vaut 0,89 en 4G et 0,79 en 5G.
3. **Traçabilité** : chaque site porte `coord_source` (`synthetique_opencellid_mnc2_population`) et `position_source`
   (`opencellid_mnc2` / `synthetique_population`). Même sur une position OpenCelliD réelle, **l'identité du site OSS reste inventée**. Sortie : `outputs/sites_oss_kpi_SYNTHETIQUE.gpkg` (`07_sites_synthetiques.png`).

**Contrôle** : le débit OSS d'un site n'est pas corrélé au débit Ookla mesuré autour de sa position synthétique
(Spearman −0,07). C'est attendu : l'affectation ne contient aucune information spatiale réelle. **Ces positions ne doivent donc pas
servir de variables au modèle**, et elles n'en servent pas.

## 5. Variables par tuile (Nabeul, `03_features.ipynb`, `08_variables_nabeul.png`)

| Groupe | Variables | Source |
|---|---|---|
| Relief | `elev_mean`, `elev_std`, `slope_mean` | Copernicus DEM 30 m |
| Population | `pop`, `pop_density_km2` | WorldPop 100 m |
| Occupation du sol | `lc_<classe>_pct` (arbres, cultures, bâti…) | ESA WorldCover 10 m |
| Routes | `road_km_per_km2`, `main_road_km_per_km2` | OSM |
| Antennes réelles | `dist_real_m`, `n_real_2km/5km`, `n_visible_real` (ligne de vue MNT, antenne 30 m, récepteur 1,5 m, < 15 km) | OpenCelliD (tous opérateurs) + pylônes OSM : 2 126 positions en Tunisie, 1 037 dans la zone pilote élargie |
| Antennes (sites OSS) | `dist_site_m`, `n_site_*`, `n_visible_site` | positions partiellement synthétiques |
| Cible | `avg_d_mbps`, `tests` | Ookla (jointure directe par quadkey) |

## 6. Modèle (`04_model.ipynb`)

**Choix méthodologiques** :
- **Entraînement sur les tuiles avec au moins 3 tests (919 sur 1 699).** Une tuile à 1 test est très bruitée : la part de « zone blanche »
  passe de 13,2 % (toutes les tuiles) à 5,5 % (au moins 3 tests). Beaucoup de tuiles « blanches » sont donc des mesures isolées.
- **Classifieur** (forêt aléatoire, classes équilibrées) pour la classe de couverture. La régression écrasait les extrêmes et ne prédisait
  **jamais** « zone blanche » (0 % de rappel en validation).
- **Seuils de décision calibrés** sur la prévalence observée (`model.fit_thresholds`). Avec l'argmax équilibré, seules 5 % des tuiles de Nabeul
  étaient « couvertes », ce qui est irréaliste.
- **Validation croisée spatiale** par blocs de 5 km (110 blocs, 5 plis). Les variables de voisinage (débit des tuiles mesurées proches,
  recalculé par pli) ont été testées et **écartées** : elles n'améliorent pas le score.

**Validation croisée spatiale** (`cv_spatiale_nabeul.csv`) :

| Jeu de variables | R² (log) | MAE (Mbit/s) | AUC blanche | AUC faible | Rappel faible | Éligible |
|---|---|---|---|---|---|---|
| **A — environnement** | 0,294 | 28,3 | 0,797 | 0,752 | 0,779 | ✅ retenu |
| B — + antennes réelles (OpenCelliD + OSM) | 0,291 | 28,5 | 0,790 | 0,746 | 0,760 | ✅ |
| C — + positions des sites OSS | 0,304 | 28,3 | 0,789 | 0,755 | 0,783 | ❌ (positions synthétiques) |

**Effet d'OpenCelliD** : les variables d'antennes réelles **n'améliorent pas** le modèle (B ≈ A, légèrement en dessous). Le
modèle retenu reste A, et les cartes et classements sont inchangés. Explications probables :
- OpenCelliD est dense là où les utilisateurs sont nombreux, c'est-à-dire là où se trouvent déjà le bâti et les routes : l'information
  est redondante avec A ;
- les positions OpenCelliD sont des barycentres de mesures (erreur de quelques centaines de mètres) ;
- l'inventaire est incomplet dans l'intérieur rural, justement là où sont les zones faibles.

Un inventaire officiel des sites (régulateur ou opérateur) serait nécessaire pour que ces variables apportent un gain.

**Matrice de confusion** (seuils calibrés, hors-pli, % par classe observée) :

| Observé \ prédit | couvert | zone grise | zone blanche |
|---|---|---|---|
| couvert | **79,4** | 18,3 | 2,3 |
| zone grise | 57,1 | **30,2** | 12,7 |
| zone blanche | 27,5 | 54,9 | **17,6** |

72,5 % des tuiles observées « blanches » sont prédites faibles (grise ou blanche). Exactitude globale 0,65 ; exactitude équilibrée 0,42
(0,48 avec l'argmax, mais au prix de prévalences irréalistes). Variables les plus importantes : part de bâti, routes principales,
altitude, cultures, densité routière, population.

**Prédiction Nabeul** (`classes_couverture_nabeul.csv`, `09_prediction_nabeul.png`) :

| Classe | Tuiles | % tuiles | Population | % population |
|---|---|---|---|---|
| couvert | 1 523 | 12,5 | 421 961 | 71,9 |
| zone grise | 8 626 | 70,9 | 157 978 | 26,9 |
| zone blanche | 2 017 | 16,6 | 6 868 | 1,2 |

La population couverte se concentre sur le littoral (Nabeul–Hammamet, Kélibia, Menzel Temime). L'intérieur agricole et le
nord du Cap Bon sont en zone grise, avec des poches de zone blanche.

## 7. Lieux prioritaires (`05_scoring_places.ipynb`, `10_lieux_prioritaires_nabeul.png`)

Score = poids du type (santé 1,5 ; école 1,0 ; route 0,8 ; forêt 0,6) × sévérité (blanche 1, grise 0,5) ×
(1 + log10(population à < 2 km, ou taille en zone faible)).

| Type | Zone blanche | Zone grise | Couvert | Total |
|---|---|---|---|---|
| Écoles | 4 | 28 | 115 | 147 |
| Santé | 1 | 8 | 157 | 166 |
| Routes principales (tronçons) | 11 | 176 | 960 | 1 147 |
| Forêts | 4 | 31 | 16 | 51 |

Top 5 (`top_lieux_prioritaires_nabeul.csv`) :
1. Polyclinique du Cap Bon (zone blanche) ;
2. Collège de Haouaria (zone blanche) ;
3. Collège de Bou Argoub (zone blanche) ;
4. Lycée de Bou Argoub (zone blanche) ;
5. Hôpital de Haouaria (zone grise).

⚠️ Cette liste est une **liste de candidats à vérifier sur le terrain** (Survey123), pas un constat : le classifieur
a une AUC de 0,75–0,80. La Polyclinique du Cap Bon, en zone urbaine, est un cas typique à contrôler en priorité.

## 8. Couches pour ArcGIS Online (`outputs/`)

| Fichier | Contenu |
|---|---|
| `tiles_predictions_nabeul.gpkg` | 12 166 tuiles : `coverage_class`, `p_blanche`, `p_grise`, `p_couvert`, `p_faible`, `dl_mbps_pred`, `dl_mbps_ookla`, `tests`, `pop` |
| `priority_places_nabeul.gpkg` | couches `_points` (écoles, santé), `_lignes` (routes), `_polygones` (forêts) avec `priority_score`, `rank_global` |
| `sites_oss_kpi_SYNTHETIQUE.gpkg` | KPI OSS par site, **positions synthétiques** (démonstration uniquement) |
| `checklist_terrain_nabeul.csv` | 40 lieux à vérifier (codes `NAB-xx`, coordonnées, lien Google Maps) pour Survey123 |

Note pour les fenêtres contextuelles : `coverage_class` vient du classifieur et `dl_mbps_pred` de la régression. Les deux
peuvent légèrement diverger (par exemple « zone blanche » avec 20 Mbit/s estimés). Afficher la classe et la probabilité
`p_faible` comme information principale, et le débit comme indication.

## 9. Limites

1. **Inventaire des antennes partiel.** OpenCelliD est intégré mais n'apporte pas de gain (§6). La règle « aucune antenne visible
   ni à < 10 km → zone blanche » reste désactivée (`model.no_signal_rule`), car un inventaire partiel créerait de fausses zones blanches.
2. **Biais de sélection Ookla** : les tests ont lieu là où il y a des utilisateurs, donc souvent du réseau. Les vraies zones sans signal
   sont sous-représentées dans la cible.
3. **Bruit de mesure** : Ookla mélange appareils, forfaits et usages intérieur/extérieur ; 46 % des tuiles mesurées de Nabeul ont moins de 3 tests.
4. **Résolution de la population** : WorldPop « constrained » met 0 hors des zones bâties. Les tuiles rurales ont donc souvent une population nulle.
5. **Pas de lumières nocturnes** (VIIRS : compte requis).

## 10. Prochaines étapes

1. **Survey123** : publier `arcgis/survey123/taghtia_terrain_nabeul.xlsx` et mesurer les 40 lieux de
   `outputs/checklist_terrain_nabeul.csv` (protocole dans `arcgis/README.md`). C'est la validation indépendante du modèle.
2. **Opérateur des fichiers OSS** : s'il est connu, fixer `synthetic_sites.mnc` dans `config.yaml` et relancer 02.
3. **ArcGIS Online** : publier les trois GeoPackage (voir `arcgis/README.md`) et construire le Dashboard.
4. Optionnel : étendre à Jendouba (forêts / montagne) en changeant `pilot_area.governorate`.

## 11. Extension à toute la Tunisie (`study_area: Tunisie`)

Les notebooks 03 → 05 tournent désormais sur les **24 gouvernorats** (`config.yaml → study_area`, `src/taghtia/national.py`).
Les variables sont calculées gouvernorat par gouvernorat, avec un cache dans `data/processed/gov/` : environ 32 min au premier
calcul, quelques secondes ensuite.

**Différences avec le pilote Nabeul** :
- pas de visibilité des antennes sur le MNT (trop coûteuse à cette échelle, sans gain mesuré) ;
- antennes réelles = distance et nombre d'antennes OpenCelliD/OSM à 2 et 5 km ;
- doublons OSM supprimés (même établissement saisi deux fois).

**Données** : 611 966 tuiles z16, dont 17 105 mesurées par Ookla (2,8 %) et 9 426 avec au moins 3 tests (entraînement).
La part mesurée va de 59 % à Tunis à 0,2 % à Tataouine (`tuiles_par_gouvernorat_tunisie.csv`).

**Validation croisée spatiale** (blocs de 5 km, 1 333 blocs, `cv_spatiale_tunisie.csv`) :

| Jeu de variables | R² (log) | MAE (Mbit/s) | AUC blanche | AUC faible | Rappel faible |
|---|---|---|---|---|---|
| A — environnement | 0,231 | 32,9 | 0,793 | 0,756 | 0,723 |
| **B — + antennes réelles** (retenu) | 0,233 | 32,9 | 0,793 | 0,759 | 0,726 |

Au niveau national, les antennes réelles apportent un gain très faible mais positif. Le jeu B est donc retenu.

**Matrice de confusion** (seuils calibrés, hors-pli, % par classe observée) :

| Observé \ prédit | couvert | zone grise | zone blanche |
|---|---|---|---|
| couvert | **84,4** | 13,3 | 2,3 |
| zone grise | 58,0 | **35,2** | 6,8 |
| zone blanche | 32,2 | 52,6 | **15,2** |

**Domaine d'application** : 64,1 % des tuiles n'ont ni population, ni route, ni mesure (Sahara, montagnes vides), et presque
aucune tuile d'entraînement ne leur ressemble. Leur prédiction serait une extrapolation. Elles sont donc classées
**« non évaluée (inhabitée) »** (`classe_affichage`, `zone_evaluee`) et exclues des pourcentages de surface. La classe brute
du modèle reste disponible dans `coverage_class`.

**Résultat national** (`classes_couverture_tunisie.csv`, `09_prediction_tunisie.png`) :

| Classe | Tuiles | % tuiles | Population | % population |
|---|---|---|---|---|
| couvert | 49 271 | 8,1 | 6 601 044 | 80,5 |
| zone grise | 131 823 | 21,5 | 1 487 159 | 18,1 |
| zone blanche | 38 775 | 6,3 | 109 303 | 1,3 |
| non évaluée (inhabitée) | 392 097 | 64,1 | 0 | 0 |

**Par gouvernorat** (`couverture_par_gouvernorat_tunisie.csv`, `11_gouvernorats_tunisie.png`) :
- part de population en zone faible la plus élevée : Zaghouan (37 %), Mahdia (34 %), Siliana (33 %), Jendouba et Médenine (32 %), Kairouan (30 %) ;
- la plus faible : Tunis (4 %), Kébili (4 %), Tozeur (6 %), Ariana (8 %).

Le centre-ouest et le Sahel intérieur (Sidi Bouzid, Kairouan, Mahdia) concentrent les surfaces habitées en zone blanche.

**Lieux** (`lieux_par_classe_tunisie.csv`, `lieux_par_gouvernorat_tunisie.csv`, `10_lieux_prioritaires_tunisie.png`) :

| Type | Zone blanche | Zone grise | Couvert | Total |
|---|---|---|---|---|
| Écoles | 120 | 704 | 2 469 | 3 293 |
| Santé | 22 | 149 | 1 547 | 1 718 |
| Routes principales (tronçons) | 289 | 3 060 | 12 326 | 15 675 |
| Forêts | 46 | 513 | 595 | 1 154 |

Le plus d'écoles en zone faible : Sfax (140), Kairouan (99), Sidi Bouzid (87), Mahdia (79), Kasserine (57).

**Classements** :
- top national : `top_lieux_prioritaires_tunisie.csv` ;
- top 5 par gouvernorat : `top5_par_gouvernorat_tunisie.csv`.

**Terrain** :
- `outputs/checklist_terrain_tunisie.csv` : 116 lieux, 3 écoles ou structures de santé, 1 route et 1 forêt par gouvernorat ;
- `arcgis/survey123/taghtia_terrain_tunisie.xlsx` : formulaire Survey123 (choix du gouvernorat, puis du lieu).

⚠️ Certaines prédictions urbaines sont suspectes (par exemple « Lycée Pilote de Kairouan » en zone blanche). Le modèle
explique environ 23 % de la variance du débit : le classement sert à **choisir où mesurer**, pas à conclure.

**Couches ArcGIS** :

| Fichier | Contenu |
|---|---|
| `tiles_predictions_tunisie.gpkg` | 611 966 tuiles (244 Mo) |
| `couverture_gouvernorats_tunisie.gpkg` | 24 polygones : % de population et de surface en zone faible ou blanche, débits médians |
| `priority_places_tunisie.gpkg` | couches points, lignes et polygones, avec `governorate` et `rank_in_governorate` |
