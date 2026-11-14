"""Engine consolidation P2 gate (docs/research/engine_P2_contract.md §4): the VixanaPredictor API and its
fit/predict split. Written by the helper while the final evaluation ran; NOT RUN until Claude has reviewed it and
the evaluation has ended.

Profiles: as test_parity.py. The light profile (default) switches off the neural, CPU TabICL and GPU-lane members;
``VIXANA_PARITY_PROFILE=full`` runs the presets as they are (GPU, TabICL checkpoint).

Outcome rules (P1 amendment A1): a parity case first runs the frozen-arm stand-in (``run_bundle``) twice; if the two
runs differ, the case is timing-dependent and is reported as XFAIL with the difference, never as a pass.
"""
from __future__ import annotations

import copy
import json
import os
import subprocess
import sys
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from tests.vixana_engine.test_parity import ARMS, CASES, FULL, OPTIONS, _light, _table

ROOT = Path(__file__).resolve().parents[2]


def _options(preset: str) -> dict:
    key, _ = ARMS[preset]
    return copy.deepcopy(OPTIONS[key] if FULL else _light(OPTIONS[key]))


def _frames(kind: str, n: int, threads: int = 2) -> tuple[dict, pd.DataFrame, pd.DataFrame]:
    """The P1 parity table as a bundle and as the train / eval DataFrames the API receives (same column order)."""
    t = _table(kind, n, seed=n + len(kind))
    t["threads"] = threads
    train = pd.DataFrame(t["train_features"])
    train["y"] = t["train_targets"]
    evals = pd.DataFrame(t["eval_features"])
    return t, train, evals


def _bundle(preset: str, table: dict, with_options: bool = True) -> dict:
    return {**copy.deepcopy(table), **(_options(preset) if with_options else {})}


def _fit(preset: str, table: dict, train: pd.DataFrame, evals: pd.DataFrame | None, **kw):
    from backend.vixana_engine.api import VixanaPredictor
    p = VixanaPredictor(label="y")
    return p.fit(train, time_limit=table["framework_budget_seconds"], presets=preset, seed=table["seed"],
                 num_cpus=table["threads"], options=kw.pop("options", _options(preset)), predict_batch=evals, **kw)


def _api_predictions(p, evals: pd.DataFrame) -> np.ndarray:
    if p.problem_type == "REGRESSION":
        return p.predict(evals).to_numpy(dtype=float).reshape(-1, 1)
    return p.predict_proba(evals).to_numpy(dtype=float)


def _first_frozen(preset: str, bundle: dict) -> tuple[str, np.ndarray]:
    """One run of the reference (the engine's run_bundle, tied to the frozen arm by test_parity)."""
    from backend.vixana_engine.compat import run_bundle
    a = run_bundle(preset, copy.deepcopy(bundle))
    return a["route"], np.asarray(a["predictions"], dtype=float)


def _assert_equal_or_xfail(preset: str, bundle: dict, first: tuple[str, np.ndarray], got: np.ndarray) -> None:
    """A1 (strengthened 11-09): equal passes. On a mismatch the reference runs up to 3 more times; if any run differs
    from the first (thread-ordered forest sums, T10b, or a wall-clock decision), the case is XFAIL and never a pass.
    Only a perfectly repeatable reference makes the mismatch an engine defect."""
    route, ref = first
    if got.shape == ref.shape and np.array_equal(got, ref):
        return
    for _ in range(3):
        route2, ref2 = _first_frozen(preset, bundle)
        if route2 != route or ref2.shape != ref.shape or not np.array_equal(ref, ref2):
            pytest.xfail("A1: reference not repeatable (max |delta| "
                         f"{np.max(np.abs(ref - ref2)) if ref2.shape == ref.shape else 'shape'})")
    raise AssertionError(("API differs from a repeatable reference",
                          float(np.max(np.abs(got - ref))) if got.shape == ref.shape else "shape"))


# 1. Parity ---------------------------------------------------------------------------------------------------
@pytest.mark.parametrize("threads", [1, 2])
@pytest.mark.parametrize("preset", sorted(ARMS))
@pytest.mark.parametrize("kind,n", CASES)
def test_parity_fit_then_predict(preset: str, kind: str, n: int, threads: int) -> None:
    """fit on the train part (the run also predicts the eval batch, as the frozen arm did), then predict the eval
    part: bitwise equal to run_bundle on the same bundle, with the bundle's task type and metric inferred. Run at
    threads=1 (A4) and threads=2."""
    table, train, evals = _frames(kind, n, threads=threads)
    first = _first_frozen(preset, _bundle(preset, table))
    p = _fit(preset, table, train, evals)
    assert (p.problem_type, p.eval_metric) == (table["task_type"], table["metric_id"])
    assert p.fit_summary()["class_order"] == table["class_order"]
    _assert_equal_or_xfail(preset, _bundle(preset, table), first, _api_predictions(p, evals))


def test_parity_probe_fit_characterisation() -> None:
    """CHARACTERISATION (transductive items T4-T6): fit with the default one-row probe instead of the eval batch.
    Equal to run_bundle when no eval-size rule or deadline binds; otherwise XFAIL with the difference."""
    table, train, evals = _frames("binary", 600)
    frozen = _first_frozen("best_cpu", _bundle("best_cpu", table))[1]
    p = _fit("best_cpu", table, train, None)
    got = _api_predictions(p, evals)
    if not np.array_equal(got, frozen):
        pytest.xfail(f"probe fit differs from the eval-batch fit: max |delta| {np.max(np.abs(got - frozen)):.3g}")


@pytest.mark.parametrize("preset", sorted(ARMS))
@pytest.mark.parametrize("kind,n", CASES)
def test_replay_equals_inline(preset: str, kind: str, n: int) -> None:
    """Deterministic core of the split: within ONE fit, predict() on the batch the run predicted inline returns
    the run's own eval predictions bitwise (no wall-clock decision is involved). One thread, so that forest
    predict_proba's thread-order accumulation (T10) cannot differ."""
    table, train, evals = _frames(kind, n, threads=1)
    p = _fit(preset, table, train, evals)
    assert np.array_equal(_api_predictions(p, evals), p._fitted["inline_predictions"]), (preset, kind, n)


# 2. Save / load round trip ----------------------------------------------------------------------------------
_LOAD_AND_PREDICT = """
import sys
import numpy as np
import pandas as pd
from backend.vixana_engine.api import VixanaPredictor
p = VixanaPredictor.load(sys.argv[1])
np.save(sys.argv[3], p._predict_array(pd.read_pickle(sys.argv[2])))
"""


@pytest.mark.parametrize("kind,n", [("binary", 600), ("multiclass", 600), ("regression", 600), ("binary", 200)])
def test_save_load_roundtrip_fresh_process(kind: str, n: int, tmp_path: Path) -> None:
    """save -> load in a fresh Python process -> predictions bitwise equal to those before saving; the manifest
    records the engine sources' sha256 and the fit's problem description."""
    from backend.vixana_engine.persist import source_digests
    table, train, evals = _frames(kind, n, threads=1)
    p = _fit("best_cpu", table, train, evals)
    before = p._predict_array(evals)
    directory = p.save(tmp_path / "model")
    manifest = json.loads((directory / "manifest.json").read_text())
    assert manifest["engine_sources"] == source_digests()
    assert manifest["problem_type"] == table["task_type"] and manifest["eval_metric"] == table["metric_id"]
    assert manifest["class_order"] == table["class_order"]
    assert [c["key"] for c in manifest["columns"]] == list(table["train_features"])
    evals.to_pickle(tmp_path / "evals.pkl")
    env = {**os.environ, "PYTHONPATH": str(ROOT), "PYTHONDONTWRITEBYTECODE": "1"}
    subprocess.run([sys.executable, "-c", _LOAD_AND_PREDICT, str(directory), str(tmp_path / "evals.pkl"),
                    str(tmp_path / "after.npy")], cwd=ROOT, env=env, check=True, timeout=600)
    assert np.array_equal(np.load(tmp_path / "after.npy"), before)


# 3. Batch independence ---------------------------------------------------------------------------------------
@pytest.mark.parametrize("kind,n", [("binary", 600), ("multiclass", 600), ("regression", 600), ("binary", 200)])
def test_batch_independence_characterisation(kind: str, n: int) -> None:
    """CHARACTERISATION. The synthetic tables have no date columns (T1, T2) and the ensemble is fixed at fit
    (T4-T6), so no transductive step applies: the eval rows predicted in two halves must equal one batch. The only
    reported exception is T10 (batch-shape numerics in BLAS / k-NN / torch): a difference of at most 1e-12 is
    XFAIL with its size; anything larger fails."""
    table, train, evals = _frames(kind, n, threads=1)
    p = _fit("best_cpu", table, train, evals)
    whole = p._predict_array(evals)
    half = len(evals) // 2
    parts = np.vstack([p._predict_array(evals.iloc[:half]), p._predict_array(evals.iloc[half:])])
    if not np.array_equal(parts, whole):
        delta = float(np.max(np.abs(parts - whole)))
        assert delta <= 1e-12, f"batch dependence beyond T10: max |delta| {delta}"
        pytest.xfail(f"T10 batch-shape numerics: max |delta| {delta:.3g}")


def test_date_hour_columns_depend_on_batch_characterisation() -> None:
    """CHARACTERISATION T2 (prep.py:269): the hour features exist only when the batch has a non-midnight time,
    so the column set of a predicted batch depends on its other rows."""
    from backend.vixana_engine.prep import PrepV56
    train = {"d": [f"2020-01-{1 + i % 28:02d} {i % 24:02d}:{(7 * i) % 60:02d}:00" for i in range(200)],
             "x": [float(i % 7) for i in range(200)]}
    prep = PrepV56("BINARY", ("a", "b"), 0, text=False, fast_dates=True)
    out = prep.fit_transform(train, ["a" if i % 2 else "b" for i in range(200)])
    assert "d__hour" in out
    with_time = prep.transform({"d": ["2021-03-04 08:15:00"], "x": [1.0]})
    midnight = prep.transform({"d": ["2021-03-04 00:00:00"], "x": [1.0]})
    assert "d__hour" in with_time and "d__hour" not in midnight


def test_date_format_depends_on_batch_characterisation() -> None:
    """CHARACTERISATION T1 (prep.py:62-70, fast_dates): the date format is inferred from the batch's first value
    and the whole batch falls back to per-value parsing if any value fails it, so the same string can parse to
    different dates in different batches."""
    from backend.vixana_engine.prep import PrepV56
    train = {"d": [f"2020-{1 + i % 12:02d}-{1 + i % 28:02d}" for i in range(200)], "x": [float(i) for i in range(200)]}
    prep = PrepV56("BINARY", ("a", "b"), 0, text=False, fast_dates=True)
    prep.fit_transform(train, ["a" if i % 2 else "b" for i in range(200)])
    first = prep.transform({"d": ["01/02/2020", "13/02/2020"], "x": [0.0, 0.0]})["d__month"][0]
    second = prep.transform({"d": ["13/02/2020", "01/02/2020"], "x": [0.0, 0.0]})["d__month"][1]
    assert (first, second) == (1.0, 2.0)  # "01/02/2020" is 2 January in one batch and 1 February in the other


# 4. Inference rules ------------------------------------------------------------------------------------------
@pytest.mark.parametrize("y,expected", [
    (pd.Series(["no", "yes"] * 50), ("BINARY", "roc_auc")),                                   # object, 2 classes
    (pd.Series([True, False] * 50), ("BINARY", "roc_auc")),                                   # bool
    (pd.Series(pd.Categorical(["a", "b", "c"] * 40)), ("MULTICLASS", "log_loss")),            # category
    (pd.Series(np.arange(400) % 20), ("MULTICLASS", "log_loss")),                             # int: 20 values, 5%
    (pd.Series(np.arange(400) % 2), ("BINARY", "roc_auc")),                                   # int: 2 values
])
def test_inference_classification_row(y: pd.Series, expected: tuple[str, str]) -> None:
    """§2 row 1: object / bool / category, or an integer with <= 20 values and <= 5% unique -> BINARY (roc_auc)
    or MULTICLASS (log_loss)."""
    from backend.vixana_engine.api import infer_problem
    assert infer_problem(y) == expected


@pytest.mark.parametrize("y", [
    pd.Series(np.linspace(0.0, 1.0, 100)),            # float
    pd.Series(np.arange(400) % 21),                   # int: 21 values
    pd.Series(np.arange(100) % 10),                   # int: 10 values but 10% unique
])
def test_inference_regression_row(y: pd.Series) -> None:
    """§2 row 2: otherwise -> REGRESSION, metric mae."""
    from backend.vixana_engine.api import infer_problem
    assert infer_problem(y) == ("REGRESSION", "mae")


def test_inference_positive_class_is_sorted_last() -> None:
    from backend.vixana_engine.api import target_encoding
    y, order, positive = target_encoding(pd.Series(["yes", "no", "yes"]), "BINARY", "roc_auc")
    assert (order, positive, y.tolist()) == (["no", "yes"], "yes", ["yes", "no", "yes"])
    assert target_encoding(pd.Series(["b", "a"]), "BINARY", "log_loss")[1:] == (["a", "b"], None)


def test_inference_explicit_settings_win_and_unknown_strings_raise() -> None:
    from backend.vixana_engine.api import infer_problem
    from backend.vixana_engine.config import TaskType
    assert infer_problem(pd.Series([0, 1, 2] * 40), problem_type="REGRESSION") == ("REGRESSION", "mae")
    assert infer_problem(pd.Series(["a", "b"] * 5), eval_metric="log_loss") == ("BINARY", "log_loss")
    assert infer_problem(pd.Series(["a", "b"] * 5), problem_type=TaskType.BINARY) == ("BINARY", "roc_auc")
    for bad in ("BINARY_CLASSIFICATION", "binary", "MULTICLASS_CLASSIFICATION"):
        with pytest.raises(ValueError):
            infer_problem(pd.Series(["a", "b"] * 5), problem_type=bad)
    with pytest.raises(ValueError):
        infer_problem(pd.Series(np.linspace(0, 1, 50)), eval_metric="rmse")


def test_run_bundle_refuses_unknown_task_type() -> None:
    from backend.vixana_engine.compat import run_bundle
    table, _, _ = _frames("binary", 200)
    with pytest.raises(ValueError):
        run_bundle("best_cpu", {**_bundle("best_cpu", table), "task_type": "BINARY_CLASSIFICATION"})


# 5. Refusal --------------------------------------------------------------------------------------------------
def test_load_refuses_changed_source_sha(tmp_path: Path) -> None:
    """A manifest whose engine source sha256 differs is refused; allow_version_drift=True loads it, and the
    loaded predictor still predicts what it predicted before saving."""
    from backend.vixana_engine.api import VixanaPredictor
    table, train, evals = _frames("binary", 200, threads=1)
    p = _fit("best_cpu", table, train, evals)
    before = p._predict_array(evals)
    directory = p.save(tmp_path / "model")
    manifest = json.loads((directory / "manifest.json").read_text())
    manifest["engine_sources"]["api.py"] = "0" * 64
    (directory / "manifest.json").write_text(json.dumps(manifest))
    with pytest.raises(ValueError, match="api.py"):
        VixanaPredictor.load(directory)
    loaded = VixanaPredictor.load(directory, allow_version_drift=True)
    assert np.array_equal(loaded._predict_array(evals), before)


# Closed test from engine_P1_contract.md §10 ------------------------------------------------------------------
@pytest.mark.parametrize("preset", sorted(ARMS))
def test_catboost_binary_member_uses_logloss(preset: str) -> None:
    """On a binary task the API passes task type BINARY to the core, so every fitted CatBoost member (default and
    portfolio configurations) trains with loss_function == "Logloss"."""
    from backend.vixana_engine.models.estimators import build_estimator
    assert build_estimator("catboost", {}, "BINARY", "roc_auc", 2, 0, 1, 100, None, False) \
        .get_params()["loss_function"] == "Logloss"
    table, train, evals = _frames("binary", 600, threads=1)
    p = _fit(preset, table, train, evals, keep_all_models=True)
    core = p._fitted["core"]
    assert core["task_type"] == "BINARY"
    cat = [est for name, ests in p.fitted_members().items() if core["specs"].get(name, ("",))[0] == "catboost"
           for est in ests]
    assert cat, "no fitted CatBoost member to inspect"
    assert {est.get_params()["loss_function"] for est in cat} == {"Logloss"}


# P1 amendment A3: the presets alone (full profile only: GPU lane, CPU TabICL, neural) ------------------------
@pytest.mark.skipif(not FULL, reason="presets alone need the full profile (GPU, TabICL checkpoint)")
@pytest.mark.parametrize("preset", sorted(ARMS))
def test_presets_alone(preset: str) -> None:
    """A3: fit with the preset's own options (no option blocks passed) equals run_bundle on a bundle that carries
    no option blocks either (the preset fills them in)."""
    table, train, evals = _frames("binary", 600)
    first = _first_frozen(preset, _bundle(preset, table, with_options=False))
    p = _fit(preset, table, train, evals, options={})
    _assert_equal_or_xfail(preset, _bundle(preset, table, with_options=False), first, _api_predictions(p, evals))
