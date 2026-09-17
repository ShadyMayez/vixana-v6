from __future__ import annotations

import json
import logging
import os
import re
import time
from typing import Any

import numpy as np
import pandas as pd
import requests
from pandas.api.types import is_numeric_dtype
from pydantic import BaseModel, Field
from backend.llm import AgentModelRole, SharedOllamaClient, get_available_ollama_models, get_default_reasoning_model

logger = logging.getLogger(__name__)

from .knowledge_registry import KnowledgeRegistry, pydantic_dump, pydantic_validate
from .data_quality_guard import DataQualityGuard
from .leakage_guard import LeakageGuard
from .target_guard import TargetGuard


class TargetBehavior(BaseModel):
    target_type: str
    distribution_summary: str
    risk_notes: list[str] = Field(default_factory=list)


class TimeSeriesProfile(BaseModel):
    is_time_series: bool = False
    time_column: str | None = None
    frequency: str = "unknown"
    trend_expected: bool = False
    seasonality_expected: bool = False
    regime_change_possible: bool = False
    validation_required: str = "standard"


class ProcessingHypothesis(BaseModel):
    name: str
    why: str
    risk: str
    confidence: float


class ModelHypothesis(BaseModel):
    model_family: str
    why: str
    risk: str
    confidence: float


class ApproachToAvoid(BaseModel):
    approach: str
    reason: str


class SherlockDeduction(BaseModel):
    data_nature: str
    task_type: str
    problem_framing: str
    target_behavior: TargetBehavior
    data_pathologies: list[str] = Field(default_factory=list)
    hidden_signals: list[str] = Field(default_factory=list)
    leakage_risks: list[str] = Field(default_factory=list)
    missingness_interpretation: str
    time_series_profile: TimeSeriesProfile = Field(default_factory=TimeSeriesProfile)
    preprocessing_hypotheses: list[ProcessingHypothesis] = Field(default_factory=list)
    feature_engineering_hypotheses: list[ProcessingHypothesis] = Field(default_factory=list)
    model_hypotheses: list[ModelHypothesis] = Field(default_factory=list)
    approaches_to_avoid: list[ApproachToAvoid] = Field(default_factory=list)
    search_needed: bool = False
    search_reason: str = ""
    search_queries: list[str] = Field(default_factory=list)
    novelty_score: int = 0
    confidence: float = 0.0
    sherlock_summary: str = ""


class SherlockAgent:
    """Dataset understanding layer that reasons before the normal AutoML pipeline."""

    def __init__(
        self,
        knowledge_registry: KnowledgeRegistry,
        ollama_url: str = "http://127.0.0.1:11434/api/generate",
        model_name: str | None = None,
    ) -> None:
        self.knowledge_registry = knowledge_registry
        self.ollama_url = ollama_url
        # ``None`` means use the configured default; an explicit empty string
        # is the supported deterministic/offline mode used by the pipeline's
        # safety fixtures.  Treating ``""`` as a default silently activates a
        # brain call and can replace validated heuristics with an incomplete
        # response.
        self.model_name = get_default_reasoning_model() if model_name is None else model_name
        # Keep local reasoning advisory. If the local model stalls, Vixana should
        # fall back quickly to deterministic heuristics instead of freezing stage 1.
        self.request_timeout_seconds = max(
            5.0,
            min(self._env_float("VIXANA_SHERLOCK_REQUEST_TIMEOUT_SECONDS", 25.0), 60.0),
        )
        self.retry_delay_seconds = self._env_float("VIXANA_SHERLOCK_RETRY_DELAY_SECONDS", 1.0)
        self.max_retries = max(1, int(self._env_float("VIXANA_SHERLOCK_MAX_RETRIES", 1.0)))
        # Sherlock produces a structured, auditable decision.  Hidden
        # reasoning both delays the visible agent state and makes JSON output
        # less reliable, so it is opt-in rather than inherited globally.
        self.enable_thinking = self._env_bool("VIXANA_SHERLOCK_ENABLE_THINKING", False)
        self.max_tokens = max(128, min(int(self._env_float("VIXANA_SHERLOCK_MAX_TOKENS", 512.0)), 1024))
        self.last_reasoning_backend = "not_started"
        self.last_model_used = ""
        self.last_error = ""
        self.last_llm_metadata: dict[str, Any] = {}
        self.ollama_healthy = False
        self.system_prompt = self.knowledge_registry.load_prompt("sherlock_system_prompt.md")
        self.data_quality_guard = DataQualityGuard()
        self.leakage_guard = LeakageGuard()
        self.target_guard = TargetGuard()
        self.ollama_client = SharedOllamaClient(ollama_url=ollama_url, timeout=self.request_timeout_seconds)

    def verify_ollama_connection(self) -> dict[str, Any]:
        """Pre-flight health check for the Ollama LLM backend."""
        try:
            models = get_available_ollama_models(self.ollama_url, timeout=5)
            model_available = any(self.model_name in m for m in models)
            self.ollama_healthy = model_available
            status = {
                "healthy": model_available,
                "url": self.ollama_url,
                "model": self.model_name,
                "available_models": models,
                "error": "" if model_available else f"Model '{self.model_name}' not found in Ollama. Available: {models}",
            }
            if not model_available:
                logger.warning("Sherlock health check: model '%s' not found in Ollama. Available: %s", self.model_name, models)
            else:
                logger.info("Sherlock health check passed: model '%s' available on %s", self.model_name, self.ollama_url)
            return status
        except Exception as exc:
            self.ollama_healthy = False
            logger.error("Sherlock health check FAILED: cannot reach Ollama at %s — %s", self.ollama_url, exc)
            return {"healthy": False, "url": self.ollama_url, "model": self.model_name, "error": str(exc)}

    def observe(self, df: pd.DataFrame, target_col: str) -> dict[str, Any]:
        if target_col not in df.columns:
            raise ValueError(f"Target column '{target_col}' not found in dataset")

        features = df.drop(columns=[target_col], errors="ignore")
        quality_result = self.data_quality_guard.inspect_and_clean(df, target_col).to_dict()
        column_policy = self.leakage_guard.inspect(df, target_col)
        target_guard = self.target_guard.inspect(df[target_col], target_col, len(df))
        time_candidates = self._detect_time_candidates(features)
        time_column = time_candidates[0] if time_candidates else None
        task_type_guess = target_guard.get("inferred_task") or self._infer_task_type(df[target_col], time_column is not None)
        imbalance_ratio = self._imbalance_ratio(df[target_col], task_type_guess)
        numeric_cols = [col for col in features.columns if is_numeric_dtype(features[col])]
        categorical_cols = [col for col in features.columns if col not in numeric_cols]
        text_like_cols = self._detect_text_like_columns(features[categorical_cols] if categorical_cols else features.iloc[:, 0:0])
        high_cardinality_cols = [
            col
            for col in categorical_cols
            if features[col].nunique(dropna=True) > 20 or features[col].nunique(dropna=True) / max(len(features), 1) > 0.3
        ]
        missing_pct = (df.isna().mean() * 100.0).round(4).to_dict()
        size_mb = float(df.memory_usage(deep=True).sum() / 1e6)
        duplicate_rows = int(df.duplicated().sum())
        leakage_suspects = self._detect_leakage_suspects(df, target_col, task_type_guess)
        numeric_summary = self._numeric_summary(df, numeric_cols, target_col)
        time_profile = self._time_profile(df, time_column)
        novelty_score = int(
            min(
                100,
                15 * bool(text_like_cols)
                + 15 * bool(high_cardinality_cols)
                + 20 * bool(time_column)
                + 20 * bool(leakage_suspects)
                + 15 * bool(imbalance_ratio > 5)
                + 15 * bool(missing_pct and max(missing_pct.values()) > 40),
            )
        )

        clues = {
            "n_rows": int(len(df)),
            "n_cols": int(len(df.columns)),
            "feature_count": int(max(len(df.columns) - 1, 0)),
            "size_mb": size_mb,
            "target_col": target_col,
            "target_dtype": str(df[target_col].dtype),
            "target_unique": int(df[target_col].nunique(dropna=True)),
            "task_type_guess": task_type_guess,
            "numeric_cols": numeric_cols,
            "categorical_cols": categorical_cols,
            "datetime_cols": time_candidates,
            "text_like_cols": text_like_cols,
            "high_cardinality_cols": high_cardinality_cols,
            "missing_pct": missing_pct,
            "imbalance_ratio": float(imbalance_ratio),
            "duplicate_rows": duplicate_rows,
            "duplicate_ratio": float(duplicate_rows / max(len(df), 1)),
            "leakage_suspects": leakage_suspects,
            "column_policy": column_policy,
            "data_quality": quality_result,
            "target_guard": target_guard,
            "numeric_summary": numeric_summary,
            "time_series_profile": time_profile,
            "target_preview": self._target_preview(df[target_col], task_type_guess),
            "feature_type_summary": {
                "numeric": len(numeric_cols),
                "categorical": len(categorical_cols),
                "datetime": len(time_candidates),
                "text_like": len(text_like_cols),
            },
            "novelty_score": novelty_score,
            "standard_problem_guess": self._standard_problem_guess(task_type_guess, time_column, text_like_cols),
            "compute_constraints": {
                "local_only": True,
                "size_bucket": self._size_bucket(len(df)),
            },
        }
        return clues

    def reason(self, clues: dict[str, Any]) -> dict[str, Any]:
        if self.model_name:
            llm_result = self._reason_with_ollama(clues)
            if llm_result is not None:
                self.last_reasoning_backend = "ollama"
                self.last_model_used = self.model_name
                self.last_error = ""
                logger.info("Sherlock reasoning completed via Ollama model '%s'", self.model_name)
                return llm_result
            logger.warning(
                "Sherlock LLM reasoning FAILED — falling back to deterministic heuristics. "
                "Last error: %s. Model: %s, URL: %s",
                self.last_error, self.model_name, self.ollama_url,
            )
        else:
            logger.info("Sherlock: no model_name configured, using deterministic fallback")
        self.last_reasoning_backend = "deterministic_fallback"
        self.last_model_used = self.model_name
        return pydantic_dump(pydantic_validate(SherlockDeduction, self._fallback_reason(clues)))

    def _reason_with_ollama(self, clues: dict[str, Any], _retries: int | None = None) -> dict[str, Any] | None:
        prompt = (
            f"{self.system_prompt}\n\n"
            "Dataset clues:\n"
            f"{json.dumps(clues, indent=2, default=str)}\n\n"
            "Return one compact JSON object only.\n"
            "Do not use markdown fences, bullet points, or explanatory prose.\n"
            "Keep string values short and direct.\n"
            "Return only valid JSON matching the contract."
        )
        last_exc: Exception | None = None
        retries = max(1, int(_retries or self.max_retries))
        request_timeout = (5.0, self.request_timeout_seconds)
        for attempt in range(1, retries + 1):
            try:
                logger.info("Sherlock Ollama call attempt %d/%d to %s (model=%s)", attempt, retries, self.ollama_url, self.model_name)
                response = self.ollama_client.generate_text(
                    prompt=prompt,
                    role=AgentModelRole.TASK_AWARENESS,
                    caller_name="SherlockAgent.reason",
                    preferred_model=self.model_name,
                    temperature=0.1,
                    max_tokens=self.max_tokens,
                    request_timeout=request_timeout,
                    expect_json=True,
                    thinking_requested=self.enable_thinking,
                    json_schema=self._ollama_response_schema(),
                )
                self.last_llm_metadata = dict(response.metadata)
                self.last_model_used = str(response.metadata.get("selected_model", self.model_name))
                elapsed = float(response.metadata.get("elapsed_seconds", 0.0) or 0.0)
                raw = response.text.strip()
                logger.info("Sherlock Ollama response received in %.1fs (%d chars)", elapsed, len(raw))
                payload = self._extract_json_object(raw)
                if payload is None:
                    logger.warning("Sherlock: Ollama returned non-JSON response (attempt %d). Raw[:200]: %s", attempt, raw[:200])
                    self.last_error = f"non_json_response_attempt_{attempt}"
                    last_exc = ValueError(f"Non-JSON response: {raw[:200]}")
                    continue
                validated = pydantic_validate(SherlockDeduction, payload)
                return pydantic_dump(validated)
            except requests.exceptions.ConnectionError as exc:
                logger.error("Sherlock: Ollama connection refused (attempt %d/%d): %s", attempt, retries, exc)
                self.last_error = f"connection_refused: {exc}"
                last_exc = exc
                break  # No point retrying if server is down
            except requests.exceptions.Timeout as exc:
                logger.error("Sherlock: Ollama timed out (attempt %d/%d): %s", attempt, retries, exc)
                self.last_error = f"timeout: {exc}"
                last_exc = exc
            except Exception as exc:
                logger.error("Sherlock: Ollama call failed (attempt %d/%d): %s", attempt, retries, exc)
                self.last_error = f"unexpected: {exc}"
                last_exc = exc
            if attempt < retries:
                time.sleep(self.retry_delay_seconds)
        self.last_reasoning_backend = "ollama_failed"
        self.last_error = str(last_exc) if last_exc else "unknown_failure"
        return None

    def _env_float(self, name: str, default: float) -> float:
        raw = os.getenv(name)
        if raw is None:
            return default
        try:
            return float(raw)
        except Exception:
            return default

    def _env_bool(self, name: str, default: bool) -> bool:
        raw = os.getenv(name)
        if raw is None:
            return default
        return raw.strip().lower() not in {"0", "false", "no", "off"}

    @staticmethod
    def _ollama_response_schema() -> dict[str, Any]:
        """Compact schema for the local model's observable Stage 1 decision.

        The Pydantic contract contains many optional advisory fields.  Sending
        its full schema to a small local model wastes context and delays the
        agent; these required fields are sufficient to validate a response and
        the remaining fields keep their safe contract defaults.
        """
        return {
            "type": "object",
            "properties": {
                "data_nature": {"type": "string"},
                "task_type": {"type": "string"},
                "problem_framing": {"type": "string"},
                "target_behavior": {
                    "type": "object",
                    "properties": {
                        "target_type": {"type": "string"},
                        "distribution_summary": {"type": "string"},
                        "risk_notes": {"type": "array", "items": {"type": "string"}},
                    },
                    "required": ["target_type", "distribution_summary"],
                },
                "missingness_interpretation": {"type": "string"},
                "sherlock_summary": {"type": "string"},
            },
            "required": [
                "data_nature",
                "task_type",
                "problem_framing",
                "target_behavior",
                "missingness_interpretation",
            ],
        }

    def _fallback_reason(self, clues: dict[str, Any]) -> dict[str, Any]:
        task_type = clues["task_type_guess"]
        time_profile = clues["time_series_profile"]
        text_like = clues.get("text_like_cols", [])
        high_card = clues.get("high_cardinality_cols", [])
        imbalance = float(clues.get("imbalance_ratio", 1.0))
        missing_pct = clues.get("missing_pct", {})
        novelty = int(clues.get("novelty_score", 0))
        data_pathologies: list[str] = []
        hidden_signals: list[str] = []
        leakage_risks = list(clues.get("leakage_suspects", []))
        preprocessing: list[dict[str, Any]] = []
        features: list[dict[str, Any]] = []
        models: list[dict[str, Any]] = []
        avoid: list[dict[str, str]] = []
        risk_notes: list[str] = []
        if clues.get("target_guard", {}).get("target_status") == "suspicious":
            leakage_risks.append(clues["target_guard"]["risk"])
        if clues.get("data_quality", {}).get("summary", {}).get("dropped_rows", 0) > 0:
            data_pathologies.append("malformed_rows_detected")
            risk_notes.extend(clues["data_quality"].get("warnings", []))
            preprocessing.append(
                {
                    "name": "drop_malformed_rows_early",
                    "why": "Malformed mixed-token rows can poison task inference and training.",
                    "risk": "Over-aggressive cleanup could remove valid edge cases if thresholds are wrong.",
                    "confidence": 0.86,
                }
            )

        if any(value > 30 for value in missing_pct.values()):
            data_pathologies.append("material_missingness")
            preprocessing.append(
                {
                    "name": "missing_indicator_plus_robust_imputation",
                    "why": "Several columns contain substantial missingness that may carry signal.",
                    "risk": "Improper imputation could erase missingness structure.",
                    "confidence": 0.83,
                }
            )
        if high_card:
            data_pathologies.append("high_cardinality_categoricals")
            preprocessing.append(
                {
                    "name": "target_or_frequency_encoding",
                    "why": "High-cardinality categoricals are present and naive one-hot expansion may be wasteful.",
                    "risk": "Target encoding must be leakage-safe.",
                    "confidence": 0.87,
                }
            )
            models.append(
                {
                    "model_family": "catboost",
                    "why": "Categorical-heavy tabular data often benefits from CatBoost-style handling.",
                    "risk": "Can still overfit if validation is weak.",
                    "confidence": 0.84,
                }
            )
        if text_like:
            hidden_signals.append("text_semantics_may_help")
            features.append(
                {
                    "name": "tfidf_or_text_embeddings",
                    "why": "Text-like columns may contain predictive semantics beyond categorical identity.",
                    "risk": "Sparse text can increase dimensionality rapidly.",
                    "confidence": 0.78,
                }
            )
            models.append(
                {
                    "model_family": "linear_margin",
                    "why": "Linear margin models remain strong baselines for TF-IDF style text signals.",
                    "risk": "May underfit nonlinear tabular interactions.",
                    "confidence": 0.68,
                }
            )
        if imbalance > 5 and "classification" in task_type:
            data_pathologies.append("severe_class_imbalance")
            risk_notes.append(f"Imbalance is approximately {imbalance:.2f}:1.")
            preprocessing.append(
                {
                    "name": "class_weight_threshold_tuning",
                    "why": "Imbalanced targets call for weighting and threshold-aware evaluation.",
                    "risk": "Accuracy alone may overstate performance.",
                    "confidence": 0.89,
                }
            )
            models.append(
                {
                    "model_family": "gradient_boosting",
                    "why": "Boosting families can absorb class weights and nonlinear effects in imbalanced tabular data.",
                    "risk": "Wrong metric choice can still hide minority-class failure.",
                    "confidence": 0.9,
                }
            )
            avoid.append(
                {
                    "approach": "accuracy_only_optimization",
                    "reason": "Accuracy can be misleading under severe class imbalance.",
                }
            )
        if time_profile["is_time_series"]:
            hidden_signals.append("temporal_dependency")
            features.append(
                {
                    "name": "lag_rolling_calendar_features",
                    "why": "Temporal ordering suggests prior observations and seasonality may matter.",
                    "risk": "Future leakage is possible if features are computed after the split.",
                    "confidence": 0.92,
                }
            )
            models.extend(
                [
                    {
                        "model_family": "lightgbm_ts",
                        "why": "Lagged tabular boosting is a strong local-first baseline for time-aware data.",
                        "risk": "Requires leakage-safe validation.",
                        "confidence": 0.86,
                    },
                    {
                        "model_family": "xgboost_ts",
                        "why": "Boosted trees with lag features handle nonlinear temporal interactions well.",
                        "risk": "Feature plan must be strictly chronological.",
                        "confidence": 0.82,
                    },
                ]
            )
            avoid.append(
                {
                    "approach": "random_train_test_split",
                    "reason": "Random splitting is unsafe when time order drives the target.",
                }
            )
            risk_notes.append("Time features were detected, so Vixana should route this run through time-series processing.")
        if clues.get("column_policy", {}).get("id_like_columns"):
            data_pathologies.append("possible_id_leakage_or_memorization")
            leakage_risks.append("ID-like columns were detected and should be removed before training.")
            avoid.append(
                {
                    "approach": "keep_id_like_columns",
                    "reason": "ID-like fields can create memorization, leakage, and misleading SHAP dominance.",
                }
            )
            risk_notes.append("ID-like columns were detected. Safe training should drop them and consider grouped validation.")
        if clues.get("target_guard", {}).get("target_status") == "suspicious":
            data_pathologies.append("suspicious_target_distribution")
            avoid.append(
                {
                    "approach": "train_final_model_before_target_validation",
                    "reason": "Target appears mixed or corrupted and should be validated before training.",
                }
            )
            risk_notes.extend(clues["target_guard"].get("warnings", []))
        if not models:
            if task_type == "regression":
                models.extend(
                    [
                        {
                            "model_family": "gradient_boosting",
                            "why": "General tabular regression usually benefits from boosted trees first.",
                            "risk": "May miss linear structure if the target is mostly additive.",
                            "confidence": 0.82,
                        },
                        {
                            "model_family": "linear",
                            "why": "A regularized linear baseline remains valuable for sparse or small-sample regression.",
                            "risk": "Will underfit nonlinear signal.",
                            "confidence": 0.68,
                        },
                    ]
                )
            else:
                models.extend(
                    [
                        {
                            "model_family": "gradient_boosting",
                            "why": "Boosted trees remain the strongest general baseline for mixed-feature tabular classification.",
                            "risk": "Sensitive to leakage and imbalance handling.",
                            "confidence": 0.84,
                        },
                        {
                            "model_family": "linear",
                            "why": "A scaled linear baseline helps calibrate whether the problem is mostly additive.",
                            "risk": "May miss interactions or nonlinear boundaries.",
                            "confidence": 0.66,
                        },
                    ]
                )

        if not features:
            features.append(
                {
                    "name": "interaction_and_datetime_parts",
                    "why": "Tabular problems often improve with targeted interactions and date decomposition.",
                    "risk": "Over-expansion can hurt small datasets.",
                    "confidence": 0.61,
                }
            )
        if not preprocessing:
            preprocessing.append(
                {
                    "name": "robust_tabular_baseline",
                    "why": "Standard imputation, encoding, and scaling remain a strong local-first baseline.",
                    "risk": "May not capture special structure such as text or temporal dependence.",
                    "confidence": 0.58,
                }
            )

        if leakage_risks:
            avoid.append(
                {
                    "approach": "trusting_high_scores_without_leakage_review",
                    "reason": "Potential leakage suspects are present in the schema.",
                }
            )

        search_needed = bool(novelty >= 35 or text_like or time_profile["is_time_series"] or high_card or imbalance > 20)
        search_reason = (
            "Search is recommended because the dataset shows nontrivial structure or risk that standard AutoML loops may miss."
            if search_needed
            else "Search is not strictly required for an initial local-first pass."
        )
        search_queries = self._default_search_queries(clues)
        missingness_interpretation = (
            "Missingness may be partially informative and should not be discarded without indicator features."
            if any(value > 10 for value in missing_pct.values())
            else "Missingness appears limited and can be handled with standard imputations."
        )
        confidence = round(min(0.95, 0.52 + (len(models) * 0.05) + (0.08 if not leakage_risks else -0.04)), 4)
        summary = (
            f"The dataset looks like a {task_type.replace('_', ' ')} problem with "
            f"{'time-aware structure' if time_profile['is_time_series'] else 'standard tabular structure'}, "
            f"and the strongest initial bets are {', '.join(model['model_family'] for model in models[:3])}."
        )
        if time_profile["is_time_series"]:
            summary += " Time-series handling should be preferred for preprocessing, validation, and feature construction."
        if clues.get("column_policy", {}).get("id_like_columns"):
            summary += " Sherlock detected possible ID leakage or memorization, so Vixana should drop those columns and retrain safely."
        if clues.get("target_guard", {}).get("target_status") == "suspicious":
            summary += " Drafted-like target behavior looks suspicious, so Vixana should stop before trusting a final model."
        if clues.get("data_quality", {}).get("summary", {}).get("dropped_rows", 0) > 0:
            summary += f" Vixana also detected and should drop {clues['data_quality']['summary']['dropped_rows']} malformed row(s) before profiling or training."

        payload = {
            "data_nature": self._data_nature(clues),
            "task_type": task_type,
            "problem_framing": self._problem_framing(task_type, time_profile["is_time_series"]),
            "target_behavior": {
                "target_type": clues["target_dtype"],
                "distribution_summary": clues["target_preview"],
                "risk_notes": risk_notes,
            },
            "data_pathologies": sorted(set(data_pathologies)),
            "hidden_signals": sorted(set(hidden_signals)),
            "leakage_risks": leakage_risks,
            "missingness_interpretation": missingness_interpretation,
            "time_series_profile": time_profile,
            "preprocessing_hypotheses": preprocessing,
            "feature_engineering_hypotheses": features,
            "model_hypotheses": models,
            "approaches_to_avoid": avoid,
            "search_needed": search_needed,
            "search_reason": search_reason,
            "search_queries": search_queries,
            "novelty_score": novelty,
            "confidence": confidence,
            "sherlock_summary": summary,
            "risk": "possible_id_leakage_or_memorization" if clues.get("column_policy", {}).get("id_like_columns") else "",
            "action": "drop_id_like_columns_and_retrain" if clues.get("column_policy", {}).get("id_like_columns") else "",
            "reason": "ID-like feature dominates SHAP or has high uniqueness" if clues.get("column_policy", {}).get("id_like_columns") else "",
            "validation_fix": "use grouped or time-aware validation if entity/time structure exists" if clues.get("column_policy", {}).get("id_like_columns") else "",
        }
        return payload

    def _extract_json_object(self, raw: str) -> dict[str, Any] | None:
        if not raw:
            return None
        cleaned = re.sub(r"<thinking>.*?</thinking>", "", raw, flags=re.DOTALL).strip()
        cleaned = re.sub(r"<thought>.*?</thought>", "", cleaned, flags=re.DOTALL).strip()
        cleaned = re.sub(r"<think>.*?</think>", "", cleaned, flags=re.DOTALL).strip()
        try:
            return json.loads(cleaned)
        except Exception:
            pass

        for text_to_try in (cleaned, raw):
            start_indices = [i for i, char in enumerate(text_to_try) if char == '{']
            end_indices = [i + 1 for i, char in enumerate(text_to_try) if char == '}']
            candidates = []
            for s in start_indices:
                for e in end_indices:
                    if e > s:
                        candidates.append((s, e))
            candidates.sort(key=lambda x: x[1] - x[0], reverse=True)
            for s, e in candidates:
                try:
                    return json.loads(text_to_try[s:e])
                except Exception:
                    continue
        return None

    def _infer_task_type(self, target: pd.Series, has_time_column: bool) -> str:
        unique_count = target.nunique(dropna=True)
        if has_time_column and is_numeric_dtype(target) and unique_count >= max(10, int(len(target) * 0.1)):
            return "forecasting"
        if is_numeric_dtype(target) and unique_count > max(20, int(len(target) * 0.1)):
            return "regression"
        if unique_count <= 2:
            return "binary_classification"
        if unique_count <= 20:
            return "multiclass_classification"
        return "regression" if is_numeric_dtype(target) else "unknown"

    def _imbalance_ratio(self, target: pd.Series, task_type: str) -> float:
        if "classification" not in task_type:
            return 1.0
        counts = target.astype(str).value_counts(dropna=False)
        if counts.empty:
            return 1.0
        return float(counts.max() / max(int(counts.min()), 1))

    def _detect_time_candidates(self, df: pd.DataFrame) -> list[str]:
        detected: list[str] = []
        for col in df.columns:
            series = df[col]
            if str(series.dtype).startswith("datetime64"):
                detected.append(col)
                continue
            if series.dtype != "object":
                continue
            parsed = pd.to_datetime(series, errors="coerce")
            if parsed.notna().mean() >= 0.8 and parsed.nunique(dropna=True) >= max(10, int(len(series) * 0.2)):
                detected.append(col)
        return detected

    def _detect_text_like_columns(self, df: pd.DataFrame) -> list[str]:
        detected: list[str] = []
        for col in df.columns:
            series = df[col].dropna().astype(str)
            if series.empty:
                continue
            avg_len = float(series.str.len().mean())
            unique_ratio = float(series.nunique() / max(len(series), 1))
            if avg_len > 24 or (avg_len > 12 and unique_ratio > 0.5):
                detected.append(col)
        return detected

    def _detect_leakage_suspects(self, df: pd.DataFrame, target_col: str, task_type: str) -> list[str]:
        suspects: list[str] = []
        target = df[target_col]
        target_name = target_col.lower()
        for col in df.columns:
            if col == target_col:
                continue
            lowered = col.lower()
            if target_name and target_name in lowered:
                suspects.append(f"{col}: column name overlaps target semantics")
                continue
            if any(token in lowered for token in ["target", "label", "outcome", "result", "ground_truth"]):
                suspects.append(f"{col}: column name suggests post-target information")
                continue
            series = df[col]
            if is_numeric_dtype(series) and is_numeric_dtype(target) and series.notna().sum() > 5:
                try:
                    corr = abs(float(series.fillna(0).corr(target.fillna(0))))
                    if corr >= 0.995:
                        suspects.append(f"{col}: near-perfect numeric correlation with target")
                except Exception:
                    pass
            if "classification" in task_type and series.astype(str).equals(target.astype(str)):
                suspects.append(f"{col}: duplicates target values exactly")
        return suspects

    def _numeric_summary(self, df: pd.DataFrame, numeric_cols: list[str], target_col: str) -> dict[str, Any]:
        summary: dict[str, Any] = {"skewed": [], "outlier_heavy": [], "top_target_correlations": []}
        numeric_df = df[numeric_cols].copy() if numeric_cols else pd.DataFrame()
        for col in numeric_cols:
            series = numeric_df[col].dropna()
            if series.empty:
                continue
            if abs(float(series.skew())) > 1.5:
                summary["skewed"].append(col)
            if float(series.kurtosis()) > 8:
                summary["outlier_heavy"].append(col)
        if target_col in df.columns and is_numeric_dtype(df[target_col]) and numeric_cols:
            correlations: list[tuple[str, float]] = []
            for col in numeric_cols:
                if col == target_col:
                    continue
                try:
                    corr = float(df[col].fillna(0).corr(df[target_col].fillna(0)))
                    correlations.append((col, abs(corr)))
                except Exception:
                    continue
            correlations.sort(key=lambda item: item[1], reverse=True)
            summary["top_target_correlations"] = correlations[:5]
        return summary

    def _time_profile(self, df: pd.DataFrame, time_column: str | None) -> dict[str, Any]:
        if not time_column:
            return pydantic_dump(TimeSeriesProfile())
        parsed = pd.to_datetime(df[time_column], errors="coerce")
        if parsed.notna().mean() < 0.8:
            return pydantic_dump(TimeSeriesProfile())
        sorted_values = parsed.dropna().sort_values()
        deltas = sorted_values.diff().dropna()
        frequency = "irregular"
        seasonality = False
        trend = False
        if not deltas.empty:
            median = deltas.median()
            days = median / np.timedelta64(1, "D")
            hours = median / np.timedelta64(1, "h")
            if hours <= 1.5:
                frequency = "hourly"
            elif days <= 1.5:
                frequency = "daily"
            elif days <= 8:
                frequency = "weekly"
            elif days <= 35:
                frequency = "monthly"
            elif days <= 100:
                frequency = "quarterly"
            else:
                frequency = "yearly"
            seasonality = frequency in {"hourly", "daily", "weekly", "monthly"}
        trend = len(sorted_values) > 50
        profile = TimeSeriesProfile(
            is_time_series=True,
            time_column=time_column,
            frequency=frequency,
            trend_expected=trend,
            seasonality_expected=seasonality,
            regime_change_possible=len(sorted_values) > 1000,
            validation_required="chronological" if frequency != "irregular" else "rolling",
        )
        return pydantic_dump(profile)

    def _target_preview(self, target: pd.Series, task_type: str) -> str:
        if "classification" in task_type:
            counts = target.astype(str).value_counts(dropna=False).head(5).to_dict()
            return f"class_counts={counts}"
        desc = target.describe().to_dict() if is_numeric_dtype(target) else {"unique": int(target.nunique(dropna=True))}
        return json.dumps(desc, default=str)

    def _standard_problem_guess(self, task_type: str, time_column: str | None, text_like: list[str]) -> str:
        if time_column:
            return "time_aware_tabular"
        if text_like:
            return "mixed_tabular_text"
        if task_type in {"binary_classification", "multiclass_classification", "regression"}:
            return "standard_tabular"
        return "unusual_or_unknown"

    def _size_bucket(self, n_rows: int) -> str:
        if n_rows < 1000:
            return "small"
        if n_rows < 100_000:
            return "medium"
        return "large"

    def _default_search_queries(self, clues: dict[str, Any]) -> list[str]:
        task = clues["task_type_guess"].replace("_", " ")
        challenges: list[str] = []
        if clues.get("high_cardinality_cols"):
            challenges.append("high cardinality categorical")
        if clues.get("text_like_cols"):
            challenges.append("text columns")
        if float(clues.get("imbalance_ratio", 1.0)) > 5:
            challenges.append("class imbalance")
        if clues.get("time_series_profile", {}).get("is_time_series"):
            challenges.append("time series")
        challenge_text = " ".join(challenges) or "tabular"
        return [
            f"{challenge_text} {task} best models",
            f"{challenge_text} {task} feature engineering",
            f"{challenge_text} {task} local machine learning",
        ]

    def _data_nature(self, clues: dict[str, Any]) -> str:
        parts = ["tabular"]
        if clues.get("time_series_profile", {}).get("is_time_series"):
            parts.append("time-aware")
        if clues.get("text_like_cols"):
            parts.append("mixed-with-text")
        return " ".join(parts) + " dataset"

    def _problem_framing(self, task_type: str, is_time_series: bool) -> str:
        if is_time_series and task_type == "forecasting":
            return "time-aware forecasting with leakage-safe validation"
        if is_time_series:
            return "time-aware supervised learning with chronological validation"
        return task_type.replace("_", " ")
