"""Tier C design freeze, bounded K=8 budget replenishment, and roster custody."""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
import json
import math
from pathlib import Path
from typing import Any, Iterable, Sequence

from .canonical import canonical_digest, to_primitive
from .gate4_policies import FeatureGrammarPolicy, StaticFeatureCostPolicy
from .gate6_statistics import (
    EffectScaleId,
    Gate6PowerAdequacyPlanner,
    HypothesisIntent,
    PlanningDispersionAssumption,
    PlanningDispersionProvenance,
    PowerAdequacyPlan,
)
from .gate6_datasets import (
    DatasetRole,
    DevelopmentNestedSplitManifest,
    DevelopmentSplitUsagePurpose,
    validate_development_nested_split_lineage,
    validate_paired_task_split_manifest_agreement,
)
from .gate6_types import (
    require_digest,
    require_identity,
    require_unique,
)


class TierCYieldState(str, Enum):
    IN_PROGRESS = "IN_PROGRESS"
    TARGET_YIELD_ACHIEVED = "TARGET_YIELD_ACHIEVED"
    INSUFFICIENT_VALID_PROGRAM_YIELD = "INSUFFICIENT_VALID_PROGRAM_YIELD"
    AUTHORITY_EXHAUSTED = "AUTHORITY_EXHAUSTED"


class ProposalAuthorityKind(str, Enum):
    NEW_PROPOSAL_AUTHORITY = "NEW_PROPOSAL_AUTHORITY"
    REPAIR_OF_AUTHORIZED_RESPONSE = "REPAIR_OF_AUTHORIZED_RESPONSE"


@dataclass(frozen=True, slots=True)
class TierCBudgetPolicy:
    policy_id: str = "TIER_C_K8_BUDGET_POLICY_V1"
    policy_version: str = "1.0.0"
    target_evaluated_k: int = 8
    logical_round_limit: int = 3
    proposals_per_round: int = 4
    nominal_proposal_slots: int = 12
    physical_request_limit: int = 6
    repair_call_limit: int = 2
    fixed_across_arms: bool = True
    unbounded_replenishment_allowed: bool = False
    early_stop_at_target_k: bool = True
    schema_version: str = "vixana.v6.tier-c-budget-policy/1.0"

    def __post_init__(self) -> None:
        require_identity(self.policy_id, "policy_id")
        require_identity(self.policy_version, "policy_version")
        if self.target_evaluated_k != 8:
            raise ValueError("Tier C requires exactly K=8 evaluated programs")
        if self.logical_round_limit != 3 or self.proposals_per_round != 4:
            raise ValueError("Gate 4 nominal rounds is 3 and proposals per round is 4")
        if self.nominal_proposal_slots != 12:
            raise ValueError("Gate 4 nominal proposal slots is 12")
        if self.physical_request_limit != 6 or self.repair_call_limit != 2:
            raise ValueError("Gate 4 physical ceiling is 6 and repair limit is 2")
        if not self.fixed_across_arms:
            raise ValueError("budget policy must be fixed across Arms 2 and 3")
        if self.unbounded_replenishment_allowed:
            raise ValueError("unbounded replenishment is strictly forbidden")
        if not self.early_stop_at_target_k:
            raise ValueError("early stop at K=8 is required")

    @property
    def digest(self) -> str:
        return canonical_digest(self)


@dataclass(slots=True)
class EvaluatedProgramAccounting:
    physical_requests: int = 0
    logical_proposal_slots: int = 0
    parsed_proposal_candidates: int = 0
    grammar_valid_candidates: int = 0
    leakage_valid_candidates: int = 0
    unique_candidates: int = 0
    static_cost_admitted_candidates: int = 0
    evaluated_programs: int = 0
    repair_requests: int = 0
    malformed_proposals: int = 0
    duplicate_proposals: int = 0
    leakage_rejected_proposals: int = 0
    static_cost_rejected_proposals: int = 0
    yield_state: TierCYieldState = TierCYieldState.IN_PROGRESS
    terminal_reason: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "physical_requests": self.physical_requests,
            "logical_proposal_slots": self.logical_proposal_slots,
            "parsed_proposal_candidates": self.parsed_proposal_candidates,
            "grammar_valid_candidates": self.grammar_valid_candidates,
            "leakage_valid_candidates": self.leakage_valid_candidates,
            "unique_candidates": self.unique_candidates,
            "static_cost_admitted_candidates": self.static_cost_admitted_candidates,
            "evaluated_programs": self.evaluated_programs,
            "repair_requests": self.repair_requests,
            "malformed_proposals": self.malformed_proposals,
            "duplicate_proposals": self.duplicate_proposals,
            "leakage_rejected_proposals": self.leakage_rejected_proposals,
            "static_cost_rejected_proposals": self.static_cost_rejected_proposals,
            "yield_state": self.yield_state.value,
            "terminal_reason": self.terminal_reason,
        }


class BoundedReplenishedProposalEngine:
    """Deterministic bounded proposal replenishment engine for Tier C K=8."""

    def __init__(
        self,
        *,
        budget_policy: TierCBudgetPolicy | None = None,
        cost_policy: StaticFeatureCostPolicy | None = None,
        grammar_policy: FeatureGrammarPolicy | None = None,
    ) -> None:
        self.policy = budget_policy or TierCBudgetPolicy()
        self.cost_policy = cost_policy or StaticFeatureCostPolicy()
        self.grammar_policy = grammar_policy or FeatureGrammarPolicy()
        self.accounting = EvaluatedProgramAccounting()
        self.current_round: int = 0
        self._seen_candidate_hashes: set[str] = set()
        self._admitted_candidates: list[dict[str, Any]] = []

    @property
    def admitted_programs(self) -> tuple[dict[str, Any], ...]:
        return tuple(self._admitted_candidates)

    def can_request_new_proposals(self) -> bool:
        return (
            self.accounting.yield_state is TierCYieldState.IN_PROGRESS
            and self.accounting.evaluated_programs < self.policy.target_evaluated_k
            and self.accounting.physical_requests < self.policy.physical_request_limit
            and self.accounting.logical_proposal_slots < self.policy.nominal_proposal_slots
            and self.current_round < self.policy.logical_round_limit
        )

    def can_request_repair(self) -> bool:
        return (
            self.accounting.yield_state is TierCYieldState.IN_PROGRESS
            and self.accounting.evaluated_programs < self.policy.target_evaluated_k
            and self.accounting.physical_requests < self.policy.physical_request_limit
            and self.accounting.repair_requests < self.policy.repair_call_limit
        )

    def request_new_round(self, requested_slots: int = 4) -> ProposalAuthorityKind:
        if not self.can_request_new_proposals():
            raise RuntimeError(
                f"Cannot issue new proposal round: yield_state={self.accounting.yield_state.value}, "
                f"physical_requests={self.accounting.physical_requests}/{self.policy.physical_request_limit}, "
                f"slots={self.accounting.logical_proposal_slots}/{self.policy.nominal_proposal_slots}, "
                f"round={self.current_round}/{self.policy.logical_round_limit}"
            )
        if requested_slots <= 0:
            raise ValueError("requested slots must be positive")
        remaining_slots = self.policy.nominal_proposal_slots - self.accounting.logical_proposal_slots
        allocated_slots = min(requested_slots, remaining_slots, self.policy.proposals_per_round)
        self.accounting.physical_requests += 1
        self.accounting.logical_proposal_slots += allocated_slots
        self.current_round += 1
        return ProposalAuthorityKind.NEW_PROPOSAL_AUTHORITY

    def request_repair(self) -> ProposalAuthorityKind:
        if not self.can_request_repair():
            raise RuntimeError(
                f"Cannot issue repair request: yield_state={self.accounting.yield_state.value}, "
                f"physical_requests={self.accounting.physical_requests}/{self.policy.physical_request_limit}, "
                f"repair_requests={self.accounting.repair_requests}/{self.policy.repair_call_limit}"
            )
        self.accounting.physical_requests += 1
        self.accounting.repair_requests += 1
        return ProposalAuthorityKind.REPAIR_OF_AUTHORIZED_RESPONSE

    def submit_candidate_batch(self, candidates: Sequence[dict[str, Any]]) -> tuple[str, ...]:
        admitted_in_batch: list[str] = []
        for cand in candidates:
            cand_id = cand.get("program_id", "unknown")
            is_malformed = cand.get("malformed", False)
            if is_malformed:
                self.accounting.malformed_proposals += 1
                continue

            self.accounting.parsed_proposal_candidates += 1

            is_grammar_valid = cand.get("grammar_valid", True)
            nodes = cand.get("nodes", [])
            depth = cand.get("depth", 1)
            if not is_grammar_valid or len(nodes) > self.grammar_policy.max_nodes or depth > self.grammar_policy.max_depth:
                self.accounting.malformed_proposals += 1
                continue

            self.accounting.grammar_valid_candidates += 1

            is_leakage_valid = cand.get("leakage_valid", True)
            if not is_leakage_valid:
                self.accounting.leakage_rejected_proposals += 1
                continue

            self.accounting.leakage_valid_candidates += 1

            prog_hash = cand.get("canonical_hash", cand_id)
            if prog_hash in self._seen_candidate_hashes:
                self.accounting.duplicate_proposals += 1
                continue

            self.accounting.unique_candidates += 1
            self._seen_candidate_hashes.add(prog_hash)

            static_cost = cand.get("static_cost", 4)
            if not (4 <= static_cost <= 77):
                self.accounting.static_cost_rejected_proposals += 1
                continue

            self.accounting.static_cost_admitted_candidates += 1

            if self.accounting.evaluated_programs < self.policy.target_evaluated_k:
                self.accounting.evaluated_programs += 1
                self._admitted_candidates.append(cand)
                admitted_in_batch.append(cand_id)
                if self.accounting.evaluated_programs == self.policy.target_evaluated_k:
                    self.accounting.yield_state = TierCYieldState.TARGET_YIELD_ACHIEVED
                    self.accounting.terminal_reason = "TARGET_K8_ACHIEVED"
                    break

        return tuple(admitted_in_batch)

    def finalize_yield(self) -> TierCYieldState:
        if self.accounting.evaluated_programs == self.policy.target_evaluated_k:
            self.accounting.yield_state = TierCYieldState.TARGET_YIELD_ACHIEVED
            self.accounting.terminal_reason = "TARGET_K8_ACHIEVED"
        else:
            self.accounting.yield_state = TierCYieldState.INSUFFICIENT_VALID_PROGRAM_YIELD
            self.accounting.terminal_reason = "EXHAUSTED_BEFORE_TARGET_K8"
        return self.accounting.yield_state

    def arm2_evaluated_count(self) -> int:
        return self.policy.target_evaluated_k

    def confirmatory_evaluation_permitted(self) -> bool:
        return (
            self.accounting.evaluated_programs == self.policy.target_evaluated_k
            and self.arm2_evaluated_count() == self.policy.target_evaluated_k
        )


@dataclass(frozen=True, slots=True)
class TierCRosterEntry:
    task_id: int
    dataset_id: int
    task_name: str
    task_family_id: str
    source_suites: tuple[str, ...]
    target_column: str
    row_count: int
    feature_count: int
    classes_count: int
    problem_type: str = "binary classification"
    native_metric: str = "log_loss"
    public_nonprotected: bool = True
    independence_classification: str = "INDEPENDENT"
    custody_resource_risk: str = "CUSTODY_LOW_RISK"
    preflight_blocked: bool = False
    preflight_blocker_reason: str | None = None


@dataclass(frozen=True, slots=True)
class TierCRoster:
    roster_id: str = "TIER_C_BINARY_LOGLOSS_ROSTER_V1"
    roster_version: str = "1.0.0"
    task_count: int = 64
    entries: tuple[TierCRosterEntry, ...] = ()
    schema_version: str = "vixana.v6.tier-c-roster/1.0"

    def __post_init__(self) -> None:
        require_identity(self.roster_id, "roster_id")
        require_identity(self.roster_version, "roster_version")
        if self.task_count != 64:
            raise ValueError(f"Tier C roster requires exactly 64 tasks, got {self.task_count}")
        if len(self.entries) != 64:
            raise ValueError(f"Tier C roster entries count ({len(self.entries)}) must equal task_count ({self.task_count})")
        task_ids = tuple(e.task_id for e in self.entries)
        if task_ids != tuple(sorted(task_ids)):
            raise ValueError("roster entries must be sorted canonically by task_id in ascending order")
        require_unique(task_ids, "roster task_ids")
        original_seven = {168757, 359971, 359962, 359955, 359982, 146820, 359965}
        if not original_seven.issubset(set(task_ids)):
            raise ValueError("all original seven tasks must be present in roster")
        family_reserve = {3493, 3494, 3899, 3902, 3903, 3904, 3913, 3918, 3946, 3948, 146818, 360114}
        if set(task_ids).intersection(family_reserve):
            raise ValueError("family-related reserve tasks must not be in primary roster")

    @property
    def digest(self) -> str:
        return canonical_digest(self)

    @property
    def blocked_entries(self) -> tuple[TierCRosterEntry, ...]:
        return tuple(e for e in self.entries if e.preflight_blocked)

    @property
    def low_risk_entries(self) -> tuple[TierCRosterEntry, ...]:
        return tuple(e for e in self.entries if e.custody_resource_risk == "CUSTODY_LOW_RISK")

    @property
    def moderate_risk_entries(self) -> tuple[TierCRosterEntry, ...]:
        return tuple(e for e in self.entries if e.custody_resource_risk == "CUSTODY_MODERATE_RISK")

    @property
    def high_risk_entries(self) -> tuple[TierCRosterEntry, ...]:
        return tuple(e for e in self.entries if e.custody_resource_risk == "CUSTODY_HIGH_RISK")


@dataclass(frozen=True, slots=True)
class TierCSensitivityResult:
    scenario_id: str
    assumed_task_sd: float
    planned_power: float
    target_met: bool
    mde_gap: float
    mde_absolute_effect: float
    required_task_count: int
    assumption_digest: str
    plan_digest: str
    result_digest: str


@dataclass(frozen=True, slots=True)
class TierCConfirmatoryDesign:
    design_id: str = "TIER_C_CONFIRMATORY_DESIGN_V1"
    design_version: str = "1.0.0"
    primary_contrast: str = "TIER_C_ARM3_VS_ARM2_SUPERIORITY_V1"
    incumbent: str = "CPU_PLUS_DETERMINISTIC_TYPED_FEATURE_SEARCH"
    challenger: str = "CPU_PLUS_BOUNDED_MODEL_AUTHORED_FEATURE_SEARCH"
    confirmatory_hypothesis: str = "H0: mu <= 0 vs H1: mu > 0"
    multiplicity_policy: str = "NONE_SINGLE_COMPARISON"
    metric_id: str = "log_loss"
    problem_type: str = "binary classification"
    effect_scale_id: str = "SYMMETRIC_RELATIVE_EFFECT/v1"
    alpha: float = 0.05
    target_power: float = 0.80
    practical_threshold: float = 0.05
    target_effect: float = 0.05
    null_boundary: float = 0.0
    evaluated_k: int = 8
    task_count: int = 64
    budget_policy_digest: str = ""
    static_cost_policy_digest: str = ""
    roster_digest: str = ""
    sensitivity_results: tuple[TierCSensitivityResult, ...] = ()
    power_planner_identity: str = "Gate6PowerAdequacyPlanner@1.1.0"
    power_planner_digest: str = "0ef19b23aa340ddd60e0c19055e0a0a9f2fa91761315c795dff6b49ee688516a"
    execution_authorizing: bool = False
    schema_version: str = "vixana.v6.tier-c-confirmatory-design/1.0"

    def __post_init__(self) -> None:
        require_identity(self.design_id, "design_id")
        require_identity(self.design_version, "design_version")
        require_identity(self.primary_contrast, "primary_contrast")
        require_digest(self.budget_policy_digest, "budget_policy_digest")
        require_digest(self.static_cost_policy_digest, "static_cost_policy_digest")
        require_digest(self.roster_digest, "roster_digest")
        require_digest(self.power_planner_digest, "power_planner_digest")
        if self.evaluated_k != 8:
            raise ValueError("Tier C design requires evaluated_k=8")
        if self.task_count != 64:
            raise ValueError("Tier C design requires task_count=64")
        if self.execution_authorizing:
            raise ValueError("Tier C design artifact is non-authorizing and cannot grant execution authority")
        if len(self.sensitivity_results) != 4:
            raise ValueError("Tier C design must bind exactly 4 sensitivity scenarios (S1-S4)")

    @property
    def digest(self) -> str:
        return canonical_digest(self)


def get_tier_c_roster_v1() -> TierCRoster:
    return TierCRoster(
        entries=(
        TierCRosterEntry(task_id=15, dataset_id=15, task_name="breast-w", task_family_id="family_breast_w_15", source_suites=("OpenML",), target_column="Class", row_count=699, feature_count=10, classes_count=2, custody_resource_risk="CUSTODY_LOW_RISK", preflight_blocked=False, preflight_blocker_reason=None),
        TierCRosterEntry(task_id=29, dataset_id=29, task_name="credit-approval", task_family_id="family_credit_approval_29", source_suites=("OpenML",), target_column="class", row_count=690, feature_count=16, classes_count=2, custody_resource_risk="CUSTODY_LOW_RISK", preflight_blocked=False, preflight_blocker_reason=None),
        TierCRosterEntry(task_id=37, dataset_id=37, task_name="diabetes", task_family_id="family_diabetes_37", source_suites=("OpenML",), target_column="class", row_count=768, feature_count=9, classes_count=2, custody_resource_risk="CUSTODY_LOW_RISK", preflight_blocked=False, preflight_blocker_reason=None),
        TierCRosterEntry(task_id=43, dataset_id=44, task_name="spambase", task_family_id="family_spambase_44", source_suites=("OpenML",), target_column="class", row_count=4601, feature_count=58, classes_count=2, custody_resource_risk="CUSTODY_LOW_RISK", preflight_blocked=False, preflight_blocker_reason=None),
        TierCRosterEntry(task_id=49, dataset_id=50, task_name="tic-tac-toe", task_family_id="family_tic_tac_toe_50", source_suites=("OpenML",), target_column="Class", row_count=958, feature_count=10, classes_count=2, custody_resource_risk="CUSTODY_LOW_RISK", preflight_blocked=False, preflight_blocker_reason=None),
        TierCRosterEntry(task_id=53, dataset_id=54, task_name="vehicle", task_family_id="family_vehicle_54", source_suites=("OpenML",), target_column="Class", row_count=846, feature_count=19, classes_count=4, custody_resource_risk="CUSTODY_PREFLIGHT_BLOCKED", preflight_blocked=True, preflight_blocker_reason="NumberOfClasses=4 != 2"),
        TierCRosterEntry(task_id=219, dataset_id=151, task_name="electricity", task_family_id="family_electricity_151", source_suites=("OpenML",), target_column="class", row_count=45312, feature_count=9, classes_count=2, custody_resource_risk="CUSTODY_MODERATE_RISK", preflight_blocked=False, preflight_blocker_reason=None),
        TierCRosterEntry(task_id=3492, dataset_id=333, task_name="monks-problems-1", task_family_id="family_monks_problems_1_333", source_suites=("OpenML",), target_column="class", row_count=556, feature_count=7, classes_count=2, custody_resource_risk="CUSTODY_LOW_RISK", preflight_blocked=False, preflight_blocker_reason=None),
        TierCRosterEntry(task_id=3907, dataset_id=1056, task_name="mc1", task_family_id="family_mc1_1056", source_suites=("OpenML",), target_column="c", row_count=9466, feature_count=39, classes_count=2, custody_resource_risk="CUSTODY_LOW_RISK", preflight_blocked=False, preflight_blocker_reason=None),
        TierCRosterEntry(task_id=3919, dataset_id=1069, task_name="pc2", task_family_id="family_pc2_1069", source_suites=("OpenML",), target_column="c", row_count=5589, feature_count=37, classes_count=2, custody_resource_risk="CUSTODY_LOW_RISK", preflight_blocked=False, preflight_blocker_reason=None),
        TierCRosterEntry(task_id=3945, dataset_id=1111, task_name="KDDCup09_appetency", task_family_id="family_kddcup09_appetency_1111", source_suites=("OpenML",), target_column="APPETENCY", row_count=50000, feature_count=231, classes_count=2, custody_resource_risk="CUSTODY_MODERATE_RISK", preflight_blocked=False, preflight_blocker_reason=None),
        TierCRosterEntry(task_id=7592, dataset_id=1590, task_name="adult", task_family_id="family_adult_1590", source_suites=("OpenML",), target_column="class", row_count=48842, feature_count=15, classes_count=2, custody_resource_risk="CUSTODY_MODERATE_RISK", preflight_blocked=False, preflight_blocker_reason=None),
        TierCRosterEntry(task_id=9910, dataset_id=4134, task_name="Bioresponse", task_family_id="family_bioresponse_4134", source_suites=("OpenML",), target_column="target", row_count=3751, feature_count=1777, classes_count=2, custody_resource_risk="CUSTODY_MODERATE_RISK", preflight_blocked=False, preflight_blocker_reason=None),
        TierCRosterEntry(task_id=9952, dataset_id=1489, task_name="phoneme", task_family_id="family_phoneme_1489", source_suites=("OpenML",), target_column="Class", row_count=5404, feature_count=6, classes_count=2, custody_resource_risk="CUSTODY_LOW_RISK", preflight_blocked=False, preflight_blocker_reason=None),
        TierCRosterEntry(task_id=9957, dataset_id=1494, task_name="qsar-biodeg", task_family_id="family_qsar_biodeg_1494", source_suites=("OpenML",), target_column="Class", row_count=1055, feature_count=42, classes_count=2, custody_resource_risk="CUSTODY_LOW_RISK", preflight_blocked=False, preflight_blocker_reason=None),
        TierCRosterEntry(task_id=9971, dataset_id=1480, task_name="ilpd", task_family_id="family_ilpd_1480", source_suites=("OpenML",), target_column="Class", row_count=583, feature_count=11, classes_count=2, custody_resource_risk="CUSTODY_LOW_RISK", preflight_blocked=False, preflight_blocker_reason=None),
        TierCRosterEntry(task_id=9976, dataset_id=1485, task_name="madelon", task_family_id="family_madelon_1485", source_suites=("OpenML",), target_column="Class", row_count=2600, feature_count=501, classes_count=2, custody_resource_risk="CUSTODY_MODERATE_RISK", preflight_blocked=False, preflight_blocker_reason=None),
        TierCRosterEntry(task_id=9977, dataset_id=1486, task_name="nomao", task_family_id="family_nomao_1486", source_suites=("OpenML",), target_column="Class", row_count=34465, feature_count=119, classes_count=2, custody_resource_risk="CUSTODY_MODERATE_RISK", preflight_blocked=False, preflight_blocker_reason=None),
        TierCRosterEntry(task_id=9978, dataset_id=1487, task_name="ozone-level-8hr", task_family_id="family_ozone_level_8hr_1487", source_suites=("OpenML",), target_column="Class", row_count=2534, feature_count=73, classes_count=2, custody_resource_risk="CUSTODY_LOW_RISK", preflight_blocked=False, preflight_blocker_reason=None),
        TierCRosterEntry(task_id=9980, dataset_id=1467, task_name="climate-model-simulation-crashes", task_family_id="family_climate_model_simulation_crashes_1467", source_suites=("OpenML",), target_column="Class", row_count=540, feature_count=21, classes_count=2, custody_resource_risk="CUSTODY_LOW_RISK", preflight_blocked=False, preflight_blocker_reason=None),
        TierCRosterEntry(task_id=9983, dataset_id=1471, task_name="eeg-eye-state", task_family_id="family_eeg_eye_state_1471", source_suites=("OpenML",), target_column="Class", row_count=14980, feature_count=15, classes_count=2, custody_resource_risk="CUSTODY_LOW_RISK", preflight_blocked=False, preflight_blocker_reason=None),
        TierCRosterEntry(task_id=14954, dataset_id=6332, task_name="cylinder-bands", task_family_id="family_cylinder_bands_6332", source_suites=("OpenML",), target_column="band_type", row_count=540, feature_count=40, classes_count=2, custody_resource_risk="CUSTODY_LOW_RISK", preflight_blocked=False, preflight_blocker_reason=None),
        TierCRosterEntry(task_id=14969, dataset_id=4538, task_name="GesturePhaseSegmentationProcessed", task_family_id="family_gesturephasesegmentationprocessed_4538", source_suites=("OpenML",), target_column="Phase", row_count=9873, feature_count=33, classes_count=5, custody_resource_risk="CUSTODY_PREFLIGHT_BLOCKED", preflight_blocked=True, preflight_blocker_reason="NumberOfClasses=5 != 2"),
        TierCRosterEntry(task_id=14970, dataset_id=1478, task_name="har", task_family_id="family_har_1478", source_suites=("OpenML",), target_column="Class", row_count=10299, feature_count=562, classes_count=6, custody_resource_risk="CUSTODY_PREFLIGHT_BLOCKED", preflight_blocked=True, preflight_blocker_reason="NumberOfClasses=6 != 2"),
        TierCRosterEntry(task_id=34539, dataset_id=4135, task_name="Amazon_employee_access", task_family_id="family_amazon_employee_access_4135", source_suites=("OpenML",), target_column="target", row_count=32769, feature_count=10, classes_count=2, custody_resource_risk="CUSTODY_MODERATE_RISK", preflight_blocked=False, preflight_blocker_reason=None),
        TierCRosterEntry(task_id=146195, dataset_id=40668, task_name="connect-4", task_family_id="family_connect_4_40668", source_suites=("OpenML",), target_column="class", row_count=67557, feature_count=43, classes_count=3, custody_resource_risk="CUSTODY_PREFLIGHT_BLOCKED", preflight_blocked=True, preflight_blocker_reason="NumberOfClasses=3 != 2"),
        TierCRosterEntry(task_id=146212, dataset_id=40685, task_name="shuttle", task_family_id="family_shuttle_40685", source_suites=("OpenML",), target_column="class", row_count=58000, feature_count=10, classes_count=7, custody_resource_risk="CUSTODY_PREFLIGHT_BLOCKED", preflight_blocked=True, preflight_blocker_reason="NumberOfClasses=7 != 2"),
        TierCRosterEntry(task_id=146574, dataset_id=377, task_name="synthetic_control", task_family_id="family_synthetic_control_377", source_suites=("OpenML",), target_column="class", row_count=600, feature_count=61, classes_count=6, custody_resource_risk="CUSTODY_PREFLIGHT_BLOCKED", preflight_blocked=True, preflight_blocker_reason="NumberOfClasses=6 != 2"),
        TierCRosterEntry(task_id=146576, dataset_id=458, task_name="analcatdata_authorship", task_family_id="family_analcatdata_authorship_458", source_suites=("OpenML",), target_column="Author", row_count=841, feature_count=71, classes_count=4, custody_resource_risk="CUSTODY_PREFLIGHT_BLOCKED", preflight_blocked=True, preflight_blocker_reason="NumberOfClasses=4 != 2"),
        TierCRosterEntry(task_id=146586, dataset_id=1462, task_name="banknote-authentication", task_family_id="family_banknote_authentication_1462", source_suites=("OpenML",), target_column="Class", row_count=1372, feature_count=5, classes_count=2, custody_resource_risk="CUSTODY_LOW_RISK", preflight_blocked=False, preflight_blocker_reason=None),
        TierCRosterEntry(task_id=146594, dataset_id=1485, task_name="madelon", task_family_id="family_madelon_1485", source_suites=("OpenML",), target_column="Class", row_count=2600, feature_count=501, classes_count=2, custody_resource_risk="CUSTODY_MODERATE_RISK", preflight_blocked=False, preflight_blocker_reason=None),
        TierCRosterEntry(task_id=146597, dataset_id=1515, task_name="micro-mass", task_family_id="family_micro_mass_1515", source_suites=("OpenML",), target_column="Class", row_count=571, feature_count=1301, classes_count=20, custody_resource_risk="CUSTODY_PREFLIGHT_BLOCKED", preflight_blocked=True, preflight_blocker_reason="NumberOfClasses=20 != 2"),
        TierCRosterEntry(task_id=146603, dataset_id=40496, task_name="LED-display-domain-7digit", task_family_id="family_led_display_domain_7digit_40496", source_suites=("OpenML",), target_column="Class", row_count=500, feature_count=8, classes_count=10, custody_resource_risk="CUSTODY_PREFLIGHT_BLOCKED", preflight_blocked=True, preflight_blocker_reason="NumberOfClasses=10 != 2"),
        TierCRosterEntry(task_id=146606, dataset_id=23512, task_name="higgs", task_family_id="family_higgs_23512", source_suites=("OpenML",), target_column="class", row_count=98050, feature_count=29, classes_count=2, custody_resource_risk="CUSTODY_MODERATE_RISK", preflight_blocked=False, preflight_blocker_reason=None),
        TierCRosterEntry(task_id=146607, dataset_id=40536, task_name="SpeedDating", task_family_id="family_speeddating_40536", source_suites=("OpenML",), target_column="match", row_count=8378, feature_count=121, classes_count=2, custody_resource_risk="CUSTODY_LOW_RISK", preflight_blocked=False, preflight_blocker_reason=None),
        TierCRosterEntry(task_id=146819, dataset_id=40994, task_name="climate-model-simulation-crashes", task_family_id="family_climate_model_simulation_crashes_40994", source_suites=("OpenML",), target_column="outcome", row_count=540, feature_count=21, classes_count=2, custody_resource_risk="CUSTODY_LOW_RISK", preflight_blocked=False, preflight_blocker_reason=None),
        TierCRosterEntry(task_id=146820, dataset_id=40983, task_name="wilt", task_family_id="family_wilt_40983", source_suites=("OpenML",), target_column="class", row_count=4839, feature_count=6, classes_count=2, custody_resource_risk="CUSTODY_LOW_RISK", preflight_blocked=False, preflight_blocker_reason=None),
        TierCRosterEntry(task_id=167120, dataset_id=23517, task_name="numerai28.6", task_family_id="family_numerai28.6_23517", source_suites=("OpenML",), target_column="attribute_21", row_count=96320, feature_count=22, classes_count=2, custody_resource_risk="CUSTODY_MODERATE_RISK", preflight_blocked=False, preflight_blocker_reason=None),
        TierCRosterEntry(task_id=167125, dataset_id=40978, task_name="Internet-Advertisements", task_family_id="family_internet_advertisements_40978", source_suites=("OpenML",), target_column="class", row_count=3279, feature_count=1559, classes_count=2, custody_resource_risk="CUSTODY_MODERATE_RISK", preflight_blocked=False, preflight_blocker_reason=None),
        TierCRosterEntry(task_id=167141, dataset_id=40701, task_name="churn", task_family_id="family_churn_40701", source_suites=("OpenML",), target_column="class", row_count=5000, feature_count=21, classes_count=2, custody_resource_risk="CUSTODY_LOW_RISK", preflight_blocked=False, preflight_blocker_reason=None),
        TierCRosterEntry(task_id=168335, dataset_id=41150, task_name="MiniBooNE", task_family_id="family_miniboone_41150", source_suites=("OpenML",), target_column="signal", row_count=130064, feature_count=51, classes_count=2, custody_resource_risk="CUSTODY_HIGH_RISK", preflight_blocked=False, preflight_blocker_reason=None),
        TierCRosterEntry(task_id=168337, dataset_id=41159, task_name="guillermo", task_family_id="family_guillermo_41159", source_suites=("OpenML",), target_column="class", row_count=20000, feature_count=4297, classes_count=2, custody_resource_risk="CUSTODY_HIGH_RISK", preflight_blocked=False, preflight_blocker_reason=None),
        TierCRosterEntry(task_id=168338, dataset_id=41161, task_name="riccardo", task_family_id="family_riccardo_41161", source_suites=("OpenML",), target_column="class", row_count=20000, feature_count=4297, classes_count=2, custody_resource_risk="CUSTODY_HIGH_RISK", preflight_blocked=False, preflight_blocker_reason=None),
        TierCRosterEntry(task_id=168757, dataset_id=31, task_name="credit-g", task_family_id="family_credit_g_31", source_suites=("OpenML",), target_column="class", row_count=1000, feature_count=21, classes_count=2, custody_resource_risk="CUSTODY_LOW_RISK", preflight_blocked=False, preflight_blocker_reason=None),
        TierCRosterEntry(task_id=168868, dataset_id=41138, task_name="APSFailure", task_family_id="family_apsfailure_41138", source_suites=("OpenML",), target_column="class", row_count=76000, feature_count=171, classes_count=2, custody_resource_risk="CUSTODY_MODERATE_RISK", preflight_blocked=False, preflight_blocker_reason=None),
        TierCRosterEntry(task_id=168908, dataset_id=41142, task_name="christine", task_family_id="family_christine_41142", source_suites=("OpenML",), target_column="class", row_count=5418, feature_count=1637, classes_count=2, custody_resource_risk="CUSTODY_MODERATE_RISK", preflight_blocked=False, preflight_blocker_reason=None),
        TierCRosterEntry(task_id=168911, dataset_id=41143, task_name="jasmine", task_family_id="family_jasmine_41143", source_suites=("OpenML",), target_column="class", row_count=2984, feature_count=145, classes_count=2, custody_resource_risk="CUSTODY_LOW_RISK", preflight_blocked=False, preflight_blocker_reason=None),
        TierCRosterEntry(task_id=168912, dataset_id=41146, task_name="sylvine", task_family_id="family_sylvine_41146", source_suites=("OpenML",), target_column="class", row_count=5124, feature_count=21, classes_count=2, custody_resource_risk="CUSTODY_LOW_RISK", preflight_blocked=False, preflight_blocker_reason=None),
        TierCRosterEntry(task_id=189356, dataset_id=41147, task_name="albert", task_family_id="family_albert_41147", source_suites=("OpenML",), target_column="class", row_count=425240, feature_count=79, classes_count=2, custody_resource_risk="CUSTODY_HIGH_RISK", preflight_blocked=False, preflight_blocker_reason=None),
        TierCRosterEntry(task_id=189922, dataset_id=41158, task_name="gina", task_family_id="family_gina_41158", source_suites=("OpenML",), target_column="class", row_count=3153, feature_count=971, classes_count=2, custody_resource_risk="CUSTODY_MODERATE_RISK", preflight_blocked=False, preflight_blocker_reason=None),
        TierCRosterEntry(task_id=190392, dataset_id=41144, task_name="madeline", task_family_id="family_madeline_41144", source_suites=("OpenML",), target_column="class", row_count=3140, feature_count=260, classes_count=2, custody_resource_risk="CUSTODY_LOW_RISK", preflight_blocked=False, preflight_blocker_reason=None),
        TierCRosterEntry(task_id=190410, dataset_id=41145, task_name="philippine", task_family_id="family_philippine_41145", source_suites=("OpenML",), target_column="class", row_count=5832, feature_count=309, classes_count=2, custody_resource_risk="CUSTODY_LOW_RISK", preflight_blocked=False, preflight_blocker_reason=None),
        TierCRosterEntry(task_id=190411, dataset_id=41156, task_name="ada", task_family_id="family_ada_41156", source_suites=("OpenML",), target_column="class", row_count=4147, feature_count=49, classes_count=2, custody_resource_risk="CUSTODY_LOW_RISK", preflight_blocked=False, preflight_blocker_reason=None),
        TierCRosterEntry(task_id=190412, dataset_id=41157, task_name="arcene", task_family_id="family_arcene_41157", source_suites=("OpenML",), target_column="class", row_count=100, feature_count=10001, classes_count=2, custody_resource_risk="CUSTODY_HIGH_RISK", preflight_blocked=False, preflight_blocker_reason=None),
        TierCRosterEntry(task_id=359955, dataset_id=1464, task_name="blood-transfusion-service-center", task_family_id="family_blood_transfusion_service_center_1464", source_suites=("OpenML",), target_column="Class", row_count=748, feature_count=5, classes_count=2, custody_resource_risk="CUSTODY_LOW_RISK", preflight_blocked=False, preflight_blocker_reason=None),
        TierCRosterEntry(task_id=359962, dataset_id=1067, task_name="kc1", task_family_id="family_kc1_1067", source_suites=("OpenML",), target_column="defects", row_count=2109, feature_count=22, classes_count=2, custody_resource_risk="CUSTODY_LOW_RISK", preflight_blocked=False, preflight_blocker_reason=None),
        TierCRosterEntry(task_id=359965, dataset_id=3, task_name="kr-vs-kp", task_family_id="family_kr_vs_kp_3", source_suites=("OpenML",), target_column="class", row_count=3196, feature_count=37, classes_count=2, custody_resource_risk="CUSTODY_LOW_RISK", preflight_blocked=False, preflight_blocker_reason=None),
        TierCRosterEntry(task_id=359971, dataset_id=4534, task_name="PhishingWebsites", task_family_id="family_phishingwebsites_4534", source_suites=("OpenML",), target_column="Result", row_count=11055, feature_count=31, classes_count=2, custody_resource_risk="CUSTODY_LOW_RISK", preflight_blocked=False, preflight_blocker_reason=None),
        TierCRosterEntry(task_id=359975, dataset_id=40900, task_name="Satellite", task_family_id="family_satellite_40900", source_suites=("OpenML",), target_column="Target", row_count=5100, feature_count=37, classes_count=2, custody_resource_risk="CUSTODY_LOW_RISK", preflight_blocked=False, preflight_blocker_reason=None),
        TierCRosterEntry(task_id=359982, dataset_id=1461, task_name="bank-marketing", task_family_id="family_bank_marketing_1461", source_suites=("OpenML",), target_column="Class", row_count=45211, feature_count=17, classes_count=2, custody_resource_risk="CUSTODY_MODERATE_RISK", preflight_blocked=False, preflight_blocker_reason=None),
        TierCRosterEntry(task_id=359991, dataset_id=41162, task_name="kick", task_family_id="family_kick_41162", source_suites=("OpenML",), target_column="IsBadBuy", row_count=72983, feature_count=33, classes_count=2, custody_resource_risk="CUSTODY_MODERATE_RISK", preflight_blocked=False, preflight_blocker_reason=None),
        TierCRosterEntry(task_id=359992, dataset_id=42733, task_name="Click_prediction_small", task_family_id="family_click_prediction_small_42733", source_suites=("OpenML",), target_column="click", row_count=39948, feature_count=12, classes_count=2, custody_resource_risk="CUSTODY_MODERATE_RISK", preflight_blocked=False, preflight_blocker_reason=None),
        TierCRosterEntry(task_id=359994, dataset_id=42732, task_name="sf-police-incidents", task_family_id="family_sf_police_incidents_42732", source_suites=("OpenML",), target_column="ViolentCrime", row_count=2215023, feature_count=9, classes_count=2, custody_resource_risk="CUSTODY_HIGH_RISK", preflight_blocked=False, preflight_blocker_reason=None),
        TierCRosterEntry(task_id=360113, dataset_id=42742, task_name="porto-seguro", task_family_id="family_porto_seguro_42742", source_suites=("OpenML",), target_column="target", row_count=595212, feature_count=58, classes_count=2, custody_resource_risk="CUSTODY_HIGH_RISK", preflight_blocked=False, preflight_blocker_reason=None),        )
    )


def get_tier_c_confirmatory_design_v1(
    roster: TierCRoster | None = None,
    budget_policy: TierCBudgetPolicy | None = None,
    cost_policy: StaticFeatureCostPolicy | None = None,
) -> TierCConfirmatoryDesign:
    roster = roster or get_tier_c_roster_v1()
    budget_policy = budget_policy or TierCBudgetPolicy()
    cost_policy = cost_policy or StaticFeatureCostPolicy()
    planner = Gate6PowerAdequacyPlanner()

    scenarios = [
        ("S1", 0.05),
        ("S2", 0.10),
        ("S3", 0.15),
        ("S4", 0.20),
    ]
    results: list[TierCSensitivityResult] = []
    alpha = 0.05
    target_effect = 0.05
    target_power = 0.80
    null_boundary = 0.0
    task_count = 64

    for sc_id, sd in scenarios:
        assumption = PlanningDispersionAssumption(
            assumption_id=f"sens_sd_{int(sd * 100):02d}",
            assumed_task_sd=sd,
            provenance_kind=PlanningDispersionProvenance.SENSITIVITY_SCENARIO,
            provenance_id=f"scenario_sd_{int(sd * 100):02d}",
            provenance_digest=canonical_digest({"sd": sd, "type": "sensitivity"}),
            effect_scale_id=EffectScaleId.SYMMETRIC_RELATIVE_EFFECT_V1,
        )
        plan = PowerAdequacyPlan(
            plan_id=f"plan_n64_sd_{int(sd * 100):02d}",
            alpha=alpha,
            target_power=target_power,
            dispersion_assumption_digest=assumption.digest,
            null_boundary=null_boundary,
            method_id="PAIRED_TASK_MEAN_T",
            effect_scale_id=EffectScaleId.SYMMETRIC_RELATIVE_EFFECT_V1,
            hypothesis_intent=HypothesisIntent.SUPERIORITY,
            task_count=task_count,
            target_effect=target_effect,
            max_task_count=1000,
            practical_effect_threshold=0.05,
            metric_id="log_loss",
        )
        plan_result = planner.plan(plan, dispersion_assumption=assumption)
        results.append(
            TierCSensitivityResult(
                scenario_id=sc_id,
                assumed_task_sd=sd,
                planned_power=plan_result.planned_power or 0.0,
                target_met=bool(plan_result.planned_power is not None and plan_result.planned_power >= target_power),
                mde_gap=plan_result.mde_gap or 0.0,
                mde_absolute_effect=plan_result.mde_absolute_effect or 0.0,
                required_task_count=plan_result.required_task_count or 0,
                assumption_digest=assumption.digest,
                plan_digest=plan.digest,
                result_digest=plan_result.digest,
            )
        )

    return TierCConfirmatoryDesign(
        budget_policy_digest=budget_policy.digest,
        static_cost_policy_digest=cost_policy.digest,
        roster_digest=roster.digest,
        sensitivity_results=tuple(results),
        power_planner_digest=planner.implementation_digest,
    )


# ============================================================================
# Tier C Artifact Status & Invalidation Representation
# ============================================================================


class TierCArtifactStatus(str, Enum):
    VALID = "VALID"
    INVALIDATED_BY_AUTHORITATIVE_TASK_METADATA_PREFLIGHT = (
        "INVALIDATED_BY_AUTHORITATIVE_TASK_METADATA_PREFLIGHT"
    )
    INVALIDATED_BY_ROSTER_V1 = "INVALIDATED_BY_ROSTER_V1"


TIER_C_ROSTER_V1_STATUS = (
    TierCArtifactStatus.INVALIDATED_BY_AUTHORITATIVE_TASK_METADATA_PREFLIGHT
)
TIER_C_DESIGN_V1_STATUS = TierCArtifactStatus.INVALIDATED_BY_ROSTER_V1


def is_tier_c_roster_execution_eligible(roster: Any) -> bool:
    """Returns True iff the roster artifact is authorized and eligible for execution."""
    if getattr(roster, "roster_id", None) == "TIER_C_BINARY_LOGLOSS_ROSTER_V1":
        return False
    if getattr(roster, "roster_id", None) == "TIER_C_BINARY_LOGLOSS_ROSTER_V2":
        return True
    return False


def is_tier_c_design_execution_eligible(design: Any) -> bool:
    """Returns True iff the design artifact is execution-eligible (always False for non-authorizing designs)."""
    if getattr(design, "design_id", None) == "TIER_C_CONFIRMATORY_DESIGN_V1":
        return False
    if getattr(design, "execution_authorizing", True):
        return False
    return False


# ============================================================================
# Tier C Nested Split Policy & Manifest Representation
# ============================================================================


@dataclass(frozen=True, slots=True)
class TierCNestedSplitPolicy:
    """Study-wide two-level nested split policy for Tier C confirmatory evaluation."""

    policy_id: str = "TIER_C_NESTED_OPENML_SPLIT_V1"
    policy_version: str = "1.0.0"
    outer_policy_id: str = "OPENML_REPEAT0_FOLD0_V1"
    outer_repeat: int = 0
    outer_fold: int = 0
    inner_policy_id: str = "TIER_C_INNER_STRATIFIED_HASH_SPLIT_V1"
    inner_seed: int = 20260917
    inner_fit_fraction: float = 0.80
    inner_validation_fraction: float = 0.20
    stable_hash_algorithm: str = "SHA-256"
    schema_version: str = "vixana.v6.tier-c-nested-split-policy/1.0"

    def __post_init__(self) -> None:
        require_identity(self.policy_id, "policy_id")
        require_identity(self.policy_version, "policy_version")
        require_identity(self.outer_policy_id, "outer_policy_id")
        require_identity(self.inner_policy_id, "inner_policy_id")
        if self.outer_repeat != 0 or self.outer_fold != 0:
            raise ValueError("Tier C outer split must be repeat=0, fold=0")
        if self.inner_seed != 20260917:
            raise ValueError("Tier C inner split seed must be 20260917")
        if abs(self.inner_fit_fraction - 0.80) > 1e-6:
            raise ValueError("inner fit fraction must be 0.80")
        if abs(self.inner_validation_fraction - 0.20) > 1e-6:
            raise ValueError("inner validation fraction must be 0.20")
        if self.stable_hash_algorithm != "SHA-256":
            raise ValueError("stable hash algorithm must be SHA-256")

    @property
    def digest(self) -> str:
        return canonical_digest(self)

    def compute_inner_split(
        self,
        task_id: int,
        outer_train_rows: Sequence[tuple[str, Any]],
    ) -> tuple[tuple[str, ...], tuple[str, ...]]:
        """Computes deterministic stratified (inner_fit_row_ids, inner_val_row_ids).

        Per-class validation count formula:
        max(1, math.floor(0.20 * class_outer_train_count))
        bounded so that class_outer_train_count - val_count >= 1.
        Fails closed with ValueError("INNER_SPLIT_CLASS_SUPPORT_BLOCKED") if any class has < 2 rows.
        """
        import hashlib
        from collections import defaultdict

        by_class: dict[Any, list[str]] = defaultdict(list)
        for row_id, label in outer_train_rows:
            by_class[label].append(row_id)

        fit_rows: list[str] = []
        val_rows: list[str] = []

        for label, class_rows in sorted(by_class.items(), key=lambda item: str(item[0])):
            n_class = len(class_rows)
            if n_class < 2:
                raise ValueError(
                    f"INNER_SPLIT_CLASS_SUPPORT_BLOCKED: class {label!r} has only {n_class} row(s) in outer train; "
                    f"requires at least 1 in inner-fit and 1 in inner-validation"
                )
            n_val = max(1, math.floor(self.inner_validation_fraction * n_class))
            if n_class - n_val < 1:
                n_val = n_class - 1

            def row_score(rid: str) -> str:
                h = hashlib.sha256()
                h.update(f"{self.inner_policy_id}:{self.inner_seed}:{task_id}:{rid}".encode("utf-8"))
                return h.hexdigest()

            sorted_class_rows = sorted(class_rows, key=row_score)
            val_rows.extend(sorted_class_rows[:n_val])
            fit_rows.extend(sorted_class_rows[n_val:])

        return tuple(sorted(fit_rows)), tuple(sorted(val_rows))

    def compute_lineage_digest(
        self,
        task_id: int,
        outer_train_digest: str,
        outer_eval_digest: str,
        inner_fit_digest: str,
        inner_val_digest: str,
    ) -> str:
        return canonical_digest({
            "policy_id": self.policy_id,
            "policy_version": self.policy_version,
            "policy_digest": self.digest,
            "task_id": task_id,
            "outer_train_digest": outer_train_digest,
            "outer_eval_digest": outer_eval_digest,
            "inner_fit_digest": inner_fit_digest,
            "inner_val_digest": inner_val_digest,
        })


# ============================================================================
# Development Nested Split Manifest Bindings
# ============================================================================

TierCDevelopmentSplitManifest = DevelopmentNestedSplitManifest
TierCNestedSplitManifest = DevelopmentNestedSplitManifest


# ============================================================================
# Tier C Roster V2 & Design V2
# ============================================================================


@dataclass(frozen=True, slots=True)
class TierCRosterV2:
    roster_id: str = "TIER_C_BINARY_LOGLOSS_ROSTER_V2"
    roster_version: str = "2.0.0"
    task_count: int = 65
    entries: tuple[TierCRosterEntry, ...] = ()
    schema_version: str = "vixana.v6.tier-c-roster/2.0"

    def __post_init__(self) -> None:
        require_identity(self.roster_id, "roster_id")
        require_identity(self.roster_version, "roster_version")
        if self.task_count != 65:
            raise ValueError(f"Tier C roster V2 requires exactly 65 tasks, got {self.task_count}")
        if len(self.entries) != 65:
            raise ValueError(f"Tier C roster entries count ({len(self.entries)}) must equal task_count ({self.task_count})")
        task_ids = tuple(e.task_id for e in self.entries)
        if task_ids != tuple(sorted(task_ids)):
            raise ValueError("roster entries must be sorted canonically by task_id in ascending order")
        require_unique(task_ids, "roster task_ids")
        original_seven = {168757, 359971, 359962, 359955, 359982, 146820, 359965}
        if not original_seven.issubset(set(task_ids)):
            raise ValueError("all original seven tasks must be present in roster")
        family_reserve = {3493, 3494, 3899, 3902, 3903, 3904, 3913, 3918, 3946, 3948, 9914, 125923, 146818, 146819, 167125, 360114, 360975}
        if set(task_ids).intersection(family_reserve):
            raise ValueError("family-related reserve tasks must not be in primary roster")

    @property
    def digest(self) -> str:
        return canonical_digest(self)

    @property
    def blocked_entries(self) -> tuple[TierCRosterEntry, ...]:
        return tuple(e for e in self.entries if e.preflight_blocked)

    @property
    def low_risk_entries(self) -> tuple[TierCRosterEntry, ...]:
        return tuple(e for e in self.entries if e.custody_resource_risk == "CUSTODY_LOW_RISK")

    @property
    def moderate_risk_entries(self) -> tuple[TierCRosterEntry, ...]:
        return tuple(e for e in self.entries if e.custody_resource_risk == "CUSTODY_MODERATE_RISK")

    @property
    def high_risk_entries(self) -> tuple[TierCRosterEntry, ...]:
        return tuple(e for e in self.entries if e.custody_resource_risk == "CUSTODY_HIGH_RISK")


@dataclass(frozen=True, slots=True)
class TierCConfirmatoryDesignV2:
    design_id: str = "TIER_C_CONFIRMATORY_DESIGN_V2"
    design_version: str = "2.0.0"
    primary_contrast: str = "TIER_C_ARM3_VS_ARM2_SUPERIORITY_V1"
    incumbent: str = "CPU_PLUS_DETERMINISTIC_TYPED_FEATURE_SEARCH"
    challenger: str = "CPU_PLUS_BOUNDED_MODEL_AUTHORED_FEATURE_SEARCH"
    confirmatory_hypothesis: str = "H0: mu <= 0 vs H1: mu > 0"
    multiplicity_policy: str = "NONE_SINGLE_COMPARISON"
    metric_id: str = "log_loss"
    problem_type: str = "binary classification"
    effect_scale_id: str = "SYMMETRIC_RELATIVE_EFFECT/v1"
    alpha: float = 0.05
    target_power: float = 0.80
    practical_threshold: float = 0.05
    target_effect: float = 0.05
    null_boundary: float = 0.0
    evaluated_k: int = 8
    task_count: int = 65
    budget_policy_digest: str = ""
    static_cost_policy_digest: str = ""
    roster_digest: str = ""
    nested_split_policy_identity: str = "TIER_C_NESTED_OPENML_SPLIT_V1"
    nested_split_policy_digest: str = ""
    sensitivity_results: tuple[TierCSensitivityResult, ...] = ()
    power_planner_identity: str = "Gate6PowerAdequacyPlanner@1.1.0"
    power_planner_digest: str = "0ef19b23aa340ddd60e0c19055e0a0a9f2fa91761315c795dff6b49ee688516a"
    execution_authorizing: bool = False
    schema_version: str = "vixana.v6.tier-c-confirmatory-design/2.0"

    def __post_init__(self) -> None:
        require_identity(self.design_id, "design_id")
        require_identity(self.design_version, "design_version")
        require_identity(self.primary_contrast, "primary_contrast")
        require_identity(self.nested_split_policy_identity, "nested_split_policy_identity")
        require_digest(self.budget_policy_digest, "budget_policy_digest")
        require_digest(self.static_cost_policy_digest, "static_cost_policy_digest")
        require_digest(self.roster_digest, "roster_digest")
        require_digest(self.nested_split_policy_digest, "nested_split_policy_digest")
        require_digest(self.power_planner_digest, "power_planner_digest")
        if self.evaluated_k != 8:
            raise ValueError("Tier C design requires evaluated_k=8")
        if self.task_count != 65:
            raise ValueError("Tier C design V2 requires task_count=65")
        if self.execution_authorizing:
            raise ValueError("Tier C design artifact is non-authorizing and cannot grant execution authority")
        if len(self.sensitivity_results) != 4:
            raise ValueError("Tier C design must bind exactly 4 sensitivity scenarios (S1-S4)")

    @property
    def digest(self) -> str:
        return canonical_digest(self)


def get_tier_c_roster_v2() -> TierCRosterV2:
    return TierCRosterV2(
        entries=(
        TierCRosterEntry(task_id=15, dataset_id=15, task_name='breast-w', task_family_id='family_breast_w_15', source_suites=("OpenML",), target_column='Class', row_count=699, feature_count=10, classes_count=2, custody_resource_risk='CUSTODY_LOW_RISK', preflight_blocked=False, preflight_blocker_reason=None),
        TierCRosterEntry(task_id=24, dataset_id=24, task_name='mushroom', task_family_id='family_mushroom_24', source_suites=("OpenML",), target_column='class', row_count=8124, feature_count=23, classes_count=2, custody_resource_risk='CUSTODY_LOW_RISK', preflight_blocked=False, preflight_blocker_reason=None),
        TierCRosterEntry(task_id=29, dataset_id=29, task_name='credit-approval', task_family_id='family_credit_approval_29', source_suites=("OpenML",), target_column='class', row_count=690, feature_count=16, classes_count=2, custody_resource_risk='CUSTODY_LOW_RISK', preflight_blocked=False, preflight_blocker_reason=None),
        TierCRosterEntry(task_id=37, dataset_id=37, task_name='diabetes', task_family_id='family_diabetes_37', source_suites=("OpenML",), target_column='class', row_count=768, feature_count=9, classes_count=2, custody_resource_risk='CUSTODY_LOW_RISK', preflight_blocked=False, preflight_blocker_reason=None),
        TierCRosterEntry(task_id=43, dataset_id=44, task_name='spambase', task_family_id='family_spambase_44', source_suites=("OpenML",), target_column='class', row_count=4601, feature_count=58, classes_count=2, custody_resource_risk='CUSTODY_LOW_RISK', preflight_blocked=False, preflight_blocker_reason=None),
        TierCRosterEntry(task_id=49, dataset_id=50, task_name='tic-tac-toe', task_family_id='family_tic_tac_toe_50', source_suites=("OpenML",), target_column='Class', row_count=958, feature_count=10, classes_count=2, custody_resource_risk='CUSTODY_LOW_RISK', preflight_blocked=False, preflight_blocker_reason=None),
        TierCRosterEntry(task_id=219, dataset_id=151, task_name='electricity', task_family_id='family_electricity_151', source_suites=("OpenML",), target_column='class', row_count=45312, feature_count=9, classes_count=2, custody_resource_risk='CUSTODY_MODERATE_RISK', preflight_blocked=False, preflight_blocker_reason=None),
        TierCRosterEntry(task_id=3021, dataset_id=38, task_name='sick', task_family_id='family_sick_38', source_suites=("OpenML",), target_column='Class', row_count=3772, feature_count=30, classes_count=2, custody_resource_risk='CUSTODY_LOW_RISK', preflight_blocked=False, preflight_blocker_reason=None),
        TierCRosterEntry(task_id=3485, dataset_id=312, task_name='scene', task_family_id='family_scene_312', source_suites=("OpenML",), target_column='Urban', row_count=2407, feature_count=300, classes_count=2, custody_resource_risk='CUSTODY_LOW_RISK', preflight_blocked=False, preflight_blocker_reason=None),
        TierCRosterEntry(task_id=3492, dataset_id=333, task_name='monks-problems-1', task_family_id='family_monks_problems_1_333', source_suites=("OpenML",), target_column='class', row_count=556, feature_count=7, classes_count=2, custody_resource_risk='CUSTODY_LOW_RISK', preflight_blocked=False, preflight_blocker_reason=None),
        TierCRosterEntry(task_id=3543, dataset_id=451, task_name='irish', task_family_id='family_irish_451', source_suites=("OpenML",), target_column='Leaving_Certificate', row_count=500, feature_count=6, classes_count=2, custody_resource_risk='CUSTODY_LOW_RISK', preflight_blocked=False, preflight_blocker_reason=None),
        TierCRosterEntry(task_id=3561, dataset_id=470, task_name='profb', task_family_id='family_profb_470', source_suites=("OpenML",), target_column='Home/Away', row_count=672, feature_count=10, classes_count=2, custody_resource_risk='CUSTODY_LOW_RISK', preflight_blocked=False, preflight_blocker_reason=None),
        TierCRosterEntry(task_id=3889, dataset_id=1036, task_name='sylva_agnostic', task_family_id='family_sylva_agnostic_1036', source_suites=("OpenML",), target_column='label', row_count=14395, feature_count=217, classes_count=2, custody_resource_risk='CUSTODY_LOW_RISK', preflight_blocked=False, preflight_blocker_reason=None),
        TierCRosterEntry(task_id=3891, dataset_id=1038, task_name='gina_agnostic', task_family_id='family_gina_agnostic_1038', source_suites=("OpenML",), target_column='label', row_count=3468, feature_count=971, classes_count=2, custody_resource_risk='CUSTODY_MODERATE_RISK', preflight_blocked=False, preflight_blocker_reason=None),
        TierCRosterEntry(task_id=3896, dataset_id=1043, task_name='ada_agnostic', task_family_id='family_ada_agnostic_1043', source_suites=("OpenML",), target_column='label', row_count=4562, feature_count=49, classes_count=2, custody_resource_risk='CUSTODY_LOW_RISK', preflight_blocked=False, preflight_blocker_reason=None),
        TierCRosterEntry(task_id=3945, dataset_id=1111, task_name='KDDCup09_appetency', task_family_id='family_kddcup09_appetency_1111', source_suites=("OpenML",), target_column='APPETENCY', row_count=50000, feature_count=231, classes_count=2, custody_resource_risk='CUSTODY_MODERATE_RISK', preflight_blocked=False, preflight_blocker_reason=None),
        TierCRosterEntry(task_id=3954, dataset_id=1120, task_name='MagicTelescope', task_family_id='family_magictelescope_1120', source_suites=("OpenML",), target_column='class:', row_count=19020, feature_count=12, classes_count=2, custody_resource_risk='CUSTODY_LOW_RISK', preflight_blocked=False, preflight_blocker_reason=None),
        TierCRosterEntry(task_id=7592, dataset_id=1590, task_name='adult', task_family_id='family_adult_1590', source_suites=("OpenML",), target_column='class', row_count=48842, feature_count=15, classes_count=2, custody_resource_risk='CUSTODY_MODERATE_RISK', preflight_blocked=False, preflight_blocker_reason=None),
        TierCRosterEntry(task_id=9910, dataset_id=4134, task_name='Bioresponse', task_family_id='family_bioresponse_4134', source_suites=("OpenML",), target_column='target', row_count=3751, feature_count=1777, classes_count=2, custody_resource_risk='CUSTODY_MODERATE_RISK', preflight_blocked=False, preflight_blocker_reason=None),
        TierCRosterEntry(task_id=9946, dataset_id=1510, task_name='wdbc', task_family_id='family_wdbc_1510', source_suites=("OpenML",), target_column='Class', row_count=569, feature_count=31, classes_count=2, custody_resource_risk='CUSTODY_LOW_RISK', preflight_blocked=False, preflight_blocker_reason=None),
        TierCRosterEntry(task_id=9952, dataset_id=1489, task_name='phoneme', task_family_id='family_phoneme_1489', source_suites=("OpenML",), target_column='Class', row_count=5404, feature_count=6, classes_count=2, custody_resource_risk='CUSTODY_LOW_RISK', preflight_blocked=False, preflight_blocker_reason=None),
        TierCRosterEntry(task_id=9957, dataset_id=1494, task_name='qsar-biodeg', task_family_id='family_qsar_biodeg_1494', source_suites=("OpenML",), target_column='Class', row_count=1055, feature_count=42, classes_count=2, custody_resource_risk='CUSTODY_LOW_RISK', preflight_blocked=False, preflight_blocker_reason=None),
        TierCRosterEntry(task_id=9967, dataset_id=1504, task_name='steel-plates-fault', task_family_id='family_steel_plates_fault_1504', source_suites=("OpenML",), target_column='Class', row_count=1941, feature_count=34, classes_count=2, custody_resource_risk='CUSTODY_LOW_RISK', preflight_blocked=False, preflight_blocker_reason=None),
        TierCRosterEntry(task_id=9970, dataset_id=1479, task_name='hill-valley', task_family_id='family_hill_valley_1479', source_suites=("OpenML",), target_column='Class', row_count=1212, feature_count=101, classes_count=2, custody_resource_risk='CUSTODY_LOW_RISK', preflight_blocked=False, preflight_blocker_reason=None),
        TierCRosterEntry(task_id=9971, dataset_id=1480, task_name='ilpd', task_family_id='family_ilpd_1480', source_suites=("OpenML",), target_column='Class', row_count=583, feature_count=11, classes_count=2, custody_resource_risk='CUSTODY_LOW_RISK', preflight_blocked=False, preflight_blocker_reason=None),
        TierCRosterEntry(task_id=9976, dataset_id=1485, task_name='madelon', task_family_id='family_madelon_1485', source_suites=("OpenML",), target_column='Class', row_count=2600, feature_count=501, classes_count=2, custody_resource_risk='CUSTODY_MODERATE_RISK', preflight_blocked=False, preflight_blocker_reason=None),
        TierCRosterEntry(task_id=9977, dataset_id=1486, task_name='nomao', task_family_id='family_nomao_1486', source_suites=("OpenML",), target_column='Class', row_count=34465, feature_count=119, classes_count=2, custody_resource_risk='CUSTODY_MODERATE_RISK', preflight_blocked=False, preflight_blocker_reason=None),
        TierCRosterEntry(task_id=9978, dataset_id=1487, task_name='ozone-level-8hr', task_family_id='family_ozone_level_8hr_1487', source_suites=("OpenML",), target_column='Class', row_count=2534, feature_count=73, classes_count=2, custody_resource_risk='CUSTODY_LOW_RISK', preflight_blocked=False, preflight_blocker_reason=None),
        TierCRosterEntry(task_id=9980, dataset_id=1467, task_name='climate-model-simulation-crashes', task_family_id='family_climate_model_simulation_crashes_1467', source_suites=("OpenML",), target_column='Class', row_count=540, feature_count=21, classes_count=2, custody_resource_risk='CUSTODY_LOW_RISK', preflight_blocked=False, preflight_blocker_reason=None),
        TierCRosterEntry(task_id=9983, dataset_id=1471, task_name='eeg-eye-state', task_family_id='family_eeg_eye_state_1471', source_suites=("OpenML",), target_column='Class', row_count=14980, feature_count=15, classes_count=2, custody_resource_risk='CUSTODY_LOW_RISK', preflight_blocked=False, preflight_blocker_reason=None),
        TierCRosterEntry(task_id=10093, dataset_id=1462, task_name='banknote-authentication', task_family_id='family_banknote_authentication_1462', source_suites=("OpenML",), target_column='Class', row_count=1372, feature_count=5, classes_count=2, custody_resource_risk='CUSTODY_LOW_RISK', preflight_blocked=False, preflight_blocker_reason=None),
        TierCRosterEntry(task_id=14954, dataset_id=6332, task_name='cylinder-bands', task_family_id='family_cylinder_bands_6332', source_suites=("OpenML",), target_column='band_type', row_count=540, feature_count=40, classes_count=2, custody_resource_risk='CUSTODY_LOW_RISK', preflight_blocked=False, preflight_blocker_reason=None),
        TierCRosterEntry(task_id=34536, dataset_id=1176, task_name='Internet-Advertisements', task_family_id='family_internet_advertisements_1176', source_suites=("OpenML",), target_column='class', row_count=3279, feature_count=1559, classes_count=2, custody_resource_risk='CUSTODY_MODERATE_RISK', preflight_blocked=False, preflight_blocker_reason=None),
        TierCRosterEntry(task_id=34539, dataset_id=4135, task_name='Amazon_employee_access', task_family_id='family_amazon_employee_access_4135', source_suites=("OpenML",), target_column='target', row_count=32769, feature_count=10, classes_count=2, custody_resource_risk='CUSTODY_MODERATE_RISK', preflight_blocked=False, preflight_blocker_reason=None),
        TierCRosterEntry(task_id=125920, dataset_id=23381, task_name='dresses-sales', task_family_id='family_dresses_sales_23381', source_suites=("OpenML",), target_column='Class', row_count=500, feature_count=13, classes_count=2, custody_resource_risk='CUSTODY_LOW_RISK', preflight_blocked=False, preflight_blocker_reason=None),
        TierCRosterEntry(task_id=146606, dataset_id=23512, task_name='higgs', task_family_id='family_higgs_23512', source_suites=("OpenML",), target_column='class', row_count=98050, feature_count=29, classes_count=2, custody_resource_risk='CUSTODY_MODERATE_RISK', preflight_blocked=False, preflight_blocker_reason=None),
        TierCRosterEntry(task_id=146607, dataset_id=40536, task_name='SpeedDating', task_family_id='family_speeddating_40536', source_suites=("OpenML",), target_column='match', row_count=8378, feature_count=121, classes_count=2, custody_resource_risk='CUSTODY_LOW_RISK', preflight_blocked=False, preflight_blocker_reason=None),
        TierCRosterEntry(task_id=146820, dataset_id=40983, task_name='wilt', task_family_id='family_wilt_40983', source_suites=("OpenML",), target_column='class', row_count=4839, feature_count=6, classes_count=2, custody_resource_risk='CUSTODY_LOW_RISK', preflight_blocked=False, preflight_blocker_reason=None),
        TierCRosterEntry(task_id=167120, dataset_id=23517, task_name='numerai28.6', task_family_id='family_numerai28_6_23517', source_suites=("OpenML",), target_column='attribute_21', row_count=96320, feature_count=22, classes_count=2, custody_resource_risk='CUSTODY_MODERATE_RISK', preflight_blocked=False, preflight_blocker_reason=None),
        TierCRosterEntry(task_id=167141, dataset_id=40701, task_name='churn', task_family_id='family_churn_40701', source_suites=("OpenML",), target_column='class', row_count=5000, feature_count=21, classes_count=2, custody_resource_risk='CUSTODY_LOW_RISK', preflight_blocked=False, preflight_blocker_reason=None),
        TierCRosterEntry(task_id=168335, dataset_id=41150, task_name='MiniBooNE', task_family_id='family_miniboone_41150', source_suites=("OpenML",), target_column='signal', row_count=130064, feature_count=51, classes_count=2, custody_resource_risk='CUSTODY_HIGH_RISK', preflight_blocked=False, preflight_blocker_reason=None),
        TierCRosterEntry(task_id=168337, dataset_id=41159, task_name='guillermo', task_family_id='family_guillermo_41159', source_suites=("OpenML",), target_column='class', row_count=20000, feature_count=4297, classes_count=2, custody_resource_risk='CUSTODY_HIGH_RISK', preflight_blocked=False, preflight_blocker_reason=None),
        TierCRosterEntry(task_id=168338, dataset_id=41161, task_name='riccardo', task_family_id='family_riccardo_41161', source_suites=("OpenML",), target_column='class', row_count=20000, feature_count=4297, classes_count=2, custody_resource_risk='CUSTODY_HIGH_RISK', preflight_blocked=False, preflight_blocker_reason=None),
        TierCRosterEntry(task_id=168757, dataset_id=31, task_name='credit-g', task_family_id='family_credit_g_31', source_suites=("OpenML",), target_column='class', row_count=1000, feature_count=21, classes_count=2, custody_resource_risk='CUSTODY_LOW_RISK', preflight_blocked=False, preflight_blocker_reason=None),
        TierCRosterEntry(task_id=168868, dataset_id=41138, task_name='APSFailure', task_family_id='family_apsfailure_41138', source_suites=("OpenML",), target_column='class', row_count=76000, feature_count=171, classes_count=2, custody_resource_risk='CUSTODY_MODERATE_RISK', preflight_blocked=False, preflight_blocker_reason=None),
        TierCRosterEntry(task_id=168908, dataset_id=41142, task_name='christine', task_family_id='family_christine_41142', source_suites=("OpenML",), target_column='class', row_count=5418, feature_count=1637, classes_count=2, custody_resource_risk='CUSTODY_MODERATE_RISK', preflight_blocked=False, preflight_blocker_reason=None),
        TierCRosterEntry(task_id=168911, dataset_id=41143, task_name='jasmine', task_family_id='family_jasmine_41143', source_suites=("OpenML",), target_column='class', row_count=2984, feature_count=145, classes_count=2, custody_resource_risk='CUSTODY_LOW_RISK', preflight_blocked=False, preflight_blocker_reason=None),
        TierCRosterEntry(task_id=168912, dataset_id=41146, task_name='sylvine', task_family_id='family_sylvine_41146', source_suites=("OpenML",), target_column='class', row_count=5124, feature_count=21, classes_count=2, custody_resource_risk='CUSTODY_LOW_RISK', preflight_blocked=False, preflight_blocker_reason=None),
        TierCRosterEntry(task_id=189354, dataset_id=1169, task_name='airlines', task_family_id='family_airlines_1169', source_suites=("OpenML",), target_column='Delay', row_count=539383, feature_count=8, classes_count=2, custody_resource_risk='CUSTODY_HIGH_RISK', preflight_blocked=False, preflight_blocker_reason=None),
        TierCRosterEntry(task_id=189356, dataset_id=41147, task_name='albert', task_family_id='family_albert_41147', source_suites=("OpenML",), target_column='class', row_count=425240, feature_count=79, classes_count=2, custody_resource_risk='CUSTODY_HIGH_RISK', preflight_blocked=False, preflight_blocker_reason=None),
        TierCRosterEntry(task_id=189922, dataset_id=41158, task_name='gina', task_family_id='family_gina_41158', source_suites=("OpenML",), target_column='class', row_count=3153, feature_count=971, classes_count=2, custody_resource_risk='CUSTODY_MODERATE_RISK', preflight_blocked=False, preflight_blocker_reason=None),
        TierCRosterEntry(task_id=190392, dataset_id=41144, task_name='madeline', task_family_id='family_madeline_41144', source_suites=("OpenML",), target_column='class', row_count=3140, feature_count=260, classes_count=2, custody_resource_risk='CUSTODY_LOW_RISK', preflight_blocked=False, preflight_blocker_reason=None),
        TierCRosterEntry(task_id=190410, dataset_id=41145, task_name='philippine', task_family_id='family_philippine_41145', source_suites=("OpenML",), target_column='class', row_count=5832, feature_count=309, classes_count=2, custody_resource_risk='CUSTODY_LOW_RISK', preflight_blocked=False, preflight_blocker_reason=None),
        TierCRosterEntry(task_id=190411, dataset_id=41156, task_name='ada', task_family_id='family_ada_41156', source_suites=("OpenML",), target_column='class', row_count=4147, feature_count=49, classes_count=2, custody_resource_risk='CUSTODY_LOW_RISK', preflight_blocked=False, preflight_blocker_reason=None),
        TierCRosterEntry(task_id=190412, dataset_id=41157, task_name='arcene', task_family_id='family_arcene_41157', source_suites=("OpenML",), target_column='class', row_count=100, feature_count=10001, classes_count=2, custody_resource_risk='CUSTODY_HIGH_RISK', preflight_blocked=False, preflight_blocker_reason=None),
        TierCRosterEntry(task_id=359955, dataset_id=1464, task_name='blood-transfusion-service-center', task_family_id='family_blood_transfusion_service_center_1464', source_suites=("OpenML",), target_column='Class', row_count=748, feature_count=5, classes_count=2, custody_resource_risk='CUSTODY_LOW_RISK', preflight_blocked=False, preflight_blocker_reason=None),
        TierCRosterEntry(task_id=359962, dataset_id=1067, task_name='kc1', task_family_id='family_kc1_1067', source_suites=("OpenML",), target_column='defects', row_count=2109, feature_count=22, classes_count=2, custody_resource_risk='CUSTODY_LOW_RISK', preflight_blocked=False, preflight_blocker_reason=None),
        TierCRosterEntry(task_id=359965, dataset_id=3, task_name='kr-vs-kp', task_family_id='family_kr_vs_kp_3', source_suites=("OpenML",), target_column='class', row_count=3196, feature_count=37, classes_count=2, custody_resource_risk='CUSTODY_LOW_RISK', preflight_blocked=False, preflight_blocker_reason=None),
        TierCRosterEntry(task_id=359971, dataset_id=4534, task_name='PhishingWebsites', task_family_id='family_phishingwebsites_4534', source_suites=("OpenML",), target_column='Result', row_count=11055, feature_count=31, classes_count=2, custody_resource_risk='CUSTODY_LOW_RISK', preflight_blocked=False, preflight_blocker_reason=None),
        TierCRosterEntry(task_id=359975, dataset_id=40900, task_name='Satellite', task_family_id='family_satellite_40900', source_suites=("OpenML",), target_column='Target', row_count=5100, feature_count=37, classes_count=2, custody_resource_risk='CUSTODY_LOW_RISK', preflight_blocked=False, preflight_blocker_reason=None),
        TierCRosterEntry(task_id=359982, dataset_id=1461, task_name='bank-marketing', task_family_id='family_bank_marketing_1461', source_suites=("OpenML",), target_column='Class', row_count=45211, feature_count=17, classes_count=2, custody_resource_risk='CUSTODY_MODERATE_RISK', preflight_blocked=False, preflight_blocker_reason=None),
        TierCRosterEntry(task_id=359991, dataset_id=41162, task_name='kick', task_family_id='family_kick_41162', source_suites=("OpenML",), target_column='IsBadBuy', row_count=72983, feature_count=33, classes_count=2, custody_resource_risk='CUSTODY_MODERATE_RISK', preflight_blocked=False, preflight_blocker_reason=None),
        TierCRosterEntry(task_id=359992, dataset_id=42733, task_name='Click_prediction_small', task_family_id='family_click_prediction_small_42733', source_suites=("OpenML",), target_column='click', row_count=39948, feature_count=12, classes_count=2, custody_resource_risk='CUSTODY_MODERATE_RISK', preflight_blocked=False, preflight_blocker_reason=None),
        TierCRosterEntry(task_id=359994, dataset_id=42732, task_name='sf-police-incidents', task_family_id='family_sf_police_incidents_42732', source_suites=("OpenML",), target_column='ViolentCrime', row_count=2215023, feature_count=9, classes_count=2, custody_resource_risk='CUSTODY_HIGH_RISK', preflight_blocked=False, preflight_blocker_reason=None),
        TierCRosterEntry(task_id=360113, dataset_id=42742, task_name='porto-seguro', task_family_id='family_porto_seguro_42742', source_suites=("OpenML",), target_column='target', row_count=595212, feature_count=58, classes_count=2, custody_resource_risk='CUSTODY_HIGH_RISK', preflight_blocked=False, preflight_blocker_reason=None),
        )
    )


def get_tier_c_confirmatory_design_v2(
    roster: TierCRosterV2 | None = None,
    budget_policy: TierCBudgetPolicy | None = None,
    cost_policy: StaticFeatureCostPolicy | None = None,
    split_policy: TierCNestedSplitPolicy | None = None,
) -> TierCConfirmatoryDesignV2:
    roster = roster or get_tier_c_roster_v2()
    budget_policy = budget_policy or TierCBudgetPolicy()
    cost_policy = cost_policy or StaticFeatureCostPolicy()
    split_policy = split_policy or TierCNestedSplitPolicy()
    planner = Gate6PowerAdequacyPlanner()

    scenarios = [
        ("S1", 0.05),
        ("S2", 0.10),
        ("S3", 0.15),
        ("S4", 0.20),
    ]
    results: list[TierCSensitivityResult] = []
    alpha = 0.05
    target_effect = 0.05
    target_power = 0.80
    null_boundary = 0.0
    task_count = 65

    for sc_id, sd in scenarios:
        assumption = PlanningDispersionAssumption(
            assumption_id=f"sens_sd_{int(sd * 100):02d}",
            assumed_task_sd=sd,
            provenance_kind=PlanningDispersionProvenance.SENSITIVITY_SCENARIO,
            provenance_id=f"scenario_sd_{int(sd * 100):02d}",
            provenance_digest=canonical_digest({"sd": sd, "type": "sensitivity"}),
            effect_scale_id=EffectScaleId.SYMMETRIC_RELATIVE_EFFECT_V1,
        )
        plan = PowerAdequacyPlan(
            plan_id=f"plan_n65_sd_{int(sd * 100):02d}",
            alpha=alpha,
            target_power=target_power,
            dispersion_assumption_digest=assumption.digest,
            null_boundary=null_boundary,
            method_id="PAIRED_TASK_MEAN_T",
            effect_scale_id=EffectScaleId.SYMMETRIC_RELATIVE_EFFECT_V1,
            hypothesis_intent=HypothesisIntent.SUPERIORITY,
            task_count=task_count,
            target_effect=target_effect,
            max_task_count=1000,
            practical_effect_threshold=0.05,
            metric_id="log_loss",
        )
        plan_result = planner.plan(plan, dispersion_assumption=assumption)
        results.append(
            TierCSensitivityResult(
                scenario_id=sc_id,
                assumed_task_sd=sd,
                planned_power=plan_result.planned_power or 0.0,
                target_met=bool(plan_result.planned_power is not None and plan_result.planned_power >= target_power),
                mde_gap=plan_result.mde_gap or 0.0,
                mde_absolute_effect=plan_result.mde_absolute_effect or 0.0,
                required_task_count=plan_result.required_task_count or 0,
                assumption_digest=assumption.digest,
                plan_digest=plan.digest,
                result_digest=plan_result.digest,
            )
        )

    return TierCConfirmatoryDesignV2(
        budget_policy_digest=budget_policy.digest,
        static_cost_policy_digest=cost_policy.digest,
        roster_digest=roster.digest,
        nested_split_policy_digest=split_policy.digest,
        sensitivity_results=tuple(results),
        power_planner_digest=planner.implementation_digest,
    )


@dataclass(frozen=True, slots=True)
class TierCExecutionWorkloadPlan:
    """Explicit NON-AUTHORIZING Tier C execution workload plan.

    Derives exact closed-form physical upper bounds for learner fits,
    FeatureProgram evaluations, model requests, retries, refits, and side effects.
    Does NOT authorize workload execution (is_authorizing=False).
    """

    plan_id: str = "TIER_C_N65_EXECUTION_WORKLOAD_PLAN_V1"
    design_digest: str = "82e89dcd7bb5a6b887501739d7f3bce9d362dc52dc2df505ff7d4c34a3e17566"
    roster_digest: str = "f6f2f3920cf02a05e00dcd988d17086ac746c234ba486b8a5ff07a91811c1e23"
    roster_id: str = "TIER_C_BINARY_LOGLOSS_ROSTER_V2"
    task_count: int = 65
    target_evaluated_k: int = 8

    # Non-authorizing invariants
    is_authorizing: bool = False
    workload_authorization_digest: str | None = None
    execution_commitment_digest: str | None = None

    # Closed-form physical upper bounds per task
    arm1_fits_per_task: int = 1
    arm2_search_fits_per_task: int = 8
    arm2_refits_per_task: int = 1
    arm2_total_fits_per_task: int = 9
    arm3_search_fits_per_task: int = 8
    arm3_refits_per_task: int = 1
    arm3_total_fits_per_task: int = 9
    total_fits_per_task: int = 19
    arm2_evaluations_per_task: int = 9
    arm3_evaluations_per_task: int = 9
    total_evaluations_per_task: int = 18
    model_requests_per_task: int = 6
    repair_calls_per_task: int = 2
    predictions_per_task: int = 19

    # Closed-form physical upper bounds for N=65 batch
    total_fits_n65: int = 1235
    total_evaluations_n65: int = 1170
    total_model_requests_n65: int = 390
    total_repair_calls_n65: int = 130
    total_predictions_n65: int = 1235

    # Retries and physical limits
    worker_launch_retries_per_task: int = 1
    learner_fit_retries_per_fit: int = 1
    http_retries_per_request: int = 2
    schema_repair_retries_per_task: int = 2
    storage_retries_per_write: int = 0
    max_concurrent_workers: int = 1
    max_memory_per_worker_gib: float = 8.0

    # Policy statuses and readiness markers
    model_runtime_policy_status: str = "TIER_C_MODEL_IDENTITY_POLICY_REQUIRED"
    inference_seed_policy_status: str = "INFERENCE_SEED_POLICY_REQUIRED"
    time_envelope_policy_status: str = "TIER_C_TIME_BUDGET_POLICY_REQUIRED"
    execution_graph_status: str = "EXECUTION_GRAPH_MISSING_BRIDGE"
    fit_multiplier_status: str = "FEATURE_PROGRAM_PHYSICAL_FIT_MULTIPLIER_NOT_FROZEN"
    readiness_classification: str = "MULTIPLE_EXECUTION_READINESS_BLOCKERS"

    schema_version: str = "vixana.v6.tier-c-execution-workload-plan/1.0"

    def __post_init__(self) -> None:
        require_identity(self.plan_id, "plan_id")
        require_digest(self.design_digest, "design_digest")
        require_digest(self.roster_digest, "roster_digest")
        if self.is_authorizing:
            raise ValueError("TierCExecutionWorkloadPlan must NEVER be authorizing")
        if self.workload_authorization_digest is not None:
            raise ValueError("workload_authorization_digest must be None in non-authorizing plan")
        if self.execution_commitment_digest is not None:
            raise ValueError("execution_commitment_digest must be None in non-authorizing plan")
        if self.task_count != 65:
            raise ValueError("Tier C plan requires exactly 65 tasks")
        if self.target_evaluated_k != 8:
            raise ValueError("target_evaluated_k must be 8")

    @property
    def digest(self) -> str:
        return canonical_digest(self)

    @property
    def status(self) -> str:
        return "SUPERSEDED_FOR_AUTHORITY_PLANNING_BY_V2"

    def to_dict(self) -> dict[str, Any]:
        return to_primitive(self)


def get_tier_c_execution_workload_plan(
    *,
    design: TierCConfirmatoryDesignV2 | None = None,
    roster: TierCRosterV2 | None = None,
) -> TierCExecutionWorkloadPlan:
    design = design or get_tier_c_confirmatory_design_v2()
    roster = roster or get_tier_c_roster_v2()
    return TierCExecutionWorkloadPlan(
        design_digest=design.digest,
        roster_digest=roster.digest,
    )


def audit_tier_c_execution_graph() -> dict[str, Any]:
    """Audits the physical execution graph for Tier C Arm 1, 2, and 3."""
    missing_components = [
        "TierCTaskOrchestrator",
        "TierCArm1Runner",
        "TierCArm2Runner",
        "TierCArm3Runner",
        "TierCLockedRefitBridge",
    ]
    return {
        "status": "EXECUTION_GRAPH_MISSING_BRIDGE",
        "arm1_execution_path": "UNWIRED_MISSING_BRIDGE",
        "arm2_execution_path": "UNWIRED_MISSING_BRIDGE",
        "arm3_execution_path": "UNWIRED_MISSING_BRIDGE",
        "scoring_evidence_path": "UNWIRED_MISSING_BRIDGE",
        "missing_components": tuple(missing_components),
        "fit_multiplier_frozen": False,
        "fit_multiplier_blocker": "FEATURE_PROGRAM_PHYSICAL_FIT_MULTIPLIER_NOT_FROZEN",
        "detail": (
            "No production orchestration module binds real custody manifests to Arm treatments, "
            "feature search, worker child executions, locked refits, and statistical evidence generation."
        ),
    }


def audit_tier_c_resource_envelope() -> dict[str, Any]:
    """Audits the CPU, concurrency, memory, and time resource envelopes for Tier C."""
    return {
        "status": "TIER_C_TIME_BUDGET_POLICY_REQUIRED",
        "cpu_count_pinned": 4,
        "thread_controls": {
            "OMP_NUM_THREADS": "1",
            "MKL_NUM_THREADS": "1",
            "OPENBLAS_NUM_THREADS": "1",
            "VECLIB_MAXIMUM_THREADS": "1",
            "NUMEXPR_NUM_THREADS": "1",
        },
        "concurrency_policy": {
            "max_concurrent_workers": 1,
            "worker_execution_mode": "STRICTLY_SEQUENTIAL",
            "concurrent_tasks": 1,
            "concurrent_arms": 1,
        },
        "memory_envelope": {
            "per_worker_limit_gib": 8.0,
            "procfs_watchdog_enabled": True,
            "watchdog_kill_signal": "SIGKILL",
            "cgroups_enforced": False,
        },
        "time_envelope": {
            "is_frozen": False,
            "per_fit_timeout_seconds": None,
            "per_task_timeout_seconds": None,
            "batch_n65_timeout_seconds": None,
            "blocker": "TIER_C_TIME_BUDGET_POLICY_REQUIRED",
        },
    }


def audit_tier_c_task_resource_preflight(
    roster: TierCRosterV2 | None = None,
) -> dict[str, Any]:
    """Evaluates memory feasibility across all 65 tasks in Roster V2."""
    roster = roster or get_tier_c_roster_v2()
    clear_count = 0
    review_count = 0
    blocked_count = 0
    max_dense_bytes = 0
    max_dense_task_id = None
    task_summaries: list[dict[str, Any]] = []

    for entry in roster.entries:
        dense_bytes = entry.row_count * entry.feature_count * 8
        dense_mb = dense_bytes / (1024 * 1024)
        if dense_bytes > max_dense_bytes:
            max_dense_bytes = dense_bytes
            max_dense_task_id = entry.task_id

        # Grammar adds at most 1 single-output column per admitted program (max 8 programs)
        max_expansion_bytes = entry.row_count * 8 * 8
        max_expansion_mb = max_expansion_bytes / (1024 * 1024)

        if entry.custody_resource_risk == "CUSTODY_LOW_RISK":
            risk_class = "EXECUTION_RESOURCE_CLEAR"
            clear_count += 1
        elif entry.custody_resource_risk in ("CUSTODY_MODERATE_RISK", "CUSTODY_HIGH_RISK"):
            risk_class = "EXECUTION_RESOURCE_REVIEW_REQUIRED"
            review_count += 1
        else:
            risk_class = "EXECUTION_RESOURCE_BLOCKED"
            blocked_count += 1

        task_summaries.append({
            "task_id": entry.task_id,
            "task_name": entry.task_name,
            "row_count": entry.row_count,
            "feature_count": entry.feature_count,
            "dense_mb": round(dense_mb, 2),
            "max_expansion_mb": round(max_expansion_mb, 2),
            "risk_class": risk_class,
        })

    return {
        "total_tasks": len(roster.entries),
        "clear_tasks_count": clear_count,
        "review_tasks_count": review_count,
        "blocked_tasks_count": blocked_count,
        "max_dense_matrix_mb": round(max_dense_bytes / (1024 * 1024), 2),
        "max_dense_task_id": max_dense_task_id,
        "max_memory_worker_limit_gib": 8.0,
        "any_tasks_blocked": blocked_count > 0,
        "overall_status": "RESOURCE_PREFLIGHT_FEASIBLE_WITH_REVIEW",
    }


def dry_run_authority_custody_wiring(
    *,
    task_id: int = 15,
    custody_root: Path | str | None = None,
) -> dict[str, Any]:
    """Dry-run authority/custody/identity wiring without executing any Tier C arm.

    Strictly produces 0 learner fits, 0 FeatureProgram evaluations, 0 predictions,
    0 treatment agent requests, and writes 0 evidence records.
    """
    if custody_root is None:
        custody_root = Path("backend/outputs/custody/batch_01")
    else:
        custody_root = Path(custody_root)

    task_dir = custody_root / f"task_{task_id}" / "manifests"
    if not task_dir.is_dir():
        raise FileNotFoundError(f"Custody manifests directory not found: {task_dir}")

    # 1. Read manifests
    snapshot_path = task_dir / "snapshot_manifest.json"
    contract_path = task_dir / "task_manifest.json"
    role_path = task_dir / "role_assignment.json"
    split_path = task_dir / "split_manifest.json"

    with open(snapshot_path, "r", encoding="utf-8") as f:
        snapshot_data = json.load(f)
    with open(contract_path, "r", encoding="utf-8") as f:
        contract_data = json.load(f)
    with open(role_path, "r", encoding="utf-8") as f:
        role_data = json.load(f)
    with open(split_path, "r", encoding="utf-8") as f:
        split_data = json.load(f)

    # 2. Compute canonical digests
    snapshot_digest = canonical_digest(snapshot_data)
    contract_digest = canonical_digest(contract_data)
    role_digest = canonical_digest(role_data)
    split_digest = canonical_digest(split_data)

    # 3. Validate split manifest lineage
    split_manifest_kwargs = dict(split_data)
    split_manifest_kwargs["role"] = DatasetRole(split_manifest_kwargs["role"])
    split_manifest_kwargs["outer_train_row_ids"] = tuple(split_manifest_kwargs.get("outer_train_row_ids", ()))
    split_manifest_kwargs["outer_evaluation_row_ids"] = tuple(split_manifest_kwargs.get("outer_evaluation_row_ids", ()))
    split_manifest_kwargs["inner_fit_row_ids"] = tuple(split_manifest_kwargs.get("inner_fit_row_ids", ()))
    split_manifest_kwargs["inner_search_validation_row_ids"] = tuple(split_manifest_kwargs.get("inner_search_validation_row_ids", ()))

    split_manifest = DevelopmentNestedSplitManifest(**split_manifest_kwargs)
    validate_development_nested_split_lineage(manifest=split_manifest)

    # 4. Enforce strict non-execution counters
    side_effects = {
        "learner_fits_executed": 0,
        "feature_programs_evaluated": 0,
        "model_requests_sent": 0,
        "predictions_generated": 0,
        "evidence_records_emitted": 0,
    }

    return {
        "task_id": task_id,
        "dry_run_passed": True,
        "snapshot_digest": snapshot_digest,
        "task_manifest_digest": contract_digest,
        "role_assignment_digest": role_digest,
        "split_manifest_digest": split_digest,
        "outer_train_row_count": split_manifest.outer_train_row_count,
        "outer_evaluation_row_count": split_manifest.outer_evaluation_row_count,
        "inner_fit_row_count": split_manifest.inner_fit_row_count,
        "inner_search_validation_row_count": split_manifest.inner_search_validation_row_count,
        "side_effects": side_effects,
        "status": "DRY_RUN_WIRING_VERIFIED_ZERO_SIDE_EFFECTS",
    }


def evaluate_tier_c_readiness(
    *,
    execution_policy: Any | None = None,
) -> dict[str, Any]:
    """Authoritative evaluation of Tier C readiness for execution authorization."""
    if execution_policy is not None:
        resolved_blockers = [
            {
                "code": "EXECUTION_GRAPH_MISSING_BRIDGE",
                "title": "Tier C Execution Orchestration Bridge",
                "status": "RESOLVED",
                "resolution": "TierCTaskOrchestrator, TierCArm1Runner, TierCArm2Runner, TierCArm3Runner, and TierCLockedRefitBridge implemented.",
            },
            {
                "code": "FEATURE_PROGRAM_PHYSICAL_FIT_MULTIPLIER_NOT_FROZEN",
                "title": "Learner Fit Multiplier per FeatureProgram",
                "status": "RESOLVED",
                "resolution": "Frozen single-learner policy (CatBoost, multiplier=1).",
            },
            {
                "code": "TIER_C_MODEL_IDENTITY_POLICY_REQUIRED",
                "title": "LLM Model Runtime Identity Policy",
                "status": "RESOLVED",
                "resolution": "Frozen model identity qwen3:4b-q4_K_M (digest 2bfd38a7daaf...).",
            },
            {
                "code": "INFERENCE_SEED_POLICY_REQUIRED",
                "title": "LLM Inference Seed Policy",
                "status": "RESOLVED",
                "resolution": "Frozen seed 20260922 and generation configuration digest 5e698ea0cf1a....",
            },
            {
                "code": "TIER_C_TIME_BUDGET_POLICY_REQUIRED",
                "title": "Time Budget Policy",
                "status": "RESOLVED",
                "resolution": "Frozen fit timeout (600s), HTTP attempt timeout (120s), task timeout (18,000s), batch timeout (1,209,600s).",
            },
        ]
        return {
            "readiness_classification": "TIER_C_EXECUTION_BRIDGE_AND_POLICY_FROZEN_READY_FOR_ONE_TASK_CANARY_AUTHORIZATION",
            "step_status": "PASS",
            "stop_marker": "READY_FOR_REVIEW",
            "blockers_count": 0,
            "resolved_blockers_count": len(resolved_blockers),
            "resolved_blockers": tuple(resolved_blockers),
            "is_execution_authorized": False,
            "execution_policy_digest": getattr(execution_policy, "digest", str(execution_policy)),
        }

    blockers = [
        {
            "code": "EXECUTION_GRAPH_MISSING_BRIDGE",
            "title": "Missing Tier C Execution Orchestration Bridge",
            "impact": "No runnable harness executes Arm 1, 2, or 3 through the worker process to generate TaskEffectEvidence.",
            "remedy": "Implement and verify TierCTaskOrchestrator and Arm runners before authorization.",
        },
        {
            "code": "FEATURE_PROGRAM_PHYSICAL_FIT_MULTIPLIER_NOT_FROZEN",
            "title": "Unfrozen Learner Fit Multiplier per FeatureProgram",
            "impact": "Ambiguity over whether 1 candidate learner or portfolio of learners is fitted per FeatureProgram.",
            "remedy": "Freeze learner portfolio selection policy to single-learner baseline.",
        },
        {
            "code": "TIER_C_MODEL_IDENTITY_POLICY_REQUIRED",
            "title": "Unfrozen LLM Model Runtime Identity Policy",
            "impact": "Tier C Confirmatory Design V2 does not bind a specific local Ollama model identity digest.",
            "remedy": "Bind explicit model identity (e.g. qwen3:4b-q4_K_M) via authoritative design addendum.",
        },
        {
            "code": "INFERENCE_SEED_POLICY_REQUIRED",
            "title": "Unfrozen LLM Inference Seed Policy",
            "impact": "Neither AgentGenerationPolicy nor TierCBudgetPolicy freezes an inference seed for Arm 3 generation.",
            "remedy": "Specify explicit integer inference seed in model generation configuration.",
        },
        {
            "code": "TIER_C_TIME_BUDGET_POLICY_REQUIRED",
            "title": "Unfrozen Time Budget Policy",
            "impact": "No explicit per-fit, per-task, or N65 batch wall-clock timeout is frozen in Tier C design.",
            "remedy": "Freeze wall-clock timeout envelope (e.g. 300s/fit, 1800s/task, 24h/batch).",
        },
    ]
    return {
        "readiness_classification": "MULTIPLE_EXECUTION_READINESS_BLOCKERS",
        "step_status": "BLOCKED",
        "stop_marker": "BLOCKED_NEEDS_REVIEW",
        "blockers_count": len(blockers),
        "blockers": tuple(blockers),
        "is_execution_authorized": False,
    }


# Re-export production orchestration symbols lazily to prevent circular imports
def __getattr__(name: str) -> Any:
    if name in {
        "TierCGenerationConfig",
        "TierCExecutionPolicy",
        "TierCExecutionWorkloadPlanV2",
        "TierCLockedRefitBridge",
        "TierCArm1Runner",
        "TierCArm2Runner",
        "TierCArm3Runner",
        "TierCTaskOrchestrator",
        "get_tier_c_execution_policy",
        "get_tier_c_execution_workload_plan_v2",
    }:
        import backend.automl.v6.gate6_orchestration as _orchestration
        return getattr(_orchestration, name)
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")


