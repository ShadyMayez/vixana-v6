"""
Experiment Queue Engine (Layer 2 Management)
==============================================
Manages immutable ExperimentSpec work items and prevents pre-execution duplicate experiment hashes.
Tracks 5 atomic identity states:
  1. queued_hashes: in queue waiting to be popped
  2. inflight_hashes: popped and currently executing in runner
  3. executed_hashes: completed execution
  4. quarantined_hashes: rejected by audit gate
  5. failed_hashes: failed during execution
"""

import hashlib
import json
import logging
from dataclasses import dataclass, field, asdict
from typing import Any, Dict, List, Optional, Set
from backend.brain.v5.ensemble_selector import compute_canonical_experiment_hash

logger = logging.getLogger(__name__)

@dataclass(frozen=True)
class ExperimentSpec:
    """Immutable specification for a single AutoML experiment."""
    experiment_id: str
    model_family: str
    params: Dict[str, Any]
    feature_plan: Dict[str, Any]
    hypothesis: str
    provenance_hash: str
    target_metric: str = "accuracy"
    split_protocol: Dict[str, Any] = field(default_factory=lambda: {"type": "fixed_search_cv"})
    seed: int = 42
    stage1_seed: int = 42
    stage2_seed: int = 42
    calibration_policy: str = "isotonic_oof"
    stage3_config: Optional[Dict[str, Any]] = None

    def canonical_hash(self) -> str:
        """Computes the canonical experiment hash incorporating all 9 identity fields."""
        return compute_canonical_experiment_hash(
            model_family=self.model_family,
            params=self.params,
            feature_plan=self.feature_plan,
            dev_provenance_hash=self.provenance_hash,
            metric_contract=self.target_metric,
            split_protocol=self.split_protocol,
            seed=self.seed,
            stage1_seed=self.stage1_seed,
            stage2_seed=self.stage2_seed,
            calibration_policy=self.calibration_policy,
            stage3_config=self.stage3_config,
        )


class ExperimentQueue:
    """Immutable queue managing planned experiments and preventing duplicate execution across all 5 states."""

    def __init__(self) -> None:
        self._queue: List[ExperimentSpec] = []
        self._queued_hashes: Set[str] = set()
        self._inflight_hashes: Set[str] = set()
        self._executed_hashes: Set[str] = set()
        self._quarantined_hashes: Set[str] = set()
        self._failed_hashes: Set[str] = set()

    def enqueue(self, spec: ExperimentSpec) -> bool:
        """Pushes an ExperimentSpec if canonical hash is unique across ALL 5 state sets."""
        c_hash = spec.canonical_hash()

        all_known_hashes = (
            self._queued_hashes
            | self._inflight_hashes
            | self._executed_hashes
            | self._quarantined_hashes
            | self._failed_hashes
        )

        if c_hash in all_known_hashes:
            logger.warning(
                "[ExperimentQueue] Rejected duplicate experiment hash '%s' (exp_id=%s) - already present in state sets.",
                c_hash[:12], spec.experiment_id
            )
            return False

        self._queue.append(spec)
        self._queued_hashes.add(c_hash)
        logger.info("[ExperimentQueue] Enqueued experiment '%s' (family=%s, hash=%s)", spec.experiment_id, spec.model_family, c_hash[:12])
        return True

    def pop_next(self) -> Optional[ExperimentSpec]:
        """Pops the next experiment and transitions its state from queued to in-flight atomically."""
        if not self._queue:
            return None
        spec = self._queue.pop(0)
        c_hash = spec.canonical_hash()
        self._queued_hashes.remove(c_hash)
        self._inflight_hashes.add(c_hash)
        logger.info("[ExperimentQueue] Popped experiment '%s' into IN-FLIGHT state (hash=%s)", spec.experiment_id, c_hash[:12])
        return spec

    def mark_executed(self, c_hash: str) -> None:
        """Transitions hash from in-flight to executed."""
        self._inflight_hashes.discard(c_hash)
        self._executed_hashes.add(c_hash)

    def quarantine(self, c_hash: str) -> None:
        """Transitions hash from in-flight to quarantined."""
        self._inflight_hashes.discard(c_hash)
        self._quarantined_hashes.add(c_hash)
        logger.warning("[ExperimentQueue] Quarantined experiment hash '%s'", c_hash[:12])

    def mark_failed(self, c_hash: str) -> None:
        """Transitions hash from in-flight to failed."""
        self._inflight_hashes.discard(c_hash)
        self._failed_hashes.add(c_hash)

    def is_known(self, c_hash: str) -> bool:
        return (
            c_hash in self._queued_hashes
            or c_hash in self._inflight_hashes
            or c_hash in self._executed_hashes
            or c_hash in self._quarantined_hashes
            or c_hash in self._failed_hashes
        )

    def size(self) -> int:
        return len(self._queue)
