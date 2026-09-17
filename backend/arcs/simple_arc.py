"""Phase 1 skeleton. Not used by runtime BranchPlanner yet."""

SIMPLE_ARC = {
    "name": "simple",
    "goal": "Use clean, low-complexity, evidence-backed baseline and compact model families.",
    "default_actions": ["simple_baselines", "compact_hpo", "avoid_heavy_escalation"],
}
