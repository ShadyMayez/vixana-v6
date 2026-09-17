"""
Vixana Brain V2 skill registry.

This module discovers and routes Vixana YAML skills for Brain V2.

Skills are advisory only.
They must never train models, promote models, export models, mutate
BestModelKeeper, overwrite scores, or directly trigger Stage 3.

A selected skill can only suggest:
- tool candidates
- KB queries
- warnings
- hypotheses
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


class SkillCategory(str, Enum):
    """Skill categories used by Brain V2."""

    DATA_REASONING = "data_reasoning"
    LEAKAGE = "leakage"
    VALIDATION = "validation"
    MODELING = "modeling"
    FEATURE_ENGINEERING = "feature_engineering"
    IMBALANCE = "imbalance"
    SCALE = "scale"
    RECOVERY = "recovery"
    ADVANCED_LAB = "advanced_lab"
    DOMAIN = "domain"
    SAFETY = "safety"


class SkillDecision(str, Enum):
    """Skill routing decision."""

    SELECT = "select"
    SKIP = "skip"
    DEFER = "defer"


class SkillSkipReason(str, Enum):
    """Reason a skill was skipped."""

    NOT_RELEVANT = "not_relevant"
    INSUFFICIENT_EVIDENCE = "insufficient_evidence"
    STAGE_LOCKED = "stage_locked"
    DISABLED_BRANCH = "disabled_branch"
    FILE_MISSING = "file_missing"
    UNSAFE = "unsafe"
    PARSE_FAILED = "parse_failed"


@dataclass(frozen=True)
class SkillSpec:
    """Static skill metadata."""

    skill_name: str
    file_name: str
    stage: StageName
    category: SkillCategory
    description: str
    triggers: List[str] = field(default_factory=list)
    mapped_tools: List[str] = field(default_factory=list)
    mapped_kb_queries: List[str] = field(default_factory=list)
    risk_flags: List[str] = field(default_factory=list)
    requires_stage_3_unlocked: bool = False
    disabled_branch: Optional[str] = None
    source_path: Optional[str] = None
    loaded_from_file: bool = False
    metadata: JsonDict = field(default_factory=dict)

    def to_dict(self) -> JsonDict:
        return to_json_safe(self)


@dataclass(frozen=True)
class SkillRouteDecision:
    """Result of matching one skill."""

    skill_name: str
    stage: StageName
    decision: SkillDecision
    confidence: float
    reason: str
    category: SkillCategory
    mapped_tools: List[str] = field(default_factory=list)
    mapped_kb_queries: List[str] = field(default_factory=list)
    suggested_hypotheses: List[JsonDict] = field(default_factory=list)
    warnings: List[str] = field(default_factory=list)
    risk_flags: List[str] = field(default_factory=list)
    skip_reason: Optional[SkillSkipReason] = None
    source_path: Optional[str] = None
    trace_events_to_write: List[str] = field(default_factory=list)
    created_at: str = field(default_factory=utc_now_iso)

    def to_dict(self) -> JsonDict:
        return to_json_safe(self)


class SkillRegistry:
    """In-memory registry of Brain V2 skill specs."""

    def __init__(self, specs: Optional[Iterable[SkillSpec]] = None) -> None:
        self._specs: Dict[str, SkillSpec] = {}
        for spec in specs or []:
            self.register(spec)

    def register(self, spec: SkillSpec) -> None:
        validate_skill_spec(spec)
        self._specs[spec.skill_name] = spec

    def get(self, skill_name: str) -> Optional[SkillSpec]:
        return self._specs.get(skill_name)

    def require(self, skill_name: str) -> SkillSpec:
        spec = self.get(skill_name)
        if spec is None:
            raise KeyError(f"Unknown skill: {skill_name}")
        return spec

    def names(self) -> List[str]:
        return sorted(self._specs)

    def all_specs(self) -> List[SkillSpec]:
        return list(self._specs.values())

    def by_stage(self, stage: StageName) -> List[SkillSpec]:
        return [spec for spec in self._specs.values() if spec.stage == stage]

    def by_category(self, category: SkillCategory) -> List[SkillSpec]:
        return [spec for spec in self._specs.values() if spec.category == category]

    def match_skills(self, context: Mapping[str, Any]) -> List[SkillRouteDecision]:
        """Match all registered skills against privacy-safe aggregate context."""

        current_stage = StageName(str(context.get("stage", StageName.CROSS_STAGE.value)))
        decisions: List[SkillRouteDecision] = []

        for spec in self.all_specs():
            if spec.stage not in {current_stage, StageName.CROSS_STAGE}:
                continue
            decisions.append(route_skill(spec, context))

        return decisions

    def to_dict(self) -> JsonDict:
        return {
            "skill_count": len(self._specs),
            "skills": [spec.to_dict() for spec in self.all_specs()],
        }


def validate_confidence(confidence: float) -> None:
    if not isinstance(confidence, (float, int)):
        raise TypeError("confidence must be numeric")
    if confidence < 0.0 or confidence > 1.0:
        raise ValueError("confidence must be between 0.0 and 1.0")


def validate_skill_spec(spec: SkillSpec) -> None:
    if not spec.skill_name:
        raise ValueError("skill_name is required")
    if not spec.file_name:
        raise ValueError("file_name is required")
    if not spec.description:
        raise ValueError("description is required")

    forbidden_tool_names = {
        "BestModelKeeper",
        "ExportModel",
        "RegistryWriter",
        "DirectPromotionTool",
    }

    for tool_name in spec.mapped_tools:
        if tool_name in forbidden_tool_names:
            raise ValueError(
                f"Skill {spec.skill_name} cannot map directly to forbidden tool {tool_name}"
            )


def validate_skill_route_decision(decision: SkillRouteDecision) -> None:
    if not decision.skill_name:
        raise ValueError("skill_name is required")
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


def route_skill(spec: SkillSpec, context: Mapping[str, Any]) -> SkillRouteDecision:
    """
    Route one skill using conservative deterministic matching.

    Context must be privacy-safe aggregate metadata only.
    """

    disabled_branches = set(str(x) for x in context.get("disabled_branches", []) or [])

    if spec.disabled_branch and spec.disabled_branch in disabled_branches:
        return _skip(
            spec,
            reason=f"{spec.disabled_branch} branch is disabled.",
            skip_reason=SkillSkipReason.DISABLED_BRANCH,
            confidence=0.98,
            warnings=[f"Disabled branch blocked: {spec.disabled_branch}"],
        )

    stage_3_unlocked = bool(context.get("stage_3_unlocked", False))
    if spec.requires_stage_3_unlocked and not stage_3_unlocked:
        return _skip(
            spec,
            reason="Stage 3 is locked. This skill can only advise after gate evidence exists.",
            skip_reason=SkillSkipReason.STAGE_LOCKED,
            confidence=0.97,
            warnings=["Stage 3 gate conditions are not met."],
        )

    reason = _selection_reason(spec, context)
    if reason:
        decision = SkillRouteDecision(
            skill_name=spec.skill_name,
            stage=spec.stage,
            decision=SkillDecision.SELECT,
            confidence=0.84,
            reason=reason,
            category=spec.category,
            mapped_tools=list(spec.mapped_tools),
            mapped_kb_queries=list(spec.mapped_kb_queries),
            suggested_hypotheses=_suggest_hypotheses(spec, context),
            warnings=[],
            risk_flags=list(spec.risk_flags),
            source_path=spec.source_path,
            trace_events_to_write=["skill_matched", "skill_selected"],
        )
        validate_skill_route_decision(decision)
        return decision

    return _skip(
        spec,
        reason="No strong evidence to use this skill now.",
        skip_reason=SkillSkipReason.NOT_RELEVANT,
        confidence=0.74,
    )


def _selection_reason(spec: SkillSpec, context: Mapping[str, Any]) -> Optional[str]:
    skill = spec.skill_name

    n_rows = _as_int(context, "n_rows", 0)
    n_cols = _as_int(context, "n_cols", 0)
    imbalance_ratio = _as_float(context, "imbalance_ratio", 0.0)
    missingness_level = str(context.get("missingness_level", "none")).lower()
    leakage_risk = str(context.get("leakage_risk", "unknown")).lower()
    domain = str(context.get("domain", "unknown")).lower()
    improvement_trend = str(context.get("improvement_trend", "unknown")).lower()

    if skill == "small_dataset":
        if 0 < n_rows <= 1000:
            return "Small dataset detected; validation and model complexity need caution."

    if skill == "large_dataset_16gb":
        if n_rows >= 100000 or bool(context.get("memory_pressure", False)):
            return "Large dataset or memory pressure detected; budget-aware modeling is needed."

    if skill == "many_features":
        if n_cols >= 100 or bool(context.get("many_features", False)):
            return "Many-feature dataset detected; feature selection/ablation strategy may be needed."

    if skill == "high_cardinality_categoricals":
        if bool(context.get("high_cardinality_present", False)):
            return "High-cardinality categorical columns detected."

    if skill == "imbalanced_classification":
        if imbalance_ratio >= 3.0 or bool(context.get("class_imbalance", False)):
            return "Class imbalance detected; threshold/metric/class-weight strategy may be needed."

    if skill == "sherlock_holmes":
        if leakage_risk in {"medium", "high", "critical", "unknown"}:
            return "Leakage/data mystery risk detected; investigative reasoning skill is relevant."

    if skill == "leakage_investigator":
        leakage_evidence = (
            leakage_risk in {"medium", "high", "critical", "unknown"}
            or bool(context.get("id_like_columns_present", False))
            or bool(context.get("target_derived_columns", False))
            or bool(context.get("post_outcome_columns_present", False))
            or bool(context.get("near_perfect_correlation_with_target", False))
            or bool(context.get("duplicate_rows_present", False))
            or bool(context.get("train_test_overlap_suspected", False))
            or bool(context.get("validation_score_unusually_high", False))
            or bool(context.get("row_identifier_columns_present", False))
        )
        if leakage_evidence:
            return "Leakage evidence detected; suspicious columns must be ablated instead of dropped blindly."

    if skill == "dataset_domain_detective":
        domain_evidence = (
            domain in {"unknown", "uncertain", ""}
            or bool(context.get("domain_unknown", False))
            or bool(context.get("domain_uncertain", False))
            or _as_int(context, "column_name_theme_count", 0) >= 2
            or bool(context.get("domain_specific_column_groups_detected", False))
            or bool(context.get("feature_strategy_needed", False))
            or bool(context.get("physics_math_signals", False))
            or bool(context.get("sports_combine_signals", False))
            or bool(context.get("health_or_finance_leakage_sensitive_signals", False))
        )
        if domain_evidence:
            return "Domain evidence is uncertain or themed; safe domain detection can guide bounded feature and KB hypotheses."

    if skill == "kb_retrieval_strategist":
        kb_evidence = (
            bool(context.get("kb_needed", False))
            or bool(context.get("profile_metadata_exists", False))
            or bool(context.get("target_valid", True))
            or bool(context.get("stage_checkpoint", False))
            or bool(context.get("post_miss_kb_needed", False))
            or bool(context.get("stage_3_gate_review_needed", False))
        )
        if kb_evidence:
            return "KB retrieval strategy is needed to map profile evidence into advisory cards and bounded hypotheses."

    if skill == "stuck_sign_escape":
        if bool(context.get("plateau_detected", False)) or improvement_trend == "flat":
            return "Plateau or flat improvement detected; recovery strategy is relevant."

    if skill == "adversarial_self_chat":
        if bool(context.get("critic_needed", False)) or leakage_risk in {"high", "critical"}:
            return "Critical review is needed before trusting the plan."

    if skill == "vixana_clue_swarm_escalation":
        if bool(context.get("recovery_needed", False)) or bool(context.get("stage_3_gate_review_needed", False)):
            return "Escalation/recovery evidence exists and needs structured review."

    if skill == "vixana_physics_math":
        strong_sports_or_physics = (
            domain in {"sports_combine", "physics", "sports"}
            or bool(context.get("physics_math_signals", False))
        )
        if strong_sports_or_physics:
            return "Sports/physics-like tabular signals detected; physics/math feature hypotheses may help."

    if skill == "custom_neural_architect":
        if bool(context.get("stage_3_unlocked", False)):
            return "Stage 3 is unlocked; protected neural architecture advice may be considered."

    if skill == "hpo_budget_commander":
        target_score = _as_float(context, "target_score", 0.0)
        best_score = _as_float(context, "best_score", 0.0)
        below_target = target_score > 0.0 and best_score < target_score
        hpo_evidence = (
            bool(context.get("hpo_needed", False))
            or bool(context.get("request_more_hpo", False))
            or _as_int(context, "evaluated_candidates", 0) > 0
            or below_target
        )
        if hpo_evidence:
            return "Bounded HPO budget guidance is needed before widening or repeating model search."

    if missingness_level in {"high", "extreme"} and "missing" in spec.triggers:
        return "High missingness matches this skill trigger."

    return None


def _suggest_hypotheses(spec: SkillSpec, context: Mapping[str, Any]) -> List[JsonDict]:
    """Create bounded advisory hypotheses from skill match."""

    skill = spec.skill_name

    if skill == "vixana_physics_math":
        return [
            {
                "hypothesis_id": "skill_physics_math_001",
                "claim": "Physics/math-derived tabular features may improve validation if domain signals are strong.",
                "stage_to_test": "stage_2_modeling",
                "required_tools": ["PhysicsMathTool", "FeatureAblationSelectionTool"],
                "validation_requirement": "Compare raw baseline against physics-augmented features using same splitter.",
                "risk_flags": ["must_ablate_against_raw_baseline"],
                "promotion_rule": "BestModelKeeper only",
            }
        ]

    if skill == "leakage_investigator":
        return [
            {
                "hypothesis_id": "skill_leakage_ablation_001",
                "claim": "Suspicious leakage/ID/post-outcome features should be tested through ablation before modeling trust.",
                "stage_to_test": "stage_1_data_reasoning",
                "required_tools": ["LeakageInvestigatorTool", "FeatureAblationSelectionTool"],
                "validation_requirement": "Compare with and without suspected leakage features using the same safe splitter.",
                "risk_flags": ["must_ablate_not_blind_drop", "validation_leakage_risk"],
                "promotion_rule": "BestModelKeeper only",
            }
        ]

    if skill == "dataset_domain_detective":
        return [
            {
                "hypothesis_id": "skill_domain_detective_001",
                "claim": "Column themes may indicate a domain-specific feature strategy, but weak keywords require corroboration.",
                "stage_to_test": "stage_1_data_reasoning",
                "required_tools": ["DatasetDomainDetectiveTool", "KBRetrievalStrategistTool"],
                "validation_requirement": "Only pass domain-derived features to modeling after ablation against the raw baseline.",
                "risk_flags": ["weak_keywords_do_not_prove_domain", "domain_features_must_be_ablated"],
                "promotion_rule": "BestModelKeeper only",
            }
        ]

    if skill == "kb_retrieval_strategist":
        return [
            {
                "hypothesis_id": "skill_kb_retrieval_001",
                "claim": "Matched KB cards should be selected from privacy-safe profile evidence before planning or recovery.",
                "stage_to_test": "stage_1_data_reasoning",
                "required_tools": ["KBRetrievalStrategistTool", "ToolDecisionReporterTool"],
                "validation_requirement": "KB guidance must remain advisory and map to bounded executable hypotheses.",
                "risk_flags": ["kb_is_advisory_only", "privacy_safe_metadata_only"],
                "promotion_rule": "BestModelKeeper only",
            }
        ]

    if skill == "hpo_budget_commander":
        return [
            {
                "hypothesis_id": "skill_hpo_budget_001",
                "claim": "Warm-started, bounded, family-diverse HPO may improve promising candidates without monopolizing budget.",
                "stage_to_test": "stage_2_modeling",
                "required_tools": ["HPOBudgetCommanderTool", "ModelComparisonReporterTool"],
                "validation_requirement": "HPO trials must use valid parameter combos and promote only through BestModelKeeper.",
                "risk_flags": ["hpo_budget_must_preserve_family_diversity", "invalid_param_combos_blocked"],
                "promotion_rule": "BestModelKeeper only",
            }
        ]

    if skill == "high_cardinality_categoricals":
        return [
            {
                "hypothesis_id": "skill_high_cardinality_001",
                "claim": "High-cardinality categorical strategy may improve tabular modeling.",
                "stage_to_test": "stage_2_modeling",
                "required_tools": ["CategoricalEncodingDecisionTool"],
                "validation_requirement": "Encoding must be fold-safe; compare with native categorical model if available.",
                "risk_flags": ["target_encoding_must_be_fold_safe"],
                "promotion_rule": "BestModelKeeper only",
            }
        ]

    if skill == "imbalanced_classification":
        return [
            {
                "hypothesis_id": "skill_imbalance_001",
                "claim": "Class weighting or validation-safe threshold tuning may improve minority-class performance.",
                "stage_to_test": "stage_2_modeling",
                "required_tools": ["ImbalanceThresholdTool"],
                "validation_requirement": "Threshold/calibration must use validation-safe procedure.",
                "risk_flags": ["metric_choice_must_match_problem"],
                "promotion_rule": "BestModelKeeper only",
            }
        ]

    if skill == "stuck_sign_escape":
        return [
            {
                "hypothesis_id": "skill_stuck_escape_001",
                "claim": "Plateau suggests either Stage 1 feature strategy loop or Stage 3 gate review after enough candidates.",
                "stage_to_test": "cross_stage",
                "required_tools": ["ErrorForensicsTool", "GodSupervisorTool"],
                "validation_requirement": "Do not enter Stage 3 unless gate evidence is satisfied.",
                "risk_flags": ["premature_stage_3_blocked"],
                "promotion_rule": "BestModelKeeper only",
            }
        ]

    if skill == "custom_neural_architect":
        return [
            {
                "hypothesis_id": "skill_custom_neural_001",
                "claim": "Protected neural fallback may be tested only after Stage 3 unlock.",
                "stage_to_test": "stage_3_advanced_lab",
                "required_tools": ["ProtectedNeuralLabTool"],
                "validation_requirement": "Compare against keeper best; lower score is trained_not_promoted.",
                "risk_flags": ["protected_candidate", "cannot_demote_keeper"],
                "promotion_rule": "BestModelKeeper only",
            }
        ]

    return []


def _skip(
    spec: SkillSpec,
    *,
    reason: str,
    skip_reason: SkillSkipReason,
    confidence: float,
    warnings: Optional[List[str]] = None,
) -> SkillRouteDecision:
    decision = SkillRouteDecision(
        skill_name=spec.skill_name,
        stage=spec.stage,
        decision=SkillDecision.SKIP,
        confidence=confidence,
        reason=reason,
        category=spec.category,
        mapped_tools=[],
        mapped_kb_queries=[],
        suggested_hypotheses=[],
        warnings=warnings or [],
        risk_flags=list(spec.risk_flags),
        skip_reason=skip_reason,
        source_path=spec.source_path,
        trace_events_to_write=["skill_skipped"],
    )
    validate_skill_route_decision(decision)
    return decision


def simple_yaml_metadata(text: str) -> JsonDict:
    """
    Parse simple top-level YAML-like metadata without PyYAML.

    Supports basic lines:
      name: value
      description: value
      stage: value
      category: value

    Supports simple list syntax:
      triggers:
        - a
        - b

    This is intentionally small and safe. It is not a full YAML parser.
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


def _safe_category(value: Any, default: SkillCategory = SkillCategory.DATA_REASONING) -> SkillCategory:
    try:
        return SkillCategory(str(value))
    except Exception:
        return default


def load_skill_spec_from_file(path: str | Path) -> SkillSpec:
    """Load minimal skill metadata from a YAML skill file."""

    skill_path = Path(path)
    text = skill_path.read_text(encoding="utf-8")
    metadata = simple_yaml_metadata(text)

    file_stem = skill_path.stem.replace("-", "_")
    skill_name = str(metadata.get("name") or metadata.get("skill_name") or file_stem).replace("-", "_")

    stage = _safe_stage(metadata.get("stage"), infer_stage_for_skill(skill_name))
    category = _safe_category(metadata.get("category"), infer_category_for_skill(skill_name))

    triggers = metadata.get("triggers", [])
    if isinstance(triggers, str):
        triggers = [triggers]

    mapped_tools = metadata.get("mapped_tools", [])
    if isinstance(mapped_tools, str):
        mapped_tools = [mapped_tools]

    mapped_kb_queries = metadata.get("mapped_kb_queries", [])
    if isinstance(mapped_kb_queries, str):
        mapped_kb_queries = [mapped_kb_queries]

    return SkillSpec(
        skill_name=skill_name,
        file_name=skill_path.name,
        stage=stage,
        category=category,
        description=str(
            metadata.get("description")
            or metadata.get("summary")
            or f"Skill loaded from {skill_path.name}."
        ),
        triggers=[str(x) for x in triggers],
        mapped_tools=[str(x) for x in mapped_tools],
        mapped_kb_queries=[str(x) for x in mapped_kb_queries],
        risk_flags=[str(x) for x in metadata.get("risk_flags", []) or []]
        if isinstance(metadata.get("risk_flags", []), list)
        else [str(metadata.get("risk_flags"))],
        requires_stage_3_unlocked=bool(
            str(metadata.get("requires_stage_3_unlocked", "false")).lower() == "true"
        ),
        disabled_branch=metadata.get("disabled_branch"),
        source_path=str(skill_path),
        loaded_from_file=True,
        metadata=to_json_safe(metadata),
    )


def infer_stage_for_skill(skill_name: str) -> StageName:
    name = skill_name.lower()

    if name in {
        "custom_neural_architect",
        "vixana_clue_swarm_escalation",
    }:
        return StageName.STAGE_3_ADVANCED_LAB

    if name in {
        "stuck_sign_escape",
        "adversarial_self_chat",
    }:
        return StageName.CROSS_STAGE

    if name in {
        "large_dataset_16gb",
        "many_features",
        "imbalanced_classification",
    }:
        return StageName.STAGE_2_MODELING

    return StageName.STAGE_1_DATA_REASONING


def infer_category_for_skill(skill_name: str) -> SkillCategory:
    name = skill_name.lower()

    if "leak" in name or "sherlock" in name:
        return SkillCategory.LEAKAGE

    if "imbalanced" in name:
        return SkillCategory.IMBALANCE

    if "large" in name:
        return SkillCategory.SCALE

    if "many_features" in name or "categorical" in name or "physics" in name:
        return SkillCategory.FEATURE_ENGINEERING

    if "stuck" in name or "escape" in name or "escalation" in name:
        return SkillCategory.RECOVERY

    if "neural" in name:
        return SkillCategory.ADVANCED_LAB

    if "adversarial" in name:
        return SkillCategory.SAFETY

    return SkillCategory.DATA_REASONING


def discover_skill_files(skills_dir: str | Path = "backend/skills") -> List[Path]:
    """Find YAML skill files."""

    root = Path(skills_dir)
    if not root.exists():
        return []

    files = []
    for pattern in ("*.yaml", "*.yml"):
        files.extend(root.glob(pattern))

    return sorted(files)


def make_default_skill_specs() -> List[SkillSpec]:
    """Default known Vixana skill specs used when files are missing or sparse."""

    return [
        SkillSpec(
            skill_name="small_dataset",
            file_name="small_dataset.yaml",
            stage=StageName.STAGE_1_DATA_REASONING,
            category=SkillCategory.DATA_REASONING,
            description="Advises on small dataset validation, leakage risk, and conservative model choices.",
            triggers=["small_dataset", "low_rows"],
            mapped_tools=["ValidationStrategyTool", "ClassicalPortfolioTool"],
            mapped_kb_queries=["small tabular dataset validation model selection"],
        ),
        SkillSpec(
            skill_name="large_dataset_16gb",
            file_name="large_dataset_16gb.yaml",
            stage=StageName.STAGE_2_MODELING,
            category=SkillCategory.SCALE,
            description="Advises on memory-aware modeling for large datasets.",
            triggers=["large_dataset", "memory_pressure"],
            mapped_tools=["HPOBudgetCommanderTool", "ClassicalPortfolioTool"],
            mapped_kb_queries=["large tabular dataset memory efficient modeling"],
        ),
        SkillSpec(
            skill_name="many_features",
            file_name="many_features.yaml",
            stage=StageName.STAGE_2_MODELING,
            category=SkillCategory.FEATURE_ENGINEERING,
            description="Advises on many-feature datasets, feature selection, and ablation.",
            triggers=["many_features"],
            mapped_tools=["FeatureAblationSelectionTool", "RelationshipMiningTool"],
            mapped_kb_queries=["many features tabular feature selection ablation"],
            risk_flags=["selection_must_be_train_fold_only"],
        ),
        SkillSpec(
            skill_name="high_cardinality_categoricals",
            file_name="high_cardinality_categoricals.yaml",
            stage=StageName.STAGE_1_DATA_REASONING,
            category=SkillCategory.FEATURE_ENGINEERING,
            description="Advises on high-cardinality categorical encoding.",
            triggers=["high_cardinality"],
            mapped_tools=["CategoricalEncodingDecisionTool"],
            mapped_kb_queries=["high cardinality categorical encoding leakage safe"],
            risk_flags=["target_encoding_must_be_fold_safe"],
        ),
        SkillSpec(
            skill_name="imbalanced_classification",
            file_name="imbalanced_classification.yaml",
            stage=StageName.STAGE_2_MODELING,
            category=SkillCategory.IMBALANCE,
            description="Advises on class imbalance, threshold tuning, and metrics.",
            triggers=["class_imbalance"],
            mapped_tools=["ImbalanceThresholdTool"],
            mapped_kb_queries=["imbalanced classification threshold tuning calibration"],
            risk_flags=["metric_choice_must_match_problem"],
        ),
        SkillSpec(
            skill_name="sherlock_holmes",
            file_name="sherlock_holmes.yaml",
            stage=StageName.STAGE_1_DATA_REASONING,
            category=SkillCategory.LEAKAGE,
            description="Investigative data reasoning skill for leakage, suspicious columns, and hidden clues.",
            triggers=["leakage", "suspicious_columns", "id_like_columns"],
            mapped_tools=["LeakageInvestigatorTool", "DatasetDomainDetectiveTool"],
            mapped_kb_queries=["tabular leakage investigation validation ablation"],
            risk_flags=["must_ablate_not_blind_drop"],
        ),
        SkillSpec(
            skill_name="vixana_physics_math",
            file_name="vixana-physics-math.yaml",
            stage=StageName.STAGE_1_DATA_REASONING,
            category=SkillCategory.FEATURE_ENGINEERING,
            description="Advises on physics/math-derived tabular features for suitable domains.",
            triggers=["physics", "sports_combine", "measurements"],
            mapped_tools=["PhysicsMathTool", "FeatureAblationSelectionTool"],
            mapped_kb_queries=["physics inspired tabular feature engineering sports combine"],
            risk_flags=["must_ablate_against_raw_baseline"],
        ),
        SkillSpec(
            skill_name="stuck_sign_escape",
            file_name="stuck_sign_escape.yaml",
            stage=StageName.CROSS_STAGE,
            category=SkillCategory.RECOVERY,
            description="Advises on plateau/stuck recovery without premature Stage 3 escalation.",
            triggers=["plateau", "target_not_met", "flat_improvement"],
            mapped_tools=["ErrorForensicsTool", "GodSupervisorTool"],
            mapped_kb_queries=["tabular automl plateau recovery feature strategy"],
            risk_flags=["premature_stage_3_blocked"],
        ),
        SkillSpec(
            skill_name="adversarial_self_chat",
            file_name="adversarial_self_chat.yaml",
            stage=StageName.CROSS_STAGE,
            category=SkillCategory.SAFETY,
            description="Adversarial review skill for catching weak reasoning and unsafe decisions.",
            triggers=["critic_needed", "safety_review"],
            mapped_tools=["EvidenceLedgerAuditTool", "ToolDecisionReporterTool"],
            mapped_kb_queries=["model validation leakage critic review"],
        ),
        SkillSpec(
            skill_name="vixana_clue_swarm_escalation",
            file_name="vixana-clue-swarm-escalation.yaml",
            stage=StageName.STAGE_3_ADVANCED_LAB,
            category=SkillCategory.RECOVERY,
            description="Escalation skill for advanced-lab review after proper gate evidence.",
            triggers=["stage_3_gate_review", "advanced_lab"],
            mapped_tools=["Stage3GatekeeperTool", "ProtectedNeuralLabTool", "StrongerHPORetryTool"],
            mapped_kb_queries=["advanced tabular recovery neural fallback stronger hpo"],
            requires_stage_3_unlocked=True,
            risk_flags=["stage_3_locked_by_default"],
        ),
        SkillSpec(
            skill_name="custom_neural_architect",
            file_name="custom_neural_architect.yaml",
            stage=StageName.STAGE_3_ADVANCED_LAB,
            category=SkillCategory.ADVANCED_LAB,
            description="Advises on protected neural architecture only after Stage 3 unlock.",
            triggers=["stage_3_unlocked", "protected_neural"],
            mapped_tools=["ProtectedNeuralLabTool"],
            mapped_kb_queries=["tabular neural network fallback protected candidate"],
            requires_stage_3_unlocked=True,
            risk_flags=["protected_candidate", "cannot_demote_keeper"],
        ),
    ]


def make_skill_registry(
    skills_dir: str | Path = "backend/skills",
    include_defaults: bool = True,
) -> SkillRegistry:
    """
    Create a skill registry from default specs plus discovered YAML metadata.

    File-loaded specs override default specs with the same skill_name.
    """

    registry = SkillRegistry(make_default_skill_specs() if include_defaults else [])

    for path in discover_skill_files(skills_dir):
        try:
            spec = load_skill_spec_from_file(path)
            default = registry.get(spec.skill_name)

            if default is not None:
                spec = SkillSpec(
                    skill_name=spec.skill_name,
                    file_name=spec.file_name,
                    stage=spec.stage or default.stage,
                    category=spec.category or default.category,
                    description=spec.description or default.description,
                    triggers=spec.triggers or default.triggers,
                    mapped_tools=spec.mapped_tools or default.mapped_tools,
                    mapped_kb_queries=spec.mapped_kb_queries or default.mapped_kb_queries,
                    risk_flags=spec.risk_flags or default.risk_flags,
                    requires_stage_3_unlocked=(
                        spec.requires_stage_3_unlocked
                        or default.requires_stage_3_unlocked
                    ),
                    disabled_branch=spec.disabled_branch or default.disabled_branch,
                    source_path=spec.source_path,
                    loaded_from_file=True,
                    metadata=spec.metadata,
                )

            registry.register(spec)
        except Exception:
            # Skill files should not break the whole runtime.
            # Parse failures can be surfaced later by a report/audit tool.
            continue

    return registry


def match_default_skills(context: Mapping[str, Any]) -> List[JsonDict]:
    """Match default/discovered skills and return JSON-safe decisions."""

    registry = make_skill_registry()
    return [decision.to_dict() for decision in registry.match_skills(context)]


__all__ = [
    "JsonDict",
    "SkillCategory",
    "SkillDecision",
    "SkillRegistry",
    "SkillRouteDecision",
    "SkillSkipReason",
    "SkillSpec",
    "discover_skill_files",
    "infer_category_for_skill",
    "infer_stage_for_skill",
    "load_skill_spec_from_file",
    "make_default_skill_specs",
    "make_skill_registry",
    "match_default_skills",
    "route_skill",
    "simple_yaml_metadata",
    "validate_skill_route_decision",
    "validate_skill_spec",
]
