# ArcGIS — projet Pro et publication ArcGIS Online

Ce dossier contiendra le projet ArcGIS Pro (`.aprx`, ignoré par git), les fichiers de couches (`.lyrx`)
et les notes de publication. Les couches à publier sont produites par les notebooks dans `outputs/`.

## Couches produites (`outputs/`, GeoPackage EPSG:4326)

| Fichier / couche | Géométrie | Champs clés | Notebook | Usage AGOL |
|---|---|---|---|---|
| `tiles_predictions_<pilote>.gpkg` → `tiles_predictions` | polygones (tuiles Ookla z16, ~490 m) | `dl_mbps_pred`, `coverage_class`, `dl_mbps_ookla`, `tests`, `pop` | 04 | Web map, Dashboard, simulateur |
| `priority_places_<pilote>.gpkg` → `priority_places_points` / `_lignes` / `_polygones` | écoles et santé (points), routes (lignes), forêts (polygones) | `place_type`, `name`, `coverage_class`, `priority_score`, `rank_global` | 05 | Dashboard, Experience Builder |
| `sites_oss_kpi_SYNTHETIQUE.gpkg` | points | KPI OSS par site, `coord_source`, `position_source` | 02 | **Démonstration uniquement** |

> ⚠️ **`sites_oss_kpi_SYNTHETIQUE`** : les KPI sont réels, mais les **positions sont synthétiques** (les sites OSS
> anonymisés n'ont pas de coordonnées). Dans ArcGIS Online, garder le mot « SYNTHÉTIQUE » dans le titre de la couche,
> ajouter la mention dans la description et dans une note visible du Dashboard. Ne jamais l'utiliser pour une conclusion
> géographique (par exemple « le site X est saturé à tel endroit »).

## Échelle nationale (`*_tunisie.*`)

* `tiles_predictions_tunisie.gpkg` : 611 966 tuiles (244 Mo). Dans ArcGIS Pro, publier en **couche de tuiles vectorielles**
  (*Share As Web Layer → Vector Tile*) pour l'affichage, et éventuellement aussi en couche d'entités hébergée pour les requêtes.
  Symboliser sur **`classe_affichage`** (gris clair pour « non évaluée (inhabitée) »), pas sur `coverage_class`.
* `couverture_gouvernorats_tunisie.gpkg` : choroplèthe pour le Dashboard (`pct_pop_faible`, `pct_pop_blanche`, `pop_faible`).
  Filtre « gouvernorat » partagé avec la liste des lieux (`governorate`, `rank_in_governorate`).
* Survey123 : `arcgis/survey123/taghtia_terrain_tunisie.xlsx` + `outputs/checklist_terrain_tunisie.csv` (116 lieux).

## Symbologie

* `coverage_class` : zone blanche (< 5 Mbit/s) rouge, zone grise (5–20) orange/jaune, couvert (≥ 20) vert.
  Les seuils sont dans `config.yaml`. Ajouter toujours l'étiquette de classe dans la légende et les fenêtres contextuelles
  (pas seulement la couleur).
* `priority_score` : taille du symbole proportionnelle, filtre `priority_score > 0`.

## Étapes de publication

1. ArcGIS Pro : *Add Data* → GeoPackage de `outputs/`. Vérifier le système de coordonnées (WGS84) ; la carte s'affichera en Web Mercator.
2. *Share As Web Layer* (hosted feature layer) pour chaque couche.
3. Web Map : tuiles prédites + lieux prioritaires + limites des gouvernorats.
4. Dashboard : indicateurs (% de tuiles et de population en zone blanche/grise), liste des lieux prioritaires triée par `rank_global`,
   graphique par type de lieu.
5. Experience Builder : simulateur (filtre par gouvernorat, par type de lieu, par seuil de débit).
6. Survey123 : voir ci-dessous.

## Survey123 — vérification terrain

* **Formulaire prêt** : `arcgis/survey123/taghtia_terrain_tunisie.xlsx` (XLSForm ; version pilote `_nabeul`). Dans Survey123 Connect : *New Survey* →
  *File* → choisir ce fichier → *Publish*. Ou sur survey123.arcgis.com : *Create a new survey* → *Use Survey123 Connect*.
* **Champs** : lieu (code `NAB-xx`), GPS, opérateur, technologie, barres, appel OK, débit DL/UL, latence, RSRP (facultatif),
  intérieur/extérieur, photo, commentaire. La classe constatée (blanche < 5, grise < 20, couvert) est calculée automatiquement.
* **Lieux à visiter** : `outputs/checklist_terrain_tunisie.csv` (116 lieux, environ 5 par gouvernorat : écoles/santé, route,
  forêt ; coordonnées et lien Google Maps). Régénérée par le notebook 05. Version pilote : `checklist_terrain_nabeul.csv`.
* **Protocole** : 3 tests Speedtest/nPerf par lieu, à l'extérieur, une ligne par opérateur si plusieurs SIM.
* **Validation** : exporter les réponses (CSV) et comparer `classe_terrain` à `coverage_class` du modèle pour chaque `id_terrain`
  (matrice de confusion terrain, à mettre dans le rapport).
