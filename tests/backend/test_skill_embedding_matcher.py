"""
Dedicated tests for 384-dimensional SentenceTransformer embeddings in SkillMatchAgent.
Verifies embedding shape, float32 dtype, active model execution, and semantic similarity properties.
"""

import numpy as np
import pytest

try:
    import sentence_transformers
    HAS_SENTENCE_TRANSFORMERS = True
except ImportError:
    HAS_SENTENCE_TRANSFORMERS = False

from backend.skills.skill_match_agent import (
    SkillMatchAgent,
    compute_dataset_fingerprint,
    cosine_similarity,
)


def test_embedding_shape_dtype_and_execution():
    """Verify compute_dataset_fingerprint returns a non-zero 384-dim float32 array from SentenceTransformer."""
    if not HAS_SENTENCE_TRANSFORMERS:
        pytest.skip("sentence_transformers not installed in locked environment")
    summary = {
        "n_rows": 1500,
        "n_cols": 25,
        "task_type": "classification",
        "imbalance_ratio": 1.2,
        "missing_pct": 0.02,
        "num_numeric": 20,
        "num_categorical": 5,
        "dominant_issue": "high_cardinality",
    }

    emb = compute_dataset_fingerprint(summary)

    assert isinstance(emb, np.ndarray)
    assert emb.shape == (384,)
    assert emb.dtype == np.float32
    # Verify model actually ran (not silent zero fallback)
    assert np.any(emb != 0.0)


def test_semantic_embedding_similarity_retrieval():
    """Verify similar dataset summaries produce higher cosine similarity than dissimilar ones."""
    if not HAS_SENTENCE_TRANSFORMERS:
        pytest.skip("sentence_transformers not installed in locked environment")
    # Summary A: Large binary classification, slight missingness
    summary_a1 = {
        "n_rows": 5000,
        "n_cols": 30,
        "task_type": "classification",
        "imbalance_ratio": 1.1,
        "missing_pct": 0.01,
        "num_numeric": 25,
        "num_categorical": 5,
    }

    # Summary A2: Similar binary classification
    summary_a2 = {
        "n_rows": 4800,
        "n_cols": 28,
        "task_type": "classification",
        "imbalance_ratio": 1.2,
        "missing_pct": 0.02,
        "num_numeric": 23,
        "num_categorical": 5,
    }

    # Summary B: Tiny regression dataset with high missingness
    summary_b = {
        "n_rows": 80,
        "n_cols": 4,
        "task_type": "regression",
        "imbalance_ratio": 1.0,
        "missing_pct": 0.35,
        "num_numeric": 2,
        "num_categorical": 2,
        "dominant_issue": "heavy_missing_data",
    }

    emb_a1 = compute_dataset_fingerprint(summary_a1)
    emb_a2 = compute_dataset_fingerprint(summary_a2)
    emb_b = compute_dataset_fingerprint(summary_b)

    sim_similar = cosine_similarity(emb_a1, emb_a2)
    sim_dissimilar = cosine_similarity(emb_a1, emb_b)

    # Similar datasets must have significantly higher similarity score
    assert sim_similar > sim_dissimilar
    assert sim_similar >= 0.85
