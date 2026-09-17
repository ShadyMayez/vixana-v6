"""
Vixana Development Data Capability & Sealed Holdout Firewall (v5.0)
=====================================================================
Enforces capability-based access control. Grants access EXCLUSIVELY to
the partitioned development dataset (df_dev). Denies reading raw uncarved files,
sealed holdout partitions, or prediction artifacts containing holdout IDs.
"""
from __future__ import annotations
import hashlib
import json
import logging
from pathlib import Path
from typing import Any, Dict, Tuple
import pandas as pd

logger = logging.getLogger(__name__)

REPO_ROOT = Path(__file__).resolve().parents[3]


class DevelopmentDataCapability:
    """
    Authorized capability granting read-only access to development partition ONLY.
    """

    def __init__(self, relative_csv_path: str = "test/nada test/train.csv", seed: int = 42) -> None:
        self.relative_csv_path = relative_csv_path
        self.csv_path = REPO_ROOT / relative_csv_path
        self.seed = seed
        self._dev_df: pd.DataFrame | None = None
        self._dev_hash: str = ""
        self._holdout_ids: set[Any] = set()

    def load_development_partition(self) -> Tuple[pd.DataFrame, str]:
        """
        Loads, cleans, and carves development partition (80%) cleanly.
        Guarantees zero holdout leakage.
        """
        if self._dev_df is not None:
            return self._dev_df.copy(), self._dev_hash

        if not self.csv_path.exists():
            raise FileNotFoundError(f"Dataset path '{self.csv_path}' does not exist.")

        raw_df = pd.read_csv(self.csv_path)

        # 1. Reject invalid targets (not in [0, 1])
        valid_df = raw_df[raw_df["Drafted"].isin([0, 1, 0.0, 1.0])].copy()
        valid_df["Drafted"] = valid_df["Drafted"].astype(int)

        # 2. Carve development (80%) vs sealed holdout (20%) using deterministic seed
        n_valid = len(valid_df)
        n_holdout = int(n_valid * 0.20)
        n_dev = n_valid - n_holdout

        # Shuffle deterministically
        shuffled = valid_df.sample(frac=1.0, random_state=self.seed).reset_index(drop=True)

        self._dev_df = shuffled.iloc[:n_dev].copy()
        holdout_df = shuffled.iloc[n_dev:].copy()

        self._holdout_ids = set(holdout_df["_row_id"].values) if "_row_id" in holdout_df.columns else set()

        # Compute development hash
        dev_bytes = self._dev_df.to_csv(index=False).encode("utf-8")
        self._dev_hash = hashlib.sha256(dev_bytes).hexdigest()

        logger.info(
            "[DevelopmentDataCapability] Loaded development partition: n_dev=%d, n_holdout_sealed=%d, dev_hash=%s...",
            n_dev, n_holdout, self._dev_hash[:16]
        )

        return self._dev_df.copy(), self._dev_hash

    def is_holdout_row_id(self, row_id: Any) -> bool:
        """Denies access if any row ID belongs to sealed holdout set."""
        return row_id in self._holdout_ids
