from __future__ import annotations

import tempfile
import json
from pathlib import Path
from unittest.mock import MagicMock, patch
import pandas as pd
import pytest
from fastapi import HTTPException

from backend.brain.v4.ollama_brain import OllamaBrain
from backend.brain.v5.v5_pipeline import (
    V5Pipeline,
    VixanaPauseEscalationException,
)
from backend.hypothesis.hypothesis import DataHypothesis
from backend.hypothesis.hypothesis_ledger import HypothesisLedger
from backend.brain.v5.plan_schema import PlanSchemaV2
import backend.main as main_module


def test_v5_escalation_triggers() -> None:
    brain = MagicMock(spec=OllamaBrain)
    with tempfile.TemporaryDirectory() as tmpdir:
        pipeline = V5Pipeline(brain, run_dir=tmpdir, target_metric=0.8)
        
        # Test case: No warnings, no mismatches -> should not pause
        h_init = DataHypothesis(
            created_by="stage1",
            target_for="stage2",
            iteration=1,
            data_summary={"baseline_score_post": 0.5},
            data_instructions={},
        )
        pipeline.ledger.add(h_init)
        
        should_pause, reason = pipeline._evaluate_escalation_triggers(1, h_init)
        assert should_pause is False
        assert reason == ""

        # Trigger 1: feasibility_warning is True and cv_holdout_mismatch occurred in the same iteration
        pipeline.feasibility_warning = True
        h_mismatch = DataHypothesis(
            created_by="stage1",
            target_for="stage2",
            iteration=2,
            data_summary={"baseline_score_post": 0.5},
            data_instructions={},
            previous_attempts=[{
                "iteration": 2,
                "failure_mode": "cv_holdout_mismatch",
                "model": "LightGBM",
                "score": 0.6
            }]
        )
        pipeline.ledger.add(h_mismatch)
        
        should_pause, reason = pipeline._evaluate_escalation_triggers(2, h_mismatch)
        assert should_pause is True
        assert "feasibility_warning is True and cv_holdout_mismatch occurred" in reason

        # Reset feasibility warning
        pipeline.feasibility_warning = False

        # Trigger 2: cv_holdout_mismatch occurred across 2 consecutive iterations
        h_consec = DataHypothesis(
            created_by="stage1",
            target_for="stage2",
            iteration=3,
            data_summary={"baseline_score_post": 0.5},
            data_instructions={},
            previous_attempts=[
                {"iteration": 2, "failure_mode": "cv_holdout_mismatch", "model": "LightGBM", "score": 0.6},
                {"iteration": 3, "failure_mode": "cv_holdout_mismatch", "model": "LightGBM", "score": 0.65}
            ]
        )
        pipeline.ledger.add(h_consec)
        should_pause, reason = pipeline._evaluate_escalation_triggers(3, h_consec)
        assert should_pause is True
        assert "cv_holdout_mismatch occurred across 2 consecutive iterations" in reason

        # Trigger 3: repeated fallback mode (requires_review = True in 2+ iterations)
        # Create a ledger with two hypotheses having requires_review = True
        h_rev1 = DataHypothesis(
            created_by="stage1",
            target_for="stage2",
            iteration=1,
            data_summary={},
            data_instructions={},
            requires_review=True,
        )
        h_rev2 = DataHypothesis(
            created_by="stage1",
            target_for="stage2",
            iteration=2,
            data_summary={},
            data_instructions={},
            requires_review=True,
        )
        
        with tempfile.TemporaryDirectory() as tmpdir_rev:
            pipeline_rev = V5Pipeline(brain, run_dir=tmpdir_rev, target_metric=0.8)
            pipeline_rev.ledger.add(h_rev1)
            pipeline_rev.ledger.add(h_rev2)
            
            should_pause, reason = pipeline_rev._evaluate_escalation_triggers(2, h_rev2)
            assert should_pause is True
            assert "requires_review = True in 2 iterations" in reason


def test_v5_pause_and_exit_persistence() -> None:
    brain = MagicMock(spec=OllamaBrain)
    with tempfile.TemporaryDirectory() as tmpdir:
        pipeline = V5Pipeline(brain, run_dir=tmpdir, target_metric=0.8)
        
        h = DataHypothesis(
            created_by="stage1",
            target_for="stage2",
            iteration=1,
            data_summary={"baseline_score_post": 0.65},
            data_instructions={"balancing": "smote", "pca_components": 3},
        )
        pipeline.ledger.add(h)
        
        best_iter_result = {
            "val_score": 0.72,
            "val_std": 0.02,
            "model": "XGBoost",
        }
        
        pipeline._pause_and_exit(1, "Test pause reason", best_iter_result)
        
        # Verify paused_hypothesis.json is written
        paused_file = Path(tmpdir) / "paused_hypothesis.json"
        assert paused_file.exists()
        
        paused_data = json.loads(paused_file.read_text(encoding="utf-8"))
        assert paused_data["iteration"] == 1
        assert paused_data["pause_reason"] == "Test pause reason"
        assert paused_data["hypothesis"]["data_instructions"]["balancing"] == "smote"
        assert paused_data["best_val_score"] == 0.72


@pytest.mark.anyio
async def test_v5_resume_fastapi_endpoint(monkeypatch) -> None:
    run_id = "test_run_pause_resume_123"
    
    with tempfile.TemporaryDirectory() as tmpdir:
        # Patch OUTPUTS_DIR in main to point to our tmpdir
        monkeypatch.setattr(main_module, "OUTPUTS_DIR", Path(tmpdir))
        
        # Patch the database path globally
        db_path = Path(tmpdir) / "test_memory.db"
        import backend.memory.memory_db
        monkeypatch.setattr(backend.memory.memory_db, "get_db_path", lambda: db_path)
        
        # Initialize and populate the DB with the run ID
        from backend.memory.memory_db import get_connection, initialize_db
        conn = get_connection(db_path)
        initialize_db(conn)
        conn.execute("""
            INSERT INTO runs (run_id, timestamp, dataset_name, task_type, schema_version, fingerprint_text, rows, cols, feasibility_warning, status)
            VALUES (?, '2026-07-19T00:00:00', 'data', 'binary', '2.0', 'fingerprint', 100, 5, 0, 'paused_for_review')
        """, (run_id,))
        conn.commit()
        conn.close()
        
        run_dir = Path(tmpdir) / run_id
        run_dir.mkdir(parents=True, exist_ok=True)
        
        csv_path = run_dir / "dummy.csv"
        csv_path.write_text("feat1,target\n1.0,0\n2.0,1\n", encoding="utf-8")
        
        # Set up mock run state in RUNS dictionary
        main_module.RUNS[run_id] = main_module.init_run_state(run_id)
        main_module.RUNS[run_id].update({
            "status": "paused_for_review",
            "stage": "paused_for_review",
            "active_agent_count": 0,
            "source_csv_path": str(csv_path),
            "target_col": "target",
            "goal_metric": 0.9,
            "max_minutes": 15,
            "final_test_csv_path": "",
            "task_type_override": "",
            "architecture_mode": "v5_pipeline",
        })
        
        # Write initial hypothesis ledger
        ledger = HypothesisLedger(str(run_dir))
        h_init = DataHypothesis(
            created_by="stage1",
            target_for="stage2",
            iteration=1,
            data_summary={"baseline_score_post": 0.5},
            data_instructions={"balancing": "none", "pca_components": 0},
        )
        ledger.add(h_init)
        
        # Write paused_hypothesis.json
        paused_file = run_dir / "paused_hypothesis.json"
        paused_file.write_text(json.dumps({
            "iteration": 1,
            "pause_reason": "Test pause",
            "hypothesis": h_init.__dict__,
            "best_val_score": 0.7
        }, default=str), encoding="utf-8")
        
        # 1. Verify invalid plan payload throws 400 Bad Request
        invalid_payload = {
            "data_instructions": {
                "drop_features": "not_a_list",  # should fail schema validation (expects List[str])
            }
        }
        with pytest.raises(HTTPException) as excinfo:
            await main_module.resume_run(run_id, invalid_payload)
        assert excinfo.value.status_code == 400
        
        # 2. Verify valid plan payload works
        valid_payload = {
            "data_instructions": {
                "balancing": "smote",
                "smote_k": 5,
                "encoding": "target",
                "scaling": "quantile_normal",
                "polynomial": False,
                "pca_components": 0,
                "drop_features": [],
                "add_physics_features": False,
                "log_transform_cols": [],
                "augmentation_multiplier": 1,
                "missing_strategy": "median",
                "add_missingness_indicators": False,
                "use_class_weight": False,
                "adopted_auto_features": [],
                "data_instructions": {},
                "model_instructions": {},
            }
        }
        
        # Patch pipeline_wrapper to avoid running real background task
        async def dummy_wrapper(*args, **kwargs):
            pass
        monkeypatch.setattr(main_module, "pipeline_wrapper", dummy_wrapper)
        
        res = await main_module.resume_run(run_id, valid_payload)
        assert res["status"] == "resumed"
        assert res["run_id"] == run_id
        
        # Check that paused_hypothesis.json was unlinked
        assert not paused_file.exists()
        
        # Check that the run state status in RUNS was updated to running
        assert main_module.RUNS[run_id]["status"] == "running"
        assert main_module.RUNS[run_id]["stage"] == "stage_1_data_reasoning"
        
        # Check that a new human_resume_iter2 hypothesis was added to the ledger
        new_ledger = HypothesisLedger(str(run_dir))
        latest_hypo = new_ledger.latest()
        assert latest_hypo.created_by == "human_resume_iter2"
        assert latest_hypo.data_instructions["balancing"] == "smote"


def test_v5_pipeline_resume_execution(monkeypatch) -> None:
    brain = MagicMock(spec=OllamaBrain)
    
    df_raw = pd.DataFrame({
        "feat1": [1.0, 2.0, 3.0, 4.0, 5.0, 6.0, 7.0, 8.0, 9.0, 10.0] * 3,
        "target": [0, 1, 0, 1, 0, 1, 0, 1, 0, 1] * 3,
    })
    
    with tempfile.TemporaryDirectory() as tmpdir:
        run_dir = Path(tmpdir)
        
        # 1. Setup the ledger with a human resume hypothesis for iteration 2
        ledger = HypothesisLedger(str(run_dir))
        
        # Write fold assignments
        fold_mapping = {f"real_{i}": i % 5 for i in range(30)}
        (run_dir / "fold_assignments.json").write_text(json.dumps(fold_mapping), encoding="utf-8")
        
        h1 = DataHypothesis(
            created_by="stage1",
            target_for="stage2",
            iteration=1,
            data_summary={"baseline_score_post": 0.5},
            data_instructions={"balancing": "none"},
        )
        ledger.add(h1)
        
        # Record a failure attempt for iteration 1 to simulate it already completed
        ledger.hypotheses[0].previous_attempts = [{
            "iteration": 1,
            "failure_mode": "cv_holdout_mismatch",
            "model": "LightGBM",
            "score": 0.6
        }]
        
        resumed_plan = {
            "balancing": "none",
            "smote_k": 5,
            "encoding": "target",
            "scaling": "quantile_normal",
            "polynomial": False,
            "pca_components": 0,
            "drop_features": [],
            "add_physics_features": False,
            "log_transform_cols": [],
            "augmentation_multiplier": 1,
            "missing_strategy": "median",
            "add_missingness_indicators": False,
            "use_class_weight": False,
            "adopted_auto_features": [],
            "data_instructions": {},
            "model_instructions": {},
        }
        
        h_resume = DataHypothesis(
            created_by="human_resume_iter2",
            target_for="stage1",
            iteration=2,
            data_instructions=resumed_plan,
            model_instructions={},
        )
        ledger.add(h_resume)
        
        pipeline = V5Pipeline(brain, run_dir=str(run_dir), target_metric=0.85)
        
        # Mock Stage2 run and check_holdout_gate
        pipeline.stage2.run = MagicMock(return_value={
            "best": {
                "val_score": 0.88,
                "val_std": 0.01,
                "model": "LightGBM",
            },
            "candidates": []
        })
        pipeline._check_holdout_gate = MagicMock(return_value=None)
        pipeline._export = MagicMock(return_value={"val_score": 0.88})
        
        # Spy on Stage 1 run method
        original_stage1_run = pipeline.stage1.run
        spy_stage1_run = MagicMock(side_effect=original_stage1_run)
        pipeline.stage1.run = spy_stage1_run
        
        from backend.brain.v5.confirmation_outcomes import ResumeUnsupportedUnderConfirmationError

        with pytest.raises(ResumeUnsupportedUnderConfirmationError) as raised:
            pipeline.run(df_raw, "target")

        assert raised.value.reason_code == "RESUME_UNSUPPORTED_UNDER_CONFIRMATION"
        confirmation_status = json.loads(
            (run_dir / "confirmation_not_performed.json").read_text(encoding="utf-8")
        )
        assert confirmation_status == {
            "confirmation_status": "NOT_PERFORMED",
            "reason_code": "RESUME_UNSUPPORTED_UNDER_CONFIRMATION",
            "reason": "The governed confirmation partition is unavailable on resume.",
        }
        assert spy_stage1_run.call_count == 0


@pytest.mark.anyio
async def test_v5_startup_alerts_endpoint(monkeypatch) -> None:
    with tempfile.TemporaryDirectory() as tmpdir:
        monkeypatch.setattr(main_module, "OUTPUTS_DIR", Path(tmpdir))
        
        # 1. Clear current RUNS mock
        monkeypatch.setattr(main_module, "RUNS", {})
        
        # 2. Add an active run
        main_module.RUNS["run_active"] = {
            "status": "running",
            "stage": "stage_1_data_reasoning",
            "source_csv_path": "dataset_active.csv",
            "elapsed_seconds": 100,
            "max_minutes": 15,
        }
        # 3. Add a failed run
        main_module.RUNS["run_failed"] = {
            "status": "failed",
            "stage": "train",
            "source_csv_path": "dataset_failed.csv",
            "elapsed_seconds": 200,
            "max_minutes": 15,
        }
        # 4. Add a budget exhausted run
        main_module.RUNS["run_exhausted"] = {
            "status": "running",
            "stage": "hpo",
            "source_csv_path": "dataset_exhausted.csv",
            "elapsed_seconds": 1000,
            "max_minutes": 15, # 15 * 60 = 900 seconds, so 1000 is exhausted
        }
        # 5. Add a paused run
        main_module.RUNS["run_paused"] = {
            "status": "paused_for_review",
            "stage": "paused_for_review",
            "source_csv_path": "dataset_paused.csv",
            "elapsed_seconds": 50,
            "max_minutes": 15,
        }
        
        res = await main_module.get_startup_alerts()
        
        # Check rolling status counts
        assert res["rolling_status"]["active"] == 2
        assert res["rolling_status"]["paused"] == 1
        assert res["rolling_status"]["completed"] == 0
        assert res["rolling_status"]["failed"] == 1
        
        # Check alerts
        alerts = res["alerts"]
        assert len(alerts) == 3 # 1 failed, 1 exhausted, 1 paused
        
        # Find failed run alert
        failed_alert = next(a for a in alerts if a["run_id"] == "run_failed")
        assert failed_alert["type"] == "error"
        assert "dataset_failed.csv" in failed_alert["message"]
        
        # Find budget exhausted alert
        exhausted_alert = next(a for a in alerts if a["run_id"] == "run_exhausted")
        assert exhausted_alert["type"] == "warning"
        assert "exhausted its time budget" in exhausted_alert["message"]
        
        # Find paused alert
        paused_alert = next(a for a in alerts if a["run_id"] == "run_paused")
        assert paused_alert["type"] == "info"
        assert "paused for human-in-the-loop review" in paused_alert["message"]


@pytest.mark.anyio
async def test_v5_get_status_includes_paused_data(monkeypatch) -> None:
    run_id = "test_run_paused_data_status"
    with tempfile.TemporaryDirectory() as tmpdir:
        monkeypatch.setattr(main_module, "OUTPUTS_DIR", Path(tmpdir))
        
        run_dir = Path(tmpdir) / run_id
        run_dir.mkdir(parents=True, exist_ok=True)
        
        # Set up mock run state in RUNS dictionary
        main_module.RUNS[run_id] = main_module.init_run_state(run_id)
        main_module.RUNS[run_id].update({
            "status": "paused_for_review",
            "stage": "paused_for_review",
        })
        
        # Write paused_hypothesis.json
        paused_file = run_dir / "paused_hypothesis.json"
        paused_file.write_text(json.dumps({
            "iteration": 1,
            "pause_reason": "Test pause reason",
            "hypothesis": {"data_instructions": {"balancing": "smote"}}
        }), encoding="utf-8")
        
        # Call get_status
        res = await main_module.get_status(run_id)
        
        # Verify paused_data is in the response
        assert "paused_data" in res
        assert res["paused_data"]["iteration"] == 1
        assert res["paused_data"]["pause_reason"] == "Test pause reason"
        assert res["paused_data"]["hypothesis"]["data_instructions"]["balancing"] == "smote"


@pytest.mark.anyio
async def test_v5_resume_architectural_rule_validation(monkeypatch) -> None:
    run_id = "test_run_validation_rules"
    from fastapi import HTTPException
    with tempfile.TemporaryDirectory() as tmpdir:
        monkeypatch.setattr(main_module, "OUTPUTS_DIR", Path(tmpdir))
        
        # Patch the database path globally
        db_path = Path(tmpdir) / "test_memory.db"
        import backend.memory.memory_db
        monkeypatch.setattr(backend.memory.memory_db, "get_db_path", lambda: db_path)
        
        # Initialize and populate the DB with the run ID
        from backend.memory.memory_db import get_connection, initialize_db
        conn = get_connection(db_path)
        initialize_db(conn)
        conn.execute("""
            INSERT INTO runs (run_id, timestamp, dataset_name, task_type, schema_version, fingerprint_text, rows, cols, feasibility_warning, status)
            VALUES (?, '2026-07-19T00:00:00', 'data', 'binary', '2.0', 'fingerprint', 200, 20, 0, 'paused_for_review')
        """, (run_id,))
        conn.commit()
        conn.close()
        
        run_dir = Path(tmpdir) / run_id
        run_dir.mkdir(parents=True, exist_ok=True)
        
        main_module.RUNS[run_id] = main_module.init_run_state(run_id)
        main_module.RUNS[run_id].update({
            "status": "paused_for_review",
            "stage": "paused_for_review",
        })
        
        # Write paused_hypothesis.json with small dataset metadata (n_rows=200, n_cols=20)
        paused_file = run_dir / "paused_hypothesis.json"
        paused_file.write_text(json.dumps({
            "iteration": 1,
            "pause_reason": "Rule test",
            "hypothesis": {
                "data_summary": {"n_rows": 200, "n_cols": 20},
                "data_instructions": {"balancing": "none"}
            }
        }), encoding="utf-8")
        
        # Test Case 1: RULE_SMOTE_PCA Violation
        # balancing = smote, pca_components = 2 (which is non-zero and less than pca_threshold = max(5, int(0.3 * 20)) = 6)
        invalid_payload_1 = {
            "data_instructions": {
                "balancing": "smote",
                "pca_components": 2,
                "numeric_cols": [f"col_{i}" for i in range(20)]
            }
        }
        with pytest.raises(HTTPException) as exc_info:
            await main_module.resume_run(run_id, invalid_payload_1)
        assert exc_info.value.status_code == 400
        assert "RULE_SMOTE_PCA Violation" in exc_info.value.detail

        # Test Case 2: RULE_AUG_BALANCING Violation
        # balancing = smote, augmentation_multiplier = 2, dataset is small (n_rows = 200 < 500)
        invalid_payload_2 = {
            "data_instructions": {
                "balancing": "smote",
                "augmentation_multiplier": 2,
                "numeric_cols": [f"col_{i}" for i in range(20)]
            }
        }
        with pytest.raises(HTTPException) as exc_info:
            await main_module.resume_run(run_id, invalid_payload_2)
        assert exc_info.value.status_code == 400
        assert "RULE_AUG_BALANCING Violation" in exc_info.value.detail


def test_v5_pipeline_resume_fails_on_missing_or_corrupt_folds() -> None:
    brain = MagicMock(spec=OllamaBrain)
    
    df_raw = pd.DataFrame({
        "feat1": [1.0, 2.0, 3.0, 4.0, 5.0, 6.0, 7.0, 8.0, 9.0, 10.0] * 3,
        "target": [0, 1, 0, 1, 0, 1, 0, 1, 0, 1] * 3,
    })
    
    with tempfile.TemporaryDirectory() as tmpdir:
        run_dir = Path(tmpdir)
        ledger = HypothesisLedger(str(run_dir))
        
        # Iteration 1 is recorded as completed/failed
        h1 = DataHypothesis(
            created_by="stage1",
            target_for="stage2",
            iteration=1,
            data_summary={"baseline_score_post": 0.5},
            data_instructions={"balancing": "none"},
        )
        ledger.add(h1)
        ledger.hypotheses[0].previous_attempts = [{
            "iteration": 1,
            "failure_mode": "cv_holdout_mismatch",
            "model": "LightGBM",
            "score": 0.6
        }]
        
        # Iteration 2 is human_resume
        h_resume = DataHypothesis(
            created_by="human_resume_iter2",
            target_for="stage1",
            iteration=2,
            data_instructions={"balancing": "none"},
            model_instructions={},
        )
        ledger.add(h_resume)
        
        pipeline = V5Pipeline(brain, run_dir=str(run_dir), target_metric=0.85)
        
        # Since fold_assignments.json is missing, this must throw a RuntimeError
        with pytest.raises(RuntimeError) as exc_info:
            pipeline.run(df_raw, "target")
        assert "Fold assignments file does not exist" in str(exc_info.value)

        # Now write a corrupted json file
        fold_file = run_dir / "fold_assignments.json"
        fold_file.write_text("invalid-json", encoding="utf-8")
        
        with pytest.raises(RuntimeError) as exc_info:
            pipeline.run(df_raw, "target")
        assert "Failed to load fold assignments" in str(exc_info.value)


@pytest.mark.anyio
async def test_v5_resume_fails_if_pruned_from_db(monkeypatch) -> None:
    run_id = "test_run_pruned_123"
    from fastapi import HTTPException
    
    with tempfile.TemporaryDirectory() as tmpdir:
        monkeypatch.setattr(main_module, "OUTPUTS_DIR", Path(tmpdir))
        
        # Patch the database path globally
        db_path = Path(tmpdir) / "test_memory.db"
        import backend.memory.memory_db
        monkeypatch.setattr(backend.memory.memory_db, "get_db_path", lambda: db_path)
        
        # Initialize database, but DO NOT insert the run (simulating it was pruned)
        from backend.memory.memory_db import get_connection, initialize_db
        conn = get_connection(db_path)
        initialize_db(conn)
        conn.close()
        
        run_dir = Path(tmpdir) / run_id
        run_dir.mkdir(parents=True, exist_ok=True)
        
        main_module.RUNS[run_id] = main_module.init_run_state(run_id)
        main_module.RUNS[run_id].update({
            "status": "paused_for_review",
            "stage": "paused_for_review",
        })
        
        # Attempt to resume should raise HTTPException 400 because the run is missing from DB
        with pytest.raises(HTTPException) as exc_info:
            await main_module.resume_run(run_id, {"data_instructions": {"balancing": "none"}})
        assert exc_info.value.status_code == 400
        assert "pruned from the database history" in exc_info.value.detail




