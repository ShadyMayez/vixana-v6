from __future__ import annotations

import json
import logging
import os
import re
import time
from typing import Any

import pandas as pd
import requests
from backend.llm import AgentModelRole, SharedOllamaClient, get_default_reasoning_model

logger = logging.getLogger(__name__)

try:
    from opik import track
except ImportError:
    def track(func):
        return func


def extract_json(raw: str) -> dict[str, Any] | None:
    """Safely extracts and parses JSON from LLM output, ignoring hidden reasoning tags."""
    cleaned = re.sub(r"<thought>.*?</thought>", "", raw, flags=re.DOTALL).strip()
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


class BrainCollaborationSwarm:
    def __init__(
        self,
        model_name: str | None = None,
        ollama_url: str = "http://127.0.0.1:11434/api/generate",
        timeout_seconds: float | None = None,
    ) -> None:
        self.model_name = model_name or get_default_reasoning_model()
        self.ollama_url = ollama_url
        self.timeout_seconds = _collaboration_timeout(timeout_seconds)
        self.enable_thinking = _env_bool("VIXANA_BRAIN_COLLABORATION_ENABLE_THINKING", False)
        self.max_tokens = max(128, min(_env_int("VIXANA_BRAIN_COLLABORATION_MAX_TOKENS", 640), 2048))
        self.ollama_client = SharedOllamaClient(ollama_url=ollama_url, timeout=self.timeout_seconds)

    def run_stage_1_peer_review(
        self,
        clues: dict[str, Any],
        sherlock_deduction: dict[str, Any],
        branch_plan: dict[str, Any],
    ) -> dict[str, Any]:
        """Conducts a multi-agent consensus review of Stage 1 deductions and plan."""
        if not self.model_name:
            return {"status": "skipped", "reason": "No model configured"}

        prompt = (
            "You are coordinating a collaborative peer-review meeting for the Vixana AutoML pipeline.\n"
            "Three agents are participating:\n"
            "1. Sherlock (Data Analyst / Stage 1): Has parsed the dataset clues and generated a feature strategy and branch plan.\n"
            "2. Aria (Classical ML / Stage 2): Focuses on model selection, preprocessing, and overfitting risk.\n"
            "3. Newton (Deep Learning / Stage 3): Focuses on neural architectures, ensembling, and complex feature signals.\n\n"
            "Here is the context:\n"
            f"Dataset Clues: {json.dumps(clues, default=str)}\n"
            f"Sherlock Deduction: {json.dumps(sherlock_deduction, default=str)}\n"
            f"Branch Plan: {json.dumps(branch_plan, default=str)}\n\n"
            "Your task is to run a peer-review debate. Aria and Newton should challenge Sherlock's decisions, and "
            "Sherlock should defend them or suggest compromise. You must produce a consensus agreement.\n\n"
            "Return a JSON object matching the following structure:\n"
            "{\n"
            '  "sherlock_opening": "Sherlock\'s explanation of the core strategy.",\n'
            '  "aria_critique": "Aria\'s classical ML concerns or suggestions (e.g. data scaling, target leakage).",\n'
            '  "newton_critique": "Newton\'s deep learning and ensemble feedback.",\n'
            '  "consensus_decision": "The final compromise and agreed direction.",\n'
            '  "adjustments": [\n'
            '     {"type": "prioritize_model|skip_model|prioritize_feature_family", "target": "model_or_feature_name", "reason": "why"}\n'
            "  ],\n"
            '  "low_level_data_notes": ["any notes on columns to watch, transform, or drop"]\n'
            "}\n"
            "Return only valid JSON."
        )

        try:
            logger.info("Swarm: starting Stage 1 Peer Review with %s", self.model_name)
            response = self.ollama_client.generate_text(
                prompt=prompt,
                role=AgentModelRole.DEFAULT_REASONING,
                caller_name="BrainCollaborationSwarm.stage1_peer_review",
                preferred_model=self.model_name,
                temperature=0.2,
                max_tokens=self.max_tokens,
                # Keep one bounded timeout value for the shared client.  A
                # tuple is accepted by requests, but leaks an implementation
                # detail into adapters/tests and makes the configured budget
                # impossible to audit as a scalar.
                request_timeout=self.timeout_seconds,
                expect_json=True,
                thinking_requested=self.enable_thinking,
            )
            raw = response.text.strip()
            elapsed = float(response.metadata.get("elapsed_seconds", 0.0) or 0.0)
            logger.info("Swarm: Stage 1 Peer Review response received in %.1fs", elapsed)

            payload = extract_json(raw)
            if payload:
                payload["status"] = "completed"
                payload["model"] = self.model_name
                payload["elapsed_seconds"] = elapsed
                return payload
            else:
                logger.warning("Swarm: Peer review returned invalid JSON: %s", raw[:300])
                return {"status": "failed", "reason": "Failed to parse JSON response", "raw_response": raw[:200]}

        except Exception as exc:
            logger.error("Swarm: Stage 1 Peer Review failed: %s", exc)
            return {"status": "failed", "reason": str(exc)}

    @track
    def run_stage_2_collaboration(
        self,
        cycle_report: dict[str, Any],
        trained_models: list[dict[str, Any]],
        df: pd.DataFrame,
        target_col: str,
        best_model_info: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        """Runs a modeling consultation debate. Sherlock (Stage 1), Aria (Stage 2), and Newton (Stage 3)

        collaborate to suggest low-level data transformation edits to resolve plateau/stuck signals.
        """
        if not self.model_name:
            return {"status": "skipped", "reason": "No model configured"}

        cols_info = {col: str(df[col].dtype) for col in df.columns[:25]}
        missing_info = df.isnull().sum().to_dict()
        numeric_cols = list(df.select_dtypes(include=["number"]).columns)
        if len(numeric_cols) > 0 and target_col in df.columns:
            try:
                subset_cols = numeric_cols[:15]
                if target_col in numeric_cols and target_col not in subset_cols:
                    subset_cols.append(target_col)
                if df[target_col].dtype.kind in "bifc":
                    corr = df[subset_cols].corr()[target_col].abs().to_dict()
                else:
                    temp_df = df[subset_cols].copy()
                    temp_df[target_col] = df[target_col].astype("category").cat.codes
                    corr = temp_df.corr()[target_col].abs().to_dict()
                corr_info = {k: round(v, 4) for k, v in corr.items() if not pd.isna(v)}
            except Exception:
                pass

        prompt_context = (
            f"Target Column: {target_col}\n"
            f"Cycle Info: {json.dumps(cycle_report, default=str)}\n"
            f"Trained Models & Scores: {json.dumps([{ 'model': m.get('model_name'), 'score': m.get('score'), 'source': m.get('source') } for m in trained_models], default=str)}\n"
            f"Data Columns & Dtypes: {json.dumps(cols_info, default=str)}\n"
            f"Missing Values Count: {json.dumps(missing_info, default=str)}\n"
            f"Correlation with Target: {json.dumps(corr_info, default=str)}\n"
        )
        if best_model_info:
            prompt_context += f"Best Model Details (Confusion Matrix, Feature Importances, and/or Validation Performance): {json.dumps(best_model_info, default=str)}\n"

        prompt = (
            "You are running a mid-cycle modeling collaboration meeting for the Vixana AutoML pipeline.\n"
            "The classical modeling stage (Stage 2) has plateaued or hit stuck signals before meeting target.\n"
            "Three agents are in the meeting:\n"
            "- Sherlock (Data Analyst / Stage 1): Suggests low-level data cleaning/transforms.\n"
            "- Aria (Modeling / Stage 2): Explains why models are underperforming (e.g. high bias, overfitting).\n"
            "- Newton (Deep Learning / Stage 3): Offers ideas for ensembling or neural paths.\n\n"
            "Here is the context:\n"
            f"{prompt_context}\n"
            "The agents must agree on one or more low-level data edits or model parameter recommendations.\n"
            "Low-level data edits can be one of:\n"
            "1. drop_column: Drop a feature (e.g. redundant, high correlation, target leakage suspect).\n"
            "2. scale_column: Scale a skewed numeric feature (e.g. log1p, standard, minmax).\n"
            "3. encode_column: Specific category encoding adjustment (e.g. one-hot, target).\n"
            "4. fill_missing: Custom imputation for a feature.\n\n"
            "Return a JSON object with this exact structure:\n"
            "{\n"
            '  "aria_diagnosis": "Why the current models are stuck.",\n'
            '  "sherlock_recommendation": "Sherlock\'s proposed data edit.",\n'
            '  "newton_opinion": "Newton\'s perspective on the proposed edit.",\n'
            '  "low_level_data_edits": [\n'
            '     {"action": "drop_column|scale_column|encode_column|fill_missing", "column": "column_name", "parameter": "optional_param_value", "reason": "why"}\n'
            "  ],\n"
            '  "model_hyperparameter_adjustments": [\n'
            '     {"model": "LightGBM|XGBoost|CatBoost", "parameter": "max_depth|learning_rate", "value": 0.05, "reason": "why"}\n'
            "  ]\n"
            "}\n"
            "Return only valid JSON."
        )

        try:
            logger.info("Swarm: starting Stage 2 Collaboration with %s", self.model_name)
            response = self.ollama_client.generate_text(
                prompt=prompt,
                role=AgentModelRole.DEFAULT_REASONING,
                caller_name="BrainCollaborationSwarm.stage2_collaboration",
                preferred_model=self.model_name,
                temperature=0.2,
                max_tokens=self.max_tokens,
                request_timeout=self.timeout_seconds,
                expect_json=True,
                thinking_requested=self.enable_thinking,
            )
            raw = response.text.strip()
            elapsed = float(response.metadata.get("elapsed_seconds", 0.0) or 0.0)
            logger.info("Swarm: Stage 2 Collaboration response received in %.1fs", elapsed)

            payload = extract_json(raw)
            if payload:
                payload["status"] = "completed"
                payload["model"] = self.model_name
                payload["elapsed_seconds"] = elapsed
                return payload
            else:
                logger.warning("Swarm: Stage 2 Collaboration returned invalid JSON: %s", raw[:300])
                return {"status": "failed", "reason": "Failed to parse JSON response", "raw_response": raw[:200]}

        except Exception as exc:
            logger.error("Swarm: Stage 2 Collaboration failed: %s", exc)
            return {"status": "failed", "reason": str(exc)}


def _env_bool(name: str, default: bool) -> bool:
    raw = os.getenv(name)
    if raw is None:
        return default
    return raw.strip().lower() not in {"0", "false", "no", "off"}


def _env_int(name: str, default: int) -> int:
    raw = os.getenv(name)
    if raw is None:
        return default
    try:
        return int(raw)
    except ValueError:
        return default


def _collaboration_timeout(explicit_timeout: float | None = None) -> float:
    if explicit_timeout is not None:
        return max(0.1, float(explicit_timeout))
    raw = os.getenv("VIXANA_BRAIN_COLLABORATION_TIMEOUT_SECONDS")
    if raw:
        try:
            return max(0.1, float(raw))
        except ValueError:
            logger.warning("Invalid VIXANA_BRAIN_COLLABORATION_TIMEOUT_SECONDS=%r; using default.", raw)
    return 25.0


def apply_low_level_data_edits(
    df: pd.DataFrame,
    edits: list[dict[str, Any]],
    target_col: str,
) -> tuple[pd.DataFrame, list[str]]:
    """Applies suggested low-level data edits from the collaboration swarm."""
    modified_df = df.copy()
    applied_logs: list[str] = []

    for edit in edits:
        action = edit.get("action")
        column = edit.get("column")
        reason = edit.get("reason", "")

        if not column or column not in modified_df.columns:
            logger.warning("Collaboration Swarm: skipped edit for missing column '%s'", column)
            continue

        if column == target_col:
            logger.warning("Collaboration Swarm: safety block! Attempted to edit target column '%s'", column)
            continue

        try:
            if action == "drop_column":
                modified_df.drop(columns=[column], inplace=True)
                log_msg = f"Dropped column '{column}' based on Swarm recommendation: {reason}"
                logger.info(log_msg)
                applied_logs.append(log_msg)

            elif action == "scale_column":
                import numpy as np
                param = edit.get("parameter", "log1p")
                if param == "log1p":
                    if pd.api.types.is_numeric_dtype(modified_df[column]):
                        min_val = modified_df[column].min()
                        if min_val >= 0:
                            modified_df[column] = np.log1p(modified_df[column])
                            log_msg = f"Applied log1p scaling to '{column}': {reason}"
                        else:
                            modified_df[column] = np.log1p(modified_df[column] - min_val)
                            log_msg = f"Applied shifted log1p scaling to negative-valued '{column}' (shifted by {abs(min_val):.4f}): {reason}"
                        logger.info(log_msg)
                        applied_logs.append(log_msg)
                elif param == "standard":
                    if pd.api.types.is_numeric_dtype(modified_df[column]):
                        mean = modified_df[column].mean()
                        std = modified_df[column].std()
                        if std > 0:
                            modified_df[column] = (modified_df[column] - mean) / std
                            log_msg = f"Applied standard scaling to '{column}': {reason}"
                            logger.info(log_msg)
                            applied_logs.append(log_msg)

            elif action == "fill_missing":
                param = edit.get("parameter", "median")
                if param == "median":
                    val = modified_df[column].median()
                elif param == "mean":
                    val = modified_df[column].mean()
                elif param == "mode":
                    val = modified_df[column].mode().iloc[0] if not modified_df[column].mode().empty else 0
                else:
                    val = 0
                modified_df[column] = modified_df[column].fillna(val)
                log_msg = f"Filled missing values in '{column}' with {param} ({val}): {reason}"
                logger.info(log_msg)
                applied_logs.append(log_msg)

        except Exception as exc:
            logger.error("Failed to apply low-level edit '%s' on column '%s': %s", action, column, exc)

    return modified_df, applied_logs
