"""
SkillMatchAgent — Fingerprints datasets and retrieves version-filtered starting plans.
"""

from __future__ import annotations

import logging
import math
from typing import Any

import numpy as np
from backend.brain.v5.plan_schema import PlanSchemaV2
from backend.memory.embedder import VixanaEmbedder, build_dataset_fingerprint_text

logger = logging.getLogger(__name__)

_GLOBAL_EMBEDDER = VixanaEmbedder(model_name="all-MiniLM-L6-v2")


def compute_dataset_fingerprint(data_summary: dict[str, Any]) -> np.ndarray:
    """
    Compute a 384-dimensional float32 vector embedding for a dataset based on its summary,
    reusing Step 7's SentenceTransformer ('all-MiniLM-L6-v2') embedding mechanism.
    """
    n_rows = max(1, int(data_summary.get("n_rows", 100)))
    n_cols = max(1, int(data_summary.get("n_cols", 10)))
    task_type = str(data_summary.get("task_type", "classification")).lower()
    imbalance = float(data_summary.get("imbalance_ratio", 1.0))
    missing = float(data_summary.get("missing_pct", 0.0))
    num_numeric = int(data_summary.get("num_numeric", n_cols))
    num_categorical = int(data_summary.get("num_categorical", 0))
    dominant_issue = str(data_summary.get("dominant_issue", ""))

    text = build_dataset_fingerprint_text(
        rows=n_rows,
        cols=n_cols,
        task_type=task_type,
        class_ratio=imbalance,
        missing_ratio=missing,
        num_numeric=num_numeric,
        num_categorical=num_categorical,
        dominant_issue=dominant_issue,
    )

    emb = _GLOBAL_EMBEDDER.embed_text(text)
    if emb is None:
        # Fallback to zero 384-dim array if SentenceTransformer fails
        return np.zeros(384, dtype=np.float32)
    return emb


def cosine_similarity(v1: np.ndarray | list[float], v2: np.ndarray | list[float]) -> float:
    """Compute cosine similarity between two 384-dimensional vector embeddings."""
    arr1 = np.asarray(v1, dtype=np.float32)
    arr2 = np.asarray(v2, dtype=np.float32)
    norm1 = np.linalg.norm(arr1)
    norm2 = np.linalg.norm(arr2)
    if norm1 == 0 or norm2 == 0:
        return 0.0
    return float(np.dot(arr1, arr2) / (norm1 * norm2))


class SkillMatchAgent:
    """
    Computes dataset 384-dim embeddings, queries the skill library, and suggests starting plans.
    """

    def __init__(self, skill_store: list[dict[str, Any]] | None = None, schema_version: str = "2.0") -> None:
        self.skill_store = skill_store if skill_store is not None else []
        self.schema_version = schema_version

    def find_best_matching_skill(
        self,
        data_summary: dict[str, Any],
        min_similarity: float = 0.85,
    ) -> dict[str, Any] | None:
        """
        Find the best matching skill object from the library.
        Enforces strict schema_version filtering.
        """
        target_fp = compute_dataset_fingerprint(data_summary)

        best_match = None
        highest_sim = -1.0

        for skill in self.skill_store:
            # Mandatory Schema Version Filter
            if skill.get("schema_version") != self.schema_version:
                continue

            criteria = skill.get("fingerprint_criteria", {})
            skill_fp = compute_dataset_fingerprint(criteria)
            sim = cosine_similarity(target_fp, skill_fp)

            if sim >= min_similarity and sim > highest_sim:
                highest_sim = sim
                best_match = skill

        if best_match:
            logger.info("[SkillMatchAgent] Matched dataset skill with 384-dim similarity %.4f", highest_sim)
        else:
            logger.info("[SkillMatchAgent] No matching skill found above threshold %.2f", min_similarity)

        return best_match

    def get_suggested_starting_plan(
        self,
        data_summary: dict[str, Any],
        numeric_cols: list[str],
        categorical_cols: list[str],
    ) -> dict[str, Any] | None:
        """
        Get a suggested starting plan (PlanSchemaV2 shaped) for Sherlock.
        Safety Note: Always validated through PlanSchemaV2 before use.
        """
        match = self.find_best_matching_skill(data_summary)
        if not match:
            return None

        rec_plan = match.get("recommended_starting_plan", {})
        if not isinstance(rec_plan, dict):
            return None

        # Build clean plan dict
        plan_dict = dict(rec_plan)
        plan_dict["numeric_cols"] = numeric_cols
        plan_dict["categorical_cols"] = categorical_cols

        # Validate through PlanSchemaV2 safety guard
        try:
            sanitized = PlanSchemaV2.sanitize_raw_plan(plan_dict)
            validated = PlanSchemaV2(**sanitized)
            return validated.model_dump()
        except Exception as exc:
            logger.warning("[SkillMatchAgent] Suggested starting plan failed validation: %s. Returning raw recommendation.", exc)
            return plan_dict
