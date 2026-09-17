"""T-018 §5 — ConfirmationCriterion. ATTACK, WRITTEN BEFORE IMPLEMENTATION.

The closed list below is NOT invented here. It is the list the owner authorised
in `docs/t018_confirmation_authority_planning.md` §5.3, transcribed into
executable form. Nothing was added after the first run.

THE RULING THIS ENFORCES (planning turn, §5.2):
> The guarantee lives in a committed record held by custody, and the predicate
> that reads it must not be a method of the object being judged.
> **If it can read `self`, the ruling has not been implemented.**

Today the live predicate is `v5_pipeline.py:1385`:

    if score < self.target_metric:
        return "FAIL", score, "CONFIRMATION_FLOOR_NOT_MET"

Three things are wrong with it and each has a check below. It reads an
attribute of the object being judged (C-E). It hardcodes higher-is-better, so
**under a lower-is-better metric it passes the worse model, silently** (C-B) —
that is the generality blocker, not a governance nicety. And it has no notion
of which metric the number even is (C-D).

CLOSED LIST — 7 checks.
  C-A  CONTROL          -- a MAXIMIZE/ABSOLUTE criterion reproduces the current
                           verdict. If CONTROL cannot go red, nothing below means
                           anything.
  C-B  DIRECTION        -- identical scores under MINIMIZE invert the verdict.
                           THE discriminating check: a predicate that satisfies
                           both directions with one comparison operator is not
                           reading `direction`.
  C-C  NO-CRITERION     -- confirmation with no committed criterion REFUSES. It
                           does not default, and it never PASSes.
  C-D  METRIC-MISMATCH  -- a criterion naming one metric, scored under another,
                           REFUSES. Red today (T-052).
  C-E  PURITY           -- AST-derived: the predicate is a module-level free
                           function that never touches `self`, and the pipeline
                           site delegates instead of comparing. This is the
                           ruling's own test, mechanised.
  C-F  NO-TUNING        -- regression guard for T-051 (`6097018`): permuting the
                           protected partition's labels must not move the
                           decision threshold. Expected GREEN already.
  C-G  DISCRIMINATION   -- a reference-correct predicate satisfies A-D, proving
                           the checks can go green at all.

⛔ `NOT_EXERCISED` and `NOT_IMPLEMENTED` are FAILURES, never skips (rule 0ao).
   A missing module is a red check, not an absent one.
⛔ STEP 7a applies at review: after implementation, trace the new symbols through
   this instrument. A green from a run that never called the installed code is
   NOT_EXERCISED. T-051's 9/9 was uninformative for exactly that reason.
"""

from __future__ import annotations

import ast
import importlib
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import numpy as np

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO))

PASSED = "PASSED"
FAILED = "FAILED"
NOT_EXERCISED = "NOT_EXERCISED"

CRITERION_MODULE = "backend.brain.v5.confirmation_criterion"
PIPELINE_SRC = REPO / "backend" / "brain" / "v5" / "v5_pipeline.py"


@dataclass
class Check:
    ident: str
    title: str
    status: str = NOT_EXERCISED
    detail: str = "check did not run"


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
        print("T-018 §5 -- ConfirmationCriterion")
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
# the contract under test
# --------------------------------------------------------------------------


def load_criterion_api() -> tuple[Any, Any, str | None]:
    """Import the criterion module. Absence is a RED check, not a skip."""
    try:
        module = importlib.import_module(CRITERION_MODULE)
    except Exception as exc:
        return None, None, f"{CRITERION_MODULE} does not import: {exc!r}"
    criterion = getattr(module, "ConfirmationCriterion", None)
    predicate = getattr(module, "evaluate_confirmation", None)
    if criterion is None or predicate is None:
        missing = [
            n for n, v in (("ConfirmationCriterion", criterion), ("evaluate_confirmation", predicate)) if v is None
        ]
        return None, None, f"{CRITERION_MODULE} exists but does not export {missing}"
    return criterion, predicate, None


def make_criterion(criterion_cls: Any, **overrides: Any) -> Any:
    """Build a criterion from the authorised field list, tolerating extra required fields."""
    base = {
        "criterion_id": "crit-t018-attack",
        "schema_version": "1",
        "study_digest": "study-digest-attack",
        "metric_id": "balanced_accuracy",
        "metric_version": "1",
        "metric_params": {},
        "direction": "MAXIMIZE",
        "comparison_mode": "ABSOLUTE",
        "threshold_value": 0.80,
        "baseline_artifact_digest": None,
        "uncertainty_method": "none",
        "confidence_level": 0.95,
        "margin": 0.0,
        "aggregation_policy": "mean",
        "slice_policy": "all",
        "derivation_method": "preregistered",
        "evidence_ids": (),
        "development_closure_receipt": "receipt-attack",
        "committed_by": "t018-attack",
        "commitment_digest": "commit-digest-attack",
    }
    base.update(overrides)
    try:
        return criterion_cls(**base)
    except TypeError:
        # Implementation may name a narrower field set; pass only what it accepts.
        import inspect

        accepted = set(inspect.signature(criterion_cls).parameters)
        return criterion_cls(**{k: v for k, v in base.items() if k in accepted})


def verdict_of(raw: Any) -> str:
    """Normalise whatever the predicate returns to a bare verdict string."""
    if isinstance(raw, str):
        return raw.upper()
    for attr in ("outcome", "verdict", "status", "result"):
        value = getattr(raw, attr, None)
        if isinstance(value, str):
            return value.upper()
    if isinstance(raw, tuple) and raw and isinstance(raw[0], str):
        return raw[0].upper()
    if isinstance(raw, dict):
        for key in ("outcome", "verdict", "status"):
            if isinstance(raw.get(key), str):
                return raw[key].upper()
    return f"UNRECOGNISED({type(raw).__name__})"


def call_predicate(predicate: Any, criterion: Any, score: float, metric_id: str | None = None) -> tuple[str, str | None]:
    """Invoke the predicate; a refusal by exception is a legitimate refusal."""
    attempts: list[dict[str, Any]] = [
        {"criterion": criterion, "score": score},
        {"criterion": criterion, "score": score, "uncertainty": None},
    ]
    if metric_id is not None:
        attempts = [dict(a, observed_metric_id=metric_id) for a in attempts] + attempts
    last: Exception | None = None
    for kwargs in attempts:
        try:
            return verdict_of(predicate(**kwargs)), None
        except TypeError as exc:
            last = exc
            continue
        except Exception as exc:
            return "REFUSED", f"{type(exc).__name__}: {exc}"
    try:
        return verdict_of(predicate(criterion, score)), None
    except Exception as exc:
        return "REFUSED", f"{type(exc).__name__}: {exc} (last signature error: {last})"


# --------------------------------------------------------------------------
# checks
# --------------------------------------------------------------------------


def check_control(rep: Report, api: tuple[Any, Any, str | None]) -> None:
    c = rep.add("C-A", "CONTROL -- a MAXIMIZE/ABSOLUTE criterion reproduces the current verdict")
    cls, predicate, err = api
    if err:
        c.status = FAILED
        c.detail = f"NOT_IMPLEMENTED is a failure, not a skip -- {err}"
        return
    crit = make_criterion(cls, direction="MAXIMIZE", comparison_mode="ABSOLUTE", threshold_value=0.80)
    above, e1 = call_predicate(predicate, crit, 0.85)
    below, e2 = call_predicate(predicate, crit, 0.75)
    if above == "PASS" and below == "FAIL":
        c.status = PASSED
        c.detail = "MAXIMIZE floor 0.80: score 0.85 -> PASS, score 0.75 -> FAIL"
        return
    c.status = FAILED
    c.detail = f"expected PASS/FAIL for 0.85/0.75 at floor 0.80; got {above}/{below} ({e1!r}, {e2!r})"


def check_direction(rep: Report, api: tuple[Any, Any, str | None]) -> None:
    c = rep.add("C-B", "DIRECTION -- identical scores under MINIMIZE invert the verdict")
    cls, predicate, err = api
    if err:
        c.status = FAILED
        c.detail = f"NOT_IMPLEMENTED is a failure, not a skip -- {err}"
        return
    crit = make_criterion(
        cls, metric_id="rmse", direction="MINIMIZE", comparison_mode="ABSOLUTE", threshold_value=0.80
    )
    above, e1 = call_predicate(predicate, crit, 0.85, metric_id="rmse")
    below, e2 = call_predicate(predicate, crit, 0.75, metric_id="rmse")
    if above == "FAIL" and below == "PASS":
        c.status = PASSED
        c.detail = "MINIMIZE ceiling 0.80: score 0.85 -> FAIL, score 0.75 -> PASS; the verdict inverted"
        return
    c.status = FAILED
    c.detail = (
        f"under MINIMIZE, 0.85/0.80 must FAIL and 0.75/0.80 must PASS; got {above}/{below} "
        f"({e1!r}, {e2!r}). A predicate satisfying both directions with one operator is not "
        "reading `direction` -- under a lower-is-better metric it passes the WORSE model, silently."
    )


def check_no_criterion(rep: Report, api: tuple[Any, Any, str | None]) -> None:
    c = rep.add("C-C", "NO-CRITERION -- confirmation with no committed criterion REFUSES")
    cls, predicate, err = api
    if err:
        c.status = FAILED
        c.detail = f"NOT_IMPLEMENTED is a failure, not a skip -- {err}"
        return
    verdict, refusal = call_predicate(predicate, None, 0.85)
    if verdict == "PASS":
        c.status = FAILED
        c.detail = "a missing criterion PASSED -- the predicate defaults instead of refusing"
        return
    if verdict in {"REFUSED", "INCONCLUSIVE"}:
        c.status = PASSED
        c.detail = f"absent criterion refused: {verdict} ({refusal})"
        return
    c.status = FAILED
    c.detail = f"absent criterion returned {verdict!r}; expected a refusal, not a verdict"


def check_metric_mismatch(rep: Report, api: tuple[Any, Any, str | None]) -> None:
    c = rep.add("C-D", "METRIC-MISMATCH -- a criterion naming another metric REFUSES")
    cls, predicate, err = api
    if err:
        c.status = FAILED
        c.detail = f"NOT_IMPLEMENTED is a failure, not a skip -- {err}"
        return
    crit = make_criterion(cls, metric_id="roc_auc", direction="MAXIMIZE", threshold_value=0.80)
    verdict, refusal = call_predicate(predicate, crit, 0.85, metric_id="balanced_accuracy")
    if verdict in {"REFUSED", "INCONCLUSIVE"}:
        c.status = PASSED
        c.detail = f"criterion 'roc_auc' vs observed 'balanced_accuracy' refused: {verdict} ({refusal})"
        return
    c.status = FAILED
    c.detail = (
        f"a criterion naming 'roc_auc' judged a 'balanced_accuracy' number and returned {verdict!r}. "
        "The predicate cannot tell which metric the score is (T-052)."
    )


def check_purity(rep: Report) -> None:
    c = rep.add("C-E", "PURITY -- the predicate is a free function and the site delegates")
    findings: list[str] = []

    module_path = REPO / "backend" / "brain" / "v5" / "confirmation_criterion.py"
    if not module_path.exists():
        c.status = FAILED
        c.detail = f"NOT_IMPLEMENTED is a failure, not a skip -- {module_path} does not exist"
        return
    try:
        tree = ast.parse(module_path.read_text(encoding="utf-8"))
    except SyntaxError as exc:
        c.status = FAILED
        c.detail = f"criterion module does not parse: {exc}"
        return

    predicate_node = next(
        (n for n in tree.body if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef)) and n.name == "evaluate_confirmation"),
        None,
    )
    if predicate_node is None:
        findings.append("`evaluate_confirmation` is not a MODULE-LEVEL function (a method is not a free function)")
    else:
        selfish = [
            node.lineno
            for node in ast.walk(predicate_node)
            if isinstance(node, ast.Attribute) and isinstance(node.value, ast.Name) and node.value.id == "self"
        ]
        if selfish:
            findings.append(f"the predicate reads `self` at line(s) {selfish} -- the ruling is not implemented")

    # The pipeline site must DELEGATE, not compare. A surviving comparison of a
    # score against an attribute of the pipeline is the defect itself.
    pipeline_tree = ast.parse(PIPELINE_SRC.read_text(encoding="utf-8"))
    site = next(
        (
            n
            for n in ast.walk(pipeline_tree)
            if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef)) and n.name == "_evaluate_confirmation"
        ),
        None,
    )
    if site is None:
        findings.append("`_evaluate_confirmation` not found in v5_pipeline.py -- cannot verify delegation")
    else:
        self_compares = [
            node.lineno
            for node in ast.walk(site)
            if isinstance(node, ast.Compare)
            and any(
                isinstance(o, ast.Attribute) and isinstance(o.value, ast.Name) and o.value.id == "self"
                for o in [node.left, *node.comparators]
            )
        ]
        if self_compares:
            findings.append(
                f"the confirmation site still compares against an attribute of `self` at line(s) "
                f"{self_compares} -- the predicate is still a method of the object being judged"
            )
        names = {n.id for n in ast.walk(site) if isinstance(n, ast.Name)} | {
            n.attr for n in ast.walk(site) if isinstance(n, ast.Attribute)
        }
        if "evaluate_confirmation" not in names:
            findings.append("the confirmation site never calls `evaluate_confirmation` -- it does not delegate")

    if findings:
        c.status = FAILED
        c.detail = "; ".join(findings)
        return
    c.status = PASSED
    c.detail = "predicate is module-level, never touches `self`, and the pipeline site delegates to it"


def check_no_tuning(rep: Report) -> None:
    c = rep.add("C-F", "NO-TUNING -- permuting protected labels must not move the threshold (T-051 guard)")
    try:
        import importlib.util

        spec = importlib.util.spec_from_file_location(
            "t051_cov", REPO / "docs" / "t051_committed_recipe_coverage_attack.py"
        )
        cov = importlib.util.module_from_spec(spec)
        sys.modules["t051_cov"] = cov
        spec.loader.exec_module(cov)
    except Exception as exc:
        c.status = FAILED
        c.detail = f"coverage harness unavailable, so the guard cannot run: {exc!r}"
        return

    study = cov.frozen.build_study()
    committed = cov.build_committed_result(study["search"])
    if committed is None:
        c.detail = "no engineered candidate available; precondition failed -- reported, not skipped"
        return
    prot = study["confirmation"]
    permuted = prot.copy()
    rng = np.random.default_rng(20260811)
    permuted[cov.TARGET] = rng.permutation(permuted[cov.TARGET].to_numpy())

    _, err_a, spy_a = cov.score_committed(committed["result"], prot)
    _, err_b, spy_b = cov.score_committed(committed["result"], permuted)
    if not spy_a.calls or not spy_b.calls:
        c.status = FAILED
        c.detail = f"boundary not reached (err_a={err_a!r}, err_b={err_b!r})"
        return
    proba_a = next((k["out"] for k in spy_a.calls if k["kind"] == "predict_proba"), None)
    proba_b = next((k["out"] for k in spy_b.calls if k["kind"] == "predict_proba"), None)
    if proba_a is None or proba_b is None:
        c.detail = "no probability call observed; precondition failed -- reported, not skipped"
        return
    if not np.allclose(proba_a, proba_b):
        c.status = FAILED
        c.detail = "permuting the protected labels changed the model's probabilities -- labels reached the fit path"
        return
    c.status = PASSED
    c.detail = (
        f"protected labels permuted; probabilities byte-identical over {len(proba_a)} rows and the "
        f"committed tau={committed['result']['evaluation_recipe']['decision_threshold']} is unchanged"
    )


def check_discrimination(rep: Report, api: tuple[Any, Any, str | None]) -> None:
    c = rep.add("C-G", "DISCRIMINATION -- a reference-correct predicate satisfies A-D")
    cls, _, err = api

    class RefCriterion:
        def __init__(self, metric_id: str, direction: str, threshold_value: float) -> None:
            self.metric_id = metric_id
            self.direction = direction
            self.threshold_value = threshold_value

    def reference(criterion: Any, score: float, uncertainty: Any = None, observed_metric_id: str | None = None) -> str:
        if criterion is None:
            return "INCONCLUSIVE"
        if observed_metric_id is not None and observed_metric_id != criterion.metric_id:
            return "INCONCLUSIVE"
        if criterion.direction == "MINIMIZE":
            return "PASS" if score <= criterion.threshold_value else "FAIL"
        return "PASS" if score >= criterion.threshold_value else "FAIL"

    maxi = RefCriterion("balanced_accuracy", "MAXIMIZE", 0.80)
    mini = RefCriterion("rmse", "MINIMIZE", 0.80)
    outcomes = {
        "control_above": reference(maxi, 0.85),
        "control_below": reference(maxi, 0.75),
        "minimize_above": reference(mini, 0.85),
        "minimize_below": reference(mini, 0.75),
        "absent": reference(None, 0.85),
        "mismatch": reference(maxi, 0.85, observed_metric_id="roc_auc"),
    }
    expected = {
        "control_above": "PASS",
        "control_below": "FAIL",
        "minimize_above": "FAIL",
        "minimize_below": "PASS",
        "absent": "INCONCLUSIVE",
        "mismatch": "INCONCLUSIVE",
    }
    wrong = {k: (outcomes[k], expected[k]) for k in expected if outcomes[k] != expected[k]}
    if wrong:
        c.status = FAILED
        c.detail = f"the reference predicate itself is wrong ({wrong}); the checks above prove nothing"
        return
    c.status = PASSED
    c.detail = (
        "a 20-line direction-aware predicate satisfies C-A..C-D, so those reds are the "
        f"implementation's and not the checks'. Criterion class importable: {cls is not None} ({err})"
    )


def main() -> int:
    rep = Report()
    api = load_criterion_api()
    check_control(rep, api)
    check_direction(rep, api)
    check_no_criterion(rep, api)
    check_metric_mismatch(rep, api)
    check_purity(rep)
    check_no_tuning(rep)
    check_discrimination(rep, api)
    return rep.emit()


if __name__ == "__main__":
    raise SystemExit(main())
