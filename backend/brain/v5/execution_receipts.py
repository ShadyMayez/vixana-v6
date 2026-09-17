"""
Vixana Component Execution Receipts System.

Provides append-only structured logging of component execution status,
input hashes, output hashes, and runtime metadata to ensure zero silent skips.
"""

from __future__ import annotations

import hashlib
import json
import logging
import time
from dataclasses import dataclass, asdict
from pathlib import Path
from typing import Any

logger = logging.getLogger(__name__)


@dataclass
class ExecutionReceipt:
    component_name: str
    stage: str
    executed: bool
    status: str  # "success", "skipped", "blocked", "failed", "scaffold"
    input_hash: str
    output_hash: str
    reason: str = ""
    runtime_seconds: float = 0.0
    timestamp: float = 0.0

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


class ExecutionReceiptStore:
    def __init__(self, run_dir: str) -> None:
        self.run_dir = Path(run_dir)
        self.run_dir.mkdir(parents=True, exist_ok=True)
        self.receipt_file = self.run_dir / "execution_receipts.jsonl"

    def record(self, receipt: ExecutionReceipt) -> None:
        if receipt.timestamp == 0.0:
            receipt.timestamp = time.time()
        try:
            with open(self.receipt_file, "a", encoding="utf-8") as f:
                f.write(json.dumps(receipt.to_dict()) + "\n")
            logger.info(
                "[ReceiptStore] Recorded receipt: component=%s, stage=%s, status=%s, executed=%s",
                receipt.component_name, receipt.stage, receipt.status, receipt.executed
            )
        except Exception as exc:
            logger.warning("[ReceiptStore] Failed to write receipt: %s", exc)

    def load_all(self) -> list[dict[str, Any]]:
        if not self.receipt_file.exists():
            return []
        receipts = []
        with open(self.receipt_file, "r", encoding="utf-8") as f:
            for line in f:
                if line.strip():
                    receipts.append(json.loads(line))
        return receipts


def compute_object_hash(obj: Any) -> str:
    """Compute deterministic MD5 hash of string/dict/DataFrame summary."""
    if hasattr(obj, "to_csv"):
        # DataFrame hash summary
        raw = f"df_shape={obj.shape}_cols={list(obj.columns)}"
    elif isinstance(obj, dict):
        raw = json.dumps(obj, sort_keys=True, default=str)
    else:
        raw = str(obj)
    return hashlib.md5(raw.encode("utf-8")).hexdigest()[:16]
