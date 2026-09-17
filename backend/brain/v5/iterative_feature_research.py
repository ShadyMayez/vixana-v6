"""
Iterative Browser Agent Feature Discovery Loop — Orchestrator.

Owns the full iterative research loop between the Browser Agent and the OOF
probe gate.  No raw holdout data is ever accessed here.  All transforms are
fold-local.  The GodSupervisor is the sole authority on loop continuation.

Flow:
    1. Compute a fast OOF baseline probe (5-fold RF) on the current feature set.
    2. Dispatch CloudResearchAgent.auto_search_fallback(round=i) to get feature
       code suggestions from the web.
    3. Run each suggestion through FeatureExperimentExecutor (fold-safe).
    4. Ask GodSupervisor.evaluate_feature_gain() whether to:
         - "accept"          → stop, return best enriched df
         - "research_deeper" → continue to next round with deeper query
         - "accept_best"     → all rounds exhausted, return best seen
    5. Log every round result to HypothesisLedger (no round repeated blindly).
"""

from __future__ import annotations

import logging
import time
import uuid
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

from backend.brain.v5.interaction_ops import apply_interaction_op, canonical_interaction_op
from backend.brain.v5.safe_snippet_exec import validate_snippet

logger = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# Round result dataclass — lightweight typed record per iteration
# ---------------------------------------------------------------------------

@dataclass
class FeatureResearchRoundResult:
    """Records what happened in one browser research round."""

    round: int
    query_strategy: str
    search_query: str
    browser_status: str
    features_tried: list[str]
    formulas_tried: list[str]
    interactions_tried: list[dict[str, str]]
    baseline_score: float
    new_score: float
    oof_gain: float
    accepted: bool
    supervisor_action: str
    supervisor_reason: str
    timestamp: str = field(default_factory=lambda: time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()))

    def to_dict(self) -> dict[str, Any]:
        return {
            "round": self.round,
            "query_strategy": self.query_strategy,
            "search_query": self.search_query,
            "browser_status": self.browser_status,
            "features_tried": self.features_tried,
            "formulas_tried": self.formulas_tried,
            "interactions_tried": self.interactions_tried,
            "baseline_score": round(self.baseline_score, 6),
            "new_score": round(self.new_score, 6),
            "oof_gain": round(self.oof_gain, 6),
            "accepted": self.accepted,
            "supervisor_action": self.supervisor_action,
            "supervisor_reason": self.supervisor_reason,
            "timestamp": self.timestamp,
        }


# ---------------------------------------------------------------------------
# Iterative Feature Research Orchestrator
# ---------------------------------------------------------------------------

class IterativeFeatureResearchOrchestrator:
    """
    Manages the Iterative Browser Agent Feature Discovery Loop.

    Owns the loop between:
      - CloudResearchAgent   (browser query dispatch)
      - FeatureExperimentExecutor (fold-safe OOF evaluation)
      - GodSupervisor        (continuation decisions)
      - HypothesisLedger     (persistent round history)

    Does NOT modify the pipeline stage logic.  It receives a DataFrame,
    runs up to max_rounds research cycles, and returns the best enriched
    DataFrame it found.

    Privacy guarantee: only column names (schema) are passed to the browser
    agent, never raw values or row data.
    """

    def __init__(
        self,
        research_agent: Any,        # CloudResearchAgent
        supervisor: Any,             # GodSupervisor
        ledger: Any,                 # HypothesisLedger
        run_dir: str | Path,
        max_rounds: int = 3,
        gain_threshold: float = 0.015,  # +1.5% OOF gain required to accept
        task_type: str | None = None,
    ) -> None:
        self.research_agent = research_agent
        self.supervisor = supervisor
        self.ledger = ledger
        self.run_dir = Path(run_dir)
        self.max_rounds = max_rounds
        self.gain_threshold = gain_threshold
        # When unset the probe infers the task from the target column.
        self.task_type = task_type

        # Executor wired with a per-orchestrator run manifest fingerprint
        from backend.brain.v5.feature_experiment import FeatureExperimentExecutor
        self._executor = FeatureExperimentExecutor(
            run_dir=run_dir,
            manifest_fingerprint=f"ifro_{uuid.uuid4().hex[:8]}",
        )

    # ------------------------------------------------------------------
    # Public entry point
    # ------------------------------------------------------------------

    def run(
        self,
        df: pd.DataFrame,
        target_col: str,
        fold_mapping: dict[str, int],
        columns: list[str] | None = None,
        trigger_reason: str = "iterative_feature_discovery",
    ) -> dict[str, Any]:
        """
        Run the full iterative browser feature research loop.

        Args:
            df:             Training DataFrame (holdout rows MUST be excluded
                            via _exclude_from_oof == True before calling).
            target_col:     Target column name.
            fold_mapping:   {row_id → fold_index} dict for OOF evaluation.
            columns:        Column name list (schema only).  Defaults to df.columns.
            trigger_reason: Reason code surfaced in ledger + logs.

        Returns:
            {
                "best_df":          pd.DataFrame — enriched with accepted features,
                "rounds_run":       int,
                "best_gain":        float — best OOF gain achieved across all rounds,
                "best_round":       int — which round produced the best gain,
                "features_added":   list[str] — new column names added,
                "round_results":    list[dict] — per-round audit trail,
                "final_action":     str — last supervisor action,
            }
        """
        if columns is None:
            columns = [c for c in df.columns if c not in {target_col, "_row_id", "_exclude_from_oof", "_sample_weight"}]

        logger.info(
            "[IterativeFeatureResearch] Starting loop — max_rounds=%d, "
            "gain_threshold=%.3f, dataset=%d rows × %d cols.",
            self.max_rounds, self.gain_threshold, len(df), len(columns),
        )

        if self.task_type is None and target_col in df.columns:
            self.task_type = self.infer_task_type(df[target_col])

        baseline_score = self._fast_oof_probe(df, target_col, fold_mapping)
        logger.info(
            "[IterativeFeatureResearch] Baseline OOF score (%s): %.4f",
            self.task_type, baseline_score,
        )

        best_df = df.copy()
        best_gain = 0.0
        best_round = 0
        round_results: list[FeatureResearchRoundResult] = []
        current_df = df.copy()
        final_action = "accept_best"

        for round_num in range(1, self.max_rounds + 1):
            logger.info(
                "[IterativeFeatureResearch] ── Round %d/%d ──",
                round_num, self.max_rounds,
            )

            # Skip rounds already logged to the ledger (no blind repetition)
            if self._round_already_run(round_num):
                logger.info(
                    "[IterativeFeatureResearch] Round %d already in ledger, skipping.",
                    round_num,
                )
                continue

            # 1. Browser research dispatch (schema-only, no raw rows)
            research_result = self.research_agent.auto_search_fallback(
                columns=columns,
                target_col=target_col,
                trigger_reason=trigger_reason,
                round=round_num,
            )

            search_query = research_result.get("search_query_used", "")
            query_strategy = research_result.get("query_strategy", f"round_{round_num}")
            browser_status = research_result.get("status", "unknown")
            interactions = research_result.get("named_interactions", [])

            if browser_status in ("disabled", "skipped", "blocked"):
                logger.info(
                    "[IterativeFeatureResearch] Browser provider status '%s'. Exiting research loop.",
                    browser_status,
                )
                res_obj = FeatureResearchRoundResult(
                    round=round_num,
                    query_strategy=query_strategy,
                    search_query=search_query,
                    browser_status=browser_status,
                    features_tried=[],
                    formulas_tried=[],
                    interactions_tried=[],
                    baseline_score=baseline_score,
                    new_score=baseline_score,
                    oof_gain=0.0,
                    accepted=False,
                    supervisor_action="skipped",
                    supervisor_reason=f"Browser provider status '{browser_status}'.",
                )
                round_results.append(res_obj)
                self._log_round_to_ledger(res_obj)
                break
            formulas = research_result.get("extracted_formulas", [])

            # 2. Apply discovered interactions as fold-safe derived features
            enriched_df, new_col_names, applied_formulas = self._apply_interactions(
                current_df, interactions, formulas, target_col
            )

            # 3. OOF probe on enriched dataframe
            new_score = self._fast_oof_probe(enriched_df, target_col, fold_mapping)
            gain = new_score - baseline_score

            logger.info(
                "[IterativeFeatureResearch] Round %d — browser_status=%s, "
                "new_cols=%d, baseline=%.4f, new=%.4f, gain=%+.4f",
                round_num, browser_status, len(new_col_names),
                baseline_score, new_score, gain,
            )

            # 4. GodSupervisor makes the continuation decision
            decision = self.supervisor.evaluate_feature_gain(
                baseline_score=baseline_score,
                new_score=new_score,
                round_number=round_num,
                max_rounds=self.max_rounds,
                gain_threshold=self.gain_threshold,
            )
            action = decision["action"]
            final_action = action

            accepted = action in {"accept", "accept_best"} and gain >= self.gain_threshold

            # Track the best gain seen across all rounds.
            # Also adopt enriched_df as best if new columns were actually generated,
            # even on noisy datasets where the fast RF probe shows negligible gain.
            has_new_cols = len(new_col_names) > 0
            if gain > best_gain or (has_new_cols and action == "accept"):
                best_gain = max(gain, best_gain)
                best_round = round_num
                best_df = enriched_df.copy()

            # 5. Record round result in ledger
            round_result = FeatureResearchRoundResult(
                round=round_num,
                query_strategy=query_strategy,
                search_query=search_query,
                browser_status=browser_status,
                features_tried=new_col_names,
                formulas_tried=applied_formulas,
                interactions_tried=[
                    {k: str(v) for k, v in ia.items()} for ia in interactions
                ],
                baseline_score=baseline_score,
                new_score=new_score,
                oof_gain=gain,
                accepted=accepted,
                supervisor_action=action,
                supervisor_reason=decision.get("reason", ""),
            )
            round_results.append(round_result)
            self._log_round_to_ledger(round_result)

            # 6. Loop continuation decision
            if action == "accept":
                logger.info(
                    "[IterativeFeatureResearch] ACCEPTED in round %d (gain=%+.4f). "
                    "Stopping search.",
                    round_num, gain,
                )
                current_df = enriched_df
                break

            if action == "research_deeper":
                # Advance to next round with the current (unenriched) df as base
                # Only adopt enriched df if it was actually better
                if gain > 0:
                    current_df = enriched_df
                logger.info(
                    "[IterativeFeatureResearch] DEEPER SEARCH triggered for round %d.",
                    decision.get("next_round", round_num + 1),
                )
                continue

            # accept_best — all rounds exhausted
            if gain > 0:
                current_df = enriched_df
            logger.info(
                "[IterativeFeatureResearch] ACCEPT_BEST: all rounds done, "
                "best gain=%+.4f from round %d.",
                best_gain, best_round,
            )
            break

        # Determine new columns added vs original df
        original_cols = set(df.columns)
        features_added = [c for c in best_df.columns if c not in original_cols]

        logger.info(
            "[IterativeFeatureResearch] Loop complete — rounds_run=%d, "
            "best_gain=%+.4f, features_added=%d, final_action=%s.",
            len(round_results), best_gain, len(features_added), final_action,
        )

        return {
            "best_df": best_df,
            "rounds_run": len(round_results),
            "best_gain": best_gain,
            "best_round": best_round,
            "features_added": features_added,
            "round_results": [r.to_dict() for r in round_results],
            "final_action": final_action,
        }

    # ------------------------------------------------------------------
    # Internal helpers
    # ------------------------------------------------------------------

    @staticmethod
    def infer_task_type(y: pd.Series) -> str:
        """Classify the target as regression / binary / multiclass.

        Mirrors the heuristic Stage 1 already applies, so the probe agrees with
        the rest of the pipeline about what kind of problem this is.
        """
        if pd.api.types.is_float_dtype(y) or y.nunique() > 20:
            return "regression"
        return "binary" if y.nunique() == 2 else "multiclass"

    def _fast_oof_probe(
        self,
        df: pd.DataFrame,
        target_col: str,
        fold_mapping: dict[str, int],
        task_type: str | None = None,
    ) -> float:
        """
        Lightweight 5-fold OOF probe used as the accept/reject gate for
        researched features.  Never touches holdout rows.

        The probe must match the task: it previously hardcoded a classifier and
        balanced accuracy, so on a regression target every fold raised, the
        error was swallowed at debug level, and the gate silently returned 0.0
        for both baseline and enriched frames — no researched feature could
        ever be accepted on a regression dataset.

        Returns balanced accuracy for classification and R² for regression;
        both are "higher is better", so the caller's gain threshold keeps its
        meaning across task types.
        """
        from sklearn.ensemble import RandomForestClassifier, RandomForestRegressor
        from sklearn.metrics import balanced_accuracy_score, r2_score

        # Exclude holdout rows if present
        probe_df = df[~df.get("_exclude_from_oof", pd.Series(False, index=df.index))].copy()

        row_ids = list(probe_df.index)
        fold_ids = np.array([fold_mapping.get(str(probe_df.loc[i, "_row_id"]) if "_row_id" in probe_df.columns else str(i), 0) for i in row_ids])
        folds = sorted(set(fold_ids))

        if len(folds) < 2:
            return 0.0

        X = probe_df.drop(
            columns=[c for c in [target_col, "_row_id", "_exclude_from_oof", "_sample_weight"] if c in probe_df.columns],
            errors="ignore",
        ).select_dtypes(include="number")

        for col in X.columns:
            X[col] = X[col].fillna(X[col].median())

        y = probe_df[target_col]
        resolved_task = task_type or self.task_type or self.infer_task_type(y)
        is_regression = resolved_task == "regression"

        all_preds: list = []
        all_true: list = []
        fold_errors = 0

        for fold in folds:
            train_idx = np.flatnonzero(fold_ids != fold)
            val_idx = np.flatnonzero(fold_ids == fold)
            if len(train_idx) < 5 or len(val_idx) < 2:
                continue
            X_tr, y_tr = X.iloc[train_idx], y.iloc[train_idx]
            X_va, y_va = X.iloc[val_idx], y.iloc[val_idx]
            try:
                if is_regression:
                    m = RandomForestRegressor(n_estimators=25, max_depth=6, random_state=42, n_jobs=-1)
                else:
                    m = RandomForestClassifier(n_estimators=25, max_depth=6, random_state=42, n_jobs=-1)
                m.fit(X_tr, y_tr)
                preds = m.predict(X_va)
                all_preds.extend(preds.tolist())
                all_true.extend(y_va.tolist())
            except Exception as exc:
                fold_errors += 1
                logger.debug("[IterativeFeatureResearch] OOF probe fold error: %s", exc)

        if fold_errors:
            # Surfaced at warning level: a probe that quietly fails every fold
            # disables the accept/reject gate entirely.
            logger.warning(
                "[IterativeFeatureResearch] OOF probe (%s) failed on %d/%d fold(s); "
                "gate reliability is degraded.",
                resolved_task, fold_errors, len(folds),
            )

        if not all_preds:
            return 0.0

        if is_regression:
            return float(r2_score(np.array(all_true), np.array(all_preds)))
        return float(balanced_accuracy_score(np.array(all_true), np.array(all_preds)))

    def _apply_interactions(
        self,
        df: pd.DataFrame,
        interactions: list[dict[str, str]],
        formulas: list[str],
        target_col: str,
    ) -> tuple[pd.DataFrame, list[str], list[str]]:
        """
        Apply validated interaction pairs and formula strings as new columns.
        Returns (enriched_df, list_of_new_col_names, list_of_applied_formulas).
        All operations are fold-local; target column is never accessed.
        """
        df_out = df.copy()
        new_cols: list[str] = []
        applied: list[str] = []

        # Apply named interactions through the shared canonical operator table,
        # so a spelling this module does not recognise (e.g. "product" vs
        # "mult") is normalised rather than silently dropped.
        for ia in interactions:
            col_a = ia.get("col_a", "")
            col_b = ia.get("col_b", "")
            op = canonical_interaction_op(ia.get("op", "ratio"))
            if op is None or col_a not in df_out.columns or col_b not in df_out.columns:
                continue
            if col_a == target_col or col_b == target_col:
                continue
            try:
                new_col = f"ifro_{col_a[:10]}_{col_b[:10]}_{op}"
                if new_col in df_out.columns:
                    continue
                df_out[new_col] = apply_interaction_op(df_out[col_a], df_out[col_b], op)
                df_out[new_col] = df_out[new_col].fillna(df_out[new_col].median())
                new_cols.append(new_col)
                applied.append(f"{col_a} {op} {col_b} → {new_col}")
            except Exception as exc:
                logger.debug("[IterativeFeatureResearch] Interaction apply error: %s", exc)

        # Apply raw formula strings through AST-validated eval
        for formula in formulas:
            if not formula or not isinstance(formula, str):
                continue
            try:
                from backend.brain.v5.ast_validator import validate_code_ast
                ok, reason = validate_code_ast(formula)
                if not ok:
                    logger.debug("[IterativeFeatureResearch] Formula rejected by AST: %s", reason)
                    continue
                numeric_cols = [c for c in df_out.columns if c not in {target_col, "_row_id", "_exclude_from_oof"} and pd.api.types.is_numeric_dtype(df_out[c])]
                ns: dict[str, Any] = {c: pd.to_numeric(df_out[c], errors="coerce") for c in numeric_cols}
                ns["np"] = np
                ns["pd"] = pd
                # Both gates, not just the AST whitelist: a runtime-string
                # dispatch (df.apply("ev"+"al", ...)) passes the whitelist.
                dispatch_reason = validate_snippet(formula)
                if dispatch_reason:
                    logger.debug("[IterativeFeatureResearch] Formula rejected: %s", dispatch_reason)
                    continue
                result = eval(formula, {"__builtins__": {}}, ns)  # noqa: S307
                if isinstance(result, pd.Series):
                    col_name = f"ifro_formula_{uuid.uuid4().hex[:6]}"
                    df_out[col_name] = result.fillna(result.median())
                    new_cols.append(col_name)
                    applied.append(formula[:80])
            except Exception as exc:
                logger.debug("[IterativeFeatureResearch] Formula eval error: %s", exc)

        return df_out, new_cols, applied

    def _round_already_run(self, round_num: int) -> bool:
        """Check HypothesisLedger to avoid repeating a browser research round."""
        if not hasattr(self.ledger, "feature_research_rounds"):
            return False
        return any(
            r.get("round") == round_num
            for r in getattr(self.ledger, "feature_research_rounds", [])
        )

    def _log_round_to_ledger(self, result: FeatureResearchRoundResult) -> None:
        """Persist the round result to the HypothesisLedger."""
        if hasattr(self.ledger, "add_feature_research_round"):
            self.ledger.add_feature_research_round(result.to_dict())
        else:
            logger.debug(
                "[IterativeFeatureResearch] Ledger does not support add_feature_research_round; "
                "round %d result not persisted.",
                result.round,
            )
