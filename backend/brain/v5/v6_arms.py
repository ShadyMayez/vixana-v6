"""Bounded SEARCH-only development harness for the four V-6 arms.

The custody membership artifacts are the authority for SEARCH membership.  This
module deliberately does not import a splitter or a protected-data loader:
every arm gets the frame selected by the same custody-bound row-id sequence.
"""
from __future__ import annotations

from contextlib import contextmanager
from dataclasses import dataclass, field
from hashlib import sha256
import json
import os
from pathlib import Path
from functools import lru_cache
from threading import RLock
import time
from typing import Any, Callable, Iterator
import urllib.error
import urllib.request

import numpy as np
import pandas as pd

from backend.runtime_paths import load_operational_paths
from backend.studies import (
    StudySpecError,
    apply_target_normalization,
    available_studies,
    load_study_spec,
)


_REPO = Path(__file__).resolve().parents[3]
_REGISTRATION_PATH = _REPO / "docs/v6/v6_arm_registration.json"
_OPERATIONAL_PATHS = load_operational_paths(repo_root=_REPO)
_ARMS = ("A_deterministic", "B_single_agent", "C_agent_team", "D_external_automl")



@lru_cache(maxsize=None)
def _task_type(study: str, repo_root: str | None = None) -> str:
    """Task type from the study manifest.

    Before Package F the modelling path asked ``study == "v6_cls"``, which made the
    estimator, the fold assignment, the metric and the baseline properties of one
    study's NAME. Every one of those had an implicit ``else`` meaning regression, so a
    third study was silently scored as a regression.
    """
    root = Path(repo_root) if repo_root is not None else _REPO
    return load_study_spec(study, repo_root=root).task_type


def _is_classification(study: str, repo_root: str | None = None) -> bool:
    return _task_type(study, repo_root) == "binary"


def _studies(repo_root: Path | None = None) -> tuple[str, ...]:
    """Study identifiers derived from the manifests, never a literal tuple.

    Before Package C this was ``("v6_cls", "v6_reg")`` and ``_committed_source_frame``
    sent every unrecognised study down the regression branch, silently returning a real
    frame with target ``yield_grams``. Derivation is what removes that fallback.
    """
    return available_studies(repo_root if repo_root is not None else _REPO)


def _custody_receipt_path(study: str, repo_root: Path | None = None) -> Path:
    root = repo_root if repo_root is not None else _REPO
    return load_study_spec(study, repo_root=root).custody_receipt_path


_STUDIES = _studies()
_ACCOUNTING_RULE = (
    "ONE precommitted rule for all arms: measured wall clock covers setup, training and inference "
    "inside the arm's run. Fixture load and package installation are excluded and happened outside "
    "benchmark time (none required)."
)
_MAX_WALL_SECONDS = 3600.0
_MAX_EXPERIMENTS = 12
_SEED = 42
_LEDGER_LOCK = RLock()
_LEDGERS: dict[tuple[str, str], dict[str, Any]] = {}


class V6ArmError(RuntimeError):
    """A V-6 arm cannot safely complete its bounded development run."""


@dataclass(frozen=True)
class ArmResult:
    """Public result of one SEARCH-only development run.

    ``agent_visible`` is deliberately metadata-only.  It contains sealed
    commitments, never protected identities, features, labels, or scores.
    """

    arm: str
    study: str
    search_identities_received: tuple[str, ...]
    protected_rows_received: int
    agent_visible: dict[str, Any]
    finalist: dict[str, Any]
    candidate_digest: str
    identity_digest: str
    # Capability evidence. Every field here exists to make a capability claim
    # FALSIFIABLE; see docs/v6/v6_capability_attack.py. An arm that reports a
    # score without this cannot be distinguished from a constant predictor.
    fit_evidence: dict[str, Any] = field(default_factory=dict)
    # A probe run perturbs the SEARCH features and is diagnostic only.
    freezable: bool = True


def _canonical_digest(value: Any) -> str:
    payload = json.dumps(value, sort_keys=True, separators=(",", ":"), default=str)
    return sha256(payload.encode("utf-8")).hexdigest()


def _validate_request(arm: str, study: str) -> None:
    if arm not in _ARMS:
        raise ValueError(f"unknown V-6 arm {arm!r}; allowed: {', '.join(_ARMS)}")
    known = _studies()
    if study not in known:
        raise ValueError(f"unknown V-6 study {study!r}; allowed: {', '.join(known)}")


def _registration() -> dict[str, Any]:
    try:
        registration = json.loads(_REGISTRATION_PATH.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise V6ArmError("V-6 arm registration is unavailable") from exc
    if set(registration.get("arms", ())) != set(_ARMS):
        raise V6ArmError("V-6 arm registration does not match the four committed arms")
    return registration


def _ledger_template(arm: str, study: str) -> dict[str, Any]:
    registration = _registration()
    return {
        "generative_calls": 0,
        "executed_experiments": 0,
        "wall_seconds": 0.0,
        "failed_attempts": 0,
        "accounting_rule": registration["⛔_budgets"].get("accounting_rule", _ACCOUNTING_RULE),
        "arm": arm,
        "study": study,
        "n_jobs": 1,
        "threads": 1,
        "gpu": "disabled",
        "seed": _SEED,
    }


def _set_ledger(arm: str, study: str, ledger: dict[str, Any]) -> None:
    if ledger["executed_experiments"] > _MAX_EXPERIMENTS:
        raise V6ArmError("executed-experiment cap exceeded")
    if ledger["generative_calls"] > 60:
        raise V6ArmError("generative-call cap exceeded")
    _LEDGERS[(arm, study)] = dict(ledger)


def arm_ledger(arm: str, study: str) -> dict[str, Any]:
    """Return the non-fungible budget ledger for one arm/study pair."""
    _validate_request(arm, study)
    with _LEDGER_LOCK:
        ledger = _LEDGERS.get((arm, study))
        if ledger is None:
            ledger = _ledger_template(arm, study)
            _LEDGERS[(arm, study)] = ledger
        return dict(ledger)


def _load_custody_membership(study: str, *, repo_root: Path | None = None) -> tuple[tuple[str, ...], str, dict[str, Any]]:
    """Load committed SEARCH identities and sealed *commitments* only."""
    try:
        artifact = json.loads(_custody_receipt_path(study, repo_root).read_text(encoding="utf-8"))
        search = artifact["search"]
        row_ids = tuple(search["row_ids"])
        sealed = artifact["sealed"]
    except (OSError, KeyError, TypeError, json.JSONDecodeError, StudySpecError) as exc:
        raise V6ArmError(f"{study} custody artifact is unavailable or malformed") from exc
    if artifact.get("study") != study or not row_ids or any(not isinstance(row_id, str) for row_id in row_ids):
        raise V6ArmError(f"{study} custody artifact has invalid SEARCH identities")
    if len(row_ids) != len(set(row_ids)) or len(row_ids) != search.get("count"):
        raise V6ArmError(f"{study} custody SEARCH membership is not one-to-one")
    # The custody producer owns canonical membership serialization.  Consumers
    # must not recreate a parallel digest rule: use its stored commitment as
    # the authority and deliver the listed identities exactly below.
    identity_digest = search.get("membership_digest")
    if not isinstance(identity_digest, str) or len(identity_digest) != 64:
        raise V6ArmError(f"{study} custody SEARCH membership digest is invalid")
    # Metadata is the most that any arm may learn about sealed partitions.
    sealed_commitments: dict[str, Any] = {}
    for partition in ("confirmation", "terminal"):
        commitment = sealed.get(partition)
        if not isinstance(commitment, dict) or set(commitment) != {"count", "content_digest"}:
            raise V6ArmError(f"{study} has malformed sealed {partition} commitment")
        sealed_commitments[partition] = {
            "sealed": True,
            "count": commitment["count"],
            "content_digest": commitment["content_digest"],
        }
    return row_ids, identity_digest, sealed_commitments


def _committed_source_frame(study: str, *, repo_root: Path | None = None) -> tuple[pd.DataFrame, str]:
    """Load the fixed source fixture; this does not derive a split or membership.

    The classification custody artifact was committed over the binary-labelled
    study fixture, whose stable ``rN`` identities are assigned after its fixed
    binary-study normalization.  SEARCH selection below is exclusively by the
    artifact identities, never by a newly calculated split or count.
    """
    root = repo_root if repo_root is not None else _REPO
    try:
        spec = load_study_spec(study, repo_root=root)
        frame = pd.read_csv(spec.source_path)
        frame = apply_target_normalization(spec, frame)
        target = spec.target_column
    except (OSError, KeyError, ValueError, StudySpecError) as exc:
        raise V6ArmError(f"{study} fixed source fixture cannot be loaded") from exc
    frame["_row_id"] = [f"r{index}" for index in range(len(frame))]
    if target not in frame.columns or frame["_row_id"].duplicated().any():
        raise V6ArmError(f"{study} fixed source fixture has invalid identities or target")
    return frame, target


def _custody_selected_frame(source: pd.DataFrame, identities: tuple[str, ...], study: str,
                            target: str, *, repo_root: Path | None = None) -> pd.DataFrame:
    """Deliver exactly the custody sequence, failing closed on a missing identity."""
    indexed = source.set_index("_row_id", drop=False, verify_integrity=True)
    missing = [row_id for row_id in identities if row_id not in indexed.index]
    if missing:
        raise V6ArmError(f"{study} fixed source is missing custody SEARCH identities")
    selected = indexed.loc[list(identities)].copy()
    if tuple(selected["_row_id"]) != identities:
        raise V6ArmError(f"{study} custody SEARCH delivery order changed")
    _verify_row_content_bindings(selected, study, target, repo_root=repo_root)
    return selected


def _verify_row_content_bindings(selected: pd.DataFrame, study: str, target: str, *, repo_root: Path | None = None) -> None:
    """FAIL CLOSED unless every delivered row matches its custody content binding.

    ⛔ THIS IS THE HALF SET-EQUALITY CANNOT SUPPLY. F-B proves identity DELIVERY --
    set equality over id STRINGS -- and says nothing about which underlying rows
    those ids denote. A wrong filter, a wrong order or a wrong index base moves the
    feature content under an id while the id set stays identical.

    The bindings exclude the target, so this verifies row identity WITHOUT
    exposing any label. Never re-index until it agrees: a normalisation tuned
    until the digests match is fitted to the answer, not verified against it.
    """
    from backend.brain.v5.split_policy import binding_feature_columns, row_content_binding

    artifact = json.loads(_custody_receipt_path(study, repo_root).read_text(encoding="utf-8"))
    expected = artifact["search"].get("row_content_bindings")
    if not expected:
        raise V6ArmError(f"{study} custody artifact carries no row_content_bindings")
    features = binding_feature_columns(selected.columns, target)
    mismatched = [
        str(row["_row_id"])
        for _, row in selected.iterrows()
        if row_content_binding(row, features) != expected.get(str(row["_row_id"]))
    ]
    if mismatched:
        raise V6ArmError(
            f"{study} delivered rows do not match custody content bindings: "
            f"{len(mismatched)} of {len(selected)} differ (first: {mismatched[:3]}). "
            f"The identity set may be correct while the rows it denotes are not."
        )


def _gateway_evidence(arm: str, study: str) -> dict[str, Any]:
    """Exercise the registered typed gateway without invoking a generative model."""
    if arm == "A_deterministic":
        return {"gateway": "typed_v4_gateway", "roles": ["deterministic_service"], "calls": 0}
    if arm == "D_external_automl":
        return {"gateway": "external_flaml", "roles": ["external_automl"], "calls": 0}
    from backend.brain.v5 import v4_gateway

    role_tools = {
        "B_single_agent": (("framing", "validate_task_and_metric"),),
        "C_agent_team": (
            ("workflow_supervisor", "budget_query"),
            ("data_split_risk", "detect_identity_group_time_risks"),
            ("framing", "validate_task_and_metric"),
            ("feature_scientist", "validate_feature_candidate"),
            ("model_experiment_strategist", "validate_experiment_plan"),
            ("independent_critic", "leakage_probe"),
        ),
    }
    receipts: list[str] = []
    for role, tool in role_tools.get(arm, ()):
        result = v4_gateway.call_tool(tool, role=role, request={"partition": "search", "study": study})
        if isinstance(result, v4_gateway.ToolRefusal):
            raise V6ArmError(f"typed gateway refused {arm} {role}/{tool}: {result.reason}")
        receipts.append(result.observation.observation_id)
    return {"gateway": "typed_v4_gateway", "roles": [role for role, _ in role_tools[arm]], "calls": len(receipts), "receipts": receipts}


@contextmanager
def _single_thread_cpu() -> Iterator[None]:
    """Apply the committed CPU-only resource settings for model fitting."""
    names = ("OMP_NUM_THREADS", "OPENBLAS_NUM_THREADS", "MKL_NUM_THREADS", "NUMEXPR_NUM_THREADS")
    previous = {name: os.environ.get(name) for name in names}
    try:
        for name in names:
            os.environ[name] = "1"
        yield
    finally:
        for name, value in previous.items():
            if value is None:
                os.environ.pop(name, None)
            else:
                os.environ[name] = value


# ── the shared fair harness ────────────────────────────────────────────────
#
# ⛔ ONE closed candidate space, ONE preprocessing rule, ONE fold assignment, for
# ALL FOUR ARMS. Anything an arm could vary here would be a per-arm advantage,
# which is the same defect class as a per-arm threshold. The arms differ ONLY in
# HOW they choose from this space; never in what they may reach.
_CANDIDATE_SPACE_VERSION = "v6.candidates.1.0.0"
_CANDIDATE_SPACE: tuple[dict[str, Any], ...] = (
    {"candidate_id": "hgb_default", "family": "HistGradientBoosting",
     "params": {"learning_rate": 0.1, "max_iter": 200, "max_depth": None}},
    {"candidate_id": "hgb_shallow", "family": "HistGradientBoosting",
     "params": {"learning_rate": 0.05, "max_iter": 300, "max_depth": 3}},
    {"candidate_id": "extra_trees", "family": "ExtraTrees",
     "params": {"n_estimators": 300, "min_samples_leaf": 1}},
    {"candidate_id": "random_forest", "family": "RandomForest",
     "params": {"n_estimators": 300, "min_samples_leaf": 2}},
    {"candidate_id": "linear", "family": "Linear", "params": {}},
)
_CANDIDATE_IDS = tuple(candidate["candidate_id"] for candidate in _CANDIDATE_SPACE)
# Arm A's committed policy. It is a FIXED INDEX into the versioned space, chosen
# before any score was observed, so that the deterministic arm cannot become a
# post-hoc pick of whatever won.
_DETERMINISTIC_POLICY_VERSION = "v6.policy.A.1.0.0"
_DETERMINISTIC_POLICY_CANDIDATE = "hgb_default"
_FOLD_COUNT = 5
_LOCAL_ENDPOINT = "http://127.0.0.1:11434"
_LOCAL_MODEL = "qwen3:4b-q4_K_M"
_MAX_GENERATIVE_CALLS = 60
_PROBE_COLUMN = "__v6_signal_probe__"
_METRIC_THRESHOLD_POLICY = {
    "v6_cls": {
        "metric": "balanced_accuracy",
        "prediction_policy": "estimator.predict",
        "threshold_policy": "MODEL_DEFAULT_NOT_TUNED",
    },
    "v6_reg": {
        "metric": "rmse",
        "prediction_policy": "estimator.predict",
        "threshold_policy": "NOT_APPLICABLE",
    },
}


def _sklearn_base():
    """sklearn's estimator base, imported lazily to keep module import cheap."""
    from sklearn.base import BaseEstimator

    return BaseEstimator


_SklearnBase = _sklearn_base()


def _candidate(candidate_id: str) -> dict[str, Any]:
    for candidate in _CANDIDATE_SPACE:
        if candidate["candidate_id"] == candidate_id:
            return candidate
    raise V6ArmError(f"candidate {candidate_id!r} is outside the closed V-6 space")


def _feature_frame(
    frame: pd.DataFrame, target: str, *, quarantine: Sequence[str] = ()
) -> pd.DataFrame:
    """Drop the target, the custody identity, and any columns the STUDY quarantines.

    ``quarantine`` defaults to empty so every existing caller -- including the frozen
    V-6 arm path whose byte-equivalence is the proof those results were not rewritten --
    behaves exactly as before. A study that declares quarantined columns gets them
    excluded; a study that declares none is unaffected.

    ⛔ NO COLUMN IS NAMED HERE. Identifier-like columns are removed by a DERIVED
    cardinality rule inside the preprocessor, never by matching a column name.
    Hardcoding 'record_id' would make this harness correct for exactly these two
    fixtures and silently wrong for the next study.
    """
    return frame.drop(columns=[target, "_row_id", *quarantine], errors="ignore")


def _build_preprocessor(features: pd.DataFrame):
    """Fold-safe preprocessing, derived from dtypes and cardinality alone."""
    from sklearn.compose import ColumnTransformer
    from sklearn.impute import SimpleImputer
    from sklearn.pipeline import Pipeline
    from sklearn.preprocessing import OneHotEncoder, StandardScaler

    numeric = [c for c in features.columns if pd.api.types.is_numeric_dtype(features[c])]
    categorical = []
    for column in features.columns:
        if column in numeric:
            continue
        # An almost-unique text column is an identifier, not a feature. Encoding
        # it would hand every arm a memorisation channel.
        if features[column].nunique(dropna=True) > 0.5 * max(len(features), 1):
            continue
        categorical.append(column)
    return ColumnTransformer(
        [
            ("numeric", Pipeline([("impute", SimpleImputer(strategy="median")),
                                  ("scale", StandardScaler())]), numeric),
            ("categorical", Pipeline([("impute", SimpleImputer(strategy="most_frequent")),
                                      # Dense: HistGradientBoosting rejects sparse X, and
                                      # min_frequency keeps the widened matrix bounded.
                                      ("encode", OneHotEncoder(handle_unknown="ignore",
                                                               min_frequency=5,
                                                               sparse_output=False))]), categorical),
        ],
        remainder="drop",
    )


def _estimator(candidate: dict[str, Any], study: str):
    """Build the estimator for one candidate. The closed space is the allowlist."""
    from sklearn.ensemble import (ExtraTreesClassifier, ExtraTreesRegressor,
                                  HistGradientBoostingClassifier, HistGradientBoostingRegressor,
                                  RandomForestClassifier, RandomForestRegressor)
    from sklearn.linear_model import LogisticRegression, Ridge

    is_classification = _is_classification(study)
    family = candidate["family"]
    params = dict(candidate["params"])
    if family == "HistGradientBoosting":
        cls = HistGradientBoostingClassifier if is_classification else HistGradientBoostingRegressor
        return cls(random_state=_SEED, **params)
    if family == "ExtraTrees":
        cls = ExtraTreesClassifier if is_classification else ExtraTreesRegressor
        return cls(random_state=_SEED, n_jobs=1, **params)
    if family == "RandomForest":
        cls = RandomForestClassifier if is_classification else RandomForestRegressor
        return cls(random_state=_SEED, n_jobs=1, **params)
    if family == "Linear":
        return (LogisticRegression(max_iter=1000, random_state=_SEED) if is_classification
                else Ridge(random_state=_SEED))
    raise V6ArmError(f"family {family!r} is outside the closed V-6 space")


def _fold_assignment(y: pd.Series, study: str) -> list[tuple[Any, Any]]:
    """One seeded fold assignment, identical for every arm on a given study."""
    from sklearn.model_selection import KFold, StratifiedKFold

    if _is_classification(study):
        splitter = StratifiedKFold(n_splits=_FOLD_COUNT, shuffle=True, random_state=_SEED)
        return list(splitter.split(np.zeros(len(y)), y))
    splitter = KFold(n_splits=_FOLD_COUNT, shuffle=True, random_state=_SEED)
    return list(splitter.split(np.zeros(len(y))))


def _metric_score(study: str, y_true, y_pred) -> float:
    if _is_classification(study):
        from sklearn.metrics import balanced_accuracy_score

        return float(balanced_accuracy_score(y_true, y_pred))
    from sklearn.metrics import root_mean_squared_error

    return float(root_mean_squared_error(y_true, y_pred))


def _evaluate_out_of_fold(model_factory: Callable[[], Any], features: pd.DataFrame,
                          y: pd.Series, row_ids: list[str], folds: list[tuple[Any, Any]],
                          study: str) -> dict[str, Any]:
    """Score strictly out of fold and RECORD the identities that prove it.

    ⛔ THE PREDECESSOR FITTED AND PREDICTED THE SAME ROWS. The evidence returned
    here is what makes that impossible to repeat unnoticed: every scored row is
    listed against the fold whose model produced it, and that fold's fit-row
    identities are returned alongside, so the disjointness is checkable by a
    third party rather than asserted by this function.
    """
    from sklearn.pipeline import Pipeline

    predictions = np.empty(len(y), dtype=float)
    fold_assignment: dict[str, int] = {}
    per_fold_fit_row_ids: dict[str, list[str]] = {}
    with _single_thread_cpu():
        for fold_index, (fit_idx, score_idx) in enumerate(folds):
            pipeline = Pipeline([("preprocess", _build_preprocessor(features)),
                                 ("model", model_factory())])
            pipeline.fit(features.iloc[fit_idx], y.iloc[fit_idx])
            predictions[score_idx] = pipeline.predict(features.iloc[score_idx])
            per_fold_fit_row_ids[str(fold_index)] = [row_ids[i] for i in fit_idx]
            for i in score_idx:
                fold_assignment[row_ids[i]] = fold_index
    return {
        "score": _metric_score(study, y, predictions),
        "predictions": predictions,
        "scoring_regime": "out_of_fold",
        "fold_count": len(folds),
        "fold_assignment": fold_assignment,
        "per_fold_fit_row_ids": per_fold_fit_row_ids,
        "prediction_distinct_values": int(np.unique(predictions).size),
    }


def _baseline_out_of_fold(features: pd.DataFrame, y: pd.Series, row_ids: list[str],
                          folds: list[tuple[Any, Any]], study: str) -> float:
    """The constant predictor, scored on the SAME folds.

    A baseline computed on a different split is not a comparison, so this reuses
    the caller's fold objects rather than recomputing them.
    """
    from sklearn.dummy import DummyClassifier, DummyRegressor

    factory = ((lambda: DummyClassifier(strategy="prior")) if _is_classification(study)
               else (lambda: DummyRegressor(strategy="mean")))
    return _evaluate_out_of_fold(factory, features, y, row_ids, folds, study)["score"]


# ── the generative seam used by arms B and C ──────────────────────────────
def _generative_choice(*, role: str, study: str, allowed: tuple[str, ...],
                       question: str, ledger: dict[str, Any]) -> str:
    """One typed selection from the closed space, made by the local model.

    ⛔ THE MODEL SELECTS; IT NEVER EXECUTES. The only thing admitted from the
    response is a candidate_id that must already be a member of ``allowed``. No
    code, no hyperparameter value, no column name and no threshold crosses this
    boundary, so an adversarial response can at worst pick a different member of
    a space the deterministic harness already approved.
    """
    from backend.brain.v5 import v4_gateway as gateway

    if not _LOCAL_ENDPOINT.startswith("http://127.0.0.1:"):
        raise V6ArmError("the V-6 generative seam must be loopback-pinned")
    prompt = (
        "You are the " + role + " role in a bounded ML development team.\n"
        "Study: " + study + ". Question: " + question + "\n"
        "Choose exactly one candidate_id from this closed list: "
        + ", ".join(allowed) + "\n"
        "Reply with JSON only, of the form {\"candidate_id\": \"<one of the list>\"}. "
        "Do not explain."
    )
    # ⛔ `think` IS AN API PARAMETER, NOT A PROMPT TOKEN. An earlier draft wrote
    # "/no_think" into the prompt; this Ollama version ignores it, so the model
    # spent the entire num_predict budget on thinking tokens, stopped on
    # done_reason="length", and returned an EMPTY response field. The arm then
    # failed closed with "returned None" -- correct behaviour, but the cause was
    # the request, not the model.
    body = json.dumps({
        "model": _LOCAL_MODEL,
        "prompt": prompt,
        "stream": False,
        "keep_alive": "0",
        "think": False,
        "options": {"temperature": 0, "seed": _SEED, "num_predict": 256},
    }).encode()
    request = urllib.request.Request(_LOCAL_ENDPOINT + "/api/generate", data=body,
                                     method="POST", headers={"Content-Type": "application/json"})
    ledger["generative_calls"] += 1
    if ledger["generative_calls"] > _MAX_GENERATIVE_CALLS:
        raise V6ArmError("generative-call cap exceeded")
    try:
        with gateway.resource_lease("llm_inference", timeout_seconds=60):
            with urllib.request.urlopen(request, timeout=180) as response:  # nosec B310: loopback enforced above
                raw = response.read()
    except (urllib.error.URLError, OSError, TimeoutError,
            gateway.ResourceLeaseUnavailable) as exc:
        raise V6ArmError(f"local model unavailable for {role}: {type(exc).__name__}") from exc
    try:
        from backend.brain.v4.ollama_brain import extract_json

        parsed = extract_json(json.loads(raw.decode("utf-8")).get("response", ""))
        chosen = parsed.get("candidate_id") if isinstance(parsed, dict) else None
    except (ValueError, TypeError, json.JSONDecodeError, AttributeError) as exc:
        raise V6ArmError(f"{role} response was not typed JSON") from exc
    if chosen not in allowed:
        # FAIL CLOSED. Falling back to a default here would let an arm that never
        # produced an admissible choice report the deterministic arm's answer.
        raise V6ArmError(f"{role} returned {chosen!r}, which is outside the offered space")
    return str(chosen)


def _plan_candidates(arm: str, study: str, ledger: dict[str, Any]) -> tuple[list[str], dict[str, Any]]:
    """Return the candidate ids this arm will evaluate, and its planning record.

    This is the ONLY place the four arms genuinely differ.
    """
    if arm == "A_deterministic":
        return [_DETERMINISTIC_POLICY_CANDIDATE], {
            "strategy": "committed_deterministic_policy",
            "policy_version": _DETERMINISTIC_POLICY_VERSION,
        }
    if arm == "B_single_agent":
        chosen = _generative_choice(
            role="consolidated_agent", study=study, allowed=_CANDIDATE_IDS,
            question="Choose the single model candidate most likely to generalise.",
            ledger=ledger)
        return [chosen], {"strategy": "single_agent_single_pick", "chosen": chosen}
    if arm == "C_agent_team":
        # Six roles, each contributing a typed nomination; the deterministic
        # harness aggregates. The team's advantage, if any, must come from
        # searching a shortlist it reasoned its way to -- not from extra budget.
        #
        # ⛔ EACH ROLE ASKS A DIFFERENT QUESTION, NOT THE SAME QUESTION UNDER A
        # DIFFERENT NAME. The first version varied only the role label in an
        # otherwise identical prompt; at temperature 0 all six roles returned the
        # same nomination, so the "team" was one opinion billed six times and arm
        # C became arm B at six times the cost. Differentiating by name alone is
        # the 0-NAME family (T-059) reappearing inside a prompt. The remit is what
        # must differ, and the aggregation below is only meaningful because it does.
        roles = (
            ("framing", "Which candidate best fits this task type and primary metric?"),
            ("data_split_risk", "Which candidate is most robust to grouping and "
                                "distribution shift between folds?"),
            ("feature_scientist", "Which candidate best handles wide one-hot encoded "
                                  "categorical features and missing values?"),
            ("model_experiment_strategist", "Which candidate gives the best accuracy per "
                                            "unit of training time under a small budget?"),
            ("independent_critic", "Which candidate is LEAST likely to overfit this sample "
                                   "size? Argue against the popular choice."),
            ("workflow_supervisor", "Which candidate is the safest default if the others "
                                    "disagree?"),
        )
        nominations: list[str] = []
        for role, question in roles:
            nominations.append(_generative_choice(
                role=role, study=study, allowed=_CANDIDATE_IDS,
                question=question, ledger=ledger))
        ranked = sorted(set(nominations), key=lambda cid: (-nominations.count(cid),
                                                           _CANDIDATE_IDS.index(cid)))
        shortlist = ranked[:3]
        return shortlist, {"strategy": "six_role_nomination_then_search",
                           "nominations": nominations, "shortlist": shortlist}
    raise V6ArmError(f"{arm} has no planning path")


def _fit_search_candidate(arm: str, study: str, frame: pd.DataFrame, target: str,
                          ledger: dict[str, Any]) -> tuple[str, float, dict[str, Any]]:
    """Run one arm's bounded search and return its out-of-fold capability evidence."""
    y = frame[target]
    features = _feature_frame(frame, target)
    row_ids = [str(v) for v in frame["_row_id"]]
    folds = _fold_assignment(y, study)
    baseline = _baseline_out_of_fold(features, y, row_ids, folds, study)
    direction = _registration()["studies"][study]["direction"].strip().lower()
    better = (lambda a, b: a > b) if direction == "maximize" else (lambda a, b: a < b)

    if arm == "D_external_automl":
        # ⛔ FLAML's metric vocabulary is NOT Vixana's. The predecessor passed
        # "balanced_accuracy", which FLAML does not accept as a built-in; every
        # trial recorded val_loss=inf, NO estimator was trained, and predict()
        # returned None. The arm was not merely unverified, it was inert. The
        # translation to FLAML's vocabulary happens here, at the boundary, and
        # the trained-estimator check below makes a repeat impossible to miss.
        from flaml import AutoML

        def _factory():
            automl = AutoML()
            automl._v6_settings = {
                "task": "classification" if _is_classification(study) else "regression",
                "metric": "accuracy" if _is_classification(study) else "rmse",
                # ⛔ BOUNDED BY ITERATIONS, NOT WALL CLOCK. This previously read
                # `"time_budget": 60`, which made the number of completed trials
                # depend on machine load: arm D's development score drifted
                # 12.3906 -> 12.3989 between two freeze runs on ONE commit, so a
                # "frozen" finalist carried a score that would not reproduce.
                # -1 disables the wall-clock bound and lets max_iter be the only
                # stopping rule, which is deterministic.
                #
                # ⛔ THIS CHANGES WHAT HEAD PRODUCES. docs/v6/v6_finalists.json was
                # recorded under the wall-clock config and is NOT regenerable from
                # here. backend/brain/v5/v6_arms_frozen.py is the snapshot that
                # reproduces it. Owner ruling 2026-08-13, option C of
                # docs/v6/TICKET-arm-d-nondeterminism.md.
                "time_budget": -1,
                "max_iter": _MAX_EXPERIMENTS,
                "n_jobs": 1,
                "seed": _SEED,
                "verbose": 0,
            }
            return _FlamlFoldModel(automl)

        evaluation = _evaluate_out_of_fold(_factory, features, y, row_ids, folds, study)
        ledger["executed_experiments"] = 1
        model_name = "FLAML"
        chosen_id = "flaml_automl"
        planning: dict[str, Any] = {"strategy": "external_automl"}
    else:
        shortlist, planning = _plan_candidates(arm, study, ledger)
        evaluation = None
        chosen_id = ""
        for candidate_id in shortlist:
            candidate = _candidate(candidate_id)
            ledger["executed_experiments"] += 1
            trial = _evaluate_out_of_fold(lambda c=candidate: _estimator(c, study),
                                          features, y, row_ids, folds, study)
            if evaluation is None or better(trial["score"], evaluation["score"]):
                evaluation, chosen_id = trial, candidate_id
        if evaluation is None:
            raise V6ArmError(f"{arm} evaluated no candidate")
        model_name = f"{_candidate(chosen_id)['family']}:{chosen_id}"

    predictions = evaluation.pop("predictions")
    evidence = dict(evaluation)
    evidence.update({
        "baseline_score": baseline,
        "generative_invocations": ledger["generative_calls"],
        # Identity of the FITTED ARTEFACT, not of its class name. Two arms that
        # genuinely converged on the same model produce the same digest, which is
        # the honest report; nothing here can be varied by relabelling an arm.
        "fitted_model_digest": _canonical_digest({
            "candidate_space_version": _CANDIDATE_SPACE_VERSION,
            "chosen": chosen_id,
            "oof_predictions": [round(float(p), 9) for p in predictions],
        }),
        "candidate_space_version": _CANDIDATE_SPACE_VERSION,
        "planning": planning,
        # ⛔ THE WINNING CANDIDATE, RECORDED EXPLICITLY. `planning` carries what an
        # arm considered, not what it chose: arm C's shortlist has three entries
        # and the winner is decided by the search below it. `fitted_model_digest`
        # commits to the winner but is not invertible. Without this field a frozen
        # finalist cannot be REFIT at confirmation time, which would make the
        # freeze unusable for the event it exists to serve.
        "chosen_candidate": chosen_id,
        "model_name": model_name,
    })
    return model_name, evidence["score"], evidence


class _FlamlFoldModel(_SklearnBase):
    """Adapt FLAML to the estimator protocol the shared OOF harness expects.

    It exists so Arm D is scored by the SAME fold assignment and the SAME metric
    function as every other arm. An external system scored by its own internal
    validation split would not be in the same comparison.
    """

    def __init__(self, automl: Any) -> None:
        self._automl = automl

    def fit(self, X, y):  # noqa: N803 - sklearn protocol
        self._automl.fit(X, y, **self._automl._v6_settings)
        if getattr(self._automl, "model", None) is None:
            raise V6ArmError(
                "FLAML trained no estimator; a run that produces no model cannot be scored "
                "and must never be reported as a result")
        self.fitted_ = True
        return self

    def predict(self, X):  # noqa: N803 - sklearn protocol
        predictions = self._automl.predict(X)
        if predictions is None:
            raise V6ArmError("FLAML returned no predictions")
        return predictions

    def get_params(self, deep: bool = True) -> dict[str, Any]:
        return {}

    def set_params(self, **params: Any):
        return self


def _apply_signal_probe(frame: pd.DataFrame, target: str, probe: str) -> pd.DataFrame:
    """Inject a known signal AFTER custody verification, for step-7b probing only.

    ⛔ DIAGNOSTIC ONLY, AND NEVER FREEZABLE. This deliberately runs after
    ``_verify_row_content_bindings`` so the custody check still sees the delivered
    rows unmodified: the probe must not be able to launder a binding mismatch.
    A result carrying a probe is marked ``freezable=False`` and cannot become a
    cohort finalist.
    """
    if probe != "perfect_feature":
        raise V6ArmError(f"unknown signal probe {probe!r}")
    probed = frame.copy()
    # A feature that DETERMINES the target. A model that reads its features must
    # improve; a constant predictor cannot move at all. That asymmetry is the
    # whole point of the probe.
    probed[_PROBE_COLUMN] = pd.to_numeric(probed[target], errors="coerce").astype(float)
    return probed


def run_development_arm(*, arm: str, study: str, dry_run: bool = False,
                        signal_probe: str | None = None) -> ArmResult:
    """Run one bounded V-6 SEARCH development arm.

    ``dry_run`` intentionally preserves identity loading, exact frame selection,
    typed-gateway delivery, and ledger measurement.  It skips only fit/predict.

    ``signal_probe`` injects a known signal into the SEARCH features so that an
    arm's responsiveness can be perturbed and observed.  Probe runs are diagnostic
    and never freezable.
    """
    _validate_request(arm, study)
    registration = _registration()
    source, target = _committed_source_frame(study)  # fixture I/O is outside benchmark timing
    started = time.monotonic()
    ledger = _ledger_template(arm, study)
    try:
        identities, identity_digest, sealed_commitments = _load_custody_membership(study)
        search_frame = _custody_selected_frame(source, identities, study, target)
        gateway = _gateway_evidence(arm, study)
        agent_visible = {
            "study": study,
            "search": {"count": len(identities), "membership_digest": identity_digest},
            "sealed_partitions": sealed_commitments,
            "delivery": gateway,
        }
        if signal_probe is not None:
            search_frame = _apply_signal_probe(search_frame, target, signal_probe)
        model_name = "dry_run_no_training"
        score: float | None = None
        evidence: dict[str, Any] = {}
        if not dry_run:
            model_name, score, evidence = _fit_search_candidate(
                arm, study, search_frame, target, ledger)
            ledger["generative_calls"] = evidence["generative_invocations"]
        candidate_digest = _canonical_digest(
            {
                "arm": arm,
                "study": study,
                "identity_digest": identity_digest,
                "model": model_name,
                "search_score": None if score is None else round(score, 12),
                "registration": registration["arms"][arm],
            }
        )
        finalist = {
            "arm": arm,
            "study": study,
            "candidate_digest": candidate_digest,
            "metric": registration["studies"][study]["metric"],
            "direction": registration["studies"][study]["direction"],
            "search_score": score,
        }
        return ArmResult(
            arm=arm,
            study=study,
            search_identities_received=identities,
            protected_rows_received=0,
            agent_visible=agent_visible,
            finalist=finalist,
            candidate_digest=candidate_digest,
            identity_digest=identity_digest,
            fit_evidence=evidence,
            freezable=signal_probe is None,
        )
    except Exception:
        # A failed run cannot be a free retry.  A fit attempt has already set
        # this to one; a custody/gateway failure consumes its first attempt
        # here, and both cases remain visible in the ledger.
        if ledger["executed_experiments"] == 0:
            ledger["executed_experiments"] = 1
        ledger["failed_attempts"] += 1
        raise
    finally:
        ledger["wall_seconds"] = time.monotonic() - started
        with _LEDGER_LOCK:
            _set_ledger(arm, study, ledger)


__all__ = ["ArmResult", "V6ArmError", "arm_ledger", "run_development_arm"]
