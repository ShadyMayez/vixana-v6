"""V4 Pipeline — The Main Orchestrator.

This replaces the 2,948-line BrainV2Controller with a clean,
experiment-driven loop. ~400 lines.

Flow:
1. Phase 1: Understand (profile → sherlock → baseline)
2. Phase 2: Strategize (LLM plans experiments from baseline errors)
3. Phase 3: Experiment Loop (run → analyze → adapt → repeat)
4. Phase 4: Judge and Export
"""

from __future__ import annotations

import json
import logging
import math
import os
import time
import uuid
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd
from sklearn.model_selection import train_test_split

from backend.agents import (
    apply_balancing_params,
    build_estimator,
    compute_primary_metric,
    compute_metrics,
    CLASSIFICATION_MODELS,
    REGRESSION_MODELS,
)
from backend.llm import get_default_reasoning_model
from backend.awareness import (
    AwarenessMemory,
    AwarenessTrace,
    AgentAwarenessRequest,
    GodSupervisorAwarenessBridge,
    TaskAwarenessGovernor,
    build_big_awareness_board,
    build_coding_agent_status,
    build_god_supervisor_decision,
    build_stage3_action_plan,
    build_team_consensus,
    build_team_proposals,
    build_evidence_from_candidate_result,
    run_local_agent_awareness_check,
)
from backend.agents.feature_engineer import FeatureEngineer
from backend.agents.knowledge_registry import KnowledgeRegistry
from backend.agents.skill_injector import SkillInjector
from backend.agents.sherlock_agent import SherlockAgent
from backend.agents.target_guard import TargetGuard
from backend.evaluation.threshold_optimizer import ThresholdOptimizer

from backend.brain.v4.experiment import (
    Experiment,
    ExperimentQueue,
    ExperimentResult,
    ExperimentSource,
    ExperimentStatus,
    V4RunState,
)
from backend.brain.v4.capability_brief import build_agent_capability_brief
from backend.brain.v4.experiment_templates import (
    ExperimentTemplate,
    get_template,
    resolve_degraded_template,
    resolve_template_for_model,
    template_dispatcher_enabled,
)
from backend.brain.v4.data_intake import (
    DataIntakeResult,
    build_dependency_capability_report,
    run_v4_data_intake,
)
from backend.brain.v4.ollama_brain import OllamaBrain
from backend.brain.v4.preprocessing_dispatcher import (
    PreparedBranch,
    V4PreprocessingDispatcher,
    build_legacy_shared_features,
)
from backend.brain.v4.quick_baseline import QuickBaseline
from backend.brain.v4.strategist_agent import StrategistAgent
from backend.brain.v4.template_selector import select_experiment_templates
from backend.brain.v4.analyst_agent import AnalystAgent
from backend.brain.v4.adapt_agent import AdaptAgent
from backend.brain.v4.escalation_agent import EscalationAgent
from backend.brain.v4.judge_agent import JudgeAgent, JudgeVerdict
from backend.brain.v4.run_memory import RunMemory
from backend.brain.v4.hpo_search import run_hpo, get_hpo_space
from backend.brain.evidence_ledger import audit_v4_evidence_ledger
from backend.brain.hpo_evidence import make_hpo_evidence, summarize_hpo_history

# V5 components
from backend.brain.hpo_ledger import HPOLedger
from backend.brain.v4.experience_agent import ExperienceAgent, BranchConfig
from backend.brain.v4.balancing_layer import BalancingLayerDecider, BalancingDecision
from backend.brain.v4.debate_agent import DebateAgent, DebateVerdict
from backend.brain.v4.search_agent import SearchAgent
from backend.brain.v4.best_model_keeper import BestModelKeeper

logger = logging.getLogger(__name__)

DEFAULT_MAX_ROUNDS = 12
ESCALATION_THRESHOLD = 3  # rounds without improvement before escalation
IMPROVEMENT_THRESHOLD = 0.002  # minimum delta to count as "improvement"
PROTECTED_DOMAIN_RETRY_ORDER = (
    "position_relative_composite_only",
    "missingness_position_interaction",
    "subgroup_error_slice_retry",
    "domain_tree_boosted_retry",
)
PROTECTED_DOMAIN_HPO_RETRIES = {"subgroup_error_slice_retry", "domain_tree_boosted_retry"}


def _is_model_available(model_name: str, task_type: str) -> bool:
    """Check if a model class is actually installed (not None)."""
    registry = CLASSIFICATION_MODELS if task_type == "classification" else REGRESSION_MODELS
    cls = registry.get(model_name)
    return cls is not None


def _available_models(task_type: str) -> list[str]:
    """Return list of model names that are actually installed."""
    registry = CLASSIFICATION_MODELS if task_type == "classification" else REGRESSION_MODELS
    return [name for name, cls in registry.items() if cls is not None]


def _flatten_hpo_space(hpo_space: dict[str, Any]) -> dict[str, Any]:
    """Convert HPO range dicts to midpoint values for initial params.

    hpo_space may contain entries like {"low": 0.01, "high": 10.0, "log": True}.
    We extract a reasonable default value from these ranges.
    """
    flat: dict[str, Any] = {}
    for key, value in hpo_space.items():
        if isinstance(value, dict) and "low" in value and "high" in value:
            low, high = float(value["low"]), float(value["high"])
            if value.get("log"):
                flat[key] = (low * high) ** 0.5  # geometric mean for log-scale
            else:
                flat[key] = (low + high) / 2  # arithmetic mean
        else:
            flat[key] = value
    return flat


class V4Pipeline:
    """Experiment-driven ML pipeline. Works like a real ML engineer."""

    def __init__(
        self,
        ollama_url: str = "http://127.0.0.1:11434/api/generate",
        model_name: str | None = None,
        max_rounds: int = DEFAULT_MAX_ROUNDS,
        output_dir: str = "",
    ) -> None:
        self.ollama_url = ollama_url
        self.model_name = model_name or get_default_reasoning_model()
        self.max_rounds = max_rounds
        self.output_dir = output_dir

        # Shared LLM brain for all agents
        self.brain = OllamaBrain(
            model_name=self.model_name,
            ollama_url=ollama_url,
        )

        # Agents
        self.strategist = StrategistAgent(brain=self.brain)
        self.analyst = AnalystAgent(brain=self.brain)
        self.adapt = AdaptAgent(brain=self.brain)
        self.escalation = EscalationAgent(brain=self.brain)
        self.judge = JudgeAgent(brain=self.brain)

        # V5 agents
        self.experience = ExperienceAgent(brain=self.brain)
        self.balancing_layer = BalancingLayerDecider()
        self.debate = DebateAgent(brain=self.brain)
        self.search = SearchAgent()

        # Tools (reused from existing codebase)
        self.feature_engineer = FeatureEngineer()
        _backend_dir = Path(__file__).resolve().parent.parent.parent
        self.knowledge_registry = KnowledgeRegistry(_backend_dir)
        self.skill_injector = SkillInjector(_backend_dir / "skills")
        self.sherlock = SherlockAgent(
            knowledge_registry=self.knowledge_registry,
            ollama_url=ollama_url,
            model_name=self.model_name,
        )
        self.memory = RunMemory()
        self.awareness_governor = TaskAwarenessGovernor()
        self.awareness_bridge = GodSupervisorAwarenessBridge()

    def run(
        self,
        csv_path: str,
        target_col: str,
        target_score: float = 0.9,
        task_type: str | None = None,
        metric_name: str = "accuracy",
        status_callback: Any = None,
        **kwargs: Any,
    ) -> dict[str, Any]:
        """Execute the full V4 pipeline.

        Args:
            csv_path: Path to input CSV.
            target_col: Target column name.
            target_score: Goal metric value.
            task_type: Override task type detection.
            metric_name: Primary metric name.

        Returns:
            Run summary dict with scores, model info, and trace.
        """
        run_id = f"v4_{uuid.uuid4().hex[:8]}"
        logger.info("=" * 60)
        logger.info("V4 Pipeline starting: run_id=%s, target=%s, goal=%.4f", run_id, target_col, target_score)
        logger.info("=" * 60)

        # Setup run directory
        run_dir = self._setup_run_dir(run_id)

        # ── V5: HPO Ledger (one per run) ─────────────────────────────
        ledger = HPOLedger(run_dir)
        keeper = BestModelKeeper(run_dir, run_id)

        # ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
        # PHASE 1: UNDERSTAND
        # ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
        logger.info("Phase 1: Understanding the data...")

        df = pd.read_csv(csv_path)
        logger.info("Loaded %d rows × %d cols from %s", len(df), len(df.columns), csv_path)

        intake = run_v4_data_intake(df, target_col, run_dir, requested_task_type=task_type)
        dependency_report = build_dependency_capability_report(run_dir)
        if intake.blocked:
            return self._finalize_blocked_before_training(
                run_id=run_id,
                run_dir=run_dir,
                target_col=target_col,
                target_score=target_score,
                metric_name=metric_name,
                intake=intake,
                status_callback=status_callback,
            )
        df = intake.cleaned_df

        # Sherlock observe + reason
        clues = self.sherlock.observe(df, target_col)
        deduction = self.sherlock.reason(clues)

        detected_task = self._task_type_from_subtype(intake.task_subtype, task_type or clues.get("task_type_guess", "classification"))
        # Normalize task_type to "classification" or "regression"
        if "classification" in detected_task:
            detected_task = "classification"
        elif detected_task in {"regression", "forecasting"}:
            detected_task = "regression"

        profile = {
            "n_rows": clues["n_rows"],
            "n_cols": clues["n_cols"],
            "task_type": detected_task,
            "imbalance_ratio": clues.get("imbalance_ratio", 1.0),
            "high_cardinality_cols": clues.get("high_cardinality_cols", []),
            "missing_pct_summary": self._missing_summary(clues.get("missing_pct", {})),
            "risk_flags": deduction.get("data_pathologies", []),
            "target_score": target_score,
            "task_subtype": intake.task_subtype,
            "data_intake_status": intake.target_status,
            "target_repair_applied": intake.repair_applied,
            "rows_before_intake": intake.rows_before,
            "rows_after_intake": intake.rows_after,
        }
        if intake.repair_applied:
            profile["risk_flags"] = list(profile.get("risk_flags", [])) + ["target_semantics_repaired"]

        # Early domain detection for feature engineering
        physics_hint = self._physics_kb_hint(profile, clues, deduction)
        profile["sports_combine_signals"] = bool(physics_hint.get("sports_combine_signals", False))
        profile["domain"] = physics_hint.get("domain", "unknown")

        # Initialize run state
        state = V4RunState(
            run_id=run_id,
            target_col=target_col,
            target_score=target_score,
            task_type=detected_task,
            task_subtype=intake.task_subtype,
            metric_name=metric_name,
            max_rounds=self.max_rounds,
            profile=profile,
            sherlock_clues=clues,
            sherlock_deduction=deduction,
            data_intake=intake.to_contract(),
            run_dir=run_dir,
        )
        state.push_message(
            "DataIntake",
            f"{intake.target_status}; task={intake.task_subtype}; rows {intake.rows_before}->{intake.rows_after}"
        )
        state.append_trace("data_intake_complete", data_intake=intake.to_contract())
        state.push_message("Sherlock", f"Dataset: {clues['n_rows']} rows, {clues['n_cols']} cols")
        state.push_message("Sherlock", f"Task: {detected_task}, Imbalance: {profile['imbalance_ratio']:.1f}:1")
        state.append_trace("phase1_complete", profile=profile)

        # ── V5: Experience Agent reads ledger, produces BranchConfig ──
        branch_config = self.experience.read_ledger(ledger, run_id, profile)
        if branch_config.blocked_branches or branch_config.blocked_balancing:
            state.push_message(
                "ExperienceAgent",
                f"BranchConfig: blocked_branches={branch_config.blocked_branches}, "
                f"preferred_balancing={branch_config.preferred_balancing}"
            )

        # ── V5: Balancing Layer decides default balancing for Stage 1 ─
        balancing_decision = self.balancing_layer.decide(profile, clues, branch_config)
        profile["s1_default_balancing"] = balancing_decision.strategy
        state.push_message(
            "BalancingLayer",
            f"Default balancing: {balancing_decision.strategy} ({balancing_decision.reason[:80]})"
        )
        state.append_trace(
            "balancing_layer_complete",
            strategy=balancing_decision.strategy,
            reason=balancing_decision.reason,
        )
        if status_callback:
            status_callback(
                event="stage_1_data_reasoning",
                current_round=0,
                best_score=0.0,
                best_model="",
                messages=state.agent_messages,
                hpo_status=state.hpo_status,
                hpo_history=state.hpo_history,
                hpo_active_trial=state.hpo_active_trial,
                **self._status_evidence_fields(state),
            )

        # Prepare raw data: split before model-family preprocessing to prevent leakage.
        X_raw, y = self._prepare_data(df, target_col, clues, detected_task)

        # Domain feature engineering (before split to ensure train/val have same columns)
        try:
            from backend.brain.v4.domain_feature_engineer import apply_domain_features
            domain_profile = dict(state.profile)
            domain_profile["missing_pct"] = clues.get("missing_pct", {})
            X_raw = apply_domain_features(X_raw, domain_profile)
            logger.info("Domain features applied: %d columns", len(X_raw.columns))
        except Exception as fe_exc:
            logger.warning("Domain feature engineering failed: %s", fe_exc)

        X_train_raw, X_val_raw, y_train, y_val = self._smart_split(X_raw, y, detected_task)
        dispatcher_clues = dict(clues)
        dispatcher_clues["sports_combine_signals"] = bool(state.profile.get("sports_combine_signals", False))
        dispatcher_enabled = template_dispatcher_enabled() and detected_task == "classification"
        dispatcher = V4PreprocessingDispatcher(
            X_train_raw,
            X_val_raw,
            dispatcher_clues,
            y_train=y_train,
        ) if dispatcher_enabled else None
        X_train, X_val = (
            build_legacy_shared_features(X_train_raw, X_val_raw, clues)
            if not dispatcher_enabled
            else (X_train_raw, X_val_raw)
        )
        logger.info("Split: train=%d, val=%d", len(X_train_raw), len(X_val_raw))

        # Quick baselines
        logger.info("Running quick baselines...")
        baseline_results = QuickBaseline().run(
            X_train,
            y_train,
            X_val,
            y_val,
            detected_task,
            dispatcher=dispatcher,
        )

        for br in baseline_results:
            state.all_results.append(br)
            state.update_best(br)

        state.baseline_score = state.best_score
        state.push_message("Baseline", f"Best baseline: {state.best_model_name} = {state.best_score:.4f}")
        state.append_trace("baselines_complete", best_score=state.best_score, best_model=state.best_model_name)
        logger.info("Best baseline: %s = %.4f", state.best_model_name, state.best_score)
        self._threshold_tune_best_model(
            state,
            X_train,
            y_train,
            X_val,
            y_val,
            run_dir,
            dispatcher=dispatcher,
            X_train_raw=X_train_raw,
            X_val_raw=X_val_raw,
            clues=clues,
        )
        if status_callback:
            status_callback(
                event="stage_1_data_reasoning",
                current_round=0,
                best_score=state.best_score,
                best_model=state.best_model_name,
                messages=state.agent_messages,
                hpo_status=state.hpo_status,
                hpo_history=state.hpo_history,
                hpo_active_trial=state.hpo_active_trial,
                **self._status_evidence_fields(state),
            )

        if state.target_met:
            logger.info("Target already met by baseline! Score: %.4f >= %.4f", state.best_score, target_score)
            # Still run judge
            verdict = self._run_judge(
                state,
                X_train,
                y_train,
                X_val,
                y_val,
                dispatcher=dispatcher,
                X_train_raw=X_train_raw,
                X_val_raw=X_val_raw,
                clues=clues,
            )
            return self._finalize(state, verdict, run_dir, keeper=keeper, ledger=ledger)

        # ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
        # PHASE 2: STRATEGIZE
        # ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
        logger.info("Phase 2: Planning experiments...")

        memory_hints = self.memory.recall_similar(profile)
        awareness_memory = AwarenessMemory(run_dir)
        awareness_trace = AwarenessTrace(run_dir)
        awareness_report = self._run_awareness(
            state=state,
            run_dir=run_dir,
            memory_hints=memory_hints,
            awareness_memory=awareness_memory,
            awareness_trace=awareness_trace,
        )
        selector_profile = self._build_selector_profile(state, clues, deduction)
        skill_hints = self.skill_injector.match_skills(selector_profile)
        kb_hints = self._build_selector_kb_hints(selector_profile, clues, deduction, state)
        template_selection = select_experiment_templates(
            profile=selector_profile,
            clues=clues,
            deduction=deduction,
            awareness=awareness_report,
            dependency_report=dependency_report,
            available_models=_available_models(detected_task),
            skill_hints=skill_hints,
            kb_hints=kb_hints,
        )
        experiments = self.strategist.plan(
            profile=profile,
            clues=clues,
            deduction=deduction,
            baseline_results=baseline_results,
            memory_hints=memory_hints,
            template_selection=template_selection,
            skill_hints=skill_hints,
            kb_hints=kb_hints,
        )

        # ── V5: Debate Agent votes on the experiment queue ────────────
        failed_branches_for_debate = ledger.failed_branches()
        ledger_summary = ledger.summary()
        ledger_has_events = ledger_summary.get("total_events", 0) > 0
        debate_verdict = self.debate.vote(
            experiments=experiments,
            profile=profile,
            clues=clues,
            all_results=state.all_results,
            failed_branches=failed_branches_for_debate,
            ledger_has_events=ledger_has_events,
        )
        experiments = DebateAgent.apply_verdict(experiments, debate_verdict)
        if debate_verdict.blocked_experiments:
            state.push_message(
                "DebateAgent",
                f"Sceptic blocked (deprioritized): {debate_verdict.blocked_experiments} — {debate_verdict.reason[:100]}"
            )
        else:
            state.push_message("DebateAgent", f"Vote passed: {debate_verdict.reason[:100]}")
        # Write debate vote to ledger
        ledger.record_debate_vote(
            run_id=run_id,
            winning_preprocessing=debate_verdict.winning_preprocessing,
            reason=debate_verdict.reason,
            blocked_experiments=debate_verdict.blocked_experiments,
        )
        state.append_trace(
            "debate_vote_complete",
            verdict=debate_verdict.to_dict(),
        )
        experiments = self._filter_experiments_with_awareness(
            state=state,
            experiments=experiments,
            awareness_report=awareness_report,
            agent_name="StrategistAgent",
            agent_role="strategist",
        )

        for exp in experiments:
            self._queue_experiment_if_new(state=state, experiment=exp, agent_label="Strategist")

        state.push_message("Strategist", f"Planned {len(experiments)} experiments")
        state.append_trace(
            "strategy_complete",
            experiment_count=len(experiments),
            template_selection=template_selection.to_dict(),
        )
        capability_brief = build_agent_capability_brief(skill_hints=skill_hints, kb_hints=kb_hints)
        state.profile["agent_capability_brief"] = capability_brief.to_dict()
        state.push_message(
            "TemplateSelector",
            f"Eligible templates: {', '.join(template_selection.priority_order[:4]) or 'none'}",
        )
        state.push_message("Capabilities", capability_brief.summary_line())
        if skill_hints:
            state.push_message("Capabilities", f"Skills: {', '.join(item.get('name', '') for item in skill_hints[:3])}")
        if kb_hints:
            state.push_message("Capabilities", f"KB/Tools: {', '.join(str(item.get('id') or item.get('kind') or item.get('name')) for item in kb_hints[:3])}")
        logger.info("Strategist planned %d experiments", len(experiments))
        if status_callback:
            status_callback(
                event="stage_1_data_reasoning",
                current_round=0,
                best_score=state.best_score,
                best_model=state.best_model_name,
                messages=state.agent_messages,
                queue_info=state.experiment_queue.to_dict(),
                hpo_status=state.hpo_status,
                hpo_history=state.hpo_history,
                hpo_active_trial=state.hpo_active_trial,
                **self._status_evidence_fields(state),
            )

        # ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
        # PHASE 3: EXPERIMENT LOOP
        # ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
        logger.info("Phase 3: Running experiment loop (max %d rounds)...", self.max_rounds)

        round_num = 0
        while round_num < self._loop_round_limit(state):
            round_num += 1
            state.current_round = round_num

            if state.target_met:
                logger.info("Target met at round %d! Score: %.4f", round_num, state.best_score)
                break

            experiment = state.experiment_queue.pop_highest_priority()
            if experiment is None:
                awareness_report = self._run_awareness(
                    state=state,
                    run_dir=run_dir,
                    memory_hints=memory_hints,
                    awareness_memory=awareness_memory,
                    awareness_trace=awareness_trace,
                )
                if self._should_honor_awareness_stop(state, awareness_report):
                    break
                replenished = self._maybe_replenish_goal_loop_queue(
                    state=state,
                    clues=clues,
                    deduction=deduction,
                    awareness_report=awareness_report,
                    dependency_report=dependency_report,
                    X_train=X_train,
                    y_train=y_train,
                    X_val=X_val,
                    y_val=y_val,
                    dispatcher=dispatcher,
                    X_train_raw=X_train_raw,
                    X_val_raw=X_val_raw,
                )
                if replenished:
                    experiment = state.experiment_queue.pop_highest_priority()
                if experiment is None:
                    logger.info("No more experiments in queue. Stopping.")
                    break

            logger.info(
                "Round %d: %s (%s) — reason: %s",
                round_num, experiment.name, experiment.model_name, experiment.reason,
            )
            protected_retry_name = self._protected_retry_name_from_experiment(experiment)
            if protected_retry_name:
                self._ensure_protected_retry_state(state)[protected_retry_name]["status"] = "running"
            state.push_message("Loop", f"Round {round_num}: {experiment.name} ({experiment.model_name})")
            if status_callback:
                status_callback(
                    event="stage_2_modeling",
                    current_round=round_num,
                    best_score=state.best_score,
                    best_model=state.best_model_name,
                    messages=state.agent_messages,
                    queue_info=state.experiment_queue.to_dict(),
                    active_experiment=experiment.name,
                    active_model=experiment.model_name,
                    hpo_status=state.hpo_status,
                    hpo_history=state.hpo_history,
                    hpo_active_trial=state.hpo_active_trial,
                    **self._status_evidence_fields(state),
                )

            # Run the experiment
            previous_best_score = state.best_score
            result = self._run_experiment(
                experiment,
                X_train,
                y_train,
                X_val,
                y_val,
                detected_task,
                profile,
                dispatcher=dispatcher,
                X_train_raw=X_train_raw,
                X_val_raw=X_val_raw,
                clues=clues,
                state=state,
            )
            state.all_results.append(result)
            signature = experiment.signature()
            if signature not in state.seen_experiment_signatures:
                state.seen_experiment_signatures.append(signature)

            if result.status == ExperimentStatus.FAILED:
                logger.warning("Experiment %s FAILED: %s", experiment.name, result.error_message)
                state.rounds_without_improvement += 1
                if status_callback:
                    status_callback(
                        event="stage_2_modeling",
                        current_round=round_num,
                        best_score=state.best_score,
                        best_model=state.best_model_name,
                        messages=state.agent_messages,
                        queue_info=state.experiment_queue.to_dict(),
                        active_model=experiment.model_name,
                        hpo_status=state.hpo_status,
                        hpo_history=state.hpo_history,
                        hpo_active_trial=state.hpo_active_trial,
                        **self._status_evidence_fields(state),
                    )
                continue

            logger.info("Result: %.4f (best so far: %.4f)", result.score, state.best_score)

            # Did we improve?
            improved = result.score > state.best_score + IMPROVEMENT_THRESHOLD
            if state.update_best(result):
                state.rounds_without_improvement = 0
                tuned_result = self._threshold_tune_best_model(
                    state,
                    X_train,
                    y_train,
                    X_val,
                    y_val,
                    run_dir,
                    dispatcher=dispatcher,
                    X_train_raw=X_train_raw,
                    X_val_raw=X_val_raw,
                    clues=clues,
                )
                if tuned_result is not None:
                    result = tuned_result
                improved = state.best_score > previous_best_score + IMPROVEMENT_THRESHOLD
                state.push_message("Loop", f"NEW BEST: {state.best_score:.4f} ({result.model_name})")
            else:
                state.rounds_without_improvement += 1

            # ANALYZE — this is what makes V4 different
            best_result_for_analysis = max(
                [r for r in state.all_results if r.is_successful],
                key=self._result_selection_score,
                default=result,
            )
            analysis = self.analyst.analyze(
                result=result,
                previous_best=best_result_for_analysis if result != best_result_for_analysis else None,
                profile=profile,
                round_number=round_num,
            )
            state.all_analyses.append(analysis)
            state.push_message("Analyst", analysis.diagnosis[:200])
            state.append_trace(
                "experiment_complete",
                round=round_num,
                experiment=experiment.name,
                score=result.score,
                selection_score=result.selection_score,
                raw_best_score=state.raw_best_score,
                trusted_best_score=state.best_score,
                improved=improved,
                diagnosis=analysis.diagnosis[:200],
            )

            # Record to memory
            self.memory.record(
                run_id=run_id,
                profile=profile,
                result=result,
                analysis=analysis,
                was_best=improved,
            )
            awareness_evidence = build_evidence_from_candidate_result(
                run_id=run_id,
                stage="stage_2_modeling",
                task_type=state.task_type,
                dataset_personality_id=state.profile.get("dataset_personality_id", "unknown"),
                anchor_model_family=self._anchor_family(state),
                agent_name="V4Pipeline",
                result=result,
                previous_best_score=previous_best_score,
                artifact_refs=[os.path.join(run_dir, "v4_trace.jsonl")],
            )
            awareness_memory.write_evidence(awareness_evidence.to_dict())
            for update in self.awareness_governor.skill_registry.update_from_evidence(awareness_evidence):
                awareness_trace.write("skill_belief_updated", run_id, update.to_dict())
            self._trace_preprocessing_branch_state(state, result)
            self._record_protected_retry_outcome(
                state=state,
                experiment=experiment,
                result=result,
                X_train=X_train,
                y_train=y_train,
                X_val=X_val,
                y_val=y_val,
                dispatcher=dispatcher,
                X_train_raw=X_train_raw,
                X_val_raw=X_val_raw,
                clues=clues,
            )
            if self._should_stop_for_evidence_plateau(state):
                break

            # ADAPT — create new experiments from analysis
            if not state.target_met:
                tried_models = list({r.model_name for r in state.all_results if r.is_successful})
                adapt_selector_profile = self._build_selector_profile(state, clues, deduction)
                adapt_skill_hints = self.skill_injector.match_skills(adapt_selector_profile)
                adapt_kb_hints = self._build_selector_kb_hints(adapt_selector_profile, clues, deduction, state)
                new_experiments = self.adapt.propose(
                    analysis=analysis,
                    current_best=best_result_for_analysis,
                    profile=profile,
                    tried_models=tried_models,
                    skill_hints=adapt_skill_hints,
                    kb_hints=adapt_kb_hints,
                )
                awareness_report = self._run_awareness(
                    state=state,
                    run_dir=run_dir,
                    memory_hints=memory_hints,
                    awareness_memory=awareness_memory,
                    awareness_trace=awareness_trace,
                )
                if self._should_honor_awareness_stop(state, awareness_report):
                    break
                new_experiments = self._filter_experiments_with_awareness(
                    state=state,
                    experiments=new_experiments,
                    awareness_report=awareness_report,
                    agent_name="AdaptAgent",
                    agent_role="adapt",
                )
                for exp in new_experiments:
                    exp.parent_experiment_id = experiment.experiment_id
                    self._queue_experiment_if_new(state=state, experiment=exp, agent_label="Adapt")

                if self._is_weak_accuracy_state(state) or state.rounds_without_improvement >= 2:
                    pivot_count = self._maybe_queue_processing_pivot_experiments(
                        state=state,
                        clues=clues,
                        deduction=deduction,
                        awareness_report=awareness_report,
                        dependency_report=dependency_report,
                    )
                    if pivot_count:
                        state.rounds_without_improvement = max(0, state.rounds_without_improvement - 1)

            # ESCALATION — if stuck
            if state.rounds_without_improvement >= ESCALATION_THRESHOLD:
                logger.info("Escalation triggered (stuck %d rounds)", state.rounds_without_improvement)
                state.escalation_count += 1

                # V5: Record plateau event to HPO Ledger
                best_result_for_plateau = best_result_for_analysis
                ledger.record_plateau(
                    run_id=run_id,
                    branch=best_result_for_plateau.preprocessing_branch,
                    model=best_result_for_plateau.model_name,
                    score=best_result_for_plateau.score,
                    overfitting_gap=best_result_for_plateau.overfitting_gap,
                    rounds_stuck=state.rounds_without_improvement,
                )

                awareness_report = self._run_awareness(
                    state=state,
                    run_dir=run_dir,
                    memory_hints=memory_hints,
                    awareness_memory=awareness_memory,
                    awareness_trace=awareness_trace,
                )
                if self._should_honor_awareness_stop(state, awareness_report):
                    break

                # V5: Run SearchAgent (opt-in external search for LLM prompt enrichment)
                search_hints = self.search.search(profile, clues, best_result_for_analysis)

                escalation_experiments, trigger_s1_reentry = self.escalation.escalate(
                    best_result=best_result_for_analysis,
                    all_results=[r for r in state.all_results if r.is_successful],
                    profile=profile,
                    escalation_count=state.escalation_count,
                    search_hints=search_hints,
                )
                escalation_experiments = self._filter_experiments_with_awareness(
                    state=state,
                    experiments=escalation_experiments,
                    awareness_report=awareness_report,
                    agent_name="EscalationAgent",
                    agent_role="escalation",
                )
                for exp in escalation_experiments:
                    self._queue_experiment_if_new(state=state, experiment=exp, agent_label="Escalation")
                state.rounds_without_improvement = 0
                state.push_message("Escalation", f"Deploying {len(escalation_experiments)} heavy strategies")

                # V5: S1 re-entry — rebuild preprocessing council with updated BranchConfig
                if trigger_s1_reentry:
                    logger.info("V5: Stage 1 re-entry triggered by EscalationAgent")
                    state.push_message("ExperienceAgent", "S1 re-entry: rebuilding with updated BranchConfig")
                    updated_branch_config = self.experience.read_ledger(ledger, run_id, profile)
                    s1_reentry_exps = self._reenter_stage1(
                        state=state,
                        branch_config=updated_branch_config,
                        X_train=X_train,
                        y_train=y_train,
                        X_val=X_val,
                        y_val=y_val,
                        detected_task=detected_task,
                        profile=profile,
                        dispatcher=dispatcher,
                        X_train_raw=X_train_raw,
                        X_val_raw=X_val_raw,
                        clues=clues,
                    )
                    for exp in s1_reentry_exps:
                        self._queue_experiment_if_new(state=state, experiment=exp, agent_label="S1Reentry")
                    state.push_message("S1Reentry", f"Queued {len(s1_reentry_exps)} re-entry experiments")

            self._maybe_extend_for_pending_safe_moves(state)

            if status_callback:
                status_callback(
                    event="stage_2_modeling",
                    current_round=round_num,
                    best_score=state.best_score,
                    best_model=state.best_model_name,
                    messages=state.agent_messages,
                    queue_info=state.experiment_queue.to_dict(),
                    hpo_status=state.hpo_status,
                    hpo_history=state.hpo_history,
                    hpo_active_trial=state.hpo_active_trial,
                    **self._status_evidence_fields(state),
                )

        # ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
        # PHASE 4: JUDGE AND EXPORT
        # ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
        best_result = self._threshold_tune_best_model(
            state,
            X_train,
            y_train,
            X_val,
            y_val,
            run_dir,
            dispatcher=dispatcher,
            X_train_raw=X_train_raw,
            X_val_raw=X_val_raw,
            clues=clues,
        )
        logger.info("Phase 4: Judging best model...")
        if status_callback:
            status_callback(
                event="stage_3_advanced_lab",
                current_round=state.current_round,
                best_score=state.best_score,
                best_model=state.best_model_name,
                messages=state.agent_messages,
                queue_info=state.experiment_queue.to_dict(),
                hpo_status=state.hpo_status,
                hpo_history=state.hpo_history,
                hpo_active_trial=state.hpo_active_trial,
                **self._status_evidence_fields(state),
            )
        verdict = self._run_judge(
            state,
            X_train,
            y_train,
            X_val,
            y_val,
            best_result_override=best_result,
            dispatcher=dispatcher,
            X_train_raw=X_train_raw,
            X_val_raw=X_val_raw,
            clues=clues,
        )
        if self._maybe_schedule_judge_overfit_retry(state, verdict, best_result):
            retry_experiment = state.experiment_queue.pop_highest_priority()
            if retry_experiment is not None:
                state.current_round += 1
                state.push_message("JudgeRetry", f"Round {state.current_round}: {retry_experiment.name} ({retry_experiment.model_name})")
                retry_result = self._run_experiment(
                    retry_experiment,
                    X_train,
                    y_train,
                    X_val,
                    y_val,
                    detected_task,
                    profile,
                    dispatcher=dispatcher,
                    X_train_raw=X_train_raw,
                    X_val_raw=X_val_raw,
                    clues=clues,
                    state=state,
                )
                state.all_results.append(retry_result)
                previous_best_score = state.best_score
                if retry_result.is_successful and state.update_best(retry_result):
                    tuned_retry = self._threshold_tune_best_model(
                        state,
                        X_train,
                        y_train,
                        X_val,
                        y_val,
                        run_dir,
                        dispatcher=dispatcher,
                        X_train_raw=X_train_raw,
                        X_val_raw=X_val_raw,
                        clues=clues,
                    )
                    if tuned_retry is not None:
                        retry_result = tuned_retry
                    state.push_message("JudgeRetry", f"NEW BEST: {state.best_score:.4f} ({retry_result.model_name})")
                else:
                    state.rounds_without_improvement += 1
                state.append_trace(
                    "judge_overfit_retry_complete",
                    experiment_id=retry_experiment.experiment_id,
                    previous_best_score=previous_best_score,
                    retry_score=retry_result.score,
                    retry_selection_score=retry_result.selection_score,
                )
                best_after_retry = max(
                    [r for r in state.all_results if r.is_successful],
                    key=self._result_selection_score,
                    default=best_result,
                )
                verdict = self._run_judge(
                    state,
                    X_train,
                    y_train,
                    X_val,
                    y_val,
                    best_result_override=best_after_retry,
                    dispatcher=dispatcher,
                    X_train_raw=X_train_raw,
                    X_val_raw=X_val_raw,
                    clues=clues,
                )
        return self._finalize(state, verdict, run_dir, status_callback, keeper=keeper, ledger=ledger)

    def _run_experiment(
        self,
        experiment: Experiment,
        X_train: pd.DataFrame,
        y_train: pd.Series,
        X_val: pd.DataFrame,
        y_val: pd.Series,
        task_type: str,
        profile: dict[str, Any],
        dispatcher: V4PreprocessingDispatcher | None = None,
        X_train_raw: pd.DataFrame | None = None,
        X_val_raw: pd.DataFrame | None = None,
        clues: dict[str, Any] | None = None,
        state: V4RunState | None = None,
    ) -> ExperimentResult:
        """Execute a single experiment: build model, train, evaluate."""
        template = self._resolve_template_for_experiment(experiment, task_type)
        attempts = [template]
        degraded = resolve_degraded_template(template)
        if degraded is not None:
            attempts.append(degraded)

        last_exc: Exception | None = None
        for active_template in attempts:
            try:
                result = self._run_experiment_with_template(
                    experiment=experiment,
                    template=active_template,
                    X_train=X_train,
                    y_train=y_train,
                    X_val=X_val,
                    y_val=y_val,
                    task_type=task_type,
                    dispatcher=dispatcher,
                    state=state,
                )
                experiment.status = ExperimentStatus.COMPLETED
                return result
            except Exception as exc:
                last_exc = exc
                logger.warning(
                    "Experiment %s failed on template %s: %s",
                    experiment.name,
                    active_template.template_id if active_template else "legacy",
                    exc,
                )
                if active_template is degraded or degraded is None:
                    break

        logger.error("Experiment %s failed: %s", experiment.name, last_exc, exc_info=True)
        experiment.status = ExperimentStatus.FAILED
        return ExperimentResult(
            experiment_id=experiment.experiment_id,
            experiment_name=experiment.name,
            model_name=experiment.model_name,
            score=0.0,
            template_id=template.template_id if template else "",
            preprocessing_branch=template.preprocessing_branch if template else "legacy_shared",
            preprocessing=template.preprocessing_branch if template else "legacy_shared",
            feature_strategy=experiment.feature_strategy,
            balancing=experiment.balancing,
            status=ExperimentStatus.FAILED,
            error_message=str(last_exc) if last_exc is not None else "unknown_experiment_failure",
        )

    def _prepare_data(
        self,
        df: pd.DataFrame,
        target_col: str,
        clues: dict[str, Any],
        task_type: str,
    ) -> tuple[pd.DataFrame, pd.Series]:
        """Prepare raw features only; model-family preprocessing happens after the split."""
        y = df[target_col].copy()
        X = df.drop(columns=[target_col]).copy()

        # Drop ID-like columns
        id_cols = clues.get("column_policy", {}).get("id_like_columns", [])
        if id_cols:
            X = X.drop(columns=[c for c in id_cols if c in X.columns], errors="ignore")

        # Drop leakage suspects
        leakage_cols = []
        for suspect in clues.get("leakage_suspects", []):
            col_name = suspect.split(":")[0].strip() if ":" in suspect else ""
            if col_name and col_name in X.columns:
                leakage_cols.append(col_name)
        if leakage_cols:
            X = X.drop(columns=leakage_cols, errors="ignore")
            logger.info("Dropped leakage suspects: %s", leakage_cols)

        # Encode target for classification
        if task_type == "classification":
            from sklearn.preprocessing import LabelEncoder
            le = LabelEncoder()
            y = pd.Series(le.fit_transform(y.astype(str)), name=target_col)

        return X, y

    def _resolve_template_for_experiment(
        self,
        experiment: Experiment,
        task_type: str,
    ) -> ExperimentTemplate | None:
        template = resolve_template_for_model(experiment.model_name, task_type, experiment.template_id)
        if template is None:
            return None
        experiment.template_id = template.template_id
        if not experiment.preprocessing_branch:
            experiment.preprocessing_branch = template.preprocessing_branch
        if experiment.preprocessing == "auto":
            experiment.preprocessing = template.preprocessing_branch
        if experiment.balancing == "none" and template.default_balancing != "none":
            experiment.balancing = template.default_balancing
        if experiment.hpo_trials <= 0:
            experiment.hpo_trials = template.default_hpo_trials
        return template

    def _resolve_hpo_budget(
        self,
        *,
        state: V4RunState | None,
        experiment: Experiment,
        requested_trials: int,
        task_type: str,
    ) -> tuple[int, int, str]:
        if task_type != "classification":
            return 0, int(experiment.hpo_timeout_seconds or 0), "hpo_classification_only"
        trials = max(0, min(int(requested_trials or 0), 30))
        timeout = max(10, min(int(experiment.hpo_timeout_seconds or 120), 180))
        if trials <= 1:
            return trials, timeout, "hpo_trials_not_requested"
        protected_retry_name = self._protected_retry_name_from_experiment(experiment)
        if protected_retry_name in PROTECTED_DOMAIN_HPO_RETRIES:
            return min(max(trials, 12), 20), min(max(timeout, 90), 120), "protected_domain_hpo_floor"

        profile = state.profile if state is not None else {}
        rows = int(profile.get("rows_after_intake") or profile.get("n_rows") or profile.get("row_count") or 0)
        anchor = float(getattr(state, "best_score", 0.0) if state is not None else 0.0)
        
        # Neural networks / transformers need a larger time floor to complete enough trials on CPU
        is_neural = "VixanaTabular" in experiment.model_name or "MLP" in experiment.model_name
        if is_neural:
            # If not in a strong anchor cap scenario, apply the neural network floor
            is_strong_anchor_cap = False
            if state is not None:
                profile_state = state.profile or {}
                rows_state = int(profile_state.get("rows_after_intake") or profile_state.get("n_rows") or profile_state.get("row_count") or 0)
                anchor_state = float(getattr(state, "best_score", 0.0) or 0.0)
                if rows_state and rows_state < 4000 and anchor_state >= 0.79:
                    is_strong_anchor_cap = True
            
            if not is_strong_anchor_cap:
                # Request at least 15 trials and at least 300 seconds timeout
                return max(trials, 15), max(timeout, 300), "neural_network_hpo_budget"

        branch_name = str(experiment.preprocessing_branch or "").strip().lower()
        heavy_family = experiment.model_name in {
            "RandomForest",
            "ExtraTrees",
            "GradientBoosting",
            "CatBoost",
            "MLPClassifier",
            "VixanaTabularNNClassifier",
            "VixanaTabularTransformerClassifier",
            "VixanaTabularTransformerRegressor",
        }
        sports_combine_signals = bool(profile.get("sports_combine_signals", False))
        if rows and rows < 4000 and experiment.model_name == "LogisticRegression":
            if anchor >= 0.78:
                return min(trials, 4), min(timeout, 45), "strong_anchor_logreg_cap"
            if sports_combine_signals:
                return min(trials, 6), min(timeout, 60), "sports_combine_logreg_cap"
        if rows and rows < 4000 and anchor >= 0.78 and experiment.model_name in {"RandomForest", "ExtraTrees"}:
            if branch_name == "polynomial_interaction_tree":
                return min(trials, 4), min(timeout, 60), "strong_anchor_polynomial_tree_cap"
            return min(trials, 6), min(timeout, 75), "strong_anchor_tree_ensemble_cap"
        if rows and rows < 4000 and anchor >= 0.79 and experiment.model_name == "CatBoost":
            return min(trials, 2), min(timeout, 45), "strong_anchor_catboost_cap"
        if rows and rows < 4000 and sports_combine_signals and experiment.model_name == "CatBoost":
            return min(trials, 3), min(timeout, 50), "sports_combine_catboost_cap"
        if rows and rows < 4000 and anchor >= 0.79 and experiment.model_name in {"MLPClassifier", "VixanaTabularNNClassifier"}:
            return min(trials, 3), min(timeout, 45), "strong_anchor_neural_cap"
        if rows and rows < 4000 and anchor >= 0.795 and experiment.model_name == "GradientBoosting":
            return min(trials, 2), min(timeout, 35), "strong_anchor_slow_boosting_cap"
        if rows and rows < 4000 and anchor >= 0.795 and experiment.model_name in {"XGBoost", "LightGBM"}:
            return min(trials, 4), min(timeout, 60), "strong_anchor_boosting_cap"
        if rows and rows < 4000 and anchor >= 0.79 and heavy_family:
            return min(trials, 8), min(timeout, 90), "strong_anchor_medium_data_heavy_family_cap"
        if rows and rows < 5000 and anchor >= 0.75:
            return min(trials, 12), min(timeout, 120), "bounded_medium_data_anchor_cap"
        return trials, timeout, "default_hpo_budget"

    def _resolve_hpo_cv_folds(self, state: V4RunState | None, experiment: Experiment) -> int:
        if state is None:
            return 3
        rows = int(state.profile.get("rows_after_intake") or state.profile.get("n_rows") or 0)
        anchor = float(getattr(state, "best_score", 0.0) or 0.0)
        if rows and rows < 4000 and anchor >= 0.79 and experiment.model_name in {
            "GradientBoosting",
            "LogisticRegression",
            "MLPClassifier",
            "VixanaTabularNNClassifier",
        }:
            return 2
        return 3

    def _run_experiment_with_template(
        self,
        *,
        experiment: Experiment,
        template: ExperimentTemplate | None,
        X_train: pd.DataFrame,
        y_train: pd.Series,
        X_val: pd.DataFrame,
        y_val: pd.Series,
        task_type: str,
        dispatcher: V4PreprocessingDispatcher | None,
        state: V4RunState | None = None,
    ) -> ExperimentResult:
        if not _is_model_available(experiment.model_name, task_type):
            available = _available_models(task_type)
            raise ValueError(
                f"Model '{experiment.model_name}' is not available. "
                f"Installed models: {', '.join(available[:8])}"
            )

        start = time.time()
        params = _flatten_hpo_space(experiment.hpo_space) if experiment.hpo_space else {}
        if template is not None:
            merged = dict(template.estimator_params)
            merged.update(params)
            params = merged
        params = apply_balancing_params(
            experiment.model_name,
            task_type,
            params,
            experiment.balancing,
        )

        branch_name = template.preprocessing_branch if template is not None else experiment.preprocessing_branch or "legacy_shared"
        if dispatcher is not None:
            branch = dispatcher.get(branch_name)
            X_train_eval = branch.X_train.copy()
            X_val_eval = branch.X_val.copy()
        else:
            X_train_eval = X_train.copy()
            X_val_eval = X_val.copy()

        model = build_estimator(experiment.model_name, task_type, params)
        X_tr, y_tr = X_train_eval.copy(), y_train.copy()
        if experiment.balancing == "smote" and task_type == "classification":
            X_tr, y_tr = self._apply_smote(X_tr, y_tr)
        elif experiment.balancing == "class_weight":
            try:
                if experiment.model_name == "CatBoost":
                    model.set_params(auto_class_weights="Balanced")
                else:
                    model.set_params(class_weight="balanced")
            except (ValueError, TypeError):
                pass

        # --- Real HPO search when hpo_trials > 1 ---
        hpo_trials = getattr(experiment, "hpo_trials", 0) or 0
        hpo_evidence: dict[str, Any] = {}
        effective_hpo_trials, hpo_timeout, budget_reason = self._resolve_hpo_budget(
            state=state,
            experiment=experiment,
            requested_trials=hpo_trials,
            task_type=task_type,
        )
        if effective_hpo_trials > 1 and task_type == "classification":
            try:
                hpo_evidence = make_hpo_evidence(
                    status="running",
                    model_name=experiment.model_name,
                    template_id=template.template_id if template is not None else experiment.template_id,
                    requested_trials=effective_hpo_trials,
                    search_backend="pending",
                    timeout_seconds=hpo_timeout,
                    stop_reason=budget_reason,
                    stage="stage_2_modeling",
                    experiment_id=experiment.experiment_id,
                )
                if state is not None:
                    state.hpo_status = hpo_evidence
                    state.append_trace("hpo_started", **hpo_evidence)

                def hpo_trial_callback(payload: dict[str, Any]) -> None:
                    nonlocal hpo_evidence
                    active_trial = {
                        "trial_number": int(payload.get("trial_number", 0)),
                        "score": float(payload.get("score", 0.0) or 0.0),
                        "params": payload.get("params", {}),
                    }
                    hpo_evidence = {
                        **hpo_evidence,
                        "status": "running",
                        "completed_trials": active_trial["trial_number"] + 1,
                        "best_cv_score": max(float(hpo_evidence.get("best_cv_score", 0.0) or 0.0), active_trial["score"]),
                        "active_trial": active_trial,
                    }
                    if state is not None:
                        state.hpo_active_trial = active_trial
                        state.hpo_status = hpo_evidence
                        state.append_trace(
                            "hpo_trial_completed",
                            model_name=experiment.model_name,
                            template_id=template.template_id if template is not None else experiment.template_id,
                            requested_trials=effective_hpo_trials,
                            **active_trial,
                        )

                model, best_hpo_params, best_cv, hpo_evidence = run_hpo(
                    model,
                    X_tr,
                    y_tr,
                    model_name=experiment.model_name,
                    n_iter=effective_hpo_trials,
                    cv_folds=self._resolve_hpo_cv_folds(state, experiment),
                    scoring="accuracy",
                    timeout_seconds=hpo_timeout,
                    trial_callback=hpo_trial_callback,
                    return_evidence=True,
                )
                hpo_evidence.update(
                    {
                        "template_id": template.template_id if template is not None else experiment.template_id,
                        "stage": "stage_2_modeling",
                        "experiment_id": experiment.experiment_id,
                        "stop_reason": hpo_evidence.get("stop_reason") or budget_reason,
                    }
                )
                logger.info(
                    "HPO complete for %s: cv=%.4f, params=%s",
                    experiment.model_name, best_cv, best_hpo_params,
                )
                if state is not None:
                    state.hpo_status = hpo_evidence
                    state.hpo_history.append(dict(hpo_evidence))
                    state.hpo_active_trial = {}
                    state.append_trace("hpo_completed", **hpo_evidence)
                    if hpo_evidence.get("fallback_used"):
                        state.append_trace("hpo_fallback_used", **hpo_evidence)
            except Exception as hpo_exc:
                logger.warning("HPO failed for %s: %s — falling back to default fit", experiment.model_name, hpo_exc)
                model.fit(X_tr, y_tr)
                hpo_evidence = make_hpo_evidence(
                    status="failed",
                    model_name=experiment.model_name,
                    template_id=template.template_id if template is not None else experiment.template_id,
                    requested_trials=effective_hpo_trials,
                    completed_trials=int(hpo_evidence.get("completed_trials", 0) or 0),
                    best_cv_score=float(hpo_evidence.get("best_cv_score", 0.0) or 0.0),
                    best_params={},
                    search_backend=str(hpo_evidence.get("search_backend", "unknown") or "unknown"),
                    timeout_seconds=hpo_timeout,
                    fallback_used=True,
                    stop_reason="default_fit_after_hpo_failure",
                    stage="stage_2_modeling",
                    experiment_id=experiment.experiment_id,
                    error=str(hpo_exc),
                )
                if state is not None:
                    state.hpo_status = hpo_evidence
                    state.hpo_history.append(dict(hpo_evidence))
                    state.hpo_active_trial = {}
                    state.append_trace("hpo_fallback_used", **hpo_evidence)
                    state.append_trace("hpo_completed", **hpo_evidence)
        else:
            model.fit(X_tr, y_tr)
            hpo_evidence = make_hpo_evidence(
                status="skipped",
                model_name=experiment.model_name,
                template_id=template.template_id if template is not None else experiment.template_id,
                requested_trials=hpo_trials,
                completed_trials=0,
                search_backend="none",
                timeout_seconds=hpo_timeout,
                stop_reason=budget_reason,
                stage="stage_2_modeling",
                experiment_id=experiment.experiment_id,
            )
            if state is not None:
                state.hpo_status = hpo_evidence
                state.hpo_history.append(dict(hpo_evidence))
                state.append_trace("hpo_skipped", **hpo_evidence)

        y_pred = model.predict(X_val_eval)
        y_pred_train = model.predict(X_tr)

        # Optimize threshold for binary classification models inside the experiment loop
        best_threshold = 0.5
        if task_type == "classification" and len(np.unique(y_val)) == 2 and hasattr(model, "predict_proba"):
            try:
                proba_val = model.predict_proba(X_val_eval)
                if proba_val.ndim == 2 and proba_val.shape[1] == 2:
                    scores_val = proba_val[:, 1]
                    run_dir = getattr(self, "run_dir", "outputs")
                    opt_report = ThresholdOptimizer().optimize(y_val, scores_val, run_dir, objective="accuracy")
                    best_threshold = float(opt_report.get("best_threshold", 0.5))
                    
                    y_pred = (scores_val >= best_threshold).astype(int)
                    
                    try:
                        proba_train = model.predict_proba(X_tr)
                        if proba_train.ndim == 2 and proba_train.shape[1] == 2:
                            y_pred_train = (proba_train[:, 1] >= best_threshold).astype(int)
                    except Exception:
                        pass
            except Exception as thr_exc:
                logger.warning("Threshold tuning inside experiment failed for %s: %s", experiment.model_name, thr_exc)

        score = compute_primary_metric(task_type, y_val, y_pred)
        train_score = compute_primary_metric(task_type, y_tr, y_pred_train)
        overfitting_gap = round(train_score - score, 4)
        elapsed = time.time() - start

        cm = None
        class_scores: dict[str, Any] = {}
        if task_type == "classification":
            from sklearn.metrics import confusion_matrix, precision_recall_fscore_support

            cm = confusion_matrix(y_val, y_pred).tolist()
            precision, recall, f1, support = precision_recall_fscore_support(
                y_val, y_pred, zero_division=0,
            )
            all_labels = np.unique(np.concatenate([np.asarray(y_val), np.asarray(y_pred)]))
            for i, label in enumerate(sorted(all_labels)):
                if i < len(precision):
                    class_scores[str(label)] = {
                        "precision": round(float(precision[i]), 4),
                        "recall": round(float(recall[i]), 4),
                        "f1": round(float(f1[i]), 4),
                        "support": int(support[i]) if i < len(support) else 0,
                    }

        importances: dict[str, float] = {}
        if hasattr(model, "feature_importances_"):
            for i, col in enumerate(X_train_eval.columns):
                if i < len(model.feature_importances_):
                    importances[col] = round(float(model.feature_importances_[i]), 6)
        elif hasattr(model, "coef_"):
            coef = np.abs(model.coef_)
            if coef.ndim > 1:
                coef = coef.mean(axis=0)
            for i, col in enumerate(X_train_eval.columns):
                if i < len(coef):
                    importances[col] = round(float(coef[i]), 6)
        importances = dict(sorted(importances.items(), key=lambda item: item[1], reverse=True))

        result = ExperimentResult(
            experiment_id=experiment.experiment_id,
            experiment_name=experiment.name,
            model_name=experiment.model_name,
            score=score,
            selection_score=0.0,
            metric_name="accuracy" if task_type == "classification" else "r2",
            confusion_matrix=cm,
            feature_importances=importances,
            class_scores=class_scores,
            overfitting_gap=overfitting_gap,
            training_time_seconds=round(elapsed, 2),
            model_object=model,
            feature_strategy=experiment.feature_strategy,
            preprocessing=experiment.preprocessing,
            preprocessing_branch=branch_name,
            balancing=experiment.balancing,
            template_id=template.template_id if template is not None else experiment.template_id,
            hpo_evidence=hpo_evidence,
        )
        result.selection_score = self._selection_score(result)
        return result

    def _resolve_matrices_for_result(
        self,
        result: ExperimentResult,
        X_train: pd.DataFrame,
        X_val: pd.DataFrame,
        dispatcher: V4PreprocessingDispatcher | None,
    ) -> tuple[pd.DataFrame, pd.DataFrame]:
        if dispatcher is None or not result.preprocessing_branch or result.preprocessing_branch == "legacy_shared":
            return X_train, X_val
        branch = dispatcher.get(result.preprocessing_branch)
        return branch.X_train, branch.X_val

    def _resolve_branch_metadata_for_result(
        self,
        result: ExperimentResult,
        dispatcher: V4PreprocessingDispatcher | None,
    ) -> dict[str, Any]:
        if dispatcher is None or not result.preprocessing_branch:
            return {}
        try:
            branch = dispatcher.get(result.preprocessing_branch)
        except Exception:
            return {}
        metadata = dict(branch.metadata or {})
        filtered = {
            "domain_feature_set": metadata.get("domain_feature_set", ""),
            "position_group_mode": metadata.get("position_group_mode", ""),
            "position_group_fallback_counts": metadata.get("position_group_fallback_counts", {}),
            "position_group_support_threshold": metadata.get("position_group_support_threshold", 0),
            "selected_numeric_columns": metadata.get("selected_numeric_columns", []),
            "selected_normalized_columns": metadata.get("selected_normalized_columns", []),
            "selected_categorical_columns": metadata.get("selected_categorical_columns", []),
            "interaction_columns": metadata.get("interaction_columns", []),
        }
        cleaned: dict[str, Any] = {}
        for key, value in filtered.items():
            if value in ("", 0, None):
                continue
            if isinstance(value, (list, dict)) and not value:
                continue
            cleaned[key] = value
        return cleaned

    def _smart_split(
        self,
        X: pd.DataFrame,
        y: pd.Series,
        task_type: str,
        test_size: float = 0.2,
    ) -> tuple[pd.DataFrame, pd.DataFrame, pd.Series, pd.Series]:
        """Stratified split for classification, random for regression."""
        if task_type == "classification":
            class_counts = y.value_counts(dropna=False)
            min_class_count = int(class_counts.min()) if not class_counts.empty else 0
            if min_class_count >= 2:
                try:
                    return train_test_split(
                        X, y, test_size=test_size, stratify=y, random_state=42,
                    )
                except ValueError as exc:
                    logger.warning("Stratified split skipped: %s", exc)
            else:
                logger.warning(
                    "Stratified split skipped because the smallest class has only %d sample(s)",
                    min_class_count,
                )

        return train_test_split(X, y, test_size=test_size, random_state=42)

    def _task_type_from_subtype(self, task_subtype: str, fallback: str | None) -> str:
        if task_subtype in {"binary_classification", "multiclass_classification"}:
            return "classification"
        if task_subtype == "regression":
            return "regression"
        if task_subtype == "time_series":
            value = (fallback or "").strip().lower()
            return "regression" if "regression" in value or "forecast" in value else "classification"
        return fallback or "classification"

    def _apply_smote(
        self, X: pd.DataFrame, y: pd.Series
    ) -> tuple[pd.DataFrame, pd.Series]:
        """Apply SMOTE oversampling."""
        try:
            from imblearn.over_sampling import SMOTE
            class_counts = y.value_counts(dropna=False)
            if class_counts.empty:
                logger.warning("SMOTE skipped because the target split is empty")
                return X, y
            minority_count = int(class_counts.min())
            if minority_count < 2:
                logger.warning(
                    "SMOTE skipped because the smallest class has only %d sample(s)",
                    minority_count,
                )
                return X, y
            k_neighbors = max(1, min(5, minority_count - 1))
            smote = SMOTE(random_state=42, k_neighbors=k_neighbors)
            X_res, y_res = smote.fit_resample(X, y)
            return pd.DataFrame(X_res, columns=X.columns), pd.Series(y_res, name=y.name)
        except ImportError:
            logger.warning("imblearn not available — skipping SMOTE")
            return X, y
        except Exception as exc:
            logger.warning("SMOTE failed: %s", exc)
            return X, y

    def _run_judge(
        self,
        state: V4RunState,
        X_train: pd.DataFrame,
        y_train: pd.Series,
        X_val: pd.DataFrame,
        y_val: pd.Series,
        best_result_override: ExperimentResult | None = None,
        dispatcher: V4PreprocessingDispatcher | None = None,
        X_train_raw: pd.DataFrame | None = None,
        X_val_raw: pd.DataFrame | None = None,
        clues: dict[str, Any] | None = None,
    ) -> JudgeVerdict:
        """Run the judge on the best model."""
        best = best_result_override or max(
            [r for r in state.all_results if r.is_successful],
            key=self._result_selection_score,
            default=None,
        )
        if best is None:
            return JudgeVerdict(
                approved=False, score=0.0, cv_score=0.0, cv_std=0.0,
                leakage_risk="unknown", shap_available=False,
                shap_top_features=[], rejection_reasons=["No successful experiments"],
                recommendations=["Check data quality and try again"],
            )

        X_train_eval, X_val_eval = self._resolve_matrices_for_result(best, X_train, X_val, dispatcher)
        return self.judge.validate(
            result=best,
            X_train=X_train_eval,
            y_train=y_train,
            X_val=X_val_eval,
            y_val=y_val,
            task_type=state.task_type,
            target_score=state.target_score,
            X_train_raw=X_train_raw,
            X_val_raw=X_val_raw,
            clues=clues,
            target_repair_bias_report=state.data_intake.get("target_repair_bias_report", {}),
            duplicate_grouping_audit=state.data_intake.get("duplicate_grouping_audit", {}),
            ceiling_confidence=self._derive_ceiling_confidence(state),
        )

    # ─────────────────────────────────────────────────────────────────────
    # V5: Stage 1 re-entry helper
    # ─────────────────────────────────────────────────────────────────────

    def _reenter_stage1(
        self,
        state: V4RunState,
        branch_config: "BranchConfig",
        X_train: pd.DataFrame,
        y_train: Any,
        X_val: pd.DataFrame,
        y_val: Any,
        detected_task: str,
        profile: dict[str, Any],
        dispatcher: Any | None = None,
        X_train_raw: pd.DataFrame | None = None,
        X_val_raw: pd.DataFrame | None = None,
        clues: dict[str, Any] | None = None,
    ) -> list["Experiment"]:
        """Re-run Stage 1 baselines with updated BranchConfig.

        Does NOT re-run data intake or Sherlock.
        Runs QuickBaseline with updated balancing decision and returns
        fresh experiments for the queue.

        Returns a list of new Experiment objects derived from fresh baselines.
        """
        logger.info("V5 Stage 1 re-entry: branch_config=%s", branch_config.to_dict())

        # Updated balancing decision using experience
        reentry_balancing = self.balancing_layer.decide(profile, clues or {}, branch_config)
        logger.info(
            "V5 Stage 1 re-entry: new balancing=%s (%s)",
            reentry_balancing.strategy, reentry_balancing.reason[:80],
        )
        state.push_message(
            "S1Reentry",
            f"New balancing strategy: {reentry_balancing.strategy} — {reentry_balancing.reason[:80]}"
        )

        # Run a fresh round of quick baselines
        try:
            reentry_baselines = QuickBaseline().run(
                X_train,
                y_train,
                X_val,
                y_val,
                detected_task,
                dispatcher=dispatcher,
            )
        except Exception as exc:
            logger.warning("V5 Stage 1 re-entry baseline failed: %s", exc)
            return []

        # Convert baseline results to Experiments for the queue
        from backend.brain.v4.experiment import Experiment, ExperimentSource
        new_experiments: list[Experiment] = []
        for br in reentry_baselines:
            if not br.is_successful:
                continue
            # Skip if model used a blocked branch
            model_branch = br.preprocessing_branch or ""
            if branch_config.is_branch_blocked(model_branch):
                logger.info("V5 re-entry: skipping blocked branch %s for %s", model_branch, br.model_name)
                continue
            exp = Experiment(
                name=f"s1_reentry_{br.model_name.lower().replace(' ', '_')}",
                model_name=br.model_name,
                reason=f"Stage 1 re-entry with updated BranchConfig (balancing={reentry_balancing.strategy})",
                source=ExperimentSource.ESCALATION,
                priority=0.92,
                preprocessing_branch=br.preprocessing_branch,
                balancing=reentry_balancing.strategy,
                hpo_trials=20,
                hpo_timeout_seconds=120,
            )
            new_experiments.append(exp)

        state.append_trace(
            "s1_reentry_complete",
            new_experiments=[e.name for e in new_experiments],
            new_balancing=reentry_balancing.strategy,
            blocked_branches=branch_config.blocked_branches,
        )
        return new_experiments

    def _threshold_tune_best_model(
        self,
        state: V4RunState,
        X_train: pd.DataFrame,
        y_train: pd.Series,
        X_val: pd.DataFrame,
        y_val: pd.Series,
        run_dir: str,
        dispatcher: V4PreprocessingDispatcher | None = None,
        X_train_raw: pd.DataFrame | None = None,
        X_val_raw: pd.DataFrame | None = None,
        clues: dict[str, Any] | None = None,
    ) -> ExperimentResult | None:
        best = max(
            [r for r in state.all_results if r.is_successful],
            key=self._result_selection_score,
            default=None,
        )
        if best is None or state.task_type != "classification":
            return best
        if state.threshold_tuned_experiment_id == best.experiment_id:
            return best
        if state.task_subtype != "binary_classification" or y_val.nunique(dropna=True) != 2:
            state.append_trace(
                "threshold_tuning_skipped",
                reason="threshold_tuning_requires_binary_classification",
                task_subtype=state.task_subtype,
                unique_labels=int(y_val.nunique(dropna=True)),
            )
            state.push_message("QualityEvaluator", "Threshold tuning skipped because the task is not clean binary classification.")
            return best
        model = best.model_object
        if model is None or not hasattr(model, "predict_proba"):
            return best

        try:
            _, X_val_eval = self._resolve_matrices_for_result(best, X_train, X_val, dispatcher)
            proba = model.predict_proba(X_val_eval)
            if getattr(proba, "shape", (0, 0))[1] != 2:
                state.append_trace(
                    "threshold_tuning_skipped",
                    reason="model_predict_proba_is_not_binary",
                    probability_columns=int(getattr(proba, "shape", (0, 0))[1]),
                )
                return best
            scores = proba[:, 1]
        except Exception as exc:
            logger.warning("Threshold tuning skipped: %s", exc)
            return best

        try:
            report = ThresholdOptimizer().optimize(y_val, scores, run_dir, objective="accuracy")
        except Exception as exc:
            logger.warning("Threshold optimization failed: %s", exc)
            return best

        state.threshold_optimization_path = str(Path(run_dir) / "threshold_optimization.json")
        state.threshold_tuned_experiment_id = best.experiment_id
        state.append_trace(
            "threshold_optimized",
            best_threshold=report.get("best_threshold", 0.5),
            best_metrics=report.get("best_metrics", {}),
            curve_path=report.get("curve_path", ""),
        )

        best_accuracy = float(report.get("best_metrics", {}).get("accuracy", 0.0) or 0.0)
        state.best_threshold = float(report.get("best_threshold", 0.5) or 0.5)
        state.threshold_optimized_score = best_accuracy
        if best_accuracy > float(best.score):
            best.score = best_accuracy
            best.selection_score = self._selection_score(best)
            state.best_score = best_accuracy
            state.update_raw_best(best)
            if state.best_experiment_id == best.experiment_id:
                state.best_selection_score = best.selection_score
            state.target_met = state.best_score >= state.target_score
            state.push_message(
                "QualityEvaluator",
                f"Threshold tuning improved validation accuracy to {best_accuracy:.4f} at threshold {state.best_threshold:.2f}.",
            )
            state.append_trace(
                "threshold_tuning_improved",
                best_threshold=state.best_threshold,
                accuracy=best_accuracy,
                model_name=best.model_name,
            )
            return best

        state.push_message("QualityEvaluator", "Threshold tuning did not beat the default classification threshold.")
        return best

    def _finalize_blocked_before_training(
        self,
        *,
        run_id: str,
        run_dir: str,
        target_col: str,
        target_score: float,
        metric_name: str,
        intake: DataIntakeResult,
        status_callback: Any = None,
    ) -> dict[str, Any]:
        trace_path = os.path.join(run_dir, "v4_trace.jsonl")
        event = {
            "event": "blocked_before_training",
            "round": 0,
            "timestamp": time.time(),
            "target_col": target_col,
            "block_reason": intake.block_reason,
            "data_intake": intake.to_contract(),
        }
        try:
            with open(trace_path, "w", encoding="utf-8") as handle:
                handle.write(json.dumps(event, default=str) + "\n")
        except Exception as exc:
            logger.warning("Failed to write blocked trace: %s", exc)

        messages = [f"[DataIntake] Blocked before training: {intake.block_reason}"]
        evidence_ledger = audit_v4_evidence_ledger(
            [event],
            data_intake=intake.to_contract(),
            hpo_history=[],
            final_summary={},
        )
        if status_callback:
            status_callback(
                event="blocked_before_training",
                current_round=0,
                best_score=0.0,
                best_model="",
                messages=messages,
                queue_info={"total": 0, "pending": 0, "completed": 0, "experiments": []},
                hpo_status=summarize_hpo_history([]),
                hpo_history=[],
                hpo_active_trial={},
                raw_best_score=0.0,
                raw_best_model="",
                raw_best_model_name="",
                raw_best_experiment_id="",
                best_selection_score=0.0,
            )
        return {
            "run_id": run_id,
            "architecture": "v4_pipeline",
            "status": "blocked_before_training",
            "best_score": 0.0,
            "best_model": "",
            "best_experiment_id": "",
            "best_selection_score": 0.0,
            "trusted_best_score": 0.0,
            "trusted_best_model": "",
            "raw_best_score": 0.0,
            "raw_best_model": "",
            "raw_best_experiment_id": "",
            "baseline_score": 0.0,
            "improvement_over_baseline": 0.0,
            "target_score": target_score,
            "target_met": False,
            "metric_name": metric_name,
            "rounds_completed": 0,
            "experiments_run": 0,
            "experiments_successful": 0,
            "agent_messages": messages,
            "trace_file": trace_path,
            "data_intake_status": intake.target_status,
            "target_repair_applied": intake.repair_applied,
            "rows_before_intake": intake.rows_before,
            "rows_after_intake": intake.rows_after,
            "task_subtype": intake.task_subtype,
            "blocked_before_training": True,
            "block_reason": intake.block_reason,
            "data_intake_artifacts": intake.artifacts,
            "ceiling_confidence": intake.target_repair_bias_report.get("ceiling_confidence_hint", "unknown"),
            "target_repair_bias_report": intake.target_repair_bias_report,
            "duplicate_grouping_audit": intake.duplicate_grouping_audit,
            "hpo_status": summarize_hpo_history([]),
            "hpo_history": [],
            "hpo_active_trial": {},
            "hpo_best_cv_score": 0.0,
            "hpo_stop_reason": "blocked_before_training",
            "evidence_ledger": evidence_ledger,
        }

    def _finalize(
        self,
        state: V4RunState,
        verdict: JudgeVerdict,
        run_dir: str,
        status_callback: Any = None,
        keeper: Any | None = None,    # BestModelKeeper (V5)
        ledger: Any | None = None,    # HPOLedger (V5)
    ) -> dict[str, Any]:
        """Produce the final run summary.

        V5: BestModelKeeper is the sole authority to approve exports.
        """
        # ── V5: BestModelKeeper makes the export decision ──────────
        if keeper is not None:
            best_result_obj = next(
                (r for r in reversed(state.all_results)
                 if r.experiment_id == state.best_experiment_id and r.is_successful),
                None,
            )
            if best_result_obj is not None:
                keeper_decision = keeper.record_or_reject(
                    verdict=verdict,
                    result=best_result_obj,
                    baseline_score=state.baseline_score,
                    ledger=ledger,
                )
                logger.info(
                    "BestModelKeeper: exported=%s, reason=%s",
                    keeper_decision.exported, keeper_decision.reason,
                )
                state.push_message(
                    "BestModelKeeper",
                    f"{'Approved' if keeper_decision.exported else 'Rejected'}: {keeper_decision.reason[:120]}"
                )
                state.append_trace(
                    "keeper_decision",
                    exported=keeper_decision.exported,
                    reason=keeper_decision.reason,
                    needs_s1_reentry=keeper_decision.needs_s1_reentry,
                    manifest=keeper_decision.manifest.to_dict() if keeper_decision.manifest else None,
                )

        state.append_trace(
            "final_keeper_promotion",
            model_name=state.best_model_name,
            best_score=state.best_score,
            best_experiment_id=state.best_experiment_id,
            best_selection_score=state.best_selection_score,
            raw_best_score=state.raw_best_score,
            raw_best_model=state.raw_best_model_name,
            raw_best_experiment_id=state.raw_best_experiment_id,
            judge_approved=verdict.approved,
        )
        evidence_ledger = audit_v4_evidence_ledger(
            state.trace_events,
            data_intake=state.data_intake,
            hpo_history=state.hpo_history,
            final_summary={
                "best_model": state.best_model_name,
                "best_score": state.best_score,
                "best_selection_score": state.best_selection_score,
                "raw_best_model": state.raw_best_model_name,
                "raw_best_score": state.raw_best_score,
            },
        )
        # Write trace to file
        self._write_trace(state, run_dir)
        preprocessing_branch_report_path = self._write_preprocessing_branch_report(state, run_dir)
        domain_branch_comparison_path = self._write_domain_branch_comparison(state, run_dir)
        protected_retry_digest_path = self._write_protected_retry_digest(state, run_dir)
        weak_branches, promising_branches, branch_summary = self._branch_signal_lists(state)
        ceiling_assessment = self._build_ceiling_assessment(state, verdict)
        ceiling_assessment_path = os.path.join(run_dir, "ceiling_assessment.json")
        try:
            with open(ceiling_assessment_path, "w", encoding="utf-8") as handle:
                json.dump(ceiling_assessment, handle, indent=2, default=str)
        except Exception as exc:
            logger.warning("Failed to write ceiling assessment: %s", exc)
        state.trusted_validation_summary = {
            "validation_backend": verdict.validation_backend,
            "validation_fold_scores": verdict.validation_fold_scores,
            "validation_refit_per_fold": verdict.validation_refit_per_fold,
            "validation_leakage_safe": verdict.validation_leakage_safe,
            "cv_score": verdict.cv_score,
            "cv_std": verdict.cv_std,
            "validation_noise_summary": dict(verdict.validation_noise_summary or {}),
        }
        state.ceiling_confidence = str(ceiling_assessment.get("ceiling_confidence", "unknown"))

        state.push_message(
            "Judge",
            f"{'APPROVED' if verdict.approved else 'REJECTED'} — "
            f"score={verdict.score:.4f}, cv={verdict.cv_score:.4f}±{verdict.cv_std:.4f}"
        )
        if status_callback:
            status_callback(
                event="completed",
                current_round=state.current_round,
                best_score=state.best_score,
                best_model=state.best_model_name,
                messages=state.agent_messages,
                queue_info=state.experiment_queue.to_dict(),
                hpo_status=summarize_hpo_history(state.hpo_history),
                hpo_history=state.hpo_history,
                hpo_active_trial=state.hpo_active_trial,
                **self._status_evidence_fields(state),
            )

        summary = {
            "run_id": state.run_id,
            "architecture": "v4_pipeline",
            "status": "target_met" if state.target_met else "completed",
            "best_score": state.best_score,
            "best_model": state.best_model_name,
            "best_experiment_id": state.best_experiment_id,
            "best_selection_score": state.best_selection_score,
            "trusted_best_score": state.best_score,
            "trusted_best_model": state.best_model_name,
            "raw_best_score": state.raw_best_score,
            "raw_best_model": state.raw_best_model_name,
            "raw_best_experiment_id": state.raw_best_experiment_id,
            "baseline_score": state.baseline_score,
            "improvement_over_baseline": round(state.best_score - state.baseline_score, 4),
            "best_threshold": state.best_threshold,
            "threshold_optimized_score": state.threshold_optimized_score,
            "threshold_optimization_path": state.threshold_optimization_path,
            "rounds_completed": state.current_round,
            "experiments_run": len(state.all_results),
            "experiments_successful": len([r for r in state.all_results if r.is_successful]),
            "escalation_count": state.escalation_count,
            "processing_pivot_count": state.processing_pivot_count,
            "goal_recovery_count": state.goal_recovery_count,
            "goal_loop_enabled": state.goal_loop_enabled,
            "goal_round_extension_budget": state.goal_round_extension_budget,
            "protected_goal_round_extension_budget": state.protected_goal_round_extension_budget,
            "effective_round_limit": self._loop_round_limit(state),
            "target_score": state.target_score,
            "target_met": state.target_met,
            "task_type": state.task_type,
            "task_subtype": state.task_subtype,
            "data_intake_status": state.data_intake.get("target_status", ""),
            "target_repair_applied": bool(state.data_intake.get("repair_applied", False)),
            "rows_before_intake": state.data_intake.get("rows_before"),
            "rows_after_intake": state.data_intake.get("rows_after"),
            "blocked_before_training": bool(state.data_intake.get("blocked", False)),
            "data_intake_artifacts": state.data_intake.get("artifacts", {}),
            "judge_verdict": verdict.to_dict(),
            "validation_backend": verdict.validation_backend,
            "validation_fold_scores": verdict.validation_fold_scores,
            "validation_refit_per_fold": verdict.validation_refit_per_fold,
            "validation_leakage_safe": verdict.validation_leakage_safe,
            "llm_stats": self.brain.stats(),
            "agent_messages": state.agent_messages,
            "trace_file": os.path.join(run_dir, "v4_trace.jsonl"),
            "hpo_status": summarize_hpo_history(state.hpo_history),
            "hpo_history": state.hpo_history,
            "hpo_active_trial": state.hpo_active_trial,
            "hpo_best_cv_score": max(
                [float(item.get("best_cv_score", 0.0) or 0.0) for item in state.hpo_history],
                default=0.0,
            ),
            "hpo_stop_reason": summarize_hpo_history(state.hpo_history).get("stop_reason", ""),
            "evidence_ledger": evidence_ledger,
            "task_awareness_report_path": os.path.join(run_dir, "task_awareness_report.json"),
            "task_awareness_decision_path": os.path.join(run_dir, "task_awareness_decision.json"),
            "god_supervisor_awareness_brief_path": os.path.join(run_dir, "god_supervisor_awareness_brief.json"),
            "awareness_status": state.awareness_status,
            "big_awareness_board": state.big_awareness_board,
            "agent_proposals": state.agent_proposals,
            "team_consensus": state.team_consensus,
            "god_supervisor_decision": state.god_supervisor_decision,
            "stage3_action_plan": state.stage3_action_plan,
            "coding_agent_status": state.coding_agent_status,
            "coding_agent_patch_report_path": os.path.join(run_dir, "coding_agent_patch_report.json"),
            "awareness_artifacts": {
                "big_awareness_board_path": os.path.join(run_dir, "big_awareness_board.json"),
                "agent_proposals_path": os.path.join(run_dir, "agent_proposals.json"),
                "team_consensus_path": os.path.join(run_dir, "team_consensus_decision.json"),
                "god_supervisor_decision_path": os.path.join(run_dir, "god_supervisor_decision.json"),
                "coding_agent_report_path": os.path.join(run_dir, "coding_agent_patch_report.json"),
            },
            "preprocessing_branch_report_path": preprocessing_branch_report_path,
            "domain_branch_comparison_path": domain_branch_comparison_path,
            "protected_retry_status": state.protected_retry_status,
            "protected_retry_digest": state.protected_retry_digest,
            "protected_retry_digest_path": protected_retry_digest_path,
            "weak_preprocessing_branches": weak_branches,
            "promising_preprocessing_branches": promising_branches,
            "preprocessing_branch_summary": branch_summary,
            "trusted_validation_summary": state.trusted_validation_summary,
            "ceiling_confidence": state.ceiling_confidence,
            "ceiling_assessment": ceiling_assessment,
            "ceiling_assessment_path": ceiling_assessment_path,
            "target_repair_bias_report": state.data_intake.get("target_repair_bias_report", {}),
            "duplicate_grouping_audit": state.data_intake.get("duplicate_grouping_audit", {}),
            "agent_capability_brief": state.profile.get("agent_capability_brief", {}),
        }

        logger.info("=" * 60)
        logger.info("V4 Pipeline complete: %s", state.run_id)
        logger.info("Best: %s = %.4f (baseline: %.4f, target: %.4f)",
                     state.best_model_name, state.best_score, state.baseline_score, state.target_score)
        logger.info("Rounds: %d, Experiments: %d, Escalations: %d",
                     state.current_round, len(state.all_results), state.escalation_count)
        logger.info("Judge: %s", "APPROVED" if verdict.approved else "REJECTED")
        logger.info("=" * 60)

        return summary

    def _status_evidence_fields(self, state: V4RunState) -> dict[str, Any]:
        return {
            "best_selection_score": float(state.best_selection_score or 0.0),
            "trusted_best_score": float(state.best_score or 0.0),
            "trusted_best_model": state.best_model_name,
            "raw_best_score": float(state.raw_best_score or 0.0),
            "raw_best_model": state.raw_best_model_name,
            "raw_best_model_name": state.raw_best_model_name,
            "raw_best_experiment_id": state.raw_best_experiment_id,
            "trusted_validation_summary": state.trusted_validation_summary,
            "ceiling_confidence": state.ceiling_confidence,
            "protected_retry_status": state.protected_retry_status,
            "protected_retry_digest_path": state.protected_retry_digest_path,
            "awareness_status": state.awareness_status,
            "big_awareness_board": state.big_awareness_board,
            "agent_proposals": state.agent_proposals,
            "team_consensus": state.team_consensus,
            "god_supervisor_decision": state.god_supervisor_decision,
            "stage3_action_plan": state.stage3_action_plan,
            "coding_agent_status": state.coding_agent_status,
            "coding_agent_patch_report_path": os.path.join(state.run_dir, "coding_agent_patch_report.json") if state.run_dir else "",
        }

    def _result_selection_score(self, result: ExperimentResult) -> float:
        return float(result.selection_score or result.score or 0.0)

    def _selection_score(self, result: ExperimentResult) -> float:
        """Conservative keeper score, with limited credit for strong HPO CV proof."""
        raw_score = float(result.score or 0.0)
        base_score = self._selection_score_from_values(raw_score, result.overfitting_gap)
        hpo_evidence = result.hpo_evidence or {}
        cv_score = float(hpo_evidence.get("best_cv_score", 0.0) or 0.0)
        if cv_score <= 0.0:
            return base_score

        gap = max(0.0, float(result.overfitting_gap or 0.0))
        if cv_score < raw_score - 0.025:
            return base_score - min(0.005, (raw_score - cv_score) * 0.1)
        if gap > 0.10 or cv_score < raw_score - 0.01:
            return base_score

        cv_support = max(0.0, cv_score - base_score)
        credit = min(0.008, cv_support * 0.35)
        if cv_score >= 0.80:
            credit += min(0.003, max(0.0, cv_score - 0.80) * 0.05)
        return min(raw_score, base_score + credit)

    def _selection_score_from_values(self, score: float, overfitting_gap: float) -> float:
        gap = max(0.0, float(overfitting_gap))
        if gap <= 0.05:
            penalty = 0.1 * gap
        elif gap <= 0.12:
            penalty = 0.005 + 0.2 * (gap - 0.05)
        else:
            penalty = 0.019 + 0.5 * (gap - 0.12)
        return float(score) - penalty


    def _preprocessing_branch_summary(self, state: V4RunState) -> dict[str, dict[str, Any]]:
        summary: dict[str, dict[str, Any]] = {}
        for result in state.all_results:
            branch = str(getattr(result, "preprocessing_branch", "") or "").strip() or "legacy_shared"
            bucket = summary.setdefault(
                branch,
                {
                    "run_count": 0,
                    "success_count": 0,
                    "failure_count": 0,
                    "improvement_count": 0,
                    "best_score": 0.0,
                    "avg_score": 0.0,
                    "selection_score_avg": 0.0,
                    "last_score": 0.0,
                    "templates": [],
                    "domain_first": self._is_domain_first_branch(branch),
                    },
            )
            bucket["run_count"] += 1
            bucket["last_score"] = float(result.score or 0.0)
            bucket["best_score"] = max(float(bucket["best_score"]), float(result.score or 0.0))
            if result.is_successful:
                bucket["success_count"] += 1
            else:
                bucket["failure_count"] += 1
            if float(result.score or 0.0) >= float(state.baseline_score or 0.0) + IMPROVEMENT_THRESHOLD:
                bucket["improvement_count"] += 1
            if getattr(result, "template_id", "") and result.template_id not in bucket["templates"]:
                bucket["templates"].append(result.template_id)

        for branch, bucket in summary.items():
            scores = [
                float(item.score or 0.0)
                for item in state.all_results
                if (str(getattr(item, "preprocessing_branch", "") or "").strip() or "legacy_shared") == branch
            ]
            selection_scores = [
                float(item.selection_score or item.score or 0.0)
                for item in state.all_results
                if (str(getattr(item, "preprocessing_branch", "") or "").strip() or "legacy_shared") == branch
            ]
            if scores:
                bucket["avg_score"] = round(float(sum(scores) / len(scores)), 4)
            if selection_scores:
                bucket["selection_score_avg"] = round(float(sum(selection_scores) / len(selection_scores)), 4)
        return summary

    def _branch_signal_lists(self, state: V4RunState) -> tuple[list[str], list[str], dict[str, dict[str, Any]]]:
        summary = self._preprocessing_branch_summary(state)
        weak: list[str] = []
        promising: list[str] = []
        best_score = float(state.best_score or 0.0)
        baseline = float(state.baseline_score or 0.0)
        for branch, bucket in summary.items():
            run_count = int(bucket.get("run_count", 0) or 0)
            best_branch_score = float(bucket.get("best_score", 0.0) or 0.0)
            failure_count = int(bucket.get("failure_count", 0) or 0)
            improvement_count = int(bucket.get("improvement_count", 0) or 0)
            if run_count >= 2 and (
                failure_count >= 2
                or (improvement_count == 0 and best_branch_score <= baseline + IMPROVEMENT_THRESHOLD)
                or best_branch_score < max(0.0, best_score - 0.04)
            ):
                weak.append(branch)
            if improvement_count > 0 or best_branch_score >= max(best_score - 0.01, baseline + IMPROVEMENT_THRESHOLD):
                promising.append(branch)
        return weak, promising, summary

    def _is_domain_first_branch(self, branch_name: str) -> bool:
        return str(branch_name or "").strip() in {
            "position_relative_athletic_linear_safe",
            "position_missingness_strategy_tree",
        }

    def _trace_preprocessing_branch_state(self, state: V4RunState, result: ExperimentResult) -> None:
        branch = str(result.preprocessing_branch or "").strip() or "legacy_shared"
        weak, promising, summary = self._branch_signal_lists(state)
        branch_summary = summary.get(branch, {})
        state.append_trace(
            "preprocessing_branch_evaluated",
            branch_name=branch,
            branch_summary=branch_summary,
            weak_branches=weak,
            promising_branches=promising,
        )

    def _is_weak_accuracy_state(self, state: V4RunState) -> bool:
        best_score = float(state.best_score or 0.0)
        baseline_score = float(state.baseline_score or 0.0)
        target_score = float(state.target_score or 0.0)
        target_gap = max(target_score - best_score, 0.0)
        low_absolute_score = best_score < min(max(target_score - 0.10, 0.0), 0.82)
        low_baseline_lift = baseline_score > 0 and (best_score - baseline_score) < 0.01
        exhausted_rounds = state.current_round >= 2 or state.rounds_without_improvement >= 2
        return bool(
            not state.target_met
            and exhausted_rounds
            and (
                low_absolute_score
                or target_gap >= 0.08
                or low_baseline_lift
            )
        )

    def _build_template_experiment(
        self,
        template: ExperimentTemplate,
        *,
        reason: str,
        source: ExperimentSource,
        priority: float,
        retry_kind: str,
    ) -> Experiment:
        return Experiment(
            name=f"{retry_kind}_{template.template_id}",
            model_name=template.model_name,
            reason=reason,
            source=source,
            priority=priority,
            feature_strategy=template.feature_strategy or "pass_through",
            preprocessing=template.preprocessing_branch,
            preprocessing_branch=template.preprocessing_branch,
            balancing=template.default_balancing,
            hpo_trials=max(10, template.default_hpo_trials),
            template_id=template.template_id,
            retry_kind=retry_kind,
        )

    def _protected_retry_kind(self, retry_name: str) -> str:
        return f"protected_domain:{retry_name}"

    def _protected_retry_name_from_experiment(self, experiment: Experiment | None) -> str:
        raw = str(getattr(experiment, "retry_kind", "") or "")
        prefix = "protected_domain:"
        return raw[len(prefix):] if raw.startswith(prefix) else ""

    def _ensure_protected_retry_state(self, state: V4RunState) -> dict[str, dict[str, Any]]:
        for index, retry_name in enumerate(PROTECTED_DOMAIN_RETRY_ORDER, start=1):
            bucket = state.protected_retry_status.setdefault(
                retry_name,
                {
                    "order": index,
                    "status": "unseen",
                    "template_id": "",
                    "model_name": "",
                    "trusted_delta": None,
                    "trusted_snapshot": {},
                    "slice_audit": {},
                },
            )
            bucket.setdefault("order", index)
            bucket.setdefault("status", "unseen")
            bucket.setdefault("template_id", "")
            bucket.setdefault("model_name", "")
            bucket.setdefault("trusted_delta", None)
            bucket.setdefault("trusted_snapshot", {})
            bucket.setdefault("slice_audit", {})
        return state.protected_retry_status

    def _protected_retry_is_terminal(self, status: str) -> bool:
        normalized = str(status or "").strip().lower()
        return normalized in {"completed", "failed"} or normalized.startswith("skipped_") or normalized.startswith("blocked_")

    def _protected_retry_path_eligible(self, state: V4RunState) -> bool:
        return bool(
            state.goal_loop_enabled
            and not state.target_met
            and state.task_type == "classification"
            and state.task_subtype == "binary_classification"
            and bool(state.profile.get("sports_combine_signals", False))
        )

    def _protected_domain_retries_exhausted(self, state: V4RunState) -> bool:
        if not self._protected_retry_path_eligible(state):
            return True
        entries = self._ensure_protected_retry_state(state)
        return all(self._protected_retry_is_terminal(str(item.get("status", ""))) for item in entries.values())

    def _grant_protected_goal_round_extensions(
        self,
        *,
        state: V4RunState,
        requested: int,
        retry_names: list[str] | None = None,
    ) -> int:
        if not self._protected_retry_path_eligible(state):
            return 0
        remaining = max(
            0,
            int(state.max_protected_goal_round_extensions) - int(state.protected_goal_round_extension_budget),
        )
        if remaining <= 0:
            return 0
        granted = min(max(0, int(requested)), remaining)
        state.protected_goal_round_extension_budget += granted
        state.append_trace(
            "protected_goal_round_extensions_granted",
            granted=granted,
            total_budget=state.protected_goal_round_extension_budget,
            retry_names=list(retry_names or []),
        )
        return granted

    def _validate_specific_result(
        self,
        *,
        state: V4RunState,
        result: ExperimentResult,
        X_train: pd.DataFrame,
        y_train: pd.Series,
        X_val: pd.DataFrame,
        y_val: pd.Series,
        dispatcher: V4PreprocessingDispatcher | None,
        X_train_raw: pd.DataFrame | None,
        X_val_raw: pd.DataFrame | None,
        clues: dict[str, Any],
    ) -> JudgeVerdict:
        X_train_eval, X_val_eval = self._resolve_matrices_for_result(result, X_train, X_val, dispatcher)
        return self.judge.validate(
            result=result,
            X_train=X_train_eval,
            y_train=y_train,
            X_val=X_val_eval,
            y_val=y_val,
            task_type=state.task_type,
            target_score=state.target_score,
            X_train_raw=X_train_raw,
            X_val_raw=X_val_raw,
            clues=clues,
            target_repair_bias_report=state.data_intake.get("target_repair_bias_report", {}),
            duplicate_grouping_audit=state.data_intake.get("duplicate_grouping_audit", {}),
            ceiling_confidence=self._derive_ceiling_confidence(state),
        )

    def _trusted_validation_snapshot(
        self,
        result: ExperimentResult,
        verdict: JudgeVerdict,
        dispatcher: V4PreprocessingDispatcher | None = None,
    ) -> dict[str, Any]:
        snapshot = {
            "experiment_id": result.experiment_id,
            "experiment_name": result.experiment_name,
            "template_id": result.template_id,
            "model_name": result.model_name,
            "score": float(result.score or 0.0),
            "selection_score": float(result.selection_score or 0.0),
            "trusted_cv_score": float(verdict.cv_score or 0.0),
            "trusted_cv_std": float(verdict.cv_std or 0.0),
            "validation_backend": verdict.validation_backend,
            "validation_leakage_safe": bool(verdict.validation_leakage_safe),
            "validation_noise_summary": dict(verdict.validation_noise_summary or {}),
        }
        branch_metadata = self._resolve_branch_metadata_for_result(result, dispatcher)
        if branch_metadata:
            snapshot["branch_metadata"] = branch_metadata
        return snapshot

    def _capture_protected_retry_anchor(
        self,
        *,
        state: V4RunState,
        X_train: pd.DataFrame,
        y_train: pd.Series,
        X_val: pd.DataFrame,
        y_val: pd.Series,
        dispatcher: V4PreprocessingDispatcher | None,
        X_train_raw: pd.DataFrame | None,
        X_val_raw: pd.DataFrame | None,
        clues: dict[str, Any],
    ) -> bool:
        if state.protected_retry_anchor:
            return True
        best = max(
            [item for item in state.all_results if item.is_successful],
            key=self._result_selection_score,
            default=None,
        )
        if best is None:
            return False
        verdict = self._validate_specific_result(
            state=state,
            result=best,
            X_train=X_train,
            y_train=y_train,
            X_val=X_val,
            y_val=y_val,
            dispatcher=dispatcher,
            X_train_raw=X_train_raw,
            X_val_raw=X_val_raw,
            clues=clues,
        )
        snapshot = self._trusted_validation_snapshot(best, verdict, dispatcher)
        state.protected_retry_anchor = snapshot
        state.protected_retry_digest.setdefault("retry_order", list(PROTECTED_DOMAIN_RETRY_ORDER))
        state.protected_retry_digest["anchor_snapshot"] = snapshot
        state.protected_retry_digest["activation_round"] = state.current_round
        state.append_trace(
            "protected_domain_anchor_captured",
            experiment_id=best.experiment_id,
            template_id=best.template_id,
            trusted_cv_score=snapshot["trusted_cv_score"],
        )
        return True

    def _select_stronger_domain_result(self, state: V4RunState) -> ExperimentResult | None:
        domain_results = [
            result
            for result in state.all_results
            if result.is_successful and self._is_domain_first_branch(result.preprocessing_branch)
        ]
        return max(domain_results, key=self._result_selection_score, default=None)

    def _build_slice_audit(
        self,
        *,
        result: ExperimentResult,
        X_train: pd.DataFrame,
        X_val: pd.DataFrame,
        y_val: pd.Series,
        dispatcher: V4PreprocessingDispatcher | None,
        X_val_raw: pd.DataFrame | None,
    ) -> dict[str, Any]:
        if X_val_raw is None or result.model_object is None:
            return {"eligible": False, "reason": "missing_validation_context", "slices": []}
        _, X_val_eval = self._resolve_matrices_for_result(result, X_train, X_val, dispatcher)
        preds = result.model_object.predict(X_val_eval)
        eval_frame = X_val_raw.reset_index(drop=True).copy()
        eval_frame["__truth"] = y_val.reset_index(drop=True)
        eval_frame["__pred"] = pd.Series(preds).reset_index(drop=True)
        min_support = max(40, int(math.ceil(len(eval_frame) * 0.03)))
        slice_rows: list[dict[str, Any]] = []
        for column in ("Position", "Position_Type", "Year"):
            if column not in eval_frame.columns:
                continue
            for value, subset in eval_frame.groupby(column, dropna=False):
                support = int(len(subset))
                if support < min_support:
                    continue
                score = float((subset["__truth"] == subset["__pred"]).mean())
                slice_rows.append(
                    {
                        "column": column,
                        "value": "__MISSING__" if pd.isna(value) else str(value),
                        "support": support,
                        "accuracy": round(score, 4),
                    }
                )
        slice_rows.sort(key=lambda item: (item["accuracy"], -item["support"], item["column"], item["value"]))
        if not slice_rows:
            return {
                "eligible": False,
                "reason": "insufficient_slice_support",
                "minimum_support": min_support,
                "slices": [],
            }
        worst = slice_rows[0]
        return {
            "eligible": True,
            "minimum_support": min_support,
            "worst_slice": worst,
            "slices": slice_rows[:12],
        }

    def _queue_protected_domain_retry(
        self,
        *,
        state: V4RunState,
        clues: dict[str, Any],
        deduction: dict[str, Any],
        X_train: pd.DataFrame | None,
        y_train: pd.Series | None,
        X_val: pd.DataFrame | None,
        y_val: pd.Series | None,
        dispatcher: V4PreprocessingDispatcher | None,
        X_train_raw: pd.DataFrame | None,
        X_val_raw: pd.DataFrame | None,
    ) -> int:
        if not self._protected_retry_path_eligible(state):
            return 0
        entries = self._ensure_protected_retry_state(state)
        if not state.protected_retry_anchor and all(item is not None for item in (X_train, y_train, X_val, y_val)):
            self._capture_protected_retry_anchor(
                state=state,
                X_train=X_train,
                y_train=y_train,
                X_val=X_val,
                y_val=y_val,
                dispatcher=dispatcher,
                X_train_raw=X_train_raw,
                X_val_raw=X_val_raw,
                clues=clues,
            )

        for retry_name in PROTECTED_DOMAIN_RETRY_ORDER:
            entry = entries[retry_name]
            status = str(entry.get("status", "unseen") or "unseen")
            if status in {"queued", "running"}:
                return 0
            if self._protected_retry_is_terminal(status):
                continue

            template_id = ""
            slice_audit: dict[str, Any] = {}
            if retry_name == "position_relative_composite_only":
                template_id = "stage2_logreg_position_relative_domain_hpo"
            elif retry_name == "missingness_position_interaction":
                template_id = "stage2_rf_position_missingness_strategy_hpo"
            elif retry_name == "subgroup_error_slice_retry":
                stronger = self._select_stronger_domain_result(state)
                if stronger is None or any(item is None for item in (X_train, X_val, y_val)):
                    entry["status"] = "blocked_missing_domain_anchor"
                    state.append_trace("protected_domain_retry_blocked", retry_name=retry_name, reason="missing_domain_anchor")
                    continue
                slice_audit = self._build_slice_audit(
                    result=stronger,
                    X_train=X_train,
                    X_val=X_val,
                    y_val=y_val,
                    dispatcher=dispatcher,
                    X_val_raw=X_val_raw,
                )
                entry["slice_audit"] = slice_audit
                if not slice_audit.get("eligible", False):
                    entry["status"] = "skipped_insufficient_slice_support"
                    state.append_trace(
                        "protected_domain_retry_skipped",
                        retry_name=retry_name,
                        reason=slice_audit.get("reason", "insufficient_slice_support"),
                    )
                    continue
                if stronger.preprocessing_branch == "position_missingness_strategy_tree":
                    template_id = "stage2_rf_position_missingness_strategy_hpo"
                else:
                    template_id = "stage2_logreg_position_relative_domain_hpo"
            elif retry_name == "domain_tree_boosted_retry":
                template_id = "stage2_histgbm_position_relative_domain_hpo"

            template = get_template(template_id)
            if template is None:
                entry["status"] = "blocked_missing_template"
                state.append_trace("protected_domain_retry_blocked", retry_name=retry_name, reason="missing_template", template_id=template_id)
                continue

            reason = (
                f"Protected domain retry {entry['order']}/{len(PROTECTED_DOMAIN_RETRY_ORDER)}: "
                f"{retry_name.replace('_', ' ')} under trusted validation."
            )
            experiment = self._build_template_experiment(
                template,
                reason=reason,
                source=ExperimentSource.ADAPT,
                priority=0.99 - entry["order"] * 0.01,
                retry_kind=self._protected_retry_kind(retry_name),
            )
            experiment.hpo_timeout_seconds = 90 if retry_name in PROTECTED_DOMAIN_HPO_RETRIES else experiment.hpo_timeout_seconds
            experiment.hpo_trials = max(experiment.hpo_trials, 12) if retry_name in PROTECTED_DOMAIN_HPO_RETRIES else experiment.hpo_trials
            if slice_audit:
                experiment.feature_instructions = {**experiment.feature_instructions, "slice_audit": slice_audit}
            if not self._queue_experiment_if_new(state=state, experiment=experiment, agent_label="ProtectedRetry"):
                entry["status"] = "blocked_duplicate_signature"
                state.append_trace("protected_domain_retry_blocked", retry_name=retry_name, reason="duplicate_signature", template_id=template.template_id)
                continue

            entry["status"] = "queued"
            entry["template_id"] = template.template_id
            entry["model_name"] = template.model_name
            if slice_audit:
                entry["slice_audit"] = slice_audit
            self._grant_protected_goal_round_extensions(state=state, requested=1, retry_names=[retry_name])
            state.push_message("ProtectedRetry", f"Queued {retry_name} via {template.template_id}.")
            state.append_trace(
                "protected_domain_retry_queued",
                retry_name=retry_name,
                template_id=template.template_id,
                model_name=template.model_name,
                slice_audit=slice_audit,
            )
            return 1
        return 0

    def _record_protected_retry_outcome(
        self,
        *,
        state: V4RunState,
        experiment: Experiment,
        result: ExperimentResult,
        X_train: pd.DataFrame,
        y_train: pd.Series,
        X_val: pd.DataFrame,
        y_val: pd.Series,
        dispatcher: V4PreprocessingDispatcher | None,
        X_train_raw: pd.DataFrame | None,
        X_val_raw: pd.DataFrame | None,
        clues: dict[str, Any],
    ) -> None:
        retry_name = self._protected_retry_name_from_experiment(experiment)
        if not retry_name:
            return
        entry = self._ensure_protected_retry_state(state)[retry_name]
        entry["template_id"] = result.template_id or entry.get("template_id", "")
        entry["model_name"] = result.model_name or entry.get("model_name", "")
        if result.status == ExperimentStatus.FAILED or not result.is_successful:
            entry["status"] = "failed"
            state.append_trace(
                "protected_domain_retry_failed",
                retry_name=retry_name,
                template_id=entry.get("template_id", ""),
                error_message=result.error_message,
            )
            return
        verdict = self._validate_specific_result(
            state=state,
            result=result,
            X_train=X_train,
            y_train=y_train,
            X_val=X_val,
            y_val=y_val,
            dispatcher=dispatcher,
            X_train_raw=X_train_raw,
            X_val_raw=X_val_raw,
            clues=clues,
        )
        snapshot = self._trusted_validation_snapshot(result, verdict, dispatcher)
        anchor = state.protected_retry_anchor or {}
        anchor_score = float(anchor.get("trusted_cv_score", 0.0) or 0.0)
        current_score = float(snapshot.get("trusted_cv_score", 0.0) or 0.0)
        noise_summary = snapshot.get("validation_noise_summary", {}) or {}
        trusted_noise = float(noise_summary.get("trusted_validation_noise", 0.0) or 0.0)
        trusted_delta = round(current_score - anchor_score, 4)
        entry["status"] = "completed"
        entry["trusted_snapshot"] = snapshot
        entry["trusted_delta"] = trusted_delta
        entry["trusted_noise"] = trusted_noise
        entry["improved_beyond_noise"] = (
            str(noise_summary.get("noise_status", "trusted") or "trusted") == "trusted"
            and trusted_delta > trusted_noise
        )
        state.protected_retry_digest["anchor_snapshot"] = dict(state.protected_retry_anchor or {})
        state.protected_retry_digest["retry_order"] = list(PROTECTED_DOMAIN_RETRY_ORDER)
        state.protected_retry_digest["retry_outcomes"] = {
            name: dict(payload) for name, payload in self._ensure_protected_retry_state(state).items()
        }
        state.protected_retry_digest["final_conclusion"] = self._derive_protected_retry_conclusion(state)
        state.append_trace(
            "protected_domain_retry_completed",
            retry_name=retry_name,
            template_id=result.template_id,
            trusted_cv_score=current_score,
            trusted_delta=trusted_delta,
            trusted_validation_noise=trusted_noise,
        )

    def _derive_protected_retry_conclusion(self, state: V4RunState) -> str:
        if not self._protected_retry_path_eligible(state):
            return ""
        entries = self._ensure_protected_retry_state(state)
        anchor = state.protected_retry_anchor or {}
        if not anchor:
            return "validation_uncertain"
        if not self._protected_domain_retries_exhausted(state):
            return ""
        comparable = 0
        for payload in entries.values():
            snapshot = dict(payload.get("trusted_snapshot", {}) or {})
            noise_summary = dict(snapshot.get("validation_noise_summary", {}) or {})
            noise_status = str(noise_summary.get("noise_status", "") or "")
            if noise_status != "trusted":
                continue
            comparable += 1
            trusted_delta = float(payload.get("trusted_delta", 0.0) or 0.0)
            trusted_noise = float(noise_summary.get("trusted_validation_noise", 0.0) or 0.0)
            if trusted_delta > trusted_noise:
                return "architecture_gap_supported"
        if comparable <= 0:
            return "validation_uncertain"
        return "data_ceiling_supported"

    def _write_protected_retry_digest(self, state: V4RunState, run_dir: str) -> str:
        if not state.protected_retry_status and not state.protected_retry_anchor:
            return ""
        digest = {
            "run_id": state.run_id,
            "eligible": self._protected_retry_path_eligible(state),
            "anchor_snapshot": dict(state.protected_retry_anchor or {}),
            "retry_order": list(PROTECTED_DOMAIN_RETRY_ORDER),
            "retry_outcomes": {
                name: dict(payload) for name, payload in self._ensure_protected_retry_state(state).items()
            },
            "final_conclusion": self._derive_protected_retry_conclusion(state),
        }
        path = os.path.join(run_dir, "protected_domain_retry_digest.json")
        try:
            with open(path, "w", encoding="utf-8") as handle:
                json.dump(digest, handle, indent=2, default=str)
        except Exception as exc:
            logger.warning("Failed to write protected retry digest: %s", exc)
            return ""
        state.protected_retry_digest = digest
        state.protected_retry_digest_path = path
        return path

    def _queued_template_ids(self, state: V4RunState) -> set[str]:
        return {
            str(item.template_id).strip()
            for item in state.experiment_queue.experiments
            if str(item.template_id).strip()
        }

    def _queued_preprocessing_branches(self, state: V4RunState) -> set[str]:
        return {
            str(item.preprocessing_branch).strip()
            for item in state.experiment_queue.experiments
            if str(item.preprocessing_branch).strip()
        }

    def _maybe_queue_processing_pivot_experiments(
        self,
        *,
        state: V4RunState,
        clues: dict[str, Any],
        deduction: dict[str, Any],
        awareness_report: Any,
        dependency_report: dict[str, Any],
    ) -> int:
        if state.task_type != "classification":
            return 0
        if state.processing_pivot_count >= 2:
            return 0

        selector_profile = self._build_selector_profile(state, clues, deduction)
        if not selector_profile.get("preprocessing_pivot_needed"):
            return 0

        skill_hints = self.skill_injector.match_skills(selector_profile)
        kb_hints = self._build_selector_kb_hints(selector_profile, clues, deduction, state)
        selection = select_experiment_templates(
            profile=selector_profile,
            clues=clues,
            deduction=deduction,
            awareness=awareness_report,
            dependency_report=dependency_report,
            available_models=_available_models(state.task_type),
            skill_hints=skill_hints,
            kb_hints=kb_hints,
        )
        if not selection.priority_order:
            return 0

        tried_templates = set(selector_profile.get("tried_templates", []) or []) | self._queued_template_ids(state)
        tried_branches = set(selector_profile.get("tried_preprocessing_branches", []) or []) | self._queued_preprocessing_branches(state)

        unseen_branch_templates: list[ExperimentTemplate] = []
        fallback_templates: list[ExperimentTemplate] = []
        for template_id in selection.priority_order:
            template = get_template(template_id)
            if template is None or template.template_id in tried_templates:
                continue
            if self._slow_polynomial_tree_retry_block_reason(
                state=state,
                template=template,
                model_name=template.model_name,
            ):
                continue
            if template.preprocessing_branch and template.preprocessing_branch not in tried_branches:
                unseen_branch_templates.append(template)
            else:
                fallback_templates.append(template)

        chosen_templates = (unseen_branch_templates or fallback_templates)[:3]
        if not chosen_templates:
            return 0

        queued_count = 0
        queued_template_ids: list[str] = []
        for rank, template in enumerate(chosen_templates, start=1):
            reason = (
                f"Processing pivot #{state.processing_pivot_count + 1}: "
                f"validation score {state.best_score:.4f} remains below target, so try "
                f"{template.preprocessing_branch} via {template.template_id}."
            )
            experiment = self._build_template_experiment(
                template,
                reason=reason,
                source=ExperimentSource.ADAPT,
                priority=max(0.82, 0.95 - rank * 0.03),
                retry_kind="processing_pivot",
            )
            if self._queue_experiment_if_new(state=state, experiment=experiment, agent_label="ProcessingPivot"):
                queued_count += 1
                queued_template_ids.append(template.template_id)

        if queued_count <= 0:
            return 0

        state.processing_pivot_count += 1
        self._grant_goal_round_extensions(
            state=state,
            requested=queued_count,
            reason="processing pivot queued new preprocessing branches",
            templates=queued_template_ids,
        )
        state.push_message(
            "ProcessingPivot",
            f"Queued {queued_count} alternate preprocessing templates: "
            f"{', '.join(queued_template_ids)}",
        )
        state.append_trace(
            "processing_pivot_queued",
            count=queued_count,
            templates=queued_template_ids,
            selection=selection.to_dict(),
        )
        return queued_count

    def _maybe_replenish_goal_loop_queue(
        self,
        *,
        state: V4RunState,
        clues: dict[str, Any],
        deduction: dict[str, Any],
        awareness_report: Any,
        dependency_report: dict[str, Any],
        X_train: pd.DataFrame | None = None,
        y_train: pd.Series | None = None,
        X_val: pd.DataFrame | None = None,
        y_val: pd.Series | None = None,
        dispatcher: V4PreprocessingDispatcher | None = None,
        X_train_raw: pd.DataFrame | None = None,
        X_val_raw: pd.DataFrame | None = None,
    ) -> int:
        if not state.goal_loop_enabled or state.target_met:
            return 0
        if state.task_type != "classification":
            return 0
        protected_queued = self._queue_protected_domain_retry(
            state=state,
            clues=clues,
            deduction=deduction,
            X_train=X_train,
            y_train=y_train,
            X_val=X_val,
            y_val=y_val,
            dispatcher=dispatcher,
            X_train_raw=X_train_raw,
            X_val_raw=X_val_raw,
        )
        if protected_queued > 0:
            return protected_queued
        if state.goal_recovery_count >= 4 and self._protected_domain_retries_exhausted(state):
            return 0

        selector_profile = self._build_selector_profile(state, clues, deduction)
        skill_hints = self.skill_injector.match_skills(selector_profile)
        kb_hints = self._build_selector_kb_hints(selector_profile, clues, deduction, state)
        selection = select_experiment_templates(
            profile=selector_profile,
            clues=clues,
            deduction=deduction,
            awareness=awareness_report,
            dependency_report=dependency_report,
            available_models=_available_models(state.task_type),
            skill_hints=skill_hints,
            kb_hints=kb_hints,
        )
        if not selection.priority_order:
            return 0

        tried_templates = set(selector_profile.get("tried_templates", []) or []) | self._queued_template_ids(state)
        tried_branches = set(selector_profile.get("tried_preprocessing_branches", []) or []) | self._queued_preprocessing_branches(state)

        unseen_templates: list[ExperimentTemplate] = []
        unseen_branch_templates: list[ExperimentTemplate] = []
        for template_id in selection.priority_order:
            template = get_template(template_id)
            if template is None or template.template_id in tried_templates:
                continue
            if self._slow_polynomial_tree_retry_block_reason(
                state=state,
                template=template,
                model_name=template.model_name,
            ):
                continue
            unseen_templates.append(template)
            if template.preprocessing_branch and template.preprocessing_branch not in tried_branches:
                unseen_branch_templates.append(template)

        chosen_templates = (
            unseen_branch_templates[:3]
            if selector_profile.get("preprocessing_pivot_needed")
            else unseen_templates[:2]
        )
        if not chosen_templates:
            return 0

        queued_count = 0
        queued_template_ids: list[str] = []
        for rank, template in enumerate(chosen_templates, start=1):
            reason = (
                f"Goal-loop recovery #{state.goal_recovery_count + 1}: target {state.target_score:.4f} "
                f"is still unmet at {state.best_score:.4f}, so continue with {template.template_id}."
            )
            experiment = self._build_template_experiment(
                template,
                reason=reason,
                source=ExperimentSource.ADAPT,
                priority=max(0.8, 0.94 - rank * 0.03),
                retry_kind="goal_loop_recovery",
            )
            if self._queue_experiment_if_new(state=state, experiment=experiment, agent_label="GoalLoop"):
                queued_count += 1
                queued_template_ids.append(template.template_id)

        if queued_count <= 0:
            return 0

        state.goal_recovery_count += 1
        self._grant_goal_round_extensions(
            state=state,
            requested=queued_count,
            reason="goal-loop recovery queued additional safe templates",
            templates=queued_template_ids,
        )
        state.push_message(
            "GoalLoop",
            f"Replenished the queue with {queued_count} safe recovery template(s): "
            f"{', '.join(queued_template_ids)}",
        )
        state.append_trace(
            "goal_loop_queue_replenished",
            count=queued_count,
            templates=queued_template_ids,
            selection=selection.to_dict(),
        )
        return queued_count

    def _loop_round_limit(self, state: V4RunState) -> int:
        return int(
            state.max_rounds
            + max(0, state.goal_round_extension_budget)
            + max(0, state.protected_goal_round_extension_budget)
        )

    def _queue_experiment_if_new(
        self,
        *,
        state: V4RunState,
        experiment: Experiment,
        agent_label: str,
    ) -> bool:
        signature = experiment.signature()
        if signature in state.seen_experiment_signatures:
            state.push_message(
                agent_label,
                f"Skipped duplicate experiment {experiment.name}; the same runtime path already ran earlier in this V4 session.",
            )
            return False
        if any(existing.signature() == signature for existing in state.experiment_queue.experiments):
            return False
        state.experiment_queue.add(experiment)
        return True

    def _should_honor_awareness_stop(self, state: V4RunState, awareness_report: Any) -> bool:
        decision = getattr(awareness_report, "decision", None)
        if decision is None:
            return False
        decision_name = str(getattr(decision, "decision", "") or "").strip().lower()
        stop_recommended = bool(getattr(decision, "stop_recommended", False))
        if not stop_recommended:
            return False
        if decision_name not in {"stop_budget_exhausted", "stop_no_safe_action", "stop_target_met"}:
            return False
        state.push_message("Awareness", f"Honoring awareness stop: {decision_name}.")
        state.append_trace(
            "awareness_stop_honored",
            decision=decision_name,
            current_round=state.current_round,
            best_score=state.best_score,
            reasons=list(getattr(decision, "reasons", []) or []),
        )
        return True

    def _should_stop_for_evidence_plateau(self, state: V4RunState) -> bool:
        """Stop low-yield heavy tails once a small tabular run has strong evidence."""
        if state.target_met or state.current_round < 10:
            return False
        if not self._protected_domain_retries_exhausted(state):
            return False
        rows = int(
            state.profile.get("rows_after_intake")
            or state.profile.get("n_rows")
            or state.profile.get("row_count")
            or 0
        )
        if rows and rows > 5000:
            return False
        if state.rounds_without_improvement < 2 and state.current_round < 12:
            return False
        raw_best = max(float(state.raw_best_score or 0.0), float(state.best_score or 0.0))
        target_gap = float(state.target_score or 0.0) - raw_best
        if raw_best < 0.79 or target_gap <= 0.05:
            return False
        best_hpo_cv = self._trusted_cv_proxy(state)
        heavy_pending = [
            experiment.template_id or experiment.name
            for experiment in state.experiment_queue.experiments
            if experiment.status == ExperimentStatus.PENDING
            and experiment.model_name in {
                "CatBoost",
                "XGBoost",
                "LightGBM",
                "MLPClassifier",
                "VixanaTabularNNClassifier",
                "RandomForest",
                "ExtraTrees",
            }
        ]
        if not heavy_pending:
            return False
        if state.profile.get("sports_combine_signals", False):
            domain_results = [
                result
                for result in state.all_results
                if self._is_domain_first_branch(result.preprocessing_branch)
            ]
            if not domain_results:
                return False
            best_domain_score = max(float(result.score or 0.0) for result in domain_results)
            if best_domain_score < max(raw_best - 0.02, 0.78):
                return False
        if best_hpo_cv < max(0.795, raw_best - 0.008):
            return False
        state.push_message(
            "Budget",
            "Stopped the heavy tail after a CV-backed plateau; remaining candidates are unlikely to close the target gap efficiently.",
        )
        state.append_trace(
            "evidence_plateau_stop",
            raw_best_score=raw_best,
            trusted_best_score=state.best_score,
            best_selection_score=state.best_selection_score,
            best_hpo_cv=best_hpo_cv,
            target_gap=target_gap,
            pending_heavy_templates=heavy_pending[:8],
        )
        return True

    def _trusted_cv_proxy(self, state: V4RunState) -> float:
        result_cv_scores = [
            float(np.mean(result.cv_scores))
            for result in state.all_results
            if getattr(result, "cv_scores", None)
        ]
        hpo_scores = [
            float(item.get("best_cv_score", 0.0) or 0.0)
            for item in state.hpo_history
        ]
        return max(result_cv_scores + hpo_scores + [0.0])

    def _grant_goal_round_extensions(
        self,
        *,
        state: V4RunState,
        requested: int,
        reason: str,
        templates: list[str] | None = None,
    ) -> int:
        if not state.goal_loop_enabled or state.target_met:
            return 0
        remaining = max(0, int(state.max_goal_round_extensions) - int(state.goal_round_extension_budget))
        if remaining <= 0:
            return 0
        grant = min(max(int(requested), 0), remaining)
        if grant <= 0:
            return 0
        state.goal_round_extension_budget += grant
        state.push_message(
            "GoalLoop",
            f"Extended round budget by {grant} to exhaust newly queued safe moves ({reason}).",
        )
        state.append_trace(
            "goal_loop_round_budget_extended",
            grant=grant,
            reason=reason,
            templates=list(templates or []),
            effective_round_limit=self._loop_round_limit(state),
        )
        return grant

    def _maybe_extend_for_pending_safe_moves(self, state: V4RunState) -> int:
        if not state.goal_loop_enabled or state.target_met:
            return 0
        if state.experiment_queue.pending_count <= 0:
            return 0
        if state.current_round < self._loop_round_limit(state):
            return 0
        pending_safe = [
            experiment
            for experiment in state.experiment_queue.experiments
            if experiment.status == ExperimentStatus.PENDING and experiment.template_id
        ]
        if not pending_safe:
            return 0
        return self._grant_goal_round_extensions(
            state=state,
            requested=min(len(pending_safe), 2),
            reason="safe template experiments were already queued when the round cap was reached",
            templates=[experiment.template_id for experiment in pending_safe[:3]],
        )

    def _maybe_schedule_judge_overfit_retry(
        self,
        state: V4RunState,
        verdict: JudgeVerdict,
        best_result: ExperimentResult | None,
    ) -> bool:
        if best_result is None:
            return False
        if verdict.approved:
            return False
        if best_result.model_name != "HistGradientBoosting":
            return False
        if best_result.overfitting_gap <= 0.08:
            return False
        if state.judge_retry_count >= 1:
            return False
        already_seen = any(
            (
                getattr(result, "template_id", "") == best_result.template_id
                and result.model_name == best_result.model_name
                and result.experiment_id != best_result.experiment_id
                and getattr(result, "experiment_name", "").startswith("judge_overfit_retry")
            )
            for result in state.all_results
        )
        if already_seen:
            return False

        retry = Experiment(
            name=f"judge_overfit_retry_{best_result.template_id or 'histgbm'}",
            model_name=best_result.model_name,
            reason=f"Judge rejected overfit winner (gap={best_result.overfitting_gap:.3f}); retrying conservative HGB.",
            source=ExperimentSource.ADAPT,
            priority=0.99,
            preprocessing=best_result.preprocessing or "auto",
            preprocessing_branch=best_result.preprocessing_branch,
            balancing=best_result.balancing,
            hpo_trials=20,
            hpo_space={
                "max_leaf_nodes": {"low": 7, "high": 15},
                "min_samples_leaf": {"low": 20, "high": 60},
                "l2_regularization": {"low": 1e-3, "high": 1.0, "log": True},
                "max_iter": {"low": 60, "high": 120},
            },
            template_id=best_result.template_id,
            retry_kind="judge_overfit_retry",
            parent_experiment_id=best_result.experiment_id,
        )
        if not self._queue_experiment_if_new(state=state, experiment=retry, agent_label="JudgeRetry"):
            return False
        state.judge_retry_count += 1
        state.push_message("JudgeRetry", retry.reason)
        state.append_trace(
            "judge_overfit_retry_scheduled",
            template_id=best_result.template_id,
            model_name=best_result.model_name,
            overfitting_gap=best_result.overfitting_gap,
            retry_experiment_id=retry.experiment_id,
            rejection_reasons=verdict.rejection_reasons,
        )
        return True

    def _setup_run_dir(self, run_id: str) -> str:
        """Create output directory for this run."""
        if self.output_dir:
            run_dir = os.path.join(self.output_dir, run_id)
        else:
            run_dir = os.path.join("outputs", run_id)
        os.makedirs(run_dir, exist_ok=True)
        self.run_dir = run_dir
        return run_dir

    def _write_trace(self, state: V4RunState, run_dir: str) -> None:
        """Write trace events to JSONL file."""
        trace_path = os.path.join(run_dir, "v4_trace.jsonl")
        try:
            with open(trace_path, "w") as f:
                for event in state.trace_events:
                    f.write(json.dumps(event, default=str) + "\n")
                # Also write all results
                for result in state.all_results:
                    f.write(json.dumps({
                        "event": "experiment_result",
                        **result.to_dict(),
                    }, default=str) + "\n")
            logger.info("Trace written to %s", trace_path)
        except Exception as exc:
            logger.warning("Failed to write trace: %s", exc)

    def _write_preprocessing_branch_report(self, state: V4RunState, run_dir: str) -> str:
        report_path = os.path.join(run_dir, "preprocessing_branch_report.json")
        weak_branches, promising_branches, branch_summary = self._branch_signal_lists(state)
        payload = {
            "run_id": state.run_id,
            "target_score": state.target_score,
            "best_score": state.best_score,
            "baseline_score": state.baseline_score,
            "best_model_name": state.best_model_name,
            "best_experiment_id": state.best_experiment_id,
            "goal_loop_enabled": state.goal_loop_enabled,
            "goal_round_extension_budget": state.goal_round_extension_budget,
            "effective_round_limit": self._loop_round_limit(state),
            "processing_pivot_count": state.processing_pivot_count,
            "goal_recovery_count": state.goal_recovery_count,
            "weak_preprocessing_branches": weak_branches,
            "promising_preprocessing_branches": promising_branches,
            "best_preprocessing_branch": next(
                (
                    item.preprocessing_branch
                    for item in state.all_results
                    if item.experiment_id == state.best_experiment_id and item.preprocessing_branch
                ),
                "",
            ),
            "branch_summary": branch_summary,
        }
        try:
            with open(report_path, "w", encoding="utf-8") as handle:
                json.dump(payload, handle, indent=2, default=str)
        except Exception as exc:
            logger.warning("Failed to write preprocessing branch report: %s", exc)
        return report_path

    def _write_domain_branch_comparison(self, state: V4RunState, run_dir: str) -> str:
        report_path = os.path.join(run_dir, "domain_branch_comparison.json")
        _, _, branch_summary = self._branch_signal_lists(state)
        domain_entries = {
            branch: payload
            for branch, payload in branch_summary.items()
            if self._is_domain_first_branch(branch)
        }
        generic_entries = {
            branch: payload
            for branch, payload in branch_summary.items()
            if not self._is_domain_first_branch(branch)
        }
        payload = {
            "run_id": state.run_id,
            "sports_combine_signals": bool(state.profile.get("sports_combine_signals", False)),
            "best_score": state.best_score,
            "baseline_score": state.baseline_score,
            "domain_first_branches": domain_entries,
            "generic_branches": generic_entries,
        }
        try:
            with open(report_path, "w", encoding="utf-8") as handle:
                json.dump(payload, handle, indent=2, default=str)
        except Exception as exc:
            logger.warning("Failed to write domain branch comparison report: %s", exc)
        return report_path

    def _derive_ceiling_confidence(self, state: V4RunState) -> str:
        bias_report = state.data_intake.get("target_repair_bias_report", {}) or {}
        if not bias_report:
            return "unknown"
        hint = str(bias_report.get("ceiling_confidence_hint", "unknown") or "unknown")
        duplicate_audit = state.data_intake.get("duplicate_grouping_audit", {}) or {}
        if bool(duplicate_audit.get("suspicious_grouping", False)) and hint == "high":
            return "guarded"
        return hint

    def _build_ceiling_assessment(self, state: V4RunState, verdict: JudgeVerdict) -> dict[str, Any]:
        trusted_cv_score = float(verdict.cv_score or 0.0)
        target_score = float(state.target_score or 0.0)
        validation_safe = bool(verdict.validation_leakage_safe)
        if not validation_safe:
            outcome = "validation_uncertain"
            source = "validation_uncertainty"
        elif trusted_cv_score >= target_score:
            outcome = "85_reached"
            source = "target_met"
        elif trusted_cv_score < 0.83:
            outcome = "ceiling_not_supported"
            source = "data_ceiling_or_missing_features"
        else:
            outcome = "validation_uncertain"
            source = "architecture_gap_or_search_budget"

        reasons = [
            f"trusted_cv={trusted_cv_score:.4f}",
            f"target_score={target_score:.4f}",
            f"validation_backend={verdict.validation_backend or 'unknown'}",
        ]
        bias_report = state.data_intake.get("target_repair_bias_report", {}) or {}
        if bias_report:
            reasons.append(
                f"repair_drop_ratio={float(bias_report.get('dropped_ratio', 0.0) or 0.0):.4f}"
            )
            reasons.append(
                f"repair_max_abs_shift={float(bias_report.get('max_abs_shift', 0.0) or 0.0):.4f}"
            )
        return {
            "outcome": outcome,
            "ceiling_confidence": self._derive_ceiling_confidence(state),
            "likely_gap_source": source,
            "trusted_cv_score": trusted_cv_score,
            "target_score": target_score,
            "validation_backend": verdict.validation_backend,
            "validation_leakage_safe": validation_safe,
            "reasons": reasons,
        }

    def _missing_summary(self, missing_pct: dict[str, float]) -> str:
        """Summarize missing data for the profile."""
        if not missing_pct:
            return "no missing data"
        high = [k for k, v in missing_pct.items() if v > 30]
        moderate = [k for k, v in missing_pct.items() if 5 < v <= 30]
        if high:
            return f"{len(high)} cols with >30% missing, {len(moderate)} with 5-30%"
        if moderate:
            return f"{len(moderate)} cols with 5-30% missing"
        return "minimal missing data (<5% across all cols)"

    def _run_awareness(
        self,
        *,
        state: V4RunState,
        run_dir: str,
        memory_hints: list[dict[str, Any]],
        awareness_memory: AwarenessMemory,
        awareness_trace: AwarenessTrace,
    ) -> Any:
        runtime_context = self._awareness_runtime_context(state, memory_hints)
        context = self.awareness_governor.build_context(runtime_context)
        state.profile["dataset_personality_id"] = (
            f"{context.dataset_personality.task_type}:"
            f"{context.dataset_personality.row_count_bucket}:"
            f"{context.dataset_personality.feature_count_bucket}:"
            f"{context.dataset_personality.high_cardinality_level}"
        )
        decision = self.awareness_governor.evaluate(context)
        recommendations = [item.to_dict() for item in self.awareness_governor.skill_registry.recommend_for_context(context.to_dict())]
        failures = [item.to_dict() for item in self.awareness_governor.failure_catalog.classify(context.to_dict())]
        from backend.awareness.schemas import TaskAwarenessReport

        report = TaskAwarenessReport(
            context=context,
            decision=decision,
            skill_recommendations=recommendations,
            failure_mode_summary=failures,
            evidence_summary=[
                {"model_name": item.model_name, "score": item.score}
                for item in state.all_results[-5:]
            ],
            warnings=list(context.warnings),
        )
        board = build_big_awareness_board(runtime_context, report)
        proposals = build_team_proposals(board, report)
        consensus = build_team_consensus(board, proposals)
        stage3_action_plan = build_stage3_action_plan(board, consensus)
        coding_status = build_coding_agent_status(
            run_dir=run_dir,
            repo_root=Path(__file__).resolve().parents[3],
            patch_intents=[],
            test_commands=[],
        )
        supervisor_decision = build_god_supervisor_decision(
            board,
            consensus,
            evidence_ledger={"status": "available" if state.trace_events else "not_available"},
        )
        report.big_awareness_board = board.to_dict()
        report.agent_proposals = [item.to_dict() for item in proposals]
        report.team_consensus = consensus.to_dict()
        report.god_supervisor_decision = supervisor_decision
        report.coding_agent_status = coding_status.to_dict()

        state.awareness_status = {
            "status": "ready",
            "stage": context.stage,
            "proposal_count": len(proposals),
            "confidence": consensus.confidence,
            "fallback_used": consensus.fallback_used,
        }
        state.big_awareness_board = board.to_dict()
        state.agent_proposals = [item.to_dict() for item in proposals]
        state.team_consensus = consensus.to_dict()
        state.god_supervisor_decision = supervisor_decision
        state.stage3_action_plan = stage3_action_plan
        state.coding_agent_status = coding_status.to_dict()
        awareness_memory.write_governor_decision(decision.to_dict())
        awareness_memory.write_report(report.to_dict())
        awareness_memory.write_big_awareness_board(board.to_dict())
        awareness_memory.write_agent_proposals({"proposals": [item.to_dict() for item in proposals]})
        awareness_memory.append_team_deliberation_round(
            {
                "run_id": state.run_id,
                "stage": context.stage,
                "selected_proposal": consensus.selected_proposal,
                "supporting_proposals": consensus.supporting_proposals,
                "dissenting_proposals": consensus.dissenting_proposals,
                "recommended_next_action": consensus.recommended_next_action,
                "confidence": consensus.confidence,
            }
        )
        awareness_memory.write_team_consensus(consensus.to_dict())
        awareness_memory.write_god_supervisor_decision(supervisor_decision)
        awareness_memory.write_coding_agent_report(coding_status.to_dict())
        awareness_memory.write_registry_snapshot(self.awareness_governor.skill_registry.snapshot())
        awareness_memory.write_failure_catalog_snapshot({"catalog": self.awareness_governor.failure_catalog.snapshot()})
        brief = self.awareness_bridge.build_brief(report, runtime_context)
        awareness_memory.write_brief(brief.to_dict())
        awareness_trace.write("awareness_context_built", state.run_id, context.to_dict())
        awareness_trace.write("dataset_personality_inferred", state.run_id, context.dataset_personality.to_dict())
        awareness_trace.write("anchor_state_detected", state.run_id, context.current_anchor.to_dict())
        awareness_trace.write("run_weakness_profile_built", state.run_id, context.weakness_profile.to_dict())
        awareness_trace.write("failure_mode_classified", state.run_id, {"items": failures})
        awareness_trace.write("big_awareness_board_built", state.run_id, board.to_dict())
        awareness_trace.write(
            "team_consensus_created",
            state.run_id,
            {
                "recommended_next_action": consensus.recommended_next_action,
                "confidence": consensus.confidence,
                "blocked_actions": consensus.blocked_actions,
            },
        )
        awareness_trace.write("task_awareness_decision_created", state.run_id, decision.to_dict())
        awareness_trace.write("god_supervisor_brief_created", state.run_id, brief.to_dict())
        awareness_trace.write("god_supervisor_decision_created", state.run_id, supervisor_decision)
        awareness_trace.write("coding_agent_status_recorded", state.run_id, coding_status.to_dict())
        state.append_trace(
            "task_awareness_decision",
            decision=decision.decision,
            strategy_mode=decision.strategy_mode,
            next_best_action=decision.next_best_action,
        )
        state.append_trace(
            "big_awareness_consensus",
            recommended_next_action=consensus.recommended_next_action,
            confidence=consensus.confidence,
            blocked_actions=consensus.blocked_actions,
        )
        state.push_message("Awareness", f"{decision.decision} / {decision.strategy_mode}")
        state.push_message("Consensus", f"{consensus.recommended_next_action} @ {consensus.confidence:.2f}")
        return report

    def _awareness_runtime_context(self, state: V4RunState, memory_hints: list[dict[str, Any]]) -> dict[str, Any]:
        categorical_count = len(state.sherlock_clues.get("categorical_cols", []))
        high_cardinality_count = len(state.profile.get("high_cardinality_cols", []))
        missing_summary = str(state.profile.get("missing_pct_summary", ""))
        missingness_ratio = 0.0
        if ">" in missing_summary or "missing" in missing_summary:
            missingness_ratio = 0.15
        anchor = {
            "model_family": self._anchor_family(state),
            "model_name": state.best_model_name,
            "metric_name": state.metric_name,
            "score": state.best_score,
            "threshold": state.best_threshold,
            "calibrated": False,
            "validation_strategy": "holdout",
            "is_strong_anchor": state.best_score >= max(0.8, state.target_score - 0.03 if state.target_score else 0.8),
            "reasons": ["Current best baseline or experiment result is trusted under holdout validation."],
        }
        model_history = [
            {
                "family": item.model_name,
                "model": item.model_name,
                "score": item.score,
                "status": "strong_anchor" if item.model_name == state.best_model_name and item.score == state.best_score else "failed" if not item.is_successful else "candidate",
            }
            for item in state.all_results
        ]
        threshold_optimization = {}
        if state.threshold_optimization_path:
            threshold_optimization = {
                "available": True,
                "best_threshold": state.best_threshold,
                "metric_gain": "significant" if state.threshold_optimized_score > state.best_score else "small",
            }
        return {
            "run_id": state.run_id,
            "stage": "stage_2_modeling" if not state.target_met else "evaluation",
            "task_type": state.task_type,
            "target_metric": state.metric_name,
            "target_score": state.target_score,
            "best_score": state.best_score,
            "dataset_profile": {
                "n_rows": state.profile.get("n_rows", 0),
                "n_features": state.profile.get("n_cols", 0),
                "missingness_ratio": missingness_ratio,
                "class_imbalance_ratio": state.profile.get("imbalance_ratio", 1.0),
                "categorical_feature_count": categorical_count,
                "high_cardinality_feature_count": high_cardinality_count,
                "task_subtype": state.task_subtype,
                "target_repair_applied": bool(state.data_intake.get("repair_applied", False)),
                "rows_before_intake": state.data_intake.get("rows_before"),
                "rows_after_intake": state.data_intake.get("rows_after"),
            },
            "data_intake": {
                "target_status": state.data_intake.get("target_status", ""),
                "repair_applied": bool(state.data_intake.get("repair_applied", False)),
                "repair_message": state.data_intake.get("repair_message", ""),
                "task_subtype": state.task_subtype,
                "recommended_awareness_action": "target_semantics_repair" if state.data_intake.get("repair_applied") else "",
            },
            "current_anchor": anchor,
            "threshold_optimization": threshold_optimization,
            "model_history": model_history,
            "memory_hints": memory_hints,
            "current_round": state.current_round,
            "max_rounds": state.max_rounds,
            "runtime_seconds": 0.0,
            "plateau_evidence": state.rounds_without_improvement >= ESCALATION_THRESHOLD,
            "stage3_evidence": {
                "plateau_evidence": state.rounds_without_improvement >= ESCALATION_THRESHOLD,
                "requested": state.escalation_count > 0,
                "gate_unlocked": False,
            },
            "artifacts": {
                "trace_file": state.run_dir and os.path.join(state.run_dir, "v4_trace.jsonl") or "",
            },
            "available_tools": [
                "TaskAwarenessGovernor",
                "LocalAgentAwareness",
                "GodSupervisorAwarenessBridge",
                "HPOEvidence",
                "CodingAgentDevLane",
            ],
            "available_capabilities": {
                "can_execute_stage3": False,
                "can_patch_in_dev_mode": True,
                "keeper_authority": "BestModelKeeper only",
                "coding_agent_dev_mode": bool(os.environ.get("VIXANA_CODING_AGENT_DEV_MODE")),
                "team_deliberation_enabled": str(os.environ.get("VIXANA_ENABLE_BIG_AWARENESS_LLM", "0")).strip().lower() in {"1", "true", "yes", "on"},
                "team_deliberation_model": get_default_reasoning_model(),
            },
        }

    def _build_selector_profile(
        self,
        state: V4RunState,
        clues: dict[str, Any],
        deduction: dict[str, Any],
    ) -> dict[str, Any]:
        selector_profile = dict(state.profile)
        selector_profile["task_type"] = selector_profile.get("task_type") or state.task_type
        selector_profile["task_subtype"] = selector_profile.get("task_subtype") or state.task_subtype
        selector_profile["missing_pct"] = clues.get("missing_pct", {})
        selector_profile["datetime_cols"] = clues.get("datetime_cols", [])
        selector_profile["numeric_cols"] = clues.get("numeric_cols", [])
        selector_profile["categorical_cols"] = clues.get("categorical_cols", [])
        selector_profile["text_like_cols"] = clues.get("text_like_cols", [])
        selector_profile["n_features"] = max(int(clues.get("n_cols", 0)) - 1, 0)
        selector_profile["stage"] = "stage_1_data_reasoning" if state.current_round == 0 else "stage_2_modeling"
        selector_profile["stage_1_data_reasoning"] = selector_profile["stage"] == "stage_1_data_reasoning"
        selector_profile["stage_2_modeling"] = selector_profile["stage"] == "stage_2_modeling"
        selector_profile["kb_enabled"] = True
        selector_profile["target_valid"] = not bool(state.data_intake.get("blocked", False))
        selector_profile["target_issue_detected"] = bool(state.data_intake.get("repair_applied", False)) or str(state.data_intake.get("target_status", "")) in {"suspicious", "blocked"}
        selector_profile["leakage_risk_detected"] = bool(clues.get("leakage_suspects"))
        selector_profile["missingness_detected"] = max((float(value) for value in selector_profile["missing_pct"].values()), default=0.0) >= 5.0
        selector_profile["high_cardinality_detected"] = bool(selector_profile.get("high_cardinality_cols"))
        selector_profile["high_cardinality_present"] = selector_profile["high_cardinality_detected"]
        selector_profile["categorical_columns_present"] = bool(selector_profile["categorical_cols"])
        selector_profile["validation_strategy_selected"] = False
        selector_profile["validation_strategy_missing"] = True
        selector_profile["validation_reliable"] = True
        selector_profile["model_portfolio_needed"] = True
        selector_profile["feature_strategy_needed"] = bool(selector_profile["high_cardinality_detected"] or selector_profile["missingness_detected"] or clues.get("text_like_cols"))
        selector_profile["plateau_detected"] = state.rounds_without_improvement >= ESCALATION_THRESHOLD
        selector_profile["stage_2_plateau_detected"] = selector_profile["plateau_detected"]
        selector_profile["current_best_score"] = float(state.best_score or 0.0)
        selector_profile["baseline_score"] = float(state.baseline_score or 0.0)
        selector_profile["target_gap"] = max(float(state.target_score or 0.0) - float(state.best_score or 0.0), 0.0)
        selector_profile["improvement_over_baseline"] = float((state.best_score or 0.0) - (state.baseline_score or 0.0))
        selector_profile["weak_accuracy_detected"] = self._is_weak_accuracy_state(state)
        selector_profile["preprocessing_pivot_needed"] = (
            not state.target_met
            and (
                selector_profile["weak_accuracy_detected"]
                or selector_profile["plateau_detected"]
                or state.processing_pivot_count > 0
            )
        )
        selector_profile["goal_loop_enabled"] = bool(state.goal_loop_enabled)
        selector_profile["goal_round_extension_budget"] = int(state.goal_round_extension_budget)
        selector_profile["goal_round_extension_remaining"] = max(
            0,
            int(state.max_goal_round_extensions) - int(state.goal_round_extension_budget),
        )
        selector_profile["effective_round_limit"] = self._loop_round_limit(state)
        selector_profile["goal_not_met"] = not state.target_met
        selector_profile["safe_moves_remaining"] = (
            state.experiment_queue.pending_count > 0
            or state.current_round < self._loop_round_limit(state)
        )
        selector_profile["tried_templates"] = [
            item.template_id for item in state.all_results if getattr(item, "template_id", "")
        ]
        selector_profile["tried_preprocessing_branches"] = [
            item.preprocessing_branch for item in state.all_results if getattr(item, "preprocessing_branch", "")
        ]
        weak_branches, promising_branches, branch_summary = self._branch_signal_lists(state)
        selector_profile["weak_preprocessing_branches"] = weak_branches
        selector_profile["promising_preprocessing_branches"] = promising_branches
        selector_profile["preprocessing_branch_summary"] = branch_summary
        selector_profile["best_preprocessing_branch"] = next(
            (
                item.preprocessing_branch
                for item in state.all_results
                if item.experiment_id == state.best_experiment_id and item.preprocessing_branch
            ),
            "",
        )
        selector_profile["recovery_needed"] = False
        selector_profile["stage_3_gate_review_needed"] = False
        selector_profile["sample_is_redacted"] = True
        selector_profile["class_imbalance"] = selector_profile.get("imbalance_ratio", 1.0)
        selector_profile["missingness_level"] = self._missingness_level(selector_profile["missing_pct"])
        selector_profile["leakage_risk"] = "high" if clues.get("leakage_suspects") else "low"
        selector_profile["column_name_theme_count"] = len(clues.get("high_cardinality_cols", [])) + len(clues.get("datetime_cols", []))
        physics_hint = self._physics_kb_hint(selector_profile, clues, deduction)
        selector_profile["domain"] = physics_hint.get("domain", "unknown")
        selector_profile["domain_detected"] = selector_profile["domain"] not in {"unknown", "uncertain"}
        selector_profile["domain_unknown"] = selector_profile["domain"] == "unknown"
        selector_profile["domain_uncertain"] = selector_profile["domain"] == "uncertain"
        selector_profile["generic_tabular"] = not selector_profile["domain_detected"]
        selector_profile["sports_combine_columns"] = bool(physics_hint.get("sports_combine_signals", False))
        selector_profile["sports_combine_signals"] = bool(physics_hint.get("sports_combine_signals", False))
        selector_profile["physics_measurement_columns"] = bool(physics_hint.get("physics_math_signals", False))
        selector_profile["physics_math_signals"] = bool(physics_hint.get("physics_math_signals", False))
        selector_profile["column_name_theme_detected"] = bool(physics_hint.get("physics_math_signals", False))
        return selector_profile

    def _build_selector_kb_hints(
        self,
        selector_profile: dict[str, Any],
        clues: dict[str, Any],
        deduction: dict[str, Any],
        state: V4RunState,
    ) -> list[dict[str, Any]]:
        processing = self.knowledge_registry.processing_registry()
        models = self.knowledge_registry.model_registry()
        hints: list[dict[str, Any]] = []
        scaling = processing.get("scaling") or {}
        robust_scaler = scaling.get("robust_scaler") or {}
        quantile_transformer = scaling.get("quantile_transformer") or {}
        encoding = processing.get("encoding") or {}
        target_encoding = (((processing.get("encoding") or {}).get("target_encoding")) or {})
        frequency_encoding = (encoding.get("frequency_encoding") or {})
        if target_encoding:
            hints.append(
                {
                    "kind": "processing_registry",
                    "id": "target_encoding",
                    "best_for": list(target_encoding.get("best_for", [])),
                    "risk": str(target_encoding.get("risk", "")),
                }
            )
        if selector_profile.get("weak_accuracy_detected") and robust_scaler:
            hints.append(
                {
                    "kind": "processing_registry",
                    "id": "robust_scaler",
                    "best_for": list(robust_scaler.get("best_for", [])),
                }
            )
        if (
            selector_profile.get("weak_accuracy_detected")
            or selector_profile.get("high_cardinality_detected")
        ) and quantile_transformer:
            hints.append(
                {
                    "kind": "processing_registry",
                    "id": "quantile_transformer",
                    "best_for": list(quantile_transformer.get("best_for", [])),
                    "risk": str(quantile_transformer.get("risk", "")),
                }
            )
        if selector_profile.get("high_cardinality_detected") and frequency_encoding:
            hints.append(
                {
                    "kind": "processing_registry",
                    "id": "frequency_encoding",
                    "best_for": list(frequency_encoding.get("best_for", [])),
                }
            )
        catboost = (((models.get("classification") or {}).get("catboost")) or {})
        if catboost:
            hints.append(
                {
                    "kind": "model_registry",
                    "id": "catboost",
                    "best_for": list(catboost.get("best_for", [])),
                }
            )
        physics_hint = self._physics_kb_hint(selector_profile, clues, deduction)
        if physics_hint.get("physics_math_signals"):
            hints.append(physics_hint)
        neural_hint = self._neural_kb_hint(selector_profile, state.best_score)
        if neural_hint:
            hints.append(neural_hint)
        return hints

    def _physics_kb_hint(
        self,
        selector_profile: dict[str, Any],
        clues: dict[str, Any],
        deduction: dict[str, Any],
    ) -> dict[str, Any]:
        try:
            from backend.knowledge_base.physics_math_kb import detect_physics_signature

            column_names = list(
                dict.fromkeys(
                    list(clues.get("numeric_cols", []))
                    + list(clues.get("categorical_cols", []))
                    + list(clues.get("datetime_cols", []))
                    + list(clues.get("text_like_cols", []))
                )
            )
            profile = {
                "column_names": column_names,
                "data_nature": deduction.get("data_nature", ""),
                "sherlock_summary": deduction.get("sherlock_summary", ""),
                "suspected_time_series": bool(deduction.get("time_series_profile", {}).get("is_time_series", False)),
                "has_datetime_cols": bool(clues.get("datetime_cols")),
                "numeric_skewness": {},
                "n_rows": selector_profile.get("n_rows", 0),
                "n_cols": selector_profile.get("n_cols", 0),
            }
            signature = detect_physics_signature(profile)
            domain = "sports_combine" if signature.get("sports_biomechanics") else (
                signature.get("detected_domains", ["unknown"])[0] if signature.get("detected_domains") else "unknown"
            )
            return {
                "kind": "knowledge_base",
                "id": "physics_math",
                "domain": domain,
                "physics_math_signals": bool(signature.get("has_physics") or signature.get("has_math")),
                "sports_combine_signals": bool(signature.get("sports_biomechanics")),
                "recommended_techniques": list(signature.get("recommended_techniques", [])[:6]),
                "notes": str(signature.get("reason", "")),
            }
        except Exception:
            return {"kind": "knowledge_base", "id": "physics_math", "domain": "unknown", "physics_math_signals": False}

    def _neural_kb_hint(self, selector_profile: dict[str, Any], current_best_score: float) -> dict[str, Any]:
        try:
            from backend.knowledge_base.neural_network_kb import should_try_neural_network

            profile = {
                "n_rows": selector_profile.get("n_rows", 0),
                "n_cols": selector_profile.get("n_cols", 0),
                "numeric_cols": selector_profile.get("numeric_cols", []),
                "categorical_cols": selector_profile.get("categorical_cols", []),
                "high_cardinality_cols": selector_profile.get("high_cardinality_cols", []),
                "task_type": selector_profile.get("task_subtype") or selector_profile.get("task_type", "classification"),
                "novelty_score": selector_profile.get("novelty_score", 0),
                "gpu_available": False,
            }
            decision = should_try_neural_network(profile, current_best_score)
            return {
                "kind": "knowledge_base",
                "id": "neural_network",
                "try_nn": bool(decision.get("try_nn", False)),
                "reason": str(decision.get("reason", "")),
                "architectures": list(decision.get("architectures", [])[:4]),
            }
        except Exception:
            return {}

    def _missingness_level(self, missing_pct: dict[str, Any]) -> str:
        peak = max((float(value) for value in missing_pct.values()), default=0.0)
        if peak >= 40.0:
            return "high"
        if peak >= 10.0:
            return "medium"
        if peak > 0.0:
            return "low"
        return "none"

    def _slow_polynomial_tree_retry_block_reason(
        self,
        *,
        state: V4RunState,
        template: ExperimentTemplate | None,
        model_name: str,
    ) -> str:
        if template is None:
            return ""
        if state.task_type != "classification":
            return ""
        if state.best_score < 0.785:
            return ""
        if not state.profile.get("high_cardinality_cols"):
            return ""
        if template.preprocessing_branch != "polynomial_interaction_tree":
            return ""
        if model_name not in {"ExtraTrees", "RandomForest", "XGBoost", "LightGBM"}:
            return ""
        return "strong anchor already exists, so V4 skipped the slow polynomial tree retry."

    def _filter_experiments_with_awareness(
        self,
        *,
        state: V4RunState,
        experiments: list[Experiment],
        awareness_report: Any,
        agent_name: str,
        agent_role: str,
    ) -> list[Experiment]:
        filtered: list[Experiment] = []
        team_consensus = getattr(awareness_report, "team_consensus", {}) or {}
        blocked_model_families = {str(item).lower() for item in team_consensus.get("blocked_model_families", []) or []}
        blocked_actions = {str(item).lower() for item in team_consensus.get("blocked_actions", []) or []}
        recommended_action = str(team_consensus.get("recommended_next_action", "") or "").lower()
        for exp in experiments:
            template = self._resolve_template_for_experiment(exp, state.task_type)
            model_family = exp.model_name.lower()
            if model_family in blocked_model_families:
                state.push_message("Consensus", f"Blocked {exp.name}: model family is currently evidence-blocked.")
                continue
            if "enter_stage3_without_gate" in blocked_actions and exp.model_name in {"VixanaTabularNNClassifier", "VixanaTabularNNRegressor", "StackingEnsemble"}:
                exp.priority = max(0.05, exp.priority - 0.35)
            block_reason = self._slow_polynomial_tree_retry_block_reason(
                state=state,
                template=template,
                model_name=exp.model_name,
            )
            if block_reason:
                state.push_message(
                    "Awareness",
                    f"Blocked {exp.name}: {block_reason}",
                )
                continue
            prior_failures = [
                item.model_name
                for item in state.all_results
                if item.model_name == exp.model_name and not item.is_successful
            ]
            request = AgentAwarenessRequest(
                run_id=state.run_id,
                agent_name=agent_name,
                agent_role=agent_role,
                proposed_action=f"{exp.template_id or (template.template_id if template else '')}:{exp.model_name}:{exp.feature_strategy}:{exp.balancing}",
                proposed_stage="stage_2_modeling",
                expected_gain="medium",
                estimated_cost="high" if exp.hpo_trials >= 25 or exp.model_name in {"StackingEnsemble", "VixanaTabularNNClassifier", "VixanaTabularNNRegressor"} else "medium" if exp.hpo_trials >= 15 else "low",
                evidence_refs=[os.path.join(state.run_dir, "task_awareness_decision.json")] if state.run_dir else [],
                current_anchor_summary=awareness_report.context.current_anchor.to_dict(),
                dataset_personality_summary=awareness_report.context.dataset_personality.to_dict(),
                previous_failures_summary=prior_failures,
            )
            decision = run_local_agent_awareness_check(request, awareness_report.context)
            if not decision.allowed and decision.decision in {"block_repeated_path", "block_budget_waste", "block_stage3_gate_required"}:
                state.push_message("Awareness", f"Blocked {exp.name}: {decision.reason}")
                continue
            if decision.decision == "allow_low_priority":
                exp.priority = max(0.2, exp.priority - 0.2)
            elif decision.decision == "allow_after_evidence":
                exp.priority = max(0.1, exp.priority - 0.3)
                exp.reason = f"{exp.reason} [awareness: waiting for evidence]"
            elif decision.decision == "redirect":
                exp.priority = max(0.15, exp.priority - 0.25)
                exp.reason = f"{exp.reason} [redirected: {decision.redirect_action}]"
            if recommended_action in {"exploit_anchor", "tune_threshold"} and exp.hpo_trials >= 15:
                exp.priority = max(0.1, exp.priority - 0.2)
                exp.reason = f"{exp.reason} [consensus: anchor-first]"
            filtered.append(exp)
        return filtered

    def _anchor_family(self, state: V4RunState) -> str:
        model_name = (state.best_model_name or "").lower()
        if "logistic" in model_name or "ridge" in model_name:
            return "logistic_regression"
        if "catboost" in model_name or "xgboost" in model_name or "lightgbm" in model_name:
            return "tree_boosting"
        if "forest" in model_name or "tree" in model_name:
            return "tree_ensemble"
        if "nn" in model_name or "mlp" in model_name:
            return "neural"
        return model_name or "unknown"
