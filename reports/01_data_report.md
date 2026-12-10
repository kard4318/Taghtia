# 01 — Rapport d'exploration des données KPI 4G / 5G

*Projet Taghtia — exploration réalisée le 10/12/2026. Notebook reproductible : `notebooks/01_exploration.ipynb`.
Tables détaillées : `reports/tables/`. Figures : `reports/figures/`.*

## 1. En bref

- **Nature** : ce sont des **exports OSS d'un opérateur**, de format Huawei (rapport « ALL_Important_4G_KPI », utilisateur `admin`,
  export du 20/04/2026). Ils contiennent des **KPI horaires par cellule** (compteurs réseau agrégés).
  Ce n'est **ni un drive test ni du crowdsourcing**.
- **Aucune coordonnée** : pas de lat/lon, d'adresse, de gouvernorat ni d'azimut. Les noms de site et de cellule sont **anonymisés**
  (`site4_0091_TF`, `site4_0091__C02_309_h3`). Aucun point ne peut donc être placé sur une carte, ni contrôlé dans l'emprise de la Tunisie.
- **Pas de mesure radio terminal** : pas de RSRP, RSRQ ni SINR. Les indicateurs radio disponibles sont le **CQI moyen**,
  l'**interférence UL**, la **charge PRB** et les **débits utilisateur moyens par cellule**.
- **Qualité technique très bonne** : intégrité de 100 %, aucune heure manquante, aucun doublon (avec la bonne clé),
  < 0,1 % de valeurs hors plage.
- **Conséquence pour le projet** : ces données ne peuvent pas servir de **cible au niveau tuile** tant que les sites ne sont pas géolocalisés.
  Une fois les sites géolocalisés, elles deviennent une très bonne **source de sites** et de **variables explicatives**
  (qualité et charge de la cellule serveuse).

## 2. Fichiers

| | 4G | 5G |
|---|---|---|
| Fichier | `Dataset/Dataset/Output_ALL_4G_KPI.csv` | `Dataset/Dataset/Output_ALL_5G_KPI.csv` |
| Taille | 5,66 Go | 0,76 Go |
| Lignes de données | 16 063 681 | 1 858 397 |
| Colonnes | 56 | 67 (dont 2 noms dupliqués) |
| Format | UTF-8 BOM, 6 lignes de préambule, en-tête ligne 7, pied « Total N Records » | idem |
| Période | 21/03/2026 00h → 20/04/2026 16h (737 h) | 21/03/2026 00h → 20/04/2026 14h (735 h) |
| Granularité | 1 ligne = 1 cellule × 1 heure | idem |
| Sites / cellules | 2 823 sites / 30 062 cellules | 1 121 sites / 3 625 cellules |
| Cellules / site (médiane, max) | 9, 41 | 3, 11 |
| Valeurs manquantes | codées `NIL` ou vide (seul jeton non numérique) | idem |

Lecture : `taghtia.io.iter_kpi_chunks()` lit par morceaux d'un million de lignes. Il saute le préambule, supprime le pied de page,
lit les KPI en float32 et donne des noms courts aux KPI utiles.

## 3. Colonnes

### Identifiants

| Colonne brute | Nom court | Contenu |
|---|---|---|
| `Time` | `time` | heure de début (`MM-DD-YYYY HH:MM`) |
| `site1_` | `site` | site anonymisé `site<N>_<NNNN>[_<suffixe>]` |
| `site2___` | `cell` | cellule `<site>__<secteur>_<code>_<porteuse>`, ex. `C02_309_h3` |
| `site3_` | `site_3` | ≈ `site1_` (différent sur 0,1 % (4G) / 0,6 % (5G) des lignes, autre suffixe) |
| `LocalCell Id` (4G) / `NR Cell ID` (5G) | `local_cell_id` / `nr_cell_id` | identifiant local de la cellule |
| `Cell FDD TDD Indication` (4G) | `duplex` | FDD 87 % des lignes, TDD 13 % |
| `Integrity` | `integrity` | toujours 100 % |

Il n'y a **pas** de colonne opérateur/PLMN, bande, fréquence, eNB/gNB ID ni PCI. Les seuls indices de bande sont les lettres de
porteuse dans le nom de cellule (4G : f, h, l, j, k, g ; 5G : c, e, a), dont le sens reste à confirmer.

### KPI radio et de service (principaux)

| KPI (nom court) | Unité | 4G médiane [p5–p95] | 5G médiane [p5–p95] | Plage de validité |
|---|---|---|---|---|
| `dl_user_thp_mbps` — débit DL **utilisateur** | Mbit/s | 15,0 [3,5–39,9] | 32,8 [8,9–116,5] | 0–1000 / 0–5000 |
| `ul_user_thp_mbps` — débit UL utilisateur | Mbit/s | 2,1 [0,7–6,7] | 3,8 [0,9–19,6] | 0–200 / 0–1000 |
| `dl_cell_thp_mbps` — débit DL cellule | Mbit/s | 18,7 [7,0–40,8] | — | 0–1000 |
| `cqi` — CQI moyen rapporté | 0–15 | 9,6 [7,3–12,4] | 11,4 [9,7–13,4] | 0–15 |
| `prb_dl_pct` — charge PRB DL | % | 26,8 [2,6–88,6] | 7,7 [0,2–61,8] | 0–100 |
| `ul_interf_dbm` — interférence UL | dBm | −116 [−119 ; −109] | −113 [−119 ; −103] | −130 à −60 |
| `users_rrc` — utilisateurs RRC connectés | nb | 9,9 [0–49,5] | 4,6 [0–62] | ≥ 0 |
| `dl_traffic_gb` — volume DL horaire | Go | 1,7 [0–10,2] | 1,1 [0–38,1] | ≥ 0 |
| `dl_delay_ms` — délai radio DL | ms | 30 [6–133] | — (`service delay`, unité inconnue) | 0–5000 |
| Taux de succès CSSR/RRC/ERAB, drop rate | % | ~99,5–99,9 / 0,0 | ~99,2 / 2,6 | 0–100 |

Les statistiques complètes de chaque colonne (count, mean, std, min, max, percentiles) sont dans `describe_4G.csv` et `describe_5G.csv`.

**Unités vérifiées** :
- 4G : la colonne « DL USER THRPUT (KBPS)(**kB/s**) » est identique à la colonne en kbit/s. L'étiquette « kB/s » est donc fausse.
- 5G : les débits sont en kbit/s (convertis en Mbit/s par `cleaning.add_derived`). « User Downlink Average Throughput (DU) » est en Mbit/s.

## 4. Qualité des données

| Contrôle | 4G | 5G |
|---|---|---|
| Doublons de lignes entières | 0 | 0 |
| Doublons (heure, **nom** de cellule) | 13 272 → 23 noms partagés par 2 cellules physiques | 0 |
| Doublons (heure, site, cellule, id local) | **0** → clé correcte | 0 |
| Heures manquantes | 0 | 0 |
| Intégrité < 100 % | 0 | 0 |
| Heures sans trafic DL (cellule « inactive ») | 13,7 % | 6,6 % |
| Cellules jamais actives sur la période | 3 036 | 118 |
| Débit DL manquant quand la cellule est active | 0,01 % | 0,02 % |

**Valeurs manquantes** (`01_valeurs_manquantes.png`, `missing_*.csv`) :
- 4G : 2,8 % sur la plupart des KPI (heures sans trafic, `NIL`). Les KPI VoLTE et inter-RAT sont presque vides
  (> 88 % et > 99,9 %), donc inutilisables.
- 5G : 3–6 % sur les KPI principaux, et 15–18 % sur les taux de changement de PSCell.

**Valeurs hors plage** (`invalid_values.csv`, mises à NaN par `cleaning.clean_chunk`) :

| KPI | 4G | 5G |
|---|---|---|
| `ul_interf_dbm` < −130 dBm (min −148) | 14 656 (0,09 %) | 0 |
| `drop_rate_pct` hors 0–100 (min −4200, max 2700) | 8 344 (0,05 %) | 0 |
| `dl_delay_ms` > 5000 ms (max 33 506) | 165 | — |
| `congestion_pct` > 100 (max 576) | 24 | — |

Aucune valeur aberrante n'a été trouvée sur les débits ni sur le CQI.

**Points d'attention** :
1. **Tranches d'export** (`05_lignes_par_heure.png`) : les cellules apparaissent en **3 paliers de taille égale**.
   - 4G : 10 874 cellules dès le 21/03, +9 577 le 29/03, +9 281 le 08/04.
   - 5G : 1 164 / 1 152 / 1 134 cellules.
   - Ensuite, plus de 98 % des cellules restent présentes jusqu'à la fin.

   La 1re tranche couvre donc 31 jours, la 2e 23 jours et la 3e 13 jours. La répartition des types de site (suffixes) est la même
   dans les trois tranches : il s'agit d'un **artefact d'extraction, pas d'une région**. Conséquence : les totaux journaliers de trafic
   (figure 03-d) ne sont **pas** comparables dans le temps, et il faut utiliser des **moyennes** par cellule, pas des sommes.
2. **Colonnes redondantes** (`redundant_columns.csv`) :
   - 5G : les colonnes `OG_*` sont des copies exactes des `FT_*` (débits, trafic, PRB, utilisateurs, taux) ; il y a 5 copies de
     « SgNB Addition Success Rate » et 2 colonnes dupliquées par nom.
   - 4G : `FT_4G/LTE CONGESTED CELLS RATE` est **identique** à `AVERAGE NUMBER OF UE QUEUED DL`, ce qui ressemble à une erreur d'étiquette.
3. **Étiquettes douteuses** :
   - 4G : « AVERAGE NUMBER OF UE SCHEDULED PER ACTIVE TTI UL (TDD) » vaut ≈ 3 600 000, ce qui correspond à des millisecondes par heure.
   - 5G : « FT_PRB used for PUSCH load » est une fraction (0–1), pas un pourcentage, et l'unité de « service delay » est inconnue (médiane 12 698).
4. **Noms anonymisés incohérents entre fichiers** : sur 1 121 sites 5G, **un seul** a le même nom en 4G. Comme presque tous les sites 5G NSA
   sont forcément aussi des sites 4G, l'anonymisation a été faite **séparément pour chaque fichier**. On ne peut donc pas relier le 4G et le 5G d'un même site.

## 5. Comparaison 4G / 5G (`03_comparaison_4g_5g.png`, `02_histogrammes_kpi_*.png`)

| Indicateur (médiane des cellules) | 4G | 5G |
|---|---|---|
| Débit DL utilisateur pondéré par le trafic (Mbit/s) | 14,7 | 30,3 |
| CQI moyen | 9,65 | 11,42 |
| Charge PRB DL (%) | 32,5 | 9,0 |
| Interférence UL (dBm) | −115,7 | −112,8 |
| Trafic DL total sur la période (TB) | 46 645 | 15 739 |

| Classe de débit (cellules, moyenne mensuelle) | 4G | 5G |
|---|---|---|
| < 5 Mbit/s | 4,3 % | 0 % |
| 5–20 Mbit/s | 68,0 % | 26,2 % |
| ≥ 20 Mbit/s | 27,8 % | 73,8 % |

- **Effet de charge marqué** : le débit médian est maximal vers 4 h (4G ≈ 25, 5G ≈ 50 Mbit/s) et minimal vers 21 h (≈ 9 et 24 Mbit/s).
- **4G** : le débit par cellule est corrélé au CQI (Spearman **+0,68**) et anti-corrélé à la charge PRB (**−0,50**)
  (`04_debit_vs_cqi_prb_4G.png`). La qualité radio et la charge expliquent donc une bonne partie du débit.
- **5G** : les corrélations sont dominées par le mélange de porteuses. Les cellules « c » (1 948 cellules, médiane 69 Mbit/s, 98 % du trafic)
  sont probablement en 3,5 GHz ; les cellules « e » (1 574 cellules, 20 Mbit/s, PRB 2,6 %) sont probablement une autre bande (à confirmer).
- **Fusion** : seuls `Time`, `site1_`, `site2___`, `site3_` et `Integrity` ont le même nom. Treize KPI peuvent être harmonisés (débits, CQI, PRB,
  interférence, trafic, utilisateurs, drop rate). On peut **empiler** les deux fichiers (format long, colonne `tech`) après harmonisation.
  En revanche, on ne peut **pas les joindre** par site, faute de noms cohérents (§4.4).

## 6. Adéquation au projet

| Besoin du projet | Ces données | Verdict |
|---|---|---|
| **Cible** : débit DL par tuile de 600 m, y compris hors mesure | Débit **moyen par cellule** (tous les utilisateurs de la cellule), sans localisation | ❌ pas directement. Candidat cible **au niveau cellule/secteur** : `dl_user_thp_mbps` (« without Last TTI », moyenne pondérée par le trafic → `dl_thp_traffic_weighted`) |
| Localisation des antennes | Absente (noms anonymisés) | ❌ sauf si l'opérateur fournit la correspondance site → coordonnées (+ azimut, hauteur) |
| Distance / nombre d'antennes | Inventaire complet des sites (2 823 en 4G, 1 121 en 5G) | ✅ **une fois géolocalisés** : bien meilleur qu'OpenCelliD (exhaustif, avec techno et nombre de secteurs) |
| Variables explicatives | CQI, charge PRB, interférence UL, utilisateurs, débit de la cellule serveuse | ✅ variables « cellule la plus proche » (`features.cell_kpi_features`) |
| Zones blanches | Les cellules n'existent que là où il y a couverture | ⚠️ ne renseigne pas l'absence de couverture : nécessite une modélisation de portée/visibilité |
| Choix de la zone pilote | Aucune information géographique | ❌ impossible à partir de ces fichiers |

**Cible recommandée** : à court terme, **Ookla Open Data** (tuiles mobiles zoom 16, `avg_d_kbps`, déjà dans le format de tuile ~600 m) comme
cible de la forêt aléatoire, complétée par des mesures terrain Survey123 pour la validation. Les KPI OSS servent alors à :
1. dénombrer les sites et cellules par techno ;
2. fournir des variables de qualité/charge du site serveur ;
3. calibrer le modèle (le débit prédit autour d'un site doit être cohérent avec le débit moyen mesuré par sa cellule).

**Zone pilote** : elle ne peut pas être déterminée à partir de ces données. Sans coordonnées des sites, je suggère de partir de la
densité de tests Ookla et d'antennes OpenCelliD. Un gouvernorat du Nord-Ouest comme **Jendouba** (alternative : **Béja**) combine relief,
forêts (Aïn Draham), habitat rural dispersé et écoles isolées : il est donc pertinent pour les zones blanches. Ce choix est à confirmer
avec la couverture réelle des données.

> **Mise à jour** : l'analyse des mesures Ookla par gouvernorat a conduit à choisir **Nabeul** (plus de mesures, 42 % de tuiles
> faibles) — voir [`02_pipeline_report.md`](02_pipeline_report.md) §3. Jendouba reste l'alternative « forêts / montagne ».

## 7. Figures

| Fichier | Contenu |
|---|---|
| `figures/01_valeurs_manquantes.png` | % de valeurs manquantes, 30 colonnes les plus incomplètes, 4G et 5G |
| `figures/02_histogrammes_kpi_4G.png`, `_5G.png` | Débits DL/UL, CQI, PRB, interférence, utilisateurs (échantillon aléatoire de 2 % (4G) / 15 % (5G), heures actives) |
| `figures/03_comparaison_4g_5g.png` | Débit et CQI par cellule, profil journalier, trafic journalier |
| `figures/04_debit_vs_cqi_prb_4G.png` | Débit par cellule vs CQI et charge PRB |
| `figures/05_lignes_par_heure.png` | Cellules reportées par heure (3 tranches d'export) |
| *(carte)* | **Non produite** : aucune coordonnée dans les données |

Sorties intermédiaires : `data/interim/cells_4G.parquet` et `cells_5G.parquet` (une ligne par cellule : moyennes mensuelles, trafic total,
heures actives, débit pondéré par le trafic), ainsi que `sample_*.parquet`.

## 8. Questions ouvertes

1. **Coordonnées des sites** : l'opérateur peut-il fournir la table de correspondance `site anonymisé → lat/lon` (avec azimut, hauteur,
   bande des cellules) ? C'est **la** question bloquante pour utiliser ces données en SIG.
2. **Opérateur** : quel opérateur ? Les préfixes `FT_` (France Telecom ?) et `OG_` (Orange Group ?) laissent penser à Orange Tunisie. Couverture nationale ou partielle ?
3. **Anonymisation** : pourquoi les noms de site diffèrent-ils entre 4G et 5G ? Existe-t-il une clé commune ?
4. **Suffixes de site** (`LM`, `TF`, `TC`, `TD`, `BO_TR`, `BO_RO`, `BH_TR`…) : type de site (pylône, toit, indoor…), propriétaire/towerco ou zone ?
5. **Nom de cellule** : signification du code intermédiaire (`309`, `110`, `409`, `M32`, `DB3`, `MD`…) et des **lettres de porteuse**
   (4G : f/h/l/j/k/g ; 5G : c/e/a) — quelles bandes (800/1800/2100/2600 MHz, TDD 2300, 3,5 GHz) ?
6. **Tranches d'export** : pourquoi un tiers des cellules seulement commence le 21/03, un autre le 29/03 et le dernier le 08/04 ? Peut-on obtenir le mois complet pour toutes les cellules ?
7. **Colonnes suspectes** :
   - 4G « CONGESTED CELLS RATE » est identique à « AVERAGE NUMBER OF UE QUEUED DL » ;
   - 4G « UE SCHEDULED PER ACTIVE TTI UL (TDD) » vaut ≈ 3,6 M ;
   - unité de « service delay » (5G) ;
   - « kB/s » vs kbit/s.
8. **`site1_` vs `site3_`** : que représente `site3_` (site de rattachement/eNodeB ?) quand il diffère de `site1_` ?
9. Peut-on obtenir des **données géolocalisées** de l'opérateur (MDT, traces géolocalisées, drive tests) ? Elles fourniraient une vraie cible par tuile.
