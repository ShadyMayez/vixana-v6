"""T-051 COVERAGE — does the committed-recipe path actually work?

WHY THIS FILE EXISTS, stated plainly because it is the whole point.

`docs/t051_protected_partition_fit_boundary_attack.py` was committed RED before
implementation and went 9/9 green after it. Tracing the fix's own symbols
through that green run gives:

    _commit_evaluation_recipe          0 calls
    DataTransformExecutor.fit          0
    _capture_fitted_transform_state    0
    DataTransformExecutor.transform    0

**Every line the fix installed is unreachable from the instrument that
accepted it.** The frozen attack drives `_evaluate_holdout` directly with a
legacy candidate carrying no `evaluation_recipe`, so it takes the fallback
branch, where `feature_transformer is None` and the protected frame is passed
through with its engineered features simply never computed. ROW-INVARIANCE is
trivially satisfied when the row-dependent feature does not exist. The greens
are true and they do not mean what the package claims.

This is the 0-BLIND family: the success condition was met precisely BECAUSE the
check could not observe the mechanism.

⚠ HONEST PROVENANCE, stated rather than buried: unlike the frozen attack, this
file was written AFTER reading the implementation. That makes it weaker
evidence — it is coverage of a known design, not a blind pre-commitment. It is
recorded that way on purpose. Its job is narrow: establish that the committed
path exists, is reached, is non-vacuous, and is faithful.

CLOSED LIST — 6 checks, no additions after the first run.
  U-A  CONTROL       -- committing a recipe yields real fitted transform state
  U-B  NON-VACUITY   -- the engineered column REACHES the model on protected
                        data. This is the check whose absence let the frozen
                        attack pass on a degraded path.
  U-C  ROW-INVARIANCE-- on the committed path, retained rows are unchanged when
                        unrelated protected rows are removed
  U-D  FIDELITY      -- protected feature values are the SEARCH statistics
                        applied, not the protected frame's own recomputed
  U-E  THRESHOLD     -- the threshold scoring protected data came from search
                        OOF, and the score is reproducible at it
  U-F  DISCRIMINATION-- a scorer that refits on protected data must FAIL C and D

NOT_EXERCISED counts as a FAILURE, never a skip (rule 0ao).
"""

from __future__ import annotations

import importlib.util
import sys
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO))

_FROZEN = REPO / "docs" / "t051_protected_partition_fit_boundary_attack.py"


def _load_frozen() -> Any:
    """Reuse the frozen attack's study/spy builders WITHOUT modifying it."""
    spec = importlib.util.spec_from_file_location("t051_frozen", _FROZEN)
    module = importlib.util.module_from_spec(spec)
    sys.modules["t051_frozen"] = module  # dataclasses need the module registered
    spec.loader.exec_module(module)
    return module


frozen = _load_frozen()
Report = frozen.Report
PASSED, FAILED, NOT_EXERCISED = frozen.PASSED, frozen.FAILED, frozen.NOT_EXERCISED
TARGET = frozen.TARGET
SEED = frozen.SEED


class ColumnSpy:
    """Like the frozen ModelSpy, but also records the COLUMN NAMES handed over.

    The frozen spy digests columns into a hash, which proves two runs matched
    but cannot answer "was the engineered feature present at all?". That
    question is the one that mattered.
    """

    def __init__(self, inner: Any) -> None:
        self._inner = inner
        self.calls: list[dict[str, Any]] = []

    @property
    def feature_names_in_(self) -> Any:
        return getattr(self._inner, "feature_names_in_", [])

    def _record(self, kind: str, X: Any, out: Any) -> None:
        cols = list(map(str, X.columns)) if isinstance(X, pd.DataFrame) else []
        frame = X if isinstance(X, pd.DataFrame) else pd.DataFrame(np.asarray(X))
        self.calls.append(
            {
                "kind": kind,
                "cols": cols,
                "frame": frame.copy(),
                "rows": frozen._row_digests(X),
                "out": np.asarray(out),
            }
        )

    def predict(self, X: Any) -> Any:
        out = self._inner.predict(X)
        self._record("predict", X, out)
        return out

    def predict_proba(self, X: Any) -> Any:
        out = self._inner.predict_proba(X)
        self._record("predict_proba", X, out)
        return out

    def __getattr__(self, item: str) -> Any:
        return getattr(self._inner, item)


def build_committed_result(df_search: pd.DataFrame) -> dict[str, Any] | None:
    """Finalist + a recipe committed through the PRODUCTION entry point.

    Returns None if the transform layer yields no group-relative column, in
    which case dependents report NOT_EXERCISED rather than skipping.
    """
    from backend.brain.v5.v5_pipeline import V5Pipeline

    candidate = frozen.freeze_engineered_candidate(df_search)
    if candidate is None:
        return None

    search = df_search.copy()
    search["_row_id"] = [f"s{i}" for i in range(len(search))]

    # OOF probabilities from the finalist itself, so the committed threshold is
    # derived from SEARCH rows and nothing else.
    feat = frozen.DataTransformExecutor(
        search.copy(), target_col=TARGET, plan={}
    ).engineer_features_global() if hasattr(frozen, "DataTransformExecutor") else None
    if feat is None:
        from backend.brain.v5.data_transforms import DataTransformExecutor

        feat = DataTransformExecutor(search.copy(), target_col=TARGET, plan={}).engineer_features_global()
    X = feat[candidate["feature_cols"]].astype(float).fillna(0.0)
    proba = candidate["pipeline"].predict_proba(X)
    candidate["oof_predictions"] = {
        row_id: [float(p0), float(p1)] for row_id, (p0, p1) in zip(search["_row_id"], proba)
    }

    pipe = object.__new__(V5Pipeline)
    pipe.latest_h1_plan = {}
    pipe._commit_evaluation_recipe(candidate, search, TARGET)
    return {"result": candidate, "search": search, "pipeline_shell": pipe}


def score_committed(result: dict[str, Any], df_prot: pd.DataFrame) -> tuple[float | None, str | None, ColumnSpy]:
    """Drive `_evaluate_holdout` with a result that HAS a committed recipe."""
    from backend.brain.v5.v5_pipeline import V5Pipeline

    spy = ColumnSpy(result["pipeline"])
    scored = dict(result)
    scored["pipeline"] = spy
    pipe = object.__new__(V5Pipeline)
    pipe.latest_h1_plan = {}
    score, error = pipe._evaluate_holdout(scored, df_prot.copy(), TARGET)
    return score, error, spy


# --------------------------------------------------------------------------
# checks
# --------------------------------------------------------------------------


def check_control(rep: Report, committed: dict[str, Any] | None) -> None:
    c = rep.add("U-A", "CONTROL -- committing a recipe yields real fitted transform state")
    if committed is None:
        c.detail = "transform layer produced no group-relative column; precondition failed -- reported, not skipped"
        return
    recipe = committed["result"].get("evaluation_recipe")
    if not isinstance(recipe, dict):
        c.status = FAILED
        c.detail = "_commit_evaluation_recipe did not attach an 'evaluation_recipe'"
        return
    transformer = recipe.get("feature_transformer")
    state = getattr(transformer, "fitted_transform_state_", None)
    if transformer is None or not isinstance(state, dict):
        c.status = FAILED
        c.detail = f"recipe carries no fitted transformer (transformer={transformer!r})"
        return
    captured = {k: len(v) for k, v in state.items() if hasattr(v, "__len__")}
    if not any(captured.values()):
        c.status = FAILED
        c.detail = f"transform state captured NOTHING: {captured}. Any downstream pass would be vacuous."
        return
    c.status = PASSED
    c.detail = f"recipe committed; captured {captured}; task_type={recipe['task_type']}; tau={recipe['decision_threshold']}"


def check_non_vacuity(rep: Report, committed: dict[str, Any] | None, df_prot: pd.DataFrame) -> None:
    c = rep.add("U-B", "NON-VACUITY -- the engineered column REACHES the model on protected data")
    if committed is None:
        c.detail = "no engineered candidate available; precondition failed -- reported, not skipped"
        return
    engineered = committed["result"]["_engineered_col"]
    score, error, spy = score_committed(committed["result"], df_prot)
    if not spy.calls:
        c.status = FAILED
        c.detail = f"model never called (score={score}, error={error}); the boundary was not observed"
        return
    cols = spy.calls[0]["cols"]
    if engineered not in cols:
        c.status = FAILED
        c.detail = (
            f"the finalist consumes '{engineered}' but it was NOT handed to the model. "
            f"Columns seen: {cols}. ROW-INVARIANCE over a matrix missing the row-dependent "
            f"feature is vacuous -- this is exactly how the frozen attack went green on the "
            f"fallback branch (score there fell to chance, 0.5299, with NO error raised)."
        )
        return
    c.status = PASSED
    c.detail = f"'{engineered}' present in the matrix handed to the model; cols={cols}; score={score}"


def check_row_invariance(rep: Report, committed: dict[str, Any] | None, df_prot: pd.DataFrame) -> None:
    c = rep.add("U-C", "ROW-INVARIANCE on the committed path")
    if committed is None:
        c.detail = "no engineered candidate available; precondition failed -- reported, not skipped"
        return
    keep = df_prot.iloc[: len(df_prot) // 2].copy()
    _, err_full, spy_full = score_committed(committed["result"], df_prot)
    _, err_sub, spy_sub = score_committed(committed["result"], keep)
    if not spy_full.calls or not spy_sub.calls:
        c.status = FAILED
        c.detail = f"model not called on both runs (full_err={err_full}, subset_err={err_sub})"
        return
    full_rows = spy_full.calls[0]["rows"][: len(keep)]
    sub_rows = spy_sub.calls[0]["rows"]
    changed = sum(1 for a, b in zip(full_rows, sub_rows) if a != b)
    if changed:
        c.status = FAILED
        c.detail = f"{changed}/{len(sub_rows)} retained rows changed when unrelated protected rows were removed"
        return
    c.status = PASSED
    c.detail = f"all {len(sub_rows)} retained rows byte-identical across full and subset scoring"


def check_fidelity(rep: Report, committed: dict[str, Any] | None, df_prot: pd.DataFrame) -> None:
    c = rep.add("U-D", "FIDELITY -- protected features are the SEARCH statistics applied")
    if committed is None:
        c.detail = "no engineered candidate available; precondition failed -- reported, not skipped"
        return
    from backend.brain.v5.data_transforms import DataTransformExecutor

    engineered = committed["result"]["_engineered_col"]
    _, _, spy = score_committed(committed["result"], df_prot)
    if not spy.calls or engineered not in spy.calls[0]["cols"]:
        c.status = FAILED
        c.detail = "the engineered column never reached the model; fidelity is unmeasurable (see U-B)"
        return
    observed = spy.calls[0]["frame"][engineered].to_numpy(dtype=float)

    # The counterfactual: what the value WOULD be if recomputed on the protected
    # frame. If the two are equal the check cannot discriminate, and that is a
    # failure of the instrument, reported as such.
    refit = DataTransformExecutor(df_prot.copy(), target_col=TARGET, plan={}).engineer_features_global()
    protected_own = refit[engineered].to_numpy(dtype=float)
    transformer = committed["result"]["evaluation_recipe"]["feature_transformer"]
    committed_frame = transformer.transform(df_prot.copy())
    search_applied = committed_frame[engineered].to_numpy(dtype=float)

    if np.allclose(protected_own, search_applied, equal_nan=True):
        c.detail = (
            "search-applied and protected-recomputed values are identical, so this check "
            "cannot tell them apart; precondition failed -- reported, not skipped"
        )
        return
    if not np.allclose(observed, search_applied, equal_nan=True):
        c.status = FAILED
        c.detail = "the values handed to the model match neither the committed search statistics nor a clean recompute"
        return
    n_diff = int(np.sum(~np.isclose(observed, protected_own, equal_nan=True)))
    c.status = PASSED
    c.detail = (
        f"'{engineered}' matches the committed SEARCH statistics; it differs from a "
        f"protected-frame recompute on {n_diff}/{len(observed)} rows, so the check discriminates"
    )


def check_threshold(rep: Report, committed: dict[str, Any] | None, df_prot: pd.DataFrame) -> None:
    c = rep.add("U-E", "THRESHOLD -- protected scoring uses the search-committed tau")
    if committed is None:
        c.detail = "no engineered candidate available; precondition failed -- reported, not skipped"
        return
    from sklearn.metrics import accuracy_score, balanced_accuracy_score

    recipe = committed["result"]["evaluation_recipe"]
    tau = recipe["decision_threshold"]
    score, error, spy = score_committed(committed["result"], df_prot)
    if score is None or not spy.calls:
        c.status = FAILED
        c.detail = f"no score produced (error={error}); the threshold's effect is unobservable"
        return
    proba = next((c_["out"] for c_ in spy.calls if c_["kind"] == "predict_proba"), None)
    if proba is None or proba.ndim != 2:
        c.detail = "no probability call observed; precondition failed -- reported, not skipped"
        return
    preds = (proba[:, 1] >= tau).astype(int)
    y = df_prot[TARGET].to_numpy()
    reproducible = {
        "accuracy": float(accuracy_score(y, preds)),
        "balanced_accuracy": float(balanced_accuracy_score(y, preds)),
    }
    if not any(np.isclose(score, v) for v in reproducible.values()):
        c.status = FAILED
        c.detail = f"score {score:.6f} is not reproducible at the committed tau={tau} {reproducible}"
        return
    c.status = PASSED
    c.detail = f"score {score:.6f} reproducible at the committed tau={tau} {reproducible}"


def check_discrimination(rep: Report, committed: dict[str, Any] | None, df_prot: pd.DataFrame) -> None:
    c = rep.add("U-F", "DISCRIMINATION -- a refit-on-protected scorer must FAIL C and D")
    if committed is None:
        c.detail = "no engineered candidate available; precondition failed -- reported, not skipped"
        return
    from backend.brain.v5.data_transforms import DataTransformExecutor

    engineered = committed["result"]["_engineered_col"]
    cols = committed["result"]["feature_cols"]
    model = committed["result"]["pipeline"]

    def refit_scorer(frame: pd.DataFrame) -> tuple[list[str], np.ndarray]:
        feat = DataTransformExecutor(frame.copy(), target_col=TARGET, plan={}).engineer_features_global()
        X = feat[cols].astype(float).fillna(0.0)
        return frozen._row_digests(X), X[engineered].to_numpy(dtype=float)

    keep = df_prot.iloc[: len(df_prot) // 2].copy()
    full_rows, _ = refit_scorer(df_prot)
    sub_rows, _ = refit_scorer(keep)
    changed = sum(1 for a, b in zip(full_rows[: len(sub_rows)], sub_rows) if a != b)
    if changed == 0:
        c.status = FAILED
        c.detail = (
            "a scorer that deliberately refits group statistics on the protected frame was NOT "
            "caught by the ROW-INVARIANCE construction; the checks do not discriminate"
        )
        return
    c.status = PASSED
    c.detail = f"the refit-on-protected scorer moves {changed}/{len(sub_rows)} retained rows; checks discriminate"


def main() -> int:
    rep = Report()
    study = frozen.build_study()
    committed = build_committed_result(study["search"])
    prot = study["confirmation"]

    check_control(rep, committed)
    check_non_vacuity(rep, committed, prot)
    check_row_invariance(rep, committed, prot)
    check_fidelity(rep, committed, prot)
    check_threshold(rep, committed, prot)
    check_discrimination(rep, committed, prot)

    print()
    print("=" * 78)
    print("T-051 COVERAGE -- the committed-recipe path")
    print("=" * 78)
    return rep.emit()


if __name__ == "__main__":
    raise SystemExit(main())
