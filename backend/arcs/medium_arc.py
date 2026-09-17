"""Phase 1 skeleton. Not used by runtime BranchPlanner yet."""

MEDIUM_ARC = {
    "name": "medium",
    "goal": "Handle moderate missingness, imbalance, high-cardinality categoricals, and nonlinearity.",
    "default_actions": ["robust_preprocessing", "boosting_families", "feature_selection"],
}
