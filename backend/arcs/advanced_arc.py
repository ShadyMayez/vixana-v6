"""Phase 1 skeleton. Not used by runtime BranchPlanner yet."""

ADVANCED_ARC = {
    "name": "advanced",
    "goal": "Recover from below-target plateaus with forced NN fallback, memory, stacking probes, and deeper feature search.",
    "default_actions": ["force_neural_fallback", "use_memory", "stacking_probe", "feature_selection"],
}
