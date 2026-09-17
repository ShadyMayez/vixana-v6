from __future__ import annotations

from typing import Any

from pydantic import BaseModel, Field

from .clue_hunter_agent import ClueHunterAgent
from .custom_model_architect_agent import CustomModelArchitectAgent
from .encoding_strategist_agent import EncodingStrategistAgent
from .knowledge_registry import KnowledgeRegistry, pydantic_dump, pydantic_validate
from .metric_strategist_agent import MetricStrategistAgent
from .representation_engineer_agent import RepresentationEngineerAgent
from .stuck_sign_escape import StuckSignEscape
from .swarm_escalation_agent import SwarmEscalationAgent


class EscapeStrategy(BaseModel):
    name: str
    action_type: str
    steps: list[str] = Field(default_factory=list)
    expected_effect: str
    risk: str
    skill_name: str = ""
    handoff_to: str = ""


class EscapeHypothesis(BaseModel):
    name: str
    preprocessing: list[str] = Field(default_factory=list)
    feature_engineering: list[str] = Field(default_factory=list)
    model: str
    validation: str
    reason: str


class PlateauEscape(BaseModel):
    plateau_level: str
    diagnosis: str
    why_current_loop_is_stuck: list[str] = Field(default_factory=list)
    next_escape_strategy: EscapeStrategy
    forbidden_next_steps: list[str] = Field(default_factory=list)
    new_hypotheses: list[EscapeHypothesis] = Field(default_factory=list)
    should_trigger_search: bool = False
    search_focus: str = ""
    selected_skill: str = ""
    ui_message: str = ""
    active_swarm_stage: str = "normal"
    stage_transition: str = "stay"
    current_clue: dict[str, Any] | None = None
    active_agents: list[str] = Field(default_factory=list)
    continue_search: bool = False
    escalation_reason: str = ""
    clue_map: dict[str, Any] = Field(default_factory=dict)
    stage_transition_history: list[dict[str, Any]] = Field(default_factory=list)
    stage_budgets: dict[str, Any] = Field(default_factory=dict)
    stage_exhausted_flags: dict[str, Any] = Field(default_factory=dict)


class PlateauAwareness:
    """Tracks attempt history, owns stage transitions, and triggers clue-aware escalation."""

    def __init__(self, knowledge_registry: KnowledgeRegistry) -> None:
        self.knowledge_registry = knowledge_registry
        self.registry = self.knowledge_registry.plateau_strategies()
        self.attempts: list[dict[str, Any]] = []
        self.events: list[dict[str, Any]] = []
        self.stuck_sign = StuckSignEscape()
        self.clue_hunter = ClueHunterAgent()
        self.representation_engineer = RepresentationEngineerAgent()
        self.encoding_strategist = EncodingStrategistAgent()
        self.metric_strategist = MetricStrategistAgent()
        self.custom_architect = CustomModelArchitectAgent()
        self.swarm_controller = SwarmEscalationAgent()

    def record_attempt(
        self,
        model: str,
        preprocessor: str,
        score: float,
        validation_strategy: str,
        task_type: str,
        sherlock_deduction: dict[str, Any] | None = None,
        target_score: float | None = None,
        baseline_score: float = 0.0,
        state: dict[str, Any] | None = None,
        availability_report: dict[str, Any] | None = None,
        clue_summary: dict[str, Any] | None = None,
        user_benchmark: float | None = None,
        current_best_hypothesis: dict[str, Any] | None = None,
    ) -> dict[str, Any] | None:
        attempt = {
            "model": model,
            "preprocessor": preprocessor,
            "score": float(score),
            "validation_strategy": validation_strategy,
            "family": self._model_family(model),
            "serious_attempt": True,
        }
        self.attempts.append(attempt)
        escape = self._evaluate(
            task_type,
            sherlock_deduction or {},
            target_score or 1.0,
            baseline_score,
            state or {},
            availability_report or {},
            clue_summary or {},
            user_benchmark,
            current_best_hypothesis or {},
        )
        if escape is not None:
            self.events.append(escape)
        return escape

    def _evaluate(
        self,
        task_type: str,
        sherlock_deduction: dict[str, Any],
        target_score: float,
        baseline_score: float,
        state: dict[str, Any],
        availability_report: dict[str, Any],
        clue_summary: dict[str, Any],
        user_benchmark: float | None,
        current_best_hypothesis: dict[str, Any],
    ) -> dict[str, Any] | None:
        if len(self.attempts) < 3:
            return None
        scores = [attempt["score"] for attempt in self.attempts]
        best_score = max(scores)
        recent = scores[-3:]
        previous_window = scores[:-3] or [scores[0]]
        improvement = max(recent) - max(previous_window)
        same_family = len({attempt["family"] for attempt in self.attempts[-3:]}) == 1
        severity = self.stuck_sign.assess(
            target_score=target_score,
            best_score=best_score,
            baseline_score=baseline_score,
            same_family_plateau=same_family and improvement < 0.005,
        )
        controller = self.swarm_controller.decide(
            attempts=self.attempts,
            clue_summary=clue_summary,
            target_score=target_score,
            best_score=best_score,
            user_benchmark=user_benchmark,
            plateau_level=severity["plateau_level"],
            availability_report=availability_report,
            state=state,
        )

        if severity["plateau_level"] == "near_target" and controller["stage_transition"] == "stay" and not controller["continue_search"]:
            return None

        clue_analysis = self.clue_hunter.analyze(
            clue_events=state.get("clue_ledger", []),
            recent_attempts=self.attempts[-5:],
            score_timeline=scores,
            current_best_hypothesis=current_best_hypothesis,
        )
        representation_plan = self.representation_engineer.plan(
            sherlock_deduction,
            clue_summary,
            state.get("profile") or {},
            clue_analysis.get("dead_directions", []),
        )
        encoding_plan = self.encoding_strategist.plan(
            list((state.get("profile") or {}).get("high_cardinality_cols", [])),
            clue_summary.get("current_clue"),
            task_type,
            list(availability_report.get("available_models", [])),
            swarm_stage=controller["active_swarm_stage"],
        )
        metric_plan = self.metric_strategist.plan(
            task_type,
            current_best_hypothesis.get("model", self.attempts[-1]["model"]),
            best_score,
            target_score,
            user_benchmark,
        )

        selected_skill = self._select_skill(controller["active_swarm_stage"])
        hypotheses = self._stage_hypotheses(
            selected_skill=selected_skill,
            stage=controller["active_swarm_stage"],
            task_type=task_type,
            sherlock_deduction=sherlock_deduction,
            representation_plan=representation_plan,
            encoding_plan=encoding_plan,
            clue_analysis=clue_analysis,
            metric_plan=metric_plan,
            clue_map=controller["clue_map"],
            trust_gate=state.get("run_trust_status", {}),
            dataset_profile=state.get("profile") or {},
        )
        ui_message = self._ui_message(controller["active_swarm_stage"], severity, controller["escalation_reason"], best_score, target_score)
        diagnosis_parts = []
        if improvement < 0.005:
            diagnosis_parts.append("recent attempts are not materially improving validation score")
        if same_family:
            diagnosis_parts.append("the loop has been concentrated in a single model family")
        if availability_report.get("top_three_unavailable"):
            diagnosis_parts.append("top-ranked model families are unavailable in the runtime")
        if sherlock_deduction.get("leakage_risks"):
            diagnosis_parts.append("leakage suspects remain unresolved")

        payload = {
            "plateau_level": severity["plateau_level"],
            "diagnosis": severity["diagnosis"],
            "why_current_loop_is_stuck": diagnosis_parts or [severity["reason"]],
            "next_escape_strategy": {
                "name": f"{selected_skill}_{controller['active_swarm_stage']}",
                "action_type": severity["required_action"],
                "steps": [controller["escalation_reason"] or "Continue clue-driven experimentation."],
                "expected_effect": "Increase representation diversity and follow the strongest accuracy clues more deeply.",
                "risk": "A deeper swarm cycle increases runtime and complexity.",
                "skill_name": selected_skill,
                "handoff_to": "custom_neural_architect" if controller["active_swarm_stage"] == "swarm" else "",
            },
            "forbidden_next_steps": [f"repeat {self.attempts[-1]['family']} with only tiny parameter changes"],
            "new_hypotheses": hypotheses,
            "should_trigger_search": bool(severity["should_trigger_search"] or controller["active_swarm_stage"] in {"stuck_sign", "swarm"}),
            "search_focus": "Find stronger task-specific feature engineering and representation strategies.",
            "selected_skill": selected_skill,
            "ui_message": ui_message,
            "attempt_count": len(self.attempts),
            "reason": severity["reason"],
            "required_action": severity["required_action"],
            "active_swarm_stage": controller["active_swarm_stage"],
            "stage_transition": controller["stage_transition"],
            "current_clue": clue_summary.get("current_clue"),
            "active_agents": controller["active_agents"],
            "continue_search": controller["continue_search"],
            "escalation_reason": controller["escalation_reason"],
            "clue_map": controller["clue_map"],
            "stage_transition_history": controller["stage_transition_history"],
            "stage_budgets": controller["stage_budgets"],
            "stage_exhausted_flags": controller["stage_exhausted_flags"],
        }
        return pydantic_dump(pydantic_validate(PlateauEscape, payload))

    def _stage_hypotheses(
        self,
        *,
        selected_skill: str,
        stage: str,
        task_type: str,
        sherlock_deduction: dict[str, Any],
        representation_plan: dict[str, Any],
        encoding_plan: dict[str, Any],
        clue_analysis: dict[str, Any],
        metric_plan: dict[str, Any],
        clue_map: dict[str, Any],
        trust_gate: dict[str, Any],
        dataset_profile: dict[str, Any],
    ) -> list[dict[str, Any]]:
        is_time_series = bool(sherlock_deduction.get("time_series_profile", {}).get("is_time_series"))
        validation = "chronological" if is_time_series else "standard"
        if stage == "custom_model_lab":
            plan = self.custom_architect.plan(
                clue_map,
                representation_plan.get("feature_families_to_try", []),
                encoding_plan.get("encoding_tournament", []),
                metric_plan,
                trust_gate,
                task_type,
                dataset_profile=dataset_profile,
            )
            return [
                {
                    "name": candidate.get("name", "custom_model_lab"),
                    "preprocessing": candidate.get("preprocessing", []),
                    "feature_engineering": clue_map.get("winning_directions", []),
                    "model": candidate.get("model", "MLPClassifier" if task_type == "classification" else "MLPRegressor"),
                    "hpo_space": plan.get("hpo_space", {}),
                    "validation": validation,
                    "reason": plan.get("architecture_reason", "Custom model lab triggered from clue map."),
                }
                for candidate in plan.get("architecture_candidates", [])
            ]

        hypotheses: list[dict[str, Any]] = []
        neural_hypotheses: list[dict[str, Any]] = []
        model_name = "CatBoost" if task_type == "classification" else "CatBoostRegressor"
        fallback_model = "HistGradientBoosting" if task_type == "classification" else "HistGradientBoostingRegressor"
        for family in representation_plan.get("feature_families_to_try", []):
            hypotheses.append(
                {
                    "name": f"{stage}_{family['family']}",
                    "preprocessing": ["drop_id_like", "robust_tabular_baseline"],
                    "feature_engineering": family.get("features", []),
                    "model": model_name,
                    "validation": validation,
                    "reason": family.get("why", "Representation search expansion."),
                }
            )
        for tournament in encoding_plan.get("encoding_tournament", []):
            for strategy in tournament.get("strategies", [])[:3]:
                hypotheses.append(
                    {
                        "name": f"{stage}_{strategy}",
                        "preprocessing": [strategy],
                        "feature_engineering": clue_map.get("winning_directions", []),
                        "model": fallback_model,
                        "validation": validation,
                        "reason": f"EncodingStrategistAgent wants to test {strategy} for {tournament['column_group']}.",
                    }
                )
        for experiment in clue_analysis.get("recommended_next_experiments", [])[:3]:
            hypotheses.append(
                {
                    "name": experiment.get("name", f"{stage}_clue_follow_up"),
                    "preprocessing": experiment.get("preprocessing", ["drop_id_like"]),
                    "feature_engineering": experiment.get("feature_engineering", clue_map.get("winning_directions", [])),
                    "model": experiment.get("model", fallback_model),
                    "validation": validation,
                    "reason": experiment.get("reason", "Follow the strongest current clue."),
                }
            )
        if stage == "swarm":
            hypotheses.append(
                {
                    "name": "swarm_threshold_calibrated_fallback",
                    "preprocessing": ["frequency", "class_weight_balanced"],
                    "feature_engineering": clue_map.get("winning_directions", []),
                    "model": fallback_model,
                    "validation": validation,
                    "reason": metric_plan.get("metric_diagnosis", "Metric strategist requested deeper threshold and class-weight tuning."),
                }
            )
        if stage == "stuck_sign" and self._custom_neural_allowed(trust_gate, sherlock_deduction):
            plan = self.custom_architect.plan(
                clue_map,
                representation_plan.get("feature_families_to_try", []),
                encoding_plan.get("encoding_tournament", []),
                metric_plan,
                trust_gate,
                task_type,
                dataset_profile=dataset_profile,
                current_best_score=max([float(attempt.get("score", 0.0) or 0.0) for attempt in self.attempts] + [0.0]),
            )
            for candidate in plan.get("architecture_candidates", [])[:2]:
                neural_hypotheses.append(
                    {
                        "name": candidate.get("name", "stuck_sign_custom_neural"),
                        "preprocessing": candidate.get("preprocessing", ["frequency_encoding", "missingness_branch"]),
                        "feature_engineering": clue_map.get("winning_directions", []),
                        "model": candidate.get("model", "VixanaTabularNNClassifier" if task_type == "classification" else "VixanaTabularNNRegressor"),
                        "hpo_space": plan.get("hpo_space", {}),
                        "validation": validation,
                        "reason": f"{plan.get('architecture_reason', 'Stuck Sign triggered an immediate custom neural probe.')} This candidate was seeded as soon as the stuck sign fired.",
                    }
                )
        if neural_hypotheses:
            return (neural_hypotheses + hypotheses)[:8]
        return hypotheses[:8]

    def _custom_neural_allowed(
        self,
        trust_gate: dict[str, Any],
        sherlock_deduction: dict[str, Any],
    ) -> bool:
        if trust_gate and trust_gate.get("trusted") is False:
            return False
        if sherlock_deduction.get("leakage_risks"):
            return False
        target_guard = sherlock_deduction.get("target_guard", {}) or {}
        if target_guard.get("target_status") == "suspicious":
            return False
        return True

    def _select_skill(self, stage: str) -> str:
        if stage == "custom_model_lab":
            return "custom_neural_architect"
        if stage in {"stuck_sign", "swarm"}:
            return "vixana-clue-swarm-escalation"
        return "stuck_sign_escape"

    def _ui_message(
        self,
        stage: str,
        severity: dict[str, Any],
        escalation_reason: str,
        best_score: float,
        target_score: float,
    ) -> str:
        gap = target_score - best_score
        if stage == "custom_model_lab":
            return (
                f"Custom Model Lab active. Best score {best_score:.4f} is still {gap:.4f} below target, "
                "so Vixana is building clue-conditioned neural candidates."
            )
        if stage == "swarm":
            return (
                f"Swarm escalation active. Best score {best_score:.4f} remains below target by {gap:.4f}. "
                f"{escalation_reason or 'Vixana is expanding the agent team to follow the strongest clue.'}"
            )
        if stage == "stuck_sign":
            return (
                f"Stuck Sign active. Best score {best_score:.4f} remains below target by {gap:.4f}. "
                "Vixana is deepening the strongest representation and encoding clues."
            )
        return f"Run remains below target by {gap:.4f}; continue clue-aware search."

    def _model_family(self, model_name: str) -> str:
        lowered = model_name.lower()
        if any(token in lowered for token in ["xgboost", "lightgbm", "catboost", "gradientboost", "histgradient"]):
            return "boosting"
        if "forest" in lowered or "extra" in lowered or "bagging" in lowered:
            return "tree_ensemble"
        if "neural" in lowered or "tabularnn" in lowered or "mlp" in lowered:
            return "neural"
        if any(token in lowered for token in ["svc", "svr", "linear", "ridge", "elastic", "logistic"]):
            return "linear_or_margin"
        return "other"
