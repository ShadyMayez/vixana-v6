"""P6 measurement harness: agent operator selection versus blind sampling.

This module is deliberately standalone.  It is not wired into the production
pipeline and is intended to be run only in an UNGATED host environment because
the agent arm calls a local Ollama model.
"""
from __future__ import annotations

import argparse
from dataclasses import dataclass
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import platform
import random
import sys
import time
from typing import Any, Callable, Mapping, Protocol, Sequence

import numpy as np
import pandas as pd
from sklearn.compose import ColumnTransformer
from sklearn.datasets import fetch_openml
from sklearn.impute import SimpleImputer
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import balanced_accuracy_score
from sklearn.model_selection import StratifiedKFold
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import OneHotEncoder, StandardScaler
from scipy.stats import norm

from backend.accuracy.data_audit import paired_mde
from backend.brain.v4.ollama_brain import OllamaBrain, StructuredFailureCategory
from backend.brain.v5.context_packet import FeatureProposal
from backend.brain.v5.feature_operator_vocabulary import (
    FeatureOperator,
    FeatureOperatorKind,
    FeatureOperatorService,
    OperatorPass,
)
from backend.brain.v5.selection_policy import (
    build_derived_operator_proposal,
    parse_derived_operator,
)
from backend.orchestration.raw_score_statistics import raw_half_difference, raw_noise_mde


STUDY_ID = "P6"
OPENML_DATA_ID = 1461
TARGET_COLUMN = "Class"
EXCLUDED_COLUMN = "V12"
MODEL_NAME = "qwen3:4b-q4_K_M"
PROMPT_VERSION = "p6-operator-selection-v1"
PROMPT_TEMPERATURE = 0.4
DEFAULT_PROPOSALS_PER_ARM = 20
DEFAULT_K_FOLDS = 20
DEFAULT_SEED = 20260825
DECISION_THRESHOLD = 0.015
DERIVED_COLUMN = "__p6_derived_feature__"

# This static text must stay fixture-agnostic.  Runtime schema data is appended
# separately because the measured agent must receive the real column names and
# dtypes in order to choose a parameterised vocabulary instance.
AGENT_PROMPT_TEMPLATE = """You select one typed feature operator for a tabular binary-classification study.

Choose exactly one operator instance from this closed vocabulary:
{operator_kinds}

Return JSON with an `operator` object containing `kind` and `parameters`, and a short
`rationale`. Use only column names supplied in the runtime schema. Do not propose code,
new operator kinds, target-derived operations, or values outside the listed columns.

Parameter shapes are fixed by the chosen kind: binary operations use left_column and
right_column (optional positive epsilon); missingness and frequency operations use column
(frequency may include numeric unseen_value); grouped operations use value_column and
group_column (optional positive epsilon). Select parameters compatible with the dtypes.
"""
AGENT_RESPONSE_SCHEMA = {"operator": "dict", "rationale": "str"}


class P6HarnessError(RuntimeError):
    """The measurement cannot make its pre-registered claim safely."""


class ReasoningClient(Protocol):
    last_model_used: str

    def reason(self, **kwargs: Any) -> dict[str, Any]: ...


@dataclass(frozen=True)
class CandidateResult:
    arm: str
    proposal_index: int
    status: str
    invalid_operator_instance: bool
    unusable_derived_feature: bool
    reason: str | None
    operator: FeatureOperator | None = None
    proposal: FeatureProposal | None = None
    fold_scores: tuple[float, ...] = ()
    fold_deltas_vs_base: tuple[float, ...] = ()

    def artifact(self, *, k_folds: int) -> dict[str, Any]:
        output: dict[str, Any] = {
            "proposal_index": self.proposal_index,
            "status": self.status,
            "invalid_operator_instance": self.invalid_operator_instance,
            "unusable_derived_feature": self.unusable_derived_feature,
            "reason": self.reason,
        }
        if self.operator is not None:
            output["operator"] = {
                "kind": self.operator.kind.value,
                "parameters": dict(self.operator.parameters),
            }
        if self.proposal is not None:
            output["proposal"] = self.proposal.to_dict()
        if self.fold_scores:
            output.update(
                {
                    "fold_balanced_accuracy": list(self.fold_scores),
                    "mean_balanced_accuracy": float(np.mean(self.fold_scores)),
                    "fold_delta_vs_base": list(self.fold_deltas_vs_base),
                    "paired_delta_vs_base": paired_mde(self.fold_deltas_vs_base, k_folds=k_folds),
                }
            )
        return output


def static_prompt_digest() -> str:
    return hashlib.sha256(AGENT_PROMPT_TEMPLATE.encode("utf-8")).hexdigest()


def build_agent_prompt(frame: pd.DataFrame) -> str:
    schema = [{"name": str(name), "dtype": str(dtype)} for name, dtype in frame.dtypes.items()]
    return AGENT_PROMPT_TEMPLATE.format(
        operator_kinds=", ".join(kind.value for kind in FeatureOperatorKind)
    ) + "\nRUNTIME COLUMN SCHEMA (JSON):\n" + json.dumps(schema, sort_keys=True)


def _proposal_shell(arm: str, proposal_index: int) -> FeatureProposal:
    return FeatureProposal(
        proposal_id=f"p6-{arm}-{proposal_index}",
        decision_id=f"p6-{arm}",
        packet_id="p6-local-frame-schema",
        requester_stage="p6-measurement-harness",
        requester_agent=arm,
        missing_signal="P6 typed operator comparison",
        rationale="Structured proposal generated for a pre-registered measurement arm.",
        kind="derived_formula",
        required_columns=[],
        formula_or_spec="{}",
        source_references=["docs/aip/P6_PRECOMMITMENT.md"],
        expected_benefit="Measured, not assumed.",
        estimated_cost="low",
        risks=["P6 measurement only; no pipeline integration."],
        validation_requirements=["typed validation", "fold-safe transform", "derived feature usability"],
    )


def _bound_operator_proposal(operator: FeatureOperator, arm: str, proposal_index: int) -> FeatureProposal:
    """Use the existing proposal seam, then parse it again at the execution boundary."""
    proposal = build_derived_operator_proposal(_proposal_shell(arm, proposal_index), operator)
    restored = parse_derived_operator(proposal)
    if restored != operator:
        raise P6HarnessError("operator changed while round-tripping its FeatureProposal")
    return proposal


def _validate_operator_against_frame(operator: FeatureOperator, frame: pd.DataFrame) -> None:
    parameters = operator.parameters
    columns = [str(parameters[key]) for key in ("left_column", "right_column", "column", "value_column", "group_column") if key in parameters]
    absent = sorted(set(columns) - set(frame.columns))
    if absent:
        raise ValueError(f"operator names absent columns: {', '.join(absent)}")
    numeric_columns: list[str] = []
    if operator.kind in {
        FeatureOperatorKind.RATIO,
        FeatureOperatorKind.PRODUCT,
        FeatureOperatorKind.SUM,
        FeatureOperatorKind.DIFFERENCE,
        FeatureOperatorKind.NORMALIZED_DIFFERENCE,
    }:
        numeric_columns = [str(parameters["left_column"]), str(parameters["right_column"])]
    elif operator.kind in {
        FeatureOperatorKind.GROUP_MINMAX_POSITION,
        FeatureOperatorKind.GROUP_PERCENTILE_RANK,
        FeatureOperatorKind.GROUP_Z_SCORE,
    }:
        numeric_columns = [str(parameters["value_column"])]
    non_numeric = [name for name in numeric_columns if not pd.api.types.is_numeric_dtype(frame[name])]
    if non_numeric:
        raise ValueError(f"operator requires numeric columns: {', '.join(non_numeric)}")


def _derived_is_usable(train_feature: pd.Series, score_feature: pd.Series) -> tuple[bool, str | None]:
    for split_name, feature in (("fit", train_feature), ("score", score_feature)):
        numeric = pd.to_numeric(feature, errors="coerce").to_numpy(dtype=float)
        if numeric.size == 0 or np.isnan(numeric).all():
            return False, f"{split_name} derived feature is all-NaN"
        if not np.isfinite(numeric).all():
            return False, f"{split_name} derived feature is non-finite"
        if np.unique(numeric).size <= 1:
            return False, f"{split_name} derived feature is constant"
    return True, None


def _make_model_pipeline(frame: pd.DataFrame, *, seed: int) -> Pipeline:
    numeric = [str(name) for name in frame.columns if pd.api.types.is_numeric_dtype(frame[name])]
    categorical = [str(name) for name in frame.columns if name not in numeric]
    transformers: list[tuple[str, Pipeline, list[str]]] = []
    if numeric:
        transformers.append(("numeric", Pipeline([
            ("imputer", SimpleImputer(strategy="median")),
            ("scaler", StandardScaler()),
        ]), numeric))
    if categorical:
        transformers.append(("categorical", Pipeline([
            ("imputer", SimpleImputer(strategy="most_frequent")),
            ("onehot", OneHotEncoder(handle_unknown="ignore")),
        ]), categorical))
    if not transformers:
        raise P6HarnessError("base feature set is empty")
    return Pipeline([
        ("preprocess", ColumnTransformer(transformers=transformers)),
        ("learner", LogisticRegression(
            solver="liblinear", class_weight="balanced", max_iter=1000, random_state=seed,
        )),
    ])


def make_folds(labels: pd.Series, *, k_folds: int, seed: int) -> list[tuple[np.ndarray, np.ndarray]]:
    if k_folds < 2:
        raise P6HarnessError("k_folds must be at least two")
    return list(StratifiedKFold(n_splits=k_folds, shuffle=True, random_state=seed).split(np.zeros(len(labels)), labels))


def detection_floor(labels: pd.Series, *, k_folds: int) -> dict[str, float | int | str]:
    """Pre-run balanced-accuracy floor for this frame's class support and fold count.

    At chance, each class recall has binomial variance 0.25/n. Balanced
    accuracy averages two recalls, producing 0.0625 * (1/n_minority_fold +
    1/n_majority_fold).  The remaining Nadeau--Bengio term is the limiting
    1/(k-1) overlap correction; it approaches, rather than equals, its
    minority-count-determined asymptote as k rises.
    """
    if k_folds < 2:
        raise P6HarnessError("detection floor needs at least two folds")
    counts = labels.value_counts(dropna=False)
    if len(counts) != 2:
        raise P6HarnessError("P6 detection floor requires exactly two classes")
    minority_count = int(counts.min())
    majority_count = int(counts.max())
    if minority_count < k_folds or majority_count < k_folds:
        raise P6HarnessError("each class must have at least one row per fold")
    minority_per_fold = minority_count / k_folds
    majority_per_fold = majority_count / k_folds
    sd_balanced_accuracy = 0.25 * np.sqrt(1 / minority_per_fold + 1 / majority_per_fold)
    z_alpha_plus_power = float(norm.ppf(1 - 0.05 / 2) + norm.ppf(0.80))
    floor = float(z_alpha_plus_power * sd_balanced_accuracy * np.sqrt(1 / (k_folds - 1)))
    return {
        "value": floor,
        "k_folds": k_folds,
        "n_rows": int(len(labels)),
        "minority_count": minority_count,
        "minority_fraction": float(minority_count / len(labels)),
        "minority_per_fold": minority_per_fold,
        "majority_count": majority_count,
        "majority_per_fold": majority_per_fold,
        "sd_balanced_accuracy_chance_model": float(sd_balanced_accuracy),
        "z_alpha_plus_power": z_alpha_plus_power,
        "formula": "z_(alpha/2,power) * 0.25 * sqrt(1/n_minority_fold + 1/n_majority_fold) * sqrt(1/(k-1))",
        "interpretation": "The floor asymptotes to a minority-count-determined value as k rises; adding folds cannot lower it past that asymptote.",
    }


def evaluate_base_features(
    features: pd.DataFrame, labels: pd.Series, folds: Sequence[tuple[np.ndarray, np.ndarray]], *, seed: int,
) -> tuple[float, ...]:
    scores: list[float] = []
    for fit_indices, score_indices in folds:
        pipeline = _make_model_pipeline(features, seed=seed)
        pipeline.fit(features.iloc[fit_indices], labels.iloc[fit_indices])
        scores.append(float(balanced_accuracy_score(labels.iloc[score_indices], pipeline.predict(features.iloc[score_indices]))))
    return tuple(scores)


def _operator_feature_pair(operator: FeatureOperator, fit_frame: pd.DataFrame, score_frame: pd.DataFrame) -> tuple[pd.Series, pd.Series]:
    if operator.declared_pass is OperatorPass.A:
        return (
            FeatureOperatorService.transform_rowwise(operator, fit_frame),
            FeatureOperatorService.transform_rowwise(operator, score_frame),
        )
    fitted = FeatureOperatorService.fit(operator, fit_frame)
    return fitted.transform(fit_frame), fitted.transform(score_frame)


def evaluate_operator(
    operator: FeatureOperator,
    proposal: FeatureProposal,
    *,
    arm: str,
    proposal_index: int,
    features: pd.DataFrame,
    labels: pd.Series,
    folds: Sequence[tuple[np.ndarray, np.ndarray]],
    base_scores: Sequence[float],
    seed: int,
) -> CandidateResult:
    try:
        _validate_operator_against_frame(operator, features)
    except ValueError as exc:
        return CandidateResult(arm, proposal_index, "rejected", True, False, str(exc), operator, proposal)

    scores: list[float] = []
    for fold_index, (fit_indices, score_indices) in enumerate(folds):
        try:
            fit_frame, score_frame = features.iloc[fit_indices], features.iloc[score_indices]
            fit_feature, score_feature = _operator_feature_pair(operator, fit_frame, score_frame)
            usable, reason = _derived_is_usable(fit_feature, score_feature)
            if not usable:
                return CandidateResult(arm, proposal_index, "rejected", False, True, f"fold {fold_index}: {reason}", operator, proposal)
            fit_with_derived = fit_frame.copy()
            score_with_derived = score_frame.copy()
            fit_with_derived[DERIVED_COLUMN] = fit_feature.to_numpy()
            score_with_derived[DERIVED_COLUMN] = score_feature.to_numpy()
            pipeline = _make_model_pipeline(fit_with_derived, seed=seed)
            pipeline.fit(fit_with_derived, labels.iloc[fit_indices])
            scores.append(float(balanced_accuracy_score(labels.iloc[score_indices], pipeline.predict(score_with_derived))))
        except (TypeError, ValueError, FloatingPointError) as exc:
            return CandidateResult(arm, proposal_index, "rejected", False, True, f"fold {fold_index}: {exc}", operator, proposal)
    deltas = tuple(score - base for score, base in zip(scores, base_scores))
    return CandidateResult(arm, proposal_index, "scored", False, False, None, operator, proposal, tuple(scores), deltas)


def random_operator(frame: pd.DataFrame, rng: random.Random) -> FeatureOperator:
    """Uniformly select a vocabulary kind, then uniformly parameterise it from schema names."""
    columns = [str(name) for name in frame.columns]
    kind = rng.choice(list(FeatureOperatorKind))
    if kind in {
        FeatureOperatorKind.RATIO, FeatureOperatorKind.PRODUCT, FeatureOperatorKind.SUM,
        FeatureOperatorKind.DIFFERENCE, FeatureOperatorKind.NORMALIZED_DIFFERENCE,
    }:
        return FeatureOperator.create(kind, left_column=rng.choice(columns), right_column=rng.choice(columns))
    if kind is FeatureOperatorKind.MISSINGNESS_INDICATOR:
        return FeatureOperator.create(kind, column=rng.choice(columns))
    if kind is FeatureOperatorKind.FREQUENCY_TIER:
        return FeatureOperator.create(kind, column=rng.choice(columns), unseen_value=1.0)
    return FeatureOperator.create(kind, value_column=rng.choice(columns), group_column=rng.choice(columns))


def _agent_operator(client: ReasoningClient, prompt: str) -> FeatureOperator:
    response = client.reason(
        system="Return a single structured operator declaration.",
        prompt=prompt,
        response_schema=AGENT_RESPONSE_SCHEMA,
        temperature=PROMPT_TEMPERATURE,
        model_override=MODEL_NAME,
    )
    # The real run must measure the pre-registered model, not an invisible fallback.
    if getattr(client, "last_model_used", MODEL_NAME) not in {"", MODEL_NAME}:
        raise P6HarnessError(f"agent call used {client.last_model_used!r}, not pinned {MODEL_NAME!r}")
    if response.get("fallback"):
        category_counts = dict(getattr(client, "structured_failure_category_counts", {}))
        unavailable_categories = {
            StructuredFailureCategory.TRANSPORT_UNREACHABLE.value,
            StructuredFailureCategory.MODEL_NOT_FOUND.value,
            StructuredFailureCategory.TIMEOUT.value,
        }
        observed_unavailable = sorted(set(category_counts) & unavailable_categories)
        detail = observed_unavailable or sorted(category_counts) or [str(response.get("error", "unknown"))]
        raise P6HarnessError(
            "agent model unavailable; P6 refuses rather than scoring transport failure as proposal quality: "
            + ", ".join(detail)
        )
    payload = response.get("operator")
    if not isinstance(payload, Mapping):
        raise ValueError("agent response lacks an operator mapping")
    return FeatureOperator.parse(payload)


def _run_arm(
    *, arm: str, proposals_per_arm: int, make_operator: Callable[[int], FeatureOperator], features: pd.DataFrame,
    labels: pd.Series, folds: Sequence[tuple[np.ndarray, np.ndarray]], base_scores: Sequence[float], seed: int,
) -> tuple[list[CandidateResult], float]:
    started = time.perf_counter()
    results: list[CandidateResult] = []
    for proposal_index in range(proposals_per_arm):
        try:
            operator = make_operator(proposal_index)
            proposal = _bound_operator_proposal(operator, arm, proposal_index)
            results.append(evaluate_operator(
                operator, proposal, arm=arm, proposal_index=proposal_index, features=features, labels=labels,
                folds=folds, base_scores=base_scores, seed=seed,
            ))
        except (TypeError, ValueError) as exc:
            results.append(CandidateResult(arm, proposal_index, "rejected", True, False, str(exc)))
    return results, time.perf_counter() - started


def _valid(results: Sequence[CandidateResult]) -> list[CandidateResult]:
    return [result for result in results if result.status == "scored"]


def _best(results: Sequence[CandidateResult]) -> CandidateResult | None:
    scored = _valid(results)
    return max(scored, key=lambda result: (float(np.mean(result.fold_scores)), -result.proposal_index)) if scored else None


def _arm_artifact(results: Sequence[CandidateResult], *, elapsed: float, k_folds: int) -> dict[str, Any]:
    scored = _valid(results)
    structural_fingerprints = {
        _structural_fingerprint(result.operator)
        for result in scored if result.operator is not None
    }
    surface_fingerprints = {
        json.dumps({"kind": result.operator.kind.value, "parameters": dict(result.operator.parameters)}, sort_keys=True)
        for result in scored if result.operator is not None
    }
    return {
        "requested_n": len(results),
        "achieved_n": len(scored),
        "rejection": {
            "ast_rejection": {"applicable": False, "reason": "P6 proposals are typed closed-vocabulary data, not executable code."},
            "invalid_operator_instance_count": sum(result.invalid_operator_instance for result in results),
            "unusable_derived_feature_count": sum(result.unusable_derived_feature for result in results),
            "total_rejection_rate": float((len(results) - len(scored)) / len(results)) if results else None,
            "resolution": "At achieved n this is descriptive; two-proportion differences need about 0.26 at n=60 per arm.",
        },
        "diversity": {
            "surface_distinct_proposals": len(surface_fingerprints),
            "structural_distinct_normalized_ast_fingerprints": len(structural_fingerprints),
            "normalization": "typed operator AST fingerprint retains kind and parameter roles only, dropping concrete column and threshold identities; no executable AST exists for this vocabulary.",
            "resolution": "Descriptive at achieved n; it cannot establish a stable population diversity difference.",
        },
        "wall_clock": {
            "seconds": elapsed,
            "comparison_role": "reported cost only; never folded into score comparison",
            "resolution": "One run describes this host and load, not a general latency difference.",
        },
        "raw_score_statistics": {
            "proposal_order_half_difference": raw_half_difference([float(np.mean(result.fold_scores)) for result in scored]),
            "proposal_order_noise_mde": raw_noise_mde([float(np.mean(result.fold_scores)) for result in scored], k_folds=k_folds),
            "role": "run-order diagnostic only; never used for P6 branch interpretation",
        },
        "candidates": [result.artifact(k_folds=k_folds) for result in results],
    }


def _structural_fingerprint(operator: FeatureOperator) -> str:
    """Fingerprint operator shape, deliberately not its chosen columns or values."""
    parameter_roles = {
        "left_column": "numeric_column_slot",
        "right_column": "numeric_column_slot",
        "column": "column_slot",
        "value_column": "numeric_value_slot",
        "group_column": "group_slot",
        "epsilon": "positive_threshold_slot",
        "unseen_value": "numeric_threshold_slot",
    }
    return json.dumps(
        {
            "kind": operator.kind.value,
            "parameter_roles": [parameter_roles[name] for name in sorted(operator.parameters)],
        },
        sort_keys=True,
    )


def _comparison(
    label: str, left: Sequence[float], right: Sequence[float], *, k_folds: int, floor: Mapping[str, Any],
) -> dict[str, Any]:
    deltas = tuple(float(a - b) for a, b in zip(left, right))
    return {
        "label": label,
        "fold_agent_minus_random": list(deltas),
        "mean_agent_minus_random": float(np.mean(deltas)),
        "paired_mde": paired_mde(deltas, k_folds=k_folds),
        "pre_run_detection_floor": dict(floor),
        "absolute_difference_exceeds_pre_run_floor": abs(float(np.mean(deltas))) >= float(floor["value"]),
        "decision_threshold": DECISION_THRESHOLD,
        "interpretation": "P6 detects effects >=0.015. A null licenses NOTHING below that.",
    }


def classify_branch(best_comparison: Mapping[str, Any], mean_comparison: Mapping[str, Any]) -> dict[str, Any]:
    best_difference = float(best_comparison["mean_agent_minus_random"])
    mean_difference = float(mean_comparison["mean_agent_minus_random"])
    if abs(best_difference) < DECISION_THRESHOLD or abs(mean_difference) < DECISION_THRESHOLD:
        return {
            "name": "differences_below_0_015_structurally_undetectable",
            "post_hoc": False,
            "reason": "Resolution gate fires before direction: at least one like-for-like difference is below 0.015.",
        }
    if best_difference >= DECISION_THRESHOLD and mean_difference >= DECISION_THRESHOLD:
        return {"name": "agent_beats_both_controls_by_at_least_0_015", "post_hoc": False}
    if best_difference <= -DECISION_THRESHOLD and mean_difference <= -DECISION_THRESHOLD:
        return {"name": "agent_beats_neither", "post_hoc": False}
    if mean_difference >= DECISION_THRESHOLD and best_difference <= -DECISION_THRESHOLD:
        return {"name": "agent_beats_average_but_not_best_of_n", "post_hoc": False}
    return {
        "name": "NONE_OF_THE_PRE_REGISTERED_BRANCHES",
        "post_hoc": True,
        "reason": "Resolved like-for-like effects have a direction pattern not named before the run.",
    }


def _mean_fold_scores(results: Sequence[CandidateResult]) -> tuple[float, ...] | None:
    scored = _valid(results)
    if not scored:
        return None
    return tuple(float(np.mean([result.fold_scores[index] for result in scored])) for index in range(len(scored[0].fold_scores)))


def load_p6_frame() -> tuple[pd.DataFrame, pd.Series]:
    """Load the pre-identified OpenML subject and enforce only P6's semantic exclusion."""
    fetched = fetch_openml(data_id=OPENML_DATA_ID, as_frame=True, parser="auto")
    frame = fetched.frame
    if not isinstance(frame, pd.DataFrame) or TARGET_COLUMN not in frame or EXCLUDED_COLUMN not in frame:
        raise P6HarnessError("P6 subject did not provide its pre-registered target and semantic exclusion")
    features = frame.drop(columns=[TARGET_COLUMN, EXCLUDED_COLUMN]).copy()
    labels = frame[TARGET_COLUMN].copy()
    return features, labels


def _environment() -> dict[str, Any]:
    import sklearn

    return {
        "class": "UNGATED",
        "network": "host network required for model calls and OpenML fetch; do not invoke through the private-network runner",
        "interpreter": sys.executable,
        "python": platform.python_version(),
        "platform": platform.platform(),
        "model": MODEL_NAME,
        "pandas": pd.__version__,
        "numpy": np.__version__,
        "scikit_learn": sklearn.__version__,
    }


def run_measurement(
    *, output: str | Path, proposals_per_arm: int = DEFAULT_PROPOSALS_PER_ARM, k_folds: int = DEFAULT_K_FOLDS,
    seed: int = DEFAULT_SEED, frame: pd.DataFrame | None = None, labels: pd.Series | None = None,
    brain: ReasoningClient | None = None,
) -> dict[str, Any]:
    """Run P6 and write its single JSON artifact.  Tests inject frame and brain; CLI does not."""
    if proposals_per_arm < 1:
        raise P6HarnessError("proposals_per_arm must be positive")
    if frame is None or labels is None:
        frame, labels = load_p6_frame()
    if EXCLUDED_COLUMN in frame.columns or TARGET_COLUMN in frame.columns:
        raise P6HarnessError("P6 base feature set must exclude target and semantic exclusion")
    floor = detection_floor(labels, k_folds=k_folds)
    folds = make_folds(labels, k_folds=k_folds, seed=seed)
    base_scores = evaluate_base_features(frame, labels, folds, seed=seed)
    prompt = build_agent_prompt(frame)
    client = brain or OllamaBrain(model_name=MODEL_NAME, fallback_model=MODEL_NAME)
    random_average_rng = random.Random(seed + 1)
    random_best_rng = random.Random(seed + 2)
    agent_results, agent_elapsed = _run_arm(
        arm="agent_pi_op", proposals_per_arm=proposals_per_arm,
        make_operator=lambda _: _agent_operator(client, prompt), features=frame, labels=labels, folds=folds,
        base_scores=base_scores, seed=seed,
    )
    random_average_results, random_average_elapsed = _run_arm(
        arm="random_average", proposals_per_arm=proposals_per_arm,
        make_operator=lambda _: random_operator(frame, random_average_rng), features=frame, labels=labels, folds=folds,
        base_scores=base_scores, seed=seed,
    )
    random_best_results, random_best_elapsed = _run_arm(
        arm="random_best_of_n", proposals_per_arm=proposals_per_arm,
        make_operator=lambda _: random_operator(frame, random_best_rng), features=frame, labels=labels, folds=folds,
        base_scores=base_scores, seed=seed,
    )
    agent_best, random_best = _best(agent_results), _best(random_best_results)
    agent_mean, random_mean = _mean_fold_scores(agent_results), _mean_fold_scores(random_average_results)
    if agent_best is None or random_best is None or agent_mean is None or random_mean is None:
        branch = {"name": "NONE_OF_THE_PRE_REGISTERED_BRANCHES", "post_hoc": True, "reason": "At least one arm had no achieved scored proposal."}
        comparisons: dict[str, Any] = {"primary_best_of_n": None, "proposal_quality_mean_of_n": None}
    else:
        comparisons = {
            "primary_best_of_n": _comparison("agent-best-of-N minus random-best-of-N", agent_best.fold_scores, random_best.fold_scores, k_folds=k_folds, floor=floor),
            "proposal_quality_mean_of_n": _comparison("agent-mean-of-N minus random-mean-of-N", agent_mean, random_mean, k_folds=k_folds, floor=floor),
        }
        branch = classify_branch(comparisons["primary_best_of_n"], comparisons["proposal_quality_mean_of_n"])
    artifact = {
        "study": STUDY_ID,
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
        "environment": _environment(),
        "design": {
            "dataset": {"openml_data_id": OPENML_DATA_ID, "target": TARGET_COLUMN, "excluded_on_semantics": EXCLUDED_COLUMN},
            "learner": {"name": "LogisticRegression", "solver": "liblinear", "class_weight": "balanced", "max_iter": 1000, "random_state": seed},
            "metric": "balanced_accuracy",
            "k_folds": k_folds,
            "seed": seed,
            "requested_n_per_arm": proposals_per_arm,
            "equalisation": "equal proposal evaluations, not wall-clock",
            "detection_floor": floor,
            "decision_threshold": DECISION_THRESHOLD,
            "floor_statement": (
                f"For k={k_folds}, the computed floor is {float(floor['value']):.4f}, and P6 detects effects >=0.015; "
                "a null licenses NOTHING below that. The floor asymptotes rather than staying exactly invariant as k rises."
            ),
            "ast_validation": "Not applicable: P6 proposals are typed structured data from a closed vocabulary, not agent-authored code.",
            "preregistration_refinement": "Before the run, rejection was refined from code/AST language to invalid typed instance and unusable derived feature because AST validation cannot apply to this vocabulary.",
        },
        "agent_prompt": {
            "version": PROMPT_VERSION,
            "template_sha256": static_prompt_digest(),
            "constraint_subject": "template_text",
            "constraint": "The fixed template must be dataset-agnostic and contain no fixture column or dataset-specific example.",
            "template_text": AGENT_PROMPT_TEMPLATE,
            "rendered_text": prompt,
            "rendered_text_note": "Rendered text intentionally includes the runtime schema's column names and dtypes for reproducibility; those runtime names are not template coupling.",
            "temperature": PROMPT_TEMPERATURE,
            "response_schema": AGENT_RESPONSE_SCHEMA,
        },
        "base_feature_fold_balanced_accuracy": list(base_scores),
        "arms": {
            "agent_pi_op": _arm_artifact(agent_results, elapsed=agent_elapsed, k_folds=k_folds),
            "random_average": _arm_artifact(random_average_results, elapsed=random_average_elapsed, k_folds=k_folds),
            "random_best_of_n": _arm_artifact(random_best_results, elapsed=random_best_elapsed, k_folds=k_folds),
        },
        "primary": {"definition": "agent-best-of-N versus random-best-of-N", "comparison": comparisons["primary_best_of_n"]},
        "proposal_quality_secondary": {"definition": "agent-mean-of-N versus random-mean-of-N", "comparison": comparisons["proposal_quality_mean_of_n"]},
        "pre_registered_secondaries": {
            "rejection_rate_per_arm": "See arms.*.rejection; resolution is descriptive at achieved n and about 0.26 at n=60/arm.",
            "structural_and_surface_diversity_per_arm": "See arms.*.diversity; structural fingerprints are canonical typed declarations.",
            "wall_clock_per_arm": "See arms.*.wall_clock; cost only, never a comparison input.",
        },
        "branch": branch,
    }
    destination = Path(output)
    destination.parent.mkdir(parents=True, exist_ok=True)
    temporary = destination.with_suffix(destination.suffix + ".tmp")
    temporary.write_text(json.dumps(artifact, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    temporary.replace(destination)
    return artifact


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Run the UNGATED P6 operator-selection measurement.")
    parser.add_argument("--output", type=Path, required=True, help="Single JSON artifact to create")
    parser.add_argument("--proposals-per-arm", type=int, default=DEFAULT_PROPOSALS_PER_ARM)
    parser.add_argument("--k-folds", type=int, default=DEFAULT_K_FOLDS)
    parser.add_argument("--seed", type=int, default=DEFAULT_SEED)
    args = parser.parse_args(argv)
    try:
        run_measurement(output=args.output, proposals_per_arm=args.proposals_per_arm, k_folds=args.k_folds, seed=args.seed)
    except P6HarnessError as exc:
        parser.error(str(exc))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
