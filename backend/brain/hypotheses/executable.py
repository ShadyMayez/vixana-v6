from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any


def _clean_id(value: str) -> str:
    cleaned = "".join(ch.lower() if ch.isalnum() else "_" for ch in value.strip())
    return "_".join(part for part in cleaned.split("_") if part) or "hypothesis"


@dataclass
class ExecutableHypothesis:
    """A bounded Stage A idea that Stage B can compile into a trainable step."""

    id: str
    source: str
    tool_name: str
    model_name: str
    model_family: str
    feature_strategy: str
    transform_recipe: dict[str, Any] = field(default_factory=dict)
    hpo_space: dict[str, Any] = field(default_factory=dict)
    validation_strategy: str = "holdout"
    priority: float = 0.5
    risk_level: str = "safe"
    expected_gain: float = 0.0
    must_train: bool = False
    force_neural: bool = False
    protected_candidate: bool = False
    reason: str = ""
    action: str = "train_family"
    branch: str = "tabular"

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    def to_plan_step(self) -> dict[str, Any]:
        step = {
            "branch": self.branch,
            "action": self.action,
            "model_family": self.model_family,
            "model_name": self.model_name,
            "source": self.source,
            "hpo_space": dict(self.hpo_space),
            "step_id": self.id,
            "executable_hypothesis_id": self.id,
            "tool_name": self.tool_name,
            "feature_strategy": self.feature_strategy,
            "transform_recipe": dict(self.transform_recipe),
            "validation_strategy": self.validation_strategy,
            "priority": self.priority,
            "risk_level": self.risk_level,
            "expected_gain": self.expected_gain,
            "reason": self.reason,
            "must_train": self.must_train,
        }
        if self.force_neural:
            step.update(
                {
                    "force_neural": True,
                    "protected": True,
                    "protected_candidate": True,
                    "must_train": True,
                }
            )
        if self.protected_candidate:
            step["protected_candidate"] = True
        return step

    @classmethod
    def from_dict(cls, payload: dict[str, Any]) -> "ExecutableHypothesis":
        model_name = str(payload.get("model_name") or payload.get("model") or payload.get("model_family") or "")
        return cls(
            id=str(payload.get("id") or payload.get("step_id") or _clean_id(model_name or "hypothesis")),
            source=str(payload.get("source") or "unknown"),
            tool_name=str(payload.get("tool_name") or payload.get("tool") or "UnknownTool"),
            model_name=model_name,
            model_family=str(payload.get("model_family") or model_name),
            feature_strategy=str(payload.get("feature_strategy") or payload.get("preprocessor") or "auto_pipeline"),
            transform_recipe=dict(payload.get("transform_recipe", {}) or {}),
            hpo_space=dict(payload.get("hpo_space", {}) or payload.get("hyperparams", {}) or {}),
            validation_strategy=str(payload.get("validation_strategy") or "holdout"),
            priority=float(payload.get("priority", 0.5) or 0.5),
            risk_level=str(payload.get("risk_level") or "safe"),
            expected_gain=float(payload.get("expected_gain", 0.0) or 0.0),
            must_train=bool(payload.get("must_train", False)),
            force_neural=bool(payload.get("force_neural", False)),
            protected_candidate=bool(payload.get("protected_candidate", payload.get("protected", False))),
            reason=str(payload.get("reason") or ""),
            action=str(payload.get("action") or "train_family"),
            branch=str(payload.get("branch") or "tabular"),
        )


def executable_hypotheses_to_steps(hypotheses: list[dict[str, Any] | ExecutableHypothesis]) -> list[dict[str, Any]]:
    steps: list[dict[str, Any]] = []
    seen: set[str] = set()
    for item in hypotheses:
        hypothesis = item if isinstance(item, ExecutableHypothesis) else ExecutableHypothesis.from_dict(dict(item))
        if not hypothesis.model_name and hypothesis.action != "add_physics_features":
            continue
        key = f"{hypothesis.action}:{hypothesis.model_name}:{hypothesis.feature_strategy}:{hypothesis.source}"
        if key in seen and not hypothesis.must_train:
            continue
        seen.add(key)
        steps.append(hypothesis.to_plan_step())
    return steps
