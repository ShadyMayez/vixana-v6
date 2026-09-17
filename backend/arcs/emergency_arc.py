"""Phase 1 skeleton. Not used by runtime BranchPlanner yet."""

EMERGENCY_ARC = {
    "name": "emergency",
    "goal": "Diagnose unrealistic target, label noise, leakage, or severe data quality before more search.",
    "default_actions": ["target_diagnosis", "leakage_review", "quality_repair", "benchmark_reframe"],
}
