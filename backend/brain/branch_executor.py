from __future__ import annotations

import json
import re
import time
from pathlib import Path
from typing import Any
from math import ceil

try:
    from opik import track
except ImportError:
    def track(func):
        return func

import numpy as np
import pandas as pd
from sklearn.preprocessing import LabelEncoder

from backend.agents import CLASSIFICATION_MODELS, REGRESSION_MODELS, build_estimator, compute_primary_metric
from backend.agents.feature_engineer import FeatureEngineer
from backend.agents.hpo_searcher import HPOSearcher
from backend.agents.physics_math_agent import PhysicsMathAgent
from backend.agents.training_engine import TrainingEngine
from backend.brain.hpo_evidence import make_hpo_evidence
from backend.brain.hypotheses import executable_hypotheses_to_steps
from backend.brain.executor import ComparisonReporter, RecoveryManager, physics_signal_score
from backend.orchestration.best_model_keeper import BestModelKeeper
from backend.governance.custody import CustodyBoundary


class VixanaWeightedEnsemble:
    def __init__(self, models: list[Any], weights: list[float], task_type: str) -> None:
        self.models = models
        total = float(sum(max(weight, 0.0) for weight in weights)) or 1.0
        self.weights = [max(float(weight), 0.0) / total for weight in weights]
        self.task_type = task_type

    def predict_proba(self, X):
        probabilities = []
        usable_weights = []
        for model, weight in zip(self.models, self.weights):
            if hasattr(model, "predict_proba"):
                probabilities.append(model.predict_proba(X))
                usable_weights.append(weight)
        if not probabilities:
            raise AttributeError("No member model exposes predict_proba")
        total = float(sum(usable_weights)) or 1.0
        normalized = [weight / total for weight in usable_weights]
        return sum(prob * weight for prob, weight in zip(probabilities, normalized))

    def predict(self, X):
        if self.task_type == "classification":
            try:
                proba = self.predict_proba(X)
                if proba.ndim == 2 and proba.shape[1] > 1:
                    return np.argmax(proba, axis=1)
            except Exception:
                pass
            predictions = np.asarray([model.predict(X) for model in self.models])
            rows = []
            for col in predictions.T:
                values, counts = np.unique(col, return_counts=True)
                rows.append(values[int(np.argmax(counts))])
            return np.asarray(rows)
        predictions = np.asarray([model.predict(X) for model in self.models], dtype=float)
        return np.average(predictions, axis=0, weights=np.asarray(self.weights))


class BranchExecutor:
    """Executes Brain V2 branch plans.

    Without ``mode="executor"`` in context this preserves the Phase 1 dry-run
    behavior used by existing planning tests and UI previews.
    """

    _NON_TABULAR_BRANCHES = {"text", "image", "timeseries", "multimodal"}

    def execute_plan(self, plan: dict[str, Any], context: dict[str, Any]) -> dict[str, Any]:
        if context.get("mode") != "executor":
            return {
                "mode": "dry_run",
                "candidate_results": [],
                "trained_models": [],
                "validation_metrics": [],
                "branch_artifacts": {},
                "planned_step_count": len(plan.get("steps", [])),
                "message": "Brain V2 Phase 1 does not execute training; current Vixana pipeline remains authoritative.",
            }
        return self._execute_training_plan(plan, context)

    def _execute_training_plan(self, plan: dict[str, Any], context: dict[str, Any]) -> dict[str, Any]:
        run_id = str(context.get("run_id", ""))
        run_dir = Path(context.get("run_dir", "."))
        df: pd.DataFrame = context.get("prepared_dataframe", context["dataframe"]).copy()
        target_col = str(context["target_col"])
        profile = self._runtime_profile(dict(context.get("profile", {})))
        target_score = float(context.get("target_score", 0.9))
        executor_profile = self._executor_profile(context.get("executor_profile", "safe"))
        callbacks = context.get("callbacks", {}) or {}
        keeper: BestModelKeeper = context.get("keeper") or BestModelKeeper()
        hpo = context.get("hpo") or HPOSearcher()
        trainer = context.get("trainer") or TrainingEngine()
        reporter = ComparisonReporter()
        candidate_results: list[dict[str, Any]] = []
        trained_models: list[dict[str, Any]] = []
        validation_metrics: list[dict[str, Any]] = []
        skipped_branches: list[dict[str, Any]] = []
        disabled_branches: list[dict[str, Any]] = list(context.get("disabled_branches", []) or [])
        unsupported_modalities: list[dict[str, Any]] = list(context.get("unsupported_modalities_detected", []) or [])
        tool_decisions: list[dict[str, Any]] = list(context.get("tool_decisions", []) or [])
        branch_artifacts: dict[str, Any] = {}
        recovery_actions: list[dict[str, Any]] = []
        advanced_recovery_ran = False
        advanced_recovery_skipped: dict[str, Any] = {}
        ensemble_pool: list[dict[str, Any]] = []
        working_df = df
        working_profile = profile
        physics_applied = False
        physics_features: list[str] = []
        executable_steps = executable_hypotheses_to_steps(list(plan.get("executable_hypotheses", []) or []))
        plan_steps = [*list(plan.get("steps", []) or []), *executable_steps]
        candidate_limit = max(0, int(context.get("candidate_limit", 0) or 0))
        evaluated_offset = max(0, int(context.get("evaluated_offset", 0) or 0))
        stage_1_contract_version = str(
            context.get("stage_1_contract_version")
            or dict(context.get("prepared_data_contract", {}) or {}).get("version")
            or "1"
        )
        already_trained_signatures = {str(item) for item in list(context.get("already_trained_signatures", []) or [])}
        newly_trained_signatures: list[str] = []
        duplicate_skips: list[dict[str, Any]] = []
        best_score_before_cycle = keeper.score_or_zero()

        self._trace(
            callbacks,
            run_id,
            run_dir,
            "brain_v2_executor_started",
            selected_branches=plan.get("selected_branches", []),
            executor_profile=executor_profile,
            executable_hypothesis_count=len(plan.get("executable_hypotheses", []) or []),
        )
        if executable_steps:
            self._trace(
                callbacks,
                run_id,
                run_dir,
                "executable_hypotheses_compiled",
                hypothesis_count=len(plan.get("executable_hypotheses", []) or []),
                step_count=len(executable_steps),
                step_ids=[step.get("step_id", "") for step in executable_steps],
            )
        for branch in plan.get("selected_branches", []):
            self._trace(callbacks, run_id, run_dir, "branch_selected", branch=branch)
        for disabled in disabled_branches:
            self._trace(callbacks, run_id, run_dir, "branch_disabled", **disabled)
        for modality in unsupported_modalities:
            self._trace(callbacks, run_id, run_dir, "unsupported_modality_detected", **modality)

        for step in plan_steps:
            branch = str(step.get("branch", ""))
            action = str(step.get("action", ""))
            if branch in self._NON_TABULAR_BRANCHES:
                reason = "detected_but_not_implemented_in_phase_2"
                skipped = {"branch": branch, "action": action, "reason": reason, "step_id": step.get("step_id", "")}
                skipped_branches.append(skipped)
                self._trace(callbacks, run_id, run_dir, "branch_detected_not_implemented", **skipped)
                continue
            if action == "repair_data_quality":
                branch_artifacts["dirty_data"] = {"status": "already_applied_by_controller", "step_id": step.get("step_id", "")}
                continue
            if action == "add_physics_features":
                physics_decision = physics_signal_score(working_profile, working_df)
                tool_decisions.append({"tool": "PhysicsMathAgent", "stage": "planned_branch", **physics_decision})
                self._trace(callbacks, run_id, run_dir, "physics_math_considered", stage="planned_branch", **physics_decision)
                if not physics_decision["selected"]:
                    branch_artifacts["physics_math"] = {"decision": physics_decision, "new_feature_names": [], "log": ["Skipped: weak physics signal"]}
                    skipped = {"branch": "physics_math", "action": action, "reason": physics_decision["reason"], "step_id": step.get("step_id", "")}
                    skipped_branches.append(skipped)
                    self._trace(callbacks, run_id, run_dir, "physics_math_skipped", stage="planned_branch", **skipped, signal=physics_decision)
                    continue
                self._trace(callbacks, run_id, run_dir, "physics_math_selected", stage="planned_branch", signal=physics_decision)
                self._trace(callbacks, run_id, run_dir, "tool_selected", tool="PhysicsMathAgent", branch="physics_math", reason="planned_branch")
                self._trace(callbacks, run_id, run_dir, "tool_started", tool="PhysicsMathAgent", branch="physics_math")
                physics_result = PhysicsMathAgent().run(working_df, working_profile, context.get("sherlock_deduction", {}))
                branch_artifacts["physics_math"] = {
                    "decision": physics_result.get("decision", {}),
                    "new_feature_names": physics_result.get("new_feature_names", []),
                    "log": physics_result.get("log", []),
                }
                if physics_result.get("decision", {}).get("apply") and physics_result.get("new_feature_names"):
                    working_df = physics_result["enriched_df"]
                    working_profile = self._runtime_profile(dict(physics_result.get("updated_profile", working_profile)))
                    physics_applied = True
                    physics_features = list(physics_result.get("new_feature_names", []))
                self._trace(
                    callbacks,
                    run_id,
                    run_dir,
                    "physics_math_features_added",
                    feature_count=len(physics_features),
                    features=physics_features[:20],
                )
                self._trace(callbacks, run_id, run_dir, "tool_finished", tool="PhysicsMathAgent", branch="physics_math", feature_count=len(physics_features))

        model_steps = [
            step
            for step in plan_steps
            if step.get("action") in {"train_family", "force_neural_fallback"} or step.get("force_neural")
        ]
        if not context.get("allow_stage_3_advanced", False):
            locked_stage_3_steps = [step for step in model_steps if step.get("force_neural") or step.get("protected_candidate")]
            if locked_stage_3_steps:
                for step in locked_stage_3_steps:
                    skipped = {
                        "branch": str(step.get("branch", "tabular")),
                        "action": str(step.get("action", "")),
                        "model_name": self._model_for_step(step, working_profile),
                        "reason": "locked_until_stage_3_advanced_lab",
                        "step_id": step.get("step_id", ""),
                        "executable_hypothesis_id": step.get("executable_hypothesis_id", ""),
                        "tool_name": step.get("tool_name", ""),
                    }
                    skipped_branches.append(skipped)
                    self._trace(callbacks, run_id, run_dir, "stage3_candidate_locked", **skipped)
                model_steps = [step for step in model_steps if step not in locked_stage_3_steps]
        if not model_steps:
            model_steps = [{"model_family": self._default_model(working_profile), "action": "train_family", "branch": "tabular"}]
        model_steps = self._expand_model_steps(model_steps, working_profile, context)
        self._trace(
            callbacks,
            run_id,
            run_dir,
            "executor_model_breadth_ready",
            min_model_families=int(context.get("min_model_families", 1) or 1),
            model_names=[self._model_for_step(step, working_profile) for step in model_steps],
        )

        datasets = [("tabular", df, profile, [])]
        if physics_applied:
            datasets.append(("physics_math", working_df, working_profile, physics_features))

        evaluated_index = 0

        def train_and_record(dataset_source: str, candidate_df: pd.DataFrame, candidate_profile: dict[str, Any], extra_features: list[str], step: dict[str, Any]) -> dict[str, Any] | None:
            nonlocal evaluated_index
            model_name = self._model_for_step(step, candidate_profile)
            source = str(step.get("source") or ("forced_neural" if step.get("force_neural") else dataset_source))
            candidate_number = evaluated_offset + evaluated_index + 1
            self._sync(callbacks, run_id, current_family=model_name, current_trial=candidate_number, active_agent_count=1)
            self._message(
                callbacks,
                run_id,
                "BrainV2Executor",
                f"Training candidate {candidate_number}: {model_name} on {dataset_source.replace('_', ' ')} features.",
            )
            self._trace(callbacks, run_id, run_dir, "branch_step_started", branch=dataset_source, action=step.get("action", ""), model_name=model_name, source=source)
            if step.get("force_neural"):
                self._trace(callbacks, run_id, run_dir, "tool_selected", tool="VixanaTabularNN", branch=dataset_source, reason=source)
                self._trace(callbacks, run_id, run_dir, "tool_started", tool="VixanaTabularNN", branch=dataset_source)
            try:
                result = self._train_candidate(
                    model_name=model_name,
                    df=candidate_df,
                    target_col=target_col,
                    profile=candidate_profile,
                    target_score=target_score,
                    hpo=hpo,
                    trainer=trainer,
                    context=context,
                    source=source,
                    hpo_space=dict(step.get("hpo_space", {}) or step.get("hyperparams", {}) or {}),
                    preprocessor_name=step.get("feature_strategy") or step.get("preprocessor") or "auto_pipeline",
                )
            except Exception as exc:
                skipped = {
                    "branch": dataset_source,
                    "model_name": model_name,
                    "reason": f"training_failed: {exc}",
                    "step_id": step.get("step_id", ""),
                    "executable_hypothesis_id": step.get("executable_hypothesis_id", ""),
                    "tool_name": step.get("tool_name", ""),
                }
                skipped_branches.append(skipped)
                self._trace(callbacks, run_id, run_dir, "branch_candidate_failed", **skipped)
                self._message(callbacks, run_id, "BrainV2Executor", f"{model_name} failed during training: {exc}")
                return None

            evaluated_index += 1
            model_object = result.pop("model_object")
            ensemble_payload = result.pop("_ensemble_payload", None)
            accepted = keeper.promote(
                model_object=model_object,
                score=float(result["score"]),
                model_name=result["model_name"],
                params=result.get("params", {}),
                metrics={"primary_score": float(result["score"])},
                hypothesis_id=str(step.get("step_id", "")),
                feature_names=result.get("feature_names", []),
                source=result["source"],
            )
            result["accepted_by_keeper"] = accepted
            result["evaluated_index"] = evaluated_offset + evaluated_index
            result["extra_features"] = extra_features
            result["executable_hypothesis_id"] = step.get("executable_hypothesis_id", "")
            result["tool_name"] = step.get("tool_name", "")
            result["feature_strategy"] = step.get("feature_strategy", "")
            result["transform_recipe"] = step.get("transform_recipe", {})
            if ensemble_payload is not None:
                ensemble_payload.update(
                    {
                        "model": model_object,
                        "model_name": result["model_name"],
                        "score": float(result["score"]),
                        "source": result["source"],
                        "dataset_source": dataset_source,
                        "feature_names": result.get("feature_names", []),
                    }
                )
                ensemble_pool.append(ensemble_payload)
            self._sync(
                callbacks,
                run_id,
                current_family=model_name,
                current_trial=evaluated_offset + evaluated_index,
                current_trial_score=float(result["score"]),
                evaluated_finalists=evaluated_offset + evaluated_index,
            )
            best_label = f"{keeper.model_name or result['model_name']} at {keeper.score_or_zero():.4f}"
            if accepted:
                self._message(callbacks, run_id, "BrainV2Executor", f"Promoted {model_name} at {float(result['score']):.4f}. Current best: {best_label}.")
            else:
                self._message(callbacks, run_id, "BrainV2Executor", f"Finished {model_name} at {float(result['score']):.4f}; kept best {best_label}.")
            candidate_results.append(result)
            trained_models.append(
                {
                    "model_name": result["model_name"],
                    "score": result["score"],
                    "source": result["source"],
                    "accepted_by_keeper": accepted,
                    "executable_hypothesis_id": result.get("executable_hypothesis_id", ""),
                    "tool_name": result.get("tool_name", ""),
                    "feature_strategy": result.get("feature_strategy", ""),
                }
            )
            validation_metrics.append(
                {
                    "model_name": result["model_name"],
                    "primary_score": result["score"],
                    "source": result["source"],
                }
            )
            if accepted:
                promote = callbacks.get("promote_best_result")
                if promote is not None:
                    promote(run_id, score=float(result["score"]), model_name=result["model_name"], evaluated_finalists=evaluated_offset + evaluated_index)
                self._trace(
                    callbacks,
                    run_id,
                    run_dir,
                    "candidate_promoted",
                    model_name=result["model_name"],
                    score=float(result["score"]),
                    source=result["source"],
                )
            else:
                self._trace(
                    callbacks,
                    run_id,
                    run_dir,
                    "candidate_rejected_lower_than_best",
                    model_name=result["model_name"],
                    score=float(result["score"]),
                    best_score=keeper.score_or_zero(),
                    source=result["source"],
                )
            if step.get("force_neural"):
                self._trace(
                    callbacks,
                    run_id,
                    run_dir,
                    "forced_neural_trained",
                    model_name=result["model_name"],
                    score=float(result["score"]),
                    source=result["source"],
                )
                self._trace(callbacks, run_id, run_dir, "tool_finished", tool="VixanaTabularNN", branch=dataset_source, score=float(result["score"]))
            elif dataset_source == "physics_math":
                self._trace(
                    callbacks,
                    run_id,
                    run_dir,
                    "physics_math_candidate_trained",
                    model_name=result["model_name"],
                    score=float(result["score"]),
                )
            else:
                self._trace(
                    callbacks,
                    run_id,
                    run_dir,
                    "branch_candidate_trained",
                    model_name=result["model_name"],
                    score=float(result["score"]),
                    branch=dataset_source,
                )
            self._trace(callbacks, run_id, run_dir, "branch_step_finished", branch=dataset_source, action=step.get("action", ""), model_name=result["model_name"], score=float(result["score"]))
            return result

        candidate_queue: list[tuple[str, pd.DataFrame, dict[str, Any], list[str], dict[str, Any], str]] = []
        for dataset_source, candidate_df, candidate_profile, extra_features in datasets:
            for step in model_steps:
                signature = self._candidate_signature(
                    dataset_source=dataset_source,
                    step=step,
                    profile=candidate_profile,
                    contract_version=stage_1_contract_version,
                )
                candidate_queue.append((dataset_source, candidate_df, candidate_profile, extra_features, step, signature))

        batch_limit_reached = False
        unprocessed_candidate_count = 0
        for index, (dataset_source, candidate_df, candidate_profile, extra_features, step, signature) in enumerate(candidate_queue):
            if candidate_limit and evaluated_index >= candidate_limit:
                batch_limit_reached = True
                unprocessed_candidate_count = len(candidate_queue) - index
                break
            if signature in already_trained_signatures:
                model_name = self._model_for_step(step, candidate_profile)
                skipped = {
                    "branch": dataset_source,
                    "model_name": model_name,
                    "reason": "duplicate_candidate_signature_for_current_stage_1_contract",
                    "candidate_signature": signature,
                    "stage_1_contract_version": stage_1_contract_version,
                    "step_id": step.get("step_id", ""),
                    "executable_hypothesis_id": step.get("executable_hypothesis_id", ""),
                    "tool_name": step.get("tool_name", ""),
                }
                duplicate_skips.append(skipped)
                skipped_branches.append(skipped)
                self._trace(callbacks, run_id, run_dir, "candidate_deduped", **skipped)
                continue
            trained = train_and_record(dataset_source, candidate_df, candidate_profile, extra_features, step)
            if trained is not None:
                trained["candidate_signature"] = signature
                newly_trained_signatures.append(signature)
                already_trained_signatures.add(signature)
                if trained_models:
                    trained_models[-1]["candidate_signature"] = signature
        else:
            unprocessed_candidate_count = 0

        ensemble_record = None
        if bool(context.get("enable_ensemble_promotion", False)):
            ensemble_record = self._try_promote_ensemble(
                callbacks=callbacks,
                run_id=run_id,
                run_dir=run_dir,
                keeper=keeper,
                ensemble_pool=ensemble_pool,
                enabled=True,
            )
            if ensemble_record is not None:
                trained_models.append(
                    {
                        "model_name": ensemble_record["model_name"],
                        "score": ensemble_record["score"],
                        "source": "ensemble",
                        "accepted_by_keeper": ensemble_record["accepted_by_keeper"],
                    }
                )
                candidate_results.append(
                    {
                        "model_name": ensemble_record["model_name"],
                        "score": ensemble_record["score"],
                        "source": "ensemble",
                        "accepted_by_keeper": ensemble_record["accepted_by_keeper"],
                        "reason": ensemble_record["reason"],
                        "elapsed_seconds": 0.0,
                    }
                )

        supervisor_controls_transitions = bool(context.get("supervisor_controls_stage_transitions", False))
        recovery_decision = RecoveryManager().should_run_advanced_recovery(
            executor_profile=executor_profile,
            target_score=target_score,
            best_score=keeper.score_or_zero(),
            trained_models=trained_models,
            explicit_stuck=bool(context.get("explicit_stuck", False)),
        )
        if context.get("disable_advanced_recovery") or supervisor_controls_transitions:
            recovery_decision = {"should_run": False, "reason": "stage_transition_controlled_by_god_supervisor", "evidence": {}}
        stage_3_recommended = False
        stage_3_plan = {
            "should_run": False,
            "reason": recovery_decision["reason"],
            "evidence": recovery_decision["evidence"],
            "actions": [],
        }
        if evaluated_index > 0 and keeper.score_or_zero() < target_score and recovery_decision["should_run"]:
            stage_3_recommended = True
            stage_3_plan = {
                "should_run": True,
                "reason": recovery_decision["reason"],
                "evidence": recovery_decision["evidence"],
                "actions": ["physics_math_retry", "forced_neural", "ensemble", "supervisor_gated_search"],
            }
            self._trace(
                callbacks,
                run_id,
                run_dir,
                "stage_3_advanced_lab_recommended",
                best_score=keeper.score_or_zero(),
                target_score=target_score,
                evaluated_candidates=evaluated_index,
                reason=recovery_decision["reason"],
            )
        elif evaluated_index > 0 and keeper.score_or_zero() < target_score:
            advanced_recovery_skipped = {
                "action": "advanced_recovery",
                "status": "skipped",
                "reason": recovery_decision["reason"],
                "evidence": recovery_decision["evidence"],
            }
            recovery_actions.append(advanced_recovery_skipped)
            self._trace(callbacks, run_id, run_dir, "advanced_recovery_skipped", **advanced_recovery_skipped)
            if not context.get("search_enabled"):
                self._trace(callbacks, run_id, run_dir, "research_disabled", reason="search_not_enabled_for_executor")
                recovery_actions.append({"action": "research", "status": "disabled", "reason": "search_not_enabled_for_executor"})

        cycle_evidence = self._build_cycle_evidence(
            trained_models=trained_models,
            candidate_results=candidate_results,
            target_score=target_score,
            best_score_before=best_score_before_cycle,
            best_score_after=keeper.score_or_zero(),
            batch_limit_reached=batch_limit_reached,
            unprocessed_candidate_count=unprocessed_candidate_count,
            duplicate_skips=duplicate_skips,
            candidate_limit=candidate_limit,
            evaluated_offset=evaluated_offset,
            stage_1_contract_version=stage_1_contract_version,
        )
        self._trace(
            callbacks,
            run_id,
            run_dir,
            "stage_2_cycle_completed",
            **cycle_evidence,
        )

        self._trace(
            callbacks,
            run_id,
            run_dir,
            "brain_v2_executor_completed",
            trained_count=len(trained_models),
            skipped_count=len(skipped_branches),
            best_model_name=keeper.model_name,
            best_score=keeper.score_or_zero(),
        )
        return {
            "mode": "executor",
            "candidate_results": candidate_results,
            "trained_models": trained_models,
            "validation_metrics": validation_metrics,
            "branch_artifacts": branch_artifacts,
            "advanced_recovery_ran": advanced_recovery_ran,
            "advanced_recovery_skipped": advanced_recovery_skipped,
            "stage_3_recommended": stage_3_recommended,
            "stage_3_plan": stage_3_plan,
            "target_met_after_recovery": advanced_recovery_ran and keeper.score_or_zero() >= target_score,
            "recovery_actions": recovery_actions,
            "skipped_branches": skipped_branches,
            "disabled_branches": disabled_branches,
            "unsupported_modalities_detected": unsupported_modalities,
            "tool_decisions": tool_decisions,
            "model_comparison": reporter.build_model_comparison(candidate_results, keeper.model_name or "", keeper.score_or_zero()),
            "trained_branch_count": len({item["source"] for item in trained_models}),
            "executable_hypothesis_count": len(plan.get("executable_hypotheses", []) or []),
            "executable_hypotheses_trained": len([item for item in candidate_results if item.get("executable_hypothesis_id")]),
            "executable_hypotheses_skipped": len([item for item in skipped_branches if item.get("executable_hypothesis_id")]),
            "ensemble_attempt_status": ensemble_record or {},
            "cycle_evidence": cycle_evidence,
            "stage_2_cycle_report": cycle_evidence,
            "candidate_limit": candidate_limit,
            "batch_limit_reached": batch_limit_reached,
            "remaining_candidate_estimate": max(0, int(unprocessed_candidate_count)),
            "already_trained_signatures": sorted(already_trained_signatures),
            "newly_trained_signatures": newly_trained_signatures,
            "duplicate_candidate_skips": duplicate_skips,
            "best_model_name": keeper.model_name,
            "best_score": keeper.score_or_zero(),
            "_stage3_payload": {
                "ensemble_pool": ensemble_pool,
                "physics_applied": physics_applied,
                "physics_features": physics_features,
                "working_profile": working_profile,
                "stage_2_candidate_count": evaluated_index,
            },
            "keeper": keeper,
        }

    def _candidate_signature(
        self,
        *,
        dataset_source: str,
        step: dict[str, Any],
        profile: dict[str, Any],
        contract_version: str,
    ) -> str:
        model_name = self._model_for_step(step, profile)
        payload = {
            "contract_version": str(contract_version),
            "dataset_source": dataset_source,
            "model_name": model_name,
            "source": str(step.get("source") or ""),
            "action": str(step.get("action") or ""),
            "feature_strategy": step.get("feature_strategy", ""),
            "transform_recipe": step.get("transform_recipe", {}),
            "hpo_space": step.get("hpo_space", {}) or step.get("hyperparams", {}) or {},
            "force_neural": bool(step.get("force_neural", False)),
        }
        return json.dumps(payload, sort_keys=True, default=str)

    def _build_cycle_evidence(
        self,
        *,
        trained_models: list[dict[str, Any]],
        candidate_results: list[dict[str, Any]],
        target_score: float,
        best_score_before: float,
        best_score_after: float,
        batch_limit_reached: bool,
        unprocessed_candidate_count: int,
        duplicate_skips: list[dict[str, Any]],
        candidate_limit: int,
        evaluated_offset: int,
        stage_1_contract_version: str,
    ) -> dict[str, Any]:
        scores = [float(item.get("score", 0.0) or 0.0) for item in candidate_results]
        recent = scores[-3:]
        recent_improvement = max(recent) - min(recent) if len(recent) >= 2 else 0.0
        families = [str(item.get("model_name", "")) for item in candidate_results if item.get("model_name")]
        sources = [str(item.get("source", "")) for item in candidate_results if item.get("source")]
        repeated_families = sorted({family for family in families if families.count(family) > 1})
        repeated_feature_sources = sorted({source for source in sources if sources.count(source) > 1})
        score_delta = float(best_score_after) - float(best_score_before)
        clustered_below_target = bool(
            len(scores) >= 3
            and max(scores[-3:]) < float(target_score)
            and (max(scores[-3:]) - min(scores[-3:])) < 0.01
        )
        plateau = bool(len(recent) >= 3 and recent_improvement < 0.005)
        stuck_signals: list[str] = []
        if plateau:
            stuck_signals.append("recent_best_improvement<0.005")
        if clustered_below_target:
            stuck_signals.append("candidate_scores_clustered_below_target")
        if repeated_families:
            stuck_signals.append("repeated_families_without_lift")
        if repeated_feature_sources:
            stuck_signals.append("repeated_feature_sources_without_lift")
        if duplicate_skips:
            stuck_signals.append("duplicate_candidates_skipped")
        if best_score_after < target_score:
            if score_delta <= 0.0 and len(candidate_results) > 0:
                stuck_signals.append("zero_improvement_this_cycle")
            if len(candidate_results) == 1 and best_score_after <= best_score_before:
                stuck_signals.append("single_candidate_no_lift")
            if len(scores) > 0 and max(scores) < 0.6:
                stuck_signals.append("all_candidates_below_60pct")

        if best_score_after >= target_score:
            recommended = "stop_target_met"
        elif len(candidate_results) < 3:
            recommended = "continue_stage_2"
        elif stuck_signals:
            recommended = "ask_supervisor"
        elif batch_limit_reached and unprocessed_candidate_count > 0:
            recommended = "continue_stage_2"
        else:
            recommended = "ask_supervisor"

        return {
            "candidates_trained_this_cycle": len(candidate_results),
            "evaluated_offset": int(evaluated_offset),
            "candidate_limit": int(candidate_limit),
            "stage_1_contract_version": str(stage_1_contract_version),
            "best_score_before": float(best_score_before),
            "best_score_after": float(best_score_after),
            "score_delta": float(score_delta),
            "recent_scores": scores[-5:],
            "recent_improvement": float(recent_improvement),
            "families_trained": families,
            "feature_sources_trained": sources,
            "repeated_families": repeated_families,
            "repeated_feature_sources": repeated_feature_sources,
            "plateau": plateau,
            "clustered_below_target": clustered_below_target,
            "stuck_signals": stuck_signals,
            "batch_limit_reached": bool(batch_limit_reached),
            "remaining_candidate_estimate": max(0, int(unprocessed_candidate_count)),
            "duplicate_candidate_skip_count": len(duplicate_skips),
            "recommended_next_action": recommended,
        }

    def _run_advanced_recovery(
        self,
        *,
        callbacks: dict[str, Any],
        run_id: str,
        run_dir: Path,
        df: pd.DataFrame,
        profile: dict[str, Any],
        working_df: pd.DataFrame,
        working_profile: dict[str, Any],
        target_col: str,
        target_score: float,
        hpo: HPOSearcher,
        trainer: TrainingEngine,
        context: dict[str, Any],
        keeper: BestModelKeeper,
        recovery_actions: list[dict[str, Any]],
        trained_models: list[dict[str, Any]],
        physics_applied: bool,
        physics_features: list[str],
        branch_artifacts: dict[str, Any],
        train_and_record: Any,
        ensemble_pool: list[dict[str, Any]],
        executor_profile: str,
        tool_decisions: list[dict[str, Any]],
        skip_ensemble: bool = False,
    ) -> None:
        best_before = keeper.score_or_zero()
        families_tried = [str(item.get("model_name", "")) for item in trained_models if item.get("model_name")]
        decision = "escalate_to_advanced"
        self._trace(
            callbacks,
            run_id,
            run_dir,
            "target_not_met_after_branch",
            best_score=best_before,
            target_score=target_score,
            evaluated_candidates=len(trained_models),
        )
        self._trace(callbacks, run_id, run_dir, "escalation_checked", decision=decision, best_score=best_before, target_score=target_score)
        self._trace(callbacks, run_id, run_dir, "branch_escalated", from_arc="runtime_executor", to_arc="advanced", reason="target_not_met_after_validated_training")
        self._trace(callbacks, run_id, run_dir, "advanced_arc_selected", reason="target_not_met_after_validated_training")
        recovery_actions.append({"action": "advanced_arc_selected", "reason": "target_miss_with_recovery_evidence", "best_score_before": best_before, "executor_profile": executor_profile})
        recovery_actions[-1]["status"] = "selected"

        physics_decision = physics_signal_score(profile, df)
        tool_decisions.append({"tool": "PhysicsMathAgent", "stage": "advanced_recovery", **physics_decision})
        self._trace(callbacks, run_id, run_dir, "physics_math_considered", stage="advanced_recovery", **physics_decision)
        if physics_decision["selected"] and not physics_applied:
            self._trace(callbacks, run_id, run_dir, "physics_math_selected", stage="advanced_recovery", signal=physics_decision)
            self._trace(callbacks, run_id, run_dir, "tool_selected", tool="PhysicsMathAgent", branch="physics_math", reason="target_not_met_domain_recovery")
            self._trace(callbacks, run_id, run_dir, "tool_started", tool="PhysicsMathAgent", branch="physics_math")
            physics_result = PhysicsMathAgent().run(working_df, working_profile, context.get("sherlock_deduction", {}))
            branch_artifacts["physics_math_recovery"] = {
                "decision": physics_result.get("decision", {}),
                "new_feature_names": physics_result.get("new_feature_names", []),
                "log": physics_result.get("log", []),
            }
            recovery_features = list(physics_result.get("new_feature_names", []))
            self._trace(callbacks, run_id, run_dir, "tool_finished", tool="PhysicsMathAgent", branch="physics_math", feature_count=len(recovery_features))
            if physics_result.get("decision", {}).get("apply") and recovery_features:
                physics_action = {
                    "action": "physics_math",
                    "status": "features_added",
                    "features_added": recovery_features,
                    "feature_count": len(recovery_features),
                    "reason": "target_not_met_domain_recovery",
                }
                recovery_actions.append(physics_action)
                self._trace(callbacks, run_id, run_dir, "physics_math_tool_forced_by_domain", feature_count=len(recovery_features), features=recovery_features[:20])
                physics_step = {
                    "branch": "physics_math",
                    "action": "train_family",
                    "model_name": self._default_model(self._runtime_profile(dict(physics_result.get("updated_profile", working_profile)))),
                    "step_id": "advanced_recovery_physics_math",
                    "source": "target_not_met_physics_recovery",
                }
                physics_result_record = train_and_record(
                    "physics_math",
                    physics_result["enriched_df"],
                    self._runtime_profile(dict(physics_result.get("updated_profile", working_profile))),
                    recovery_features,
                    physics_step,
                )
                if physics_result_record is not None:
                    physics_action.update(
                        {
                            "status": "trained",
                            "model_name": physics_result_record.get("model_name", ""),
                            "score": float(physics_result_record.get("score", 0.0)),
                            "accepted_by_keeper": bool(physics_result_record.get("accepted_by_keeper", False)),
                        }
                    )
            else:
                recovery_actions.append(
                    {
                        "action": "physics_math",
                        "status": "skipped",
                        "reason": "agent_declined_or_no_features",
                        "features_added": [],
                        "feature_count": 0,
                    }
                )
        elif physics_applied:
            self._trace(callbacks, run_id, run_dir, "physics_math_recovery_already_applied", feature_count=len(physics_features))
            recovery_actions.append(
                {
                    "action": "physics_math",
                    "status": "already_applied",
                    "reason": "planned_branch_already_added_features",
                    "features_added": physics_features,
                    "feature_count": len(physics_features),
                }
            )
        else:
            recovery_actions.append(
                {
                    "action": "physics_math",
                    "status": "skipped",
                    "reason": physics_decision["reason"],
                    "signal": physics_decision,
                    "features_added": [],
                    "feature_count": 0,
                }
            )
            self._trace(callbacks, run_id, run_dir, "physics_math_skipped", stage="advanced_recovery", signal=physics_decision)

        forced_step = self._forced_neural_step(profile, source="plateau_stuck_override")
        self._trace(
            callbacks,
            run_id,
            run_dir,
            "forced_neural_created",
            model_name=forced_step["model_name"],
            force_neural=True,
            protected_candidate=True,
            must_train=True,
            source=forced_step["source"],
        )
        forced_result = train_and_record("tabular", df, profile, [], forced_step)
        forced_action = {
            "action": "forced_neural",
            "status": "trained" if forced_result is not None else "failed",
            "model_name": forced_step["model_name"],
            "source": forced_step["source"],
            "reason": "target_not_met_after_validated_training",
        }
        if forced_result is not None:
            forced_action.update(
                {
                    "score": float(forced_result.get("score", 0.0)),
                    "accepted_by_keeper": bool(forced_result.get("accepted_by_keeper", False)),
                }
            )
            if not forced_result.get("accepted_by_keeper", False):
                forced_action["reason"] = "trained_but_not_promoted_because_score_was_lower"
        recovery_actions.append(forced_action)

        ensemble_record = None
        if not skip_ensemble:
            ensemble_record = self._try_promote_ensemble(
                callbacks=callbacks,
                run_id=run_id,
                run_dir=run_dir,
                keeper=keeper,
                ensemble_pool=ensemble_pool,
                enabled=bool(context.get("enable_ensemble_promotion", False)),
            )
        ensemble_candidates = [item for item in trained_models if item.get("source") in {"tabular", "executor_breadth", "plateau_stuck_override", "forced_neural"}]
        if ensemble_record is not None:
            trained_models.append(
                {
                    "model_name": ensemble_record["model_name"],
                    "score": ensemble_record["score"],
                    "source": "ensemble",
                    "accepted_by_keeper": ensemble_record["accepted_by_keeper"],
                }
            )
            recovery_actions.append(
                {
                    "action": "ensemble",
                    "status": "promoted" if ensemble_record["accepted_by_keeper"] else "trained_not_promoted",
                    "candidate_count": ensemble_record["candidate_count"],
                    "score": ensemble_record["score"],
                    "accepted_by_keeper": ensemble_record["accepted_by_keeper"],
                    "reason": ensemble_record["reason"],
                }
            )
        elif skip_ensemble:
            recovery_actions.append(
                {
                    "action": "ensemble",
                    "status": "already_attempted",
                    "candidate_count": len(ensemble_candidates),
                    "reason": "ensemble_attempted_before_advanced_recovery",
                }
            )
        elif len(ensemble_candidates) >= 2:
            self._trace(
                callbacks,
                run_id,
                run_dir,
                "ensemble_attempted",
                attempted=True,
                candidate_count=len(ensemble_candidates),
                promoted=False,
                reason="ensemble_no_gain_or_disabled",
            )
            recovery_actions.append(
                {
                    "action": "ensemble",
                    "status": "attempted_not_promoted",
                    "candidate_count": len(ensemble_candidates),
                    "accepted_by_keeper": False,
                    "reason": "ensemble_no_gain_or_disabled",
                }
            )
        else:
            self._trace(callbacks, run_id, run_dir, "ensemble_attempted", attempted=False, candidate_count=len(ensemble_candidates), reason="not_enough_compatible_models")
            recovery_actions.append(
                {
                    "action": "ensemble",
                    "status": "skipped",
                    "candidate_count": len(ensemble_candidates),
                    "reason": "not_enough_compatible_models",
                }
            )

        if context.get("search_enabled"):
            self._trace(callbacks, run_id, run_dir, "research_deferred_to_controller", mode="privacy_safe_summary_only")
            recovery_actions.append({"action": "research", "status": "pending_controller", "reason": "search_enabled_after_recovery"})
        else:
            self._trace(callbacks, run_id, run_dir, "research_disabled", reason="search_not_enabled_for_executor")
            recovery_actions.append({"action": "research", "status": "disabled", "reason": "search_not_enabled_for_executor"})
        if keeper.score_or_zero() < target_score:
            self._trace(callbacks, run_id, run_dir, "target_still_not_met_final", best_score=keeper.score_or_zero(), target_score=target_score)
        self._trace(callbacks, run_id, run_dir, "advanced_recovery_finished", best_score=keeper.score_or_zero(), target_score=target_score)

    def _forced_neural_step(self, profile: dict[str, Any], *, source: str) -> dict[str, Any]:
        model_name = "VixanaTabularNNClassifier" if profile.get("task_type") == "classification" else "VixanaTabularNNRegressor"
        return {
            "branch": "tabular",
            "action": "force_neural_fallback",
            "model_family": model_name,
            "model_name": model_name,
            "protected": True,
            "force_neural": True,
            "protected_candidate": True,
            "must_train": True,
            "source": source,
            "step_id": "advanced_recovery_forced_neural",
        }

    def _try_promote_ensemble(
        self,
        *,
        callbacks: dict[str, Any],
        run_id: str,
        run_dir: Path,
        keeper: BestModelKeeper,
        ensemble_pool: list[dict[str, Any]],
        enabled: bool,
    ) -> dict[str, Any] | None:
        if not enabled:
            return None
        grouped: dict[str, list[dict[str, Any]]] = {}
        for item in ensemble_pool:
            grouped.setdefault(str(item.get("dataset_source", "tabular")), []).append(item)
        compatible = max(grouped.values(), key=len, default=[])
        compatible = sorted(compatible, key=lambda item: float(item.get("score", 0.0)), reverse=True)[:3]
        if len(compatible) < 2:
            return None
        task_type = str(compatible[0].get("task_type", "classification"))
        X_val = compatible[0]["X_val"]
        y_val = compatible[0]["y_val"]
        if not all(item.get("X_signature") == compatible[0].get("X_signature") for item in compatible):
            self._trace(callbacks, run_id, run_dir, "ensemble_skipped_incompatible_features", candidate_count=len(compatible))
            return None
        ensemble_name = "VixanaWeightedEnsembleClassifier" if task_type == "classification" else "VixanaWeightedEnsembleRegressor"
        model = VixanaWeightedEnsemble(
            [item["model"] for item in compatible],
            [float(item.get("score", 0.0)) for item in compatible],
            task_type,
        )
        try:
            y_pred = model.predict(X_val)
            y_proba = model.predict_proba(X_val)[:, 1] if task_type == "classification" and hasattr(model, "predict_proba") else None
        except Exception as exc:
            self._trace(
                callbacks,
                run_id,
                run_dir,
                "ensemble_skipped_prediction_error",
                candidate_count=len(compatible),
                error=str(exc),
            )
            return None
        score = compute_primary_metric(task_type, y_val, y_pred, y_proba)
        accepted = keeper.promote(
            model_object=model,
            score=float(score),
            model_name=ensemble_name,
            params={"members": [item.get("model_name", "") for item in compatible], "weights": model.weights},
            metrics={"primary_score": float(score)},
            hypothesis_id="advanced_recovery_weighted_ensemble",
            feature_names=list(compatible[0].get("feature_names", [])),
            source="ensemble",
        )
        if accepted:
            promote = callbacks.get("promote_best_result")
            if promote is not None:
                promote(run_id, score=float(score), model_name=ensemble_name, evaluated_finalists=None)
            self._trace(callbacks, run_id, run_dir, "candidate_promoted", model_name=ensemble_name, score=float(score), source="ensemble")
        else:
            self._trace(callbacks, run_id, run_dir, "candidate_rejected_lower_than_best", model_name=ensemble_name, score=float(score), best_score=keeper.score_or_zero(), source="ensemble")
        self._trace(
            callbacks,
            run_id,
            run_dir,
            "ensemble_attempted",
            attempted=True,
            candidate_count=len(compatible),
            promoted=accepted,
            score=float(score),
            members=[item.get("model_name", "") for item in compatible],
        )
        return {
            "model_name": ensemble_name,
            "score": float(score),
            "accepted_by_keeper": accepted,
            "candidate_count": len(compatible),
            "reason": "weighted_ensemble_accepted" if accepted else "weighted_ensemble_did_not_beat_keeper",
        }

    def _expand_model_steps(
        self,
        model_steps: list[dict[str, Any]],
        profile: dict[str, Any],
        context: dict[str, Any],
    ) -> list[dict[str, Any]]:
        min_families = max(1, int(context.get("min_model_families", 1) or 1))
        train_steps = [dict(step) for step in model_steps if not step.get("force_neural")]
        protected_steps = [dict(step) for step in model_steps if step.get("force_neural")]
        if not train_steps:
            return protected_steps
        seen = {self._normalize_model_name(self._model_for_step(step, profile), profile) for step in train_steps}
        if len(seen) >= min_families:
            return [*train_steps, *protected_steps]

        for candidate in context.get("skill_candidates", []) or []:
            model_name = str(candidate.get("model", "")).strip()
            if not model_name:
                continue
            normalized = self._normalize_model_name(model_name, profile)
            if normalized in seen:
                continue
            seen.add(normalized)
            train_steps.append(
                {
                    "branch": "tabular",
                    "action": "train_family",
                    "model_family": normalized,
                    "model_name": normalized,
                    "source": f"skill:{candidate.get('name', 'skill')}",
                    "hpo_space": dict(candidate.get("hyperparams", {}) or {}),
                    "step_id": f"skill_candidate_{len(seen):02d}_{normalized}",
                }
            )
            if len(seen) >= min_families:
                return [*train_steps, *protected_steps]

        for model_name in self._model_breadth(profile):
            normalized = self._normalize_model_name(model_name, profile)
            if normalized in seen:
                continue
            seen.add(normalized)
            train_steps.append(
                {
                    "branch": "tabular",
                    "action": "train_family",
                    "model_family": normalized,
                    "model_name": normalized,
                    "source": "executor_breadth",
                    "step_id": f"executor_breadth_{len(seen):02d}_{normalized}",
                }
            )
            if len(seen) >= min_families:
                break
        return [*train_steps, *protected_steps]

    def _model_breadth(self, profile: dict[str, Any]) -> list[str]:
        if profile.get("task_type") == "classification":
            candidates = [
                "LightGBM",
                "XGBoost",
                "CatBoost",
                "HistGradientBoosting",
                "RandomForest",
                "ExtraTrees",
                "LogisticRegression",
            ]
            registry = CLASSIFICATION_MODELS
        else:
            candidates = [
                "LightGBMRegressor",
                "XGBoostRegressor",
                "CatBoostRegressor",
                "HistGradientBoostingRegressor",
                "RandomForestRegressor",
                "ExtraTreesRegressor",
                "Ridge",
                "ElasticNet",
            ]
            registry = REGRESSION_MODELS
        return [name for name in candidates if registry.get(name) is not None]

    def _looks_like_physics_domain(self, profile: dict[str, Any], df: pd.DataFrame) -> bool:
        modalities = {str(item).lower() for item in profile.get("modalities", [])}
        if "physics_math" in modalities:
            return True
        raw_columns = list(df.columns) + list(profile.get("numeric_columns", [])) + list(profile.get("categorical_columns", []))
        normalized_names = {self._normalize_column_name(col) for col in raw_columns}
        names = " ".join(sorted(normalized_names))
        keywords = {
            "height",
            "weight",
            "sprint",
            "40yd",
            "40_yard",
            "40_yards",
            "forty_yard",
            "forty_yards",
            "forty",
            "vertical",
            "vertical_jump",
            "jump",
            "bench",
            "bench_press",
            "bench_press_reps",
            "broad",
            "broad_jump",
            "agility",
            "agility_3cone",
            "three_cone",
            "3cone",
            "shuttle",
            "speed",
            "athletic",
            "position",
            "player_type",
            "drafted",
        }
        return any(keyword in names for keyword in keywords)

    def _normalize_column_name(self, value: Any) -> str:
        lowered = str(value).strip().lower()
        lowered = lowered.replace("40yd", "40_yard").replace("40 yd", "40_yard")
        lowered = re.sub(r"[^a-z0-9]+", "_", lowered)
        lowered = re.sub(r"_+", "_", lowered).strip("_")
        return lowered

    @track
    def _train_candidate(
        self,
        *,
        model_name: str,
        df: pd.DataFrame,
        target_col: str,
        profile: dict[str, Any],
        target_score: float,
        hpo: HPOSearcher,
        trainer: TrainingEngine,
        context: dict[str, Any],
        source: str,
        hpo_space: dict[str, Any] | None = None,
        preprocessor_name: str = "auto_pipeline",
    ) -> dict[str, Any]:
        start = time.time()
        model_name = self._normalize_model_name(model_name, profile)
        hpo_space = hpo_space or {}
        train_df, val_df = self._split(df, target_col, profile["task_type"], context.get("prepared_data_contract"))
        raw_engineer = FeatureEngineer()
        prepared_train_raw, raw_state = raw_engineer.prepare_raw_frame(
            train_df.drop(columns=[target_col]),
            profile,
            drop_columns=profile.get("drop_columns", []),
            fit=True,
        )
        prepared_val_raw, _ = raw_engineer.prepare_raw_frame(
            val_df.drop(columns=[target_col]),
            profile,
            drop_columns=profile.get("drop_columns", []),
            fit=False,
            state=raw_state,
        )
        y_train = train_df[target_col].reset_index(drop=True)
        y_val = val_df[target_col].reset_index(drop=True)
        if profile["task_type"] == "classification":
            encoder = LabelEncoder()
            y_train = pd.Series(encoder.fit_transform(y_train.astype(str)))
            y_val = pd.Series(encoder.transform(y_val.astype(str)))

        resolved_preprocessor_name = preprocessor_name or "auto_pipeline"
        if resolved_preprocessor_name == "default":
            resolved_preprocessor_name = "auto_pipeline"

        if "VixanaTabularNN" in model_name or model_name in {"MLPClassifier", "MLPRegressor"}:
            if resolved_preprocessor_name in {"auto_pipeline", "tree_shape_focus", "categorical_signal_focus", "native_categorical_boosting"}:
                resolved_preprocessor_name = "linear_signal_probe"

        preprocessor = raw_engineer._get_preprocessing_pipeline(resolved_preprocessor_name, prepared_train_raw, y_train, profile, column_policy=profile)

        def model_builder(params, _preprocessor=preprocessor, _model_name=model_name):
            from sklearn.pipeline import Pipeline

            return Pipeline(
                [
                    ("preprocessor", _preprocessor),
                    ("model", build_estimator(_model_name, profile["task_type"], params)),
                ]
            )

        if model_name in {"VixanaTabularNNClassifier", "VixanaTabularNNRegressor"}:
            params = {**hpo.get_warm_start_params(model_name, hpo_space), **{k: v for k, v in hpo_space.items() if v != "auto"}}
            cv_score = 0.0
            actual_hpo_space = {}
            hpo_evidence = make_hpo_evidence(
                status="skipped",
                model_name=model_name,
                requested_trials=0,
                completed_trials=0,
                search_backend="warm_start",
                timeout_seconds=0,
                stop_reason="neural_uses_protected_warm_start",
                stage="stage_2_modeling",
            )
        else:
            try:
                family_budget = context.get("family_budget")
                cycle_index = context.get("cycle_index", 0)
                trial_callback = None
                hpo_trial_count = 0
                if family_budget is not None:
                    family_budget.start_family(model_name, cycle_index)
                    def optuna_callback(study, trial, score, params):
                        nonlocal hpo_trial_count
                        hpo_trial_count = max(hpo_trial_count, int(getattr(trial, "number", 0)) + 1)
                        decision, stats = family_budget.record_trial(model_name, score, cycle_index)
                        return decision
                    trial_callback = optuna_callback

                requested_trials = max(1, int(context.get("hpo_trials", 15)))
                timeout_seconds = max(5, int(context.get("hpo_timeout_seconds", 30)))
                params, cv_score, study = hpo.search(
                    {"model": model_name, "hpo_space": hpo_space},
                    prepared_train_raw,
                    y_train,
                    profile["task_type"],
                    n_trials=requested_trials,
                    timeout_seconds=timeout_seconds,
                    model_builder=model_builder,
                    stop_fn=context.get("stop_fn"),
                    trial_callback=trial_callback,
                )
                materialized_trials = [getattr(trial, "user_attrs", {}).get("materialized_params", trial.params) for trial in study.trials]
                actual_hpo_space = {
                    key: sorted({trial_params.get(key) for trial_params in materialized_trials if key in trial_params})
                    for key in params.keys()
                }
                completed_trials = len([trial for trial in study.trials if getattr(trial, "state", None) and trial.state.name == "COMPLETE"])
                hpo_evidence = make_hpo_evidence(
                    status="completed" if completed_trials else "failed",
                    model_name=model_name,
                    requested_trials=requested_trials,
                    completed_trials=max(completed_trials, hpo_trial_count),
                    best_cv_score=float(cv_score or 0.0),
                    best_params=params,
                    search_backend="optuna",
                    timeout_seconds=timeout_seconds,
                    fallback_used=False,
                    stop_reason="completed" if completed_trials else "no_complete_trials",
                    stage="stage_2_modeling",
                )
            except Exception:
                params = {**hpo.get_warm_start_params(model_name, hpo_space), **{k: v for k, v in hpo_space.items() if v != "auto"}}
                cv_score = 0.0
                actual_hpo_space = {}
                hpo_evidence = make_hpo_evidence(
                    status="failed",
                    model_name=model_name,
                    requested_trials=max(1, int(context.get("hpo_trials", 15))),
                    completed_trials=0,
                    best_cv_score=0.0,
                    best_params=params,
                    search_backend="optuna",
                    timeout_seconds=max(5, int(context.get("hpo_timeout_seconds", 30))),
                    fallback_used=True,
                    stop_reason="warm_start_after_hpo_failure",
                    stage="stage_2_modeling",
                )
        if profile["task_type"] == "classification" and hpo_space.get("scale_pos_weight") == "auto":
            counts = y_train.value_counts()
            if len(counts) == 2 and int(counts.min()) > 0:
                params["scale_pos_weight"] = float(counts.max() / counts.min())

        model, history, status = trainer.train(
            model_name,
            profile["task_type"],
            params,
            prepared_train_raw,
            prepared_val_raw,
            y_train,
            y_val,
            target_score,
            patience=max(2, int(context.get("training_patience", 5))),
            model_builder=model_builder,
            stop_fn=context.get("stop_fn"),
        )
        if not history:
            y_pred = model.predict(prepared_val_raw)
            y_proba = model.predict_proba(prepared_val_raw)[:, 1] if profile["task_type"] == "classification" and hasattr(model, "predict_proba") else None
            score = compute_primary_metric(profile["task_type"], y_val, y_pred, y_proba)
        else:
            score = max(float(item.get("val_score", 0.0)) for item in history)
        feature_names = self._feature_names(model, prepared_train_raw)
        return {
            "model_object": model,
            "model_name": model_name,
            "score": float(score),
            "params": params,
            "cv_score": float(cv_score or 0.0),
            "actual_hpo_space": actual_hpo_space,
            "hpo_evidence": hpo_evidence,
            "history": history,
            "status": status,
            "source": source,
            "feature_names": feature_names,
            "elapsed_seconds": round(time.time() - start, 3),
            "_ensemble_payload": {
                "X_val": prepared_val_raw,
                "y_val": y_val,
                "task_type": profile["task_type"],
                "X_signature": tuple(str(col) for col in prepared_val_raw.columns),
            },
        }

    def _split(self, df: pd.DataFrame, target_col: str, task_type: str, prepared_contract: dict[str, Any] | None = None) -> tuple[pd.DataFrame, pd.DataFrame]:
        if prepared_contract and prepared_contract.get("status") == "ready":
            train_path = Path(str(prepared_contract.get("train_split_path", "")))
            val_path = Path(str(prepared_contract.get("val_split_path", "")))
            if train_path.exists() and val_path.exists():
                try:
                    train_df = pd.read_csv(train_path)
                    val_df = pd.read_csv(val_path)
                    train_columns = set(train_df.columns)
                    val_columns = set(val_df.columns)
                    candidate_columns = set(df.columns)
                    if target_col in train_columns and train_columns == val_columns and train_columns == candidate_columns:
                        return train_df.copy(), val_df.copy()
                except Exception:
                    pass
        stratify = None
        if task_type == "classification":
            counts = df[target_col].value_counts(dropna=False)
            estimated_test_size = max(1, int(ceil(len(df) * 0.2)))
            estimated_train_size = max(1, len(df) - estimated_test_size)
            if len(counts) > 1 and int(counts.min()) >= 2 and estimated_test_size >= len(counts) and estimated_train_size >= len(counts):
                stratify = df[target_col]
        train_df, val_df = CustodyBoundary.train_test_split(df, test_size=0.2, random_state=42, stratify=stratify)
        return train_df.copy(), val_df.copy()

    def _runtime_profile(self, profile: dict[str, Any]) -> dict[str, Any]:
        task_type = str(profile.get("task_type", "classification"))
        profile["task_type"] = "classification" if task_type.endswith("classification") else task_type
        profile.setdefault("drop_columns", [])
        profile.setdefault("datetime_cols", profile.get("datetime_columns", []))
        profile.setdefault("high_cardinality_strategy", {})
        profile.setdefault("id_like_columns", [])
        profile.setdefault("possible_leakage_columns", [])
        profile.setdefault("warnings", [])
        return profile

    def _executor_profile(self, value: Any) -> str:
        profile = str(value or "safe").strip().lower()
        return profile if profile in {"safe", "aggressive", "debug"} else "safe"

    def _model_for_step(self, step: dict[str, Any], profile: dict[str, Any]) -> str:
        return str(step.get("model_name") or step.get("model_family") or self._default_model(profile))

    def _default_model(self, profile: dict[str, Any]) -> str:
        return "HistGradientBoosting" if profile.get("task_type") == "classification" else "HistGradientBoostingRegressor"

    def _normalize_model_name(self, model_name: str, profile: dict[str, Any]) -> str:
        if profile.get("task_type") == "classification":
            classification_map = {
                "Ridge": "RidgeClassifier",
                "ElasticNet": "LogisticRegression",
                "SVR": "SVC_RBF",
                "MLPRegressor": "MLPClassifier",
            }
            if model_name in classification_map:
                return classification_map[model_name]
            if model_name == "VixanaTabularNNRegressor":
                return "VixanaTabularNNClassifier"
            return model_name.replace("Regressor", "")
        regression_map = {
            "HistGradientBoosting": "HistGradientBoostingRegressor",
            "RandomForest": "RandomForestRegressor",
            "ExtraTrees": "ExtraTreesRegressor",
            "XGBoost": "XGBoostRegressor",
            "LightGBM": "LightGBMRegressor",
            "CatBoost": "CatBoostRegressor",
            "GradientBoosting": "GradientBoostingRegressor",
            "AdaBoost": "AdaBoostRegressor",
            "KNeighbors": "KNeighborsRegressor",
            "MLPClassifier": "MLPRegressor",
            "VixanaTabularNNClassifier": "VixanaTabularNNRegressor",
        }
        return regression_map.get(model_name, model_name)

    def _feature_names(self, model: Any, fallback: pd.DataFrame) -> list[str]:
        try:
            preprocessor = model.named_steps["preprocessor"]
            return [str(item) for item in preprocessor.get_feature_names_out()]
        except Exception:
            return [str(col) for col in fallback.columns]

    def _trace(self, callbacks: dict[str, Any], run_id: str, run_dir: Path, event: str, **payload: Any) -> None:
        trace = callbacks.get("append_trace_event")
        if trace is not None:
            trace(run_id, run_dir, event, **payload)

    def _message(self, callbacks: dict[str, Any], run_id: str, agent: str, message: str) -> None:
        push = callbacks.get("push_message")
        if push is not None:
            push(run_id, agent, message)

    def _sync(self, callbacks: dict[str, Any], run_id: str, **fields: Any) -> None:
        sync = callbacks.get("sync_run_fields")
        if sync is not None:
            sync(run_id, **fields)
