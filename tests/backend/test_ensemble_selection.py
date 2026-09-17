import pytest
import numpy as np
import pandas as pd
from backend.brain.v5.ensemble_selector import VixanaEnsembleSelector

def test_ensemble_selector_respects_floor():
    # Dataset size < 250 floor should disable ensembling
    df = pd.DataFrame({
        "_row_id": [f"row_{i}" for i in range(100)],
        "target": np.random.randint(0, 2, size=100)
    })
    
    candidates = [
        {"model": "ModelA", "val_score": 0.85, "oof_predictions": {}},
        {"model": "ModelB", "val_score": 0.80, "oof_predictions": {}},
    ]
    
    selector = VixanaEnsembleSelector(task_type="binary", min_n=250)
    selected = selector.select_ensemble(
        candidates=candidates,
        df_raw=df,
        target_col="target",
        fold_assignments={},
        n_folds=3
    )
    
    assert len(selected) == 1
    assert selected[0]["model"] == "ModelA"

def test_ensemble_selector_binary_selection():
    # Dataset size >= 250, binary classification
    n_samples = 300
    df = pd.DataFrame({
        "_row_id": [f"row_{i}" for i in range(n_samples)],
        "target": np.random.randint(0, 2, size=n_samples)
    })
    
    # Generate mock fold assignments
    fold_assignments = {f"row_{i}": i % 3 for i in range(n_samples)}
    
    # Candidate 1: strong model
    oof_1 = {}
    # Candidate 2: diverse model, slightly weaker
    oof_2 = {}
    # Candidate 3: noisy/poor model
    oof_3 = {}
    
    # We construct oof predictions such that Candidate 1 + Candidate 2 exceeds Candidate 1 alone,
    # but Candidate 3 is filtered out or doesn't improve the score.
    for i in range(n_samples):
        r_id = f"row_{i}"
        y_true = df.loc[i, "target"]
        
        # Candidate 1: 80% accuracy
        prob_1 = float(y_true) if np.random.rand() < 0.80 else float(1 - y_true)
        oof_1[r_id] = [1.0 - prob_1, prob_1]
        
        # Candidate 2: 75% accuracy
        prob_2 = float(y_true) if np.random.rand() < 0.75 else float(1 - y_true)
        oof_2[r_id] = [1.0 - prob_2, prob_2]
        
        # Candidate 3: 45% accuracy
        prob_3 = float(y_true) if np.random.rand() < 0.45 else float(1 - y_true)
        oof_3[r_id] = [1.0 - prob_3, prob_3]

    candidates = [
        {"model": "ModelA", "val_score": 0.80, "oof_predictions": oof_1},
        {"model": "ModelB", "val_score": 0.75, "oof_predictions": oof_2},
        {"model": "ModelC", "val_score": 0.45, "oof_predictions": oof_3},
    ]
    
    selector = VixanaEnsembleSelector(task_type="binary", min_n=100, k=1.0)
    selected = selector.select_ensemble(
        candidates=candidates,
        df_raw=df,
        target_col="target",
        fold_assignments=fold_assignments,
        n_folds=3
    )
    
    # ModelC (score 0.45) should be filtered out by statistical margin (std is ~0.15, best=0.80, margin=0.15, cutoff=0.65)
    # ModelA and ModelB should be evaluated.
    assert "ModelC" not in [c["model"] for c in selected]
    assert len(selected) >= 1
    assert selected[0]["model"] == "ModelA"

def test_ensemble_selector_regression_selection():
    n_samples = 300
    df = pd.DataFrame({
        "_row_id": [f"row_{i}" for i in range(n_samples)],
        "target": np.random.randn(n_samples)
    })
    fold_assignments = {f"row_{i}": i % 3 for i in range(n_samples)}
    
    oof_1 = {}
    oof_2 = {}
    for i in range(n_samples):
        r_id = f"row_{i}"
        y_true = df.loc[i, "target"]
        oof_1[r_id] = float(y_true + np.random.normal(0, 0.2))
        oof_2[r_id] = float(y_true + np.random.normal(0, 0.3))
        
    candidates = [
        {"model": "ModelA", "val_score": 0.80, "oof_predictions": oof_1},
        {"model": "ModelB", "val_score": 0.70, "oof_predictions": oof_2},
    ]
    
    selector = VixanaEnsembleSelector(task_type="regression", min_n=100, k=1.5)
    selected = selector.select_ensemble(
        candidates=candidates,
        df_raw=df,
        target_col="target",
        fold_assignments=fold_assignments,
        n_folds=3
    )
    
    assert len(selected) >= 1
    assert selected[0]["model"] == "ModelA"

def test_ensemble_selector_multiclass_shape():
    # Verify multiclass prediction shapes are constructed correctly (n_classes columns per candidate)
    n_samples = 10
    real_row_ids = [f"row_{i}" for i in range(n_samples)]
    
    oof_1 = {f"row_{i}": [0.7, 0.2, 0.1] for i in range(n_samples)}
    oof_2 = {f"row_{i}": [0.1, 0.8, 0.1] for i in range(n_samples)}
    
    candidates = [
        {"model": "ModelA", "val_score": 0.80, "oof_predictions": oof_1},
        {"model": "ModelB", "val_score": 0.75, "oof_predictions": oof_2},
    ]
    
    selector = VixanaEnsembleSelector(task_type="multiclass")
    meta_X = selector._construct_meta_features(candidates, real_row_ids)
    
    # 2 candidates, each has 3 classes = 6 features
    assert meta_X.shape == (10, 6)
    assert np.allclose(meta_X[0], [0.7, 0.2, 0.1, 0.1, 0.8, 0.1])

def test_ensemble_selector_missing_row_id_raises():
    candidates = [
        {"model": "ModelA", "val_score": 0.80, "oof_predictions": {"row_0": 0.8}},
        {"model": "ModelB", "val_score": 0.75, "oof_predictions": {}}  # Missing row_0
    ]
    selector = VixanaEnsembleSelector(task_type="binary")
    with pytest.raises(KeyError, match="Missing OOF prediction for row ID"):
        selector._construct_meta_features(candidates, ["row_0"])

def test_ensemble_selector_multiclass_end_to_end():
    n_samples = 300
    df = pd.DataFrame({
        "_row_id": [f"row_{i}" for i in range(n_samples)],
        "target": np.random.randint(0, 3, size=n_samples)
    })
    fold_assignments = {f"row_{i}": i % 3 for i in range(n_samples)}
    
    oof_1 = {}
    oof_2 = {}
    for i in range(n_samples):
        r_id = f"row_{i}"
        y_true = df.loc[i, "target"]
        
        # Mock probabilities for 3 classes
        prob_1 = [0.1, 0.1, 0.1]
        prob_1[y_true] = 0.8
        oof_1[r_id] = prob_1
        
        prob_2 = [0.1, 0.1, 0.1]
        prob_2[y_true] = 0.7
        oof_2[r_id] = prob_2
        
    candidates = [
        {"model": "ModelA", "val_score": 0.80, "oof_predictions": oof_1},
        {"model": "ModelB", "val_score": 0.70, "oof_predictions": oof_2},
    ]
    
    selector = VixanaEnsembleSelector(task_type="multiclass", min_n=100, k=2.0)
    selected = selector.select_ensemble(
        candidates=candidates,
        df_raw=df,
        target_col="target",
        fold_assignments=fold_assignments,
        n_folds=3
    )
    
    assert len(selected) >= 1
    assert selected[0]["model"] == "ModelA"

def test_ensemble_selector_multiclass_stops_on_noise():
    n_samples = 300
    df = pd.DataFrame({
        "_row_id": [f"row_{i}" for i in range(n_samples)],
        "target": np.random.randint(0, 3, size=n_samples)
    })
    fold_assignments = {f"row_{i}": i % 3 for i in range(n_samples)}
    
    oof_good = {}
    oof_noisy = {}
    for i in range(n_samples):
        r_id = f"row_{i}"
        y_true = df.loc[i, "target"]
        
        # 70% of rows have correct class as argmax, 30% have incorrect class as argmax
        if i < 210:
            prob_good = [0.1, 0.1, 0.1]
            prob_good[y_true] = 0.8
        else:
            prob_good = [0.1, 0.1, 0.1]
            prob_good[(y_true + 1) % 3] = 0.8
        oof_good[r_id] = prob_good
        
        # Constant predictions (uninformative)
        oof_noisy[r_id] = [0.33, 0.33, 0.33]
        
    candidates = [
        {"model": "ModelGood", "val_score": 0.70, "oof_predictions": oof_good},
        {"model": "ModelNoisy", "val_score": 0.65, "oof_predictions": oof_noisy},
    ]
    
    selector = VixanaEnsembleSelector(task_type="multiclass", min_n=100, k=5.0)
    selected = selector.select_ensemble(
        candidates=candidates,
        df_raw=df,
        target_col="target",
        fold_assignments=fold_assignments,
        n_folds=3
    )
    
    # Selection should stop immediately at size 1 because ModelNoisy does not improve the score
    assert len(selected) == 1
    assert selected[0]["model"] == "ModelGood"
