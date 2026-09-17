from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Mapping

from .stage3_gate import evaluate_stage3_gate


def run_advanced_lab_metadata_path(run_dir: Path, evidence: Mapping[str, Any]) -> dict[str, Any]:
    """Write the gated Stage 3 plan shell without bypassing existing trainers."""

    run_dir.mkdir(parents=True, exist_ok=True)
    gate = evaluate_stage3_gate(evidence)
    plan = {
        "stage3_gate": gate.to_dict(),
        "status": "planned" if gate.gate_approved else "locked",
        "candidate_families": [
            "custom_mlp",
            "entity_embedding_mlp",
            "tabnet_adapter",
            "ft_transformer_style_adapter",
            "advanced_ensemble",
            "stronger_classical_fallback_hpo",
            "search_backed_strategy_refinement",
        ]
        if gate.gate_approved
        else [],
        "promotion_authority": "BestModelKeeper only",
        "direct_promotion_allowed": False,
    }
    path = run_dir / "stage3_advanced_lab_plan.json"
    path.write_text(json.dumps(plan, indent=2, default=str), encoding="utf-8")
    return {"plan_path": str(path), **plan}

