"""
OOFStore (Layer 4 Evidence — V6 Governance Hardening)
=======================================================
Persists out-of-fold predictions, metrics, immutable row IDs, and canonical experiment hashes.
Enforces:
  - Exact search-fold row coverage
  - Single prediction per row per fold
  - Combined prediction & row-ID checksum validation
  - V6: Append-only (canonical_hash collision rejected)
  - V6: Persistent disk serialization (JSONL)
  - V6: Freeze gate (prevents further mutations)
"""

import hashlib
import json
import logging
import numpy as np
from dataclasses import dataclass, field, asdict
from pathlib import Path
from typing import Any, Dict, List, Optional

logger = logging.getLogger(__name__)

@dataclass
class OOFRecord:
    """Immutable record for a single audited experiment result."""
    experiment_id: str
    canonical_hash: str
    model_name: str
    score: float
    primary_metric: str
    oof_predictions: Dict[str, float]
    feature_plan: Dict[str, Any]
    checksum: str
    is_valid_audit: bool = True

    def compute_checksum(self) -> str:
        payload = {
            "canonical_hash": self.canonical_hash,
            "primary_metric": self.primary_metric,
            "score": round(self.score, 6),
            "oof": {str(k): round(float(v), 6) for k, v in sorted(self.oof_predictions.items())},
        }
        raw_json = json.dumps(payload, sort_keys=True)
        return hashlib.sha256(raw_json.encode("utf-8")).hexdigest()

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


class OOFStoreAppendViolation(RuntimeError):
    """Raised when a save would overwrite an existing record."""
    pass


class OOFStoreFrozenViolation(RuntimeError):
    """Raised when a mutation is attempted on a frozen store."""
    pass


class OOFStore:
    """Central evidence store for candidate predictions and experiment history.

    V6 governance additions:
      - Append-only: reject save() if canonical_hash already exists
      - Persistent: persist() / load() for JSONL disk storage
      - Freezable: freeze() prevents further mutations
    """

    def __init__(self, expected_row_ids: List[str]) -> None:
        self.expected_row_ids = sorted(expected_row_ids)
        self._records: Dict[str, OOFRecord] = {}
        self._frozen: bool = False

    def save(self, record: OOFRecord) -> None:
        """Validates exact row coverage, non-finite values, single prediction per row, and checksum before saving.

        V6: Rejects overwrite of existing canonical_hash (append-only).
        V6: Rejects mutation after freeze().
        """
        if self._frozen:
            raise OOFStoreFrozenViolation(
                f"[OOFStore] REFUSED: store is frozen. Cannot save experiment '{record.experiment_id}'."
            )

        # Append-only: reject if canonical_hash already exists
        if record.canonical_hash in self._records:
            raise OOFStoreAppendViolation(
                f"[OOFStore Append-Only Violation] canonical_hash '{record.canonical_hash[:16]}...' "
                f"already exists (experiment '{self._records[record.canonical_hash].experiment_id}'). "
                f"Cannot overwrite."
            )

        if set(record.oof_predictions.keys()) != set(self.expected_row_ids):
            raise ValueError(f"[OOFStore Coverage Error] Predictions row IDs do not match expected search partition ({len(record.oof_predictions)} vs {len(self.expected_row_ids)})")

        for rid, val in record.oof_predictions.items():
            if not np.isfinite(val):
                raise ValueError(f"[OOFStore Invalid Prediction] Non-finite prediction value detected for row ID '{rid}': {val}")

        calc_checksum = record.compute_checksum()
        if record.checksum and record.checksum != calc_checksum:
            raise ValueError(f"[OOFStore Checksum Divergence] Checksum mismatch for experiment '{record.experiment_id}' ({record.checksum} vs {calc_checksum})")

        record.checksum = calc_checksum
        self._records[record.canonical_hash] = record
        logger.info("[OOFStore] Persisted experiment '%s' (hash=%s, checksum=%s)", record.model_name, record.canonical_hash[:12], calc_checksum[:12])

    def get(self, canonical_hash: str) -> Optional[OOFRecord]:
        return self._records.get(canonical_hash)

    def get_all_valid_candidates(self) -> List[OOFRecord]:
        return [r for r in self._records.values() if r.is_valid_audit]

    def size(self) -> int:
        return len(self._records)

    def freeze(self) -> None:
        """Freeze the store — no further saves allowed."""
        self._frozen = True
        logger.info("[OOFStore] Store frozen with %d records.", len(self._records))

    @property
    def is_frozen(self) -> bool:
        return self._frozen

    def persist(self, path: str | Path) -> None:
        """Persist all records to JSONL file (atomic write via tmp + rename)."""
        out = Path(path)
        out.parent.mkdir(parents=True, exist_ok=True)
        tmp = out.with_suffix(".tmp")
        with open(tmp, "w", encoding="utf-8") as f:
            for record in self._records.values():
                f.write(json.dumps(record.to_dict(), sort_keys=True, default=str) + "\n")
        tmp.replace(out)
        logger.info("[OOFStore] Persisted %d records to %s", len(self._records), out)

    @classmethod
    def load(cls, path: str | Path, expected_row_ids: List[str]) -> "OOFStore":
        """Load records from JSONL file into a new OOFStore."""
        store = cls(expected_row_ids)
        p = Path(path)
        if not p.exists():
            logger.info("[OOFStore] No existing store at %s — starting fresh.", p)
            return store

        with open(p, "r", encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if not line:
                    continue
                data = json.loads(line)
                record = OOFRecord(
                    experiment_id=data["experiment_id"],
                    canonical_hash=data["canonical_hash"],
                    model_name=data["model_name"],
                    score=data["score"],
                    primary_metric=data["primary_metric"],
                    oof_predictions=data["oof_predictions"],
                    feature_plan=data.get("feature_plan", {}),
                    checksum=data.get("checksum", ""),
                    is_valid_audit=data.get("is_valid_audit", True),
                )
                # Direct insert (bypass append-only check for loading)
                store._records[record.canonical_hash] = record

        logger.info("[OOFStore] Loaded %d records from %s", len(store._records), p)
        return store

