# 03 — Guide de présentation : données, modèle d'IA, méthode, résultats

*Projet Taghtia — document de synthèse pour la soutenance. Chiffres : exécution nationale du 10/12/2026
(`study_area: Tunisie`). Détails techniques : `01_data_report.md` (données OSS) et `02_pipeline_report.md` (pipeline).*

---

## 1. Le projet en une phrase

> **Taghtia estime, pour chaque carré d'environ 500 m de la Tunisie, la qualité du réseau mobile (zone blanche, grise ou
> couverte), puis classe les écoles, centres de santé, routes et forêts mal couverts, pour savoir où agir en priorité.**

*Zone blanche* : débit descendant < 5 Mbit/s ou pas de réseau. *Zone grise* : 5 à 20 Mbit/s. *Couvert* : ≥ 20 Mbit/s.

---

## 2. Vue d'ensemble

```mermaid
flowchart LR
    subgraph Données
      A[Mesures de débit<br/>Ookla Open Data] 
      B[Relief<br/>Copernicus DEM]
      C[Population<br/>WorldPop]
      D[Occupation du sol<br/>ESA WorldCover]
      E[Routes, écoles, santé, forêts<br/>OpenStreetMap]
      F[Antennes<br/>OpenCelliD + OSM]
      G[KPI OSS opérateur<br/>fichiers fournis]
    end
    A --> H[Grille de 611 966 tuiles<br/>~490 m]
    B --> H
    C --> H
    D --> H
    E --> H
    F --> H
    H --> I[IA : forêts aléatoires<br/>entraînées sur 9 426 tuiles mesurées]
    I --> J[Carte nationale<br/>blanche / grise / couverte]
    J --> K[Score de priorité<br/>écoles, santé, routes, forêts]
    K --> L[ArcGIS Online<br/>carte, Dashboard, Survey123]
    L --> M[Mesures terrain] --> N[Validation du modèle]
    G -. positions synthétiques,<br/>visualisation seulement .-> L
```

---

## 3. D'où viennent les données ?

| # | Donnée | Producteur | Ce que c'est | Rôle dans le projet | Accès | Licence |
|---|---|---|---|---|---|---|
| 1 | **KPI OSS 4G/5G** | opérateur (fichiers fournis) | compteurs réseau horaires par cellule, 21/03 → 20/04/2026 : 16 M lignes 4G (2 823 sites, 30 062 cellules), 1,9 M lignes 5G (1 121 sites) | exploration, indicateurs de qualité ; **pas de coordonnées** → sites placés de façon synthétique, **visualisation uniquement** | fournis (`Dataset/`) | confidentiel |
| 2 | **Ookla Open Data** (Speedtest) | Ookla | débit moyen, latence et nombre de tests par tuile de ~490 m, mesurés par les utilisateurs de Speedtest ; 4 trimestres (2025 T4 → 2026 T3) | **cible du modèle** (ce que l'IA apprend à prédire) : 17 105 tuiles mesurées en Tunisie | téléchargement public (AWS S3) | CC BY-NC-SA 4.0 |
| 3 | **Copernicus DEM GLO-30** | ESA / Union européenne | altitude au pas de 30 m | relief : altitude, pente, rugosité (les montagnes bloquent le signal) | public (AWS S3) | licence Copernicus (libre) |
| 4 | **WorldPop 2020** | Université de Southampton | population estimée par carré de 100 m | population par tuile (les opérateurs couvrent là où il y a des clients) | public | CC BY 4.0 |
| 5 | **ESA WorldCover 2021** | Agence spatiale européenne | occupation du sol à 10 m (bâti, cultures, arbres, sol nu…) depuis les satellites Sentinel | type de terrain par tuile | public (AWS S3) | CC BY 4.0 |
| 6 | **OpenStreetMap** | communauté OSM (Geofabrik) | routes, écoles, établissements de santé, forêts, pylônes télécom | densité routière (variables) et **lieux à prioriser** | public | ODbL |
| 7 | **OpenCelliD** | Unwired Labs (participatif) | 2 908 cellules mobiles (2G/3G/4G) des 3 opérateurs, positions estimées à partir des téléphones | distance et nombre d'antennes réelles autour de chaque tuile | export Tunisie (`605.csv.gz`) | CC BY-SA 4.0 |
| 8 | **geoBoundaries** | William & Mary (source OSM) | limites du pays et des 24 gouvernorats | découpage, statistiques par gouvernorat | public | ODbL |

**Pourquoi Ookla comme cible ?** C'est la seule source ouverte qui donne une **mesure réelle de débit localisée** sur
tout le pays. Les KPI OSS fournis sont plus riches, mais anonymisés et sans coordonnées : on ne sait pas *où* ils sont mesurés.

---

## 4. Y a-t-il une IA ? Oui : de l'apprentissage automatique supervisé

### Ce que ce n'est pas
Ce n'est **pas** un modèle génératif (pas de ChatGPT), ni un réseau de neurones. C'est de l'**apprentissage automatique
classique sur données tabulaires**, la méthode adaptée à ce problème.

### Le modèle : une forêt aléatoire (*Random Forest*)
* Un **arbre de décision** pose une suite de questions : « la tuile a-t-elle plus de 5 % de bâti ? », « est-elle à plus de
  10 km d'une antenne ? », « l'altitude dépasse-t-elle 600 m ? »… et aboutit à une réponse.
* Une **forêt aléatoire**, c'est **400 arbres**, chacun entraîné sur un échantillon différent des données et des variables.
  La prédiction finale est le **vote** (ou la moyenne) des 400 arbres. C'est plus robuste qu'un arbre seul.
* Bibliothèque : **scikit-learn** (Python). Entraînement en environ 1 minute sur un PC portable, sans GPU.

**Pourquoi ce choix ?** Données tabulaires (19 variables par tuile), relations non linéaires (l'effet de la distance à
une antenne n'est pas une droite), peu de données d'entraînement (9 426 tuiles), besoin d'**expliquer** les décisions.

### Deux modèles complémentaires
| Modèle | Question | Sortie |
|---|---|---|
| **Classifieur** (`RandomForestClassifier`) | « cette tuile est-elle en zone blanche, grise ou couverte ? » | 3 probabilités (`p_blanche`, `p_grise`, `p_couvert`) → classe |
| **Régression** (`RandomForestRegressor`) | « quel débit dans cette tuile ? » | débit estimé en Mbit/s |

### Ce que le modèle « voit » (19 variables par tuile)
| Famille | Variables | Source |
|---|---|---|
| Relief | altitude moyenne, variabilité du relief, pente | Copernicus DEM |
| Population | population, densité | WorldPop |
| Occupation du sol | % bâti, cultures, arbres, arbustes, prairie, sol nu, eau, zone humide | ESA WorldCover |
| Routes | km de routes par km², km de routes principales par km² | OpenStreetMap |
| Antennes réelles | distance à la 1re et à la 2e antenne, nombre d'antennes à < 2 km et < 5 km | OpenCelliD + OSM |

### Comment il apprend (entraînement)
1. **Exemples** : les 9 426 tuiles où Ookla a au moins 3 tests (on écarte les tuiles à 1 ou 2 tests, trop bruitées).
2. **Réponse attendue** : la classe observée par Ookla (77,6 % couvert, 18,8 % grise, 3,6 % blanche).
3. **Pondération** : une tuile mesurée 100 fois compte plus qu'une tuile mesurée 3 fois (poids = √tests).
4. **Classes équilibrées** : les zones blanches sont rares (3,6 %) ; le modèle leur donne plus de poids pour ne pas les ignorer.
5. **Seuils calibrés** : les probabilités sont transformées en classes avec des seuils choisis pour que les proportions
   prédites correspondent aux proportions observées.
6. **Prédiction** : le modèle entraîné est appliqué aux **611 966 tuiles** du pays, y compris celles sans aucune mesure.

### Comment on sait qu'il fonctionne (validation)
* **Validation croisée spatiale** : la Tunisie est découpée en carrés de 5 km, répartis en 5 groupes. On entraîne sur
  4 groupes et on teste sur le 5e, cinq fois. Le modèle est donc toujours évalué **dans des zones qu'il n'a jamais vues**.
  Une validation aléatoire classique serait trop optimiste, car deux tuiles voisines se ressemblent.
* **Résultats** (`cv_spatiale_tunisie.csv`) :

| Indicateur | Valeur | Lecture |
|---|---|---|
| AUC « zone blanche » | **0,79** | pour une tuile blanche et une non blanche tirées au hasard, le modèle donne la probabilité la plus haute à la blanche 79 fois sur 100 (0,5 = hasard, 1 = parfait) |
| AUC « couverture faible » | **0,76** | idem pour blanche + grise contre couverte |
| Rappel « faible » | **0,73** | 73 % des tuiles réellement faibles sont détectées |
| R² (débit, en log) | **0,23** | le débit exact reste difficile à prédire (appareils, forfaits, heure du test…) |

* **Matrice de confusion** (`confusion_classes_tunisie.csv`) : 84 % des tuiles couvertes sont reconnues comme couvertes.
  Les tuiles blanches sont souvent prédites « grises » (53 %) : le modèle détecte bien *qu'il y a un problème*, moins bien
  *sa gravité*.

### Comment il décide (explicabilité, figure `12_explicabilite_tunisie.png`)
* **Importance par permutation** : on mélange une variable et on mesure combien le modèle se dégrade. Les plus
  importantes : **% de bâti**, **densité routière**, **routes principales**, **% de cultures**, % de prairie, population,
  altitude, puis la **distance aux antennes**.
* **Dépendance partielle** : quand le % de bâti passe du minimum au maximum, la probabilité moyenne de couverture faible
  descend d'environ 0,61 à 0,37 ; les routes ont le même effet. À l'inverse, plus une tuile est agricole, plus le risque
  monte. C'est logique : les opérateurs déploient leurs antennes là où vivent et circulent les clients.

### Où est le modèle ?
`models/taghtia_rf_tunisie.joblib` (les deux forêts + variables + seuils) et `models/taghtia_rf_tunisie.json` (fiche lisible :
variables, seuils, métriques, date). Réutilisation : `model.load_bundle()` puis `model.predict_with_bundle()`.

---

## 5. Le pipeline, étape par étape

| Étape | Notebook | Ce qui se passe | Produit |
|---|---|---|---|
| 1 | `01_exploration` | lecture des 6,4 Go de KPI OSS, contrôle qualité, statistiques 4G/5G | `01_data_report.md`, figures 01–05 |
| 2 | `02_preparation` | téléchargement Ookla, agrégation par tuile, statistiques par gouvernorat, antennes OpenCelliD, positions synthétiques des sites OSS | figures 06–07, `sites_oss_kpi_SYNTHETIQUE.gpkg` |
| 3 | `03_features` | grille de 611 966 tuiles ; calcul des 19 variables gouvernorat par gouvernorat | `tiles_features_tunisie.parquet`, figure 08 |
| 4 | `04_model` | validation croisée spatiale, entraînement, explicabilité, prédiction nationale, synthèse par gouvernorat | `tiles_predictions_tunisie.gpkg`, `couverture_gouvernorats_tunisie.gpkg`, modèle, figures 09, 11, 12 |
| 5 | `05_scoring_places` | croisement avec écoles, santé, routes, forêts ; score de priorité ; checklist et formulaire terrain | `priority_places_tunisie.gpkg`, `checklist_terrain_tunisie.csv`, Survey123, figure 10 |
| 6 | `06_validation_terrain` | comparaison des mesures Survey123 avec les prédictions | matrice de confusion terrain, figure 13 |

Tout relancer : `python run_pipeline.py` (ou `python run_pipeline.py 04 05` pour certaines étapes). Tests : `python -m pytest -q`.

**Score de priorité d'un lieu** = poids du type (santé 1,5 ; école 1,0 ; route 0,8 ; forêt 0,6) × gravité (blanche = 1,
grise = 0,5) × (1 + log10(population à moins de 2 km, ou longueur/surface en zone faible)).

---

## 6. Résultats clés (Tunisie)

* **80,5 %** de la population en zone couverte, **18,1 %** (≈ 1,49 million d'habitants) en zone grise, **1,3 %**
  (≈ 109 000) en zone blanche.
* Gouvernorats où la part de population en zone faible est la plus forte : **Zaghouan (37 %)**, Mahdia (34 %), Siliana (33 %),
  Jendouba et Médenine (32 %), Kairouan (30 %). Les plus faibles : Tunis (4 %), Kébili (4 %), Tozeur (6 %), Ariana (8 %).
* En zone faible : **824 écoles** sur 3 293, **171 établissements de santé** sur 1 718, 3 349 tronçons de routes principales,
  559 forêts. Le plus d'écoles concernées : Sfax (140), Kairouan (99), Sidi Bouzid (87).
* 64 % du territoire (Sahara, zones sans habitant ni route) est marqué **« non évalué »** : aucune donnée d'entraînement
  ne ressemble à ces zones, et le modèle n'y fait pas de prédiction fiable.

---

## 7. Limites (à dire avant que le jury ne les relève)

1. **Ookla mesure là où il y a des utilisateurs.** Les vraies zones sans réseau sont sous-représentées (biais de sélection).
2. **Précision modérée** (AUC 0,76–0,79) : la carte sert à **choisir où vérifier**, pas à conclure seule. D'où Survey123.
3. **Inventaire d'antennes partiel** : OpenCelliD est participatif et incomplet hors des villes.
4. **Données OSS sans coordonnées** : leur placement sur la carte est **synthétique** et sert uniquement à la démonstration.
   Il n'est jamais utilisé par le modèle.
5. **Mélange d'opérateurs** : Ookla agrège tous les opérateurs ; la carte décrit la couverture globale, pas celle d'un opérateur.
6. **Données datées** : population 2020, occupation du sol 2021, mesures 2025–2026.

**Pistes d'amélioration** : inventaire officiel des sites (régulateur ou opérateur), coordonnées réelles des sites OSS,
modèle de propagation radio (ligne de vue), mesures terrain massives, lumières nocturnes (VIIRS).

---

## 8. Plan de présentation suggéré (12–15 diapositives)

| # | Diapositive | Contenu | Visuel |
|---|---|---|---|
| 1 | Titre | Taghtia : zones blanches mobiles en Tunisie | carte `09_prediction_tunisie.png` |
| 2 | Problème | zones blanches, enjeux (écoles, santé, sécurité routière, forêts) | photo ou chiffres |
| 3 | Objectifs | carte nationale, priorités, outil ArcGIS, validation terrain | — |
| 4 | Données fournies | KPI OSS : richesse, mais pas de coordonnées | `03_comparaison_4g_5g.png` |
| 5 | Données ouvertes | tableau des 8 sources (§3) | `06_ookla_carte_tunisie.png` |
| 6 | Grille et variables | 611 966 tuiles, 19 variables | `08_variables_tunisie.png` |
| 7 | Le modèle d'IA | forêt aléatoire expliquée simplement (§4) | schéma arbre → forêt → vote |
| 8 | Validation | validation spatiale, AUC, matrice de confusion | tableau §4 |
| 9 | Explicabilité | ce qui compte pour le modèle | `12_explicabilite_tunisie.png` |
| 10 | Résultats nationaux | % population, carte | `09_prediction_tunisie.png` |
| 11 | Par gouvernorat | classement | `11_gouvernorats_tunisie.png` |
| 12 | Lieux prioritaires | écoles, santé, routes, forêts | `10_lieux_prioritaires_tunisie.png` |
| 13 | ArcGIS Online | démo : carte web, Dashboard | capture ou démo live |
| 14 | Validation terrain | Survey123, protocole, premiers résultats | formulaire + figure 13 |
| 15 | Limites et perspectives | §7 | — |

---

## 9. Questions probables du jury

**« Où est l'intelligence artificielle ? »**
→ Deux forêts aléatoires (scikit-learn) entraînées sur 9 426 tuiles mesurées, qui prédisent la couverture de 611 966 tuiles,
dont 97 % sans aucune mesure. C'est de l'apprentissage supervisé : le modèle apprend la relation entre le terrain
(relief, population, routes, antennes) et le débit mesuré.

**« Pourquoi pas du deep learning ? »**
→ 19 variables tabulaires et 9 000 exemples : les forêts aléatoires sont la référence pour ce type de données. Elles sont
explicables, rapides et moins sujettes au surapprentissage. Un réseau de neurones n'apporterait rien ici.

**« Comment savez-vous que le modèle est fiable ? »**
→ Validation croisée **spatiale** (on teste toujours sur des zones non vues), AUC 0,79. Nous montrons aussi les limites
(R² 0,23 sur le débit exact) et prévoyons une validation terrain avec Survey123.

**« Les données de l'opérateur ne servent à rien ? »**
→ Elles ont servi à l'analyse de la qualité 4G/5G (débits, charge, CQI). Sans coordonnées, on ne peut pas les relier à une
tuile. Nous les avons placées de façon synthétique pour la démonstration, clairement étiquetée, et **jamais** utilisées
dans le modèle. Avec les vraies coordonnées des sites, elles deviendraient la meilleure variable du modèle.

**« Pourquoi le Sahara est-il gris ? »**
→ Sans habitants, routes ni mesures, aucune tuile d'entraînement ne ressemble à ces zones : toute prédiction serait une
extrapolation. Nous préférons l'afficher comme « non évalué » plutôt que d'inventer.

**« Le Lycée Pilote de Kairouan en zone blanche, c'est crédible ? »**
→ Probablement une erreur du modèle : c'est exactement le rôle de la checklist terrain de le vérifier. Le classement sert à
**choisir où mesurer**.

**« Pourquoi 5 et 20 Mbit/s ? »**
→ Seuils de travail choisis pour le projet : sous 5 Mbit/s, on reste limité aux usages de base (messagerie, navigation
légère) et la vidéo devient difficile ; à partir de 20 Mbit/s, les usages courants sont confortables. Ce ne sont pas des seuils
réglementaires : ils sont modifiables dans `config.yaml`, et tout se recalcule.

**« Combien de temps pour tout recalculer ? »**
→ Environ 1 heure la première fois (téléchargements), quelques minutes ensuite : `python run_pipeline.py`.
