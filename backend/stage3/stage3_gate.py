from __future__ import annotations

import json
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Mapping


@dataclass(frozen=True)
class Stage3GateDecision:
    gate_approved: bool
    reason: str
    required_evidence: list[str] = field(default_factory=list)
    evidence: dict[str, Any] = field(default_factory=dict)
    promotion_authority: str = "BestModelKeeper only"
    created_at: str = field(default_factory=lambda: datetime.now(timezone.utc).isoformat())

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def evaluate_stage3_gate(evidence: Mapping[str, Any]) -> Stage3GateDecision:
    checks = {
        "minimum_scientific_cycles_completed": int(evidence.get("scientific_cycles_completed", 0) or 0) >= int(evidence.get("minimum_scientific_cycles", 1) or 1),
        "below_target": float(evidence.get("best_score", 0.0) or 0.0) < float(evidence.get("target_score", 0.9) or 0.9),
        "plateau_evidence": bool(evidence.get("plateau_evidence", False)),
        "diverse_candidates_evaluated": int(evidence.get("candidate_count", 0) or 0) >= 3,
        "prepared_data_contract_exists": bool(evidence.get("prepared_data_contract_exists", False)),
        "keeper_state_exists": bool(evidence.get("keeper_state_exists", False)),
        "traffic_controller_approves": bool(evidence.get("traffic_controller_approves", False)),
        "budget_allows_stage3": float(evidence.get("budget_remaining", 0.0) or 0.0) > 0,
    }
    if bool(evidence.get("target_met", False)):
        checks["target_not_already_met"] = False
    if bool(evidence.get("gpu_required", False)) and not bool(evidence.get("gpu_available", False)) and bool(evidence.get("gpu_policy_blocks", True)):
        checks["gpu_policy_allows_plan"] = False
    missing = [key for key, passed in checks.items() if not passed]
    if missing:
        return Stage3GateDecision(
            gate_approved=False,
            reason="Stage 3 locked until evidence is complete.",
            required_evidence=missing,
            evidence={**dict(evidence), "checks": checks},
        )
    return Stage3GateDecision(
        gate_approved=True,
        reason="Stage 3 gate approved one protected advanced-lab pass.",
        evidence={**dict(evidence), "checks": checks},
    )


def write_stage3_gate_report(run_dir: Path, evidence: Mapping[str, Any]) -> Path:
    run_dir.mkdir(parents=True, exist_ok=True)
    decision = evaluate_stage3_gate(evidence)
    path = run_dir / "hybrid_v3_stage3_gate_report.json"
    path.write_text(json.dumps(decision.to_dict(), indent=2, default=str), encoding="utf-8")
    return path

