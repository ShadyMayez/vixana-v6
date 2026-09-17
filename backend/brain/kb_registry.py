"""
Vixana Brain V2 knowledge base registry.

This module discovers and routes KB method/source cards for Brain V2.

KB cards are advisory only.
They must never train models, promote models, export models, mutate
BestModelKeeper, overwrite scores, or directly trigger Stage 3.

A selected KB card can only suggest:
- method guidance
- tool candidates
- warnings
- hypotheses
- validation checks
- recovery actions
- supervisor review requests
"""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from pathlib import Path
from typing import Any, Dict, Iterable, List, Mapping, Optional

from backend.brain.messages import StageName, to_json_safe, utc_now_iso


JsonDict = Dict[str, Any]


class KBCardType(str, Enum):
    """Types of KB cards."""

    METHOD_CARD = "method_card"
    SOURCE_CARD = "source_card"


class KBCategory(str, Enum):
    """Brain V2 KB categories."""

    TARGET_SEMANTICS = "target_semantics"
    LEAKAGE = "leakage"
    VALIDATION = "validation"
    MISSINGNESS = "missingness"
    CATEGORICAL_ENCODING = "categorical_encoding"
    FEATURE_ENGINEERING = "feature_engineering"
    MODELING = "modeling"
    HPO = "hpo"
    IMBALANCE = "imbalance"
    ENSEMBLE = "ensemble"
    CALIBRATION = "calibration"
    ADVANCED_LAB = "advanced_lab"
    SEARCH = "search"
    REPORTING = "reporting"
    SAFETY = "safety"
    RECOVERY = "recovery"


class KBDecision(str, Enum):
    """KB routing decision."""

    SELECT = "select"
    SKIP = "skip"
    DEFER = "defer"


class KBSkipReason(str, Enum):
    """Reason a KB card was skipped."""

    NOT_RELEVANT = "not_relevant"
    INSUFFICIENT_EVIDENCE = "insufficient_evidence"
    STAGE_LOCKED = "stage_locked"
    FILE_MISSING = "file_missing"
    PARSE_FAILED = "parse_failed"
    PRIVACY_BLOCKED = "privacy_blocked"


@dataclass(frozen=True)
class KBCardSpec:
    """Static KB card metadata."""

    card_id: str
    title: str
    card_type: KBCardType
    category: KBCategory
    stage: StageName
    description: str
    file_name: str
    triggers: List[str] = field(default_factory=list)
    mapped_tools: List[str] = field(default_factory=list)
    mapped_skills: List[str] = field(default_factory=list)
    guidance_points: List[str] = field(default_factory=list)
    risk_flags: List[str] = field(default_factory=list)
    requires_stage_3_unlocked: bool = False
    requires_privacy_safe_context: bool = True
    source_path: Optional[str] = None
    loaded_from_file: bool = False
    metadata: JsonDict = field(default_factory=dict)

    def to_dict(self) -> JsonDict:
        return to_json_safe(self)


@dataclass(frozen=True)
class KBRouteDecision:
    """Result of matching one KB card."""

    card_id: str
    title: str
    card_type: KBCardType
    category: KBCategory
    stage: StageName
    decision: KBDecision
    confidence: float
    reason: str
    mapped_tools: List[str] = field(default_factory=list)
    mapped_skills: List[str] = field(default_factory=list)
    guidance_points: List[str] = field(default_factory=list)
    suggested_hypotheses: List[JsonDict] = field(default_factory=list)
    warnings: List[str] = field(default_factory=list)
    risk_flags: List[str] = field(default_factory=list)
    skip_reason: Optional[KBSkipReason] = None
    source_path: Optional[str] = None
    trace_events_to_write: List[str] = field(default_factory=list)
    created_at: str = field(default_factory=utc_now_iso)

    def to_dict(self) -> JsonDict:
        return to_json_safe(self)


class KBRegistry:
    """In-memory registry of Brain V2 KB card specs."""

    def __init__(self, specs: Optional[Iterable[KBCardSpec]] = None) -> None:
        self._specs: Dict[str, KBCardSpec] = {}
        for spec in specs or []:
            self.register(spec)

    def register(self, spec: KBCardSpec) -> None:
        validate_kb_card_spec(spec)
        self._specs[spec.card_id] = spec

    def get(self, card_id: str) -> Optional[KBCardSpec]:
        return self._specs.get(card_id)

    def require(self, card_id: str) -> KBCardSpec:
        spec = self.get(card_id)
        if spec is None:
            raise KeyError(f"Unknown KB card: {card_id}")
        return spec

    def names(self) -> List[str]:
        return sorted(self._specs)

    def all_specs(self) -> List[KBCardSpec]:
        return list(self._specs.values())

    def by_stage(self, stage: StageName) -> List[KBCardSpec]:
        return [spec for spec in self._specs.values() if spec.stage == stage]

    def by_category(self, category: KBCategory) -> List[KBCardSpec]:
        return [spec for spec in self._specs.values() if spec.category == category]

    def match_cards(self, context: Mapping[str, Any]) -> List[KBRouteDecision]:
        """Match all registered KB cards against privacy-safe aggregate context."""

        current_stage = StageName(str(context.get("stage", StageName.CROSS_STAGE.value)))
        decisions: List[KBRouteDecision] = []

        for spec in self.all_specs():
            if spec.stage not in {current_stage, StageName.CROSS_STAGE}:
                continue
            decisions.append(route_kb_card(spec, context))

        return decisions

    def build_query_plan(self, context: Mapping[str, Any], limit: int = 5) -> List[JsonDict]:
        """Build a privacy-safe KB query plan from selected cards."""

        selected = [
            decision
            for decision in self.match_cards(context)
            if decision.decision == KBDecision.SELECT
        ]

        plan: List[JsonDict] = []
        for decision in selected[: max(0, limit)]:
            plan.append(
                {
                    "card_id": decision.card_id,
                    "title": decision.title,
                    "query": build_privacy_safe_query(decision, context),
                    "why": decision.reason,
                    "stage": decision.stage.value,
                    "category": decision.category.value,
                    "priority": "high" if decision.confidence >= 0.8 else "medium",
                }
            )

        return plan

    def to_dict(self) -> JsonDict:
        return {
            "kb_card_count": len(self._specs),
            "cards": [spec.to_dict() for spec in self.all_specs()],
        }


def validate_confidence(confidence: float) -> None:
    if not isinstance(confidence, (float, int)):
        raise TypeError("confidence must be numeric")
    if confidence < 0.0 or confidence > 1.0:
        raise ValueError("confidence must be between 0.0 and 1.0")


def validate_kb_card_spec(spec: KBCardSpec) -> None:
    if not spec.card_id:
        raise ValueError("card_id is required")
    if not spec.title:
        raise ValueError("title is required")
    if not spec.description:
        raise ValueError("description is required")

    forbidden_tools = {
        "BestModelKeeper",
        "ExportModel",
        "RegistryWriter",
        "DirectPromotionTool",
    }

    for tool_name in spec.mapped_tools:
        if tool_name in forbidden_tools:
            raise ValueError(
                f"KB card {spec.card_id} cannot map directly to forbidden tool {tool_name}"
            )


def validate_kb_route_decision(decision: KBRouteDecision) -> None:
    if not decision.card_id:
        raise ValueError("card_id is required")
    validate_confidence(decision.confidence)


def _truthy(context: Mapping[str, Any], key: str) -> bool:
    return bool(context.get(key, False))


def _as_float(context: Mapping[str, Any], key: str, default: float = 0.0) -> float:
    try:
        return float(context.get(key, default) or default)
    except Exception:
        return default


def _as_int(context: Mapping[str, Any], key: str, default: int = 0) -> int:
    try:
        return int(context.get(key, default) or default)
    except Exception:
        return default


def route_kb_card(spec: KBCardSpec, context: Mapping[str, Any]) -> KBRouteDecision:
    """
    Route one KB card using conservative deterministic matching.

    Context must be privacy-safe aggregate metadata only.
    """

    if spec.requires_privacy_safe_context and not bool(context.get("privacy_safe", True)):
        return _skip(
            spec,
            reason="KB context is not marked privacy-safe.",
            skip_reason=KBSkipReason.PRIVACY_BLOCKED,
            confidence=0.98,
            warnings=["KB cards only accept privacy-safe aggregate context."],
        )

    stage_3_unlocked = bool(context.get("stage_3_unlocked", False))
    if spec.requires_stage_3_unlocked and not stage_3_unlocked:
        return _skip(
            spec,
            reason="Stage 3 is locked. This KB card is deferred until gate evidence exists.",
            skip_reason=KBSkipReason.STAGE_LOCKED,
            confidence=0.97,
            warnings=["Stage 3 gate conditions are not met."],
        )

    reason = _selection_reason(spec, context)
    if reason:
        decision = KBRouteDecision(
            card_id=spec.card_id,
            title=spec.title,
            card_type=spec.card_type,
            category=spec.category,
            stage=spec.stage,
            decision=KBDecision.SELECT,
            confidence=0.84,
            reason=reason,
            mapped_tools=list(spec.mapped_tools),
            mapped_skills=list(spec.mapped_skills),
            guidance_points=list(spec.guidance_points),
            suggested_hypotheses=_suggest_hypotheses(spec, context),
            warnings=[],
            risk_flags=list(spec.risk_flags),
            source_path=spec.source_path,
            trace_events_to_write=["kb_card_matched", "kb_card_selected"],
        )
        validate_kb_route_decision(decision)
        return decision

    return _skip(
        spec,
        reason="No strong evidence to use this KB card now.",
        skip_reason=KBSkipReason.NOT_RELEVANT,
        confidence=0.74,
    )


def _selection_reason(spec: KBCardSpec, context: Mapping[str, Any]) -> Optional[str]:
    card_id = spec.card_id

    n_rows = _as_int(context, "n_rows", 0)
    n_cols = _as_int(context, "n_cols", 0)
    imbalance_ratio = _as_float(context, "imbalance_ratio", 0.0)

    task_type = str(context.get("task_type", "unknown")).lower()
    target_valid = bool(context.get("target_valid", True))
    target_missing_values = _truthy(context, "target_missing_values")
    missingness_level = str(context.get("missingness_level", "none")).lower()
    leakage_risk = str(context.get("leakage_risk", "unknown")).lower()
    domain = str(context.get("domain", "unknown")).lower()
    improvement_trend = str(context.get("improvement_trend", "unknown")).lower()

    if card_id == "target_semantics_and_repair":
        if not target_valid or target_missing_values or task_type in {"unknown", "ambiguous", "invalid"}:
            return "Target semantics are invalid, missing, or ambiguous."

    if card_id == "missingness_mechanism_strategy":
        if missingness_level in {"medium", "high", "extreme"}:
            return "Missingness is non-trivial and needs a safe strategy."

    if card_id == "leakage_investigation_strategy":
        if leakage_risk in {"medium", "high", "critical", "unknown"} or _truthy(context, "id_like_columns_present"):
            return "Leakage or ID-like column risk requires investigation guidance."

    if card_id == "categorical_encoding_strategy":
        if _truthy(context, "categorical_columns_present") or _truthy(context, "high_cardinality_present"):
            return "Categorical/high-cardinality encoding guidance is needed."

    if card_id == "relationship_mining_feature_discovery":
        if (
            n_cols >= 10
            or _truthy(context, "relationship_mining")
            or _truthy(context, "discover_relationships")
            or _truthy(context, "feature_interaction_search")
            or _truthy(context, "feature_strategy_stale")
            or improvement_trend == "flat"
        ):
            return "Feature relationship mining may produce bounded hypotheses."

    if card_id == "validation_strategy":
        if not bool(context.get("validation_reliable", True)) or not bool(context.get("validation_strategy_selected", False)):
            return "Validation strategy needs selection or repair."

    if card_id == "classical_tabular_portfolio":
        if str(context.get("stage", "")) == StageName.STAGE_2_MODELING.value:
            return "Stage 2 needs classical/tabular portfolio guidance."

    if card_id == "hpo_budget_strategy":
        if _truthy(context, "hpo_needed") or _as_int(context, "evaluated_candidates", 0) > 0:
            return "Bounded HPO budget guidance is needed."

    if card_id == "imbalance_threshold_optimization":
        if imbalance_ratio >= 3.0 or _truthy(context, "class_imbalance"):
            return "Class imbalance or threshold optimization guidance is needed."

    if card_id == "ensemble_promotion_policy":
        if _as_int(context, "evaluated_candidates", 0) >= 2:
            return "Multiple candidates exist; ensemble safety guidance may be useful."

    if card_id == "stage_3_gate_policy":
        if _truthy(context, "stage_3_gate_review_needed") or _truthy(context, "plateau_detected"):
            return "Stage 3 gate guidance is needed before advanced escalation."

    if card_id == "protected_neural_lab_policy":
        if _truthy(context, "stage_3_unlocked"):
            return "Stage 3 is unlocked; protected neural guidance may be used."

    if card_id == "advanced_tabular_adapters":
        if _truthy(context, "stage_3_unlocked"):
            return "Stage 3 is unlocked; optional advanced tabular adapter guidance may be used."

    if card_id == "stage_3_search_policy":
        if _truthy(context, "stage_3_unlocked") and _truthy(context, "search_enabled"):
            return "Stage 3 search is enabled and needs privacy-safe guidance."

    if card_id == "calibration_uncertainty_strategy":
        if "classification" in task_type and _truthy(context, "probabilities_available"):
            return "Classification probabilities exist; calibration/threshold guidance may be useful."

    if card_id == "evidence_ledger_reporting_policy":
        return "Evidence ledger/reporting guidance should be available for every run."

    if domain in {"sports_combine", "sports", "physics"} and "physics" in spec.triggers:
        return "Sports/physics domain signals match this KB card."

    return None


def _suggest_hypotheses(spec: KBCardSpec, context: Mapping[str, Any]) -> List[JsonDict]:
    """Create bounded advisory hypotheses from KB match."""

    card_id = spec.card_id

    if card_id == "target_semantics_and_repair":
        return [
            {
                "hypothesis_id": "kb_target_semantics_001",
                "claim": "Target validity should be repaired or blocked before modeling.",
                "stage_to_test": "stage_1_data_reasoning",
                "required_tools": ["TargetSemanticsRepairTool"],
                "validation_requirement": "No modeling if target remains invalid or ambiguous.",
                "risk_flags": ["target_invalid_blocks_modeling"],
                "promotion_rule": "BestModelKeeper only",
            }
        ]

    if card_id == "missingness_mechanism_strategy":
        return [
            {
                "hypothesis_id": "kb_missingness_001",
                "claim": "Missingness indicators or imputation strategy may improve validation safely.",
                "stage_to_test": "stage_2_modeling",
                "required_tools": ["MissingnessMechanismTool", "FeatureAblationSelectionTool"],
                "validation_requirement": "Compare with same validation splitter against baseline.",
                "risk_flags": ["must_ablate_missingness_strategy"],
                "promotion_rule": "BestModelKeeper only",
            }
        ]

    if card_id == "categorical_encoding_strategy":
        return [
            {
                "hypothesis_id": "kb_categorical_001",
                "claim": "A model-aware categorical strategy may improve tabular performance.",
                "stage_to_test": "stage_2_modeling",
                "required_tools": ["CategoricalEncodingDecisionTool"],
                "validation_requirement": "Target encoding must be fold-safe; compare alternatives.",
                "risk_flags": ["target_encoding_must_be_fold_safe"],
                "promotion_rule": "BestModelKeeper only",
            }
        ]

    if card_id == "relationship_mining_feature_discovery":
        return [
            {
                "hypothesis_id": "kb_relationships_001",
                "claim": "Bounded interaction/ratio features may help if raw features plateau.",
                "stage_to_test": "stage_2_modeling",
                "required_tools": ["RelationshipMiningTool", "FeatureAblationSelectionTool"],
                "validation_requirement": "Generated features must be ablated against raw baseline.",
                "risk_flags": ["feature_explosion_cap_required"],
                "promotion_rule": "BestModelKeeper only",
            }
        ]

    if card_id == "stage_3_gate_policy":
        return [
            {
                "hypothesis_id": "kb_stage3_gate_001",
                "claim": "Stage 3 should remain locked unless enough below-target stuck evidence exists.",
                "stage_to_test": "cross_stage",
                "required_tools": ["Stage3GatekeeperTool", "GodSupervisorTool"],
                "validation_requirement": "Need evaluated_candidates>=3, below target, and stuck signal.",
                "risk_flags": ["premature_stage_3_blocked"],
                "promotion_rule": "BestModelKeeper only",
            }
        ]

    if card_id == "protected_neural_lab_policy":
        return [
            {
                "hypothesis_id": "kb_protected_neural_001",
                "claim": "Protected neural candidate may be tested only after Stage 3 unlock.",
                "stage_to_test": "stage_3_advanced_lab",
                "required_tools": ["ProtectedNeuralLabTool"],
                "validation_requirement": "Compare against keeper best; lower score is trained_not_promoted.",
                "risk_flags": ["protected_candidate", "cannot_demote_keeper"],
                "promotion_rule": "BestModelKeeper only",
            }
        ]

    return []


def _skip(
    spec: KBCardSpec,
    *,
    reason: str,
    skip_reason: KBSkipReason,
    confidence: float,
    warnings: Optional[List[str]] = None,
) -> KBRouteDecision:
    decision = KBRouteDecision(
        card_id=spec.card_id,
        title=spec.title,
        card_type=spec.card_type,
        category=spec.category,
        stage=spec.stage,
        decision=KBDecision.SKIP,
        confidence=confidence,
        reason=reason,
        mapped_tools=[],
        mapped_skills=[],
        guidance_points=[],
        suggested_hypotheses=[],
        warnings=warnings or [],
        risk_flags=list(spec.risk_flags),
        skip_reason=skip_reason,
        source_path=spec.source_path,
        trace_events_to_write=["kb_card_skipped"],
    )
    validate_kb_route_decision(decision)
    return decision


def build_privacy_safe_query(decision: KBRouteDecision, context: Mapping[str, Any]) -> str:
    """Build a privacy-safe KB query from card decision and aggregate context."""

    safe_parts = [
        decision.category.value.replace("_", " "),
        decision.title,
    ]

    task_type = str(context.get("task_type", "")).strip()
    domain = str(context.get("domain", "")).strip()
    missingness = str(context.get("missingness_level", "")).strip()
    stage = str(context.get("stage", "")).strip()

    if task_type:
        safe_parts.append(f"task {task_type}")
    if domain and domain not in {"unknown", "uncertain"}:
        safe_parts.append(f"domain {domain}")
    if missingness and missingness not in {"none", "unknown"}:
        safe_parts.append(f"missingness {missingness}")
    if stage:
        safe_parts.append(f"stage {stage}")

    return " ".join(safe_parts)


def simple_yaml_metadata(text: str) -> JsonDict:
    """
    Parse simple top-level YAML-like metadata without PyYAML.

    Supports:
      key: value

    Supports simple lists:
      triggers:
        - leakage
        - target

    This is intentionally not a full YAML parser.
    """

    result: JsonDict = {}
    current_list_key: Optional[str] = None

    for raw_line in text.splitlines():
        line = raw_line.rstrip()

        if not line.strip():
            continue

        stripped = line.strip()

        if stripped.startswith("#"):
            continue

        if stripped.startswith("- ") and current_list_key:
            result.setdefault(current_list_key, []).append(stripped[2:].strip().strip("\"'"))
            continue

        current_list_key = None

        if ":" not in stripped:
            continue

        key, value = stripped.split(":", 1)
        key = key.strip()
        value = value.strip().strip("\"'")

        if not key:
            continue

        if value == "":
            result[key] = []
            current_list_key = key
        elif value.startswith("[") and value.endswith("]"):
            inner = value[1:-1].strip()
            if not inner:
                result[key] = []
            else:
                result[key] = [
                    item.strip().strip("\"'")
                    for item in inner.split(",")
                    if item.strip()
                ]
        else:
            result[key] = value

    return result


def _safe_stage(value: Any, default: StageName = StageName.CROSS_STAGE) -> StageName:
    try:
        return StageName(str(value))
    except Exception:
        return default


def _safe_category(value: Any, default: KBCategory = KBCategory.SAFETY) -> KBCategory:
    try:
        return KBCategory(str(value))
    except Exception:
        return default


def _safe_card_type(value: Any, default: KBCardType = KBCardType.METHOD_CARD) -> KBCardType:
    try:
        return KBCardType(str(value))
    except Exception:
        return default


def infer_category_for_card(card_id: str) -> KBCategory:
    name = card_id.lower()

    if "target" in name:
        return KBCategory.TARGET_SEMANTICS
    if "leak" in name:
        return KBCategory.LEAKAGE
    if "validation" in name:
        return KBCategory.VALIDATION
    if "missing" in name:
        return KBCategory.MISSINGNESS
    if "categorical" in name or "encoding" in name:
        return KBCategory.CATEGORICAL_ENCODING
    if "relationship" in name or "feature" in name or "physics" in name:
        return KBCategory.FEATURE_ENGINEERING
    if "hpo" in name:
        return KBCategory.HPO
    if "imbalance" in name or "threshold" in name:
        return KBCategory.IMBALANCE
    if "ensemble" in name:
        return KBCategory.ENSEMBLE
    if "calibration" in name or "uncertainty" in name:
        return KBCategory.CALIBRATION
    if "stage_3" in name or "advanced" in name or "neural" in name:
        return KBCategory.ADVANCED_LAB
    if "search" in name or "research" in name:
        return KBCategory.SEARCH
    if "report" in name or "ledger" in name:
        return KBCategory.REPORTING
    if "recovery" in name or "stuck" in name:
        return KBCategory.RECOVERY

    return KBCategory.SAFETY


def infer_stage_for_card(card_id: str) -> StageName:
    name = card_id.lower()

    if "stage_3" in name or "advanced" in name or "neural" in name or "search" in name:
        return StageName.STAGE_3_ADVANCED_LAB

    if (
        "model" in name
        or "hpo" in name
        or "imbalance" in name
        or "ensemble" in name
        or "calibration" in name
        or "validation" in name
    ):
        return StageName.STAGE_2_MODELING

    if "ledger" in name or "report" in name or "supervisor" in name:
        return StageName.CROSS_STAGE

    return StageName.STAGE_1_DATA_REASONING


def load_kb_card_from_file(path: str | Path, card_type: KBCardType) -> KBCardSpec:
    """Load minimal KB card metadata from a YAML file."""

    card_path = Path(path)
    text = card_path.read_text(encoding="utf-8")
    metadata = simple_yaml_metadata(text)

    card_id = str(metadata.get("card_id") or metadata.get("id") or card_path.stem).replace("-", "_")
    title = str(metadata.get("title") or card_id.replace("_", " ").title())

    stage = _safe_stage(metadata.get("stage"), infer_stage_for_card(card_id))
    category = _safe_category(metadata.get("category"), infer_category_for_card(card_id))
    parsed_type = _safe_card_type(metadata.get("card_type"), card_type)

    def as_list(key: str) -> List[str]:
        value = metadata.get(key, [])
        if isinstance(value, list):
            return [str(x) for x in value]
        if value:
            return [str(value)]
        return []

    return KBCardSpec(
        card_id=card_id,
        title=title,
        card_type=parsed_type,
        category=category,
        stage=stage,
        description=str(
            metadata.get("description")
            or metadata.get("summary")
            or f"KB card loaded from {card_path.name}."
        ),
        file_name=card_path.name,
        triggers=as_list("triggers"),
        mapped_tools=as_list("mapped_tools"),
        mapped_skills=as_list("mapped_skills"),
        guidance_points=as_list("guidance_points"),
        risk_flags=as_list("risk_flags"),
        requires_stage_3_unlocked=(
            str(metadata.get("requires_stage_3_unlocked", "false")).lower() == "true"
        ),
        requires_privacy_safe_context=(
            str(metadata.get("requires_privacy_safe_context", "true")).lower() != "false"
        ),
        source_path=str(card_path),
        loaded_from_file=True,
        metadata=to_json_safe(metadata),
    )


def discover_kb_files(
    kb_root: str | Path = "backend/knowledge_base",
) -> List[tuple[Path, KBCardType]]:
    """Find method/source KB YAML files."""

    root = Path(kb_root)
    if not root.exists():
        return []

    discovered: List[tuple[Path, KBCardType]] = []

    method_dir = root / "method_cards"
    source_dir = root / "source_cards"

    if method_dir.exists():
        for pattern in ("*.yaml", "*.yml"):
            for path in method_dir.glob(pattern):
                discovered.append((path, KBCardType.METHOD_CARD))

    if source_dir.exists():
        for pattern in ("*.yaml", "*.yml"):
            for path in source_dir.glob(pattern):
                discovered.append((path, KBCardType.SOURCE_CARD))

    return sorted(discovered, key=lambda item: str(item[0]))


def make_default_kb_card_specs() -> List[KBCardSpec]:
    """Default Brain V2 KB cards used when card files are missing or sparse."""

    return [
        KBCardSpec(
            card_id="target_semantics_and_repair",
            title="Target Semantics And Repair",
            card_type=KBCardType.METHOD_CARD,
            category=KBCategory.TARGET_SEMANTICS,
            stage=StageName.STAGE_1_DATA_REASONING,
            description="Guidance for validating task type, target validity, missing target rows, and repair/block decisions.",
            file_name="target_semantics_and_repair.yaml",
            triggers=["target", "missing_target", "ambiguous_task"],
            mapped_tools=["TargetSemanticsRepairTool"],
            guidance_points=[
                "Block modeling if target is invalid.",
                "Warn if target repair may drop rows.",
                "Infer task type conservatively.",
            ],
            risk_flags=["target_invalid_blocks_modeling"],
        ),
        KBCardSpec(
            card_id="leakage_investigation_strategy",
            title="Leakage Investigation Strategy",
            card_type=KBCardType.METHOD_CARD,
            category=KBCategory.LEAKAGE,
            stage=StageName.STAGE_1_DATA_REASONING,
            description="Guidance for detecting leakage and creating ablation tests instead of blind column dropping.",
            file_name="leakage_investigation_strategy.yaml",
            triggers=["leakage", "id_like_columns", "near_perfect_predictor"],
            mapped_tools=["LeakageInvestigatorTool", "FeatureAblationSelectionTool"],
            guidance_points=[
                "Do not drop suspicious columns blindly.",
                "Use ablation to prove leakage impact.",
                "Check ID, duplicate, temporal, and target-derived leakage.",
            ],
            risk_flags=["must_ablate_not_blind_drop"],
        ),
        KBCardSpec(
            card_id="missingness_mechanism_strategy",
            title="Missingness Mechanism Strategy",
            card_type=KBCardType.METHOD_CARD,
            category=KBCategory.MISSINGNESS,
            stage=StageName.STAGE_1_DATA_REASONING,
            description="Guidance for missingness analysis, row-drop warnings, imputation, and missingness indicators.",
            file_name="missingness_mechanism_strategy.yaml",
            triggers=["missingness", "imputation", "row_drop"],
            mapped_tools=["MissingnessMechanismTool", "FeatureAblationSelectionTool"],
            guidance_points=[
                "Make row drops visible.",
                "Compare imputation and missingness indicators with baseline.",
                "Warn when large missingness may bias validation.",
            ],
            risk_flags=["must_ablate_missingness_strategy"],
        ),
        KBCardSpec(
            card_id="categorical_encoding_strategy",
            title="Categorical Encoding Strategy",
            card_type=KBCardType.METHOD_CARD,
            category=KBCategory.CATEGORICAL_ENCODING,
            stage=StageName.STAGE_1_DATA_REASONING,
            description="Guidance for categorical and high-cardinality encoding with fold-safe validation.",
            file_name="categorical_encoding_strategy.yaml",
            triggers=["categorical", "high_cardinality", "encoding"],
            mapped_tools=["CategoricalEncodingDecisionTool"],
            guidance_points=[
                "Avoid one-hot explosion.",
                "Use fold-safe target encoding only if implemented safely.",
                "Prefer native categorical handling when available.",
            ],
            risk_flags=["target_encoding_must_be_fold_safe"],
        ),
        KBCardSpec(
            card_id="relationship_mining_feature_discovery",
            title="Relationship Mining Feature Discovery",
            card_type=KBCardType.METHOD_CARD,
            category=KBCategory.FEATURE_ENGINEERING,
            stage=StageName.STAGE_1_DATA_REASONING,
            description="Guidance for bounded interaction, ratio, domain, and relationship feature hypotheses.",
            file_name="relationship_mining_feature_discovery.yaml",
            triggers=["feature_interactions", "ratios", "plateau", "physics"],
            mapped_tools=["RelationshipMiningTool", "FeatureAblationSelectionTool"],
            guidance_points=[
                "Generate bounded hypotheses only.",
                "Cap feature explosion.",
                "Ablate generated features against baseline.",
            ],
            risk_flags=["feature_explosion_cap_required", "must_ablate_against_baseline"],
        ),
        KBCardSpec(
            card_id="validation_strategy",
            title="Validation Strategy",
            card_type=KBCardType.METHOD_CARD,
            category=KBCategory.VALIDATION,
            stage=StageName.STAGE_2_MODELING,
            description="Guidance for choosing reliable validation strategy before candidate comparison.",
            file_name="validation_strategy.yaml",
            triggers=["validation", "cv", "holdout", "leakage"],
            mapped_tools=["ValidationStrategyTool"],
            guidance_points=[
                "Choose validation before training candidates.",
                "Use stratification for classification when needed.",
                "Avoid temporal/group/duplicate leakage.",
            ],
            risk_flags=["validation_must_be_reliable"],
        ),
        KBCardSpec(
            card_id="classical_tabular_portfolio",
            title="Classical Tabular Portfolio",
            card_type=KBCardType.METHOD_CARD,
            category=KBCategory.MODELING,
            stage=StageName.STAGE_2_MODELING,
            description="Guidance for classical model family diversity before Stage 3 escalation.",
            file_name="classical_tabular_portfolio.yaml",
            triggers=["stage_2", "classical_models", "model_diversity"],
            mapped_tools=["ClassicalPortfolioTool"],
            guidance_points=[
                "Try enough diverse classical/tabular families.",
                "Do not stop after one weak candidate.",
                "Keep lower-scoring candidates visible.",
            ],
            risk_flags=["do_not_stop_too_early"],
        ),
        KBCardSpec(
            card_id="hpo_budget_strategy",
            title="HPO Budget Strategy",
            card_type=KBCardType.METHOD_CARD,
            category=KBCategory.HPO,
            stage=StageName.STAGE_2_MODELING,
            description="Guidance for bounded HPO, valid parameter guards, and family diversity.",
            file_name="hpo_budget_strategy.yaml",
            triggers=["hpo", "budget", "valid_params"],
            mapped_tools=["HPOBudgetCommanderTool"],
            guidance_points=[
                "HPO must be bounded.",
                "Do not let one family consume all budget.",
                "Filter invalid parameter combinations.",
            ],
            risk_flags=["invalid_combo_guards_required"],
        ),
        KBCardSpec(
            card_id="imbalance_threshold_optimization",
            title="Imbalance And Threshold Optimization",
            card_type=KBCardType.METHOD_CARD,
            category=KBCategory.IMBALANCE,
            stage=StageName.STAGE_2_MODELING,
            description="Guidance for imbalanced classification, metrics, class weights, calibration, and threshold review.",
            file_name="imbalance_threshold_optimization.yaml",
            triggers=["imbalance", "threshold", "classification"],
            mapped_tools=["ImbalanceThresholdTool"],
            guidance_points=[
                "Use metric aligned to problem.",
                "Threshold tuning must be validation-safe.",
                "Class weights may be safer than unsafe resampling.",
            ],
            risk_flags=["threshold_must_be_validation_safe"],
        ),
        KBCardSpec(
            card_id="ensemble_promotion_policy",
            title="Ensemble Promotion Policy",
            card_type=KBCardType.METHOD_CARD,
            category=KBCategory.ENSEMBLE,
            stage=StageName.STAGE_2_MODELING,
            description="Guidance for validation-safe ensembles and honest not-promoted reporting.",
            file_name="ensemble_promotion_policy.yaml",
            triggers=["ensemble", "stacking", "voting"],
            mapped_tools=["EnsemblePromotionPolicyTool", "ModelComparisonReporterTool"],
            guidance_points=[
                "Only ensemble compatible candidates.",
                "Stacking must be OOF-safe.",
                "Lower ensemble score is trained_not_promoted.",
            ],
            risk_flags=["stacking_must_be_oof_safe"],
        ),
        KBCardSpec(
            card_id="stage_3_gate_policy",
            title="Stage 3 Gate Policy",
            card_type=KBCardType.METHOD_CARD,
            category=KBCategory.ADVANCED_LAB,
            stage=StageName.CROSS_STAGE,
            description="Guidance for locking/unlocking Stage 3 only after below-target stuck evidence.",
            file_name="stage_3_gate_policy.yaml",
            triggers=["stage_3", "plateau", "target_not_met"],
            mapped_tools=["Stage3GatekeeperTool", "GodSupervisorTool"],
            guidance_points=[
                "Stage 3 is locked by default.",
                "Require at least 3 evaluated candidates.",
                "Require below-target and stuck signal evidence.",
            ],
            risk_flags=["premature_stage_3_blocked"],
        ),
        KBCardSpec(
            card_id="protected_neural_lab_policy",
            title="Protected Neural Lab Policy",
            card_type=KBCardType.METHOD_CARD,
            category=KBCategory.ADVANCED_LAB,
            stage=StageName.STAGE_3_ADVANCED_LAB,
            description="Guidance for protected neural fallback after Stage 3 unlock.",
            file_name="protected_neural_lab_policy.yaml",
            triggers=["neural", "stage_3", "advanced_lab"],
            mapped_tools=["ProtectedNeuralLabTool"],
            guidance_points=[
                "Use protected_candidate metadata.",
                "Compare against keeper best.",
                "Lower score must not demote keeper.",
            ],
            risk_flags=["protected_candidate", "cannot_demote_keeper"],
            requires_stage_3_unlocked=True,
        ),
        KBCardSpec(
            card_id="advanced_tabular_adapters",
            title="Advanced Tabular Adapters",
            card_type=KBCardType.METHOD_CARD,
            category=KBCategory.ADVANCED_LAB,
            stage=StageName.STAGE_3_ADVANCED_LAB,
            description="Guidance for optional advanced adapters such as TabPFN, TabNet, AutoGluon, and pytorch-tabular.",
            file_name="advanced_tabular_adapters.yaml",
            triggers=["tabpfn", "tabnet", "autogluon", "pytorch_tabular"],
            mapped_tools=["AdvancedTabularAdapterTool"],
            guidance_points=[
                "Do not install packages during a run.",
                "Skip missing dependencies honestly.",
                "Respect dataset compatibility.",
            ],
            risk_flags=["dependency_checked", "stage_3_only"],
            requires_stage_3_unlocked=True,
        ),
        KBCardSpec(
            card_id="stage_3_search_policy",
            title="Stage 3 Search Policy",
            card_type=KBCardType.METHOD_CARD,
            category=KBCategory.SEARCH,
            stage=StageName.STAGE_3_ADVANCED_LAB,
            description="Guidance for privacy-safe search and research-to-hypothesis conversion.",
            file_name="stage_3_search_policy.yaml",
            triggers=["search", "research", "stage_3"],
            mapped_tools=["SearchRedactionTool", "Stage3SearchAgentTool", "ResearchToExecutableHypothesisTool"],
            guidance_points=[
                "Search requires redaction.",
                "Search creates hypotheses, not proof.",
                "Never execute internet code.",
            ],
            risk_flags=["privacy_redaction_required", "research_is_not_proof"],
            requires_stage_3_unlocked=True,
        ),
        KBCardSpec(
            card_id="calibration_uncertainty_strategy",
            title="Calibration And Uncertainty Strategy",
            card_type=KBCardType.METHOD_CARD,
            category=KBCategory.CALIBRATION,
            stage=StageName.STAGE_3_ADVANCED_LAB,
            description="Guidance for classification calibration, threshold tuning, and uncertainty review.",
            file_name="calibration_uncertainty_strategy.yaml",
            triggers=["calibration", "threshold", "probabilities"],
            mapped_tools=["CalibrationUncertaintyTool"],
            guidance_points=[
                "Classification only.",
                "Calibration must be validation-safe.",
                "Do not report tuned threshold score as unbiased without proper split.",
            ],
            risk_flags=["calibration_must_be_validation_safe"],
            requires_stage_3_unlocked=True,
        ),
        KBCardSpec(
            card_id="evidence_ledger_reporting_policy",
            title="Evidence Ledger Reporting Policy",
            card_type=KBCardType.METHOD_CARD,
            category=KBCategory.REPORTING,
            stage=StageName.CROSS_STAGE,
            description="Guidance for trace completeness, honest reports, and final model comparison.",
            file_name="evidence_ledger_reporting_policy.yaml",
            triggers=["reporting", "ledger", "trace"],
            mapped_tools=["EvidenceLedgerAuditTool", "ToolDecisionReporterTool", "ReportNarratorTool"],
            guidance_points=[
                "Every important decision needs trace evidence.",
                "Report selected/skipped/deferred tools.",
                "Show lower-scoring candidates honestly.",
            ],
            risk_flags=["no_hidden_candidates"],
        ),
    ]


def make_kb_registry(
    kb_root: str | Path = "backend/knowledge_base",
    include_defaults: bool = True,
) -> KBRegistry:
    """
    Create a KB registry from default specs plus discovered YAML cards.

    File-loaded specs override default specs with the same card_id.
    """

    registry = KBRegistry(make_default_kb_card_specs() if include_defaults else [])

    for path, card_type in discover_kb_files(kb_root):
        try:
            spec = load_kb_card_from_file(path, card_type)
            default = registry.get(spec.card_id)

            if default is not None:
                spec = KBCardSpec(
                    card_id=spec.card_id,
                    title=spec.title or default.title,
                    card_type=spec.card_type or default.card_type,
                    category=spec.category or default.category,
                    stage=spec.stage or default.stage,
                    description=spec.description or default.description,
                    file_name=spec.file_name,
                    triggers=spec.triggers or default.triggers,
                    mapped_tools=spec.mapped_tools or default.mapped_tools,
                    mapped_skills=spec.mapped_skills or default.mapped_skills,
                    guidance_points=spec.guidance_points or default.guidance_points,
                    risk_flags=spec.risk_flags or default.risk_flags,
                    requires_stage_3_unlocked=(
                        spec.requires_stage_3_unlocked
                        or default.requires_stage_3_unlocked
                    ),
                    requires_privacy_safe_context=(
                        spec.requires_privacy_safe_context
                        and default.requires_privacy_safe_context
                    ),
                    source_path=spec.source_path,
                    loaded_from_file=True,
                    metadata=spec.metadata,
                )

            registry.register(spec)
        except Exception:
            # A broken card should not break the whole runtime.
            # Parse failures can be surfaced later by an audit/report tool.
            continue

    return registry


def match_default_kb_cards(context: Mapping[str, Any]) -> List[JsonDict]:
    """Match default/discovered KB cards and return JSON-safe decisions."""

    registry = make_kb_registry()
    return [decision.to_dict() for decision in registry.match_cards(context)]


def build_default_kb_query_plan(context: Mapping[str, Any], limit: int = 5) -> List[JsonDict]:
    """Build a privacy-safe KB query plan using the default registry."""

    registry = make_kb_registry()
    return registry.build_query_plan(context=context, limit=limit)


__all__ = [
    "JsonDict",
    "KBCardSpec",
    "KBCardType",
    "KBCategory",
    "KBDecision",
    "KBRegistry",
    "KBRouteDecision",
    "KBSkipReason",
    "build_default_kb_query_plan",
    "build_privacy_safe_query",
    "discover_kb_files",
    "infer_category_for_card",
    "infer_stage_for_card",
    "load_kb_card_from_file",
    "make_default_kb_card_specs",
    "make_kb_registry",
    "match_default_kb_cards",
    "route_kb_card",
    "simple_yaml_metadata",
    "validate_kb_card_spec",
    "validate_kb_route_decision",
]
