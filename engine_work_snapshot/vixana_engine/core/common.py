"""Constants and helpers shared by the classification and regression runs (values from
``research_core_v5_5_1``, identical in ``research_core_v5_7``; ``CHEAP_FIRST`` from ``research_core_v5_1``).
``_reserve`` is verbatim. RESEARCH_ONLY_NOT_PRODUCTION_QUALIFIED.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Sequence

if TYPE_CHECKING:
    from ..config import Candidate

EXECUTION_CLASS = "RESEARCH_ONLY_NOT_PRODUCTION_QUALIFIED"
CORE_V5_5_1_IDENTITY = "V6_CORE_V5_5_1_RESEARCH_CANDIDATE/1"
CORE_V5_7_IDENTITY = "V6_CORE_V5_7_REGRESSION_RESEARCH_CANDIDATE/1"
CORE_G1_CLASSIFICATION_IDENTITY = "V6_CORE_G1_CLASSIFICATION_RESEARCH_CANDIDATE/1"
CORE_G1_REGRESSION_IDENTITY = "V6_CORE_G1_REGRESSION_RESEARCH_CANDIDATE/1"
CHEAP_FIRST = ("linear", "lightgbm", "hist_gradient_boosting", "extra_trees", "catboost")
SMALL_ROWS = 5000
SURROGATE_FAMILIES = ("lightgbm", "catboost", "hist_gradient_boosting")
MAX_RESERVED = 6  # refit reserve counts the most expensive members only
STACK_INPUTS = 6
FOCUS_ROWS, FOCUS_FOLDS, FOCUS_CV_MAX_ROWS = 5000, 3, 100000
KNN_MAX_WORK = 3e10  # train rows x eval rows x features per fold
DEEP_BAG_FOLDS = 8
SCREEN_FRACTION, SCREEN_MAX_ROWS = 0.25, 10000
SCREENED_FAMILIES = ("xgboost", "mlp", "knn")
NEURAL_MAX_ROWS = 20000
NEURAL_MIN_SHARE = 0.25  # the neural candidate needs this share of the budget still free before its stop
XGB_ITEM = {"name": "xgboost", "family": "xgboost", "params": {}}
NEURAL_ITEM = {"name": "mlp", "family": "mlp", "params": {}}
NN_HOLDOUT_PARAMS = {"style": "tabm", "batch": 512}
MLP_WIDE_ITEM = {"name": "mlp#wide", "family": "mlp", "params": {"width": 512, "dropout": 0.2, "lr": 1e-3}}
L2_INPUTS, L2_PER_FAMILY = 6, 2
L2_STACKERS = (("l2~linear", "linear", {}, False), ("l2~mlp", "mlp", {}, True),
               ("l2~lgbxt", "lightgbm", {"extra_trees": True}, True))
LGB_XT_ITEM = {"name": "lightgbm#xt", "family": "lightgbm", "params": {"extra_trees": True}, "screen": True}
MULTICLASS_DROP = ("xgboost", "extra_trees", "random_forest")  # near-zero ensemble weight on multiclass log loss
KNN_ITEMS = ({"name": "knn", "family": "knn", "params": {"n_neighbors": 10, "weights": "distance"}},
             {"name": "knn#k30", "family": "knn", "params": {"n_neighbors": 30, "weights": "uniform"}})


def _reserve(cands: Sequence[Candidate], factor: float) -> float:
    secs = sorted((c.fold_seconds for c in cands), reverse=True)[:MAX_RESERVED]
    return factor * sum(secs)
