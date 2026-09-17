from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any, Literal, Protocol


CostLevel = Literal["cheap", "medium", "expensive"]
RiskLevel = Literal["safe", "careful", "dangerous"]


@dataclass
class ToolDecision:
    tool: str
    use: bool
    confidence: float
    reason: str
    expected_gain: float = 0.0
    cost_level: CostLevel = "cheap"
    risk_level: RiskLevel = "safe"
    requires_external_access: bool = False
    warnings: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        payload = asdict(self)
        payload["decision"] = "selected" if self.use else "skipped"
        return payload


@dataclass
class ToolResult:
    success: bool
    tool: str = ""
    artifacts: dict[str, Any] = field(default_factory=dict)
    new_features: list[str] = field(default_factory=list)
    new_hypotheses: list[dict[str, Any]] = field(default_factory=list)
    score_impact: float | None = None
    warnings: list[str] = field(default_factory=list)
    trace: dict[str, Any] = field(default_factory=dict)


class VixanaTool(Protocol):
    name: str
    description: str
    requires_external_access: bool

    def decide(self, context: dict[str, Any]) -> ToolDecision: ...

    def should_use(self, context: dict[str, Any]) -> ToolDecision: ...

    def run(self, context: dict[str, Any], **kwargs: Any) -> ToolResult: ...
