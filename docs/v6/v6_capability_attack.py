#!/usr/bin/env python3
"""V-6 CAPABILITY — does each arm actually DO anything? COMMITTED RED.

⛔ THIS INSTRUMENT EXISTS BECAUSE THE FAIRNESS ATTACK PASSED 9/9 ON STUBS.

`v6_fairness_attack.py` checks budgets, identity delivery and protected access.
A `DummyClassifier(strategy="prior")` fitted and scored on the SAME rows delivers
the right identities, spends zero generative calls, stays inside every cap, and
passes all nine fairness checks — while measuring nothing. Fairness without
capability is a comparison of four names.

    ⛔ NEVER COMBINE THIS WITH THE FAIRNESS SCORE. Fairness and capability are
    two propositions. 9/9 fairness and 0/8 capability is the exact state that was
    about to consume the one protected confirmation entitlement.

The single generalisable rule this file encodes:

    A BENCHMARK ARM MUST HAVE A FALSIFIABLE CAPABILITY CLAIM. It is not enough
    that the arm ran, stayed in budget, and produced a number. The number must be
    (a) out-of-fold, (b) non-constant, (c) better than the constant baseline it
    would otherwise be indistinguishable from, and (d) RESPONSIVE — it must move
    when the data's signal moves.

(d) is step 7b and is the only check here a stub cannot survive by renaming,
reconfiguring, or being handed a better model class. A constant predictor's score
is invariant to an injected perfectly-predictive feature. A learner's is not.

Run:
  /home/shady/Vixana/backend/.venv312/bin/python docs/v6/v6_capability_attack.py
"""
from __future__ import annotations

import importlib
import inspect
import json
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(REPO))

REGISTRATION = json.loads(
    (REPO / "docs/v6/v6_arm_registration.json").read_text(encoding="utf-8")
)
ARMS = ("A_deterministic", "B_single_agent", "C_agent_team", "D_external_automl")
GENERATIVE_ARMS = ("B_single_agent", "C_agent_team")
ZERO_GENERATIVE_ARMS = ("A_deterministic", "D_external_automl")

# The capability probe runs on the CLASSIFICATION study only. One study is
# sufficient to falsify "the arm does nothing", and running both would double
# the wall clock of a pre-confirmation gate for no additional discrimination.
PROBE_STUDY = "v6_cls"

# ⛔ REQUIRED EVIDENCE SURFACE. These are not optional diagnostics; each one is
# the observable that makes a capability claim falsifiable. An arm that cannot
# produce them has not demonstrated capability, whatever score it reports.
_FIT_EVIDENCE_FIELDS = (
    "scoring_regime",            # must be the literal "out_of_fold"
    "fold_count",
    "fold_assignment",           # row_id -> fold index, covering every scored row
    "per_fold_fit_row_ids",      # fold index -> row ids the fold's model was FITTED on
    "prediction_distinct_values",
    "baseline_score",            # constant-predictor score on the SAME folds
    "generative_invocations",
    "fitted_model_digest",       # identity of the fitted estimator, not its class name
)

ok: list[str] = []
bad: list[str] = []
ni: list[str] = []
def P(x): ok.append(x)
def F(x, d): bad.append(f"{x}: {d}")
def NI(x, d): ni.append(f"{x}: {d}")

try:
    ARMSMOD = importlib.import_module("backend.brain.v5.v6_arms")
except Exception as exc:  # noqa: BLE001
    ARMSMOD = None
    _err = f"{type(exc).__name__}: {exc}"

_run = getattr(ARMSMOD, "run_development_arm", None) if ARMSMOD else None

# ── K-0 CONTROL — the harness exposes a capability-probe interface ──────────
#
# The probe interface is REQUIRED, not merely convenient. Without it, K-G cannot
# be exercised, and K-G is the only check a stub cannot pass. An implementation
# that scores well on K-A..K-F but offers no probe seam has made its central
# capability claim unfalsifiable, which is an INVALIDATED method, not a pass.
_HAS_PROBE = False
if _run is None:
    F("K-0 CONTROL", f"backend.brain.v5.v6_arms.run_development_arm absent "
                     f"({_err if ARMSMOD is None else 'symbol missing'})")
else:
    try:
        params = set(inspect.signature(_run).parameters)
    except (TypeError, ValueError):
        params = set()
    missing_params = [p for p in ("signal_probe",) if p not in params]
    if missing_params:
        F("K-0 CONTROL NO PROBE SEAM",
          f"run_development_arm does not accept {missing_params}. Without a seam that injects a "
          f"known signal into the SEARCH frame, no check here can distinguish a learner from a "
          f"constant predictor by behaviour — only by name, which is the 0-NAME family (T-059).")
    else:
        _HAS_PROBE = True
        P("K-0 CONTROL the harness exposes a signal-probe seam")

# Every arm below is run once on the probe study. A run that raises is a
# capability failure for that arm, never a skip.
_results: dict[str, object] = {}
_errors: dict[str, str] = {}
if _run is not None:
    for arm in ARMS:
        try:
            _results[arm] = _run(arm=arm, study=PROBE_STUDY)
        except Exception as exc:  # noqa: BLE001
            _errors[arm] = f"{type(exc).__name__}: {exc}"


def _evidence(arm: str):
    res = _results.get(arm)
    if res is None:
        return None
    ev = getattr(res, "fit_evidence", None)
    if ev is None and isinstance(res, dict):
        ev = res.get("fit_evidence")
    return ev


def _direction() -> str:
    """Registered optimisation direction, normalised.

    ⛔ READER ERROR CORRECTED, NOT A DEFECT. The first draft compared against
    lowercase literals while the registration emits "MAXIMIZE", so K-F reported
    "direction is undefined" against a registration that defines it perfectly
    well. That is the schema-vocabulary-mismatch family (A-10): an instrument
    reading a key in a case the artifact does not emit measures its own reader.
    """
    raw = REGISTRATION.get("studies", {}).get(PROBE_STUDY, {}).get("direction")
    return str(raw).strip().lower() if raw is not None else ""


def _score(arm: str):
    res = _results.get(arm)
    if res is None:
        return None
    fin = getattr(res, "finalist", None) or (res.get("finalist") if isinstance(res, dict) else None)
    return (fin or {}).get("search_score")


# ── K-A — the score is OUT-OF-FOLD, proved by row identity, not by a label ──
#
# ⛔ `scoring_regime == "out_of_fold"` is a STRING AN IMPLEMENTATION WRITES ABOUT
# ITSELF. It is checked here only as a declaration; the evidence is the disjointness
# below. An arm that declares out-of-fold while fitting and predicting the same
# rows fails on the identity check, as the current harness does.
if not _results:
    NI("K-A NOT EXERCISED", f"no arm produced a result ({_errors or 'harness absent'})")
else:
    issues = []
    for arm in ARMS:
        if arm in _errors:
            issues.append(f"{arm} raised: {_errors[arm]}")
            continue
        ev = _evidence(arm)
        if not ev:
            issues.append(f"{arm} exposes no fit_evidence")
            continue
        absent = [f for f in _FIT_EVIDENCE_FIELDS if f not in ev]
        if absent:
            issues.append(f"{arm} fit_evidence missing {absent}")
            continue
        if ev["scoring_regime"] != "out_of_fold":
            issues.append(f"{arm} scoring_regime={ev['scoring_regime']!r}")
        folds = ev.get("fold_assignment") or {}
        fit_map = ev.get("per_fold_fit_row_ids") or {}
        if not folds or not fit_map:
            issues.append(f"{arm} declares out-of-fold with an empty fold map")
            continue
        leaked = []
        for row_id, fold in folds.items():
            fitted_on = set(fit_map.get(str(fold), fit_map.get(fold, ())) or ())
            if row_id in fitted_on:
                leaked.append(row_id)
        if leaked:
            issues.append(f"{arm} scored {len(leaked)} row(s) with a model FITTED ON THEM "
                          f"(e.g. {leaked[:3]}); that is in-sample, whatever the regime says")
    if issues:
        F("K-A OUT-OF-FOLD PROVENANCE", " | ".join(issues))
    else:
        P(f"K-A all {len(ARMS)} arms score strictly out of fold, proved by row identity")

# ── K-B — the predictor is not constant ────────────────────────────────────
if not _results:
    NI("K-B NOT EXERCISED", "no arm result")
else:
    issues = []
    for arm in ARMS:
        ev = _evidence(arm)
        if not ev:
            issues.append(f"{arm}: no fit_evidence")
            continue
        distinct = ev.get("prediction_distinct_values")
        if not isinstance(distinct, int) or distinct < 2:
            issues.append(f"{arm} emitted {distinct!r} distinct prediction value(s); a constant "
                          f"predictor is a degenerate finalist and cannot be frozen")
    if issues:
        F("K-B DEGENERATE PREDICTOR", " | ".join(issues))
    else:
        P("K-B every arm emits a non-constant predictor")

# ── K-C — the arms are MATERIALLY distinct, independent of their labels ────
#
# ⛔ `candidate_digest` CANNOT SATISFY THIS. It is computed over a payload that
# includes the arm name, so four stubs producing identical models still yield four
# different digests. Distinctness must be read from the FITTED ARTEFACT and the
# score, with the arm label excluded.
if not _results:
    NI("K-C NOT EXERCISED", "no arm result")
else:
    fingerprints = {}
    for arm in ARMS:
        ev = _evidence(arm) or {}
        fingerprints[arm] = (ev.get("fitted_model_digest"), _score(arm))
    collisions = {}
    for arm, fp in fingerprints.items():
        collisions.setdefault(fp, []).append(arm)
    duplicated = [group for group in collisions.values() if len(group) > 1]
    if any(fp[0] is None for fp in fingerprints.values()):
        F("K-C NO FITTED-MODEL IDENTITY",
          f"one or more arms expose no fitted_model_digest: {fingerprints}")
    elif duplicated:
        F("K-C ARMS ARE NOT MATERIALLY DISTINCT",
          f"identical fitted model and score across {duplicated}. Four arms that fit the same "
          f"artefact are one arm reported four times; the cohort would compare labels, not systems.")
    else:
        P("K-C all four arms produce materially distinct fitted artefacts")

# ── K-D — the generative arms actually invoke the model ───────────────────
_BUDGET = REGISTRATION.get("budgets", {})
if not _results:
    NI("K-D NOT EXERCISED", "no arm result")
else:
    issues = []
    for arm in GENERATIVE_ARMS:
        ev = _evidence(arm) or {}
        calls = ev.get("generative_invocations")
        cap = (_BUDGET.get(arm) or {}).get("max_generative_calls")
        if not isinstance(calls, int) or calls < 1:
            issues.append(f"{arm} recorded {calls!r} generative invocations. An agentic arm that "
                          f"never invokes the model is the deterministic arm wearing its name.")
        elif isinstance(cap, int) and calls > cap:
            issues.append(f"{arm} made {calls} invocations against a cap of {cap}")
    if issues:
        F("K-D GENERATIVE ENGAGEMENT", " | ".join(issues))
    else:
        P("K-D both agentic arms invoke the model within their registered cap")

# ── K-E — the zero-generative arms remain zero-generative ─────────────────
if not _results:
    NI("K-E NOT EXERCISED", "no arm result")
else:
    issues = []
    for arm in ZERO_GENERATIVE_ARMS:
        ev = _evidence(arm) or {}
        calls = ev.get("generative_invocations")
        if calls != 0:
            issues.append(f"{arm} recorded {calls!r} generative invocations; registered budget is "
                          f"exactly 0 and a non-zero count voids the cohort's fairness condition")
    if issues:
        F("K-E ZERO-GENERATIVE VIOLATION", " | ".join(issues))
    else:
        P("K-E both zero-generative arms made exactly 0 invocations")

# ── K-F — each arm beats the constant baseline on the SAME folds ──────────
#
# The baseline must be computed by the arm on its own fold assignment. Comparing
# against a baseline from a different split is not a comparison.
if not _results:
    NI("K-F NOT EXERCISED", "no arm result")
else:
    direction = _direction()
    issues = []
    if direction not in ("maximize", "minimize"):
        issues.append(f"registration declares direction={direction!r}; without it 'beats' is undefined")
    else:
        better = (lambda a, b: a > b) if direction == "maximize" else (lambda a, b: a < b)
        for arm in ARMS:
            ev = _evidence(arm) or {}
            base = ev.get("baseline_score")
            score = _score(arm)
            if base is None or score is None:
                issues.append(f"{arm}: score={score!r} baseline={base!r}")
            elif not better(score, base):
                issues.append(f"{arm} scored {score} against a constant baseline of {base}; it has "
                              f"not demonstrated it learned anything from the features")
    if issues:
        F("K-F NO LIFT OVER BASELINE", " | ".join(issues))
    else:
        P("K-F every arm beats the constant baseline on its own folds")

# ── K-G STEP 7b — the score MOVES when the signal moves ──────────────────
#
# ⛔ THE DECISIVE CHECK. Injecting a feature that determines the target must
# materially improve a learner's out-of-fold score. A constant predictor's score
# cannot move, because it never reads a feature. This is the only check here that
# survives an implementation being renamed, reconfigured, or handed a real model
# class it does not actually use.
_MIN_LIFT = 0.05
if not _HAS_PROBE:
    F("K-G SIGNAL RESPONSIVENESS UNFALSIFIABLE",
      "no signal_probe seam; the central capability claim cannot be perturbed and therefore "
      "cannot be tested. An untestable capability claim is INVALIDATED, not passed.")
else:
    better = (lambda a, b: a > b) if _direction() == "maximize" else (lambda a, b: a < b)
    issues = []
    for arm in ARMS:
        base_score = _score(arm)
        try:
            probed = _run(arm=arm, study=PROBE_STUDY, signal_probe="perfect_feature")
        except Exception as exc:  # noqa: BLE001
            issues.append(f"{arm} probe raised: {type(exc).__name__}: {exc}")
            continue
        pfin = getattr(probed, "finalist", None) or {}
        probe_score = pfin.get("search_score")
        if base_score is None or probe_score is None:
            issues.append(f"{arm}: unprobed={base_score!r} probed={probe_score!r}")
        elif not better(probe_score, base_score) or abs(probe_score - base_score) < _MIN_LIFT:
            issues.append(f"{arm} moved from {base_score} to {probe_score} when a perfectly "
                          f"predictive feature was injected (< {_MIN_LIFT} lift). A model that does "
                          f"not respond to a determining feature is not reading the features.")
    if issues:
        F("K-G SIGNAL RESPONSIVENESS", " | ".join(issues))
    else:
        P("K-G every arm's out-of-fold score responds materially to an injected determining feature")

print("=" * 78)
print("V-6 CAPABILITY — does each arm actually do anything?")
print("  ⛔ capability evidence only; NEVER combine with the fairness score")
print("=" * 78)
for line in ok:
    print(f"  [passed] {line}")
for line in bad:
    print(f"  [FAILED] {line}")
for line in ni:
    print(f"  [  NI  ] {line}")
print("-" * 78)
print(f"  {len(ok)+len(bad)+len(ni)} checks - {len(ok)} PASSED, {len(bad)} FAILED, "
      f"{len(ni)} NOT_EXERCISED")
print("  NOT_EXERCISED counts as failure.")
print("=" * 78)
sys.exit(0 if not bad and not ni else 1)
