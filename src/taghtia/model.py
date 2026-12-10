"""Modèles d'apprentissage automatique (forêts aléatoires) de la couverture mobile par tuile.

Deux modèles sont entraînés sur les tuiles Ookla mesurées (au moins ``model.min_tests`` tests) :

* **classifieur** (``RandomForestClassifier``, classes équilibrées) : probabilités *zone blanche /
  zone grise / couvert* ; la classe finale est obtenue par des seuils calibrés (``fit_thresholds``) ;
* **régression** (``RandomForestRegressor``) : débit DL en ``log1p(Mbit/s)``.

* Cible : débit DL moyen Ookla par tuile (``avg_d_mbps``, moyenne pondérée par les tests sur 4 trimestres).
* Poids : ``sqrt(tests)`` — une tuile mesurée 100 fois est plus fiable qu'une tuile mesurée une fois.
* Validation : **validation croisée spatiale** par blocs de 5 km (GroupKFold), pour ne pas surestimer
  la performance à cause de l'autocorrélation spatiale.
* Sauvegarde : ``save_bundle`` / ``load_bundle`` (modèles + variables + seuils + métriques).

Biais connu : Ookla ne mesure que là où des utilisateurs testent, donc surtout là où il y a déjà du
réseau. La règle « aucune antenne proche ni visible → zone blanche » (``apply_no_signal_rule``) existe
mais est désactivée par défaut (``model.no_signal_rule``) : l'inventaire d'antennes est partiel.
"""
from __future__ import annotations

import numpy as np
import pandas as pd

from .config import CFG, THRESHOLDS

COVERAGE_LABELS = ("zone blanche", "zone grise", "couvert")


def prepare_xy(table: pd.DataFrame, features: list[str], target: str = "avg_d_mbps",
               min_tests: int = 1):
    """Renvoie ``X``, ``y`` (log1p du débit), ``w`` (sqrt des tests) et le masque des lignes utilisées."""
    m = table[target].notna() & (table["tests"].fillna(0) >= min_tests)
    X = table.loc[m, features].astype("float64")
    y = np.log1p(table.loc[m, target].to_numpy())
    w = np.sqrt(table.loc[m, "tests"].to_numpy())
    return X, y, w, m


def spatial_blocks(cx: np.ndarray, cy: np.ndarray, block_size_m: float = 5000) -> np.ndarray:
    """Identifiant de bloc carré (``block_size_m``) pour chaque tuile."""
    return (np.floor(cx / block_size_m).astype(np.int64) * 100_000 + np.floor(cy / block_size_m).astype(np.int64))


def spatial_folds(groups: np.ndarray, n_folds: int = 5, random_state: int = 42):
    """Plis GroupKFold sur les blocs (blocs mélangés aléatoirement, graine fixe)."""
    from sklearn.model_selection import GroupKFold

    rng = np.random.default_rng(random_state)
    uniq = np.unique(groups)
    remap = dict(zip(uniq, rng.permutation(len(uniq))))
    g = np.vectorize(remap.get)(groups)
    return list(GroupKFold(n_splits=n_folds).split(np.zeros(len(g)), groups=g))


def neighbor_features(xy_target: np.ndarray, xy_src: np.ndarray, y_src: np.ndarray, w_src: np.ndarray,
                      radius_m: float = 3000.0, exclude_self: bool = False, prefix: str = "nb") -> pd.DataFrame:
    """Voisinage mesuré (interpolation spatiale) : moyenne de ``y_src`` (log débit) des tuiles
    sources à moins de ``radius_m``, pondérée par ``w_src`` / distance, et nombre de sources.

    ``exclude_self`` : ignore les sources à distance nulle (la tuile elle-même).
    Sans source dans le rayon, la moyenne vaut NaN (gérée par ``fill_value`` en aval).
    Pour éviter toute fuite, en validation croisée les sources sont **uniquement**
    les tuiles d'entraînement du pli.
    """
    from scipy.spatial import cKDTree

    tree = cKDTree(xy_src)
    idx = tree.query_ball_point(xy_target, radius_m)
    mean = np.full(len(xy_target), np.nan)
    cnt = np.zeros(len(xy_target), dtype=int)
    for i, nb in enumerate(idx):
        if not nb:
            continue
        nb = np.asarray(nb)
        d = np.hypot(*(xy_src[nb] - xy_target[i]).T)
        if exclude_self:
            keep = d > 1.0
            nb, d = nb[keep], d[keep]
        if len(nb):
            ww = w_src[nb] / (d + 250.0)
            mean[i] = np.sum(ww * y_src[nb]) / ww.sum()
            cnt[i] = len(nb)
    return pd.DataFrame({f"{prefix}_logd_{int(radius_m / 1000)}km": mean, f"{prefix}_n_{int(radius_m / 1000)}km": cnt})


def default_rf(random_state: int = 42):
    from sklearn.ensemble import RandomForestRegressor

    return RandomForestRegressor(n_estimators=400, min_samples_leaf=3, max_features=0.5,
                                 n_jobs=-1, random_state=random_state)


def cross_validate(X, y, w, folds, make_model=default_rf, xy: np.ndarray | None = None,
                   radii_m: tuple = ()):
    """Validation croisée spatiale. Renvoie (scores par pli, prédictions hors-pli en Mbit/s).

    Si ``xy`` et ``radii_m`` sont fournis, les variables de voisinage (``neighbor_features``)
    sont recalculées dans chaque pli à partir des seules tuiles d'entraînement.
    """
    from sklearn.metrics import mean_absolute_error, r2_score

    oof = np.full(len(y), np.nan)
    rows = []
    for k, (tr, te) in enumerate(folds):
        Xtr, Xte = X.iloc[tr].reset_index(drop=True), X.iloc[te].reset_index(drop=True)
        for r in radii_m:
            ftr = neighbor_features(xy[tr], xy[tr], y[tr], w[tr], r, exclude_self=True)
            fte = neighbor_features(xy[te], xy[tr], y[tr], w[tr], r)
            fill = float(np.average(y[tr], weights=w[tr]))
            Xtr = pd.concat([Xtr, ftr.fillna(fill)], axis=1)
            Xte = pd.concat([Xte, fte.fillna(fill)], axis=1)
        m = make_model()
        m.fit(Xtr, y[tr], sample_weight=w[tr])
        p = m.predict(Xte)
        oof[te] = p
        yt, yp = np.expm1(y[te]), np.expm1(p)
        rows.append({"fold": k, "n_test": len(te),
                     "r2_log": r2_score(y[te], p, sample_weight=w[te]),
                     "mae_mbps": mean_absolute_error(yt, yp, sample_weight=w[te]),
                     "rmse_mbps": float(np.sqrt(np.average((yt - yp) ** 2, weights=w[te]))),
                     "class_acc": float(np.average(classify_coverage(yt) == classify_coverage(yp), weights=w[te]))})
    return pd.DataFrame(rows), np.expm1(oof)


def train_random_forest(X, y, w, make_model=default_rf):
    """Entraîne le modèle final sur toutes les tuiles mesurées."""
    m = make_model()
    m.fit(X, y, sample_weight=w)
    return m


def predict_tiles(model, table: pd.DataFrame, features: list[str]) -> np.ndarray:
    """Débit DL prédit (Mbit/s) pour toutes les tuiles."""
    return np.expm1(model.predict(table[features].astype("float64")))


def classify_coverage(dl_mbps, thresholds: dict | None = None) -> np.ndarray:
    """``zone blanche`` (< 5 Mbit/s), ``zone grise`` (5–20), ``couvert`` (≥ 20)."""
    t = thresholds or THRESHOLDS
    x = np.asarray(dl_mbps, dtype=float)
    return np.where(x < t["zone_blanche_max_mbps"], COVERAGE_LABELS[0],
                    np.where(x < t["zone_grise_max_mbps"], COVERAGE_LABELS[1], COVERAGE_LABELS[2]))


def apply_no_signal_rule(classes: np.ndarray, table: pd.DataFrame, max_dist_m: float = 10_000,
                         dist_col: str = "dist_site_m", visible_col: str = "n_visible_site") -> np.ndarray:
    """Force « zone blanche » si aucune antenne n'est visible et que la plus proche est à > ``max_dist_m``."""
    c = classes.copy()
    if dist_col in table and visible_col in table:
        no_sig = (table[visible_col].to_numpy() == 0) & (table[dist_col].to_numpy() > max_dist_m)
        c[no_sig] = COVERAGE_LABELS[0]
    return c


def feature_importance(model, X, y, w, n_repeats: int = 5, random_state: int = 42) -> pd.Series:
    """Importance par permutation (plus fiable que l'impureté pour les RF)."""
    from sklearn.inspection import permutation_importance

    r = permutation_importance(model, X, y, sample_weight=w, n_repeats=n_repeats,
                               random_state=random_state, n_jobs=1)  # n_jobs>1 : erreurs joblib sous Windows
    return pd.Series(r.importances_mean, index=X.columns).sort_values(ascending=False)


# --------------------------------------------------------------------------
# Classification directe (zone blanche / grise / couvert)
# --------------------------------------------------------------------------
# La régression (moyenne en log) écrase les extrêmes : en validation spatiale elle ne prédit
# presque jamais « zone blanche ». Un classifieur à poids de classes équilibrés détecte mieux
# les tuiles faibles et fournit des probabilités (cartographiables).

def default_rf_classifier(random_state: int = 42):
    from sklearn.ensemble import RandomForestClassifier

    return RandomForestClassifier(n_estimators=400, min_samples_leaf=3, max_features=0.5,
                                  class_weight="balanced", n_jobs=-1, random_state=random_state)


def _proba_ordered(clf, X) -> np.ndarray:
    P = clf.predict_proba(X)
    cols = [list(clf.classes_).index(k) if k in clf.classes_ else None for k in COVERAGE_LABELS]
    return np.column_stack([P[:, c] if c is not None else np.zeros(len(X)) for c in cols])


def cross_validate_classifier(X, y_log, w, folds, make_model=default_rf_classifier):
    """Validation croisée spatiale du classifieur. Renvoie (métriques, probabilités hors-pli [n, 3])."""
    from sklearn.metrics import balanced_accuracy_score, recall_score, roc_auc_score

    cls = classify_coverage(np.expm1(y_log))
    P = np.zeros((len(cls), 3))
    for tr, te in folds:
        c = make_model().fit(X.iloc[tr], cls[tr], sample_weight=w[tr])
        P[te] = _proba_ordered(c, X.iloc[te])
    pred = np.array(COVERAGE_LABELS)[P.argmax(1)]
    weak = cls != COVERAGE_LABELS[2]
    metrics = {
        "balanced_acc": balanced_accuracy_score(cls, pred),
        "recall_blanche": recall_score(cls, pred, labels=[COVERAGE_LABELS[0]], average="macro", zero_division=0),
        "recall_faible": float(np.mean(pred[weak] != COVERAGE_LABELS[2])) if weak.any() else np.nan,
        "auc_blanche": roc_auc_score(cls == COVERAGE_LABELS[0], P[:, 0]) if 0 < (cls == COVERAGE_LABELS[0]).sum() < len(cls) else np.nan,
        "auc_faible": roc_auc_score(weak, P[:, 0] + P[:, 1]) if 0 < weak.sum() < len(cls) else np.nan,
    }
    return pd.Series(metrics), P


def train_classifier(X, y_log, w, make_model=default_rf_classifier):
    return make_model().fit(X, classify_coverage(np.expm1(y_log)), sample_weight=w)


def predict_proba_tiles(clf, table: pd.DataFrame, features: list[str]) -> pd.DataFrame:
    """Probabilités ``p_blanche``, ``p_grise``, ``p_couvert`` et classe prédite (argmax)."""
    P = _proba_ordered(clf, table[features].astype("float64"))
    out = pd.DataFrame(P, columns=["p_blanche", "p_grise", "p_couvert"], index=table.index)
    out["coverage_class"] = np.array(COVERAGE_LABELS)[P.argmax(1)]
    out["p_faible"] = out["p_blanche"] + out["p_grise"]
    return out


def fit_thresholds(P_oof: np.ndarray, obs_cls: np.ndarray) -> dict:
    """Seuils de décision calibrés sur la prévalence observée (tuiles mesurées, hors-pli).

    Avec des poids de classes équilibrés, l'argmax surestime les classes rares. On choisit
    ``t_blanche`` (sur ``p_blanche``) et ``t_faible`` (sur ``p_blanche + p_grise``) pour que,
    sur les tuiles mesurées, les parts prédites de « zone blanche » et de « faible » (blanche + grise)
    égalent les parts observées. Ces seuils sont ensuite appliqués à toutes les tuiles.
    """
    share_b = np.mean(obs_cls == COVERAGE_LABELS[0])
    share_f = np.mean(obs_cls != COVERAGE_LABELS[2])
    return {"t_blanche": float(np.quantile(P_oof[:, 0], 1 - share_b)),
            "t_faible": float(np.quantile(P_oof[:, 0] + P_oof[:, 1], 1 - share_f))}


def classify_from_proba(p_blanche, p_faible, thr: dict) -> np.ndarray:
    """Classe à partir des probabilités et des seuils de ``fit_thresholds``."""
    p_blanche, p_faible = np.asarray(p_blanche), np.asarray(p_faible)
    return np.where(p_blanche >= thr["t_blanche"], COVERAGE_LABELS[0],
                    np.where(p_faible >= thr["t_faible"], COVERAGE_LABELS[1], COVERAGE_LABELS[2]))



# --------------------------------------------------------------------------
# Sauvegarde / chargement du modèle entraîné
# --------------------------------------------------------------------------
def save_bundle(path, reg, clf, features: list[str], thresholds: dict, metrics: dict | None = None,
                info: dict | None = None):
    """Enregistre les deux modèles + tout ce qu'il faut pour prédire (joblib) et une fiche JSON lisible."""
    import json
    import time
    from pathlib import Path

    import joblib
    import sklearn

    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    meta = {"features": list(features), "thresholds": thresholds, "labels": list(COVERAGE_LABELS),
            "metrics": metrics or {}, "info": info or {}, "sklearn_version": sklearn.__version__,
            "created": time.strftime("%Y-%m-%d %H:%M")}
    joblib.dump({"regressor": reg, "classifier": clf, **meta}, path, compress=3)
    path.with_suffix(".json").write_text(json.dumps(meta, indent=2, ensure_ascii=False, default=float),
                                         encoding="utf-8")
    return path


def load_bundle(path) -> dict:
    import joblib

    return joblib.load(path)


def predict_with_bundle(bundle: dict, table: pd.DataFrame) -> pd.DataFrame:
    """Applique un modèle sauvegardé à une table de variables (mêmes colonnes que ``bundle['features']``)."""
    feats = bundle["features"]
    X = table[feats].astype("float64").fillna(0)
    out = pd.DataFrame(index=table.index)
    out["dl_mbps_pred"] = np.expm1(bundle["regressor"].predict(X))
    P = _proba_ordered(bundle["classifier"], X)
    out["p_blanche"], out["p_grise"], out["p_couvert"] = P[:, 0], P[:, 1], P[:, 2]
    out["p_faible"] = P[:, 0] + P[:, 1]
    out["coverage_class"] = classify_from_proba(out["p_blanche"], out["p_faible"], bundle["thresholds"])
    return out


# --------------------------------------------------------------------------
# Explicabilité : dépendance partielle
# --------------------------------------------------------------------------
def partial_dependence_faible(clf, X: pd.DataFrame, feature: str, n_points: int = 20,
                              sample: int = 3000, random_state: int = 42) -> pd.DataFrame:
    """Probabilité moyenne de couverture faible quand on fixe ``feature`` à différentes valeurs
    (les autres variables gardent leurs valeurs réelles). Montre *comment* le modèle utilise la variable."""
    Xs = X.sample(min(sample, len(X)), random_state=random_state).astype("float64")
    v = Xs[feature]
    grid = np.unique(np.quantile(v, np.linspace(0.02, 0.98, n_points)))
    rows = []
    for g in grid:
        Xg = Xs.copy()
        Xg[feature] = g
        P = _proba_ordered(clf, Xg)
        rows.append({"value": g, "p_faible": float((P[:, 0] + P[:, 1]).mean()), "p_blanche": float(P[:, 0].mean())})
    return pd.DataFrame(rows)
