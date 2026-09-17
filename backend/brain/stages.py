from __future__ import annotations

from typing import Any

from backend.brain.graph.state import BrainV2State


class Stage1DataReasoner:
    def run(self, state: BrainV2State) -> BrainV2State:
        executable_hypotheses = list(state.branch_plan.get("executable_hypotheses", []) or [])
        if not state.hypothesis_board:
            state.hypothesis_board = self._hypothesis_board(executable_hypotheses, state.tool_results)
        state.stage_1_loop_count = max(0, int(state.stage_1_loop_count or 0))
        state.mark_stage(
            "stage_1_data_reasoning",
            "completed",
            stage_a_status="completed",
            tool_count=len(state.tool_decisions),
            tool_result_count=len(state.tool_results),
            hypothesis_count=len(state.hypothesis_board),
            skills_used=state.skills_used,
            kb_cards_count=int(state.kb_usage.get("matched_count", len(state.kb_usage.get("matched_cards", []) or [])) or 0),
        )
        return state

    def artifact(self, state: BrainV2State) -> dict[str, Any]:
        return {
            "stage": "stage_a_data_reasoner",
            "stage_name": "stage_1_data_reasoning",
            "status": state.status.get("stage_1_data_reasoning_status", state.status.get("stage_a_status", "completed")),
            "profile": state.profile,
            "runtime_profile": state.runtime_profile,
            "target_guard": state.target_guard,
            "data_quality": state.data_quality,
            "ranked_branches": state.ranked_branches,
            "branch_plan": state.branch_plan,
            "tool_decisions": state.tool_decisions,
            "tool_results": state.tool_results,
            "hypothesis_board": state.hypothesis_board,
            "skills_used": state.skills_used,
            "kb_usage": state.kb_usage,
            "stage_1_loop_count": state.stage_1_loop_count,
            "artifacts": state.artifacts,
        }

    def _hypothesis_board(self, hypotheses: list[dict[str, Any]], tool_results: list[dict[str, Any]]) -> list[dict[str, Any]]:
        board: list[dict[str, Any]] = []
        for index, hypothesis in enumerate(hypotheses, start=1):
            board.append(
                {
                    "rank": index,
                    "id": hypothesis.get("id") or hypothesis.get("step_id") or f"hypothesis_{index:02d}",
                    "source": hypothesis.get("source", "unknown"),
                    "tool_name": hypothesis.get("tool_name", hypothesis.get("tool", "")),
                    "model_name": hypothesis.get("model_name", hypothesis.get("model_family", "")),
                    "feature_strategy": hypothesis.get("feature_strategy", "default"),
                    "priority": hypothesis.get("priority", 0.5),
                    "must_train": bool(hypothesis.get("must_train", False)),
                    "force_neural": bool(hypothesis.get("force_neural", False)),
                    "protected_candidate": bool(hypothesis.get("protected_candidate", False)),
                    "reason": hypothesis.get("reason", ""),
                }
            )
        if board:
            return board
        for index, result in enumerate(tool_results, start=1):
            for candidate in result.get("new_hypotheses", []) or []:
                board.append(
                    {
                        "rank": len(board) + 1,
                        "id": candidate.get("id", f"tool_result_{index:02d}"),
                        "source": candidate.get("source", result.get("tool", "tool_result")),
                        "tool_name": candidate.get("tool_name", result.get("tool", "")),
                        "model_name": candidate.get("model_name", candidate.get("model_family", "")),
                        "feature_strategy": candidate.get("feature_strategy", "tool_guided"),
                        "priority": candidate.get("priority", 0.5),
                        "must_train": bool(candidate.get("must_train", False)),
                        "force_neural": bool(candidate.get("force_neural", False)),
                        "protected_candidate": bool(candidate.get("protected_candidate", False)),
                        "reason": candidate.get("reason", ""),
                    }
                )
        return board


class Stage2ModelingReasoner:
    def run(self, state: BrainV2State) -> BrainV2State:
        export_from_keeper = bool(state.keeper.get("has_model") and state.keeper.get("model_path"))
        if not state.candidate_queue:
            state.candidate_queue = self._candidate_queue(state.hypothesis_board, state.branch_plan)
        state.stage_2_loop_count = max(0, int(state.stage_2_loop_count or 0))
        state.mark_stage(
            "stage_2_modeling",
            "completed",
            stage_b_status="completed",
            candidate_count=len(state.candidate_results),
            candidate_queue_count=len(state.candidate_queue),
            best_model_name=state.keeper.get("model_name", ""),
            best_score=float(state.keeper.get("score", 0.0) or 0.0),
            export_from_keeper=export_from_keeper,
        )
        return state

    def artifact(self, state: BrainV2State) -> dict[str, Any]:
        return {
            "stage": "stage_b_modeling_reasoner",
            "stage_name": "stage_2_modeling",
            "status": state.status.get("stage_2_modeling_status", state.status.get("stage_b_status", "completed")),
            "candidate_queue": state.candidate_queue,
            "candidate_results": state.candidate_results,
            "keeper": state.keeper,
            "tool_decisions": state.tool_decisions,
            "model_comparison_path": state.artifacts.get("brain_v2_model_comparison_path", ""),
            "tool_decisions_path": state.artifacts.get("brain_v2_tool_decisions_path", ""),
            "export_from_keeper": state.status.get("export_from_keeper", False),
            "stage_2_loop_count": state.stage_2_loop_count,
            "artifacts": state.artifacts,
        }

    def _candidate_queue(self, hypothesis_board: list[dict[str, Any]], branch_plan: dict[str, Any]) -> list[dict[str, Any]]:
        queue: list[dict[str, Any]] = []
        for item in hypothesis_board:
            queue.append(
                {
                    "id": item.get("id", ""),
                    "model_name": item.get("model_name", ""),
                    "source": item.get("source", ""),
                    "tool_name": item.get("tool_name", ""),
                    "priority": item.get("priority", 0.5),
                    "stage": "stage_3_advanced_lab" if item.get("force_neural") or item.get("protected_candidate") else "stage_2_modeling",
                    "locked_until_stage_3": bool(item.get("force_neural") or item.get("protected_candidate")),
                    "reason": item.get("reason", ""),
                }
            )
        if queue:
            return queue
        for index, step in enumerate(branch_plan.get("branch_plan", {}).get("steps", []) or [], start=1):
            queue.append(
                {
                    "id": step.get("step_id", f"branch_step_{index:02d}"),
                    "model_name": step.get("model_name", step.get("model_family", "")),
                    "source": step.get("source", step.get("branch", "branch_plan")),
                    "tool_name": step.get("tool_name", ""),
                    "priority": step.get("priority", 0.5),
                    "stage": "stage_2_modeling",
                    "locked_until_stage_3": False,
                    "reason": step.get("reason", ""),
                }
            )
        return queue


class Stage3AdvancedLab:
    def run(self, state: BrainV2State, context: dict[str, Any] | None = None) -> BrainV2State:
        if context and context.get("execute", False):
            from backend.brain.advanced_lab import AdvancedLabRunner

            result = AdvancedLabRunner(
                executor=context.get("executor"),
                supervisor=context.get("supervisor"),
            ).run(context.get("plan", {}), context)
            state.stage_3_triggered = True
            state.stage_transition_reason = result.get("stage_transition_reason", state.stage_transition_reason)
            state.candidate_results.extend(result.get("candidate_results", []))
            state.status["stage_3_result"] = {key: value for key, value in result.items() if key != "keeper"}
            for artifact_key in (
                "stage_3_plan_path",
                "stage_3_result_path",
                "stage_3_neural_portfolio_path",
                "stage_3_adapter_status_path",
                "stage_3_search_audit_path",
            ):
                if result.get(artifact_key):
                    state.artifacts[artifact_key] = str(result[artifact_key])
        status = "completed" if state.stage_3_triggered else "locked"
        state.mark_stage(
            "stage_3_advanced_lab",
            status,
            stage_3_status=status,
            stage_3_triggered=state.stage_3_triggered,
            stage_transition_reason=state.stage_transition_reason,
            god_supervisor_decision=state.god_supervisor_decision,
            advanced_candidate_count=len([item for item in state.candidate_queue if item.get("stage") == "stage_3_advanced_lab"]),
        )
        return state

    def artifact(self, state: BrainV2State) -> dict[str, Any]:
        return {
            "stage": "stage_3_advanced_lab",
            "status": state.status.get("stage_3_advanced_lab_status", state.status.get("stage_3_status", "locked")),
            "triggered": state.stage_3_triggered,
            "transition_reason": state.stage_transition_reason,
            "god_supervisor_decision": state.god_supervisor_decision,
            "advanced_candidates": [item for item in state.candidate_queue if item.get("stage") == "stage_3_advanced_lab"],
            "recovery_actions": state.status.get("recovery_actions", []),
            "artifacts": state.artifacts,
        }


StageADataReasoner = Stage1DataReasoner
StageBModelingReasoner = Stage2ModelingReasoner
