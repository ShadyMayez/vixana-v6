"""Native Brain V2 traffic-control primitives.

The traffic package enforces stage movement and records safe evidence. It is
deliberately separate from model training so BestModelKeeper remains the only
model promotion/export authority.
"""

from .candidate_queue import CandidateBatch, CandidateScheduler
from .contracts import ContractResult, PreparedDataContractValidator
from .controller import (
    TrafficController,
    TrafficState,
    TransitionDecision,
    TransitionLedger,
    TransitionRequest,
)
from .evidence_store import EvidenceStore
from .flaml_adapter import FLAMLStage2Adapter

__all__ = [
    "CandidateBatch",
    "CandidateScheduler",
    "ContractResult",
    "EvidenceStore",
    "FLAMLStage2Adapter",
    "PreparedDataContractValidator",
    "TrafficController",
    "TrafficState",
    "TransitionDecision",
    "TransitionLedger",
    "TransitionRequest",
]
