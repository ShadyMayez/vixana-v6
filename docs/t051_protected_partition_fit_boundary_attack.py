#!/usr/bin/env python3
"""T-051 — protected-partition fit boundary attack.

ONE proposition, stated as the owner ruled it:

    No fit, selection, or optimisation touches the confirmation or terminal
    partition. Those partitions are transformed by a committed recipe and
    scored. Nothing is learned from them.

This is a BOUNDARY check, deliberately not an implementation check. It never
reads `_evaluate_holdout`'s source, never asserts a call count, and never names
`optimize_threshold_oof` or `engineer_features_global`. It observes only what
crosses the boundary of the protected partition:

  * the feature matrix handed to the frozen model, and
  * the score handed back.

It must therefore survive the T-018 §5 refactor that immediately follows it.

The two invariances, both black-box:

  ROW-INVARIANCE    The prediction for row i must not depend on which OTHER
                    rows are present in the protected partition. Any statistic
                    fitted on the frame -- a frequency map, a group mean, a
                    z-score, a min-max range -- breaks this, because removing
                    unrelated rows moves the retained rows' features.

  LABEL-INDEPENDENCE
                    The returned score must equal the score recomputed from the
                    model's own probability output at the committed threshold.
                    A threshold selected against the protected labels can only
                    raise accuracy above the committed-threshold value, so an
                    inequality here is a one-directional signal that a
                    selection consumed the labels.

CONTROL comes first: if the harness observes no model call, every check below it
is vacuous and the run is a failure, not a pass. DISCRIMINATION comes last: a
clean reference scorer must PASS the same checks, or the instrument is broken
rather than the code.

`NOT_EXERCISED` is a FAILURE. No check may silently skip on a failed
precondition (rule 0ao -- three silent-skip sites were found this way at T-013).

Run:  backend/.venv312/bin/python docs/t051_protected_partition_fit_boundary_attack.py
Exit: 0 if every check PASSED, 1 otherwise.
"""

from __future__ import annotations

import hashlib
import sys
import traceback
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO))

SEED = 20260811
TARGET = "label"
COMMITTED_TAU = 0.50  # the default decision threshold, i.e. "nothing was selected"


# --------------------------------------------------------------------------
# result vocabulary
# --------------------------------------------------------------------------

PASSED = "PASSED"
FAILED = "FAILED"
NOT_EXERCISED = "NOT_EXERCISED"  # a FAILURE -- the check could not run


@dataclass
class Check:
    ident: str
    title: str
    status: str = NOT_EXERCISED
    detail: str = "check did not run"

    @property
    def ok(self) -> bool:
        return self.status == PASSED


@dataclass
class Report:
    checks: list[Check] = field(default_factory=list)

    def add(self, ident: str, title: str) -> Check:
        c = Check(ident, title)
        self.checks.append(c)
        return c

    def emit(self) -> int:
        print()
        print("=" * 78)
        print("T-051 protected-partition fit boundary")
        print("=" * 78)
        width = max(len(c.ident) for c in self.checks)
        for c in self.checks:
            print(f"  [{c.status:<13}] {c.ident:<{width}}  {c.title}")
            print(f"      {c.detail}")
        n_pass = sum(1 for c in self.checks if c.status == PASSED)
        n_fail = sum(1 for c in self.checks if c.status == FAILED)
        n_ni = sum(1 for c in self.checks if c.status == NOT_EXERCISED)
        print("-" * 78)
        print(f"  {len(self.checks)} checks - {n_pass} PASSED, {n_fail} FAILED, {n_ni} NOT_EXERCISED")
        print("  NOT_EXERCISED counts as failure.")
        print("=" * 78)
        return 0 if n_pass == len(self.checks) else 1


# --------------------------------------------------------------------------
# the spy -- records what crosses the model boundary
# --------------------------------------------------------------------------


def _frame_digest(X: Any) -> str:
    """Stable digest of a feature matrix, column-name aware."""
    if isinstance(X, pd.DataFrame):
        cols = list(map(str, X.columns))
        arr = X.to_numpy(dtype=object)
    else:
        cols = []
        arr = np.asarray(X, dtype=object)
    payload = repr(cols).encode("utf-8") + b"|" + repr(arr.tolist()).encode("utf-8")
    return hashlib.sha256(payload).hexdigest()


def _row_digests(X: Any) -> list[str]:
    """Per-row digest, so a subset run can be aligned against a full run."""
    if isinstance(X, pd.DataFrame):
        cols = sorted(map(str, X.columns))
        frame = X.reindex(columns=[c for c in X.columns if str(c) in set(cols)])
        rows = frame.to_numpy(dtype=object).tolist()
    else:
        rows = np.asarray(X, dtype=object).tolist()
        cols = []
    return [
        hashlib.sha256((repr(cols) + "|" + repr(r)).encode("utf-8")).hexdigest()
        for r in rows
    ]


class ModelSpy:
    """Wraps a frozen candidate and records every (X, output) at the boundary.

    Deliberately a proxy rather than a monkeypatch of pipeline internals: the
    thing under test is what the scorer *hands* the model, which is exactly the
    quantity a refactor must preserve.
    """

    def __init__(self, inner: Any) -> None:
        self._inner = inner
        self.calls: list[dict[str, Any]] = []

    # the scorer probes for these; forward faithfully
    @property
    def feature_names_in_(self) -> Any:
        return getattr(self._inner, "feature_names_in_", [])

    def predict(self, X: Any) -> Any:
        out = self._inner.predict(X)
        self.calls.append(
            {"kind": "predict", "digest": _frame_digest(X), "rows": _row_digests(X), "out": np.asarray(out)}
        )
        return out

    def predict_proba(self, X: Any) -> Any:
        out = self._inner.predict_proba(X)
        self.calls.append(
            {"kind": "predict_proba", "digest": _frame_digest(X), "rows": _row_digests(X), "out": np.asarray(out)}
        )
        return out

    def __getattr__(self, item: str) -> Any:
        return getattr(self._inner, item)

    # --- accessors -------------------------------------------------------

    @property
    def observed(self) -> bool:
        return bool(self.calls)

    def last_proba(self) -> np.ndarray | None:
        for call in reversed(self.calls):
            if call["kind"] == "predict_proba":
                return call["out"]
        return None

    def row_map(self) -> dict[str, tuple]:
        """row digest -> the row's position, from the first observed call."""
        if not self.calls:
            return {}
        return {d: (i,) for i, d in enumerate(self.calls[0]["rows"])}


# --------------------------------------------------------------------------
# fixture -- a study whose protected partitions WILL move if anything is fitted
# --------------------------------------------------------------------------


def build_study(n_search: int = 400, n_prot: int = 120) -> dict[str, Any]:
    """Synthetic binary study with a categorical column and group structure.

    The categorical column exists so that frame-fitted statistics (frequency
    maps, group means, group min-max) have something to latch onto. Without it
    ROW-INVARIANCE could pass vacuously.
    """
    rng = np.random.default_rng(SEED)

    def make(n: int, shift: float) -> pd.DataFrame:
        cat = rng.choice(["alpha", "beta", "gamma", "delta"], size=n)
        num1 = rng.normal(shift, 1.0, size=n)
        num2 = rng.normal(0.0, 2.0, size=n)
        logit = 0.9 * num1 - 0.4 * num2 + (cat == "alpha") * 0.8
        y = (logit + rng.normal(0, 0.5, size=n) > 0).astype(int)
        return pd.DataFrame({"cat": cat, "num1": num1, "num2": num2, TARGET: y})

    return {
        "search": make(n_search, 0.0),
        "confirmation": make(n_prot, 0.15),
        "terminal": make(n_prot, -0.10),
    }


def freeze_candidate(df_search: pd.DataFrame) -> dict[str, Any]:
    """Fit a finalist on the SEARCH partition only -- the frozen candidate."""
    from sklearn.compose import ColumnTransformer
    from sklearn.linear_model import LogisticRegression
    from sklearn.pipeline import Pipeline
    from sklearn.preprocessing import OneHotEncoder, StandardScaler

    X = df_search.drop(columns=[TARGET])
    y = df_search[TARGET].values
    try:
        ohe = OneHotEncoder(handle_unknown="ignore", sparse_output=False)
    except TypeError:  # older sklearn
        ohe = OneHotEncoder(handle_unknown="ignore", sparse=False)
    pre = ColumnTransformer(
        [("cat", ohe, ["cat"]), ("num", StandardScaler(), ["num1", "num2"])],
        remainder="drop",
    )
    model = Pipeline([("pre", pre), ("clf", LogisticRegression(max_iter=500, random_state=0))])
    model.fit(X, y)
    return {
        "pipeline": model,
        "feature_cols": list(X.columns),
        "feature_plan": {},
        "metric_name": "accuracy",
        "canonical_hash": "t051_frozen",
    }


# --------------------------------------------------------------------------
# the scorer under test, and a clean reference
# --------------------------------------------------------------------------


def freeze_engineered_candidate(df_search: pd.DataFrame) -> dict[str, Any] | None:
    """A finalist that consumes an ENGINEERED feature, not just the raw columns.

    Why this variant exists: with a finalist whose expected columns are the raw
    ones, the scorer may compute frame-fitted features on the protected
    partition and then discard them -- the leak is present in the call graph but
    never reaches the model, and ROW-INVARIANCE passes honestly. The production
    case is the opposite: Stage 1 commits a feature plan and the finalist is
    fitted on its output. This variant reproduces that, and ONLY that.

    Returns None if the transform layer produces no group-relative column, in
    which case the dependent check reports NOT_EXERCISED rather than skipping.
    """
    from sklearn.linear_model import LogisticRegression
    from sklearn.pipeline import Pipeline
    from sklearn.preprocessing import StandardScaler

    from backend.brain.v5.data_transforms import DataTransformExecutor

    feat = DataTransformExecutor(df_search.copy(), target_col=TARGET, plan={}).engineer_features_global()
    # A column whose value for row i depends on the OTHER rows in the frame.
    engineered = [
        c
        for c in feat.columns
        if any(tag in str(c) for tag in ("_z_by_", "_pct_by_", "_minmax_pos_by_", "_freq_tier"))
    ]
    if not engineered:
        return None
    cols = ["num1", "num2", engineered[0]]
    X = feat[cols].astype(float).fillna(0.0)
    model = Pipeline([("sc", StandardScaler()), ("clf", LogisticRegression(max_iter=500, random_state=0))])
    model.fit(X, feat[TARGET].values)
    return {
        "pipeline": model,
        "feature_cols": cols,
        "feature_plan": {},
        "metric_name": "accuracy",
        "canonical_hash": "t051_frozen_engineered",
        "_engineered_col": engineered[0],
    }


def score_under_test(candidate: dict[str, Any], df_prot: pd.DataFrame) -> tuple[float | None, str | None, ModelSpy]:
    """Drive the production confirmation/terminal scoring path."""
    from backend.brain.v5.v5_pipeline import V5Pipeline

    spy = ModelSpy(candidate["pipeline"])
    result = dict(candidate)
    result["pipeline"] = spy

    # A bare instance: the scorer is being exercised as a boundary, not as part
    # of a full run, and constructing a real pipeline would drag in a study.
    pipe = object.__new__(V5Pipeline)
    pipe.latest_h1_plan = {}
    score, error = pipe._evaluate_holdout(result, df_prot.copy(), TARGET)
    return score, error, spy


def score_reference(candidate: dict[str, Any], df_prot: pd.DataFrame) -> tuple[float | None, str | None, ModelSpy]:
    """A scorer that obeys the proposition, used only for DISCRIMINATION.

    Transform-only, committed threshold, metric fixed in advance. If the checks
    below fail against THIS, the instrument is wrong, not the pipeline.
    """
    from sklearn.metrics import accuracy_score

    spy = ModelSpy(candidate["pipeline"])
    X = df_prot[candidate["feature_cols"]]
    proba = spy.predict_proba(X)
    preds = (proba[:, 1] >= COMMITTED_TAU).astype(int)
    return float(accuracy_score(df_prot[TARGET].values, preds)), None, spy


# --------------------------------------------------------------------------
# the checks
# --------------------------------------------------------------------------


def check_control(rep: Report, scorer, candidate, df_prot, label: str) -> ModelSpy | None:
    c = rep.add(f"T-A[{label}]", "CONTROL -- the boundary is observed at all")
    try:
        score, error, spy = scorer(candidate, df_prot)
    except Exception as exc:
        c.status = FAILED
        c.detail = f"scorer raised before the boundary was reached: {exc!r}"
        return None
    if not spy.observed:
        c.status = FAILED
        c.detail = (
            f"no model call observed (score={score!r}, error={error!r}); "
            "every check below would be vacuous"
        )
        return None
    c.status = PASSED
    c.detail = f"{len(spy.calls)} model call(s) observed; score={score!r} error={error!r}"
    return spy


def check_row_invariance(rep: Report, scorer, candidate, df_prot, label: str) -> None:
    """The prediction for row i must not depend on which other rows are present."""
    c = rep.add(f"T-B[{label}]", "ROW-INVARIANCE -- no statistic fitted on the partition")
    try:
        _, err_full, spy_full = scorer(candidate, df_prot)
        keep = df_prot.index[: len(df_prot) // 2]
        _, err_sub, spy_sub = scorer(candidate, df_prot.loc[keep])
    except Exception as exc:
        c.status = FAILED
        c.detail = f"scorer raised: {exc!r}"
        return
    if not (spy_full.observed and spy_sub.observed):
        c.status = NOT_EXERCISED
        c.detail = (
            f"boundary not reached (full_err={err_full!r}, sub_err={err_sub!r}); "
            "precondition failed -- reported, not skipped"
        )
        return

    full_rows = spy_full.calls[0]["rows"]
    sub_rows = spy_sub.calls[0]["rows"]
    retained = set(full_rows[: len(sub_rows)])
    moved = [d for d in sub_rows if d not in retained]
    if moved:
        c.status = FAILED
        c.detail = (
            f"{len(moved)}/{len(sub_rows)} retained rows changed their feature vector when "
            "unrelated rows were removed -- a statistic was fitted on the protected partition"
        )
        return
    c.status = PASSED
    c.detail = f"all {len(sub_rows)} retained rows byte-identical across full and subset scoring"


def check_label_independence(rep: Report, scorer, candidate, df_prot, label: str) -> None:
    """The score must equal the score at the committed threshold, not above it."""
    c = rep.add(f"T-C[{label}]", "LABEL-INDEPENDENCE -- no selection consumed the labels")
    try:
        score, error, spy = scorer(candidate, df_prot)
    except Exception as exc:
        c.status = FAILED
        c.detail = f"scorer raised: {exc!r}"
        return
    proba = spy.last_proba()
    if score is None or proba is None or proba.ndim != 2:
        c.status = NOT_EXERCISED
        c.detail = (
            f"no probability output observed (score={score!r}, error={error!r}); "
            "precondition failed -- reported, not skipped"
        )
        return

    from sklearn.metrics import accuracy_score, balanced_accuracy_score

    y = df_prot[TARGET].values
    preds = (proba[:, 1] >= COMMITTED_TAU).astype(int)
    committed = {
        "accuracy": float(accuracy_score(y, preds)),
        "balanced_accuracy": float(balanced_accuracy_score(y, preds)),
    }
    # The returned score must be reproducible from the model's own output at the
    # committed threshold under SOME declared metric. Selection can only push it
    # above every one of them.
    if any(abs(score - v) < 1e-9 for v in committed.values()):
        c.status = PASSED
        c.detail = f"score {score:.6f} reproducible at tau={COMMITTED_TAU} ({committed})"
        return
    if score > max(committed.values()) + 1e-9:
        c.status = FAILED
        c.detail = (
            f"score {score:.6f} EXCEEDS every committed-threshold value {committed} -- "
            "a threshold was selected against the protected labels"
        )
        return
    c.status = FAILED
    c.detail = (
        f"score {score:.6f} is not reproducible from the model's own output at the committed "
        f"threshold {committed} -- the scorer transformed the partition before predicting"
    )


def check_task_type_provenance(rep: Report, candidate, df_prot) -> None:
    """The metric identity must come from the committed study, not the partition.

    T-053 lives in this same call path, so it is the same package: a decision
    read off the protected partition. The boundary form of the proposition is
    that changing the protected partition's LABEL CARDINALITY -- while the
    committed study is unchanged -- must not change which metric was applied.
    """
    from backend.brain.v5.v5_pipeline import V5Pipeline

    c = rep.add("T-E[confirmation]", "PROTECTED LABELS IMMUTABLE -- the ground truth is not rewritten")

    # NOTE, and this is the reason the check is shaped this way. The first
    # version of T-E probed T-053 directly: widen the protected partition's
    # label cardinality past the scorer's regression threshold and assert the
    # metric does not switch. It PASSED -- vacuously. The scorer binarises the
    # protected target BEFORE deriving the task type, so 25 distinct labels
    # became 2 and the metric never had the chance to switch. One defect masked
    # the other, and a green light was the result.
    #
    # The proposition underneath both is simpler and cannot be masked: the
    # scorer may READ the protected labels to compute a metric. It may not
    # REWRITE them. A scorer that rewrites the ground truth is not measuring the
    # candidate against the committed study.
    try:
        supplied = df_prot[TARGET].copy()
        wide = df_prot.copy()
        rng = np.random.default_rng(SEED + 1)
        wide[TARGET] = rng.integers(0, 25, size=len(wide))
        supplied_wide = wide[TARGET].copy()

        observed: dict[str, Any] = {}
        for name, frame, original in (("as-given", df_prot, supplied), ("wide-labels", wide, supplied_wide)):
            spy = ModelSpy(candidate["pipeline"])
            result = dict(candidate)
            result["pipeline"] = spy
            pipe = object.__new__(V5Pipeline)
            pipe.latest_h1_plan = {}
            handed = frame.copy()
            _, error = pipe._evaluate_holdout(result, handed, TARGET)
            observed[name] = {
                "n_before": int(original.nunique()),
                "n_after": int(handed[TARGET].nunique()) if TARGET in handed.columns else None,
                "metric": getattr(pipe, "_terminal_holdout_metric_name", None),
                "error": error,
            }
    except Exception as exc:
        c.status = FAILED
        c.detail = f"scorer raised: {exc!r}"
        return

    if all(v["metric"] is None for v in observed.values()):
        c.status = NOT_EXERCISED
        c.detail = f"scorer never reached the metric stage ({observed}); precondition failed -- reported, not skipped"
        return

    rewritten = [
        f"{k}: {v['n_before']} -> {v['n_after']} distinct labels"
        for k, v in observed.items()
        if v["n_after"] is not None and v["n_after"] != v["n_before"]
    ]
    if rewritten:
        c.status = FAILED
        c.detail = (
            "the scorer REWROTE the protected partition's ground truth before scoring -- "
            + "; ".join(rewritten)
            + f". Metrics reported: {[v['metric'] for v in observed.values()]}. "
            "This also masks T-053: the task type is derived after the rewrite, so a "
            "cardinality probe cannot see it."
        )
        return
    # The caller's frame surviving intact is NOT sufficient: the scorer works on
    # a copy, so it can binarise internally and score against labels the caller
    # never supplied while the caller's frame looks untouched. The observable
    # that survives that is coherence -- a 25-class ground truth cannot honestly
    # be scored as `balanced_accuracy`.
    incoherent = [
        f"{k}: {v['n_before']} distinct labels scored as '{v['metric']}'"
        for k, v in observed.items()
        if v["metric"] in {"accuracy", "balanced_accuracy"} and (v["n_before"] or 0) > 2
    ]
    if incoherent:
        c.status = FAILED
        c.detail = (
            "the caller's frame survived, but the score was computed against labels the caller "
            "never supplied -- " + "; ".join(incoherent) + ". The scorer binarised the protected "
            "ground truth on its own copy. This also masks T-053: the task type is derived after "
            "the rewrite, so a cardinality probe cannot see it."
        )
        return
    c.status = PASSED
    c.detail = f"protected labels neither rewritten nor incoherently scored ({observed})"


def check_discrimination(rep: Report, candidate, df_prot) -> None:
    """The instrument must be able to report green. Otherwise it proves nothing."""
    c = rep.add("T-F", "DISCRIMINATION -- a compliant scorer PASSES these checks")
    probe = Report()
    check_row_invariance(probe, score_reference, candidate, df_prot, "ref")
    check_label_independence(probe, score_reference, candidate, df_prot, "ref")
    bad = [x for x in probe.checks if not x.ok]
    if bad:
        c.status = FAILED
        c.detail = (
            "the reference scorer -- which fits nothing on the protected partition -- "
            f"failed {len(bad)} check(s): {[(x.ident, x.status, x.detail) for x in bad]}. "
            "The instrument is wrong, not the pipeline."
        )
        return
    c.status = PASSED
    c.detail = "reference scorer passes ROW-INVARIANCE and LABEL-INDEPENDENCE; checks discriminate"


def main() -> int:
    rep = Report()
    try:
        study = build_study()
        candidate = freeze_candidate(study["search"])
    except Exception:
        print("FIXTURE CONSTRUCTION FAILED -- no check could be exercised:")
        traceback.print_exc()
        c = rep.add("T-A[fixture]", "CONTROL -- fixture construction")
        c.status = FAILED
        c.detail = "fixture could not be built"
        return rep.emit()

    for label, key in (("confirmation", "confirmation"), ("terminal", "terminal")):
        df_prot = study[key]
        spy = check_control(rep, score_under_test, candidate, df_prot, label)
        if spy is None:
            # CONTROL failed: record the dependants as NOT_EXERCISED rather than
            # letting them vanish. A missing check is a failure, not a silence.
            for ident, title in (
                (f"T-B[{label}]", "ROW-INVARIANCE -- no statistic fitted on the partition"),
                (f"T-C[{label}]", "LABEL-INDEPENDENCE -- no selection consumed the labels"),
            ):
                ch = rep.add(ident, title)
                ch.status = NOT_EXERCISED
                ch.detail = "CONTROL failed; dependant check could not be exercised"
            continue
        check_row_invariance(rep, score_under_test, candidate, df_prot, label)
        check_label_independence(rep, score_under_test, candidate, df_prot, label)

    # The production-shaped variant: a finalist fitted on Stage-1 engineered
    # features. Separate check, not a redefinition of T-B.
    c = rep.add("T-D[confirmation]", "ROW-INVARIANCE under an engineered-feature finalist")
    try:
        eng = freeze_engineered_candidate(study["search"])
    except Exception as exc:
        eng = None
        c.detail = f"engineered fixture raised: {exc!r}"
    if eng is None:
        c.status = NOT_EXERCISED
        c.detail = (
            (c.detail + "; " if c.detail != "check did not run" else "")
            + "transform layer produced no group-relative column -- precondition failed, reported not skipped"
        )
    else:
        probe = Report()
        check_row_invariance(probe, score_under_test, eng, study["confirmation"], "eng")
        inner = probe.checks[0]
        c.status = inner.status
        c.detail = f"finalist consumes '{eng['_engineered_col']}'; {inner.detail}"

    check_task_type_provenance(rep, candidate, study["confirmation"])
    check_discrimination(rep, candidate, study["confirmation"])
    return rep.emit()


if __name__ == "__main__":
    sys.exit(main())
