"""V6.0 enhancement data layer (backend/vixana_engine/datalayer.py): OAFE, CatPrep, LightAutoML frequency encoding
and auto-typing, MLJAR random-probe selection; leakage tests (a generator's statistics never touch held-out rows).
Tiny synthetic tables only. RESEARCH_ONLY_NOT_PRODUCTION_QUALIFIED."""
from __future__ import annotations

import numpy as np
import pandas as pd
import pytest

from backend.vixana_engine import datalayer as dl


def _table(n=400, seed=0, k=2):
    rng = np.random.default_rng(seed)
    a, b, c = rng.normal(size=n), rng.uniform(1, 3, n), rng.integers(0, 50, n).astype(float)
    city = rng.choice(list("abcdef"), n)
    shop = rng.choice(list("pqr"), n)
    code = rng.choice([3.0, 7.0, 11.0, 19.0], n)  # a numeric-coded category whose effect is not monotone
    effect = {3.0: 1.5, 7.0: -1.5, 11.0: 1.0, 19.0: -1.0}
    s = a * b + (city == "b") * 1.0 + np.vectorize(effect.get)(code) + rng.normal(scale=0.3, size=n)
    X = pd.DataFrame({"a": a, "b": b, "c": c, "code": code, "city": pd.Categorical(city), "shop": pd.Categorical(shop)})
    X.loc[rng.random(n) < 0.05, "a"] = np.nan
    if k == 1:
        return X, s
    if k == 2:
        return X, (s > np.median(s)).astype(int)
    return X, np.digitize(s, np.quantile(s, [1 / 3, 2 / 3]))


# ---------------------------------------------------------------- OAFE
def test_oafe_expressions_follow_ag_order_and_caps():
    X, _ = _table()
    ex = dl.oafe_expressions(X, 3)
    assert ex == dl.oafe_expressions(X, 3)  # seeded
    leaves = {leaf for e in ex for leaf in dl._leaves(e)}
    assert leaves <= {"a", "b", "c", "code"}  # numerics only (category columns never)
    order2 = [e for e in ex if all(isinstance(x, str) for x in e[1:])]
    pairs = {tuple(sorted(e[1:])) for e in order2}
    assert len(order2) == 5 * len(pairs)  # ÷ × − + and the reversed ÷ per sampled pair
    order3 = [e for e in ex if e not in order2]
    assert order3 and all(len(dl._leaves(e)) == 3 and len(set(dl._leaves(e))) == 3 for e in order3)
    keys = [dl._canon(e) for e in order3]
    assert len(keys) == len(set(keys))  # no duplicate after the canonical key
    assert len(dl.oafe_expressions(X, 3, max_new=7)) == 7


def test_oafe_basic_filter_drops_low_cardinality_and_imbalanced():
    rng = np.random.default_rng(1)
    X = pd.DataFrame({"x": rng.normal(size=200), "two": rng.integers(0, 2, 200).astype(float),
                      "mode": np.where(rng.random(200) < 0.95, 1.0, rng.normal(size=200)),
                      "nan": np.where(rng.random(200) < 0.97, np.nan, 1.0), "y": rng.normal(size=200)})
    assert dl._basic_filter(X, rng) == ["x", "y"]


def test_oafe_target_free_and_row_wise():
    X, y = _table()
    tr, te = X.iloc[:300], X.iloc[300:]
    Xa, (Ta,), note = dl.oafe(tr, y[:300], [te], 2, False, 5)
    Xb, (Tb,), _ = dl.oafe(tr, 1 - y[:300], [te], 2, False, 5)  # another target: the same features
    pd.testing.assert_frame_equal(Xa, Xb)
    pd.testing.assert_frame_equal(Ta, Tb)
    assert note.startswith("oafe: ") and list(Ta.columns) == list(Xa.columns)
    assert not np.isinf(Ta.select_dtypes("number").to_numpy()).any()
    col = "__oafe_(a*b)" if "__oafe_(a*b)" in Ta.columns else "__oafe_(b*a)"
    if col in Ta.columns:
        np.testing.assert_allclose(Ta[col], (te.a * te.b).astype("float32"), rtol=1e-6)


# ---------------------------------------------------------------- CatPrep
def test_catprep_columns_and_oof_encoding():
    X, y = _table()
    Xa, (Ta,), note = dl.catprep(X.iloc[:300], y[:300], [X.iloc[300:]], 2, False, 4)
    new = [c for c in Xa.columns if c not in X.columns]
    assert {"__te_city_0", "__te_shop_0", "__te_city&shop_0"} <= set(new)
    assert any(c.endswith("_ratio") for c in new) and any(c.endswith("_pct") for c in new)
    assert "catprep:" in note and list(Ta.columns) == list(Xa.columns)
    pct = Ta[[c for c in new if c.endswith("_pct")]].to_numpy()
    assert np.nanmin(pct) >= 0 and np.nanmax(pct) <= 1
    # out-of-fold: a row's own target never enters its own encoding (regression: the folds do not depend on y)
    yr = y[:300].astype(float)
    Xr1, _, _ = dl.catprep(X.iloc[:300], yr, [], 1, True, 4)
    yr2 = yr.copy()
    yr2[0] += 100.0
    Xr2, _, _ = dl.catprep(X.iloc[:300], yr2, [], 1, True, 4)
    own = [b for _, b in dl._folds(300, yr, True, 4) if 0 in b][0]
    assert (Xr1.loc[own, "__te_city_0"] == Xr2.loc[own, "__te_city_0"]).all()
    assert (Xr1["__te_city_0"] != Xr2["__te_city_0"]).any()  # other folds' rows do see row 0


def test_catprep_multiclass_width_and_spearman_cut(monkeypatch):
    X, y = _table(k=3)
    Xa, _, _ = dl.catprep(X, y, [], 3, False, 1)
    assert {"__te_city_0", "__te_city_1", "__te_city_2"} <= set(Xa.columns)
    monkeypatch.setattr(dl, "SPEARMAN_MAX", 5)
    monkeypatch.setattr(dl.spearman_keep, "__defaults__", (5,))
    Xs, _, _ = dl.catprep(X, y, [], 3, False, 1)
    assert sum(c not in X.columns for c in Xs.columns) == 5


def test_spearman_keep_ranks_by_target_correlation():
    rng = np.random.default_rng(0)
    y = rng.normal(size=300)
    cols = {"strong": y + rng.normal(scale=0.1, size=300), "weak": rng.normal(size=300), "const": np.ones(300),
            "mid": y + rng.normal(scale=2, size=300)}
    assert dl.spearman_keep(cols, y.reshape(-1, 1), 2) == ["strong", "mid"]


# ---------------------------------------------------------------- LightAutoML
def test_ginic_matches_lightautoml_definition():
    a = np.array([0, 0, 1, 1, 1.0])
    assert dl.ginic(a, a) != 0 and dl.gini_normalized(a.reshape(-1, 1), a.reshape(-1, 1), np.ones(5, bool)) == 1.0
    assert dl.gini_normalized(a.reshape(-1, 1), -a.reshape(-1, 1), np.ones(5, bool)) == pytest.approx(1.0)


def test_autotype_finds_numeric_coded_category():
    X, y = _table(n=1200, seed=3)
    stat = dl.autotype_stats(X, y, 2, False, 0)
    cats, _ = dl.autotype_categories(stat)
    assert "code" in cats and "b" not in cats and "a" not in cats


def test_frequency_and_autotype_in_datalayer_fit_on_rows_only():
    X, y = _table(n=600, seed=2)
    layer = dl.DataLayer(auto_typing=True, freq_encoding=True, probe_select=False, probe_min_cols=200, k=2,
                         regression=False, seed=0, threads=1)
    tr = np.arange(400)
    Xt, (Xv,) = layer(tr, y[tr], X.iloc[tr], [X.iloc[400:]])
    assert isinstance(Xt["code"].dtype, pd.CategoricalDtype)
    assert "__freq_city" in Xt.columns and "__freq_code" in Xt.columns
    counts = X.iloc[tr]["city"].value_counts()
    np.testing.assert_array_equal(Xv["__freq_city"].to_numpy(), X.iloc[400:]["city"].map(counts).astype(float).to_numpy())
    # unseen level -> 1 (LightAutoML FreqEncoder)
    Z = X.iloc[400:].copy()
    Z["city"] = pd.Categorical(["zz"] * len(Z))
    _, (Zv,) = layer(tr, y[tr], X.iloc[tr], [Z])
    assert (Zv["__freq_city"] == 1).all()


# ---------------------------------------------------------------- MLJAR
def test_probe_drops_noise_on_wide_table():
    rng = np.random.default_rng(0)
    n, p = 500, 40
    X = pd.DataFrame(rng.normal(size=(n, p)), columns=[f"n{j}" for j in range(p)])
    y = ((X.n0 + X.n1 - X.n2) > 0).astype(int).to_numpy()
    drop = dl.probe_drop(X, y, 2, False, 0, 1)
    assert not {"n0", "n1", "n2"} & set(drop)
    assert len(drop) >= p // 2  # most noise columns fall at or below the probe
    assert len(drop) < p


def test_probe_respects_min_cols():
    X, y = _table()
    layer = dl.DataLayer(auto_typing=False, freq_encoding=False, probe_select=True, probe_min_cols=200, k=2,
                         regression=False, seed=0, threads=1)
    Xt, _ = layer(None, y, X, [])
    assert list(Xt.columns) == list(X.columns)  # 6 columns < 200: no selection


# ---------------------------------------------------------------- leakage
GENERATORS = {
    "oafe": lambda Xt, yt, o, k, r: dl.oafe(Xt, yt, o, k, r, 3)[:2],
    "catprep": lambda Xt, yt, o, k, r: dl.catprep(Xt, yt, o, k, r, 3)[:2],
    "datalayer": lambda Xt, yt, o, k, r: dl.DataLayer(auto_typing=True, freq_encoding=True, probe_select=True,
                                                      probe_min_cols=2, k=k, regression=r, seed=3, threads=1)
    (np.arange(len(Xt)), yt, Xt, o),
}


@pytest.mark.parametrize("gen", sorted(GENERATORS))
@pytest.mark.parametrize("k", [1, 2, 3])
def test_no_statistic_touches_held_out_rows(gen, k):
    """Fold-fitted generators: (1) the training-row output cannot change when the held-out rows change (their
    features are replaced, their labels are never passed); (2) a held-out row's output depends on that row and the
    training rows only (changing other held-out rows leaves it unchanged)."""
    X, y = _table(n=360, seed=7, k=k)
    regression = k == 1
    tr, ho = X.iloc[:240], X.iloc[240:]
    f = GENERATORS[gen]
    A_tr, (A_ho,) = f(tr, y[:240], [ho], k, regression)
    rng = np.random.default_rng(11)
    ho2 = ho.copy()
    for c in ho2.columns:
        if isinstance(ho2[c].dtype, pd.CategoricalDtype):
            ho2[c] = pd.Categorical(rng.choice(ho2[c].cat.categories, len(ho2)), categories=ho2[c].cat.categories)
        else:
            ho2[c] = rng.permutation(ho2[c].to_numpy()) * 3.0 + 1.0
    B_tr, (B_ho,) = f(tr, y[:240], [ho2], k, regression)
    pd.testing.assert_frame_equal(A_tr, B_tr)
    # row-wise: change only the second half of the held-out rows; the first half is unchanged
    ho3 = ho.copy()
    half = len(ho3) // 2
    for j in range(ho3.shape[1]):
        ho3.iloc[half:, j] = ho2.iloc[half:, j].to_numpy()
    _, (C_ho,) = f(tr, y[:240], [ho3], k, regression)
    pd.testing.assert_frame_equal(A_ho.iloc[:half], C_ho.iloc[:half])
