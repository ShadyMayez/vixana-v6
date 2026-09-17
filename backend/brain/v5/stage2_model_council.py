"""
Stage 2 — Model Deliberation Council
======================================
Receives H1 from Stage 1. All 5 agents read it and share thoughts.
After the bounded development campaign completes:
  - Writes H2 (failure analysis + new data instructions) → sends to Stage 1
  - Stage 1 reprocesses data with H2 and returns
Loop progression is determined by observed OOF evidence and the committed
development budget.
"""

from __future__ import annotations

import json
import inspect
import logging
import math
import time
from dataclasses import replace
from typing import Any

import numpy as np
import pandas as pd
from sklearn.model_selection import StratifiedKFold, cross_val_score, cross_val_predict, KFold

from backend.brain.v4.ollama_brain import OllamaBrain
from backend.brain.v5.base_agent import BaseStageAgent
from backend.brain.v5.god_supervisor import GodSupervisor
from backend.brain.v5.hpo_spaces import HPO_SPACES, WARM_STARTS
from backend.accuracy.experiment_ledger import ExperimentLedger, specification_hash
from backend.hypothesis.hypothesis import DataHypothesis
from backend.hypothesis.hypothesis_ledger import HypothesisLedger, DataSummary
from backend.agents.custom_tabular_nn import get_deployable_size, is_target_met_with_confidence
from backend.brain.v5.stage2_hpo import (
    AgentGuidedHPOExecutor,
    HPOExecutionConfig,
    MetricPolicy,
    HPOPlan,
    canonical_fingerprint,
)

logger = logging.getLogger(__name__)


def _pipeline_resamples(pipe: Any) -> bool:
    """True when any pipeline step rebalances the data (imblearn `fit_resample`)."""
    steps = getattr(pipe, "steps", None) or []
    return any(hasattr(step, "fit_resample") for _, step in steps)


def _estimator_weight_fit_params(
    pipe: Any,
    estimator: Any,
    sample_weight: Any,
    *,
    context: str,
) -> dict[str, Any]:
    """Build the estimator's `sample_weight` fit-params, dropping them when the pipeline resamples.

    ⛔ EXPERIMENTAL-DESIGN DECISION, not a bug fix (T-073, owner-ruled 2026-08-27).

    An imblearn pipeline resamples `X` and `y` between steps, but a fit-param routed to the
    estimator passes through untouched.  That surfaced as
    `CatBoostError: Length of weight=1780 and length of data=2308 are different` -- 1,780 being
    the search partition and 2,308 that partition after oversampling to parity.

    **Correcting the LENGTH would have been the wrong fix.**  Oversampling to parity already
    rebalances the classes; per-row weights on top correct a second time.  Resampling the weights
    alongside X/y would have made the lengths agree and produced a silently DOUBLE-CORRECTED
    model -- plausible numbers, no error anywhere.  The crash was the only thing preventing a
    wrong result.  The study's governed metric is balanced accuracy, which assumes one correction.

    So when a resampler is present the weights are dropped, **explicitly and audibly**: a weight
    argument that quietly vanishes is the same invisibility class as the defects this came from.
    """
    if sample_weight is None:
        return {}
    try:
        accepts_weight = "sample_weight" in inspect.signature(estimator.fit).parameters
    except (TypeError, ValueError):
        accepts_weight = False
    if not accepts_weight:
        return {}
    if _pipeline_resamples(pipe):
        logger.info(
            "[Stage2 %s] Resampler present: dropping per-row sample_weight (%d rows). "
            "Oversampling already rebalances the classes; passing weights as well would "
            "correct for imbalance twice.",
            context, len(sample_weight),
        )
        return {}
    return {
        "estimator__sample_weight": np.asarray(sample_weight.to_numpy(), dtype=np.float64)
    }


def _assert_no_double_correction(pipe: Any, fit_params: dict[str, Any], *, context: str) -> None:
    """Make the double correction UNAVAILABLE rather than merely discouraged.

    Resampler present => no estimator weights.  Both present => raise.  Guards every future
    call site, including ones that do not go through `_estimator_weight_fit_params`.
    """
    if "estimator__sample_weight" in fit_params and _pipeline_resamples(pipe):
        raise ValueError(
            f"[Stage2 {context}] Refusing to fit: a resampling pipeline received per-row "
            "sample_weight. Oversampling and per-row weights each correct for class imbalance, "
            "so applying both double-corrects. Drop the weights or drop the resampler (T-073)."
        )


# Development completion is a budget/evidence policy.  It deliberately has no
# score threshold: a score is observed OOF evidence, never acceptance authority.
_DEVELOPMENT_OOF_POLICY = {
    "minimum_trials": 4,
    "maximum_trials": 12,
    "patience": 4,
    "minimum_improvement": 0.001,
}

# P9-f fidelity ladder (docs/aip/P9F_FIDELITY_LADDER_PRECOMMITMENT.md).  Deliberately not
# read from `TIER_SCHEDULE` -- that schedule's `folds` field is identical (5) across
# screening/survivors/finalists and describes a not-yet-built repeated-CV design.  The
# ladder's only fidelity dimension is fold count at the screening rung; survivors and
# finalists both run at the study's real `n_folds`.
LADDER_SCREENING_FOLDS = 3
LADDER_ETA = 3


class _CandidateLoopEarlyExit(Exception):
    """Carries a `run()`-shaped early-exit payload out of the candidate loop.

    `run()`'s pre-refactor loop body returned directly from inside the `for model_name in
    models_to_try` loop on `DEVELOPMENT_OOF_EVIDENCE` / `NEAR_CEILING`.  Extracting that
    loop into `_run_candidates_flat`/`_run_candidates_with_ladder` (each contracted to
    return `tuple[list[dict], dict | None]`) needs a way to preserve those returns
    byte-identically without changing the tuple contract for the normal path.
    """

    def __init__(self, payload: dict[str, Any]) -> None:
        super().__init__(payload.get("status", "early_exit"))
        self.payload = payload


class PrecomputedFoldSplitter:
    """
    Custom scikit-learn cross-validation splitter that uses precomputed
    fold assignments mapped by _row_id.
    """

    def __init__(self, fold_assignments: dict[str, int], row_ids: pd.Series, n_splits: int) -> None:
        self.fold_assignments = fold_assignments
        self.row_ids = row_ids.values
        self.n_splits = n_splits

    def get_n_splits(self, X: Any = None, y: Any = None, groups: Any = None) -> int:
        return self.n_splits

    def split(self, X: Any, y: Any = None, groups: Any = None) -> Any:
        for fold in range(self.n_splits):
            train_indices = []
            val_indices = []
            for i, r_id in enumerate(self.row_ids):
                f_idx = self.fold_assignments.get(r_id, 0)
                if f_idx == fold:
                    val_indices.append(i)
                else:
                    train_indices.append(i)
            yield np.array(train_indices, dtype=int), np.array(val_indices, dtype=int)

try:
    import optuna

    optuna.logging.set_verbosity(optuna.logging.WARNING)
    OPTUNA_AVAILABLE = True
except ImportError:
    OPTUNA_AVAILABLE = False


# ═══════════════════════════════════════════════════════════════════
# STAGE 2 AGENTS
# ═══════════════════════════════════════════════════════════════════


class StrategistAgent(BaseStageAgent):
    """Plans which model families to try and in what order."""

    def __init__(self, brain: OllamaBrain) -> None:
        super().__init__(brain, agent_name="S2Strategist")

    def plan(
        self,
        briefing: str,
        hypothesis: DataHypothesis,
        target_facts: dict[str, Any] | None = None,
        memory_context: str = "",
    ) -> dict[str, Any]:
        task_type = "unknown"
        n_rows = 0
        n_cols = 0
        if target_facts and isinstance(target_facts, dict):
            task_type = target_facts.get("task_type", "unknown")
            n_rows = target_facts.get("n_rows", 0)
            n_cols = target_facts.get("n_cols", 0)
        elif hypothesis and hypothesis.data_summary:
            task_type = hypothesis.data_summary.get("task_type", "unknown")
            n_rows = hypothesis.data_summary.get("n_rows", 0)
            n_cols = hypothesis.data_summary.get("n_cols", 0)

        max_classes = 10
        try:
            from backend.agents.custom_tabular_nn import get_tabpfn_max_classes
            max_classes = get_tabpfn_max_classes()
        except Exception:
            pass

        full_briefing = (
            f"{briefing}\n"
            f"Task type: {task_type}\n"
            f"Dataset dimensions: {n_rows} rows × {n_cols} columns\n"
            f"Ensembling threshold: n ≥ 250 rows\n"
            f"TabPFN feasibility hint: classification task only (max {max_classes} classes), "
            f"n_rows ≤ 10,000, n_features ≤ 500 (current: {n_rows} rows × {n_cols} features)"
        )
        if memory_context:
            full_briefing += f"\n\n[STAGE 2 CROSS-RUN MEMORY CONTEXT]\n{memory_context}"

        res = self.speak_structured(
            briefing=full_briefing,
            my_role=(
                "Model strategist. You read the Stage 1 dataset profile and hypothesis and "
                "decide which model families to try, in what order, and with what HPO priority. "
                "Supported model family names: 'LightGBM', 'XGBoost', 'CatBoost', 'RandomForest', "
                "'ExtraTrees', 'TabPFN', 'CustomTabularNN'. "
                f"Note: TabPFN is recommended for small classification tasks (n_rows ≤ 10,000, n_features ≤ 500, max classes ≤ {max_classes}). "
                "If you propose TabPFN for an ineligible dataset, the pipeline execution engine will automatically apply a deterministic fallback. "
                "Avoid families that already failed in previous iterations. Browser research is opt-in: only request it when a "
                "specific HPO/model decision is blocked by external knowledge; never use holdout evidence."
            ),
            question=(
                "Which model families should we try? In what order? "
                "What HPO priorities? Should we enable ensembling (requires n ≥ 250)? "
                "Should we prioritize efficiency (fast training order: LightGBM -> ExtraTrees -> RandomForest -> XGBoost)? "
                "What families to avoid? Set research_decision.action to continue_local unless you can provide a bounded "
                "research_needed request with reason_code, question, decision_to_change, evidence_refs, and blocking."
            ),
            response_schema={
                "analysis": "str",
                "model_families": "list[str]",
                "avoid_families": "list[str]",
                "hpo_priority": "dict",
                "ensemble": "bool",
                "prioritize_efficiency": "bool",
                "confidence": "float",
                "research_decision": "dict",
            },
        )
        if not isinstance(res, dict):
            res = {}
        if not isinstance(res.get("model_families"), list) or not res.get("model_families"):
            res["model_families"] = ["LightGBM", "XGBoost", "CatBoost", "RandomForest"]
        if not isinstance(res.get("avoid_families"), list):
            res["avoid_families"] = []
        if not isinstance(res.get("hpo_priority"), dict):
            res["hpo_priority"] = {}
        if not isinstance(res.get("ensemble"), bool):
            res["ensemble"] = True
        if not isinstance(res.get("prioritize_efficiency"), bool):
            res["prioritize_efficiency"] = False
        if not isinstance(res.get("analysis"), str):
            res["analysis"] = ""
        if not isinstance(res.get("confidence"), (int, float)):
            res["confidence"] = 1.0
        if not isinstance(res.get("research_decision"), dict):
            res["research_decision"] = {"action": "continue_local"}
        return res


class AnalystAgent(BaseStageAgent):
    """Assesses risk and writes failure analysis."""

    def __init__(self, brain: OllamaBrain) -> None:
        super().__init__(brain, agent_name="S2Analyst")

    def assess_risk(self, briefing: str, memory_context: str = "") -> dict[str, Any]:
        full_briefing = briefing
        if memory_context:
            full_briefing += f"\n\n[STAGE 2 CROSS-RUN MEMORY CONTEXT]\n{memory_context}"

        res = self.speak_structured(
            briefing=full_briefing,
            my_role=(
                "Risk analyst. You assess potential model training risks: overfitting, "
                "data leakage in features, severe class imbalance, or insufficient data size."
            ),
            question=(
                "What are the main risks for model training with this data? "
                "Rate overall risk severity ('low', 'medium', 'high') and summarize what to watch for."
            ),
            response_schema={
                "risks": "list[str]",
                "severity": "str",
                "analysis": "str",
            },
        )
        if not isinstance(res, dict):
            res = {}
        if not isinstance(res.get("risks"), list):
            res["risks"] = []
        if not isinstance(res.get("severity"), str):
            res["severity"] = "medium"
        if not isinstance(res.get("analysis"), str):
            res["analysis"] = ""
        return res

    def write_failure_analysis(
        self,
        best_result: dict[str, Any],
        all_results: list[dict[str, Any]],
        prev_hypothesis: DataHypothesis,
        error_summary: str = "",
        target_metric: float = 0.0,
    ) -> dict[str, Any]:
        formatted_scores = []
        for r in all_results:
            v = r.get("val_score")
            v_str = f"{v:.4f}" if (v is not None and isinstance(v, (int, float))) else "N/A"
            formatted_scores.append(f"{r.get('model', '?')}={v_str}")
        scores_str = ", ".join(formatted_scores)

        raw_best_val = best_result.get("val_score")
        best_val_score = float(raw_best_val) if (raw_best_val is not None and isinstance(raw_best_val, (int, float))) else 0.0
        target_gap = round(abs(target_metric - best_val_score), 4) if target_metric > 0 else 0.0

        briefing = (
            f"FAILURE ANALYSIS CONTEXT:\n"
            f"Target metric: {target_metric:.4f}\n"
            f"Best validation score achieved: {best_val_score:.4f}\n"
            f"Target gap (remaining distance): {target_gap:.4f}\n"
            f"Best model result: {best_result.get('model', '?')} (score: {best_val_score:.4f})\n"
            f"All model scores: {scores_str}\n"
            f"Previous hypothesis: {prev_hypothesis.summarise()}\n"
        )
        if error_summary:
            briefing += (
                f"\nInterpretable failure rules (extracted from decision tree error analyzer):\n"
                f"{error_summary}\n"
            )

        res = self.speak_structured(
            briefing=briefing,
            my_role=(
                "Failure analyst. You explain WHY the models failed to hit the target score. "
                "If interpretable failure rules are provided above, your suspected_cause MUST directly "
                "cite which rule(s) or feature conditions support your diagnosis. "
                "Return structured data and model fixes with an 'action' string and 'params' dict."
            ),
            question=(
                "Why did we fail? What is the suspected cause? "
                "What structured data fix should Stage 1 apply? What model direction should Stage 2 take?"
            ),
            response_schema={
                "summary": "str",
                "suspected_cause": "str",
                "target_gap": "float",
                "recommended_data_fix": "dict",
                "recommended_model_direction": "dict",
            },
        )
        if not isinstance(res, dict):
            res = {}
        if not isinstance(res.get("summary"), str):
            res["summary"] = f"Failed to hit target {target_metric:.4f} (best score: {best_val_score:.4f}, gap: {target_gap:.4f})"
        if not isinstance(res.get("suspected_cause"), str):
            res["suspected_cause"] = "Model performance plateaued short of target threshold."
        res["target_gap"] = target_gap
        if not isinstance(res.get("recommended_data_fix"), dict) or "action" not in res.get("recommended_data_fix", {}):
            res["recommended_data_fix"] = {
                "action": "feature_engineering",
                "params": {"suggested_direction": res.get("summary", "")},
            }
        if not isinstance(res.get("recommended_model_direction"), dict) or "action" not in res.get("recommended_model_direction", {}):
            res["recommended_model_direction"] = {
                "action": "broaden_hpo",
                "params": {},
            }
        return res


class DebateAgent(BaseStageAgent):
    """Deliberates between competing strategies."""

    def __init__(self, brain: OllamaBrain) -> None:
        super().__init__(brain, agent_name="S2Debater")

    def deliberate(
        self,
        strategist_plan: dict[str, Any],
        analyst_view: dict[str, Any] | str,
        memory_context: str = "",
    ) -> dict[str, Any]:
        if isinstance(analyst_view, dict):
            severity = analyst_view.get("severity", "medium")
            risks = analyst_view.get("risks", [])
            analysis = analyst_view.get("analysis", "")
            risks_str = ", ".join(risks) if risks else "None identified"
            formatted_analyst = (
                f"Risk Severity: {severity}\n"
                f"Identified Risks: {risks_str}\n"
                f"Risk Analysis: {analysis}"
            )
        else:
            formatted_analyst = str(analyst_view)

        briefing_text = (
            f"Strategist plan: {strategist_plan}\n"
            f"Analyst assessment:\n{formatted_analyst}"
        )
        if memory_context:
            briefing_text += f"\n\n[STAGE 2 CROSS-RUN MEMORY CONTEXT]\n{memory_context}"

        result = self.speak_structured(
            briefing=briefing_text,
            my_role=(
                "Debate moderator. You compare the strategist's plan with "
                "the analyst's risk assessment. Resolve any conflicts between "
                "model choices and risk severity, decide on ensembling and efficiency priorities. External research is advisory "
                "and may be requested only for a concrete unresolved decision with local evidence."
            ),
            question=(
                "Given the strategist's plan and analyst's risks, what is "
                "the final training plan? Which model families, in what order? "
                "What conflicts were identified and how were they resolved? Set research_decision.action to research_needed only "
                "with reason_code, question, decision_to_change, evidence_refs, and blocking; otherwise continue_local."
            ),
            response_schema={
                "model_families": "list[str]",
                "avoid_families": "list[str]",
                "prioritize_efficiency": "bool",
                "ensemble": "bool",
                "conflicts_identified": "list[dict]",
                "reason": "str",
                "research_decision": "dict",
            },
        )
        if not isinstance(result, dict):
            result = {}

        # Ensure defaults & pass-through strategist values if omitted
        if not isinstance(result.get("model_families"), list) or not result.get("model_families"):
            result["model_families"] = strategist_plan.get(
                "model_families", ["XGBoost", "LightGBM", "CatBoost", "RandomForest"]
            )
        if not isinstance(result.get("avoid_families"), list):
            result["avoid_families"] = strategist_plan.get("avoid_families", [])
        if not isinstance(result.get("prioritize_efficiency"), bool):
            result["prioritize_efficiency"] = bool(strategist_plan.get("prioritize_efficiency", False))
        if not isinstance(result.get("ensemble"), bool):
            result["ensemble"] = bool(strategist_plan.get("ensemble", True))
        if not isinstance(result.get("conflicts_identified"), list):
            result["conflicts_identified"] = []
        if not isinstance(result.get("reason"), str):
            result["reason"] = "Synthesized strategist recommendations and risk analysis."
        if not isinstance(result.get("research_decision"), dict):
            result["research_decision"] = strategist_plan.get("research_decision", {"action": "continue_local"})
        return result


class EscalationAgent(BaseStageAgent):
    """Proposes new data processing directions when models fail."""

    def __init__(self, brain: OllamaBrain) -> None:
        super().__init__(brain, agent_name="S2Escalation")

    def propose_data_fix(
        self,
        failure_analysis: dict[str, Any],
        prev_hypothesis: DataHypothesis,
        target_facts: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        recommended_fix = failure_analysis.get("recommended_data_fix", {}) if isinstance(failure_analysis, dict) else {}
        suspected_cause = failure_analysis.get("suspected_cause", "Performance plateaued short of target.") if isinstance(failure_analysis, dict) else "Performance plateaued short of target."
        rec_action = recommended_fix.get("action", "none") if isinstance(recommended_fix, dict) else "none"
        rec_params = recommended_fix.get("params", {}) if isinstance(recommended_fix, dict) else {}

        n_cols = 0
        if target_facts and isinstance(target_facts, dict):
            n_cols = target_facts.get("n_cols", 0)
        elif prev_hypothesis and prev_hypothesis.data_summary:
            n_cols = prev_hypothesis.data_summary.get("n_cols", 0)

        pca_min = max(5, int(0.3 * n_cols)) if n_cols > 0 else 5
        pca_hint = f"at least {pca_min} (dynamic 30% of {n_cols} features)" if n_cols > 0 else "at least max(5, 30% of feature count)"

        diag_cat = failure_analysis.get("diagnostic_category", "UNKNOWN") if isinstance(failure_analysis, dict) else "UNKNOWN"
        diag_ev = failure_analysis.get("diagnostic_evidence", {}) if isinstance(failure_analysis, dict) else {}

        briefing = (
            f"DETERMINISTIC DIAGNOSIS: {diag_cat} (Evidence: {diag_ev})\n"
            f"FAILURE ANALYSIS:\n"
            f"- Suspected Cause: {suspected_cause}\n"
            f"- Recommended Data Fix Action: {rec_action}\n"
            f"- Recommended Data Fix Parameters: {rec_params}\n"
            f"- Summary: {failure_analysis.get('summary', '') if isinstance(failure_analysis, dict) else ''}\n\n"
            f"PREVIOUS HYPOTHESIS: {prev_hypothesis.summarise()}"
        )

        res = self.speak_structured(
            briefing=briefing,
            my_role=(
                "Escalation specialist. Based on the failure analysis, you propose NEW "
                "data processing instructions for Stage 1. These must be DIFFERENT from what was already tried. "
                f"Note: If proposing SMOTE/ADASYN balancing alongside PCA active, pca_components must be either 0 (disabled) or {pca_hint}. "
                "The Stage 1 lead auditor will enforce cross-agent conflict rules."
            ),
            question=(
                "What new data processing should Stage 1 apply? "
                "Be specific: balancing, scaling, encoding, polynomial, pca_components."
            ),
            response_schema={
                "balancing": "str",
                "scaling": "str",
                "encoding": "str",
                "polynomial": "bool",
                "pca_components": "int",
                "reason": "str",
            },
        )
        if not isinstance(res, dict):
            res = {}
        if not isinstance(res.get("balancing"), str):
            res["balancing"] = "none"
        if not isinstance(res.get("scaling"), str):
            res["scaling"] = "none"
        if not isinstance(res.get("encoding"), str):
            res["encoding"] = "none"
        if not isinstance(res.get("polynomial"), bool):
            res["polynomial"] = False
        if not isinstance(res.get("pca_components"), int):
            res["pca_components"] = 0
        if not isinstance(res.get("reason"), str):
            res["reason"] = ""
        return res


class S2MemoryAgent(BaseStageAgent):
    """Reads the hypothesis ledger for Stage 2 context and historical cohorts."""

    def __init__(self, brain: OllamaBrain, ledger: HypothesisLedger) -> None:
        super().__init__(brain, agent_name="S2Memory")
        self.ledger = ledger

    def recall(
        self,
        briefing: str,
        target_facts: dict[str, Any] | None = None,
        hypothesis: DataHypothesis | None = None,
        historical_runs: list[dict[str, Any]] | None = None,
    ) -> str:
        # Determine dataset summary / target facts for fingerprinting
        facts = target_facts or (hypothesis.data_summary if hypothesis else {})
        current_fp = DataSummary.fingerprint(facts)

        # === SECTION A: [CURRENT RUN RECALL] ===
        failures = self.ledger.all_failures()
        if not failures:
            current_run_section = "[CURRENT RUN RECALL]\nNo previous failures. First training pass."
        else:
            latest_hypo = self.ledger.latest()
            latest_analysis = ""
            if latest_hypo and latest_hypo.failure_analysis:
                latest_analysis = (
                    f"\nLATEST ITERATION DETAILED DIAGNOSTICS & FAILURE ANALYSIS:\n"
                    f"{json.dumps(latest_hypo.failure_analysis, indent=2)}\n"
                )

            attempts_summary = "\n".join(
                f"  iter={f.get('iteration')}, {f.get('model')}="
                f"{f.get('score', 0):.4f}, mode={f.get('failure_mode')}"
                for f in failures[:20]
            )
            current_run_section = (
                f"[CURRENT RUN RECALL]\n"
                f"{latest_analysis}"
                f"PREVIOUS FAILURES ({len(failures)}):\n"
                f"{attempts_summary}"
            )

        # === SECTION B: [HISTORICAL COHORT COUNTERFACTUALS] ===
        similar_runs = self.ledger.query_similar_runs(
            current_fp, threshold=0.8, history=historical_runs
        )

        if not similar_runs:
            historical_section = "[HISTORICAL COHORT COUNTERFACTUALS]\nNo similar historical runs found."
        else:
            # Sort by similarity score descending and cap at top 3 (Token budget protection)
            sorted_matches = sorted(
                similar_runs, key=lambda r: r.get("similarity_score", 0.0), reverse=True
            )[:3]

            counterfactual_lines = []
            for run in sorted_matches:
                score = float(run.get("similarity_score", 0.8))

                # Extract best model name
                best_model = (
                    run.get("best_model")
                    or run.get("best", {}).get("model")
                    or run.get("model")
                    or "UnknownModel"
                )

                # Extract outcome / failure mode
                outcome = (
                    run.get("failure_mode")
                    or run.get("outcome")
                    or run.get("failure_analysis", {}).get("reason")
                    or "below_target"
                )

                # Extract directive / recommended fix
                directive = (
                    run.get("directive")
                    or run.get("counterfactual")
                    or run.get("failure_analysis", {}).get("recommended_model_direction", {}).get("action")
                    or run.get("failure_analysis", {}).get("recommended_data_fix", {}).get("action")
                    or "Avoid repeating failed model parameters and prioritize feature diversity."
                )
                if isinstance(directive, dict):
                    directive = json.dumps(directive)

                counterfactual_lines.append(
                    f"- Match Score: {score:.2f} | Past Best: {best_model} | Outcome: {outcome} | Directive: {directive}"
                )

            historical_section = (
                f"[HISTORICAL COHORT COUNTERFACTUALS]\n" + "\n".join(counterfactual_lines)
            )

        full_context = f"{current_run_section}\n\n{historical_section}"

        return self.speak(
            briefing=(
                f"{briefing}\n\n"
                f"{full_context}"
            ),
            my_role=(
                "Memory keeper for Stage 2. You know what was tried in this run "
                "and across historical cohorts with similar statistical dataset fingerprints. "
                "Ensure the team does NOT retry models/configs that already failed."
            ),
            question=(
                "What models/configs should we avoid based on past failures and counterfactual directives?"
            ),
        )


# ═══════════════════════════════════════════════════════════════════
# STAGE 2 MODEL COUNCIL — Orchestrates all 5 agents
# ═══════════════════════════════════════════════════════════════════



# ⛔ TERMINAL SEMANTICS MUST NOT IMPLY ACHIEVEMENT. Wall-clock termination was
# previously reported as "MAX_TRIAL_CAMPAIGN_COMPLETED" -- a cancellation labelled
# a completion, which is the same family of defect as reporting a critique that
# never ran. Four distinct outcomes, cause preserved, NONE implying that a target
# was met or a candidate confirmed.
TERMINAL_BUDGET_EXHAUSTED = "BUDGET_EXHAUSTED"     # committed budget reached normally
TERMINAL_TIMED_OUT = "TIMED_OUT"                   # external deadline interrupted execution
TERMINAL_CANCELLED = "CANCELLED"                   # explicit cancellation
TERMINAL_CAMPAIGN_COMPLETED = "CAMPAIGN_COMPLETED" # all planned trials completed


def _terminal_reason_for(study: Any, timeout_seconds: float | None) -> str:
    """Derive the terminal cause; never assume completion."""
    try:
        import optuna as _o
        states = [t.state for t in study.trials]
        if any(st == _o.trial.TrialState.RUNNING for st in states):
            return TERMINAL_CANCELLED
        planned = _DEVELOPMENT_OOF_POLICY.get("maximum_trials")
        done = sum(1 for st in states if st == _o.trial.TrialState.COMPLETE)
        if timeout_seconds is not None and planned is not None and done < planned:
            return TERMINAL_TIMED_OUT
        return TERMINAL_CAMPAIGN_COMPLETED
    except Exception:
        return TERMINAL_TIMED_OUT

class AdapterPipelineWrapper:
    """Wrapper exposing standard sklearn-like predict and predict_proba for ExternalAutoMLAdapter."""

    def __init__(self, adapter: Any, fitted_model: Any, feature_cols: list[str] | None = None) -> None:
        self.adapter = adapter
        self.fitted_model = fitted_model
        self.feature_cols = feature_cols
        self.feature_names_in_ = np.array(feature_cols) if feature_cols else None

    def predict(self, X: pd.DataFrame) -> np.ndarray:
        if self.feature_cols is not None and isinstance(X, pd.DataFrame):
            cols = [c for c in self.feature_cols if c in X.columns]
            X = X[cols]
        return self.adapter.predict(self.fitted_model, X)

    def predict_proba(self, X: pd.DataFrame) -> np.ndarray:
        if self.feature_cols is not None and isinstance(X, pd.DataFrame):
            cols = [c for c in self.feature_cols if c in X.columns]
            X = X[cols]
        return self.adapter.predict_proba(self.fitted_model, X)


class Stage2ModelCouncil:
    """
    Stage 2 — 5 agents deliberate on model training.
    If target not met, writes H2 and sends back to Stage 1.
    """

    def __init__(
        self,
        brain: OllamaBrain,
        ledger: HypothesisLedger,
        supervisor: GodSupervisor,
        run_dir: str = ".",
    ) -> None:
        self.brain = brain
        self.ledger = ledger
        self.supervisor = supervisor
        self.run_dir = run_dir
        self.research_broker = None
        self.benchmark_manifest_id: str | None = None
        self.agentic_hpo_enabled = False
        self.fidelity_ladder_enabled = False
        self.deadline_ts: float | None = None
        self.bagged_oof_enabled = False
        self.bagged_oof_n_seeds = 3
        self.metric_policy = MetricPolicy(task_type="binary", primary="accuracy")
        self.hpo_execution_config = HPOExecutionConfig()
        self._agentic_research_brief: dict[str, Any] | None = None
        # Lives for the lifetime of this council instance, which V5Pipeline constructs
        # once and reuses across every S1<->S2 loop_num -- a re-entrant loop shares this
        # object, so a configuration screened in loop 1 is not re-proposed in loop 2.
        self.experiment_ledger = ExperimentLedger()

        from backend.brain.v5.external_adapter import AdapterRegistry
        from backend.brain.v5.adapters.flaml_adapter import FLAMLAdapter
        from backend.brain.v5.adapters.tabpfn_adapter import TabPFNAdapter
        self.adapter_registry = AdapterRegistry()
        self.adapter_registry.register(FLAMLAdapter())
        self.adapter_registry.register(TabPFNAdapter())

        self.agents = {
            "strategist": StrategistAgent(brain),
            "analyst": AnalystAgent(brain),
            "debate": DebateAgent(brain),
            "escalation": EscalationAgent(brain),
            "memory": S2MemoryAgent(brain, ledger),
        }

    def configure_research(self, broker: Any) -> None:
        self.research_broker = broker

    def configure_hpo(
        self,
        *,
        enabled: bool,
        metric_policy: MetricPolicy | None = None,
        execution_config: HPOExecutionConfig | None = None,
    ) -> None:
        """Configure the new executor without changing legacy defaults."""
        self.agentic_hpo_enabled = bool(enabled)
        if metric_policy is not None:
            self.metric_policy = metric_policy
        if execution_config is not None:
            self.hpo_execution_config = execution_config

    def configure_fidelity_ladder(self, *, enabled: bool) -> None:
        """Configure the successive-halving screening ladder (P9-f). Flag off by default."""
        self.fidelity_ladder_enabled = bool(enabled)

    def configure_bagged_oof(self, *, enabled: bool, n_seeds: int = 3) -> None:
        """Configure multi-seed OOF averaging (Competitive Accuracy Plan Phase A). Flag off by default."""
        self.bagged_oof_enabled = bool(enabled)
        self.bagged_oof_n_seeds = int(n_seeds)

    def _get_cv_scorer(self) -> str:
        task_type = getattr(getattr(self, "metric_policy", None), "task_type", "binary")
        if task_type == "regression":
            primary = getattr(getattr(self, "metric_policy", None), "primary", "r2")
            if primary in ("rmse", "root_mean_squared_error"):
                return "neg_root_mean_squared_error"
            return "r2"
        primary = getattr(getattr(self, "metric_policy", None), "primary", "accuracy")
        if primary == "balanced_accuracy":
            return "balanced_accuracy"
        return "accuracy"

    def _persist_advisory_decision(self, debate: dict[str, Any], strategist: dict[str, Any]) -> None:
        """Persist the observable council decision without prompt or row data."""
        try:
            from backend.qa.trace_contract import AppendOnlyArtifactStore, DecisionRecord
            decision = debate.get("research_decision") if isinstance(debate, dict) else None
            if not isinstance(decision, dict):
                decision = strategist.get("research_decision") if isinstance(strategist, dict) else {}
            action = str((decision or {}).get("action", "continue_local"))
            mapped = {"research_needed": "request_research", "continue_local": "continue_local", "reject_request": "reject"}.get(action, "continue_local")
            refs = tuple(str(item) for item in ((decision or {}).get("evidence_refs") or []) if "holdout" not in str(item).lower())
            if not refs:
                refs = ("stage2:local_council",)
            record = DecisionRecord(
                mapped,
                str((decision or {}).get("reason_code", "candidate_disagreement")),
                refs,
                str((decision or {}).get("question", "Stage 2 local council decision"))[:300],
                "medium",
                (),
                "request_research" if mapped == "request_research" else "continue_stage2",
            )
            valid, _ = record.validate()
            if valid:
                AppendOnlyArtifactStore(self.run_dir).append("stage2_decisions.jsonl", record)
        except Exception as exc:
            logger.debug("[Stage2] Advisory decision artifact unavailable: %s", exc)

    def get_required_families(self, n_rows: int | None = None) -> list[str]:
        """Returns the base model zoo families for Stage 2 parallel ensembling."""
        is_cpu = True
        try:
            from backend.brain.v5.plan_b_config import get_plan_b_config
            is_cpu = (get_plan_b_config().ml_device == "cpu")
        except Exception:
            pass

        if n_rows is not None and n_rows <= 2000:
            return ["TabPFN", "ExtraTrees", "LightGBM", "CatBoost", "XGBoost", "RandomForest", "CustomTabularNN"]

        if is_cpu and n_rows is not None and n_rows > 5000:
            return ["LightGBM", "XGBoost", "CatBoost", "ExtraTrees", "RandomForest", "CustomTabularNN"]

        return ["LightGBM", "XGBoost", "CatBoost", "ExtraTrees", "RandomForest", "CustomTabularNN", "TabPFN"]

    def run(
        self,
        df: pd.DataFrame,
        target_col: str,
        hypothesis: DataHypothesis,
        target_metric: float,
        fold_assignments: dict[str, int] = None,
        n_folds: int = 5,
        feasibility_warning: bool = False,
        feasibility_ceiling: float | None = None,
        tau_controller: Any | None = None,
        metric_policy: Any | None = None,
        deadline_ts: float | None = None,
    ) -> dict[str, Any]:
        """
        Main entry. Trains models, checks target, writes H2 if needed.

        Returns:
            {
                "status": "TARGET_MET"|"loop_s1"|"escalate_s3"|"accept_best",
                "best": result_dict,
                "hypothesis_for_s1": DataHypothesis (if looping),
            }
        """
        if metric_policy is not None:
            self.metric_policy = metric_policy
        if deadline_ts is not None:
            self.deadline_ts = float(deadline_ts)
        iteration = hypothesis.iteration
        target_metric = float(target_metric / 100.0) if target_metric > 1.0 else float(target_metric)
        logger.info(
            "[Stage2] === MODEL COUNCIL — Iteration %d ===", iteration
        )
        if hasattr(self.brain, "reset_circuit_breaker"):
            self.brain.reset_circuit_breaker()

        # === ALL AGENTS READ HYPOTHESIS BRIEFING FIRST ===
        briefing = self._build_briefing(df, hypothesis, target_metric)

        # === ROUND TABLE (Memory Keeper runs #1) ===
        logger.info("[Stage2] Round table: Memory recalling...")
        target_facts = hypothesis.data_summary if hypothesis else {}
        memory_context = self.agents["memory"].recall(
            briefing, target_facts=target_facts, hypothesis=hypothesis
        )

        logger.info("[Stage2] Round table: Strategist planning...")
        strategist_plan = self.agents["strategist"].plan(
            briefing, hypothesis, memory_context=memory_context
        )
        logger.info(
            "[Stage2 Agent: Strategist] Models to try: %s | Ensembling: %s | Priority: %s",
            strategist_plan.get("models_to_try"), strategist_plan.get("enable_ensembling"), strategist_plan.get("hpo_priority"),
        )

        logger.info("[Stage2] Round table: Analyst assessing...")
        analyst_view = self.agents["analyst"].assess_risk(
            briefing, memory_context=memory_context
        )
        logger.info("[Stage2 Agent: Analyst] %s", str(analyst_view).strip()[:200])

        logger.info("[Stage2] Round table: Debate deliberating...")
        debate_result = self.agents["debate"].deliberate(
            strategist_plan, analyst_view, memory_context=memory_context
        )
        logger.info(
            "[Stage2 Agent: Debate] Agreement: %s | Consensus models: %s",
            debate_result.get("agreement"), debate_result.get("consensus_order"),
        )
        self._persist_advisory_decision(debate_result, strategist_plan)

        research_brief: dict[str, Any] = {
            "status": "skipped",
            "reason": "continue_local",
            "hpo_review": {"mode": "not_requested"},
        }
        agentic_research_done = False

        def request_after_local_baseline(summary: dict[str, Any]) -> dict[str, Any]:
            """Research is eligible only after local warm/random evidence exists."""
            nonlocal agentic_research_done, research_brief
            if agentic_research_done:
                return research_brief
            agentic_research_done = True
            evidence = list(summary.get("evidence_refs", [])) if isinstance(summary, dict) else []
            return_value = self._maybe_request_research(
                debate_result,
                strategist_plan,
                analyst_view,
                df,
                target_col,
                hypothesis,
                evidence_override=evidence,
            )
            research_brief = return_value
            self._agentic_research_brief = return_value
            return return_value

        if not self.agentic_hpo_enabled:
            # Compatibility path for existing V5 runs.  The new executor is
            # strictly opt-in and the old path remains the default fallback.
            research_brief = self._maybe_request_research(
                debate_result, strategist_plan, analyst_view, df, target_col, hypothesis
            )

        # === RUN TRAINING LOOP ===
        # Agent output may order eligible families, but it may not erase the
        # deterministic minimum-family campaign.  This guarantees every
        # installed baseline family receives its quota before a promotion is
        # locked, as required by the HPO policy.
        required_families = self.get_required_families(n_rows=len(df))
        advisory_order = debate_result.get("model_families", [])
        if not isinstance(advisory_order, list):
            advisory_order = []
        if len(df) <= 2000:
            small_n_priority = [f for f in ["TabPFN", "ExtraTrees"] if f in required_families]
            remaining = [name for name in advisory_order if name in required_families and name not in small_n_priority]
            remaining.extend(name for name in required_families if name not in small_n_priority and name not in remaining)
            models_to_try = small_n_priority + remaining
        else:
            models_to_try = [name for name in advisory_order if name in required_families]
            models_to_try.extend(name for name in required_families if name not in models_to_try)
        if debate_result.get("prioritize_efficiency", False):
            efficiency_rank = {
                "LightGBM": 1,
                "ExtraTrees": 2,
                "RandomForest": 3,
                "XGBoost": 4,
                "CatBoost": 5,
                "GradientBoosting": 6,
            }
            models_to_try = sorted(models_to_try, key=lambda f: efficiency_rank.get(f, 99))
            logger.info("[Stage2] Reordered model families queue to prioritize efficiency: %s", str(models_to_try))

        # Native categorical support is a deterministic recipe capability, not
        # an agent preference.  Evaluate it first when categorical predictors
        # exist so an encoded-tree-only queue cannot hide the compatible path.
        has_categorical_predictors = any(
            col != target_col and not pd.api.types.is_numeric_dtype(df[col])
            for col in df.columns
        )
        if has_categorical_predictors and "CatBoost" in models_to_try:
            models_to_try = ["CatBoost", *[name for name in models_to_try if name != "CatBoost"]]

        # Capabilities-gated external adapters routing
        try:
            from backend.brain.v5.external_adapter import TaskType, SchemaProfile
            t_type = TaskType.REGRESSION if df[target_col].nunique() > 20 else TaskType.BINARY if df[target_col].nunique() == 2 else TaskType.MULTICLASS
            num_c = len(df.select_dtypes(include="number").columns) - (1 if target_col in df.columns else 0)
            cat_c = len(df.select_dtypes(exclude="number").columns)
            schema_prof = SchemaProfile(n_rows=len(df), n_features=len(df.columns) - 1, task_type=t_type, numeric_count=num_c, categorical_count=cat_c)

            available_adapters = self.adapter_registry.filter_by_schema(schema_prof)
            for adapter in available_adapters:
                if adapter.is_available() and adapter.name not in models_to_try:
                    models_to_try.append(adapter.name)
                    logger.info("[Stage2 Capabilities Routing] Added external adapter '%s' to candidate queue", adapter.name)
        except Exception as exc:
            logger.warning("[Stage2 Capabilities Routing] Failed filtering external adapters: %s", exc)

        avoid: set[str] = set()
        # Only avoid models if explicitly flagged as repeated_plateau across iterations
        for attempt in self.ledger.all_failures():
            if attempt.get("failure_mode") == "repeated_plateau":
                avoid.add(attempt.get("model", ""))

        candidate_loop = (
            self._run_candidates_with_ladder if self.fidelity_ladder_enabled else self._run_candidates_flat
        )
        try:
            results, research_brief_update = candidate_loop(
                models_to_try,
                avoid,
                df,
                target_col,
                hypothesis,
                target_metric,
                fold_assignments,
                n_folds,
                research_callback=request_after_local_baseline if self.agentic_hpo_enabled else None,
                tau_controller=tau_controller,
            )
        except _CandidateLoopEarlyExit as early_exit:
            payload = early_exit.payload
            if payload.get("browser_research") is None:
                payload["browser_research"] = research_brief
            return payload
        if research_brief_update is not None:
            research_brief = research_brief_update

        valid_results = [result for result in results if result.get("status") != "failed" and result.get("val_score") is not None]
        if not valid_results:
            logger.warning("[Stage2] No models were trained!")
            return {
                "status": "loop_s1",
                "best": {"val_score": 0.0, "model": "none"},
                "hypothesis_for_s1": self._write_h2(
                    {"val_score": 0, "model": "none"},
                    results,
                    hypothesis,
                    iteration,
                    df,
                    target_col,
                    target_metric,
                ),
                "browser_research": research_brief,
            }

        # All configured model families have completed their local pass.  This
        # records observed development evidence; it is not a target decision.
        valid_with_pipe = [r for r in valid_results if r.get("pipeline") is not None]
        best = max(valid_with_pipe if valid_with_pipe else valid_results, key=lambda r: r["val_score"])
        logger.info(
            "[Stage2] Local model pass complete. Best observed result: %s=%.4f.",
            best["model"],
            best["val_score"],
        )

        # Research is warranted only by an observed diagnostic category, never
        # by the gap to an aspirational target metric.
        from backend.brain.v5.diagnostic_engine import diagnose
        task_t = "regression" if df[target_col].nunique() > 20 else "binary" if df[target_col].nunique() == 2 else "multiclass"
        diag_category, _ = diagnose(
            train_score=best.get("train_score", best["val_score"] + 0.05),
            cv_score=best["val_score"],
            holdout_score=None,
            naive_baseline_score=0.5 if task_t != "regression" else 0.0,
            task_type=task_t,
            metric_name=best.get("metric_name", "r2" if task_t == "regression" else "accuracy"),
            greater_is_better=(task_t != "regression"),
            n_samples=len(df),
            n_holdout=0,
        )
        if (
            research_brief.get("status") == "skipped"
            and diag_category in {"UNDERFITTING", "PLATEAU"}
            and self.research_broker is not None
        ):
            try:
                logger.info(
                    "[Stage2] Observed %s diagnostic at CV score %.4f; triggering cloud browser research.",
                    diag_category,
                    best["val_score"],
                )
                req = self.research_broker.create_request(
                    requester_stage="stage2",
                    requester_agent="S2Debater",
                    reason_code="missing_representation" if diag_category == "UNDERFITTING" else "plateau",
                    question=(
                        "What feature representations or model configurations address the "
                        f"observed {diag_category.lower()} diagnostic at CV score {best['val_score']:.4f}?"
                    ),
                    decision_to_change="stage2_hpo_plan",
                    evidence_refs=[
                        f"diag_category:{diag_category}",
                        f"cv_score:{best['val_score']:.4f}",
                        f"best_model:{best['model']}",
                    ],
                    df=df,
                    target_col=target_col,
                    task_type=task_t,
                )
                brief_obj = self.research_broker.request(req)
                research_brief = brief_obj.to_dict()
            except Exception as exc:
                logger.warning("[Stage2] Cloud browser research trigger failed: %s", exc)

        # Record this iteration's attempts

        for r in results:
            hypothesis.previous_attempts.append(
                {
                    "iteration": iteration,
                    "model": r["model"],
                    "score": r["val_score"],
                    "failure_mode": r.get("failure_mode", "below_target"),
                    "branch": r.get("branch", "default"),
                }
            )
        self.ledger._save()

        h2 = self._write_h2(best, results, hypothesis, iteration, df, target_col, target_metric)
        self.ledger.add(h2)

        return {
            "hypothesis_for_s1": h2,
            "best": best,
            "candidates": results,
            "browser_research": research_brief,
        }

    def _run_candidates_flat(
        self,
        models_to_try: list[str],
        avoid: set[str],
        df: pd.DataFrame,
        target_col: str,
        hypothesis: DataHypothesis,
        target_metric: float,
        fold_assignments: dict[str, int] | None,
        n_folds: int,
        research_callback: Any | None,
        tau_controller: Any | None = None,
    ) -> tuple[list[dict[str, Any]], dict[str, Any] | None]:
        """The pre-P9-f per-family loop, extracted verbatim (flag-off path).

        No behavioural change from the loop this replaced: same function bodies, same
        call order, same early-exit returns for `DEVELOPMENT_OOF_EVIDENCE`/`NEAR_CEILING`
        (raised as `_CandidateLoopEarlyExit`, caught by `run()`, which returns the payload
        unchanged). Returns `(results, research_brief_update)` where
        `research_brief_update` is the last `browser_research` payload observed from a
        result, or `None` if none was ever set (meaning `run()` should keep its existing
        `research_brief`).
        """
        results: list[dict[str, Any]] = []
        research_brief_update: dict[str, Any] | None = None

        def tau_stop_result(verdict: Any) -> dict[str, Any]:
            """Return the live τ decision with only evidence actually produced so far."""
            valid = [r for r in results if r.get("val_score") is not None]
            best = max(valid, key=lambda r: r["val_score"]) if valid else None
            return {
                "status": "TAU_STOPPED",
                "best": best,
                "candidates": results,
                "browser_research": research_brief_update,
                "tau_verdict": verdict.to_dict(),
            }

        for model_name in models_to_try:
            if self.deadline_ts is not None and time.time() >= self.deadline_ts:
                logger.warning(
                    "[Stage2 Flat] Deadline reached (%.1fs remaining). Halting candidate loop.",
                    self.deadline_ts - time.time(),
                )
                break
            if tau_controller is not None:
                preflight = tau_controller.evaluate()
                if preflight.should_stop:
                    logger.info("[Stage2 τ] Stopping before %s: %s", model_name, preflight.trigger)
                    raise _CandidateLoopEarlyExit(tau_stop_result(preflight))
            if model_name in avoid:
                logger.info(
                    "[Stage2] Skipping %s — known plateau from ledger",
                    model_name,
                )
                continue

            if model_name not in HPO_SPACES and model_name not in self.adapter_registry:
                logger.warning(
                    "[Stage2] No HPO space or adapter for %s — skipping", model_name
                )
                continue

            logger.info("[Stage2] Training %s with Optuna HPO...", model_name)
            result = self._train_with_hpo(
                df,
                target_col,
                model_name,
                hypothesis,
                target_metric,
                fold_assignments,
                n_folds,
                research_callback=research_callback,
            )
            if self.agentic_hpo_enabled and result.get("browser_research"):
                research_brief_update = result["browser_research"]
            results.append(result)
            if tau_controller is not None:
                from backend.orchestration.tau_controller import EvaluationOutcome, Observation

                score = result.get("val_score")
                if score is not None:
                    observation = Observation(
                        len(results), EvaluationOutcome.SCORED, float(score),
                        detail=f"stage2 family campaign: {model_name}",
                    )
                else:
                    failure = str(result.get("failure_mode", "failed")).lower()
                    outcome = (
                        EvaluationOutcome.TIMED_OUT if "timeout" in failure else
                        EvaluationOutcome.MODEL_UNAVAILABLE if "unavailable" in failure else
                        EvaluationOutcome.CRASHED
                    )
                    observation = Observation(
                        len(results), outcome, None,
                        detail=f"stage2 family campaign: {model_name}; failure_mode={failure}",
                    )
                verdict = tau_controller.record(observation)
                result["tau_observation"] = {
                    "outcome": observation.outcome.value,
                    "index": observation.index,
                }
                if verdict.should_stop:
                    logger.info("[Stage2 τ] Stopping after %s: %s", model_name, verdict.trigger)
                    raise _CandidateLoopEarlyExit(tau_stop_result(verdict))
            if result.get("status") == "failed" or result.get("val_score") is None:
                logger.warning("[Stage2] %s produced no valid trial; classified as %s", model_name, result.get("failure_mode", "failed"))
                continue
            logger.info(
                "[Stage2] %s: val_score=%.6f metric=%s raw_accuracy=%.6f",
                model_name,
                result["val_score"],
                result.get("metric_name", "accuracy"),
                float((result.get("metrics") or {}).get("accuracy", result["val_score"])),
            )

            # A completed deterministic OOF campaign can end this bounded
            # anchor pass; its observed score is not an acceptance authority.
            if result.get("oof_evidence_complete", False):
                logger.info(
                    "[Stage2.1 Anchor Model] Development OOF campaign completed for %s: "
                    "val_score=%.4f, std=%.4f.",
                    model_name,
                    result["val_score"],
                    result.get("val_std", 0.0),
                )
                raise _CandidateLoopEarlyExit(
                    {"status": "DEVELOPMENT_OOF_EVIDENCE", "best": result, "candidates": results,
                     "browser_research": research_brief_update}
                )

            # Stage 2.1 Anchor-First Early Exit check
            if len(results) == 1:
                from backend.brain.v5.diagnostic_engine import diagnose
                task_type_anchor = "regression" if df[target_col].nunique() > 20 else "binary"
                diag_cat_anchor, _ = diagnose(
                    train_score=result.get("train_score", result["val_score"] + 0.05),
                    cv_score=result["val_score"],
                    holdout_score=None,
                    naive_baseline_score=0.5 if task_type_anchor != "regression" else 0.0,
                    task_type=task_type_anchor,
                    metric_name=result.get("metric_name", "r2" if task_type_anchor == "regression" else "accuracy"),
                    greater_is_better=(task_type_anchor != "regression"),
                    n_samples=len(df),
                    n_holdout=0,
                )
                if diag_cat_anchor == "NEAR_CEILING":
                    logger.info("[Stage 2.1 Anchor Model] Anchor model %s reached NEAR_CEILING (score=%.4f). Exiting early to save compute.", model_name, result["val_score"])
                    raise _CandidateLoopEarlyExit(
                        {"status": "NEAR_CEILING", "best": result, "candidates": results,
                         "browser_research": research_brief_update}
                    )

        return results, research_brief_update

    def _run_candidates_with_ladder(
        self,
        models_to_try: list[str],
        avoid: set[str],
        df: pd.DataFrame,
        target_col: str,
        hypothesis: DataHypothesis,
        target_metric: float,
        fold_assignments: dict[str, int] | None,
        n_folds: int,
        research_callback: Any | None,
        tau_controller: Any | None = None,
    ) -> tuple[list[dict[str, Any]], dict[str, Any] | None]:
        """Successive-halving screening ladder (P9-f), flag-on path.

        Three rungs -- "screening" (LADDER_SCREENING_FOLDS folds), "survivors" and
        "finalists" (both at the study's real `n_folds`) -- with eta=3 promotion between
        each: only the top `ceil(N/3)` ranked-by-val_score candidates advance: everyone
        else keeps their screening-rung result as final and is never retrained. Every
        completed attempt is recorded in `self.experiment_ledger` at its tier; on loop
        re-entry a spec already evaluated at a tier is not re-run, and resumes at the rung
        above the highest one already recorded for that exact spec.

        The per-candidate early-exit checks (`oof_evidence_complete`, Stage-2.1 anchor
        `NEAR_CEILING`) fire identically to `_run_candidates_flat`, at the screening rung
        (the first rung every family passes through) -- they are per-candidate checks,
        unaffected by the ladder.
        """
        from backend.accuracy.experiment_ledger import LedgerEntry

        candidates = [
            model_name for model_name in models_to_try
            if model_name not in avoid and (model_name in HPO_SPACES or model_name in self.adapter_registry)
        ]
        for model_name in models_to_try:
            if model_name in avoid:
                logger.info("[Stage2] Skipping %s — known plateau from ledger", model_name)
            elif model_name not in HPO_SPACES and model_name not in self.adapter_registry:
                logger.warning("[Stage2] No HPO space or adapter for %s — skipping", model_name)

        research_brief_update: dict[str, Any] | None = None
        early_exit_seen = False

        def _spec_for(model_name: str) -> dict[str, Any]:
            return {"family": model_name, "parameters": {}}

        def _record(model_name: str, tier: str, result: dict[str, Any], verdict: str) -> None:
            spec = _spec_for(model_name)
            self.experiment_ledger.record(
                LedgerEntry(
                    experiment_id=specification_hash(spec),
                    phase="stage2_fidelity_ladder",
                    hypothesis=str(getattr(hypothesis, "iteration", "stage2")),
                    specification=spec,
                    fold_digest=f"folds={n_folds if tier != 'screening' else LADDER_SCREENING_FOLDS}",
                    result={"val_score": result.get("val_score"), "status": result.get("status")},
                    paired_delta={"comparator": "fidelity_ladder", "mean_delta": 0.0},
                    verdict=verdict,
                    reason=f"fidelity ladder rung={tier}",
                    tier=tier,
                    label=f"{model_name}:{tier}:{len(self.experiment_ledger)}",
                )
            )

        def _train_at(
            model_name: str,
            tier: str,
            folds: int,
            tier_trials: int | None = None,
        ) -> dict[str, Any]:
            nonlocal research_brief_update, early_exit_seen
            trials_msg = f", max_trials={tier_trials}" if tier_trials is not None else ""
            logger.info("[Stage2 Fidelity Ladder] Training %s at rung=%s (folds=%d%s)...", model_name, tier, folds, trials_msg)
            try:
                try:
                    result = self._train_with_hpo(
                        df,
                        target_col,
                        model_name,
                        hypothesis,
                        target_metric,
                        fold_assignments,
                        folds,
                        research_callback=research_callback,
                        n_trials=tier_trials,
                    )
                except TypeError:
                    result = self._train_with_hpo(
                        df,
                        target_col,
                        model_name,
                        hypothesis,
                        target_metric,
                        fold_assignments,
                        folds,
                        research_callback=research_callback,
                    )
            except Exception as exc:
                logger.error("[Stage2 Fidelity Ladder] Training %s failed: %s", model_name, exc, exc_info=True)
                result = {
                    "status": "failed",
                    "val_score": None,
                    "failure_mode": f"exception: {exc}",
                    "model": model_name,
                }
            if self.agentic_hpo_enabled and result.get("browser_research"):
                research_brief_update = result["browser_research"]
            if result.get("status") == "failed" or result.get("val_score") is None:
                logger.warning(
                    "[Stage2 Fidelity Ladder] %s produced no valid trial at rung=%s; classified as %s",
                    model_name, tier, result.get("failure_mode", "failed"),
                )
            else:
                logger.info(
                    "[Stage2 Fidelity Ladder] %s rung=%s: val_score=%.6f",
                    model_name, tier, result["val_score"],
                )
            return result

        def _promote(ranked_results: dict[str, dict[str, Any]]) -> list[str]:
            ranked = sorted(
                (name for name, result in ranked_results.items()
                 if result.get("status") != "failed" and result.get("val_score") is not None),
                key=lambda name: ranked_results[name]["val_score"],
                reverse=True,
            )
            if not ranked:
                return []
            return ranked[: max(1, math.ceil(len(ranked) / LADDER_ETA))]

        def _rung_for_resume(model_name: str) -> str:
            """Highest tier already recorded for this exact spec -- resume above it."""
            spec = _spec_for(model_name)
            if self.experiment_ledger.has_been_evaluated(spec, "finalists") is not None:
                return "done"
            if self.experiment_ledger.has_been_evaluated(spec, "survivors") is not None:
                return "survivors"
            if self.experiment_ledger.has_been_evaluated(spec, "screening") is not None:
                return "screening"
            return "none"

        # ---- Rung "screening" ----
        working: dict[str, dict[str, Any]] = {}
        anchor_checked = False
        for model_name in candidates:
            if self.deadline_ts is not None and time.time() >= self.deadline_ts:
                logger.warning(
                    "[Stage2 Fidelity Ladder] Deadline reached (%.1fs remaining). Halting screening rung early.",
                    self.deadline_ts - time.time(),
                )
                break
            resume_from = _rung_for_resume(model_name)
            if resume_from != "none":
                # A prior loop iteration already screened (or further-promoted) this
                # exact spec; do not re-screen it. Seed `working` from the cached entry
                # so it still participates in ranking/promotion below.
                cached = self.experiment_ledger.has_been_evaluated(_spec_for(model_name), "screening")
                if cached is not None:
                    working[model_name] = dict(cached.result)
                    working[model_name].setdefault("model", model_name)
                    working[model_name].setdefault("status", "complete")
                continue
            result = _train_at(model_name, "screening", LADDER_SCREENING_FOLDS, tier_trials=4)
            result.setdefault("model", model_name)
            working[model_name] = result
            _record(
                model_name, "screening", result,
                verdict="rejected" if (result.get("status") == "failed" or result.get("val_score") is None) else "inconclusive",
            )
            if result.get("status") == "failed" or result.get("val_score") is None:
                continue
            if result.get("oof_evidence_complete", False):
                logger.info(
                    "[Stage2.1 Anchor Model] Development OOF campaign completed for %s: "
                    "val_score=%.4f, std=%.4f.",
                    model_name, result["val_score"], result.get("val_std", 0.0),
                )
                raise _CandidateLoopEarlyExit(
                    {"status": "DEVELOPMENT_OOF_EVIDENCE", "best": result,
                     "candidates": list(working.values()), "browser_research": research_brief_update}
                )
            if not anchor_checked and len(working) == 1:
                anchor_checked = True
                from backend.brain.v5.diagnostic_engine import diagnose
                task_type_anchor = "regression" if df[target_col].nunique() > 20 else "binary"
                diag_cat_anchor, _ = diagnose(
                    train_score=result.get("train_score", result["val_score"] + 0.05),
                    cv_score=result["val_score"],
                    holdout_score=None,
                    naive_baseline_score=0.5 if task_type_anchor != "regression" else 0.0,
                    task_type=task_type_anchor,
                    metric_name=result.get("metric_name", "r2" if task_type_anchor == "regression" else "accuracy"),
                    greater_is_better=(task_type_anchor != "regression"),
                    n_samples=len(df),
                    n_holdout=0,
                )
                if diag_cat_anchor == "NEAR_CEILING":
                    logger.info(
                        "[Stage 2.1 Anchor Model] Anchor model %s reached NEAR_CEILING (score=%.4f). "
                        "Exiting early to save compute.", model_name, result["val_score"],
                    )
                    raise _CandidateLoopEarlyExit(
                        {"status": "NEAR_CEILING", "best": result,
                         "candidates": list(working.values()), "browser_research": research_brief_update}
                    )

        # ---- Promotion: screening -> survivors ----
        survivors = _promote(working)

        # ---- Rung "survivors" ----
        for model_name in survivors:
            if self.deadline_ts is not None and time.time() >= self.deadline_ts:
                logger.warning(
                    "[Stage2 Fidelity Ladder] Deadline reached (%.1fs remaining). Halting survivors rung early.",
                    self.deadline_ts - time.time(),
                )
                break
            resume_from = _rung_for_resume(model_name)
            if resume_from in ("survivors", "done"):
                cached = self.experiment_ledger.has_been_evaluated(_spec_for(model_name), "survivors")
                if cached is not None:
                    working[model_name] = dict(cached.result)
                    working[model_name].setdefault("model", model_name)
                    working[model_name].setdefault("status", "complete")
                continue
            result = _train_at(model_name, "survivors", n_folds, tier_trials=6)
            result.setdefault("model", model_name)
            working[model_name] = result
            _record(
                model_name, "survivors", result,
                verdict="rejected" if (result.get("status") == "failed" or result.get("val_score") is None) else "inconclusive",
            )

        # ---- Promotion: survivors -> finalists ----
        survivor_results = {name: working[name] for name in survivors if name in working}
        finalists = _promote(survivor_results)

        # ---- Rung "finalists" ----
        for model_name in finalists:
            if self.deadline_ts is not None and time.time() >= self.deadline_ts:
                logger.warning(
                    "[Stage2 Fidelity Ladder] Deadline reached (%.1fs remaining). Halting finalists rung early.",
                    self.deadline_ts - time.time(),
                )
                break
            resume_from = _rung_for_resume(model_name)
            if resume_from == "done":
                cached = self.experiment_ledger.has_been_evaluated(_spec_for(model_name), "finalists")
                if cached is not None:
                    working[model_name] = dict(cached.result)
                    working[model_name].setdefault("model", model_name)
                    working[model_name].setdefault("status", "complete")
                continue
            result = _train_at(model_name, "finalists", n_folds, tier_trials=10)
            result.setdefault("model", model_name)
            working[model_name] = result

        finalist_results = {name: working[name] for name in finalists if name in working}
        best_finalist = None
        if finalist_results:
            valid_finalists = {
                name: result for name, result in finalist_results.items()
                if result.get("status") != "failed" and result.get("val_score") is not None
            }
            if valid_finalists:
                best_finalist = max(valid_finalists, key=lambda name: valid_finalists[name]["val_score"])
        for model_name in finalists:
            if model_name not in working:
                continue
            _record(
                model_name, "finalists", working[model_name],
                verdict="promoted" if model_name == best_finalist else "inconclusive",
            )

        results = [working[model_name] for model_name in candidates if model_name in working]
        return results, research_brief_update

    def _maybe_request_research(
        self, debate: dict[str, Any], strategist: dict[str, Any], analyst: dict[str, Any],
        df: pd.DataFrame, target_col: str, hypothesis: DataHypothesis,
        evidence_override: list[str] | None = None,
    ) -> dict[str, Any]:
        """Make browser activation explicit and local-council initiated only."""
        if self.research_broker is None:
            return {"status": "skipped", "reason": "research_broker_unconfigured", "hpo_review": {"mode": "not_requested"}}
        decision = debate.get("research_decision", strategist.get("research_decision", {}))
        if not isinstance(decision, dict) or decision.get("action") != "research_needed":
            return {"status": "skipped", "reason": "continue_local", "hpo_review": {"mode": "not_requested"}}
        question = decision.get("question", "")
        reason_code = decision.get("reason_code", "")
        decision_to_change = decision.get("decision_to_change", "stage2_hpo_plan")
        evidence = decision.get("evidence_refs", [])
        if not isinstance(evidence, list):
            evidence = []
        if evidence_override:
            evidence = list(dict.fromkeys([str(item) for item in evidence] + [str(item) for item in evidence_override]))
        task_type = "regression" if df[target_col].nunique() > 20 else "binary" if df[target_col].nunique() == 2 else "multiclass"
        request = self.research_broker.create_request(
            requester_stage="stage2", requester_agent="S2Debater", reason_code=str(reason_code),
            question=str(question), decision_to_change=str(decision_to_change), evidence_refs=[str(x) for x in evidence],
            df=df, target_col=target_col, task_type=task_type, blocking=bool(decision.get("blocking", True)),
        )
        brief = self.research_broker.request(request)
        return brief.to_dict()

    @staticmethod
    def _compute_avoid_families(
        best_result: dict[str, Any],
        all_results: list[dict[str, Any]],
    ) -> list[str]:
        """
        Compute model families to avoid in subsequent iterations based on performance.

        Contract A rule:
        A family is avoided only when its best observed score is distinguishably
        worse than the best achieved score:
            best_score(family) < best_overall - margin
        where margin = 2 * fold_std(best_overall).
        If fold_std is unavailable or non-positive (e.g. unmeasured fold dispersion or
        single validation split), a standard statistical noise floor of 0.05 is used
        so that models performing within normal benchmark variance are not pruned.

        Empty-portfolio guard:
        If the rule would exclude every tried family, emit an empty avoid list and log
        a warning naming the situation. Never emit a blacklist equal to the full set of
        families tried.
        """
        if not all_results:
            return []

        # Unique tried families in order of appearance
        tried_families: list[str] = []
        for r in all_results:
            if isinstance(r, dict):
                model_name = r.get("model")
                if model_name and isinstance(model_name, str) and model_name != "none" and model_name not in tried_families:
                    tried_families.append(model_name)

        if not tried_families:
            return []

        # Find best overall score
        valid_scores = [
            float(r["val_score"])
            for r in all_results
            if isinstance(r, dict) and r.get("val_score") is not None
        ]
        best_val = best_result.get("val_score") if isinstance(best_result, dict) else None
        if best_val is not None:
            best_overall = float(best_val)
            if valid_scores:
                best_overall = max(best_overall, max(valid_scores))
        elif valid_scores:
            best_overall = max(valid_scores)
        else:
            logger.warning("[Stage2] No valid scores found among tried models; emitting empty avoid list.")
            return []

        # Determine fold_std for best overall model
        best_std = None
        if isinstance(best_result, dict):
            best_std = best_result.get("val_std")
            if best_std is None:
                best_std = best_result.get("fold_std")

        # Fallback to looking in all_results for matching best model or score
        if best_std is None or float(best_std) <= 0.0:
            best_model_name = best_result.get("model") if isinstance(best_result, dict) else None
            for r in all_results:
                if isinstance(r, dict) and (r.get("model") == best_model_name or r.get("val_score") == best_overall):
                    std_cand = r.get("val_std", r.get("fold_std"))
                    if std_cand is not None and float(std_cand) > 0.0:
                        best_std = float(std_cand)
                        break

        # Fallback to mean positive std across all results if available
        if best_std is None or float(best_std) <= 0.0:
            stds = [
                float(r.get("val_std") or r.get("fold_std") or 0.0)
                for r in all_results
                if isinstance(r, dict)
            ]
            pos_stds = [s for s in stds if s > 0.0]
            if pos_stds:
                best_std = float(np.mean(pos_stds))

        # Statistical margin: 2 * fold_std corresponds to ~95% confidence interval margin.
        # If fold_std is unavailable or zero, use a default noise floor (0.05).
        if best_std is not None and float(best_std) > 0.0:
            margin = 2.0 * float(best_std)
        else:
            margin = 0.05

        cutoff = best_overall - margin

        # Collect families whose best observed score is below cutoff (or failed entirely)
        avoid_families: list[str] = []
        for fam in tried_families:
            fam_scores = [
                float(r["val_score"])
                for r in all_results
                if isinstance(r, dict) and r.get("model") == fam and r.get("val_score") is not None
            ]
            if not fam_scores:
                # Family failed all attempts
                avoid_families.append(fam)
            else:
                best_fam_score = max(fam_scores)
                if best_fam_score < cutoff:
                    avoid_families.append(fam)

        # Empty-portfolio guard: never emit a blacklist equal to the full set of families tried
        if len(avoid_families) >= len(tried_families):
            logger.warning(
                "[Stage2] Avoid families rule would exclude all tried families (%s) "
                "(best_overall=%.4f, cutoff=%.4f). Resetting avoid_families to empty list to preserve portfolio.",
                avoid_families,
                best_overall,
                cutoff,
            )
            avoid_families = []

        return avoid_families

    def _write_h2(
        self,
        best_result: dict[str, Any],
        all_results: list[dict[str, Any]],
        prev_hypothesis: DataHypothesis,
        iteration: int,
        df: pd.DataFrame,
        target_col: str,
        target_metric: float = 0.0,
    ) -> DataHypothesis:
        """
        Write H2 — failure analysis + new data processing instructions
        for Stage 1 to reprocess the data differently.
        """
        logger.info("[Stage2] Writing H2 (failure analysis)...")

        # Run error analyzer on best result's OOF predictions
        from backend.brain.v5.error_analyzer import ErrorAnalyzer
        analyzer = ErrorAnalyzer(max_depth=3)
        y = df[target_col]
        task_type = "regression" if y.nunique() > 20 else "binary" if y.nunique() == 2 else "multiclass"

        analysis_result = analyzer.analyze_errors(
            df_raw=df,
            target_col=target_col,
            oof_predictions=best_result.get("oof_predictions", {}),
            task_type=task_type,
        )
        error_summary = analysis_result.get("summary", "No diagnostic failure rules could be extracted.")

        # 1. Deterministic Stage 2.2 Diagnosis Engine
        from backend.brain.v5.diagnostic_engine import diagnose

        train_score = best_result.get("train_score", best_result.get("val_score", 0.0) + 0.05)
        cv_score = best_result.get("val_score", 0.0)
        # Holdout is not part of the Stage 2 contract.  This method only sees
        # development-fold evidence and OOF predictions.
        holdout_score = None
        ceiling_estimate = prev_hypothesis.data_summary.get("baseline_score_post", None) if prev_hypothesis else None

        greater_is_better = True if task_type != "regression" else False
        n_samples = len(df)
        n_holdout = 0

        diag_category, diag_evidence = diagnose(
            train_score=train_score,
            cv_score=cv_score,
            holdout_score=holdout_score,
            naive_baseline_score=0.5 if task_type != "regression" else 0.0,
            ceiling_estimate=ceiling_estimate,
            task_type=task_type,
            metric_name=best_result.get("metric_name", "r2" if task_type == "regression" else "accuracy"),
            greater_is_better=greater_is_better,
            n_samples=n_samples,
            n_holdout=n_holdout,
        )
        logger.info("[Stage2.2 Diagnose] Deterministic Diagnosis: %s (Evidence: %s)", diag_category, diag_evidence)

        # Diagnostics from observed OOF evidence, rather than an aspirational
        # target, determine whether representation research is warranted.
        if diag_category in {"UNDERFITTING", "PLATEAU"} and self.research_broker is not None:
            brief_status = (getattr(self, "_agentic_research_brief", None) or {}).get("status")
            if brief_status in (None, "skipped", "failed"):
                try:

                    logger.info(
                        "[Stage2.2] Observed %s diagnostic at CV score %.4f; invoking cloud browser research.",
                        diag_category,
                        cv_score,
                    )
                    req = self.research_broker.create_request(
                        requester_stage="stage2",
                        requester_agent="S2Debater",
                        reason_code="missing_representation" if diag_category == "UNDERFITTING" else "plateau",
                        question=(
                            "What domain formulas, transformations, or model configurations address "
                            f"the observed {diag_category.lower()} diagnostic for this {task_type} dataset?"
                        ),
                        decision_to_change="stage2_hpo_plan",
                        evidence_refs=[f"diag_category:{diag_category}", f"cv_score:{cv_score:.4f}"],
                        df=df,
                        target_col=target_col,
                        task_type=task_type,
                    )
                    brief_obj = self.research_broker.request(req)
                    self._agentic_research_brief = brief_obj.to_dict()
                except Exception as exc:
                    logger.warning("[Stage2.2] Cloud browser research trigger failed: %s", exc)



        if task_type != "regression" and best_result.get("oof_predictions"):
            try:
                from backend.brain.v5.diagnostic_engine import development_classification_report
                ordered_ids = df.get("_row_id", pd.Series(df.index.astype(str))).tolist()
                raw_oof = [best_result["oof_predictions"][row_id] for row_id in ordered_ids]
                scores = np.asarray([value[1] if isinstance(value, (list, tuple, np.ndarray)) and len(value) > 1 else value for value in raw_oof], dtype=float)
                preds = (scores >= 0.5).astype(int) if task_type == "binary" else scores.astype(int)
                diag_evidence["development_oof_report"] = development_classification_report(
                    y, preds, scores if task_type == "binary" else None,
                    manifest_id=getattr(self, "benchmark_manifest_id", None),
                )
            except Exception as exc:
                logger.warning("[Stage2.2 Diagnose] Could not create OOF report: %s", exc)

        # Let the analyst write failure analysis
        failure_analysis = self.agents["analyst"].write_failure_analysis(
            best_result, all_results, prev_hypothesis, error_summary, target_metric=target_metric
        )
        if isinstance(failure_analysis, dict):
            failure_analysis["diagnostic_category"] = diag_category
            failure_analysis["diagnostic_evidence"] = diag_evidence

        # Escalation agent proposes new data directions
        n_cols = len(df.columns) - 1 if target_col in df.columns else len(df.columns)
        new_data_instructions = self.agents["escalation"].propose_data_fix(
            failure_analysis, prev_hypothesis, target_facts={"n_cols": n_cols}
        )

        from backend.brain.v5.plan_schema import PlanSchemaV2
        try:
            sanitized_dict = PlanSchemaV2.sanitize_raw_plan(new_data_instructions)
            if prev_hypothesis and prev_hypothesis.data_instructions:
                for k in ["numeric_cols", "categorical_cols", "skewed_cols", "smote_k", "add_physics_features", "drop_features"]:
                    if (k not in sanitized_dict or sanitized_dict[k] is None) and k in prev_hypothesis.data_instructions:
                        sanitized_dict[k] = prev_hypothesis.data_instructions[k]
            
            # Ensure drop_features recommended in failure_analysis is explicitly merged into sanitized_dict
            rec_fix = failure_analysis.get("recommended_data_fix", {}) if isinstance(failure_analysis, dict) else {}
            if isinstance(rec_fix, dict) and rec_fix.get("action") == "drop_features":
                params = rec_fix.get("params", [])
                if isinstance(params, list) and params:
                    existing_drops = set(sanitized_dict.get("drop_features", []))
                    sanitized_dict["drop_features"] = list(existing_drops.union(params))

            validated_schema = PlanSchemaV2(**sanitized_dict)
            new_data_instructions = validated_schema.model_dump()
        except Exception as exc:
            logger.warning("[Stage2] Failed to validate H2 plan schema: %s", exc)

        return DataHypothesis(
            created_by=f"stage2_iter{iteration}",
            target_for="stage1",
            iteration=iteration + 1,
            confidence=float(failure_analysis.get("confidence", 0.8)),
            data_summary=prev_hypothesis.data_summary,
            data_instructions=new_data_instructions,
            model_instructions={
                "avoid_families": self._compute_avoid_families(best_result, all_results),
                "target_value": target_metric,
                "reason": failure_analysis.get("summary", ""),
            },
            previous_attempts=self.ledger.all_failures(),
            failure_analysis=failure_analysis,
            auto_features=analysis_result.get("auto_features", []),
        )

    def _train_with_hpo(
        self,
        df: pd.DataFrame,
        target_col: str,
        model_name: str,
        hypothesis: DataHypothesis,
        target_metric: float,
        fold_assignments: dict[str, int] = None,
        n_folds: int = 5,
        research_callback: Any | None = None,
        n_trials: int | None = None,
        **kwargs: Any,
    ) -> dict[str, Any]:
        """
        Train a model with Optuna HPO.
        """
        if self.agentic_hpo_enabled:
            return self._train_with_agentic_hpo(
                df,
                target_col,
                model_name,
                hypothesis,
                fold_assignments=fold_assignments,
                n_folds=n_folds,
                research_callback=research_callback,
            )
        X = df.drop(columns=[target_col]).reset_index(drop=True)
        y = df[target_col].reset_index(drop=True)
        is_regression = (getattr(getattr(self, "metric_policy", None), "task_type", None) == "regression")
        if is_regression:
            y = pd.to_numeric(y, errors="coerce").astype(float)
        elif y.nunique() == 2 and not set(y.unique()).issubset({0, 1}):
            vals = sorted(y.unique())
            y = y.map({vals[0]: 0, vals[1]: 1}).astype(int)
        elif not is_regression and (not pd.api.types.is_numeric_dtype(y) or not set(y.unique()).issubset(set(range(y.nunique())))):
            vals = sorted(y.unique())
            val_map = {val: idx for idx, val in enumerate(vals)}
            y = y.map(val_map).astype(int)

        # Determine CV strategy using PrecomputedFoldSplitter if available
        if fold_assignments is not None:
            if "_row_id" in X.columns:
                row_ids = X["_row_id"]
            elif "_row_id" in df.columns:
                row_ids = df["_row_id"]
            else:
                row_ids = pd.Series([str(i) for i in df.index], index=df.index)
            cv = PrecomputedFoldSplitter(fold_assignments, row_ids, n_folds)
        else:
            if is_regression:
                cv = KFold(n_splits=n_folds, shuffle=True, random_state=42)
            else:
                n_classes = len(y.unique())
                min_class = int(y.value_counts().min())
                n_folds = max(2, min(5, min_class))
                cv = StratifiedKFold(n_splits=n_folds, shuffle=True, random_state=42)

        if model_name in self.adapter_registry and model_name not in HPO_SPACES:
            return self._train_adapter_with_cv(X, y, model_name, cv, n_folds)

        space = HPO_SPACES[model_name]
        if model_name == "CatBoost":
            from backend.brain.v5.plan_b_config import get_plan_b_config
            plan_b_cfg = get_plan_b_config()
            if plan_b_cfg.ml_device == "cpu":
                space = dict(space)
                space["depth"] = ("int", 3, 6)
                space["iterations"] = ("int", 100, 250)

        if OPTUNA_AVAILABLE:
            return self._optuna_hpo(
                X, y, model_name, space, hypothesis, cv, n_folds, target_metric, n_trials=n_trials
            )
        else:
            return self._fallback_hpo(
                X, y, model_name, hypothesis, cv, n_folds
            )

    def _train_adapter_with_cv(
        self,
        X: pd.DataFrame,
        y: pd.Series,
        model_name: str,
        cv: Any,
        n_folds: int,
    ) -> dict[str, Any]:
        """Fold-isolated OOF training for external adapters."""
        adapter = self.adapter_registry.get(model_name)
        if adapter is None or not adapter.is_available():
            return {"status": "failed", "val_score": None, "failure_mode": "adapter_unavailable"}

        from backend.brain.v5.external_adapter import TaskType, SchemaProfile
        control_cols = {"_row_id", "_exclude_from_oof", "_sample_weight"}
        clean_X = X.drop(columns=[c for c in control_cols if c in X.columns], errors="ignore").copy()

        t_type = TaskType.REGRESSION if y.nunique() > 20 else TaskType.BINARY if y.nunique() == 2 else TaskType.MULTICLASS
        num_c = len(clean_X.select_dtypes(include="number").columns)
        cat_c = len(clean_X.select_dtypes(exclude="number").columns)
        profile = SchemaProfile(n_rows=len(clean_X), n_features=len(clean_X.columns), task_type=t_type, numeric_count=num_c, categorical_count=cat_c)

        validation = adapter.validate_schema(profile)
        if not validation.valid:
            logger.info("[Stage2 Adapter] Skipping adapter '%s': %s", model_name, validation.reason)
            return {
                "status": "failed",
                "val_score": None,
                "failure_mode": "schema_incompatible",
                "model": model_name,
                "n_trials": 0,
            }

        recipe = adapter.create_recipe(profile)
        oof_dict: dict[str, Any] = {}
        fold_scores: list[float] = []
        row_ids = [str(r) for r in (X["_row_id"].values if "_row_id" in X.columns else X.index)]

        for train_idx, val_idx in cv.split(clean_X, y):
            X_tr, X_va = clean_X.iloc[train_idx], clean_X.iloc[val_idx]
            y_tr, y_va = y.iloc[train_idx], y.iloc[val_idx]

            try:
                fitted = adapter.fit_oof(X_tr, y_tr, X_va, y_va, recipe, budget_seconds=30.0)
                preds = adapter.predict(fitted, X_va)
                if hasattr(adapter, "predict_proba") and t_type in (TaskType.BINARY, TaskType.MULTICLASS):
                    probs = adapter.predict_proba(fitted, X_va)
                    if t_type == TaskType.BINARY:
                        val_probs = probs[:, 1] if len(probs.shape) > 1 and probs.shape[1] > 1 else probs
                        for idx_in_val, orig_idx in enumerate(val_idx):
                            oof_dict[row_ids[orig_idx]] = float(val_probs[idx_in_val])
                    else:
                        for idx_in_val, orig_idx in enumerate(val_idx):
                            if hasattr(probs[idx_in_val], "__len__") and len(probs[idx_in_val]) > 1:
                                oof_dict[row_ids[orig_idx]] = [float(v) for v in probs[idx_in_val]]
                            else:
                                oof_dict[row_ids[orig_idx]] = float(probs[idx_in_val])
                else:
                    for idx_in_val, orig_idx in enumerate(val_idx):
                        oof_dict[row_ids[orig_idx]] = float(preds[idx_in_val])

                score = float(np.mean((preds == y_va).astype(float))) if t_type != TaskType.REGRESSION else float(-np.mean((preds - y_va)**2))
                fold_scores.append(score)
            except Exception as exc:
                logger.warning("[Stage2 Adapter] Fold training failed for %s: %s", model_name, exc)
                fold_scores.append(0.0)

        mean_val = float(np.mean(fold_scores)) if fold_scores else 0.0
        std_val = float(np.std(fold_scores)) if fold_scores else 0.0

        logger.info("[Stage2 Adapter] %s completed OOF CV: val_score=%.4f, std=%.4f", model_name, mean_val, std_val)

        pipeline = None
        try:
            fitted_final = adapter.fit_oof(clean_X, y, clean_X, y, recipe, budget_seconds=30.0)
            pipeline = AdapterPipelineWrapper(adapter, fitted_final, feature_cols=list(clean_X.columns))
        except Exception as exc:
            logger.warning("[Stage2 Adapter] Final full dataset fit failed for %s: %s", model_name, exc)

        if pipeline is None:
            return {
                "model": model_name,
                "params": recipe.model_params,
                "val_score": None,
                "val_std": None,
                "failure_mode": "final_fit_failed",
                "n_trials": 1,
            }

        is_complete = bool(oof_dict) and len(oof_dict) == len(row_ids)
        return {
            "model": model_name,
            "params": recipe.model_params,
            "val_score": mean_val,
            "val_std": std_val,
            "failure_mode": "none",
            "n_trials": 1,
            "oof_evidence_complete": is_complete,
            "oof_predictions": oof_dict if is_complete else {},
            "adapter": adapter,
            "pipeline": pipeline,
            "feature_cols": list(clean_X.columns),
        }

    def _train_with_agentic_hpo(
        self,
        df: pd.DataFrame,
        target_col: str,
        model_name: str,
        hypothesis: DataHypothesis,
        *,
        fold_assignments: dict[str, int] | None,
        n_folds: int,
        research_callback: Any | None = None,
    ) -> dict[str, Any]:
        """Run the manifest-bound executor and return the legacy result shape."""
        X = df.drop(columns=[target_col]).reset_index(drop=True)
        y = df[target_col].reset_index(drop=True)
        is_regression = (getattr(getattr(self, "metric_policy", None), "task_type", None) == "regression")
        if is_regression:
            y = pd.to_numeric(y, errors="coerce").astype(float)
        elif y.nunique() == 2 and not set(y.unique()).issubset({0, 1}):
            values = sorted(y.unique())
            y = y.map({values[0]: 0, values[1]: 1}).astype(int)
        elif not is_regression and (not pd.api.types.is_numeric_dtype(y) or not set(y.unique()).issubset(set(range(y.nunique())))):
            vals = sorted(y.unique())
            val_map = {val: idx for idx, val in enumerate(vals)}
            y = y.map(val_map).astype(int)
        if fold_assignments is not None:
            row_ids = X["_row_id"] if "_row_id" in X.columns else pd.Series([str(i) for i in X.index])
            cv = PrecomputedFoldSplitter(fold_assignments, row_ids, n_folds)
        else:
            minimum = int(y.value_counts().min()) if self.metric_policy.task_type != "regression" else n_folds
            folds = max(2, min(n_folds, minimum))
            if self.metric_policy.task_type == "regression":
                from sklearn.model_selection import KFold
                cv = KFold(n_splits=folds, shuffle=True, random_state=self.hpo_execution_config.seed)
            else:
                cv = StratifiedKFold(n_splits=folds, shuffle=True, random_state=self.hpo_execution_config.seed)
        recipe_fingerprint = canonical_fingerprint({
            "model": model_name,
            "instructions": getattr(hypothesis, "data_instructions", {}),
            "metric_policy": self.metric_policy.to_dict(),
            "manifest_id": self.benchmark_manifest_id,
        })
        executor = AgentGuidedHPOExecutor(self.run_dir, self.hpo_execution_config, ledger=self.experiment_ledger)
        result = executor.run(
            manifest_id=self.benchmark_manifest_id or "unbound",
            family=model_name,
            recipe_fingerprint=recipe_fingerprint,
            X=X,
            y=y,
            cv=cv,
            policy=self.metric_policy,
            build_pipeline=lambda family, params, frame, recipe_overrides=None: self._build_pipeline(
                family,
                params,
                replace(
                    hypothesis,
                    data_instructions={
                        **(hypothesis.data_instructions or {}),
                        **(recipe_overrides or {}),
                    },
                ),
                frame,
            ),
            research_callback=research_callback,
            bagged_oof_enabled=self.bagged_oof_enabled,
            bagged_oof_n_seeds=self.bagged_oof_n_seeds,
        )
        result["feature_plan"] = dict(hypothesis.data_instructions or {})
        return result

    def _build_pipeline(
        self,
        model_name: str,
        params: dict[str, Any],
        hypothesis: DataHypothesis,
        X_df: pd.DataFrame,
    ) -> Any:
        from backend.brain.v5.data_transforms import NativeCategoricalPreprocessor, FeatureNameSanitizer, build_pipeline_steps
        from imblearn.pipeline import Pipeline as ImblearnPipeline

        control_cols = {"_row_id", "_exclude_from_oof", "_sample_weight"}
        numeric_cols = [c for c in X_df.select_dtypes(include="number").columns if c not in control_cols]
        categorical_cols = [c for c in X_df.select_dtypes(exclude="number").columns if c not in control_cols]

        native_catboost = (
            model_name == "CatBoost"
            and bool(categorical_cols)
            and str(hypothesis.data_instructions.get("balancing", "none")).lower() == "none"
        )
        estimator = self._build_model(
            model_name,
            params,
            hypothesis,
            categorical_cols=categorical_cols if native_catboost else None,
        )

        if native_catboost:
            return ImblearnPipeline([
                (
                    "native_categorical_preprocessor",
                    NativeCategoricalPreprocessor(
                        numeric_cols=numeric_cols,
                        categorical_cols=categorical_cols,
                    ),
                ),
                ("sanitize_feature_names", FeatureNameSanitizer()),
                ("estimator", estimator),
            ])

        plan_dict = dict(hypothesis.data_instructions or {})
        is_regression = (getattr(getattr(self, "metric_policy", None), "task_type", None) == "regression")
        if is_regression:
            plan_dict["balancing"] = "none"
            plan_dict["task_type"] = "regression"
            plan_dict["is_regression"] = True

        steps = build_pipeline_steps(
            plan_dict,
            numeric_cols=numeric_cols,
            categorical_cols=categorical_cols,
            target_col="",
            n_samples=len(X_df),
        )
        steps.append(("estimator", estimator))
        return ImblearnPipeline(steps)

    def _optuna_hpo(
        self,
        X: pd.DataFrame,
        y: pd.Series,
        model_name: str,
        space: dict[str, tuple],
        hypothesis: DataHypothesis,
        cv: Any,
        n_folds: int,
        target_metric: float,
        n_trials: int | None = None,
    ) -> dict[str, Any]:
        """Run Optuna HPO with correct log-scale params."""
        import inspect

        sample_weight = X.get("_sample_weight", None)
        max_trials = n_trials or _DEVELOPMENT_OOF_POLICY["maximum_trials"]

        def objective(trial: optuna.Trial) -> float:
            if self.deadline_ts is not None and time.time() >= self.deadline_ts:
                raise optuna.TrialPruned("Deadline reached during HPO trial")

            params: dict[str, Any] = {}
            for param_name, spec in space.items():
                if spec[0] == "float_log":
                    params[param_name] = trial.suggest_float(
                        param_name, spec[1], spec[2], log=True
                    )
                elif spec[0] == "float":
                    params[param_name] = trial.suggest_float(
                        param_name, spec[1], spec[2]
                    )
                elif spec[0] == "int":
                    params[param_name] = trial.suggest_int(
                        param_name, spec[1], spec[2]
                    )
                elif spec[0] == "categorical":
                    params[param_name] = trial.suggest_categorical(
                        param_name, spec[1]
                    )

            from backend.brain.v5.model_capability_profile import validate_hyperparameters
            clean_params = validate_hyperparameters(model_name, params)
            pipeline = self._build_pipeline(model_name, clean_params, hypothesis, X)

            try:
                estimator = pipeline.named_steps["estimator"]
                fp = {}
                fp.update(
                    _estimator_weight_fit_params(pipeline, estimator, sample_weight, context="CV")
                )
                _assert_no_double_correction(pipeline, fp, context="CV")

                scores = cross_val_score(
                    pipeline,
                    X,
                    y,
                    cv=cv,
                    scoring=self._get_cv_scorer(),
                    n_jobs=1,
                    error_score=0.0,
                    params=fp if fp else None,
                )
                mean_score = float(scores.mean())
                std_score = float(scores.std())
                trial.set_user_attr("val_std", std_score)
                logger.info(
                    "[Stage2] %s trial %d finished: score=%.4f (std=%.4f)",
                    model_name,
                    trial.number,
                    mean_score,
                    std_score,
                )
                return mean_score
            except Exception as exc:
                logger.warning(
                    "[Stage2] Optuna trial %d failed for %s: %s",
                    trial.number,
                    model_name,
                    exc,
                )
                return 0.0

        # Create study with warm-start
        study = optuna.create_study(
            direction="maximize",
            sampler=optuna.samplers.TPESampler(seed=42),
            pruner=optuna.pruners.MedianPruner(n_warmup_steps=5),
        )
        if model_name in WARM_STARTS:
            study.enqueue_trial(WARM_STARTS[model_name])

        completion: dict[str, str | None] = {"reason": None}

        def development_oof_completion_callback(study: optuna.Study, trial: optuna.Trial) -> None:
            """Stop only on committed budget or observed diminishing returns."""
            if self.deadline_ts is not None and time.time() >= self.deadline_ts:
                completion["reason"] = "DEADLINE_EXCEEDED"
                completion["limit"] = "deadline_ts"
                study.stop()
                return

            scores = [
                float(candidate.value) for candidate in study.trials
                if candidate.state == optuna.trial.TrialState.COMPLETE
                and isinstance(candidate.value, (int, float)) and math.isfinite(candidate.value)
            ]
            if len(scores) < _DEVELOPMENT_OOF_POLICY["minimum_trials"]:
                return
            if len(scores) >= max_trials:
                completion["reason"] = "BUDGET_EXHAUSTED"
                completion["limit"] = f"maximum_trials={max_trials}"
                study.stop()
                return
            patience = _DEVELOPMENT_OOF_POLICY["patience"]
            if len(scores) >= _DEVELOPMENT_OOF_POLICY["minimum_trials"] + patience:
                historical_best = max(scores[:-patience])
                recent_best = max(scores[-patience:])
                if recent_best <= historical_best + _DEVELOPMENT_OOF_POLICY["minimum_improvement"]:
                    completion["reason"] = "OOF_DIMINISHING_RETURNS"
                    study.stop()

        # The wall-clock limit is bound to a name so the terminal reason can
        # distinguish TIMED_OUT from CAMPAIGN_COMPLETED.
        timeout_seconds = 1200
        if self.deadline_ts is not None:
            time_left = max(5.0, self.deadline_ts - time.time())
            timeout_seconds = min(timeout_seconds, time_left)

        study.optimize(
            objective,
            n_trials=max_trials,
            timeout=timeout_seconds,
            callbacks=[development_oof_completion_callback],
        )



        # Check all trials in the study to find smallest qualifying trial
        qualified_trials = []
        for t in study.trials:
            if t.state == optuna.trial.TrialState.COMPLETE:
                val_score = t.value
                val_std = t.user_attrs.get("val_std", 0.0)
                if val_score is not None:
                    qualified_trials.append(t)

        if qualified_trials:
            # ⛔ A trial that cannot be fitted is NOT a large trial.  This previously returned
            # a fixed sentinel (999999999) for every failure, so when EVERY trial failed they
            # all compared equal, `min` tie-broke to the first, and the log announced
            # "Selected trial 0 with smallest size" -- a success message satisfiable with zero
            # working models.  Observed deterministically across two production runs: 8
            # qualified trials, none fittable, trial 0 "selected" carrying the enqueued
            # default params, then an unattributable "All the 5 fits failed" downstream.
            # Failures are now separated from sizes instead of being encoded as one.
            trial_sizes: dict[int, int] = {}
            fit_failures: dict[int, str] = {}
            for trial in qualified_trials:
                try:
                    pipe = self._build_pipeline(model_name, trial.params, hypothesis, X)
                    _fit_params = _estimator_weight_fit_params(
                        pipe, pipe.named_steps["estimator"], sample_weight, context="HPO"
                    )
                    _assert_no_double_correction(pipe, _fit_params, context="HPO")
                    pipe.fit(X, y, **_fit_params)
                    trial_sizes[trial.number] = get_deployable_size(pipe)
                except Exception as exc:
                    fit_failures[trial.number] = f"{type(exc).__name__}: {exc}"[:300]

            fittable = [t for t in qualified_trials if t.number in trial_sizes]

            if not fittable:
                # Report the CAUSE, not just the fact.  The distinct reasons are the only
                # thing that makes this diagnosable, and they were being discarded.
                distinct = sorted({reason for reason in fit_failures.values()})
                # ⛔ Emit each reason on its OWN log record first.  The terminal handler
                # truncates the single outcome line, which swallowed this exact text at
                # "Cat" and cost a whole production run to discover (T-071).  A cause that
                # only exists inside an exception message is a cause you may not get to read.
                for idx, reason in enumerate(distinct, 1):
                    logger.error(
                        "[Stage2 HPO] no-viable-candidate reason %d/%d: %s",
                        idx, len(distinct), reason,
                    )
                raise ValueError(
                    f"[Stage2 HPO] No viable candidate: all {len(qualified_trials)} qualified "
                    f"trials for '{model_name}' failed to fit on {X.shape[1]} features / "
                    f"{X.shape[0]} rows. This is not a model-selection outcome. "
                    f"Distinct failure reasons ({len(distinct)}): " + " | ".join(distinct[:5])
                )

            best_trial = min(fittable, key=lambda t: trial_sizes[t.number])
            best_params = best_trial.params
            logger.info(
                "[Stage2 HPO] %d/%d qualified trials fittable (%d failed to fit). "
                "Selected trial %d with smallest size (params: %s)",
                len(fittable), len(qualified_trials), len(fit_failures),
                best_trial.number, str(best_params),
            )
            if fit_failures:
                logger.warning(
                    "[Stage2 HPO] %d trial(s) failed to fit and were excluded from selection; "
                    "first reason: %s",
                    len(fit_failures), next(iter(fit_failures.values())),
                )
        else:
            best_params = study.best_params

        # Re-score best model with proper CV and generate OOF predictions
        best_pipeline = self._build_pipeline(model_name, best_params, hypothesis, X)
        
        estimator = best_pipeline.named_steps["estimator"]
        fp = {}
        fp.update(
            _estimator_weight_fit_params(best_pipeline, estimator, sample_weight, context="rescore")
        )
        _assert_no_double_correction(best_pipeline, fp, context="rescore")

        scores = cross_val_score(
            best_pipeline,
            X,
            y,
            cv=cv,
            scoring=self._get_cv_scorer(),
            n_jobs=1,
            error_score=0.0,
            params=fp if fp else None,
        )

        val_score = float(scores.mean())

        # Generate OOF predictions
        oof_preds_dict = {}
        try:
            is_class = hasattr(best_pipeline.named_steps["estimator"], "predict_proba")
            if is_class:
                oof_preds = cross_val_predict(
                    best_pipeline,
                    X,
                    y,
                    cv=cv,
                    method="predict_proba",
                    n_jobs=1,
                    params=fp if fp else None,
                )
                row_ids = X["_row_id"].values if "_row_id" in X.columns else df.index.astype(str)
                for i, r_id in enumerate(row_ids):
                    if len(oof_preds.shape) > 1 and oof_preds.shape[1] > 1:
                        oof_preds_dict[r_id] = oof_preds[i].tolist()
                    else:
                        oof_preds_dict[r_id] = float(oof_preds[i])
            else:
                oof_preds = cross_val_predict(
                    best_pipeline,
                    X,
                    y,
                    cv=cv,
                    n_jobs=1,
                    params=fp if fp else None,
                )
                row_ids = X["_row_id"].values if "_row_id" in X.columns else df.index.astype(str)
                for i, r_id in enumerate(row_ids):
                    oof_preds_dict[r_id] = float(oof_preds[i])
        except Exception as exc:
            logger.warning("[Stage2] Failed to compute OOF predictions: %s", exc)

        # Fit final pipeline on all training data
        _fit_params = _estimator_weight_fit_params(
            best_pipeline, estimator, sample_weight, context="final fit"
        )
        _assert_no_double_correction(best_pipeline, _fit_params, context="final fit")
        best_pipeline.fit(X, y, **_fit_params)

        # Serialize final pipeline to disk immediately
        try:
            import joblib
            from pathlib import Path
            models_dir = Path(self.run_dir) / "models"
            models_dir.mkdir(parents=True, exist_ok=True)
            model_path = models_dir / f"candidate_{hypothesis.iteration}_{model_name}.joblib"
            joblib.dump(best_pipeline, model_path)
            logger.info("[Stage2 HPO] Saved final fitted model pipeline to %s", model_path)
        except Exception as exc:
            logger.warning("[Stage2 HPO] Failed to save candidate model to disk: %s", exc)

        prev_scores = [a.get("score", 0.0) for a in hypothesis.previous_attempts if a.get("model") == model_name]
        if prev_scores and val_score <= max(prev_scores) + 0.002:
            failure_mode = "repeated_plateau"
        else:
            failure_mode = "below_target"

        return {
            "model": model_name,
            "params": study.best_params,
            "val_score": val_score,
            "val_std": float(scores.std()),
            "failure_mode": failure_mode,
            "n_trials": len(study.trials),
            "oof_evidence_complete": bool(oof_preds_dict) and (
                completion["reason"] is not None
                or len(study.trials) >= _DEVELOPMENT_OOF_POLICY["maximum_trials"]
            ),
            "oof_completion_reason": completion["reason"] or _terminal_reason_for(study, timeout_seconds),
                "oof_completion_limit": completion.get("limit"),
            "oof_predictions": oof_preds_dict,
            "pipeline": best_pipeline,
        }

    def _fallback_hpo(
        self,
        X: pd.DataFrame,
        y: pd.Series,
        model_name: str,
        hypothesis: DataHypothesis,
        cv: Any,
        n_folds: int,
    ) -> dict[str, Any]:
        """Fallback when Optuna is not available."""
        import inspect

        sample_weight = X.get("_sample_weight", None)
        params = WARM_STARTS.get(model_name, {})
        best_pipeline = self._build_pipeline(model_name, params, hypothesis, X)
        
        estimator = best_pipeline.named_steps["estimator"]
        fp = {}
        fp.update(
            _estimator_weight_fit_params(best_pipeline, estimator, sample_weight, context="rescore")
        )
        _assert_no_double_correction(best_pipeline, fp, context="rescore")

        try:
            scores = cross_val_score(
                best_pipeline,
                X,
                y,
                cv=cv,
                scoring=self._get_cv_scorer(),
                n_jobs=1,
                error_score=0.0,
                params=fp if fp else None,
            )
            val_score = float(scores.mean())
            val_std = float(scores.std())
        except Exception as exc:
            logger.warning(
                "[Stage2] Fallback HPO failed for %s: %s", model_name, exc
            )
            val_score = 0.0
            val_std = 0.0

        # Generate OOF predictions
        oof_preds_dict = {}
        try:
            is_class = hasattr(best_pipeline.named_steps["estimator"], "predict_proba")
            if is_class:
                oof_preds = cross_val_predict(
                    best_pipeline,
                    X,
                    y,
                    cv=cv,
                    method="predict_proba",
                    n_jobs=1,
                    params=fp if fp else None,
                )
                row_ids = X["_row_id"].values if "_row_id" in X.columns else df.index.astype(str)
                for i, r_id in enumerate(row_ids):
                    if len(oof_preds.shape) > 1 and oof_preds.shape[1] > 1:
                        oof_preds_dict[r_id] = oof_preds[i].tolist()
                    else:
                        oof_preds_dict[r_id] = float(oof_preds[i])
            else:
                oof_preds = cross_val_predict(
                    best_pipeline,
                    X,
                    y,
                    cv=cv,
                    n_jobs=1,
                    params=fp if fp else None,
                )
                row_ids = X["_row_id"].values if "_row_id" in X.columns else df.index.astype(str)
                for i, r_id in enumerate(row_ids):
                    oof_preds_dict[r_id] = float(oof_preds[i])
        except Exception as exc:
            logger.warning("[Stage2] Failed to compute OOF predictions: %s", exc)

        # Fit final pipeline on all training data
        _fit_params = _estimator_weight_fit_params(
            best_pipeline, estimator, sample_weight, context="final fit"
        )
        _assert_no_double_correction(best_pipeline, _fit_params, context="final fit")
        best_pipeline.fit(X, y, **_fit_params)

        # Serialize final pipeline to disk immediately
        try:
            import joblib
            from pathlib import Path
            models_dir = Path(self.run_dir) / "models"
            models_dir.mkdir(parents=True, exist_ok=True)
            model_path = models_dir / f"candidate_{hypothesis.iteration}_{model_name}.joblib"
            joblib.dump(best_pipeline, model_path)
            logger.info("[Stage2 Fallback] Saved final fitted model pipeline to %s", model_path)
        except Exception as exc:
            logger.warning("[Stage2 Fallback] Failed to save candidate model to disk: %s", exc)

        return {
            "model": model_name,
            "params": params,
            "val_score": val_score,
            "val_std": val_std,
            "failure_mode": (
                "plateau" if val_score < 0.80 else "below_target"
            ),
            "n_trials": 1,
            "oof_predictions": oof_preds_dict,
            "pipeline": best_pipeline,
        }

    def _build_model(
        self,
        name: str,
        params: dict[str, Any],
        hypothesis: DataHypothesis,
        categorical_cols: list[str] | None = None,
    ) -> Any:
        """Build a model instance from name and params."""
        use_class_weight = hypothesis.data_instructions.get(
            "use_class_weight", False
        )
        cw = "balanced" if use_class_weight else None

        import time
        hpo_cfg = getattr(self, "hpo_execution_config", None)
        run_seed = params.pop("random_state", None) or getattr(hpo_cfg, "seed", None) or int(time.time() * 1000) % 100000

        try:
            import torch
            cuda_available = torch.cuda.is_available()
        except Exception:
            cuda_available = False

        from backend.brain.v5.plan_b_config import get_plan_b_config
        plan_b_cfg = get_plan_b_config()
        cpu_threads = plan_b_cfg.get_cpu_thread_budget()
        use_gpu_for_ml = (plan_b_cfg.ml_device == "gpu") and cuda_available

        is_regression = (getattr(getattr(self, "metric_policy", None), "task_type", None) == "regression")

        if name == "XGBoost":
            xgb_params = dict(params)
            if use_gpu_for_ml:
                xgb_params.setdefault("tree_method", "hist")
                xgb_params.setdefault("device", "cuda")
            else:
                xgb_params.setdefault("tree_method", "hist")
                xgb_params.setdefault("device", "cpu")
                xgb_params.setdefault("n_jobs", cpu_threads)
            if is_regression:
                from xgboost import XGBRegressor
                return XGBRegressor(**xgb_params, random_state=run_seed, verbosity=0)
            else:
                from xgboost import XGBClassifier
                return XGBClassifier(**xgb_params, random_state=run_seed, verbosity=0)
        elif name == "LightGBM":
            lgb_params = dict(params)
            lgb_params.setdefault("n_jobs", cpu_threads)
            if use_gpu_for_ml:
                lgb_params.setdefault("device_type", "cuda")
            else:
                lgb_params.setdefault("device_type", "cpu")
            if is_regression:
                from lightgbm import LGBMRegressor
                return LGBMRegressor(**lgb_params, random_state=run_seed, verbose=-1)
            else:
                from lightgbm import LGBMClassifier
                return LGBMClassifier(**lgb_params, random_state=run_seed, verbose=-1, class_weight=cw)
        elif name == "CatBoost":
            catboost_options: dict[str, Any] = {
                "random_state": run_seed,
                "verbose": 0,
                "allow_writing_files": False,
                "thread_count": cpu_threads,
            }
            if use_gpu_for_ml:
                catboost_options["task_type"] = "GPU"
            else:
                catboost_options["task_type"] = "CPU"
            if categorical_cols:
                catboost_options["cat_features"] = tuple(categorical_cols)
            if is_regression:
                from catboost import CatBoostRegressor
                return CatBoostRegressor(**params, **catboost_options)
            else:
                from catboost import CatBoostClassifier
                if use_class_weight:
                    catboost_options["auto_class_weights"] = "Balanced"
                return CatBoostClassifier(**params, **catboost_options)
        elif name == "RandomForest":
            rf_params = dict(params)
            rf_params.setdefault("n_jobs", cpu_threads)
            if is_regression:
                from sklearn.ensemble import RandomForestRegressor
                return RandomForestRegressor(**rf_params, random_state=run_seed)
            else:
                from sklearn.ensemble import RandomForestClassifier
                return RandomForestClassifier(
                    **rf_params, random_state=run_seed, class_weight=cw
                )
        elif name == "ExtraTrees":
            et_params = dict(params)
            et_params.setdefault("n_jobs", cpu_threads)
            if is_regression:
                from sklearn.ensemble import ExtraTreesRegressor
                return ExtraTreesRegressor(**et_params, random_state=run_seed)
            else:
                from sklearn.ensemble import ExtraTreesClassifier
                return ExtraTreesClassifier(
                    **et_params, random_state=run_seed, class_weight=cw
                )
        elif name == "GradientBoosting":
            if is_regression:
                from sklearn.ensemble import GradientBoostingRegressor
                return GradientBoostingRegressor(**params, random_state=run_seed)
            else:
                from sklearn.ensemble import GradientBoostingClassifier
                return GradientBoostingClassifier(**params, random_state=run_seed)
        elif name == "EBM":
            if is_regression:
                try:
                    from interpret.glassbox import ExplainableBoostingRegressor
                    return ExplainableBoostingRegressor(**params, random_state=run_seed)
                except ImportError:
                    from sklearn.ensemble import HistGradientBoostingRegressor
                    logger.warning("[Stage2] interpret package not found, using HistGradientBoostingRegressor fallback.")
                    return HistGradientBoostingRegressor(random_state=42)
            else:
                try:
                    from interpret.glassbox import ExplainableBoostingClassifier
                    return ExplainableBoostingClassifier(**params, random_state=run_seed)
                except ImportError:
                    from sklearn.ensemble import HistGradientBoostingClassifier
                    logger.warning("[Stage2] interpret package not found, using HistGradientBoostingClassifier fallback.")
                    return HistGradientBoostingClassifier(random_state=42)
        elif name == "RegularizedLinear":
            if is_regression:
                from sklearn.linear_model import ElasticNetCV
                return ElasticNetCV(
                    cv=3,
                    l1_ratio=params.get("l1_ratio", 0.5),
                    max_iter=500,
                    random_state=42,
                )
            else:
                from sklearn.linear_model import LogisticRegressionCV
                return LogisticRegressionCV(
                    Cs=5,
                    cv=3,
                    penalty="elasticnet",
                    solver="saga",
                    l1_ratios=[params.get("l1_ratio", 0.5)],
                    max_iter=500,
                    random_state=42,
                    class_weight=cw,
                )
        else:
            if is_regression:
                from sklearn.ensemble import RandomForestRegressor
                logger.warning(
                    "[Stage2] Unknown model %s, falling back to RandomForestRegressor",
                    name,
                )
                return RandomForestRegressor(random_state=42)
            else:
                from sklearn.ensemble import RandomForestClassifier
                logger.warning(
                    "[Stage2] Unknown model %s, falling back to RandomForestClassifier",
                    name,
                )
                return RandomForestClassifier(
                    random_state=42, class_weight=cw
                )

    def _build_briefing(
        self,
        df: pd.DataFrame,
        hypo: DataHypothesis,
        target_metric: float,
    ) -> str:
        """Build the shared briefing for all Stage 2 agents."""
        # Retrieve cross-run memories
        from backend.memory.memory_manager import VixanaMemoryManager, aggregate_memories
        history_facts_str = ""
        try:
            mem_mgr = VixanaMemoryManager()
            summary = hypo.data_summary
            task_type = summary.get("task_type", "binary")
            class_ratio = summary.get("imbalance_ratio", 1.0)
            missing_ratio = summary.get("missing_pct", 0.0)
            dominant_issue = summary.get("dominant_issue", "")
            
            # Detect target column name
            target_col = ""
            target_col_candidates = [c for c in df.columns if c not in summary.get("columns", [])]
            if target_col_candidates:
                target_col = target_col_candidates[0]
            
            num_numeric = sum(1 for col in df.columns if col != target_col and pd.api.types.is_numeric_dtype(df[col]))
            num_categorical = sum(1 for col in df.columns if col != target_col and not pd.api.types.is_numeric_dtype(df[col]))
            
            similar_runs = mem_mgr.retrieve_similar_runs(
                rows=df.shape[0],
                cols=df.shape[1] - 1,
                task_type=task_type,
                class_ratio=class_ratio,
                missing_ratio=missing_ratio,
                num_numeric=num_numeric,
                num_categorical=num_categorical,
                dominant_issue=dominant_issue,
                schema_version="2.0"
            )
            facts_list = aggregate_memories(similar_runs)
            if facts_list:
                history_facts_str = "\n".join(f"  - {f}" for f in facts_list)
            else:
                history_facts_str = "  - No matching historical datasets found in cross-run memory."
        except Exception as exc:
            logger.warning("[Stage2] Failed to retrieve cross-run memories: %s", exc)
            history_facts_str = "  - Failed to load cross-run memory database."

        return f"""
STAGE 2 BRIEFING
================
Hypothesis from Stage 1:
{hypo.summarise()}

Current data shape: {df.shape}
Target accuracy: {target_metric}

Cross-Run Historical Memory (Lessons from similar past datasets):
{history_facts_str}

Previous attempts (DO NOT REPEAT): {hypo.previous_attempts[:15]}
"""
