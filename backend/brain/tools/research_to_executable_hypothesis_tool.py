"""
Vixana Brain V2 Research To Executable Hypothesis Tool.

This module converts privacy-safe research findings into bounded executable
hypotheses for Vixana.

It does not perform search.
It does not call the internet.
It does not call LLMs.
It does not train models.
It does not promote models.
It does not export models.
It does not mutate BestModelKeeper.

Research is treated as advisory evidence only. Every hypothesis must later be
tested through validation, ablation, and BestModelKeeper comparison.
"""

from __future__ import annotations

import json
import re
from dataclasses import asdict, dataclass, field, is_dataclass
from enum import Enum
from pathlib import Path
from typing import Any, Dict, List, Mapping, Optional

try:
    from backend.brain.messages import StageName, to_json_safe, utc_now_iso
except Exception:  # pragma: no cover
    from datetime import datetime, timezone

    class StageName(str, Enum):
        STAGE_1_DATA_REASONING = "stage_1_data_reasoning"
        STAGE_2_MODELING = "stage_2_modeling"
        STAGE_3_ADVANCED_LAB = "stage_3_advanced_lab"
        CROSS_STAGE = "cross_stage"

    def utc_now_iso() -> str:
        return datetime.now(timezone.utc).isoformat()

    def to_json_safe(value: Any) -> Any:
        if isinstance(value, Enum):
            return value.value
        if value is None or isinstance(value, (str, int, float, bool)):
            return value
        if is_dataclass(value):
            return to_json_safe(asdict(value))
        if isinstance(value, Mapping):
            return {str(k): to_json_safe(v) for k, v in value.items()}
        if isinstance(value, (list, tuple, set)):
            return [to_json_safe(v) for v in value]
        return str(value)


JsonDict = Dict[str, Any]


class ResearchHypothesisDecision(str, Enum):
    PLAN_READY = "plan_ready"
    SKIP = "skip"
    DEFER = "defer"
    BLOCKED = "blocked"


class HypothesisRisk(str, Enum):
    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"
    CRITICAL = "critical"


class ResearchFindingType(str, Enum):
    VALIDATION = "validation"
    LEAKAGE = "leakage"
    MISSINGNESS = "missingness"
    CATEGORICAL_ENCODING = "categorical_encoding"
    FEATURE_ENGINEERING = "feature_engineering"
    HPO = "hpo"
    IMBALANCE = "imbalance"
    CALIBRATION = "calibration"
    ENSEMBLE = "ensemble"
    NEURAL = "neural"
    ADVANCED_ADAPTER = "advanced_adapter"
    GENERAL_MODELING = "general_modeling"
    UNSUPPORTED = "unsupported"


FORBIDDEN_CONTEXT_KEYS = {
    "raw_rows",
    "rows",
    "sample_rows",
    "samples",
    "raw_target_values",
    "target_values",
    "raw_predictions",
    "predictions",
    "validation_predictions",
    "test_predictions",
    "submission_predictions",
    "leaderboard_feedback",
    "raw_search_results",
    "raw_search_pages",
    "page_html",
    "html",
    "full_article",
    "full_text",
    "page_text",
    "scraped_text",
    "file_path",
    "filepath",
    "path",
    "absolute_path",
    "local_path",
    "secret",
    "secrets",
    "token",
    "api_key",
    "apikey",
    "password",
    "email",
    "phone",
    "address",
    "unique_ids",
    "identifiers",
    "uuid",
    "guid",
    "raw_text",
    "free_text_payload",
}


SUSPICIOUS_VALUE_PATTERNS = {
    "email": re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}"),
    "phone": re.compile(r"(?<!\d)(?:\+?\d[\d\s().-]{7,}\d)(?!\d)"),
    "absolute_path": re.compile(r"(/home/|/mnt/|/Users/|C:\\\\|D:\\\\|\\\\)"),
    "api_key_like": re.compile(r"(?i)(sk-|api[_-]?key|token|secret|password)"),
}


@dataclass(frozen=True)
class ResearchFinding:
    finding_id: str
    finding_type: ResearchFindingType
    claim: str
    method_name: str
    safe_source_label: str = "unknown"
    safe_source_domain: str = "unknown"
    evidence_summary: str = ""
    applicability: str = ""
    confidence: float = 0.5
    risk_flags: List[str] = field(default_factory=list)

    def to_dict(self) -> JsonDict:
        return to_json_safe(self)


@dataclass(frozen=True)
class ExecutableHypothesis:
    hypothesis_id: str
    claim: str
    stage_to_test: StageName
    required_tools: List[str]
    expected_artifacts: List[str]
    validation_requirement: str
    ablation_requirement: str
    expected_gain: float
    risk: HypothesisRisk
    risk_flags: List[str]
    blocked_if: List[str]
    source_finding_ids: List[str]
    promotion_rule: str = "BestModelKeeper only"

    def to_dict(self) -> JsonDict:
        return to_json_safe(self)


@dataclass(frozen=True)
class ResearchHypothesisReport:
    run_id: str
    stage: StageName
    decision: ResearchHypothesisDecision
    reason: str
    confidence: float
    research_is_proof: bool
    stage_3_allowed: bool
    search_redaction_passed: bool
    findings_received: int
    findings_used: int
    findings_skipped: List[JsonDict]
    executable_hypotheses: List[ExecutableHypothesis]
    blocked_actions: List[JsonDict]
    warnings: List[str]
    artifacts_to_write: List[str]
    trace_events_to_write: List[str]
    keeper_safety: JsonDict
    created_at: str = field(default_factory=utc_now_iso)

    def to_dict(self) -> JsonDict:
        return to_json_safe(self)


@dataclass(frozen=True)
class ResearchToExecutableHypothesisConfig:
    default_artifact_name: str = "research_to_executable_hypothesis_report.json"
    max_findings: int = 20
    max_hypotheses: int = 10
    min_confidence_to_use: float = 0.35


def _safe_stage(value: Any) -> StageName:
    try:
        return StageName(str(value))
    except Exception:
        return StageName.STAGE_3_ADVANCED_LAB


def _safe_float(value: Any, default: float = 0.0) -> float:
    try:
        return float(value)
    except Exception:
        return default


def _safe_bool(value: Any, default: bool = False) -> bool:
    if isinstance(value, bool):
        return value
    if isinstance(value, str):
        return value.strip().lower() in {"true", "1", "yes", "y"}
    if value is None:
        return default
    return bool(value)


def _as_str_list(value: Any) -> List[str]:
    if value is None:
        return []
    if isinstance(value, (list, tuple, set)):
        return [str(x) for x in value]
    return [str(value)]


def _clean_text(value: Any, max_len: int = 300) -> str:
    text = " ".join(str(value or "").split())
    if len(text) > max_len:
        return text[: max_len - 3] + "..."
    return text


def find_forbidden_context_keys(payload: Any) -> List[str]:
    found: List[str] = []

    def walk(obj: Any, prefix: str = "") -> None:
        if isinstance(obj, Mapping):
            for key, value in obj.items():
                key_str = str(key)
                key_norm = key_str.lower().strip()
                full_path = f"{prefix}.{key_str}" if prefix else key_str
                if key_norm in FORBIDDEN_CONTEXT_KEYS:
                    found.append(full_path)
                walk(value, full_path)
        elif isinstance(obj, (list, tuple)):
            for idx, item in enumerate(obj):
                walk(item, f"{prefix}[{idx}]")

    walk(payload)
    return found


def find_suspicious_values(payload: Any) -> List[str]:
    found: List[str] = []

    def walk(obj: Any, path: str = "") -> None:
        if isinstance(obj, Mapping):
            for key, value in obj.items():
                next_path = f"{path}.{key}" if path else str(key)
                walk(value, next_path)
        elif isinstance(obj, (list, tuple)):
            for idx, item in enumerate(obj):
                walk(item, f"{path}[{idx}]")
        elif isinstance(obj, str):
            for pattern_name, pattern in SUSPICIOUS_VALUE_PATTERNS.items():
                if pattern.search(obj):
                    found.append(f"{path}:{pattern_name}")

    walk(payload)
    return found


def validate_privacy_safe_context(context: Mapping[str, Any]) -> None:
    forbidden = find_forbidden_context_keys(context)
    suspicious = find_suspicious_values(context)
    if forbidden or suspicious:
        parts = []
        if forbidden:
            parts.append("forbidden key(s): " + ", ".join(forbidden))
        if suspicious:
            parts.append("suspicious value(s): " + ", ".join(suspicious))
        raise ValueError(
            "ResearchToExecutableHypothesisTool received unsafe search/research context: "
            + " | ".join(parts)
        )


def infer_finding_type(text: str) -> ResearchFindingType:
    value = text.lower()
    words = set(re.findall(r"\b[a-z0-9_-]+\b", value))

    if any(k in value for k in ["leakage", "target leakage", "data leakage", "duplicate leakage"]):
        return ResearchFindingType.LEAKAGE
    if (
        any(k in value for k in ["missing", "imputation", "impute"])
        or bool(words & {"mnar", "mar", "mcar"})
    ):
        return ResearchFindingType.MISSINGNESS
    if any(k in value for k in ["categorical", "high cardinality", "target encoding", "frequency encoding", "catboost"]):
        return ResearchFindingType.CATEGORICAL_ENCODING
    if any(k in value for k in ["feature engineering", "interaction", "ratio", "symbolic", "mrmr", "relieff", "shap"]):
        return ResearchFindingType.FEATURE_ENGINEERING
    if any(k in value for k in ["validation", "cross validation", "stratified", "group split", "time split"]):
        return ResearchFindingType.VALIDATION
    if any(k in value for k in ["hpo", "hyperparameter", "optuna", "random search", "bayesian"]):
        return ResearchFindingType.HPO
    if any(k in value for k in ["imbalance", "class weight", "threshold", "f1", "pr auc", "minority"]):
        return ResearchFindingType.IMBALANCE
    if any(k in value for k in ["calibration", "calibrated", "isotonic", "platt", "temperature scaling"]):
        return ResearchFindingType.CALIBRATION
    if any(k in value for k in ["ensemble", "blend", "stacking", "voting"]):
        return ResearchFindingType.ENSEMBLE
    if any(k in value for k in ["mlp", "neural", "deep learning", "dropout", "weight decay"]):
        return ResearchFindingType.NEURAL
    if any(k in value for k in ["tabnet", "ft-transformer", "ft transformer", "saint", "node", "tabpfn", "autogluon"]):
        return ResearchFindingType.ADVANCED_ADAPTER
    if any(k in value for k in ["text", "image", "multimodal", "time-series", "time series", "nlp", "computer vision"]):
        return ResearchFindingType.UNSUPPORTED

    return ResearchFindingType.GENERAL_MODELING


def parse_research_findings(context: Mapping[str, Any], config: ResearchToExecutableHypothesisConfig) -> List[ResearchFinding]:
    raw = context.get("research_findings", context.get("safe_research_findings", [])) or []
    if not isinstance(raw, list):
        return []

    findings: List[ResearchFinding] = []

    for idx, item in enumerate(raw[: config.max_findings], start=1):
        if not isinstance(item, Mapping):
            continue

        claim = _clean_text(item.get("claim", item.get("finding", item.get("summary", ""))))
        method_name = _clean_text(item.get("method_name", item.get("method", "")), max_len=120)
        evidence_summary = _clean_text(item.get("evidence_summary", item.get("evidence", "")))
        merged_text = " ".join([claim, method_name, evidence_summary])

        explicit_type = str(item.get("finding_type", item.get("type", ""))).strip()
        if explicit_type:
            try:
                finding_type = ResearchFindingType(explicit_type)
            except Exception:
                finding_type = infer_finding_type(merged_text)
        else:
            finding_type = infer_finding_type(merged_text)

        findings.append(
            ResearchFinding(
                finding_id=str(item.get("finding_id", f"research_finding_{idx:03d}")),
                finding_type=finding_type,
                claim=claim,
                method_name=method_name or finding_type.value,
                safe_source_label=_clean_text(item.get("safe_source_label", item.get("source_label", "unknown")), max_len=120),
                safe_source_domain=_clean_text(item.get("safe_source_domain", item.get("source_domain", "unknown")), max_len=120),
                evidence_summary=evidence_summary,
                applicability=_clean_text(item.get("applicability", "")),
                confidence=_safe_float(item.get("confidence", 0.5), 0.5),
                risk_flags=_as_str_list(item.get("risk_flags")),
            )
        )

    return findings


class ResearchToExecutableHypothesisTool:
    """Convert safe research findings into bounded experiment hypotheses."""

    tool_name = "ResearchToExecutableHypothesisTool"

    def __init__(self, config: Optional[ResearchToExecutableHypothesisConfig] = None) -> None:
        self.config = config or ResearchToExecutableHypothesisConfig()

    def decide(self, context: Mapping[str, Any]) -> ResearchHypothesisReport:
        validate_privacy_safe_context(context)

        run_id = str(context.get("run_id", "unknown_run"))
        stage = _safe_stage(context.get("stage", StageName.STAGE_3_ADVANCED_LAB.value))
        stage_3_allowed = _safe_bool(context.get("stage_3_allowed", False))
        stage_3_gate_passed = _safe_bool(context.get("stage_3_gate_passed", False))
        search_redaction_passed = _safe_bool(context.get("search_redaction_passed", False))
        tested_executor_exists = _safe_bool(context.get("tested_executor_exists", False))

        findings = parse_research_findings(context, self.config)

        if not search_redaction_passed:
            return self._blocked(
                run_id=run_id,
                stage=stage,
                stage_3_allowed=stage_3_allowed,
                search_redaction_passed=search_redaction_passed,
                findings_received=len(findings),
                reason="Search redaction has not passed. Research findings cannot be converted safely.",
                blocked_action="convert_research_without_search_redaction",
            )

        if not findings:
            return ResearchHypothesisReport(
                run_id=run_id,
                stage=stage,
                decision=ResearchHypothesisDecision.SKIP,
                reason="No safe research findings were provided.",
                confidence=0.9,
                research_is_proof=False,
                stage_3_allowed=stage_3_allowed,
                search_redaction_passed=search_redaction_passed,
                findings_received=0,
                findings_used=0,
                findings_skipped=[],
                executable_hypotheses=[],
                blocked_actions=self._blocked_actions(),
                warnings=[],
                artifacts_to_write=[self.config.default_artifact_name],
                trace_events_to_write=[
                    "research_to_hypothesis_started",
                    "no_research_findings",
                    "research_to_hypothesis_report_written",
                    "research_to_hypothesis_completed",
                ],
                keeper_safety=self._keeper_safety(),
            )

        hypotheses: List[ExecutableHypothesis] = []
        skipped: List[JsonDict] = []
        warnings: List[str] = []

        for finding in findings:
            if finding.confidence < self.config.min_confidence_to_use:
                skipped.append(
                    {
                        "finding_id": finding.finding_id,
                        "reason": "confidence_below_threshold",
                        "confidence": finding.confidence,
                    }
                )
                continue

            converted = self._convert_finding(
                finding=finding,
                stage_3_allowed=stage_3_allowed and stage_3_gate_passed,
                tested_executor_exists=tested_executor_exists,
            )

            if converted is None:
                skipped.append(
                    {
                        "finding_id": finding.finding_id,
                        "reason": "unsupported_or_unsafe_without_executor",
                        "finding_type": finding.finding_type.value,
                    }
                )
                warnings.append(
                    f"Skipped finding {finding.finding_id}: unsupported or unsafe without tested executor."
                )
                continue

            hypotheses.append(converted)

            if len(hypotheses) >= self.config.max_hypotheses:
                break

        if not hypotheses:
            return ResearchHypothesisReport(
                run_id=run_id,
                stage=stage,
                decision=ResearchHypothesisDecision.DEFER,
                reason="Research findings existed, but none could be converted into safe executable hypotheses.",
                confidence=0.8,
                research_is_proof=False,
                stage_3_allowed=stage_3_allowed,
                search_redaction_passed=search_redaction_passed,
                findings_received=len(findings),
                findings_used=0,
                findings_skipped=skipped,
                executable_hypotheses=[],
                blocked_actions=self._blocked_actions(),
                warnings=sorted(set(warnings)),
                artifacts_to_write=[self.config.default_artifact_name],
                trace_events_to_write=[
                    "research_to_hypothesis_started",
                    "research_findings_checked",
                    "research_findings_deferred",
                    "research_to_hypothesis_report_written",
                ],
                keeper_safety=self._keeper_safety(),
            )

        return ResearchHypothesisReport(
            run_id=run_id,
            stage=stage,
            decision=ResearchHypothesisDecision.PLAN_READY,
            reason="Safe research findings converted into bounded executable hypotheses.",
            confidence=0.84,
            research_is_proof=False,
            stage_3_allowed=stage_3_allowed,
            search_redaction_passed=search_redaction_passed,
            findings_received=len(findings),
            findings_used=len(hypotheses),
            findings_skipped=skipped,
            executable_hypotheses=hypotheses,
            blocked_actions=self._blocked_actions(),
            warnings=sorted(set(warnings + ["Research is advisory only; every hypothesis requires validation."])),
            artifacts_to_write=[self.config.default_artifact_name],
            trace_events_to_write=[
                "research_to_hypothesis_started",
                "research_privacy_checked",
                "research_findings_loaded",
                "research_findings_classified",
                "executable_hypotheses_created",
                "research_to_hypothesis_report_written",
                "research_to_hypothesis_completed",
            ],
            keeper_safety=self._keeper_safety(),
        )

    def save_report(self, report: ResearchHypothesisReport, output_dir: str | Path) -> Path:
        output_path = Path(output_dir) / self.config.default_artifact_name
        output_path.parent.mkdir(parents=True, exist_ok=True)
        output_path.write_text(
            json.dumps(report.to_dict(), indent=2, ensure_ascii=False),
            encoding="utf-8",
        )
        return output_path

    def decide_and_save(self, context: Mapping[str, Any], output_dir: str | Path) -> ResearchHypothesisReport:
        report = self.decide(context)
        self.save_report(report, output_dir)
        return report

    def _convert_finding(
        self,
        *,
        finding: ResearchFinding,
        stage_3_allowed: bool,
        tested_executor_exists: bool,
    ) -> Optional[ExecutableHypothesis]:
        finding_type = finding.finding_type
        base_id = finding.finding_id.replace(" ", "_").lower()

        if finding_type == ResearchFindingType.VALIDATION:
            return ExecutableHypothesis(
                hypothesis_id=f"research_validation_{base_id}",
                claim=finding.claim or "Research suggests validation strategy should be reviewed.",
                stage_to_test=StageName.STAGE_2_MODELING,
                required_tools=["ValidationStrategyTool", "ModelComparisonReporterTool"],
                expected_artifacts=["validation_strategy_report.json", "model_comparison_report.json"],
                validation_requirement="Review validation strategy before trusting candidate scores.",
                ablation_requirement="No feature ablation required unless validation review finds feature leakage.",
                expected_gain=0.0,
                risk=HypothesisRisk.HIGH,
                risk_flags=["validation_reliability_required", "research_is_not_proof"],
                blocked_if=["raw_data_required", "validation_strategy_missing"],
                source_finding_ids=[finding.finding_id],
            )

        if finding_type == ResearchFindingType.LEAKAGE:
            return ExecutableHypothesis(
                hypothesis_id=f"research_leakage_{base_id}",
                claim=finding.claim or "Research suggests leakage review is needed.",
                stage_to_test=StageName.STAGE_1_DATA_REASONING,
                required_tools=["LeakageInvestigatorTool", "FeatureAblationSelectionTool"],
                expected_artifacts=["leakage_investigation_report.json", "feature_ablation_selection_report.json"],
                validation_requirement="Suspicious columns must be ablated using same validation strategy.",
                ablation_requirement="Required: compare with and without suspicious/ID-like columns.",
                expected_gain=0.0,
                risk=HypothesisRisk.CRITICAL,
                risk_flags=["validation_leakage_risk", "must_ablate_not_blind_drop"],
                blocked_if=["critical_leakage_unresolved"],
                source_finding_ids=[finding.finding_id],
            )

        if finding_type == ResearchFindingType.MISSINGNESS:
            return ExecutableHypothesis(
                hypothesis_id=f"research_missingness_{base_id}",
                claim=finding.claim or "Research suggests missingness handling may improve validation.",
                stage_to_test=StageName.STAGE_2_MODELING,
                required_tools=["MissingnessMechanismTool", "FeatureAblationSelectionTool"],
                expected_artifacts=["missingness_strategy_report.json", "feature_ablation_selection_report.json"],
                validation_requirement="Imputation and indicators must be fit inside train folds.",
                ablation_requirement="Compare baseline imputation vs indicators/alternative imputation.",
                expected_gain=0.01,
                risk=HypothesisRisk.MEDIUM,
                risk_flags=["must_ablate_missingness_strategy", "train_fold_only_imputation"],
                blocked_if=["target_invalid", "validation_strategy_missing"],
                source_finding_ids=[finding.finding_id],
            )

        if finding_type == ResearchFindingType.CATEGORICAL_ENCODING:
            return ExecutableHypothesis(
                hypothesis_id=f"research_categorical_{base_id}",
                claim=finding.claim or "Research suggests categorical encoding strategy should be tested.",
                stage_to_test=StageName.STAGE_2_MODELING,
                required_tools=["CategoricalEncodingDecisionTool", "FeatureAblationSelectionTool"],
                expected_artifacts=["categorical_encoding_decision_report.json", "feature_ablation_selection_report.json"],
                validation_requirement="Encoders must be fit inside train folds; target encoding must be fold-safe.",
                ablation_requirement="Compare safe encoding alternatives against current baseline.",
                expected_gain=0.01,
                risk=HypothesisRisk.HIGH,
                risk_flags=["categorical_strategy_ablation", "target_encoding_must_be_fold_safe"],
                blocked_if=["unsafe_target_encoding", "validation_strategy_missing"],
                source_finding_ids=[finding.finding_id],
            )

        if finding_type == ResearchFindingType.FEATURE_ENGINEERING:
            return ExecutableHypothesis(
                hypothesis_id=f"research_features_{base_id}",
                claim=finding.claim or "Research suggests feature interactions may improve performance.",
                stage_to_test=StageName.STAGE_2_MODELING,
                required_tools=["RelationshipMiningTool", "FeatureAblationSelectionTool"],
                expected_artifacts=["relationship_mining_report.json", "feature_ablation_selection_report.json"],
                validation_requirement="Generated features must be bounded and compared with same split.",
                ablation_requirement="Required: compare baseline vs generated feature family.",
                expected_gain=0.02,
                risk=HypothesisRisk.MEDIUM,
                risk_flags=["generated_features_must_be_ablated", "feature_explosion_cap_required"],
                blocked_if=["unbounded_feature_generation", "raw_baseline_missing"],
                source_finding_ids=[finding.finding_id],
            )

        if finding_type == ResearchFindingType.HPO:
            return ExecutableHypothesis(
                hypothesis_id=f"research_hpo_{base_id}",
                claim=finding.claim or "Research suggests HPO search space should be adjusted.",
                stage_to_test=StageName.STAGE_2_MODELING,
                required_tools=["HPOBudgetCommanderTool", "ModelComparisonReporterTool"],
                expected_artifacts=["hpo_budget_plan.json", "hpo_trial_summary.json"],
                validation_requirement="HPO must use selected validation strategy and bounded trials.",
                ablation_requirement="No feature ablation required unless HPO depends on feature plan.",
                expected_gain=0.02,
                risk=HypothesisRisk.MEDIUM,
                risk_flags=["invalid_param_combos_must_be_filtered", "no_single_family_monopoly"],
                blocked_if=["validation_unreliable", "hpo_budget_exhausted"],
                source_finding_ids=[finding.finding_id],
            )

        if finding_type == ResearchFindingType.IMBALANCE:
            return ExecutableHypothesis(
                hypothesis_id=f"research_imbalance_{base_id}",
                claim=finding.claim or "Research suggests imbalance or threshold strategy should be tested.",
                stage_to_test=StageName.STAGE_2_MODELING,
                required_tools=["ImbalanceThresholdTool", "ModelComparisonReporterTool"],
                expected_artifacts=["imbalance_threshold_report.json", "model_comparison_report.json"],
                validation_requirement="Thresholds/class weights must be validation-safe and default threshold must be reported.",
                ablation_requirement="Compare unweighted/default-threshold model against class-weight/threshold variants.",
                expected_gain=0.02,
                risk=HypothesisRisk.MEDIUM,
                risk_flags=["threshold_must_be_validation_safe", "default_threshold_score_must_be_reported"],
                blocked_if=["probabilities_missing_for_threshold_tuning", "validation_strategy_missing"],
                source_finding_ids=[finding.finding_id],
            )

        if finding_type == ResearchFindingType.CALIBRATION:
            return ExecutableHypothesis(
                hypothesis_id=f"research_calibration_{base_id}",
                claim=finding.claim or "Research suggests probability calibration should be reviewed.",
                stage_to_test=StageName.STAGE_2_MODELING,
                required_tools=["CalibrationUncertaintyTool", "ModelComparisonReporterTool"],
                expected_artifacts=["calibration_uncertainty_report.json", "model_comparison_report.json"],
                validation_requirement="Calibration must use validation-safe calibration folds or OOF predictions.",
                ablation_requirement="Compare calibrated vs uncalibrated probability/threshold behavior.",
                expected_gain=0.01,
                risk=HypothesisRisk.MEDIUM,
                risk_flags=["calibration_must_be_validation_safe"],
                blocked_if=["probabilities_unavailable", "test_set_calibration"],
                source_finding_ids=[finding.finding_id],
            )

        if finding_type == ResearchFindingType.ENSEMBLE:
            return ExecutableHypothesis(
                hypothesis_id=f"research_ensemble_{base_id}",
                claim=finding.claim or "Research suggests ensembling may improve score.",
                stage_to_test=StageName.STAGE_2_MODELING,
                required_tools=["EnsemblePromotionPolicyTool", "ModelComparisonReporterTool"],
                expected_artifacts=["ensemble_promotion_policy_report.json", "model_comparison_report.json"],
                validation_requirement="Ensemble must use same validation or OOF-safe predictions.",
                ablation_requirement="Compare ensemble candidate against current BestModelKeeper model.",
                expected_gain=0.01,
                risk=HypothesisRisk.HIGH,
                risk_flags=["no_test_set_blending", "ensemble_must_compare_to_keeper"],
                blocked_if=["fewer_than_two_candidates", "test_predictions_used"],
                source_finding_ids=[finding.finding_id],
            )

        if finding_type == ResearchFindingType.NEURAL:
            if not stage_3_allowed:
                return None
            return ExecutableHypothesis(
                hypothesis_id=f"research_neural_{base_id}",
                claim=finding.claim or "Research suggests protected neural candidate may be tested.",
                stage_to_test=StageName.STAGE_3_ADVANCED_LAB,
                required_tools=["ProtectedNeuralLabTool", "ModelComparisonReporterTool"],
                expected_artifacts=["protected_neural_lab_report.json", "model_comparison_report.json"],
                validation_requirement="Neural candidate requires Stage 3 gate pass and selected validation strategy.",
                ablation_requirement="Compare protected neural candidate against keeper; lower score is trained_not_promoted.",
                expected_gain=0.02,
                risk=HypothesisRisk.HIGH,
                risk_flags=["neural_candidate_is_protected", "no_keeper_demotion", "stage_3_gate_required"],
                blocked_if=["stage_3_gate_not_passed", "unbounded_neural_hpo"],
                source_finding_ids=[finding.finding_id],
            )

        if finding_type == ResearchFindingType.ADVANCED_ADAPTER:
            if not stage_3_allowed or not tested_executor_exists:
                return None
            return ExecutableHypothesis(
                hypothesis_id=f"research_adapter_{base_id}",
                claim=finding.claim or "Research suggests advanced tabular adapter may be tested.",
                stage_to_test=StageName.STAGE_3_ADVANCED_LAB,
                required_tools=["AdvancedTabularAdapterTool", "ModelComparisonReporterTool"],
                expected_artifacts=["advanced_tabular_adapters_report.json", "model_comparison_report.json"],
                validation_requirement="Adapter requires Stage 3 gate pass, dependency availability, and tested executor.",
                ablation_requirement="Compare protected adapter candidate against keeper; lower score is trained_not_promoted.",
                expected_gain=0.02,
                risk=HypothesisRisk.HIGH,
                risk_flags=["tested_executor_required", "no_auto_dependency_install", "no_keeper_demotion"],
                blocked_if=["stage_3_gate_not_passed", "dependency_missing", "executor_missing"],
                source_finding_ids=[finding.finding_id],
            )

        if finding_type == ResearchFindingType.UNSUPPORTED:
            return None

        return ExecutableHypothesis(
            hypothesis_id=f"research_general_{base_id}",
            claim=finding.claim or "Research suggests a general modeling improvement should be tested.",
            stage_to_test=StageName.STAGE_2_MODELING,
            required_tools=["ModelComparisonReporterTool", "EvidenceLedgerAuditTool"],
            expected_artifacts=["model_comparison_report.json", "research_to_executable_hypothesis_report.json"],
            validation_requirement="Convert to a specific tool-backed hypothesis before execution.",
            ablation_requirement="Ablation required if feature, encoding, or preprocessing changes are involved.",
            expected_gain=0.0,
            risk=HypothesisRisk.MEDIUM,
            risk_flags=["research_is_not_proof", "specific_tool_required_before_execution"],
            blocked_if=["no_tool_mapping", "validation_strategy_missing"],
            source_finding_ids=[finding.finding_id],
        )

    def _blocked(
        self,
        *,
        run_id: str,
        stage: StageName,
        stage_3_allowed: bool,
        search_redaction_passed: bool,
        findings_received: int,
        reason: str,
        blocked_action: str,
    ) -> ResearchHypothesisReport:
        return ResearchHypothesisReport(
            run_id=run_id,
            stage=stage,
            decision=ResearchHypothesisDecision.BLOCKED,
            reason=reason,
            confidence=0.95,
            research_is_proof=False,
            stage_3_allowed=stage_3_allowed,
            search_redaction_passed=search_redaction_passed,
            findings_received=findings_received,
            findings_used=0,
            findings_skipped=[],
            executable_hypotheses=[],
            blocked_actions=[
                *self._blocked_actions(),
                {
                    "action": blocked_action,
                    "reason": reason,
                    "risk": "critical",
                },
            ],
            warnings=[reason],
            artifacts_to_write=[self.config.default_artifact_name],
            trace_events_to_write=[
                "research_to_hypothesis_started",
                "research_to_hypothesis_blocked",
                "research_to_hypothesis_report_written",
            ],
            keeper_safety=self._keeper_safety(),
        )

    @staticmethod
    def _blocked_actions() -> List[JsonDict]:
        return [
            {
                "action": "treat_research_as_proof",
                "reason": "Research creates hypotheses only; validation and ablation are required.",
                "risk": "high",
            },
            {
                "action": "execute_research_suggestion_directly",
                "reason": "Research suggestions must route through Vixana tools and validation.",
                "risk": "critical",
            },
            {
                "action": "promote_from_research",
                "reason": "Research cannot promote models. BestModelKeeper is the only promotion authority.",
                "risk": "critical",
            },
            {
                "action": "use_raw_data_in_research_context",
                "reason": "Only SearchRedactionTool-approved context is allowed.",
                "risk": "critical",
            },
            {
                "action": "run_unsupported_branch_without_executor",
                "reason": "Text/image/multimodal/time-series branches require tested executor support.",
                "risk": "critical",
            },
        ]

    @staticmethod
    def _keeper_safety() -> JsonDict:
        return {
            "can_promote_model": False,
            "can_export_model": False,
            "can_mutate_best_model_keeper": False,
            "promotion_rule": "BestModelKeeper only",
        }


def run_tool(context: Mapping[str, Any], output_dir: Optional[str | Path] = None) -> JsonDict:
    tool = ResearchToExecutableHypothesisTool()
    report = tool.decide(context)
    if output_dir is not None:
        tool.save_report(report, output_dir)
    return report.to_dict()


__all__ = [
    "ExecutableHypothesis",
    "HypothesisRisk",
    "ResearchFinding",
    "ResearchFindingType",
    "ResearchHypothesisDecision",
    "ResearchHypothesisReport",
    "ResearchToExecutableHypothesisConfig",
    "ResearchToExecutableHypothesisTool",
    "find_forbidden_context_keys",
    "find_suspicious_values",
    "infer_finding_type",
    "parse_research_findings",
    "run_tool",
    "validate_privacy_safe_context",
]
