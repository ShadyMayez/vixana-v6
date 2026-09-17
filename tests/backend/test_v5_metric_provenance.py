from __future__ import annotations

import numpy as np

from backend import main as main_module
from backend.brain.v5.ensemble_selector import VixanaEnsembleSelector


def test_primary_score_and_selected_winner_accuracy_never_alias() -> None:
    run_id = "run_metric_provenance"
    main_module.RUNS[run_id] = main_module.init_run_state(run_id)
    try:
        promoted = main_module.promote_best_result(
            run_id,
            score=0.662033,
            model_name="XGBoost",
            metric_name="balanced_accuracy",
            raw_accuracy=0.723022,
        )

        assert promoted is True
        state = main_module.RUNS[run_id]
        assert state["primary_metric_name"] == "balanced_accuracy"
        assert state["primary_best_score"] == 0.662033
        assert state["raw_best_score"] == 0.723022
        assert state["primary_score_provenance"] == "development_oof"
        assert state["raw_score_provenance"] == "development_oof_selected_primary_winner"

        # A lower-primary candidate cannot replace the development winner just
        # because its secondary accuracy is larger.
        assert main_module.promote_best_result(
            run_id,
            score=0.65,
            model_name="Other",
            metric_name="balanced_accuracy",
            raw_accuracy=0.80,
        ) is False
        assert state["raw_best_score"] == 0.723022
    finally:
        main_module.RUNS.pop(run_id, None)
        main_module.RUN_LIVE_STATES.pop(run_id, None)
        main_module.STOP_EVENTS.pop(run_id, None)


def test_ensemble_selector_uses_the_locked_primary_metric() -> None:
    y_true = np.asarray([0, 0, 0, 0, 1, 1, 1, 1, 1, 1])
    y_pred = np.ones(10, dtype=int)

    accuracy = VixanaEnsembleSelector("binary", metric_name="accuracy")._get_metric_score(y_true, y_pred)
    balanced = VixanaEnsembleSelector("binary", metric_name="balanced_accuracy")._get_metric_score(y_true, y_pred)

    assert accuracy == 0.6
    assert balanced == 0.5
