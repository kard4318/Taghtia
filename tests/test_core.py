"""Tests unitaires des briques de base (lancer : ``python -m pytest -q`` depuis la racine)."""
import sys
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from taghtia import grid, io, model, national, survey, validation  # noqa: E402


# ---------------------------------------------------------------- grille Ookla (quadkey)
def test_quadkey_known_value():
    # Bing Maps : tuile (x=3, y=5, zoom=3) -> quadkey "213"
    assert grid.tile_to_quadkey(3, 5, 3) == "213"


def test_quadkey_roundtrip_tunis():
    lon, lat = 10.1815, 36.8065  # Tunis
    x, y = grid.lonlat_to_tile(lon, lat, 16)
    qk = grid.tile_to_quadkey(int(x), int(y), 16)
    c = io._quadkey_to_lonlat(pd.Series([qk])).iloc[0]
    lon0, lat0, lon1, lat1 = grid.tile_bounds(int(x), int(y), 16)
    assert lon0 <= c.tile_x <= lon1 and lat0 <= c.tile_y <= lat1
    assert abs(c.tile_x - lon) < 0.01 and abs(c.tile_y - lat) < 0.01


# ---------------------------------------------------------------- classes de couverture
def test_classify_coverage_thresholds():
    t = {"zone_blanche_max_mbps": 5, "zone_grise_max_mbps": 20}
    out = model.classify_coverage([0, 4.99, 5, 19.9, 20, 300], t)
    assert list(out) == ["zone blanche", "zone blanche", "zone grise", "zone grise", "couvert", "couvert"]


def test_fit_thresholds_reproduces_prevalence():
    rng = np.random.default_rng(0)
    n = 5000
    obs = rng.choice(list(model.COVERAGE_LABELS), size=n, p=[0.1, 0.3, 0.6])
    P = rng.dirichlet([1, 1, 1], size=n)
    thr = model.fit_thresholds(P, obs)
    pred = model.classify_from_proba(P[:, 0], P[:, 0] + P[:, 1], thr)
    assert abs(np.mean(pred == "zone blanche") - 0.1) < 0.01
    assert abs(np.mean(pred != "couvert") - 0.4) < 0.02


def test_spatial_blocks_group_nearby_tiles():
    g = model.spatial_blocks(np.array([100.0, 4900.0, 5100.0]), np.array([0.0, 0.0, 0.0]), 5000)
    assert g[0] == g[1] != g[2]


def test_bundle_roundtrip(tmp_path):
    from sklearn.ensemble import RandomForestClassifier, RandomForestRegressor

    rng = np.random.default_rng(1)
    X = pd.DataFrame({"a": rng.random(200), "b": rng.random(200)})
    y = np.log1p(40 * X["a"].to_numpy())
    reg = RandomForestRegressor(n_estimators=10, random_state=0).fit(X, y)
    clf = RandomForestClassifier(n_estimators=10, random_state=0).fit(X, model.classify_coverage(np.expm1(y)))
    p = model.save_bundle(tmp_path / "m.joblib", reg, clf, ["a", "b"], {"t_blanche": 0.5, "t_faible": 0.5})
    out = model.predict_with_bundle(model.load_bundle(p), X)
    assert p.with_suffix(".json").exists()
    assert set(out.coverage_class) <= set(model.COVERAGE_LABELS)
    assert np.allclose(out.p_blanche + out.p_grise + out.p_couvert, 1)


# ---------------------------------------------------------------- utilitaires
@pytest.mark.parametrize("name,slug", [("Médenine", "medenine"), ("Ben Arous", "benarous"), ("Tunisie", "tunisie")])
def test_slugify(name, slug):
    assert national.slugify(name) == slug


def test_xlsform_and_validation(tmp_path):
    ck = pd.DataFrame({"id_terrain": ["NAB-01", "NAB-02"], "governorate": ["Nabeul", "Nabeul"],
                       "place_type": ["ecole", "sante"], "name": ["A", None],
                       "coverage_class": ["zone blanche", "couvert"], "dl_mbps_pred": [3.0, 40.0]})
    xf = survey.write_xlsform(ck, tmp_path / "f.xlsx", "f", "Test", "1")
    ch = pd.read_excel(xf, sheet_name="choices")
    assert {"NAB-01", "NAB-02", "autre"} <= set(ch.name)

    s = pd.DataFrame({"id_terrain": ["NAB-01", "NAB-01", "NAB-02"], "debit_dl": [2.0, 4.0, 50.0]})
    places = validation.summarize_places(s)
    V = validation.attach_predictions(places, ck, None)
    res = validation.compare(V)
    assert res["n_lieux"] == 2 and res["exactitude"] == 1.0
