from __future__ import annotations

import json
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Mapping


HYBRID_V3_CHECKPOINTS = {
    "before_modeling",
    "after_first_cycle",
    "after_hpo_cycle",
    "plateau_checkpoint",
    "stage3_unlock_checkpoint",
    "pre_export_checkpoint",
}


@dataclass(frozen=True)
class HybridV3TrafficDecision:
    checkpoint: str
    decision: str
    allowed: bool
    reason: str
    evidence: dict[str, Any] = field(default_factory=dict)
    required_evidence: list[str] = field(default_factory=list)
    keeper_authority: str = "BestModelKeeper only"
    created_at: str = field(default_factory=lambda: datetime.now(timezone.utc).isoformat())

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


class HybridV3TrafficGates:
    def decide(self, checkpoint: str, evidence: Mapping[str, Any]) -> HybridV3TrafficDecision:
        if checkpoint not in HYBRID_V3_CHECKPOINTS:
            return self._decision(checkpoint, "request_more_evidence", False, "Unknown Hybrid V3 traffic checkpoint.", evidence, ["known_checkpoint"])
        best_score = float(evidence.get("best_score", 0.0) or 0.0)
        target_score = float(evidence.get("target_score", 0.9) or 0.9)
        candidate_count = int(evidence.get("candidate_count", 0) or 0)
        keeper_has_model = bool(evidence.get("keeper_has_model", False))
        plateau = bool(evidence.get("plateau_evidence", False))
        budget_remaining = float(evidence.get("budget_remaining", 0.0) or 0.0)

        if checkpoint == "pre_export_checkpoint":
            if keeper_has_model:
                return self._decision(checkpoint, "export_keeper", True, "Keeper has model; export from BestModelKeeper only.", evidence)
            return self._decision(checkpoint, "stop_no_safe_candidates", False, "Export blocked until keeper has a model.", evidence, ["keeper_has_model"])
        if best_score >= target_score and keeper_has_model:
            return self._decision(checkpoint, "stop_target_met", True, "Target met; stop loops and export keeper.", evidence)
        if budget_remaining <= 0:
            return self._decision(checkpoint, "stop_budget_exhausted", False, "Budget exhausted.", evidence)
        if checkpoint == "stage3_unlock_checkpoint":
            missing = []
            if candidate_count < 3:
                missing.append("candidate_count>=3")
            if best_score >= target_score:
                missing.append("below_target")
            if not plateau:
                missing.append("plateau_evidence")
            if not bool(evidence.get("prepared_data_contract_exists", False)):
                missing.append("prepared_data_contract_exists")
            if not keeper_has_model:
                missing.append("keeper_has_model")
            if missing:
                return self._decision(checkpoint, "request_stage3_gate", False, "Stage 3 remains locked; evidence incomplete.", evidence, missing)
            return self._decision(checkpoint, "request_stage3_gate", True, "Plateau evidence can request Stage 3 gate.", evidence)
        if plateau and candidate_count >= 3:
            return self._decision(checkpoint, "request_stage3_gate", True, "V1 is plateaued below target.", evidence)
        return self._decision(checkpoint, "continue_v1", True, "Continue bounded V1 accuracy path.", evidence)

    def append_decision(self, run_dir: Path, decision: HybridV3TrafficDecision) -> Path:
        run_dir.mkdir(parents=True, exist_ok=True)
        path = run_dir / "hybrid_v3_traffic_decisions.jsonl"
        with path.open("a", encoding="utf-8") as handle:
            handle.write(json.dumps(decision.to_dict(), sort_keys=True, default=str))
            handle.write("\n")
        return path

    def _decision(
        self,
        checkpoint: str,
        decision: str,
        allowed: bool,
        reason: str,
        evidence: Mapping[str, Any],
        required_evidence: list[str] | None = None,
    ) -> HybridV3TrafficDecision:
        return HybridV3TrafficDecision(
            checkpoint=checkpoint,
            decision=decision,
            allowed=allowed,
            reason=reason,
            evidence=dict(evidence),
            required_evidence=required_evidence or [],
        )

