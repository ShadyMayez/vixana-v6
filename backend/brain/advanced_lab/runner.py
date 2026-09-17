from __future__ import annotations

import json
import os
import time
import hashlib
from pathlib import Path
from typing import Any, Callable

import yaml

from backend.awareness import (
    build_big_awareness_board,
    build_coding_agent_status,
    build_god_supervisor_decision,
    build_stage3_action_plan,
    build_team_consensus,
    build_team_proposals,
)
from backend.brain.advanced_lab.adapters import AdvancedAdapterRegistry
from backend.brain.branch_executor import BranchExecutor
from backend.brain.executor import physics_signal_score
from backend.brain.hypotheses import HypothesisFactory
from backend.brain.pipeline_supervisor import PipelineSupervisor
from backend.brain.tools import ToolRegistry
from backend.knowledge_base.kb_runtime import KBRuntime
from backend.orchestration.best_model_keeper import BestModelKeeper


class AdvancedLabRunner:
    """First-class Stage 3 owner for advanced tabular recovery."""

    def __init__(
        self,
        *,
        executor: BranchExecutor | None = None,
        adapter_registry: AdvancedAdapterRegistry | None = None,
        supervisor: PipelineSupervisor | None = None,
    ) -> None:
        self.executor = executor or BranchExecutor()
        self.adapter_registry = adapter_registry or AdvancedAdapterRegistry()
        self.supervisor = supervisor or PipelineSupervisor()

    def run(self, plan: dict[str, Any], context: dict[str, Any]) -> dict[str, Any]:
        run_id = str(context.get("run_id", ""))
        run_dir = Path(context.get("run_dir", "."))
        run_dir.mkdir(parents=True, exist_ok=True)
        callbacks = context.get("callbacks", {}) or {}
        keeper: BestModelKeeper = context["keeper"]
        target_score = float(context.get("target_score", 0.9))
        profile = dict(context.get("profile", {}) or {})
        stage2_payload = dict(context.get("stage2_payload", {}) or {})
        stage2_results = list(context.get("stage2_results", []) or [])
        stage2_trained = list(context.get("stage2_trained_models", []) or [])
        base_executor_context = dict(context.get("executor_context", {}) or {})
        search_enabled = self._env_bool("VIXANA_STAGE3_SEARCH_ENABLED", self._env_bool("VIXANA_BRAIN_V2_SEARCH_ENABLED", False))
        dl_stack_enabled = self._env_bool("VIXANA_STAGE3_DL_STACK_ENABLED", True)
        max_candidates = self._env_int("VIXANA_STAGE3_MAX_CANDIDATES", 4)
        started = time.time()

        adapter_status = self.adapter_registry.status()
        prompt_package = self._load_prompt_package()
        skill_cards = self._load_stage3_skill_cards(context.get("skills_dir"))
        stage3_kb_guidance = self._stage3_kb_guidance(
            context=context,
            profile=profile,
            stage2_results=stage2_results,
            keeper=keeper,
            target_score=target_score,
            adapter_status=adapter_status,
        )
        stage3_kb_usage = self._stage3_kb_usage(stage3_kb_guidance)
        tool_context = {
            "profile": profile,
            "dataframe": context.get("dataframe"),
            "skills_matched": [*list(context.get("skills_matched", []) or []), *skill_cards],
            "kb_usage": stage3_kb_usage,
            "executor_profile": str(context.get("executor_profile", "safe")),
        }
        tool_registry = ToolRegistry()
        stage3_tool_decisions = tool_registry.as_records(tool_context)
        stage3_tool_results = tool_registry.result_records(tool_context)
        stage3_executable_hypotheses = HypothesisFactory().create(
            profile=profile,
            tool_decisions=stage3_tool_decisions,
            kb_usage=stage3_kb_usage,
            skills_matched=skill_cards,
            limit=max_candidates,
        )
        stage3_executable_payload = [hypothesis.to_dict() for hypothesis in stage3_executable_hypotheses]
        model_family_board = self._model_family_board(
            stage2_results=stage2_results,
            stage2_trained=stage2_trained,
            executable_hypotheses=stage3_executable_payload,
            adapter_status=adapter_status,
            keeper=keeper,
        )
        stage3_plan = self._build_plan(
            plan=plan,
            context=context,
            adapter_status=adapter_status,
            max_candidates=max_candidates,
            search_enabled=search_enabled,
            dl_stack_enabled=dl_stack_enabled,
            prompt_package=prompt_package,
            kb_guidance=stage3_kb_guidance,
            kb_usage=stage3_kb_usage,
            tool_decisions=stage3_tool_decisions,
            tool_results=stage3_tool_results,
            skill_cards=skill_cards,
            executable_hypotheses=stage3_executable_payload,
            model_family_board=model_family_board,
        )
        awareness_runtime_context = {
            "run_id": run_id,
            "stage": "stage_3_advanced_lab",
            "task_type": profile.get("task_type", "unknown"),
            "target_metric": profile.get("metric_name", "accuracy"),
            "target_score": target_score,
            "best_score": keeper.score_or_zero(),
            "trusted_best_score": keeper.score_or_zero(),
            "trusted_best_model": keeper.model_name,
            "raw_best_score": keeper.score_or_zero(),
            "raw_best_model": keeper.model_name,
            "current_anchor": {"model_name": keeper.model_name, "score": keeper.score_or_zero(), "model_family": keeper.source},
            "dataset_personality": {"task_type": profile.get("task_type", "unknown")},
            "weakness_profile": {
                "primary_weakness": "plateau_below_target" if keeper.score_or_zero() < target_score else "target_met",
                "repeated_paths": [item.get("model_name", "") for item in stage2_results if not item.get("accepted_by_keeper", False)][:4],
                "stage3_candidate_needed": keeper.score_or_zero() < target_score,
            },
            "budget_state": {"budget_level": "medium"},
            "model_history": stage2_results,
            "stage3_evidence": {
                "plateau_evidence": keeper.score_or_zero() < target_score,
                "requested": True,
                "gate_unlocked": True,
            },
            "hpo_status": dict(context.get("hpo_status", {}) or {}),
            "hpo_history": list(context.get("hpo_history", []) or []),
            "artifacts": {"stage_3_advanced_lab_plan_path": str(run_dir / "stage_3_advanced_lab_plan.json")},
            "available_tools": [item.get("tool_name", item.get("tool", "")) for item in stage3_tool_decisions],
            "available_capabilities": {"keeper_authority": "BestModelKeeper only", "stage3_gate_unlocked": True},
        }
        big_awareness_board = build_big_awareness_board(awareness_runtime_context)
        team_proposals = build_team_proposals(big_awareness_board)
        team_consensus = build_team_consensus(big_awareness_board, team_proposals)
        stage3_action_plan = build_stage3_action_plan(big_awareness_board, team_consensus)
        coding_agent_status = build_coding_agent_status(
            run_dir=run_dir,
            repo_root=Path(__file__).resolve().parents[3],
            patch_intents=[],
            test_commands=[],
        )
        god_supervisor_decision = build_god_supervisor_decision(big_awareness_board, team_consensus)
        self._safe_json(run_dir / "stage_3_advanced_lab_plan.json", stage3_plan)
        self._safe_json(run_dir / "stage_3_adapter_status.json", adapter_status)
        self._safe_json(run_dir / "stage_3_neural_portfolio.json", stage3_plan["neural_portfolio"])
        self._safe_json(run_dir / "stage_3_prompt_package.json", prompt_package)
        self._safe_json(run_dir / "stage_3_kb_guidance.json", stage3_kb_guidance)
        self._safe_json(run_dir / "stage_3_tool_decisions.json", {"tool_decisions": stage3_tool_decisions, "tool_results": stage3_tool_results})
        self._safe_json(run_dir / "stage_3_model_family_board.json", model_family_board)
        self._safe_json(
            run_dir / "stage_3_executable_hypotheses.json",
            {
                "hypothesis_count": len(stage3_executable_payload),
                "hypotheses": stage3_executable_payload,
                "sources": sorted({str(item.get("source", "")) for item in stage3_executable_payload}),
            },
        )
        self._safe_json(run_dir / "big_awareness_board.json", big_awareness_board.to_dict())
        self._safe_json(run_dir / "agent_proposals.json", {"proposals": [item.to_dict() for item in team_proposals]})
        self._safe_json(run_dir / "team_consensus_decision.json", team_consensus.to_dict())
        self._safe_json(run_dir / "god_supervisor_decision.json", god_supervisor_decision)
        self._safe_json(run_dir / "coding_agent_patch_report.json", coding_agent_status.to_dict())
        self._trace(callbacks, run_id, run_dir, "stage_3_advanced_lab_started", **stage3_plan["trigger"])
        self._trace(
            callbacks,
            run_id,
            run_dir,
            "stage_3_action_plan_created",
            actions=stage3_action_plan,
            recommended_next_action=team_consensus.recommended_next_action,
        )
        self._trace(
            callbacks,
            run_id,
            run_dir,
            "stage_3_knowledge_tools_loaded",
            prompt_count=len(prompt_package.get("prompts", {})),
            kb_matched_count=stage3_kb_usage.get("matched_count", 0),
            skill_count=len(skill_cards),
            selected_tool_count=len([item for item in stage3_tool_decisions if item.get("use")]),
            executable_hypothesis_count=len(stage3_executable_payload),
        )

        recovery_actions: list[dict[str, Any]] = [
            {
                "action": "advanced_lab_selected",
                "status": "selected",
                "reason": stage3_plan["trigger"].get("reason", "stage_3_triggered"),
                "best_score_before": keeper.score_or_zero(),
                "candidate_count_before": len(stage2_results),
            }
        ]
        candidate_results: list[dict[str, Any]] = []
        trained_models: list[dict[str, Any]] = []
        validation_metrics: list[dict[str, Any]] = []
        skipped_branches: list[dict[str, Any]] = []
        branch_artifacts: dict[str, Any] = {}
        tool_decisions: list[dict[str, Any]] = []
        ensemble_pool = list(stage2_payload.get("ensemble_pool", []) or [])

        action_results: dict[str, Any] = {}
        ensemble_record = None
        search_status: dict[str, Any] | None = None
        search_query_plan: dict[str, Any] | None = None
        search_synthesis: dict[str, Any] | None = None
        search_retry_result: dict[str, Any] = {}
        for action in stage3_action_plan:
            if not bool(action.get("selected", False)):
                continue
            action_name = str(action.get("action", ""))
            if action_name == "stage3_hypothesis_retries":
                action_results[action_name] = self._run_stage3_hypothesis_retries(
                    context=context,
                    base_executor_context=base_executor_context,
                    executable_hypotheses=stage3_executable_payload,
                    max_candidates=max_candidates,
                    recovery_actions=recovery_actions,
                )
            elif action_name == "stronger_hpo_retries":
                action_results[action_name] = self._run_stronger_hpo_retries(
                    context=context,
                    base_executor_context=base_executor_context,
                    stage2_results=stage2_results,
                    max_candidates=max_candidates,
                    recovery_actions=recovery_actions,
                )
            elif action_name == "physics_math_retry":
                action_results[action_name] = self._run_physics_retry(
                    context=context,
                    base_executor_context=base_executor_context,
                    stage2_payload=stage2_payload,
                    recovery_actions=recovery_actions,
                )
            elif action_name == "forced_neural":
                action_results[action_name] = self._run_forced_neural(
                    context=context,
                    base_executor_context=base_executor_context,
                    recovery_actions=recovery_actions,
                )
            elif action_name == "ensemble":
                ensemble_record = self._run_ensemble(
                    callbacks=callbacks,
                    run_id=run_id,
                    run_dir=run_dir,
                    keeper=keeper,
                    ensemble_pool=ensemble_pool,
                    recovery_actions=recovery_actions,
                    enabled=bool(context.get("enable_ensemble_promotion", True)),
                )
                continue
            elif action_name == "search":
                search_status, search_query_plan, search_synthesis, search_retry_result = self._run_supervisor_gated_search(
                    context=context,
                    base_executor_context=base_executor_context,
                    stage2_results=[*stage2_results, *candidate_results],
                    search_enabled=search_enabled,
                    recovery_actions=recovery_actions,
                )
                action_results[action_name] = search_retry_result
            result_payload = action_results.get(action_name, {})
            self._merge_executor_result(result_payload, candidate_results, trained_models, validation_metrics, skipped_branches, branch_artifacts, tool_decisions)
            ensemble_pool.extend(result_payload.get("_stage3_payload", {}).get("ensemble_pool", []) or [])
        if ensemble_record:
            trained_models.append(
                {
                    "model_name": ensemble_record["model_name"],
                    "score": ensemble_record["score"],
                    "source": "stage_3_ensemble",
                    "accepted_by_keeper": ensemble_record["accepted_by_keeper"],
                }
            )
            candidate_results.append(
                {
                    "model_name": ensemble_record["model_name"],
                    "score": ensemble_record["score"],
                    "source": "stage_3_ensemble",
                    "accepted_by_keeper": ensemble_record["accepted_by_keeper"],
                    "reason": ensemble_record["reason"],
                    "elapsed_seconds": 0.0,
                }
            )
        result = {
            "mode": "stage_3_advanced_lab",
            "advanced_recovery_ran": True,
            "target_met_after_recovery": keeper.score_or_zero() >= target_score,
            "candidate_results": candidate_results,
            "trained_models": trained_models,
            "validation_metrics": validation_metrics,
            "skipped_branches": skipped_branches,
            "branch_artifacts": branch_artifacts,
            "tool_decisions": tool_decisions,
            "recovery_actions": recovery_actions,
            "adapter_status": adapter_status,
            "stage_3_plan_path": str(run_dir / "stage_3_advanced_lab_plan.json"),
            "stage_3_result_path": str(run_dir / "stage_3_advanced_lab_result.json"),
            "stage_3_neural_portfolio_path": str(run_dir / "stage_3_neural_portfolio.json"),
            "stage_3_adapter_status_path": str(run_dir / "stage_3_adapter_status.json"),
            "stage_3_search_audit_path": str(run_dir / "stage_3_search_audit.json"),
            "stage_3_prompt_package_path": str(run_dir / "stage_3_prompt_package.json"),
            "stage_3_kb_guidance_path": str(run_dir / "stage_3_kb_guidance.json"),
            "stage_3_tool_decisions_path": str(run_dir / "stage_3_tool_decisions.json"),
            "stage_3_model_family_board_path": str(run_dir / "stage_3_model_family_board.json"),
            "stage_3_executable_hypotheses_path": str(run_dir / "stage_3_executable_hypotheses.json"),
            "stage_3_kb_usage": stage3_kb_usage,
            "stage_3_tool_decisions": stage3_tool_decisions,
            "stage_3_tool_result_count": len(stage3_tool_results),
            "stage_3_skill_count": len(skill_cards),
            "stage_3_prompt_versions": prompt_package.get("versions", {}),
            "stage_3_model_family_board": model_family_board,
            "awareness_status": {"status": "ready", "stage": "stage_3_advanced_lab", "proposal_count": len(team_proposals), "confidence": team_consensus.confidence},
            "big_awareness_board": big_awareness_board.to_dict(),
            "agent_proposals": [item.to_dict() for item in team_proposals],
            "team_consensus": team_consensus.to_dict(),
            "god_supervisor_decision": god_supervisor_decision,
            "stage3_action_plan": stage3_action_plan,
            "coding_agent_status": coding_agent_status.to_dict(),
            "coding_agent_patch_report_path": str(run_dir / "coding_agent_patch_report.json"),
            "awareness_artifacts": {
                "big_awareness_board_path": str(run_dir / "big_awareness_board.json"),
                "agent_proposals_path": str(run_dir / "agent_proposals.json"),
                "team_consensus_path": str(run_dir / "team_consensus_decision.json"),
                "god_supervisor_decision_path": str(run_dir / "god_supervisor_decision.json"),
                "coding_agent_report_path": str(run_dir / "coding_agent_patch_report.json"),
            },
            "search_executable_hypotheses_path": str(run_dir / "search_executable_hypotheses.json") if (run_dir / "search_executable_hypotheses.json").exists() else "",
            "research_status": search_status or {},
            "search_query_plan": search_query_plan or {},
            "search_synthesis": search_synthesis or {},
            "search_retry_result": {
                "trained_count": len(search_retry_result.get("trained_models", [])),
                "best_model_name": keeper.model_name,
                "best_score": keeper.score_or_zero(),
            }
            if search_retry_result
            else {},
            "advanced_candidate_count": len(candidate_results),
            "advanced_promoted_count": len([item for item in candidate_results if item.get("accepted_by_keeper")]),
            "advanced_rejected_count": len([item for item in candidate_results if not item.get("accepted_by_keeper")]),
            "best_model_name": keeper.model_name,
            "best_score": keeper.score_or_zero(),
            "elapsed_seconds": round(time.time() - started, 3),
            "keeper": keeper,
        }
        self._safe_json(run_dir / "stage_3_search_audit.json", {"research_status": search_status, "query_plan": search_query_plan, "synthesis": search_synthesis})
        self._safe_json(run_dir / "stage_3_advanced_lab_result.json", {k: v for k, v in result.items() if k != "keeper"})
        if keeper.score_or_zero() < target_score:
            self._trace(callbacks, run_id, run_dir, "target_still_not_met_final", best_score=keeper.score_or_zero(), target_score=target_score, stage="stage_3_advanced_lab")
        self._trace(
            callbacks,
            run_id,
            run_dir,
            "stage_3_advanced_lab_completed",
            best_model_name=keeper.model_name,
            best_score=keeper.score_or_zero(),
            advanced_candidate_count=result["advanced_candidate_count"],
            target_met=result["target_met_after_recovery"],
        )
        return result

    def _load_prompt_package(self) -> dict[str, Any]:
        prompt_dir = Path(__file__).resolve().parents[1] / "prompts"
        prompt_names = [
            "common_contract",
            "data_reasoner",
            "hypothesis_agent",
            "model_portfolio_commander",
            "neural_lab",
            "research_agent",
            "evaluator",
            "supervisor",
        ]
        prompts: dict[str, str] = {}
        versions: dict[str, dict[str, Any]] = {}
        missing: list[str] = []
        for name in prompt_names:
            path = prompt_dir / f"{name}.md"
            if not path.exists():
                missing.append(name)
                continue
            text = path.read_text(encoding="utf-8")
            prompts[name] = text
            versions[name] = {
                "path": str(path),
                "sha256": hashlib.sha256(text.encode("utf-8")).hexdigest()[:16],
                "bytes": len(text.encode("utf-8")),
            }
        return {"prompt_dir": str(prompt_dir), "prompts": prompts, "versions": versions, "missing": missing}

    def _load_stage3_skill_cards(self, skills_dir: Any) -> list[dict[str, Any]]:
        if not skills_dir:
            return []
        base = Path(skills_dir)
        skill_names = {
            "custom_neural_architect.yaml",
            "stuck_sign_escape.yaml",
            "vixana-physics-math.yaml",
            "high_cardinality_categoricals.yaml",
            "imbalanced_classification.yaml",
            "many_features.yaml",
        }
        cards: list[dict[str, Any]] = []
        for path in sorted(base.glob("*.yaml")):
            if path.name not in skill_names:
                continue
            try:
                raw = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
            except Exception as exc:
                cards.append({"name": path.stem, "path": str(path), "load_error": str(exc)})
                continue
            cards.append(
                {
                    "name": raw.get("name", path.stem),
                    "path": str(path),
                    "description": raw.get("description", ""),
                    "trigger_conditions": raw.get("trigger_conditions", {}),
                    "capabilities": raw.get("capabilities", []),
                    "guardrails": raw.get("guardrails", raw.get("rules", [])),
                    "tool_hooks": raw.get("tool_hooks", []),
                    "outputs": raw.get("outputs", []),
                    "priority": float(raw.get("priority", raw.get("confidence_boost", 0.0)) or 0.0),
                    "confidence_boost": float(raw.get("confidence_boost", 0.0) or 0.0),
                    "model": raw.get("model", ""),
                    "hyperparams": raw.get("hyperparams", {}),
                    "notes": raw.get("notes", raw.get("description", "")),
                }
            )
        cards.sort(key=lambda item: float(item.get("priority", 0.0) or 0.0), reverse=True)
        return cards

    def _stage3_kb_guidance(
        self,
        *,
        context: dict[str, Any],
        profile: dict[str, Any],
        stage2_results: list[dict[str, Any]],
        keeper: BestModelKeeper,
        target_score: float,
        adapter_status: dict[str, Any],
    ) -> dict[str, Any]:
        kb_runtime = context.get("kb_runtime")
        if kb_runtime is None:
            kb_base_dir = context.get("kb_base_dir")
            if kb_base_dir:
                try:
                    kb_runtime = KBRuntime(kb_base_dir)
                except Exception as exc:
                    return {"moment": "stage_3_advanced_lab", "available": False, "error": str(exc), "retrieval": {}, "synthesis": {}}
        if kb_runtime is None:
            return {"moment": "stage_3_advanced_lab", "available": False, "reason": "kb_runtime_not_provided", "retrieval": {}, "synthesis": {}}
        families_tried = sorted({str(item.get("model_name", "")) for item in stage2_results if item.get("model_name")})
        available_libraries = []
        try:
            available_libraries.extend(list(kb_runtime.available_libraries()))
        except Exception:
            pass
        for name, status in adapter_status.items():
            if isinstance(status, dict) and status.get("available"):
                available_libraries.append(name)
        available_libraries = sorted(set(available_libraries))
        kb_context = {
            **profile,
            "stage": "stage_3_advanced_lab",
            "moment": "before_stage_3_advanced_lab",
            "task_type": profile.get("task_type"),
            "target_score": target_score,
            "best_score": keeper.score_or_zero(),
            "score_gap": max(0.0, target_score - keeper.score_or_zero()),
            "families_tried": families_tried,
            "candidate_results": [
                {
                    "model_name": item.get("model_name", ""),
                    "score": item.get("score", 0.0),
                    "source": item.get("source", ""),
                    "accepted_by_keeper": item.get("accepted_by_keeper", False),
                }
                for item in stage2_results
            ],
            "available_libraries": available_libraries,
            "risk_flags": profile.get("risk_flags", []),
            "disabled_branches": context.get("disabled_branches", []),
        }
        try:
            guidance = kb_runtime.query(kb_context, "before_stage_3_advanced_lab")
            guidance["available"] = True
            guidance["context_shape"] = {
                "candidate_count": len(stage2_results),
                "families_tried": families_tried,
                "score_gap": kb_context["score_gap"],
                "raw_rows_sent": False,
            }
            return guidance
        except Exception as exc:
            return {"moment": "stage_3_advanced_lab", "available": False, "error": str(exc), "retrieval": {}, "synthesis": {}}

    def _stage3_kb_usage(self, guidance: dict[str, Any]) -> dict[str, Any]:
        retrieval = guidance.get("retrieval", {}) if isinstance(guidance, dict) else {}
        synthesis = guidance.get("synthesis", {}) if isinstance(guidance, dict) else {}
        matched_cards = retrieval.get("matched_cards", []) if isinstance(retrieval, dict) else []
        blocked_cards = retrieval.get("blocked_cards", []) if isinstance(retrieval, dict) else []
        matched_ids = [str(card.get("id", card.get("title", ""))) for card in matched_cards if isinstance(card, dict)]
        return {
            "checkpoint": "before_stage_3_advanced_lab",
            "matched_count": len(matched_cards or []),
            "blocked_count": len(blocked_cards or []),
            "matched_cards": matched_cards or [],
            "matched_card_ids": matched_ids,
            "blocked_cards": blocked_cards or [],
            "recommended_next_actions": retrieval.get("recommended_next_actions", []) if isinstance(retrieval, dict) else [],
            "experiment_candidates": retrieval.get("experiment_candidates", []) if isinstance(retrieval, dict) else [],
            "missing_dependencies": retrieval.get("missing_dependencies", []) if isinstance(retrieval, dict) else [],
            "risk_warnings": retrieval.get("risk_warnings", []) if isinstance(retrieval, dict) else [],
            "synthesis": synthesis,
            "available": bool(guidance.get("available", False)) if isinstance(guidance, dict) else False,
        }

    def _model_family_board(
        self,
        *,
        stage2_results: list[dict[str, Any]],
        stage2_trained: list[dict[str, Any]],
        executable_hypotheses: list[dict[str, Any]],
        adapter_status: dict[str, Any],
        keeper: BestModelKeeper,
    ) -> dict[str, Any]:
        observed: dict[str, dict[str, Any]] = {}
        for item in [*stage2_results, *stage2_trained]:
            model_name = str(item.get("model_name", ""))
            if not model_name:
                continue
            current = observed.get(model_name, {"model_name": model_name, "best_score": 0.0, "sources": set(), "accepted": False})
            current["best_score"] = max(float(current.get("best_score", 0.0) or 0.0), float(item.get("score", 0.0) or 0.0))
            current["sources"].add(str(item.get("source", "")))
            current["accepted"] = bool(current.get("accepted")) or bool(item.get("accepted_by_keeper", False))
            observed[model_name] = current
        normalized_observed = [
            {**value, "sources": sorted(source for source in value.get("sources", set()) if source)}
            for value in observed.values()
        ]
        proposed = []
        for hypothesis in executable_hypotheses:
            proposed.append(
                {
                    "model_name": hypothesis.get("model_name", ""),
                    "source": hypothesis.get("source", ""),
                    "tool_name": hypothesis.get("tool_name", ""),
                    "feature_strategy": hypothesis.get("feature_strategy", ""),
                    "expected_gain": hypothesis.get("expected_gain", 0.0),
                    "risk_level": hypothesis.get("risk_level", ""),
                    "must_train": hypothesis.get("must_train", False),
                    "force_neural": hypothesis.get("force_neural", False),
                }
            )
        return {
            "keeper": {"model_name": keeper.model_name, "score": keeper.score_or_zero(), "source": keeper.source},
            "stage_2_families": sorted(normalized_observed, key=lambda item: float(item.get("best_score", 0.0)), reverse=True),
            "stage_3_proposed_families": proposed,
            "advanced_adapters": adapter_status,
            "disabled_modalities": ["text", "image", "multimodal", "timeseries"],
            "rule": "Stage 3 may train advanced tabular candidates, but only BestModelKeeper can promote/export.",
        }

    def _build_plan(
        self,
        *,
        plan: dict[str, Any],
        context: dict[str, Any],
        adapter_status: dict[str, Any],
        max_candidates: int,
        search_enabled: bool,
        dl_stack_enabled: bool,
        prompt_package: dict[str, Any],
        kb_guidance: dict[str, Any],
        kb_usage: dict[str, Any],
        tool_decisions: list[dict[str, Any]],
        tool_results: list[dict[str, Any]],
        skill_cards: list[dict[str, Any]],
        executable_hypotheses: list[dict[str, Any]],
        model_family_board: dict[str, Any],
    ) -> dict[str, Any]:
        profile = dict(context.get("profile", {}) or {})
        physics_signal = physics_signal_score(profile, context.get("dataframe"))
        return {
            "stage": "stage_3_advanced_lab",
            "trigger": {
                "enabled": True,
                "reason": plan.get("reason", "stage_3_supervisor_escalation"),
                "evidence": plan.get("evidence", {}),
                "best_score": context.get("keeper").score_or_zero() if context.get("keeper") else 0.0,
                "target_score": context.get("target_score", 0.9),
            },
            "actions": [
                {"action": "physics_math_retry", "selected": bool(physics_signal.get("selected")), "reason": physics_signal.get("reason", "")},
                {"action": "forced_neural", "selected": True, "reason": "protected Stage 3 neural fallback"},
                {"action": "ensemble", "selected": True, "reason": "compare compatible Stage 2 and Stage 3 candidates"},
                {"action": "search", "selected": True, "reason": "supervisor-gated and env-gated"},
            ],
            "neural_portfolio": {
                "max_candidates": max_candidates,
                "dl_stack_enabled": dl_stack_enabled,
                "guaranteed": ["VixanaTabularNNClassifier", "VixanaTabularNNRegressor"],
                "optional_adapters": adapter_status,
                "anti_patterns": ["Do not use image CNN architectures for tabular data."],
            },
            "prompt_package": {
                "prompt_names": sorted(prompt_package.get("prompts", {}).keys()),
                "versions": prompt_package.get("versions", {}),
            },
            "kb": {
                "moment": kb_guidance.get("moment", "stage_3_advanced_lab"),
                "matched_count": kb_usage.get("matched_count", 0),
                "matched_card_ids": kb_usage.get("matched_card_ids", []),
                "recommended_next_actions": kb_usage.get("recommended_next_actions", []),
                "missing_dependencies": kb_usage.get("missing_dependencies", []),
                "risk_warnings": kb_usage.get("risk_warnings", []),
            },
            "skills": {
                "count": len(skill_cards),
                "names": [str(item.get("name", "")) for item in skill_cards],
            },
            "tools": {
                "selected": [item for item in tool_decisions if item.get("use")],
                "skipped_count": len([item for item in tool_decisions if not item.get("use")]),
                "result_count": len(tool_results),
            },
            "executable_hypotheses": executable_hypotheses,
            "model_family_board": model_family_board,
            "input_plan": plan,
        }

    def _run_stage3_hypothesis_retries(
        self,
        *,
        context: dict[str, Any],
        base_executor_context: dict[str, Any],
        executable_hypotheses: list[dict[str, Any]],
        max_candidates: int,
        recovery_actions: list[dict[str, Any]],
    ) -> dict[str, Any]:
        trainable = [
            item
            for item in executable_hypotheses
            if not item.get("force_neural")
            and item.get("action") != "add_physics_features"
            and item.get("model_name")
            and str(item.get("source", "")) not in {"search_retry"}
        ]
        trainable = trainable[: max(0, max_candidates - 2)]
        if not trainable:
            recovery_actions.append(
                {
                    "action": "stage_3_tool_kb_hypotheses",
                    "status": "skipped",
                    "reason": "no_non_neural_non_physics_stage_3_hypotheses",
                    "hypothesis_count": len(executable_hypotheses),
                }
            )
            return {}
        result = self.executor.execute_plan(
            {
                "selected_branches": ["tabular"],
                "steps": [],
                "executable_hypotheses": trainable,
            },
            {
                **self._stage3_executor_context(base_executor_context),
                "min_model_families": 1,
                "skill_candidates": [],
            },
        )
        trained = len(result.get("trained_models", []))
        recovery_actions.append(
            {
                "action": "stage_3_tool_kb_hypotheses",
                "status": "trained" if trained else "skipped",
                "reason": "stage_3_tool_kb_guided_retry",
                "hypothesis_count": len(trainable),
                "trained_count": trained,
                "model_names": [item.get("model_name", "") for item in result.get("trained_models", [])],
            }
        )
        self._trace(
            dict(context.get("callbacks", {}) or {}),
            str(context.get("run_id", "")),
            Path(context.get("run_dir", ".")),
            "stage_3_tool_kb_hypotheses_trained",
            hypothesis_count=len(trainable),
            trained_count=trained,
        )
        return result

    def _run_stronger_hpo_retries(
        self,
        *,
        context: dict[str, Any],
        base_executor_context: dict[str, Any],
        stage2_results: list[dict[str, Any]],
        max_candidates: int,
        recovery_actions: list[dict[str, Any]],
    ) -> dict[str, Any]:
        ranked: list[dict[str, Any]] = []
        seen: set[str] = set()
        for item in sorted(
            [dict(result) for result in stage2_results if result.get("model_name") and result.get("score") is not None],
            key=lambda result: float(result.get("score", 0.0) or 0.0),
            reverse=True,
        ):
            model_name = str(item.get("model_name", ""))
            if model_name.startswith("VixanaTabularNN") or model_name.startswith("VixanaWeightedEnsemble"):
                continue
            if model_name in seen:
                continue
            seen.add(model_name)
            ranked.append(item)
            if len(ranked) >= max(1, min(2, max_candidates)):
                break

        if not ranked:
            recovery_actions.append(
                {
                    "action": "stronger_hpo",
                    "status": "skipped",
                    "reason": "no_stage_2_classical_family_available",
                    "trained_count": 0,
                }
            )
            return {}

        base_trials = int(base_executor_context.get("hpo_trials", 8) or 8)
        base_timeout = int(base_executor_context.get("hpo_timeout_seconds", 120) or 120)
        retry_trials = max(base_trials + 8, self._env_int("VIXANA_STAGE3_HPO_TRIALS", 24))
        retry_timeout = max(base_timeout, self._env_int("VIXANA_STAGE3_HPO_TIMEOUT_SECONDS", 300))
        retry_trials = min(60, max(12, retry_trials))
        retry_timeout = min(900, max(120, retry_timeout))

        hypotheses = [
            {
                "id": f"stage3_stronger_hpo_{index}_{item['model_name']}",
                "source": "stage_3_stronger_hpo",
                "tool_name": "Stage3AdvancedHPO",
                "model_name": item["model_name"],
                "model_family": item["model_name"],
                "feature_strategy": "best_stage2_family_deeper_hpo",
                "transform_recipe": {"reuse_stage_2_features": True, "deeper_hpo": True},
                "hpo_space": {},
                "validation_strategy": "holdout",
                "priority": 0.9 - (index * 0.03),
                "risk_level": "careful",
                "expected_gain": 0.02,
                "must_train": True,
                "force_neural": False,
                "protected_candidate": False,
                "reason": f"Stage 3 retry: {item['model_name']} was one of the strongest Stage 2 families at {float(item.get('score', 0.0) or 0.0):.4f}.",
            }
            for index, item in enumerate(ranked, start=1)
        ]

        self._trace(
            dict(context.get("callbacks", {}) or {}),
            str(context.get("run_id", "")),
            Path(context.get("run_dir", ".")),
            "stage_3_stronger_hpo_started",
            model_names=[item["model_name"] for item in ranked],
            hpo_trials=retry_trials,
            hpo_timeout_seconds=retry_timeout,
        )
        result = self.executor.execute_plan(
            {
                "selected_branches": ["tabular"],
                "steps": [],
                "executable_hypotheses": hypotheses,
            },
            {
                **self._stage3_executor_context(base_executor_context),
                "hpo_trials": retry_trials,
                "hpo_timeout_seconds": retry_timeout,
                "min_model_families": 1,
                "skill_candidates": [],
            },
        )
        trained = len(result.get("trained_models", []))
        promoted = len([item for item in result.get("trained_models", []) if item.get("accepted_by_keeper")])
        hpo_history = [
            dict(item.get("hpo_evidence", {}))
            for item in result.get("trained_models", [])
            if isinstance(item.get("hpo_evidence"), dict) and item.get("hpo_evidence")
        ]
        recovery_actions.append(
            {
                "action": "stronger_hpo",
                "status": "trained" if trained else "skipped",
                "reason": "deeper_retry_for_best_stage_2_families",
                "trained_count": trained,
                "promoted_count": promoted,
                "model_names": [item.get("model_name", "") for item in result.get("trained_models", [])],
                "hpo_trials": retry_trials,
                "hpo_timeout_seconds": retry_timeout,
                "hpo_history": hpo_history,
                "hpo_status": hpo_history[-1] if hpo_history else {},
            }
        )
        self._trace(
            dict(context.get("callbacks", {}) or {}),
            str(context.get("run_id", "")),
            Path(context.get("run_dir", ".")),
            "stage_3_stronger_hpo_completed",
            trained_count=trained,
            promoted_count=promoted,
            best_score=result.get("best_score", 0.0),
            hpo_history=hpo_history,
            hpo_status=hpo_history[-1] if hpo_history else {},
        )
        return result

    def _run_physics_retry(
        self,
        *,
        context: dict[str, Any],
        base_executor_context: dict[str, Any],
        stage2_payload: dict[str, Any],
        recovery_actions: list[dict[str, Any]],
    ) -> dict[str, Any]:
        profile = dict(context.get("profile", {}) or {})
        signal = physics_signal_score(profile, context.get("dataframe"))
        if stage2_payload.get("physics_applied"):
            action = {
                "action": "physics_math",
                "status": "already_applied",
                "reason": "Stage 2 already applied physics/math features.",
                "features_added": stage2_payload.get("physics_features", []),
                "feature_count": len(stage2_payload.get("physics_features", []) or []),
            }
            recovery_actions.append(action)
            return {}
        if not signal.get("selected"):
            recovery_actions.append(
                {
                    "action": "physics_math",
                    "status": "skipped",
                    "reason": signal.get("reason", "weak physics signal"),
                    "signal": signal,
                    "features_added": [],
                    "feature_count": 0,
                }
            )
            return {}
        self._trace(
            dict(context.get("callbacks", {}) or {}),
            str(context.get("run_id", "")),
            Path(context.get("run_dir", ".")),
            "physics_math_tool_forced_by_domain",
            feature_count=0,
            features=[],
            stage="stage_3_advanced_lab",
            signal=signal,
        )
        result = self.executor.execute_plan(
            {
                "selected_branches": ["physics_math", "tabular"],
                "steps": [
                    {"branch": "physics_math", "action": "add_physics_features", "step_id": "stage_3_physics_features"},
                    {"branch": "tabular", "action": "train_family", "model_name": self._default_model(profile), "step_id": "stage_3_physics_candidate", "source": "stage_3_physics_math"},
                ],
            },
            self._stage3_executor_context(base_executor_context),
        )
        physics_candidates = [item for item in result.get("candidate_results", []) if item.get("source") in {"physics_math", "stage_3_physics_math"}]
        candidate = physics_candidates[-1] if physics_candidates else {}
        features_added = result.get("branch_artifacts", {}).get("physics_math", {}).get("new_feature_names", [])
        if features_added:
            self._trace(
                dict(context.get("callbacks", {}) or {}),
                str(context.get("run_id", "")),
                Path(context.get("run_dir", ".")),
                "physics_math_tool_forced_by_domain",
                feature_count=len(features_added),
                features=features_added[:20],
                stage="stage_3_advanced_lab",
                signal=signal,
            )
        recovery_actions.append(
            {
                "action": "physics_math",
                "status": "trained" if candidate else "skipped",
                "reason": "stage_3_physics_math_retry" if candidate else "physics_features_not_materialized",
                "model_name": candidate.get("model_name", ""),
                "score": candidate.get("score", 0.0),
                "accepted_by_keeper": bool(candidate.get("accepted_by_keeper", False)),
                "features_added": features_added,
                "feature_count": len(features_added or []),
            }
        )
        return result

    def _run_forced_neural(
        self,
        *,
        context: dict[str, Any],
        base_executor_context: dict[str, Any],
        recovery_actions: list[dict[str, Any]],
    ) -> dict[str, Any]:
        profile = dict(context.get("profile", {}) or {})
        model_name = "VixanaTabularNNClassifier" if profile.get("task_type") == "classification" else "VixanaTabularNNRegressor"
        self._trace(
            dict(context.get("callbacks", {}) or {}),
            str(context.get("run_id", "")),
            Path(context.get("run_dir", ".")),
            "forced_neural_created",
            model_name=model_name,
            force_neural=True,
            protected_candidate=True,
            must_train=True,
            source="plateau_stuck_override",
            stage="stage_3_advanced_lab",
        )
        result = self.executor.execute_plan(
            {
                "selected_branches": ["tabular"],
                "steps": [
                    {
                        "branch": "tabular",
                        "action": "force_neural_fallback",
                        "model_name": model_name,
                        "model_family": model_name,
                        "force_neural": True,
                        "protected": True,
                        "protected_candidate": True,
                        "must_train": True,
                        "source": "plateau_stuck_override",
                        "step_id": "stage_3_forced_neural",
                    }
                ],
            },
            self._stage3_executor_context(base_executor_context),
        )
        forced = next((item for item in result.get("candidate_results", []) if item.get("model_name") == model_name), {})
        action = {
            "action": "forced_neural",
            "status": "trained" if forced else "failed",
            "model_name": model_name,
            "source": "plateau_stuck_override",
            "reason": "stage_3_protected_neural_fallback",
        }
        if forced:
            action.update(
                {
                    "score": float(forced.get("score", 0.0)),
                    "accepted_by_keeper": bool(forced.get("accepted_by_keeper", False)),
                }
            )
            if not forced.get("accepted_by_keeper", False):
                action["reason"] = "trained_but_not_promoted_because_score_was_lower"
        recovery_actions.append(action)
        return result

    def _run_ensemble(
        self,
        *,
        callbacks: dict[str, Any],
        run_id: str,
        run_dir: Path,
        keeper: BestModelKeeper,
        ensemble_pool: list[dict[str, Any]],
        recovery_actions: list[dict[str, Any]],
        enabled: bool,
    ) -> dict[str, Any] | None:
        if not hasattr(self.executor, "_try_promote_ensemble"):
            recovery_actions.append(
                {
                    "action": "ensemble",
                    "status": "skipped",
                    "candidate_count": len(ensemble_pool),
                    "reason": "executor_does_not_expose_ensemble_primitive",
                }
            )
            return None
        record = self.executor._try_promote_ensemble(  # Stage 3 is the owner; BranchExecutor owns the tested ensemble primitive.
            callbacks=callbacks,
            run_id=run_id,
            run_dir=run_dir,
            keeper=keeper,
            ensemble_pool=ensemble_pool,
            enabled=enabled,
        )
        if record is not None:
            recovery_actions.append(
                {
                    "action": "ensemble",
                    "status": "promoted" if record["accepted_by_keeper"] else "trained_not_promoted",
                    "candidate_count": record["candidate_count"],
                    "score": record["score"],
                    "accepted_by_keeper": record["accepted_by_keeper"],
                    "reason": record["reason"],
                }
            )
            return record
        recovery_actions.append(
            {
                "action": "ensemble",
                "status": "skipped",
                "candidate_count": len(ensemble_pool),
                "reason": "not_enough_compatible_models_or_disabled",
            }
        )
        return None

    def _run_supervisor_gated_search(
        self,
        *,
        context: dict[str, Any],
        base_executor_context: dict[str, Any],
        stage2_results: list[dict[str, Any]],
        search_enabled: bool,
        recovery_actions: list[dict[str, Any]],
    ) -> tuple[dict[str, Any], dict[str, Any], dict[str, Any], dict[str, Any]]:
        keeper: BestModelKeeper = context["keeper"]
        decision = self.supervisor.decide(
            {
                "stage": "stage_3_advanced_lab",
                "target_score": context.get("target_score", 0.9),
                "best_score": keeper.score_or_zero(),
                "candidate_results": stage2_results,
                "trained_count": len(stage2_results),
                "stage_1_loop_count": context.get("stage_1_loop_count", 0),
                "stage_2_loop_count": context.get("stage_2_loop_count", 0),
                "advanced_recovery_ran": True,
                "search_enabled": search_enabled,
            }
        )
        search_fn: Callable[..., tuple[dict[str, Any], dict[str, Any], dict[str, Any]]] | None = context.get("search_fn")
        if not search_enabled:
            status = {"enabled": False, "status": "disabled", "reason": "VIXANA_STAGE3_SEARCH_ENABLED is false"}
            recovery_actions.append({"action": "research", "status": "disabled", "reason": status["reason"]})
            self._trace(dict(context.get("callbacks", {}) or {}), str(context.get("run_id", "")), Path(context.get("run_dir", ".")), "research_disabled", reason=status["reason"], stage="stage_3_advanced_lab")
            return status, {}, {}, {}
        if decision.get("decision") != "run_search" and decision.get("next_action") != "run_search":
            status = {"enabled": True, "status": "skipped", "reason": "supervisor_did_not_request_search", "supervisor_decision": decision}
            recovery_actions.append({"action": "research", "status": "skipped", "reason": status["reason"]})
            return status, {}, {}, {}
        if search_fn is None:
            status = {"enabled": True, "status": "unavailable", "reason": "search_fn_not_provided"}
            recovery_actions.append({"action": "research", "status": "unavailable", "reason": status["reason"]})
            return status, {}, {}, {}
        status, query_plan, synthesis = search_fn()
        retry_limit = 4 if str(context.get("executor_profile", "safe")) in {"aggressive", "debug"} else 2
        search_hypotheses = HypothesisFactory().from_search(synthesis, profile=dict(context.get("profile", {}) or {}), limit=retry_limit)
        hypotheses_payload = {
            "hypothesis_count": len(search_hypotheses),
            "hypotheses": [hypothesis.to_dict() for hypothesis in search_hypotheses],
            "retry_limit": retry_limit,
            "stage": "stage_3_advanced_lab",
        }
        self._safe_json(Path(context.get("run_dir", ".")) / "search_executable_hypotheses.json", hypotheses_payload)
        self._trace(
            dict(context.get("callbacks", {}) or {}),
            str(context.get("run_id", "")),
            Path(context.get("run_dir", ".")),
            "research_completed",
            hypothesis_count=len(search_hypotheses),
            stage="stage_3_advanced_lab",
        )
        if not search_hypotheses:
            recovery_actions.append({"action": "research", "status": status.get("status", "completed"), "reason": status.get("reason", ""), "lead_count": status.get("lead_count", 0)})
            return status, query_plan, synthesis, {}
        retry_result = self.executor.execute_plan(
            {
                "selected_branches": ["tabular"],
                "steps": [],
                "executable_hypotheses": [hypothesis.to_dict() for hypothesis in search_hypotheses],
            },
            {
                **self._stage3_executor_context(base_executor_context),
                "min_model_families": 1,
                "skill_candidates": [],
            },
        )
        recovery_actions.append(
            {
                "action": "research",
                "status": status.get("status", "completed"),
                "reason": status.get("reason", ""),
                "lead_count": status.get("lead_count", 0),
                "trained_count": len(retry_result.get("trained_models", [])),
            }
        )
        self._trace(
            dict(context.get("callbacks", {}) or {}),
            str(context.get("run_id", "")),
            Path(context.get("run_dir", ".")),
            "search_retry_hypotheses_trained",
            hypothesis_count=len(search_hypotheses),
            trained_count=len(retry_result.get("trained_models", [])),
            stage="stage_3_advanced_lab",
        )
        return status, query_plan, synthesis, retry_result

    def _stage3_executor_context(self, base_context: dict[str, Any]) -> dict[str, Any]:
        return {
            **base_context,
            "allow_stage_3_advanced": True,
            "disable_advanced_recovery": True,
            "enable_ensemble_promotion": False,
            "min_model_families": 1,
            "stage": "stage_3_advanced_lab",
        }

    def _merge_executor_result(
        self,
        result: dict[str, Any],
        candidate_results: list[dict[str, Any]],
        trained_models: list[dict[str, Any]],
        validation_metrics: list[dict[str, Any]],
        skipped_branches: list[dict[str, Any]],
        branch_artifacts: dict[str, Any],
        tool_decisions: list[dict[str, Any]],
    ) -> None:
        if not result:
            return
        candidate_results.extend(result.get("candidate_results", []))
        trained_models.extend(result.get("trained_models", []))
        validation_metrics.extend(result.get("validation_metrics", []))
        skipped_branches.extend(result.get("skipped_branches", []))
        branch_artifacts.update(result.get("branch_artifacts", {}) or {})
        tool_decisions.extend(result.get("tool_decisions", []))

    def _default_model(self, profile: dict[str, Any]) -> str:
        return "HistGradientBoosting" if profile.get("task_type") == "classification" else "HistGradientBoostingRegressor"

    def _trace(self, callbacks: dict[str, Any], run_id: str, run_dir: Path, event: str, **payload: Any) -> None:
        trace = callbacks.get("append_trace_event")
        if trace is not None:
            trace(run_id, run_dir, event, **payload)

    def _safe_json(self, path: Path, payload: dict[str, Any]) -> None:
        path.write_text(json.dumps(payload, indent=2, default=self._json_default), encoding="utf-8")

    def _json_default(self, value: Any) -> Any:
        if hasattr(value, "item"):
            return value.item()
        if isinstance(value, Path):
            return str(value)
        return str(value)

    def _env_bool(self, name: str, default: bool = False) -> bool:
        value = os.getenv(name)
        if value is None:
            return default
        return value.strip().lower() in {"1", "true", "yes", "on"}

    def _env_int(self, name: str, default: int) -> int:
        try:
            return int(os.getenv(name, str(default)))
        except (TypeError, ValueError):
            return default
