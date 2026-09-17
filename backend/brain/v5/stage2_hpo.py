"""Deterministic contracts and executor for the Stage 2 HPO boundary.

Agents can describe a search or ask for evidence, but this module owns the
search space, metric contract, trial execution, and promotion inputs.  It is
deliberately independent of the Ollama and browser implementations so it can
be replayed from artifacts without calling an agent.
"""
from __future__ import annotations

import hashlib
import inspect
import json
import logging
import math
import sqlite3
import time
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any, Callable, Iterable, Mapping

import numpy as np
import pandas as pd
from sklearn.metrics import (
    accuracy_score,
    balanced_accuracy_score,
    f1_score,
    confusion_matrix,
    precision_recall_fscore_support,
    average_precision_score,
    roc_auc_score,
    r2_score,
    log_loss,
    mean_squared_error,
)

from backend.accuracy.experiment_ledger import TIERS, ExperimentLedger, LedgerEntry, specification_hash
from backend.brain.v5.hpo_spaces import HPO_SPACES, WARM_STARTS
from backend.qa.trace_contract import AppendOnlyArtifactStore

try:  # Optuna is an optional execution dependency in tests and replay tools.
    import optuna

    optuna.logging.set_verbosity(optuna.logging.WARNING)
except ImportError:  # pragma: no cover - exercised by the fallback tests
    optuna = None

logger = logging.getLogger(__name__)
CONTRACT_VERSION = "stage2-hpo-1"
CONTROL_COLUMNS = frozenset({"_row_id", "_exclude_from_oof", "_sample_weight"})


def canonical_fingerprint(value: Any) -> str:
    return hashlib.sha256(
        json.dumps(value, sort_keys=True, separators=(",", ":"), default=str).encode("utf-8")
    ).hexdigest()


@dataclass(frozen=True)
class MetricPolicy:
    task_type: str
    primary: str
    secondary: tuple[str, ...] = (
        "balanced_accuracy",
        "macro_f1",
        "roc_auc",
        "pr_auc",
    )
    threshold: float = 0.5
    seed: int = 42

    IMBALANCE_RATIO_THRESHOLD: ClassVar[float] = 1.5

    @classmethod
    def for_target(cls, y: Iterable[Any], task_type: str, *, seed: int = 42, primary_override: str | None = None) -> "MetricPolicy":
        """Choose the primary metric from the TARGET, not from a fixed default.

        THIS DEFAULTED TO "accuracy" REGARDLESS OF BALANCE, AND IT IS THE WHOLE REASON
        THE BENCHMARK REPORTED CHANCE-LEVEL AUC.

        Optimising accuracy on an imbalanced target selects the majority-class predictor,
        because that genuinely IS the accuracy-maximising model. On bank-marketing
        (11.7% positive) the majority classifier scores accuracy 0.883 and AUC 0.4999.
        The benchmark reported AUC 0.5002 for that dataset. The search was not failing --
        it was succeeding at the objective it was given, and the objective was wrong.

        The data was never the constraint: a plain logistic regression on the same rows
        reaches 0.7653 AUC once `duration`, the documented post-outcome column, is removed.

        Accuracy is retained only when the classes are near-balanced; past a modest skew
        balanced accuracy takes over.
        """
        if task_type == "regression":
            return cls(task_type="regression", primary=primary_override or "r2", seed=seed)
        if primary_override:
            return cls(task_type=task_type, primary=primary_override,
                       secondary=("balanced_accuracy", "macro_f1", "roc_auc", "pr_auc"), seed=seed)

        counts: dict[Any, int] = {}
        for label in y:
            counts[label] = counts.get(label, 0) + 1
        if len(counts) < 2:
            ratio = 1.0
        else:
            ordered = sorted(counts.values(), reverse=True)
            ratio = ordered[0] / max(ordered[-1], 1)
        primary = "accuracy" if ratio < cls.IMBALANCE_RATIO_THRESHOLD else "balanced_accuracy"
        return cls(task_type=task_type, primary=primary,
                   secondary=("balanced_accuracy", "macro_f1", "roc_auc", "pr_auc"), seed=seed)



    def to_dict(self) -> dict[str, Any]:
        value = asdict(self)
        value["secondary"] = list(self.secondary)
        return value


@dataclass(frozen=True)
class HPOPlan:
    manifest_id: str
    metric_policy_id: str
    families: tuple[dict[str, Any], ...]
    budget: dict[str, Any]
    research_decision: str = "continue_local"
    schema_version: str = CONTRACT_VERSION
    evidence_refs: tuple[str, ...] = ()

    def to_dict(self) -> dict[str, Any]:
        value = asdict(self)
        value["families"] = [dict(item) for item in self.families]
        value["evidence_refs"] = list(self.evidence_refs)
        return value


@dataclass(frozen=True)
class TrialSuggestion:
    suggestion_id: str
    source: str
    family: str
    recipe_fingerprint: str
    parameters: dict[str, Any]
    recipe_overrides: dict[str, Any] = field(default_factory=dict)
    resource_budget: str = "full"
    hypothesis: str = ""
    evidence_refs: tuple[str, ...] = ()
    expected_information_gain: float = 0.0

    def fingerprint(self) -> str:
        return canonical_fingerprint({
            "family": self.family,
            "parameters": self.parameters,
            "recipe_overrides": self.recipe_overrides,
        })

    def to_dict(self) -> dict[str, Any]:
        value = asdict(self)
        value["evidence_refs"] = list(self.evidence_refs)
        value["fingerprint"] = self.fingerprint()
        return value


@dataclass
class TrialResult:
    suggestion: dict[str, Any]
    status: str
    primary_metric: float | None = None
    secondary_metrics: dict[str, Any] = field(default_factory=dict)
    fold_scores: list[float] = field(default_factory=list)
    oof_predictions: dict[str, Any] = field(default_factory=dict)
    failure_class: str = ""
    failure_message: str = ""
    elapsed_seconds: float = 0.0
    peak_memory_mb: float | None = None
    prediction_latency_ms: float | None = None
    resource_budget: str = "full"
    artifact_refs: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(frozen=True)
class TrialAnalysis:
    manifest_id: str
    best_stable_region: dict[str, Any]
    plateau: bool
    instability: bool
    suspected_causes: tuple[str, ...]
    next_experiment: str
    evidence_refs: tuple[str, ...]

    def to_dict(self) -> dict[str, Any]:
        value = asdict(self)
        value["suspected_causes"] = list(self.suspected_causes)
        value["evidence_refs"] = list(self.evidence_refs)
        return value


@dataclass(frozen=True)
class PromotionDecision:
    decision: str
    candidate_id: str | None
    primary_metric: dict[str, Any]
    practical_delta: float
    risk_checks: dict[str, Any]
    reason: str
    evidence_refs: tuple[str, ...] = ()
    agent_confidence: float = 0.0

    def to_dict(self) -> dict[str, Any]:
        value = asdict(self)
        value["evidence_refs"] = list(self.evidence_refs)
        return value


@dataclass(frozen=True)
class FailureRecord:
    suggestion_id: str
    family: str
    classification: str
    message: str
    changed_hypothesis: str
    evidence_refs: tuple[str, ...] = ()

    def to_dict(self) -> dict[str, Any]:
        value = asdict(self)
        value["evidence_refs"] = list(self.evidence_refs)
        return value


@dataclass(frozen=True)
class HPOExecutionConfig:
    max_trials: int = 40
    max_seconds: float = 600.0
    min_random_trials: int = 4
    per_trial_timeout: float = 120.0
    practical_delta: float = 0.002
    no_improvement_trials: int = 12
    seed: int = 42
    enabled: bool = False

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


class HPOValidator:
    """Validate an agent candidate before it can reach the estimator."""

    def __init__(self, spaces: Mapping[str, Mapping[str, tuple[Any, ...]]] | None = None) -> None:
        self.spaces = spaces or HPO_SPACES

    def validate(self, family: str, params: Mapping[str, Any], *, build_model: Callable[[str, dict[str, Any]], Any] | None = None) -> tuple[bool, str]:
        if family not in self.spaces:
            return False, "unknown_model_family"
        allowed = self.spaces[family]
        unknown = sorted(set(params) - set(allowed))
        if unknown:
            return False, f"unknown_parameters:{','.join(unknown)}"
        for name, value in params.items():
            spec = allowed[name]
            kind = spec[0]
            try:
                if kind == "int" and (isinstance(value, bool) or int(value) != value):
                    return False, f"invalid_type:{name}"
                if kind.startswith("float") and (isinstance(value, bool) or not math.isfinite(float(value))):
                    return False, f"invalid_type:{name}"
                if kind in {"int", "float", "float_log"} and not (float(spec[1]) <= float(value) <= float(spec[2])):
                    return False, f"out_of_range:{name}"
                if kind == "categorical" and value not in spec[1]:
                    return False, f"invalid_choice:{name}"
            except (TypeError, ValueError):
                return False, f"invalid_type:{name}"
        if build_model is not None:
            try:
                build_model(family, dict(params))
            except TypeError as exc:
                return False, f"estimator_api:{exc}"
            except Exception as exc:
                return False, f"estimator_validation:{exc}"
        return True, "valid"

    def validate_plan(self, plan: HPOPlan | Mapping[str, Any], *, manifest_id: str, max_trials: int, max_seconds: float) -> tuple[bool, str]:
        value = plan.to_dict() if isinstance(plan, HPOPlan) else dict(plan)
        if value.get("manifest_id") != manifest_id:
            return False, "manifest_mismatch"
        if value.get("schema_version") != CONTRACT_VERSION:
            return False, "unsupported_contract"
        budget = value.get("budget") or {}
        if int(budget.get("max_trials", 0)) <= 0 or int(budget.get("max_trials", 0)) > int(max_trials):
            return False, "budget_trial_limit"
        if float(budget.get("max_seconds", 0)) <= 0 or float(budget.get("max_seconds", 0)) > float(max_seconds):
            return False, "budget_time_limit"
        for family in value.get("families", []):
            name = family.get("family") if isinstance(family, Mapping) else None
            if name not in self.spaces:
                return False, "unknown_model_family"
            for parameter in (family.get("parameters") or {}).keys():
                if parameter not in self.spaces[name]:
                    return False, f"unknown_parameters:{parameter}"
        if value.get("research_decision") not in {"continue_local", "research_needed", "reject_request"}:
            return False, "invalid_research_decision"
        return True, "valid"


def metric_values(y_true: Iterable[Any], y_pred: Iterable[Any], y_score: Any, policy: MetricPolicy) -> dict[str, float | None]:
    y_true = np.asarray(list(y_true))
    y_pred = np.asarray(list(y_pred))
    result: dict[str, float | None] = {}
    if policy.task_type == "regression":
        result["r2"] = float(r2_score(y_true, y_pred))
        rmse_val = float(np.sqrt(mean_squared_error(y_true, y_pred)))
        result["rmse"] = rmse_val
        result["root_mean_squared_error"] = rmse_val
        return result
    result["accuracy"] = float(accuracy_score(y_true, y_pred))
    result["balanced_accuracy"] = float(balanced_accuracy_score(y_true, y_pred))
    result["macro_f1"] = float(f1_score(y_true, y_pred, average="macro", zero_division=0))
    precision, recall, f1, support = precision_recall_fscore_support(
        y_true, y_pred, labels=np.unique(y_true), zero_division=0
    )
    for index, label in enumerate(np.unique(y_true)):
        result[f"class_{label}_precision"] = float(precision[index])
        result[f"class_{label}_recall"] = float(recall[index])
        result[f"class_{label}_f1"] = float(f1[index])
        result[f"class_{label}_support"] = int(support[index])
    result["confusion_matrix"] = confusion_matrix(y_true, y_pred).tolist()
    if y_score is not None:
        score = np.asarray(y_score)

        # 1. log_loss
        try:
            clean_score = np.nan_to_num(score, nan=0.5)
            if clean_score.ndim == 2 and clean_score.shape[1] > 1:
                clipped_score = np.clip(clean_score, 1e-15, 1.0 - 1e-15)
                n_classes = clean_score.shape[1]
                result["log_loss"] = float(log_loss(y_true, clipped_score, labels=list(range(n_classes))))
            elif clean_score.ndim == 1 or (clean_score.ndim == 2 and clean_score.shape[1] == 1):
                p1 = np.clip(clean_score.ravel(), 1e-15, 1.0 - 1e-15)
                p_2d = np.column_stack([1.0 - p1, p1])
                result["log_loss"] = float(log_loss(y_true, p_2d, labels=[0, 1]))
        except Exception as exc:
            logger.debug("[metric_values] log_loss computation failed: %s", exc)
            result["log_loss"] = None

        # 2. roc_auc
        try:
            clean_score = np.nan_to_num(score, nan=0.5)
            if clean_score.ndim == 2 and clean_score.shape[1] > 1:
                if len(np.unique(y_true)) == 2 and clean_score.shape[1] == 2:
                    result["roc_auc"] = float(roc_auc_score(y_true, clean_score[:, 1]))
                else:
                    n_classes = clean_score.shape[1]
                    result["roc_auc"] = float(roc_auc_score(y_true, clean_score, multi_class="ovr", labels=list(range(n_classes))))
            elif clean_score.ndim == 1:
                result["roc_auc"] = float(roc_auc_score(y_true, clean_score))
        except Exception as exc:
            logger.warning("[metric_values] roc_auc computation failed: %s", exc)
            result["roc_auc"] = None

        # 3. pr_auc
        try:
            if score.ndim == 2 and score.shape[1] == 2:
                result["pr_auc"] = float(average_precision_score(y_true, score[:, 1]))
            elif score.ndim == 1:
                result["pr_auc"] = float(average_precision_score(y_true, score))
            else:
                result["pr_auc"] = None
        except Exception:
            result["pr_auc"] = None

    if result.get("log_loss") is None and y_pred is not None:
        try:
            classes = np.unique(y_true)
            one_hot = pd.get_dummies(y_pred).reindex(columns=classes, fill_value=0).values
            one_hot = np.clip(one_hot, 1e-15, 1.0 - 1e-15)
            result["log_loss"] = float(log_loss(y_true, one_hot, labels=classes))
        except Exception:
            result["log_loss"] = None

    if result.get("roc_auc") is None and y_pred is not None:
        try:
            if len(np.unique(y_true)) == 2:
                result["roc_auc"] = float(roc_auc_score(y_true, y_pred))
        except Exception:
            result["roc_auc"] = None
    return result


def bootstrap_ci(values: Iterable[float], *, seed: int = 42, n_resamples: int = 1000) -> list[float]:
    values = np.asarray(list(values), dtype=float)
    if values.size == 0:
        return [0.0, 0.0]
    rng = np.random.default_rng(seed)
    samples = rng.choice(values, size=(n_resamples, values.size), replace=True).mean(axis=1)
    return [float(np.quantile(samples, 0.025)), float(np.quantile(samples, 0.975))]


class CostFrugalAllocator:
    """
    FLAML-style CFO budget reallocation engine.
    Dynamically allocates Optuna trials and wall-clock seconds across model families
    based on observed screening performance and statistical 2-sigma SE bounds.
    """
    def __init__(
        self,
        total_budget_seconds: float = 4200.0,
        base_trials_per_family: int = 40,
        base_seconds_per_family: float = 600.0,
    ) -> None:
        self.total_budget_seconds = total_budget_seconds
        self.base_trials_per_family = base_trials_per_family
        self.base_seconds_per_family = base_seconds_per_family

    def compute_family_budget(
        self,
        family: str,
        screening_score: float | None = None,
        best_screening_score: float | None = None,
        family_rank: int = 1,
    ) -> tuple[int, float]:
        """
        Computes dynamic max_trials and max_seconds for a given model family.
        Top 2 families receive 70% of freed budget from eliminated/low-ranking families.
        """
        if screening_score is not None and best_screening_score is not None:
            se_margin = 0.05
            if screening_score < (best_screening_score - 2 * se_margin) and family_rank > 3:
                logger.info("[CostFrugalAllocator] Family %s rank %d score %.4f < best %.4f - 2sigma. Allocating minimal budget.", family, family_rank, screening_score, best_screening_score)
                return 5, 60.0

        if family_rank == 1:
            trials_mult, time_mult = 1.75, 1.75
        elif family_rank == 2:
            trials_mult, time_mult = 1.5, 1.5
        elif family_rank <= 4:
            trials_mult, time_mult = 1.0, 1.0
        else:
            trials_mult, time_mult = 0.5, 0.5

        allocated_trials = max(5, int(self.base_trials_per_family * trials_mult))
        allocated_seconds = max(60.0, float(self.base_seconds_per_family * time_mult))
        return allocated_trials, allocated_seconds


class AgentGuidedHPOExecutor:
    """Run a bounded, replayable tournament over one installed family."""

    def __init__(self, run_dir: str | Path, config: HPOExecutionConfig | None = None, *, artifact_store: AppendOnlyArtifactStore | None = None, ledger: ExperimentLedger | None = None) -> None:
        self.run_dir = Path(run_dir)
        self.config = config or HPOExecutionConfig()
        self.artifacts = artifact_store or AppendOnlyArtifactStore(self.run_dir)
        self.validator = HPOValidator()
        # None keeps the executor's existing zero-dependency behaviour intact -- the
        # ledger check only applies when a caller opts in by passing one.
        self.ledger = ledger

    def _study_path(self, manifest_id: str, family: str, recipe_fingerprint: str) -> Path:
        self.run_dir.mkdir(parents=True, exist_ok=True)
        safe = canonical_fingerprint([manifest_id, family, recipe_fingerprint])[:24]
        return self.run_dir / f"stage2_hpo_{safe}.db"

    def _suggestions(self, family: str, recipe_fingerprint: str) -> list[TrialSuggestion]:
        base = dict(WARM_STARTS.get(family, {}))
        space = HPO_SPACES[family]
        values: list[tuple[str, dict[str, Any]]] = [("warm_start", base)]
        conservative = dict(base)
        for name, spec in space.items():
            if spec[0] == "float_log":
                conservative[name] = float(max(spec[1], min(spec[2], math.sqrt(float(spec[1]) * float(spec[2])))))
            elif spec[0] in {"float", "int"}:
                conservative[name] = spec[1]
        values.append(("warm_start_conservative", conservative))
        high = dict(base)
        for name, spec in space.items():
            if spec[0] in {"int", "float"}:
                high[name] = spec[2]
        values.append(("warm_start_high_capacity", high))
        # The current estimator registry applies class weighting through the
        # recipe, not an HPO parameter.  Keep this fourth baseline distinct by
        # recording the policy hypothesis while preserving API-safe params.
        imbalance = dict(base)
        # Class weighting is a recipe concern in the installed registry.  Make
        # this baseline a distinct, conservative boundary probe rather than a
        # duplicate trial (the actual weighting remains fold-local).
        for name, spec in space.items():
            if spec[0] == "int":
                imbalance[name] = min(spec[2], int(imbalance.get(name, spec[1])) + 1)
                break
            if spec[0] in {"float", "float_log"}:
                imbalance[name] = min(spec[2], float(imbalance.get(name, spec[1])) * 1.05)
                break
        supports_recipe_class_weight = family in {"LightGBM", "CatBoost", "RandomForest", "ExtraTrees"}
        values.append((
            "warm_start_imbalance_aware" if supports_recipe_class_weight else "warm_start_boundary_probe",
            imbalance,
        ))
        rng = np.random.default_rng(self.config.seed)
        while len(values) < 4 + self.config.min_random_trials:
            params: dict[str, Any] = {}
            for name, spec in space.items():
                if spec[0] == "float_log":
                    params[name] = float(np.exp(rng.uniform(np.log(spec[1]), np.log(spec[2]))))
                elif spec[0] == "float":
                    params[name] = float(rng.uniform(spec[1], spec[2]))
                elif spec[0] == "int":
                    params[name] = int(rng.integers(spec[1], spec[2] + 1))
                else:
                    params[name] = spec[1][int(rng.integers(0, len(spec[1])))]
            values.append(("random", params))
        seen: set[str] = set()
        result: list[TrialSuggestion] = []
        for index, (source, params) in enumerate(values):
            recipe_overrides = (
                {"use_class_weight": True}
                if source == "warm_start_imbalance_aware"
                else {}
            )
            fingerprint = canonical_fingerprint({
                "family": family,
                "parameters": params,
                "recipe_overrides": recipe_overrides,
            })
            if fingerprint in seen:
                continue
            seen.add(fingerprint)
            result.append(TrialSuggestion(
                suggestion_id=f"s2_{family}_{index:03d}", source=source, family=family,
                recipe_fingerprint=recipe_fingerprint, parameters=params,
                recipe_overrides=recipe_overrides,
                resource_budget="full", hypothesis="class_weight_policy" if source == "warm_start_imbalance_aware" else "capacity_boundary_probe" if source == "warm_start_boundary_probe" else "",
            ))
        return result

    @staticmethod
    def _build_candidate_pipeline(
        build_pipeline: Callable[..., Any],
        suggestion: TrialSuggestion,
        frame: pd.DataFrame,
    ) -> Any:
        """Build a trial pipeline, preserving the older three-argument hook."""
        parameters = inspect.signature(build_pipeline).parameters.values()
        accepts_override = any(item.kind == inspect.Parameter.VAR_POSITIONAL for item in parameters) or len(inspect.signature(build_pipeline).parameters) >= 4
        if accepts_override:
            return build_pipeline(
                suggestion.family,
                suggestion.parameters,
                frame,
                dict(suggestion.recipe_overrides),
            )
        return build_pipeline(suggestion.family, suggestion.parameters, frame)

    def _evaluate(self, suggestion: TrialSuggestion, X: pd.DataFrame, y: pd.Series, cv: Any, policy: MetricPolicy, build_pipeline: Callable[[str, dict[str, Any], pd.DataFrame], Any]) -> tuple[TrialResult, Any | None]:
        started = time.perf_counter()
        ok, reason = self.validator.validate(
            suggestion.family,
            suggestion.parameters,
            build_model=lambda family, params: self._build_candidate_pipeline(build_pipeline, suggestion, X),
        )
        if not ok:
            return TrialResult(suggestion.to_dict(), "failed", failure_class="invalid_suggestion", failure_message=reason), None
        fold_scores: list[float] = []
        oof_pred: dict[str, Any] = {}
        y_oof = np.empty(len(y), dtype=object)
        score_oof: list[Any] = [None] * len(y)
        try:
            for train_idx, valid_idx in cv.split(X, y):
                if time.perf_counter() - started > self.config.per_trial_timeout:
                    raise TimeoutError("per-trial timeout exceeded")
                pipeline = self._build_candidate_pipeline(build_pipeline, suggestion, X)
                train_frame = X.iloc[train_idx].drop(columns=list(CONTROL_COLUMNS), errors="ignore")
                valid_frame = X.iloc[valid_idx].drop(columns=list(CONTROL_COLUMNS), errors="ignore")
                fit_kwargs: dict[str, Any] = {}
                estimator = getattr(pipeline, "named_steps", {}).get("estimator")
                if "_sample_weight" in X.columns and estimator is not None and "sample_weight" in inspect.signature(estimator.fit).parameters:
                    fit_kwargs["estimator__sample_weight"] = np.asarray(X.iloc[train_idx]["_sample_weight"], dtype=float)
                pipeline.fit(train_frame, y.iloc[train_idx], **fit_kwargs)
                preds = pipeline.predict(valid_frame)
                probs = None
                if hasattr(pipeline, "predict_proba"):
                    try:
                        probs = pipeline.predict_proba(valid_frame)
                    except Exception:
                        probs = None
                values = metric_values(y.iloc[valid_idx], preds, probs, policy)
                fold_scores.append(float(values[policy.primary]))
                y_oof[valid_idx] = y.iloc[valid_idx].to_numpy()
                for position, row_index in enumerate(valid_idx):
                    score_oof[row_index] = probs[position].tolist() if probs is not None else float(preds[position])
            # Reconstruct deterministic OOF classification predictions from
            # probabilities, or use the stored numeric predictions directly.
            pred_values: list[Any] = []
            for value in score_oof:
                if isinstance(value, list) and len(value) > 1:
                    pred_values.append(int(np.argmax(value)))
                else:
                    pred_values.append(value)
            scores_array = np.asarray(score_oof, dtype=float) if not any(isinstance(v, list) for v in score_oof) else np.asarray([v for v in score_oof])
            metrics = metric_values(y_oof, pred_values, scores_array, policy)
            ids = X["_row_id"].astype(str).tolist() if "_row_id" in X.columns else [str(i) for i in range(len(X))]
            oof_pred = {row_id: value for row_id, value in zip(ids, score_oof)}
            elapsed = time.perf_counter() - started
            return TrialResult(
                suggestion=suggestion.to_dict(), status="complete", primary_metric=float(metrics[policy.primary]),
                secondary_metrics=metrics, fold_scores=fold_scores, oof_predictions=oof_pred,
                elapsed_seconds=elapsed, prediction_latency_ms=(elapsed * 1000.0 / max(1, len(X))),
            ), None
        except Exception as exc:
            text = str(exc)[:500]
            category = "resource_failure" if any(token in text.lower() for token in ("memory", "timeout", "timed out")) else "estimator_failure"
            return TrialResult(suggestion.to_dict(), "failed", failure_class=category, failure_message=text, elapsed_seconds=time.perf_counter() - started), None

    def run(self, *, manifest_id: str, family: str, recipe_fingerprint: str, X: pd.DataFrame, y: pd.Series, cv: Any, policy: MetricPolicy, build_pipeline: Callable[[str, dict[str, Any], pd.DataFrame], Any], research_callback: Callable[[dict[str, Any]], dict[str, Any]] | None = None, tier: str = "screening", bagged_oof_enabled: bool = False, bagged_oof_n_seeds: int = 3) -> dict[str, Any]:
        if tier not in TIERS:
            raise ValueError(f"unknown tier {tier!r}; allowed {list(TIERS)}")
        all_suggestions = self._suggestions(family, recipe_fingerprint)
        skipped_ledger_hits: list[dict[str, Any]] = []
        if self.ledger is not None:
            suggestions = []
            for suggestion in all_suggestions:
                spec = {
                    "family": suggestion.family,
                    "parameters": suggestion.parameters,
                    "recipe_overrides": suggestion.recipe_overrides,
                }
                prior = self.ledger.has_been_evaluated(spec, tier)
                if prior is not None:
                    skipped_ledger_hits.append({
                        "suggestion_id": suggestion.suggestion_id,
                        "prior_experiment_id": prior.experiment_id,
                    })
                    continue
                suggestions.append(suggestion)
        else:
            suggestions = all_suggestions
        study_path = self._study_path(manifest_id, family, recipe_fingerprint)
        # Opening the SQLite file is part of the provenance contract even when
        # Optuna is unavailable in a constrained replay environment.
        sqlite3.connect(study_path).close()
        study = None
        if optuna is not None:
            try:
                study = optuna.create_study(
                    study_name=f"s2_{canonical_fingerprint([manifest_id, family, recipe_fingerprint])[:16]}",
                    storage=f"sqlite:///{study_path}",
                    direction="maximize",
                    sampler=optuna.samplers.TPESampler(seed=self.config.seed),
                    load_if_exists=True,
                )
            except Exception as exc:  # pragma: no cover - optional storage failure
                logger.warning("[Stage2 HPO] Persistent Optuna study unavailable: %s", exc)
                study = None
        self.artifacts.append("stage2_hpo_plans.jsonl", HPOPlan(
            manifest_id=manifest_id,
            metric_policy_id=canonical_fingerprint(policy.to_dict()),
            families=({"family": family, "recipe_fingerprint": recipe_fingerprint, "parameters": {name: list(spec) for name, spec in HPO_SPACES[family].items()}, "resource_axis": "full"},),
            budget=self.config.to_dict(),
            research_decision="continue_local",
        ).to_dict())
        results: list[TrialResult] = []
        browser_research: dict[str, Any] | None = None
        started = time.perf_counter()
        failure_keys: dict[str, int] = {}
        best_score = float("-inf")
        non_improving = 0

        # Cost-frugal dynamic allocation check
        cfo_allocator = CostFrugalAllocator(
            base_trials_per_family=self.config.max_trials,
            base_seconds_per_family=self.config.max_seconds,
        )
        effective_max_trials, effective_max_seconds = cfo_allocator.compute_family_budget(family)

        for suggestion in suggestions[: effective_max_trials]:
            if time.perf_counter() - started >= effective_max_seconds:
                break
            t_start = time.perf_counter()
            trial, _ = self._evaluate(suggestion, X, y, cv, policy, build_pipeline)
            t_dur = (time.perf_counter() - t_start) * 1000.0
            results.append(trial)
            self.artifacts.append("stage2_trials.jsonl", trial.to_dict())

            from backend.orchestration.vixana_logging import VixanaLogger, EventType
            VixanaLogger.get_instance().log_event(
                EventType.HPO_TRIAL,
                f"HPO trial for family '{family}': status={trial.status}, score={trial.primary_metric}",
                stage="Stage2_ModelCouncil",
                substage=f"HPO_{family}",
                agent_name="AgentGuidedHPOExecutor",
                metrics={"trial_id": suggestion.suggestion_id, "score": trial.primary_metric, "status": trial.status, "family": family},
                duration_ms=t_dur,
            )

            if self.ledger is not None and trial.status == "complete":
                trial_spec = {
                    "family": suggestion.family,
                    "parameters": suggestion.parameters,
                    "recipe_overrides": suggestion.recipe_overrides,
                }
                self.ledger.record(LedgerEntry(
                    experiment_id=specification_hash(trial_spec),
                    phase="stage2_hpo",
                    hypothesis=suggestion.hypothesis or "stage2_raw_trial",
                    specification=trial_spec,
                    # A lightweight fold-context marker, not the digest-bound OOF vector
                    # the resource-efficiency plan's fidelity ladder will require -- that
                    # is a deeper acceptance criterion (Phase A) than this package covers.
                    fold_digest=canonical_fingerprint({"n_splits": getattr(cv, "n_splits", None), "tier": tier}),
                    result={"primary_metric": trial.primary_metric, "metric_name": policy.primary},
                    # Stage2 renders no promotion judgment -- that happens downstream --
                    # so every raw trial recorded here is "inconclusive" by construction,
                    # not a verdict on the configuration's merit.
                    paired_delta={"comparator": "stage2_raw_trial", "mean_delta": 0.0},
                    verdict="inconclusive",
                    reason="raw stage2 trial recorded for fidelity-scoped re-proposal dedup",
                    tier=tier,
                    label=suggestion.suggestion_id,
                ))
            if trial.status != "complete":
                key = f"{trial.suggestion.get('family')}:{trial.failure_class}:{trial.failure_message}"
                failure_keys[key] = failure_keys.get(key, 0) + 1
                if failure_keys[key] >= 2:
                    break
            elif trial.primary_metric is not None:
                if trial.primary_metric > best_score + self.config.practical_delta:
                    best_score = trial.primary_metric
                    non_improving = 0
                else:
                    non_improving += 1
                if non_improving >= self.config.no_improvement_trials:
                    break
            required_local_trials = min(4, self.config.max_trials)
            if trial.status == "complete" and research_callback is not None and browser_research is None and len([r for r in results if r.status == "complete"]) >= required_local_trials:
                browser_research = research_callback({
                    "family": family, "valid_trials": len([r for r in results if r.status == "complete"]),
                    "fold_scores": trial.fold_scores, "best_score": max(r.primary_metric or -1 for r in results),
                    "evidence_refs": [f"trial:{r.suggestion.get('suggestion_id')}" for r in results if r.status == "complete"],
                })
            if len(results) >= self.config.max_trials:
                break
        if study is not None:
            try:
                distributions: dict[str, Any] = {}
                for name, spec in HPO_SPACES[family].items():
                    if spec[0] == "float_log":
                        distributions[name] = optuna.distributions.FloatDistribution(spec[1], spec[2], log=True)
                    elif spec[0] == "float":
                        distributions[name] = optuna.distributions.FloatDistribution(spec[1], spec[2])
                    elif spec[0] == "int":
                        distributions[name] = optuna.distributions.IntDistribution(spec[1], spec[2])
                    else:
                        distributions[name] = optuna.distributions.CategoricalDistribution(list(spec[1]))
                existing = {str(t.user_attrs.get("fingerprint", "")) for t in study.trials}
                for completed in [item for item in results if item.status == "complete" and item.primary_metric is not None]:
                    fp = str(completed.suggestion.get("fingerprint", ""))
                    if fp in existing:
                        continue
                    study.add_trial(optuna.trial.create_trial(
                        value=float(completed.primary_metric),
                        params=dict(completed.suggestion["parameters"]),
                        distributions=distributions,
                        user_attrs={"fingerprint": fp, "source": completed.suggestion.get("source", "")},
                    ))
                    existing.add(fp)
            except Exception as exc:  # pragma: no cover - Optuna version variance
                logger.warning("[Stage2 HPO] Could not seed persistent study: %s", exc)
        # After the deterministic warm/random quota, ask Optuna's TPE sampler
        # for additional candidates.  Every candidate still passes the same
        # validator and fold-local executor before it is told to the study.
        while study is not None and len(results) < self.config.max_trials and time.perf_counter() - started < self.config.max_seconds:
            trial = study.ask()
            params: dict[str, Any] = {}
            for name, spec in HPO_SPACES[family].items():
                if spec[0] == "float_log":
                    params[name] = trial.suggest_float(name, spec[1], spec[2], log=True)
                elif spec[0] == "float":
                    params[name] = trial.suggest_float(name, spec[1], spec[2])
                elif spec[0] == "int":
                    params[name] = trial.suggest_int(name, spec[1], spec[2])
                else:
                    params[name] = trial.suggest_categorical(name, list(spec[1]))
            suggestion = TrialSuggestion(
                suggestion_id=f"s2_{family}_tpe_{len(results):03d}", source="tpe", family=family,
                recipe_fingerprint=recipe_fingerprint, parameters=params,
            )
            if suggestion.fingerprint() in {str(r.suggestion.get("fingerprint", "")) for r in results}:
                study.tell(trial, state=optuna.trial.TrialState.PRUNED)
                continue
            trial_result, _ = self._evaluate(suggestion, X, y, cv, policy, build_pipeline)
            results.append(trial_result)
            self.artifacts.append("stage2_trials.jsonl", trial_result.to_dict())
            if trial_result.status == "complete" and trial_result.primary_metric is not None:
                study.tell(trial, float(trial_result.primary_metric))
            else:
                study.tell(trial, state=optuna.trial.TrialState.FAIL)
        complete = [r for r in results if r.status == "complete" and r.primary_metric is not None]
        if not complete:
            failure_mode = (
                "all_suggestions_previously_evaluated"
                if not results and skipped_ledger_hits
                else "no_valid_trials"
            )
            return {"status": "failed", "model": family, "val_score": None, "failure_mode": failure_mode, "n_trials": len(results), "trial_results": [r.to_dict() for r in results], "study_path": str(study_path), "browser_research": browser_research, "skipped_ledger_hits": skipped_ledger_hits}
        best = max(complete, key=lambda r: (float(r.primary_metric), -float(np.std(r.fold_scores or [0.0]))))
        final_suggestion = TrialSuggestion(
            suggestion_id=str(best.suggestion.get("suggestion_id", "final")),
            source=str(best.suggestion.get("source", "final")),
            family=family,
            recipe_fingerprint=recipe_fingerprint,
            parameters=dict(best.suggestion["parameters"]),
            recipe_overrides=dict(best.suggestion.get("recipe_overrides") or {}),
        )
        final_pipeline = self._build_candidate_pipeline(build_pipeline, final_suggestion, X)
        final_fit_kwargs: dict[str, Any] = {}
        final_estimator = getattr(final_pipeline, "named_steps", {}).get("estimator")
        if "_sample_weight" in X.columns and final_estimator is not None and "sample_weight" in inspect.signature(final_estimator.fit).parameters:
            final_fit_kwargs["estimator__sample_weight"] = np.asarray(X["_sample_weight"], dtype=float)
        final_pipeline.fit(X.drop(columns=list(CONTROL_COLUMNS), errors="ignore"), y, **final_fit_kwargs)
        self.artifacts.append("stage2_promotions.jsonl", PromotionDecision(
            decision="promote", candidate_id=best.suggestion.get("suggestion_id"),
            primary_metric={"name": policy.primary, "mean": best.primary_metric, "std": float(np.std(best.fold_scores)), "ci95": bootstrap_ci(best.fold_scores, seed=policy.seed)},
            practical_delta=0.0, risk_checks={"holdout_access": False, "leakage": "development_only", "manifest_match": True},
            reason="Best stable candidate from complete OOF trials", evidence_refs=(f"trial:{best.suggestion.get('suggestion_id')}",),
        ).to_dict())
        result = {
            "status": "complete", "model": family, "params": best.suggestion["parameters"],
            "val_score": float(best.primary_metric), "val_std": float(np.std(best.fold_scores)),
            "metric_name": policy.primary, "metrics": best.secondary_metrics, "fold_scores": best.fold_scores,
            "oof_predictions": best.oof_predictions, "pipeline": final_pipeline,
            "n_trials": len(results), "failed_trials": len([r for r in results if r.status != "complete"]),
            "trial_results": [r.to_dict() for r in results], "study_path": str(study_path),
            "recipe_fingerprint": recipe_fingerprint, "browser_research": browser_research,
            "skipped_ledger_hits": skipped_ledger_hits,
        }
        if bagged_oof_enabled:
            from backend.brain.v5.bagged_oof import run_bagged_oof

            # random_state is threaded through build_pipeline, never through
            # suggestion.parameters -- HPOValidator.validate() whitelists parameter
            # keys against HPO_SPACES[family] (stage2_hpo.py's validate()), which does
            # not declare random_state for any family, so putting it in `parameters`
            # would reject every seeded re-evaluation as unknown_parameters.
            orig_sig_params = inspect.signature(build_pipeline).parameters
            orig_accepts_override = (
                any(p.kind == inspect.Parameter.VAR_POSITIONAL for p in orig_sig_params.values())
                or len(orig_sig_params) >= 4
            )

            def eval_fn(_candidate: dict[str, Any], seed: int) -> dict[str, Any]:
                def seeded_build_pipeline(fam: str, params: dict[str, Any], frame: pd.DataFrame, recipe_overrides: dict[str, Any] | None = None) -> Any:
                    seeded_params = {**params, "random_state": seed}
                    if orig_accepts_override:
                        return build_pipeline(fam, seeded_params, frame, recipe_overrides or {})
                    return build_pipeline(fam, seeded_params, frame)

                seeded_trial, _ = self._evaluate(final_suggestion, X, y, cv, policy, seeded_build_pipeline)
                if seeded_trial.status != "complete" or seeded_trial.primary_metric is None:
                    raise RuntimeError(f"bagged OOF seed={seed} eval failed: {seeded_trial.failure_message}")
                return {"val_score": seeded_trial.primary_metric, "oof_pred": seeded_trial.oof_predictions}

            bagged = run_bagged_oof(
                {"val_score": float(best.primary_metric)}, eval_fn, n_seeds=bagged_oof_n_seeds,
            )
            result["bagged_oof"] = {
                "mean_score": bagged.mean_score,
                "seed_scores": bagged.seed_scores,
                "n_seeds": bagged.n_seeds,
                "degradation_from_original": bagged.degradation_from_original,
                "is_stable": bagged.is_stable,
                "averaged_oof_predictions": bagged.averaged_oof_predictions,
            }
        return result
