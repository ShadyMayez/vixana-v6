import pytest
import sqlite3
import tempfile
import json
from pathlib import Path
from backend.hypothesis.hypothesis import DataHypothesis
from backend.memory.memory_db import initialize_db, get_connection
from backend.memory.memory_manager import VixanaMemoryManager

def test_database_self_healing_migration():
    # Test that initialize_db correctly adds missing columns to an older database state without raising errors
    with tempfile.TemporaryDirectory() as tmpdir:
        db_file = Path(tmpdir) / "test_migration.db"
        
        # 1. Create a legacy database manually with missing columns in hypotheses_history and runs
        conn = sqlite3.connect(str(db_file))
        conn.execute("PRAGMA foreign_keys = ON;")
        conn.execute("""
            CREATE TABLE runs (
                run_id TEXT PRIMARY KEY,
                timestamp TEXT NOT NULL,
                dataset_name TEXT,
                task_type TEXT NOT NULL,
                schema_version TEXT NOT NULL,
                fingerprint_text TEXT NOT NULL,
                rows INTEGER,
                cols INTEGER
            )
        """)
        conn.execute("""
            CREATE TABLE hypotheses_history (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                run_id TEXT NOT NULL,
                iteration INTEGER NOT NULL,
                action_plan_json TEXT NOT NULL,
                val_score REAL,
                val_std REAL,
                holdout_confirmed INTEGER DEFAULT 1,
                failure_mode TEXT,
                FOREIGN KEY(run_id) REFERENCES runs(run_id) ON DELETE CASCADE
            )
        """)
        conn.commit()
        conn.close()
        
        # 2. Open it via get_connection and call initialize_db which triggers migrations
        conn = get_connection(db_file)
        initialize_db(conn)
        
        # 3. Verify that the new columns were added successfully
        cursor = conn.cursor()
        cursor.execute("PRAGMA table_info(runs)")
        runs_cols = {row[1] for row in cursor.fetchall()}
        assert "feasibility_warning" in runs_cols
        
        cursor.execute("PRAGMA table_info(hypotheses_history)")
        hist_cols = {row[1] for row in cursor.fetchall()}
        assert "requires_review" in hist_cols
        assert "requires_review_reasons" in hist_cols
        assert "pydantic_retry_count" in hist_cols
        assert "auditor_conflict_count" in hist_cols
        
        conn.close()

def test_database_migration_idempotency_and_safe_fallback():
    # Test that duplicate/sequential migrations do not crash the system
    with tempfile.TemporaryDirectory() as tmpdir:
        db_file = Path(tmpdir) / "test_idempotency.db"
        
        # Initialize DB first time
        conn1 = get_connection(db_file)
        initialize_db(conn1)
        conn1.close()
        
        # Initialize DB second time (re-runs migrations on already existing columns)
        conn2 = get_connection(db_file)
        # Should not raise OperationalError "duplicate column name" due to PRAGMA column check and try/except fallback
        initialize_db(conn2)
        conn2.close()

def test_schema_backward_compatibility_deserialization():
    # Freeze an older pre-version 2.0 JSON format representing a past hypothesis state (without requires_review or counters)
    legacy_json = """{
        "hypothesis_id": "hyp_12345",
        "schema_version": "1.0",
        "created_by": "stage1_iter1",
        "iteration": 1,
        "target_for": "stage2",
        "data_summary": {"n_rows": 100},
        "data_instructions": {"balancing": "SMOTE"},
        "model_instructions": {"model_families": ["CatBoost"]}
    }"""
    
    # Verify we can deserialize it without errors and it populates default values for new fields
    h = DataHypothesis.from_json(legacy_json)
    
    assert h.hypothesis_id == "hyp_12345"
    assert h.schema_version == "1.0"
    assert h.data_summary["n_rows"] == 100
    assert h.data_instructions["balancing"] == "SMOTE"
    
    # Check default values for fields added in Step 9
    assert h.requires_review is False
    assert h.pydantic_retry_count == 0
    assert h.auditor_conflict_count == 0

def test_leading_indicators_query():
    with tempfile.TemporaryDirectory() as tmpdir:
        db_file = Path(tmpdir) / "test_indicators.db"
        manager = VixanaMemoryManager(db_path=db_file)
        
        # Test empty state returns defaults
        indicators = manager.get_leading_indicators(window_size=10)
        assert indicators["total_samples"] == 0
        assert indicators["review_rate"] == 0.0
        assert indicators["avg_pydantic_retries"] == 0.0
        assert indicators["avg_auditor_conflicts"] == 0.0
        assert indicators["holdout_mismatch_rate"] == 0.0
        
        # Save a run with specific indicator values
        manager.save_run(
            run_id="run_001",
            dataset_name="test_dataset",
            task_type="binary",
            schema_version="2.0",
            rows=100,
            cols=10,
            class_ratio=1.0,
            missing_ratio=0.0,
            num_numeric=5,
            num_categorical=5,
            dominant_issue="none",
            feasibility_warning=False,
            hypotheses=[
                {
                    "iteration": 1,
                    "val_score": 0.85,
                    "val_std": 0.02,
                    "holdout_confirmed": True,
                    "requires_review": True,
                    "requires_review_reasons": ["high_retry"],
                    "pydantic_retry_count": 2,
                    "auditor_conflict_count": 1,
                    "failure_mode": None
                },
                {
                    "iteration": 2,
                    "val_score": 0.80,
                    "val_std": 0.01,
                    "holdout_confirmed": False,
                    "requires_review": False,
                    "pydantic_retry_count": 0,
                    "auditor_conflict_count": 0,
                    "failure_mode": "cv_holdout_mismatch"
                }
            ]
        )
        
        indicators = manager.get_leading_indicators(window_size=2)
        assert indicators["total_samples"] == 2
        # 1 out of 2 hypotheses required review (0.5)
        assert indicators["review_rate"] == 0.5
        # Total pydantic retries = 2, average over 2 samples = 1.0
        assert indicators["avg_pydantic_retries"] == 1.0
        # Total auditor conflicts = 1, average over 2 samples = 0.5
        assert indicators["avg_auditor_conflicts"] == 0.5
        # 1 out of 2 hypotheses had cv_holdout_mismatch failure mode (0.5)
        assert indicators["holdout_mismatch_rate"] == 0.5
