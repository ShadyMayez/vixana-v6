from __future__ import annotations

import dataclasses
import datetime
import json
import re
from pathlib import Path
from typing import Any, Mapping

from .catalog_registry import (
    build_unified_hypothesis_catalog,
    summarize_unified_catalog,
    validate_unified_catalog,
    HypothesisCatalogRegistry,
)
from .compatibility_filter import rank_hypotheses_for_context
from .candidate_signature_registry import (
    build_candidate_signature_registry,
    _contains_private_pattern,
    _redact_text,
    _redact_dict_privacy,
)
from .candidate_queue_builder import (
    CandidateQueueBuilder,
    CandidateQueueBuilderConfig,
    STAGE_2_BATCH_ARTIFACT,
    STAGE_3_BATCH_ARTIFACT,
)

HYPOTHESIS_SELECTION_REPORT_ARTIFACT = "hypothesis_selection_report.json"
HYPOTHESIS_SELECTION_TRACE_ARTIFACT = "hypothesis_selection_trace.jsonl"
HYPOTHESIS_PIPELINE_SUMMARY_ARTIFACT = "hypothesis_pipeline_summary.json"


@dataclasses.dataclass
class HypothesisSelectorConfig:
    max_returned_hypotheses: int = 50
    max_queue_size: int = 30
    stage_2_batch_size: int = 3
    stage_3_batch_size: int = 2
    allow_unavailable_optional_dependencies: bool = True
    block_duplicate_hypotheses: bool = True
    block_stage_3_without_gate: bool = True
    write_trace: bool = True
    sanitize_reports: bool = True

    def to_dict(self) -> dict[str, Any]:
        return dataclasses.asdict(self)


@dataclasses.dataclass
class HypothesisSelectionTraceEvent:
    event_id: str
    event_type: str
    stage: str
    run_id: str
    message: str
    artifact: str
    metadata: dict[str, Any]
    created_at: str

    def to_dict(self) -> dict[str, Any]:
        return {
            "event_id": self.event_id,
            "event_type": self.event_type,
            "stage": self.stage,
            "run_id": self.run_id,
            "message": self.message,
            "artifact": self.artifact,
            "metadata": _redact_dict_privacy(self.metadata),
            "created_at": self.created_at,
        }


@dataclasses.dataclass
class HypothesisSelectionPipelineReport:
    run_id: str
    stage: str
    task_type: str
    catalog_count: int
    compatibility_selected_count: int
    compatibility_blocked_count: int
    signature_registry_size: int
    duplicate_count: int
    queue_size: int
    selected_batch_size: int
    stage_3_gate_passed: bool
    selected_hypothesis_ids: list[str]
    selected_candidate_signature_ids: list[str]
    selected_batch_artifact: str
    catalog_summary: dict[str, Any]
    compatibility_report: dict[str, Any]
    signature_registry_report: dict[str, Any]
    candidate_queue_report: dict[str, Any]
    warnings: list[str]
    trace_events: list[HypothesisSelectionTraceEvent]
    artifacts_written: list[str]
    keeper_safety: dict[str, Any]

    def to_dict(self) -> dict[str, Any]:
        return {
            "run_id": self.run_id,
            "stage": self.stage,
            "task_type": self.task_type,
            "catalog_count": self.catalog_count,
            "compatibility_selected_count": self.compatibility_selected_count,
            "compatibility_blocked_count": self.compatibility_blocked_count,
            "signature_registry_size": self.signature_registry_size,
            "duplicate_count": self.duplicate_count,
            "queue_size": self.queue_size,
            "selected_batch_size": self.selected_batch_size,
            "stage_3_gate_passed": self.stage_3_gate_passed,
            "selected_hypothesis_ids": self.selected_hypothesis_ids,
            "selected_candidate_signature_ids": self.selected_candidate_signature_ids,
            "selected_batch_artifact": self.selected_batch_artifact,
            "catalog_summary": self.catalog_summary,
            "compatibility_report": self.compatibility_report,
            "signature_registry_report": self.signature_registry_report,
            "candidate_queue_report": self.candidate_queue_report,
            "warnings": self.warnings,
            "trace_events": [ev.to_dict() for ev in self.trace_events],
            "artifacts_written": self.artifacts_written,
            "keeper_safety": self.keeper_safety,
        }


def normalize_selector_context(context: Mapping[str, Any] | None) -> dict[str, Any]:
    ctx = dict(context) if context else {}
    norm = {}

    norm["run_id"] = ctx.get("run_id") or "unknown_run"
    norm["stage"] = (
        ctx.get("stage") or ctx.get("active_stage") or ctx.get("current_stage") or "stage_2_modeling"
    )
    norm["task_type"] = (
        ctx.get("task_type") or ctx.get("target_type") or ctx.get("problem_type") or "binary_classification"
    )
    norm["dataset_profile"] = ctx.get("dataset_profile") or ctx.get("profile") or ctx.get("data_profile") or {}
    norm["prepared_data_contract"] = (
        ctx.get("prepared_data_contract") or ctx.get("contract") or ctx.get("stage_1_contract") or {}
    )
    norm["stage_3_gate_passed"] = (
        ctx.get("stage_3_gate_passed") or ctx.get("stage3_gate_passed") or ctx.get("advanced_gate_passed") or False
    )
    norm["remaining_budget"] = ctx.get("remaining_budget") or ctx.get("budget") or {}
    norm["optional_dependencies_available"] = (
        ctx.get("optional_dependencies_available")
        or ctx.get("installed_optional_dependencies")
        or ctx.get("available_dependencies")
        or []
    )
    norm["previous_candidate_signatures"] = (
        ctx.get("previous_candidate_signatures")
        or ctx.get("candidate_history")
        or ctx.get("previous_candidates")
        or []
    )

    if "problem_signals" in ctx:
        norm["problem_signals"] = ctx["problem_signals"]

    # pass cycle_number
    if "cycle_number" in ctx:
        norm["cycle_number"] = ctx["cycle_number"]

    return norm


def extract_contract_version(contract: Mapping[str, Any] | None) -> str:
    if not contract:
        return "unknown_contract"
    return contract.get("contract_version") or contract.get("version") or "unknown_contract"


def extract_feature_contract_hash(contract: Mapping[str, Any] | None) -> str:
    if not contract:
        return "unknown_feature_contract"
    return contract.get("feature_contract_hash") or contract.get("feature_hash") or "unknown_feature_contract"


def extract_validation_strategy_id(contract: Mapping[str, Any] | None) -> str:
    if not contract:
        return "unknown_validation_strategy"
    return contract.get("validation_strategy_id") or contract.get("validation_id") or "unknown_validation_strategy"


def safe_artifact_label(path_or_name: object) -> str:
    if not path_or_name:
        return ""
    val = str(path_or_name)
    if _contains_private_pattern(val):
        return "[redacted]"
    try:
        p = Path(val)
        return p.name
    except Exception:
        return val


def sanitize_selector_value(value: object) -> object:
    if isinstance(value, str):
        if _contains_private_pattern(value):
            return _redact_text(value)
        return value
    if isinstance(value, dict):
        return _redact_dict_privacy(dict(value))
    if isinstance(value, (list, tuple)):
        return [sanitize_selector_value(item) for item in value]
    return value


class HypothesisSelector:
    def __init__(self, config: HypothesisSelectorConfig | None = None) -> None:
        self.config = config or HypothesisSelectorConfig()

    def select(
        self,
        context: Mapping[str, Any],
        output_dir: str | Path | None = None,
    ) -> HypothesisSelectionPipelineReport:
        norm_ctx = normalize_selector_context(context)
        warnings = []
        trace_events = []

        def add_trace(event_type: str, message: str, artifact: str = "", metadata: dict[str, Any] | None = None):
            ev = HypothesisSelectionTraceEvent(
                event_id=f"evt_{len(trace_events) + 1}_{datetime.datetime.utcnow().timestamp()}",
                event_type=event_type,
                stage=norm_ctx["stage"],
                run_id=norm_ctx["run_id"],
                message=message,
                artifact=artifact,
                metadata=metadata or {},
                created_at=datetime.datetime.utcnow().isoformat() + "Z",
            )
            trace_events.append(ev)

        # Step 1: Load catalog
        try:
            catalog = build_unified_hypothesis_catalog()
            catalog_summary = summarize_unified_catalog()
            validate_unified_catalog()
            catalog_count = len(catalog)
            add_trace(
                "catalog_loaded",
                f"Loaded {catalog_count} hypotheses from unified catalog",
                metadata={"catalog_count": catalog_count},
            )
        except Exception as e:
            catalog = []
            catalog_summary = {}
            catalog_count = 0
            warnings.append(f"Catalog loading or validation failed: {str(e)}")
            add_trace("selector_warning", f"Catalog loading failed: {str(e)}")

        # Step 2: Compatibility filter
        comp_report = rank_hypotheses_for_context(norm_ctx)
        add_trace(
            "compatibility_scored",
            f"Compatibility filter completed. Selected: {comp_report.selected_count}, Blocked: {comp_report.blocked_count}",
            metadata={
                "selected_count": comp_report.selected_count,
                "blocked_count": comp_report.blocked_count,
            },
        )

        # Step 3: Resolve templates
        registry = HypothesisCatalogRegistry(catalog)
        templates = []
        for item in comp_report.top_hypotheses:
            t = registry.get(item.hypothesis_id)
            if t:
                templates.append(t)
        add_trace(
            "templates_resolved",
            f"Resolved {len(templates)} templates from compatibility report",
            metadata={"templates_count": len(templates)},
        )

        # Step 4: Build candidate signatures
        contract = norm_ctx["prepared_data_contract"]
        contract_version = extract_contract_version(contract)
        feature_contract_hash = extract_feature_contract_hash(contract)
        validation_strategy_id = extract_validation_strategy_id(contract)

        sig_report = build_candidate_signature_registry(
            templates=templates,
            task_type=norm_ctx["task_type"],
            prepared_data_contract_version=contract_version,
            feature_contract_hash=feature_contract_hash,
            validation_strategy_id=validation_strategy_id,
            run_id=norm_ctx["run_id"],
        )
        add_trace(
            "candidate_signatures_built",
            f"Built candidate signature registry with size {sig_report.registry_size}",
            metadata={
                "registry_size": sig_report.registry_size,
                "duplicate_count": sig_report.exact_duplicate_count,
            },
        )

        # Step 5: Build candidate queue
        q_config = CandidateQueueBuilderConfig(
            max_queue_size=self.config.max_queue_size,
            stage_2_batch_size=self.config.stage_2_batch_size,
            stage_3_batch_size=self.config.stage_3_batch_size,
            block_stage_3_without_gate=self.config.block_stage_3_without_gate,
        )
        queue_builder = CandidateQueueBuilder(q_config)
        queue_report = queue_builder.build_queue(
            scored_hypotheses=comp_report.top_hypotheses,
            signature_records=sig_report.records,
            stage=norm_ctx["stage"],
            task_type=norm_ctx["task_type"],
            prepared_data_contract_version=contract_version,
            feature_contract_hash=feature_contract_hash,
            validation_strategy_id=validation_strategy_id,
            stage_3_gate_passed=norm_ctx["stage_3_gate_passed"],
            cycle_number=norm_ctx.get("cycle_number") or 1,
            remaining_budget=norm_ctx["remaining_budget"],
            previous_candidate_history=norm_ctx["previous_candidate_signatures"],
        )
        add_trace(
            "candidate_queue_built",
            f"Candidate queue built with size {queue_report.queue_size}",
            metadata={"queue_size": queue_report.queue_size},
        )
        add_trace(
            "batch_selected",
            f"Selected batch with size {queue_report.selected_batch_size} for stage {norm_ctx['stage']}",
            metadata={
                "batch_size": queue_report.selected_batch_size,
                "batch_id": queue_report.selected_batch.batch_id,
            },
        )

        selected_hypothesis_ids = [item.hypothesis_id for item in queue_report.selected_batch.items]
        selected_candidate_signature_ids = [
            item.candidate_signature_id for item in queue_report.selected_batch.items
        ]

        batch_fn = STAGE_3_BATCH_ARTIFACT if norm_ctx["stage"] == "stage_3_advanced_lab" else STAGE_2_BATCH_ARTIFACT

        report = HypothesisSelectionPipelineReport(
            run_id=norm_ctx["run_id"],
            stage=norm_ctx["stage"],
            task_type=norm_ctx["task_type"],
            catalog_count=catalog_count,
            compatibility_selected_count=comp_report.selected_count,
            compatibility_blocked_count=comp_report.blocked_count,
            signature_registry_size=sig_report.registry_size,
            duplicate_count=sig_report.exact_duplicate_count,
            queue_size=queue_report.queue_size,
            selected_batch_size=queue_report.selected_batch_size,
            stage_3_gate_passed=norm_ctx["stage_3_gate_passed"],
            selected_hypothesis_ids=selected_hypothesis_ids,
            selected_candidate_signature_ids=selected_candidate_signature_ids,
            selected_batch_artifact=batch_fn,
            catalog_summary=catalog_summary,
            compatibility_report=comp_report.to_dict(),
            signature_registry_report=sig_report.to_dict(),
            candidate_queue_report=queue_report.to_dict(),
            warnings=warnings,
            trace_events=trace_events,
            artifacts_written=[],
            keeper_safety={
                "promotion_rule": "BestModelKeeper only",
                "can_train_models": False,
                "can_promote_model": False,
                "can_export_model": False,
                "can_mutate_scores": False,
                "can_mutate_best_model_keeper": False,
            },
        )

        # Step 6: Save artifacts
        if output_dir:
            self.save_report(report, output_dir)
            self.save_summary(report, output_dir)
            queue_builder.save_report(queue_report, output_dir)
            queue_builder.save_batch(queue_report.selected_batch, output_dir)

            add_trace(
                "artifacts_written",
                "Wrote selection artifacts to output directory",
                artifact=safe_artifact_label(output_dir),
            )

            if self.config.write_trace:
                self.write_trace(report, output_dir)

            report.artifacts_written = [
                HYPOTHESIS_SELECTION_REPORT_ARTIFACT,
                HYPOTHESIS_PIPELINE_SUMMARY_ARTIFACT,
                "candidate_queue.json",
                batch_fn,
                "candidate_queue_trace.jsonl",
            ]
            if self.config.write_trace:
                report.artifacts_written.append(HYPOTHESIS_SELECTION_TRACE_ARTIFACT)

        add_trace("selector_completed", "Unified selection pipeline finished successfully.")

        # Step 7: Sanitize report
        if self.config.sanitize_reports:
            report = self._sanitize_report(report)

        return report

    def _sanitize_report(self, report: HypothesisSelectionPipelineReport) -> HypothesisSelectionPipelineReport:
        sanitized_traces = []
        for ev in report.trace_events:
            sanitized_traces.append(
                HypothesisSelectionTraceEvent(
                    event_id=ev.event_id,
                    event_type=ev.event_type,
                    stage=ev.stage,
                    run_id=ev.run_id,
                    message=_redact_text(ev.message),
                    artifact=safe_artifact_label(ev.artifact),
                    metadata=_redact_dict_privacy(ev.metadata),
                    created_at=ev.created_at,
                )
            )

        comp_rep = _redact_dict_privacy(report.compatibility_report)
        sig_rep = _redact_dict_privacy(report.signature_registry_report)
        queue_rep = _redact_dict_privacy(report.candidate_queue_report)

        return HypothesisSelectionPipelineReport(
            run_id=report.run_id,
            stage=report.stage,
            task_type=report.task_type,
            catalog_count=report.catalog_count,
            compatibility_selected_count=report.compatibility_selected_count,
            compatibility_blocked_count=report.compatibility_blocked_count,
            signature_registry_size=report.signature_registry_size,
            duplicate_count=report.duplicate_count,
            queue_size=report.queue_size,
            selected_batch_size=report.selected_batch_size,
            stage_3_gate_passed=report.stage_3_gate_passed,
            selected_hypothesis_ids=report.selected_hypothesis_ids,
            selected_candidate_signature_ids=report.selected_candidate_signature_ids,
            selected_batch_artifact=report.selected_batch_artifact,
            catalog_summary=_redact_dict_privacy(report.catalog_summary),
            compatibility_report=comp_rep,
            signature_registry_report=sig_rep,
            candidate_queue_report=queue_rep,
            warnings=[_redact_text(w) for w in report.warnings],
            trace_events=sanitized_traces,
            artifacts_written=report.artifacts_written,
            keeper_safety=report.keeper_safety,
        )

    def save_report(
        self,
        report: HypothesisSelectionPipelineReport,
        output_dir: str | Path,
    ) -> Path:
        p_dir = Path(output_dir)
        p_dir.mkdir(parents=True, exist_ok=True)

        path = p_dir / HYPOTHESIS_SELECTION_REPORT_ARTIFACT
        with open(path, "w", encoding="utf-8") as f:
            json.dump(report.to_dict(), f, indent=2)
        return path

    def save_summary(
        self,
        report: HypothesisSelectionPipelineReport,
        output_dir: str | Path,
    ) -> Path:
        p_dir = Path(output_dir)
        p_dir.mkdir(parents=True, exist_ok=True)

        path = p_dir / HYPOTHESIS_PIPELINE_SUMMARY_ARTIFACT
        summary_data = {
            "run_id": report.run_id,
            "stage": report.stage,
            "task_type": report.task_type,
            "catalog_count": report.catalog_count,
            "compatibility_selected_count": report.compatibility_selected_count,
            "signature_registry_size": report.signature_registry_size,
            "queue_size": report.queue_size,
            "selected_batch_size": report.selected_batch_size,
            "selected_hypothesis_ids": report.selected_hypothesis_ids,
            "warnings": report.warnings,
            "keeper_safety": report.keeper_safety,
        }
        with open(path, "w", encoding="utf-8") as f:
            json.dump(summary_data, f, indent=2)
        return path

    def write_trace(
        self,
        report: HypothesisSelectionPipelineReport,
        output_dir: str | Path,
    ) -> Path:
        p_dir = Path(output_dir)
        p_dir.mkdir(parents=True, exist_ok=True)

        path = p_dir / HYPOTHESIS_SELECTION_TRACE_ARTIFACT
        with open(path, "w", encoding="utf-8") as f:
            for ev in report.trace_events:
                f.write(json.dumps(ev.to_dict()) + "\n")
        return path


def select_hypotheses_for_context(
    context: Mapping[str, Any],
    output_dir: str | Path | None = None,
    config: HypothesisSelectorConfig | None = None,
) -> HypothesisSelectionPipelineReport:
    selector = HypothesisSelector(config)
    return selector.select(context, output_dir)


def run_tool(
    context: Mapping[str, Any] | None = None,
    output_dir: str | Path | None = None,
) -> dict[str, Any]:
    ctx = context or {}
    selector = HypothesisSelector()
    report = selector.select(ctx, output_dir)
    return report.to_dict()
