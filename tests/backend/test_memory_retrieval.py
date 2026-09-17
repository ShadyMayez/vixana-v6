import os
import json
import sqlite3
import numpy as np
import pytest
from pathlib import Path
from unittest.mock import MagicMock, patch

from backend.memory.memory_db import get_connection, initialize_db
from backend.memory.embedder import build_dataset_fingerprint_text, VixanaEmbedder
from backend.memory.memory_manager import VixanaMemoryManager, aggregate_memories

@pytest.fixture
def temp_db_path(tmp_path):
    """Fixture to provide a clean temporary SQLite database path."""
    return tmp_path / "test_memory.db"

def test_db_initialization_and_pragma(temp_db_path):
    """Test that connection opens, loads sqlite-vec, and enforces foreign keys."""
    conn = get_connection(temp_db_path)
    try:
        # Check PRAGMA foreign_keys is enabled
        fk_status = conn.execute("PRAGMA foreign_keys;").fetchone()[0]
        assert fk_status == 1
        
        # Initialize database tables
        initialize_db(conn)
        
        # Verify tables exist
        tables = conn.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()
        table_names = {t[0] for t in tables}
        assert "runs" in table_names
        assert "hypotheses_history" in table_names
        assert "vec_runs" in table_names
    finally:
        conn.close()

def test_save_and_retrieve_flow(temp_db_path):
    """Test standard save_run and retrieve_similar_runs flow with mock embedding."""
    manager = VixanaMemoryManager(db_path=temp_db_path)
    
    # Mock embedder to return a deterministic float32 vector
    mock_vec = np.zeros(384, dtype=np.float32)
    mock_vec[0] = 1.0
    manager.embedder.embed_text = MagicMock(return_value=mock_vec)
    
    hypotheses = [
        {
            "iteration": 1,
            "action_plan": {"balancing": "SMOTE", "scaling": "standard"},
            "val_score": 0.82,
            "val_std": 0.01,
            "holdout_confirmed": True
        },
        {
            "iteration": 2,
            "action_plan": {"balancing": "SMOTE", "scaling": "QuantileTransformer"},
            "val_score": 0.88,
            "val_std": 0.005,
            "holdout_confirmed": False,
            "failure_mode": "cv_holdout_mismatch"
        }
    ]
    
    manager.save_run(
        run_id="run_abc",
        dataset_name="churn_dataset",
        task_type="binary",
        schema_version="2.0",
        rows=1000,
        cols=15,
        class_ratio=0.1,
        missing_ratio=0.05,
        num_numeric=10,
        num_categorical=5,
        dominant_issue="imbalance",
        feasibility_warning=True,
        hypotheses=hypotheses
    )
    
    # Verify save insertion in SQL
    conn = get_connection(temp_db_path)
    try:
        run_row = conn.execute("SELECT run_id, feasibility_warning FROM runs WHERE run_id='run_abc'").fetchone()
        assert run_row is not None
        assert run_row[1] == 1  # feasibility warning set
        
        hyp_rows = conn.execute("SELECT iteration, holdout_confirmed, failure_mode FROM hypotheses_history WHERE run_id='run_abc'").fetchall()
        assert len(hyp_rows) == 2
        assert hyp_rows[0][1] == 1  # holdout_confirmed
        assert hyp_rows[1][1] == 0  # holdout_confirmed False
        assert hyp_rows[1][2] == "cv_holdout_mismatch"
    finally:
        conn.close()
        
    # Retrieve using mock embedding
    retrieved = manager.retrieve_similar_runs(
        rows=1000, cols=15, task_type="binary", class_ratio=0.1, missing_ratio=0.05,
        num_numeric=10, num_categorical=5, dominant_issue="imbalance", schema_version="2.0"
    )
    
    assert len(retrieved) == 1
    assert retrieved[0]["run_id"] == "run_abc"
    assert retrieved[0]["feasibility_warning"] is True
    assert len(retrieved[0]["hypotheses"]) == 2
    assert retrieved[0]["hypotheses"][1]["failure_mode"] == "cv_holdout_mismatch"

def test_schema_version_filtering(temp_db_path):
    """Test that runs matching different schema_versions are filtered out at query time."""
    manager = VixanaMemoryManager(db_path=temp_db_path)
    
    mock_vec = np.zeros(384, dtype=np.float32)
    manager.embedder.embed_text = MagicMock(return_value=mock_vec)
    
    # Save a run with schema_version 1.0
    manager.save_run(
        run_id="run_old", dataset_name="data", task_type="binary", schema_version="1.0",
        rows=100, cols=5, class_ratio=0.5, missing_ratio=0.0, num_numeric=5, num_categorical=0,
        dominant_issue="none", feasibility_warning=False, hypotheses=[]
    )
    
    # Save a run with schema_version 2.0
    manager.save_run(
        run_id="run_new", dataset_name="data", task_type="binary", schema_version="2.0",
        rows=100, cols=5, class_ratio=0.5, missing_ratio=0.0, num_numeric=5, num_categorical=0,
        dominant_issue="none", feasibility_warning=False, hypotheses=[]
    )
    
    # Retrieve with target schema_version 2.0
    retrieved = manager.retrieve_similar_runs(
        rows=100, cols=5, task_type="binary", class_ratio=0.5, missing_ratio=0.0,
        num_numeric=5, num_categorical=0, dominant_issue="none", schema_version="2.0"
    )
    assert len(retrieved) == 1
    assert retrieved[0]["run_id"] == "run_new"

def test_distance_threshold_filtering(temp_db_path):
    """Test that cosine distances greater than 0.35 are excluded from matches."""
    manager = VixanaMemoryManager(db_path=temp_db_path)
    
    # Embedder mock
    target_vec = np.zeros(384, dtype=np.float32)
    target_vec[0] = 1.0
    manager.embedder.embed_text = MagicMock(return_value=target_vec)
    
    # Save run 1: close match (distance = 0.0)
    manager.save_run(
        run_id="run_close", dataset_name="data", task_type="binary", schema_version="2.0",
        rows=100, cols=5, class_ratio=0.5, missing_ratio=0.0, num_numeric=5, num_categorical=0,
        dominant_issue="none", feasibility_warning=False, hypotheses=[]
    )
    
    # For save run 2: far match (e.g. distance = 1.0, orthogonal)
    far_vec = np.zeros(384, dtype=np.float32)
    far_vec[1] = 1.0
    
    # Let's save run_far directly into the DB with custom far embedding
    conn = get_connection(temp_db_path)
    try:
        with conn:
            conn.execute("""
                INSERT INTO runs (run_id, timestamp, dataset_name, task_type, schema_version, fingerprint_text, rows, cols, feasibility_warning)
                VALUES ('run_far', '2026-07-18T00:00:00', 'data', 'binary', '2.0', 'fingerprint', 100, 5, 0)
            """)
            conn.execute("INSERT INTO vec_runs (run_id, embedding) VALUES ('run_far', ?)", (far_vec.tobytes(),))
    finally:
        conn.close()
        
    retrieved = manager.retrieve_similar_runs(
        rows=100, cols=5, task_type="binary", class_ratio=0.5, missing_ratio=0.0,
        num_numeric=5, num_categorical=0, dominant_issue="none", schema_version="2.0"
    )
    # Only close run should be returned (distance of far run is 1.0 > 0.35, so it is filtered out)
    assert len(retrieved) == 1
    assert retrieved[0]["run_id"] == "run_close"

def test_pruning_policy_fifo(temp_db_path):
    """Test that FIFO pruning deletes the oldest runs and cascades to child hypotheses."""
    manager = VixanaMemoryManager(db_path=temp_db_path)
    
    mock_vec = np.zeros(384, dtype=np.float32)
    manager.embedder.embed_text = MagicMock(return_value=mock_vec)
    
    # Save 3 runs
    for i in range(3):
        # We manually modify timestamps to ensure distinct FIFO sorting
        run_id = f"run_{i}"
        manager.save_run(
            run_id=run_id, dataset_name="data", task_type="binary", schema_version="2.0",
            rows=100, cols=5, class_ratio=0.5, missing_ratio=0.0, num_numeric=5, num_categorical=0,
            dominant_issue="none", feasibility_warning=False, hypotheses=[{"iteration": 1, "action_plan": {"b": 1}}]
        )
        
    # Verify we currently have 3 runs
    conn = get_connection(temp_db_path)
    try:
        assert conn.execute("SELECT COUNT(*) FROM runs").fetchone()[0] == 3
        assert conn.execute("SELECT COUNT(*) FROM hypotheses_history").fetchone()[0] == 3
        assert conn.execute("SELECT COUNT(*) FROM vec_runs").fetchone()[0] == 3
        
        # Trigger pruning by forcing max_runs = 2
        manager._prune_excess_runs(conn, max_runs=2)
        
        # Verify the oldest run (run_0) was deleted
        assert conn.execute("SELECT COUNT(*) FROM runs").fetchone()[0] == 2
        assert conn.execute("SELECT run_id FROM runs WHERE run_id='run_0'").fetchone() is None
        # Verify cascading deletion of child hypothesis
        assert conn.execute("SELECT COUNT(*) FROM hypotheses_history WHERE run_id='run_0'").fetchone()[0] == 0
        # Verify manual deletion from virtual vec_runs table
        assert conn.execute("SELECT COUNT(*) FROM vec_runs WHERE run_id='run_0'").fetchone()[0] == 0
    finally:
        conn.close()

def test_metadata_fallback(temp_db_path):
    """Test fallback metadata sizing query when embedder returns None."""
    manager = VixanaMemoryManager(db_path=temp_db_path)
    
    # Force embedder to return None
    manager.embedder.embed_text = MagicMock(return_value=None)
    
    # Save a couple of runs
    manager.save_run(
        run_id="run_100", dataset_name="data", task_type="binary", schema_version="2.0",
        rows=100, cols=5, class_ratio=0.5, missing_ratio=0.0, num_numeric=5, num_categorical=0,
        dominant_issue="none", feasibility_warning=False, hypotheses=[]
    )
    manager.save_run(
        run_id="run_1000", dataset_name="data", task_type="binary", schema_version="2.0",
        rows=1000, cols=50, class_ratio=0.5, missing_ratio=0.0, num_numeric=50, num_categorical=0,
        dominant_issue="none", feasibility_warning=False, hypotheses=[]
    )
    
    # Query closest metadata to size 120, 8
    retrieved = manager.retrieve_similar_runs(
        rows=120, cols=8, task_type="binary", class_ratio=0.5, missing_ratio=0.0,
        num_numeric=5, num_categorical=0, dominant_issue="none", schema_version="2.0", limit=1
    )
    
    # Should fallback to run_100 since diff is abs(100-120)+abs(5-8)=23, which is closer than run_1000
    assert len(retrieved) == 1
    assert retrieved[0]["run_id"] == "run_100"

def test_aggregate_memories():
    """Test aggregation of retrieved runs into structured fact strings."""
    retrieved_runs = [
        {
            "run_id": "run_1",
            "feasibility_warning": True,
            "hypotheses": [
                {
                    "holdout_confirmed": True,
                    "confirmation_status": "NOT_EVALUATED",
                    "confirmation_receipt": None,
                    "action_plan": {
                        "balancing": "SMOTE",
                        "scaling": "standard",
                        "model_families": ["LightGBM"]
                    }
                },
                {
                    "holdout_confirmed": False,
                    "confirmation_status": "NOT_EVALUATED",
                    "confirmation_receipt": None,
                    "failure_mode": "cv_holdout_mismatch",
                    "action_plan": {
                        "balancing": "SMOTE",
                        "scaling": "QuantileTransformer",
                        "model_families": ["LightGBM"]
                    }
                }
            ]
        },
        {
            "run_id": "run_2",
            "feasibility_warning": False,
            "hypotheses": [
                {
                    "holdout_confirmed": True,
                    "confirmation_status": "NOT_EVALUATED",
                    "confirmation_receipt": None,
                    "action_plan": {
                        "balancing": "SMOTE",
                        "scaling": "standard",
                        "model_families": ["LightGBM"]
                    }
                }
            ]
        },
        {
            "run_id": "run_3",
            "feasibility_warning": False,
            "hypotheses": [
                {
                    "confirmation_status": "CONFIRMED",
                    "confirmation_receipt": {"receipt_id": "receipt_3"},
                    "action_plan": {"augmentation": "gaussian"},
                }
            ],
        },
    ]
    
    facts = aggregate_memories(retrieved_runs)
    
    # Check expected outputs
    assert any("statistical feasibility ceiling warning" in f for f in facts)
    assert any("Action 'balancing=SMOTE' failed holdout validation due to cv_holdout_mismatch" in f for f in facts)
    assert any("Action 'scaling=QuantileTransformer' failed holdout validation due to cv_holdout_mismatch in 1 of 1" in f for f in facts)
    assert any("Action 'augmentation=gaussian' successfully met holdout validation target in all 1" in f for f in facts)
    assert not any("Action 'scaling=standard' successfully met holdout validation target" in f for f in facts)


def test_leading_indicators_excludes_paused_and_running(temp_db_path):
    """Verify that get_leading_indicators excludes paused and running runs from stats."""
    manager = VixanaMemoryManager(db_path=temp_db_path)
    manager.embedder.embed_text = MagicMock(return_value=np.zeros(384, dtype=np.float32))
    
    # 1. Save completed run (should be counted)
    manager.save_run(
        run_id="run_comp", dataset_name="data", task_type="binary", schema_version="2.0",
        rows=100, cols=5, class_ratio=0.5, missing_ratio=0.0, num_numeric=5, num_categorical=0,
        dominant_issue="none", feasibility_warning=False, status="completed",
        hypotheses=[{
            "iteration": 1, "action_plan": {}, "val_score": 0.8, "val_std": 0.01,
            "holdout_confirmed": False, "failure_mode": "cv_holdout_mismatch"
        }]
    )
    
    # 2. Save paused run (should be excluded)
    manager.save_run(
        run_id="run_paused", dataset_name="data", task_type="binary", schema_version="2.0",
        rows=100, cols=5, class_ratio=0.5, missing_ratio=0.0, num_numeric=5, num_categorical=0,
        dominant_issue="none", feasibility_warning=False, status="paused_for_review",
        hypotheses=[{
            "iteration": 1, "action_plan": {}, "val_score": 0.7, "val_std": 0.01,
            "holdout_confirmed": False, "failure_mode": "cv_holdout_mismatch"
        }]
    )
    
    # 3. Save running run (should be excluded)
    manager.save_run(
        run_id="run_running", dataset_name="data", task_type="binary", schema_version="2.0",
        rows=100, cols=5, class_ratio=0.5, missing_ratio=0.0, num_numeric=5, num_categorical=0,
        dominant_issue="none", feasibility_warning=False, status="running",
        hypotheses=[{
            "iteration": 1, "action_plan": {}, "val_score": 0.9, "val_std": 0.01,
            "holdout_confirmed": True
        }]
    )
    
    indicators = manager.get_leading_indicators(window_size=20)
    
    # Since run_paused and run_running are excluded, we should only see 1 sample (from run_comp)
    assert indicators["total_samples"] == 1
    assert indicators["holdout_mismatch_rate"] == 1.0  # run_comp had cv_holdout_mismatch
