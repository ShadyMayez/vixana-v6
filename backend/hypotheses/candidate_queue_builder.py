from __future__ import annotations

import dataclasses
import json
from pathlib import Path
from typing import Any, Mapping

from .catalog_registry import HypothesisCatalogRegistry
from .candidate_signature_registry import (
    CandidateSignatureRegistry,
    _redact_dict_privacy,
)

CANDIDATE_QUEUE_ARTIFACT = "candidate_queue.json"
STAGE_2_BATCH_ARTIFACT = "stage_2_hypothesis_batch.json"
STAGE_3_BATCH_ARTIFACT = "stage_3_hypothesis_batch.json"
QUEUE_TRACE_ARTIFACT = "candidate_queue_trace.jsonl"
DEFAULT_STAGE_2_BATCH_SIZE = 3
DEFAULT_STAGE_3_BATCH_SIZE = 2
DEFAULT_MAX_QUEUE_SIZE = 30


@dataclasses.dataclass
class CandidateQueueItem:
    queue_id: str
    candidate_signature_id: str
    hypothesis_id: str
    hypothesis_name: str
    stage: str
    tier: str
    kind: str
    priority: str
    compatibility_score: float
    model_family: str
    model_type: str
    preprocessing_signature: str
    feature_signature: str
    hpo_space_id: str
    validation_strategy_id: str
    prepared_data_contract_version: str
    feature_contract_hash: str
    estimated_cost: float
    expected_gain: float
    requires_stage_3_gate: bool
    requires_optional_dependency: bool
    optional_dependencies: list[str]
    decision: str
    reasons: list[str]
    warnings: list[str]
    blocked: bool
    block_reasons: list[str]
    keeper_rule: str
    execution_authority: str
    metadata: dict[str, Any]

    def to_dict(self) -> dict[str, Any]:
        d = dataclasses.asdict(self)
        d["metadata"] = _redact_dict_privacy(self.metadata)
        return d


@dataclasses.dataclass
class CandidateBatch:
    batch_id: str
    stage: str
    cycle_number: int
    batch_size: int
    items: list[CandidateQueueItem]
    diversity_summary: dict[str, Any]
    budget_summary: dict[str, Any]
    reasons: list[str]
    warnings: list[str]
    keeper_safety: dict[str, Any]

    def to_dict(self) -> dict[str, Any]:
        return {
            "batch_id": self.batch_id,
            "stage": self.stage,
            "cycle_number": self.cycle_number,
            "batch_size": self.batch_size,
            "items": [item.to_dict() for item in self.items],
            "diversity_summary": self.diversity_summary,
            "budget_summary": self.budget_summary,
            "reasons": self.reasons,
            "warnings": self.warnings,
            "keeper_safety": self.keeper_safety,
        }


@dataclasses.dataclass
class CandidateQueueReport:
    run_id: str
    stage: str
    task_type: str
    queue_size: int
    blocked_count: int
    selected_batch_size: int
    cycle_number: int
    stage_3_gate_passed: bool
    queue_items: list[CandidateQueueItem]
    selected_batch: CandidateBatch
    diversity_summary: dict[str, Any]
    budget_summary: dict[str, Any]
    rejected_reasons_summary: dict[str, Any]
    warnings: list[str]
    artifacts_to_write: list[str]
    keeper_safety: dict[str, Any]

    def to_dict(self) -> dict[str, Any]:
        return {
            "run_id": self.run_id,
            "stage": self.stage,
            "task_type": self.task_type,
            "queue_size": self.queue_size,
            "blocked_count": self.blocked_count,
            "selected_batch_size": self.selected_batch_size,
            "cycle_number": self.cycle_number,
            "stage_3_gate_passed": self.stage_3_gate_passed,
            "queue_items": [item.to_dict() for item in self.queue_items],
            "selected_batch": self.selected_batch.to_dict(),
            "diversity_summary": self.diversity_summary,
            "budget_summary": self.budget_summary,
            "rejected_reasons_summary": self.rejected_reasons_summary,
            "warnings": self.warnings,
            "artifacts_to_write": self.artifacts_to_write,
            "keeper_safety": self.keeper_safety,
        }


@dataclasses.dataclass
class CandidateQueueBuilderConfig:
    max_queue_size: int = DEFAULT_MAX_QUEUE_SIZE
    stage_2_batch_size: int = DEFAULT_STAGE_2_BATCH_SIZE
    stage_3_batch_size: int = DEFAULT_STAGE_3_BATCH_SIZE
    min_stage_2_diverse_families: int = 3
    block_stage_3_without_gate: bool = True
    prefer_low_cost_when_budget_low: bool = True
    max_optional_dependency_candidates_per_batch: int = 1

    def to_dict(self) -> dict[str, Any]:
        return dataclasses.asdict(self)


class CandidateQueueBuilder:
    def __init__(self, config: CandidateQueueBuilderConfig | None = None) -> None:
        self.config = config or CandidateQueueBuilderConfig()

    def build_queue(
        self,
        scored_hypotheses: list[Any],
        signature_records: list[Any] | None = None,
        stage: str | None = None,
        task_type: str | None = None,
        prepared_data_contract_version: str = "unknown",
        feature_contract_hash: str = "unknown",
        validation_strategy_id: str = "unknown",
        stage_3_gate_passed: bool = False,
        cycle_number: int = 1,
        remaining_budget: Mapping[str, Any] | None = None,
        previous_candidate_history: list[Mapping[str, Any]] | None = None,
    ) -> CandidateQueueReport:
        catalog = HypothesisCatalogRegistry()

        # Build registry on the fly to detect duplicates if needed
        reg = CandidateSignatureRegistry()
        dup_checks = {}
        sig_records = {}

        def get_val(obj, key):
            if isinstance(obj, dict):
                return obj.get(key)
            return getattr(obj, key, None)

        for sh in scored_hypotheses:
            h_id = get_val(sh, "hypothesis_id")
            template = catalog.get(h_id)
            if not template:
                continue

            dup_check = reg.add(
                template=template,
                task_type=task_type or "binary_classification",
                prepared_data_contract_version=prepared_data_contract_version,
                feature_contract_hash=feature_contract_hash,
                validation_strategy_id=validation_strategy_id,
                source="queue_builder",
            )
            dup_checks[h_id] = dup_check
            if dup_check.decision != "blocked_duplicate" and reg._records:
                sig_records[h_id] = reg._records[-1]

        queue_items = []
        blocked_count = 0
        rejected_reasons_summary = {}

        for idx, sh in enumerate(scored_hypotheses):
            h_id = get_val(sh, "hypothesis_id")
            template = catalog.get(h_id)
            if not template:
                continue

            dup_check = dup_checks.get(h_id)
            sig_rec = sig_records.get(h_id)

            comp_score = float(get_val(sh, "score") or 0.0)
            sh_decision = get_val(sh, "decision") or "compatible"
            sh_reasons = get_val(sh, "reasons") or []
            sh_warnings = get_val(sh, "warnings") or []

            blocked = False
            block_reasons = []
            decision = "queued"

            # Check duplicate blocker
            if dup_check and dup_check.decision == "blocked_duplicate":
                blocked = True
                block_reasons.append("duplicate_hypothesis")
                decision = "blocked_duplicate"

            # Check Stage 3 gate blocker
            if template.requires_stage_3_gate and not stage_3_gate_passed:
                blocked = True
                block_reasons.append("stage_3_gate_required")
                decision = "blocked_stage_gate"

            # Check Stage 1 planning
            req_stage = stage or "stage_2_modeling"
            if req_stage == "stage_1_data_reasoning":
                non_stage1_kinds = {
                    "model_selection", "hpo_space", "calibration", "threshold_tuning",
                    "ensemble", "neural_architecture", "neural_training", "stage_3_advanced",
                }
                t_kind = template.kind.value if hasattr(template.kind, "value") else str(template.kind)
                if t_kind in non_stage1_kinds:
                    blocked = True
                    block_reasons.append("blocked_in_stage_1")
                    decision = "planning_only"

            # Check contract blocker
            t_stage_str = template.stage.value if hasattr(template.stage, "value") else str(template.stage)
            t_kind_str = template.kind.value if hasattr(template.kind, "value") else str(template.kind)
            is_model_candidate = t_stage_str in {"stage_2_modeling", "stage_3_advanced_lab"} and t_kind_str not in {
                "preprocessing", "missingness", "categorical_encoding", "scaling", "feature_engineering", "feature_selection",
            }
            sh_blockers = get_val(sh, "blockers") or []
            if is_model_candidate and "prepared_data_contract_missing_or_invalid" in sh_blockers:
                blocked = True
                block_reasons.append("prepared_data_contract_missing_or_invalid")
                decision = "blocked_contract"

            # Check budget blocker
            if remaining_budget:
                time_budget = remaining_budget.get("time_budget_seconds", 9999)
                if time_budget < 120 and template.estimated_cost >= 3.0:
                    blocked = True
                    block_reasons.append("low_budget_high_cost")
                    decision = "blocked_budget"

            # Check optional dependency blocker
            if template.requires_optional_dependency and "missing_optional_dependencies" in sh_blockers:
                blocked = True
                block_reasons.append("missing_optional_dependencies")
                decision = "blocked_optional_dependency"

            # Check weak match
            if sh_decision == "weak_match" and comp_score < 0.40:
                blocked = True
                block_reasons.append("weak_compatibility_score")
                decision = "rejected_weak_match"

            if blocked:
                blocked_count += 1
                for r in block_reasons:
                    rejected_reasons_summary[r] = rejected_reasons_summary.get(r, 0) + 1

            queue_id = f"q_{h_id}_{idx}"
            preprocessing_signature = sig_rec.preprocessing_signature if sig_rec else "unknown"
            feature_signature = sig_rec.feature_signature if sig_rec else "unknown"
            candidate_signature_id = sig_rec.candidate_signature_id if sig_rec else f"sig_unknown_{h_id}"

            item = CandidateQueueItem(
                queue_id=queue_id,
                candidate_signature_id=candidate_signature_id,
                hypothesis_id=h_id,
                hypothesis_name=template.name,
                stage=t_stage_str,
                tier=template.tier.value if hasattr(template.tier, "value") else str(template.tier),
                kind=t_kind_str,
                priority=get_val(sh, "priority") or "medium",
                compatibility_score=comp_score,
                model_family=template.model_policy.model_family,
                model_type=template.model_policy.model_type,
                preprocessing_signature=preprocessing_signature,
                feature_signature=feature_signature,
                hpo_space_id=template.hpo_space.hpo_space_id,
                validation_strategy_id=validation_strategy_id,
                prepared_data_contract_version=prepared_data_contract_version,
                feature_contract_hash=feature_contract_hash,
                estimated_cost=template.estimated_cost,
                expected_gain=template.expected_gain,
                requires_stage_3_gate=template.requires_stage_3_gate,
                requires_optional_dependency=template.requires_optional_dependency,
                optional_dependencies=template.optional_dependencies,
                decision=decision,
                reasons=sh_reasons + block_reasons,
                warnings=sh_warnings,
                blocked=blocked,
                block_reasons=block_reasons,
                keeper_rule=template.keeper_rule,
                execution_authority=template.execution_authority,
                metadata=dict(get_val(sh, "metadata") or {}),
            )
            queue_items.append(item)

        # Sort queue items
        PRIORITY_ORDER = {"critical": 0, "high": 1, "medium": 2, "low": 3, "avoid": 4}
        TIER_ORDER = {
            "tier_0_fast_baseline": 0,
            "tier_1_strong_classical": 1,
            "tier_2_extended_variations": 2,
            "tier_3_advanced_hpo": 3,
            "tier_4_stage_3_neural_advanced": 4,
        }

        def sort_key(item: CandidateQueueItem):
            is_blocked = 1 if item.blocked else 0
            score_desc = -item.compatibility_score
            prio_val = PRIORITY_ORDER.get(item.priority, 9)
            tier_val = TIER_ORDER.get(item.tier, 99)
            cost_val = item.estimated_cost
            hyp_id = item.hypothesis_id
            return (is_blocked, score_desc, prio_val, tier_val, cost_val, hyp_id)

        queue_items = sorted(queue_items, key=sort_key)
        truncated_queue = queue_items[: self.config.max_queue_size]

        # Select Batch
        batch = self.select_batch(
            queue_items=truncated_queue,
            stage=req_stage,
            cycle_number=cycle_number,
            remaining_budget=remaining_budget,
            previous_candidate_history=previous_candidate_history,
        )

        # Update queue items state to selected_for_batch
        selected_ids = {si.hypothesis_id for si in batch.items}
        for item in truncated_queue:
            if item.hypothesis_id in selected_ids:
                item.decision = "selected_for_batch"

        warnings_report = []
        for item in truncated_queue:
            warnings_report.extend(item.warnings)
        warnings_report.extend(batch.warnings)

        return CandidateQueueReport(
            run_id=get_val(scored_hypotheses[0], "run_id") if scored_hypotheses else "unknown",
            stage=req_stage,
            task_type=task_type or "unknown",
            queue_size=len(truncated_queue),
            blocked_count=blocked_count,
            selected_batch_size=batch.batch_size,
            cycle_number=cycle_number,
            stage_3_gate_passed=stage_3_gate_passed,
            queue_items=truncated_queue,
            selected_batch=batch,
            diversity_summary=batch.diversity_summary,
            budget_summary=batch.budget_summary,
            rejected_reasons_summary=rejected_reasons_summary,
            warnings=list(set(warnings_report)),
            artifacts_to_write=[CANDIDATE_QUEUE_ARTIFACT, STAGE_2_BATCH_ARTIFACT, STAGE_3_BATCH_ARTIFACT, QUEUE_TRACE_ARTIFACT],
            keeper_safety={
                "promotion_rule": "BestModelKeeper only",
                "can_train_models": False,
                "can_promote_model": False,
                "can_export_model": False,
                "can_mutate_scores": False,
                "can_mutate_best_model_keeper": False,
            },
        )

    def select_batch(
        self,
        queue_items: list[CandidateQueueItem],
        stage: str,
        cycle_number: int,
        remaining_budget: Mapping[str, Any] | None = None,
        previous_candidate_history: list[Mapping[str, Any]] | None = None,
    ) -> CandidateBatch:
        unblocked = [item for item in queue_items if not item.blocked]

        # Stage 1 Plan Only
        if stage == "stage_1_data_reasoning":
            return CandidateBatch(
                batch_id=f"batch_stage1_cycle{cycle_number}",
                stage=stage,
                cycle_number=cycle_number,
                batch_size=0,
                items=[],
                diversity_summary={"message": "No training batches created in Stage 1"},
                budget_summary={},
                reasons=["Stage 1 is for planning and data reasoning only"],
                warnings=[],
                keeper_safety={
                    "promotion_rule": "BestModelKeeper only",
                    "can_train_models": False,
                    "can_promote_model": False,
                    "can_export_model": False,
                },
            )

        # Stage 2 Classical Modeling
        if stage == "stage_2_modeling":
            selected_items = []
            used_families = set()

            # First cycle diversity logic
            if cycle_number == 1:
                def is_baseline(item):
                    return item.tier == "tier_0_fast_baseline" or item.model_type in {
                        "logistic_regression", "ridge", "linear_regression", "lasso", "elasticnet", "decision_tree",
                    }

                def is_boosting(item):
                    return item.model_type in {
                        "lightgbm", "xgboost", "catboost", "random_forest", "extra_trees", "gradient_boosting",
                    }

                # 1. Pick baseline
                best_baseline = None
                for item in unblocked:
                    if is_baseline(item):
                        best_baseline = item
                        break
                if best_baseline:
                    selected_items.append(best_baseline)
                    used_families.add(best_baseline.model_family)

                # 2. Pick boosting
                best_boosting = None
                for item in unblocked:
                    if best_baseline and item.hypothesis_id == best_baseline.hypothesis_id:
                        continue
                    if is_boosting(item):
                        if item.model_family not in used_families:
                            best_boosting = item
                            break
                if not best_boosting:
                    for item in unblocked:
                        if best_baseline and item.hypothesis_id == best_baseline.hypothesis_id:
                            continue
                        if is_boosting(item):
                            best_boosting = item
                            break
                if best_boosting:
                    selected_items.append(best_boosting)
                    used_families.add(best_boosting.model_family)

                # 3. Pick fallback family
                best_fallback = None
                for item in unblocked:
                    if item.hypothesis_id in {si.hypothesis_id for si in selected_items}:
                        continue
                    if item.model_family not in used_families:
                        best_fallback = item
                        break
                if not best_fallback:
                    for item in unblocked:
                        if item.hypothesis_id in {si.hypothesis_id for si in selected_items}:
                            continue
                        best_fallback = item
                        break
                if best_fallback:
                    selected_items.append(best_fallback)
                    used_families.add(best_fallback.model_family)

                # Fill remaining spots if needed
                while len(selected_items) < self.config.stage_2_batch_size and len(selected_items) < len(unblocked):
                    for item in unblocked:
                        if item.hypothesis_id not in {si.hypothesis_id for si in selected_items}:
                            selected_items.append(item)
                            break
            else:
                # Later cycles: prefer families not tried previously
                prev_families = set()
                if previous_candidate_history:
                    for h in previous_candidate_history:
                        f = h.get("model_family")
                        if f:
                            prev_families.add(f)

                def cycle_sort_key(item):
                    has_tried = 1 if item.model_family in prev_families else 0
                    return (has_tried, -item.compatibility_score)

                sorted_unblocked = sorted(unblocked, key=cycle_sort_key)
                selected_items = sorted_unblocked[: self.config.stage_2_batch_size]

            diversity_summary = {
                "unique_families": list(set(item.model_family for item in selected_items)),
                "family_count": len(set(item.model_family for item in selected_items)),
                "unique_types": list(set(item.model_type for item in selected_items)),
                "tiers": list(set(item.tier for item in selected_items)),
            }
            cost_sum = sum(item.estimated_cost for item in selected_items)
            budget_summary = {
                "total_estimated_cost": cost_sum,
                "remaining_budget": remaining_budget or {},
                "budget_status": "low" if remaining_budget and remaining_budget.get("time_budget_seconds", 9999) < 300 else "normal",
            }

            return CandidateBatch(
                batch_id=f"batch_stage2_cycle{cycle_number}",
                stage=stage,
                cycle_number=cycle_number,
                batch_size=len(selected_items),
                items=selected_items,
                diversity_summary=diversity_summary,
                budget_summary=budget_summary,
                reasons=[f"Selected Stage 2 Diverse modeling batch for cycle {cycle_number}"],
                warnings=[],
                keeper_safety={
                    "promotion_rule": "BestModelKeeper only",
                    "can_train_models": False,
                    "can_promote_model": False,
                    "can_export_model": False,
                },
            )

        # Stage 3 Advanced/Neural Modeling
        selected_items = []
        if stage == "stage_3_advanced_lab":
            time_budget = 9999
            gpu_available = False
            if remaining_budget:
                time_budget = remaining_budget.get("time_budget_seconds", 9999)
                gpu_available = remaining_budget.get("gpu_available", False)

            filtered_stage3 = []
            for item in unblocked:
                if item.metadata.get("requires_gpu") and not gpu_available:
                    continue
                if time_budget < 300 and item.estimated_cost >= 4.0:
                    continue
                filtered_stage3.append(item)

            if not filtered_stage3:
                filtered_stage3 = unblocked

            opt_dep_count = 0
            for item in filtered_stage3:
                if len(selected_items) >= self.config.stage_3_batch_size:
                    break

                if item.requires_optional_dependency:
                    if opt_dep_count < self.config.max_optional_dependency_candidates_per_batch:
                        selected_items.append(item)
                        opt_dep_count += 1
                else:
                    selected_items.append(item)

        diversity_summary = {
            "unique_families": list(set(item.model_family for item in selected_items)),
            "family_count": len(set(item.model_family for item in selected_items)),
            "unique_types": list(set(item.model_type for item in selected_items)),
            "tiers": list(set(item.tier for item in selected_items)),
        }
        cost_sum = sum(item.estimated_cost for item in selected_items)
        budget_summary = {
            "total_estimated_cost": cost_sum,
            "remaining_budget": remaining_budget or {},
            "budget_status": "low" if remaining_budget and remaining_budget.get("time_budget_seconds", 9999) < 300 else "normal",
        }

        return CandidateBatch(
            batch_id=f"batch_stage3_cycle{cycle_number}",
            stage=stage,
            cycle_number=cycle_number,
            batch_size=len(selected_items),
            items=selected_items,
            diversity_summary=diversity_summary,
            budget_summary=budget_summary,
            reasons=[f"Selected Stage 3 Neural/Advanced batch for cycle {cycle_number}"],
            warnings=[],
            keeper_safety={
                "promotion_rule": "BestModelKeeper only",
                "can_train_models": False,
                "can_promote_model": False,
                "can_export_model": False,
            },
        )

    def save_report(self, report: CandidateQueueReport, output_dir: str | Path) -> Path:
        p_dir = Path(output_dir)
        p_dir.mkdir(parents=True, exist_ok=True)

        report_path = p_dir / CANDIDATE_QUEUE_ARTIFACT
        with open(report_path, "w", encoding="utf-8") as f:
            json.dump(report.to_dict(), f, indent=2)

        trace_path = p_dir / QUEUE_TRACE_ARTIFACT
        with open(trace_path, "w", encoding="utf-8") as f:
            for item in report.queue_items:
                f.write(json.dumps(item.to_dict()) + "\n")

        return report_path

    def save_batch(self, batch: CandidateBatch, output_dir: str | Path) -> Path:
        p_dir = Path(output_dir)
        p_dir.mkdir(parents=True, exist_ok=True)

        fn = STAGE_3_BATCH_ARTIFACT if batch.stage == "stage_3_advanced_lab" else STAGE_2_BATCH_ARTIFACT
        batch_path = p_dir / fn
        with open(batch_path, "w", encoding="utf-8") as f:
            json.dump(batch.to_dict(), f, indent=2)

        return batch_path

    def decide_and_save(self, context: Mapping[str, Any], output_dir: str | Path) -> CandidateQueueReport:
        scored = context.get("scored_hypotheses") or []
        if not scored:
            comp_rep = context.get("compatibility_report")
            if comp_rep:
                scored = comp_rep.get("top_hypotheses", [])

        sig_records = None
        sig_reg = context.get("candidate_signature_registry")
        if sig_reg:
            sig_records = sig_reg.get("records")

        stage = context.get("stage") or "stage_2_modeling"
        task_type = context.get("task_type") or "binary_classification"
        prepared_data_contract_version = context.get("prepared_data_contract_version") or "contract_v1"
        feature_contract_hash = context.get("feature_contract_hash") or "feature_hash_v1"
        validation_strategy_id = context.get("validation_strategy_id") or "stratified_cv_5"
        stage_3_gate_passed = context.get("stage_3_gate_passed", False)
        cycle_number = context.get("cycle_number") or 1
        remaining_budget = context.get("remaining_budget")
        previous_candidate_history = context.get("previous_candidate_history")

        report = self.build_queue(
            scored_hypotheses=scored,
            signature_records=sig_records,
            stage=stage,
            task_type=task_type,
            prepared_data_contract_version=prepared_data_contract_version,
            feature_contract_hash=feature_contract_hash,
            validation_strategy_id=validation_strategy_id,
            stage_3_gate_passed=stage_3_gate_passed,
            cycle_number=cycle_number,
            remaining_budget=remaining_budget,
            previous_candidate_history=previous_candidate_history,
        )

        self.save_report(report, output_dir)
        self.save_batch(report.selected_batch, output_dir)
        return report


def build_candidate_queue_for_context(context: Mapping[str, Any]) -> CandidateQueueReport:
    b = CandidateQueueBuilder()

    scored = context.get("scored_hypotheses") or []
    if not scored:
        comp_rep = context.get("compatibility_report")
        if comp_rep:
            scored = comp_rep.get("top_hypotheses", [])

    sig_records = None
    sig_reg = context.get("candidate_signature_registry")
    if sig_reg:
        sig_records = sig_reg.get("records")

    stage = context.get("stage") or "stage_2_modeling"
    task_type = context.get("task_type") or "binary_classification"
    prepared_data_contract_version = context.get("prepared_data_contract_version") or "contract_v1"
    feature_contract_hash = context.get("feature_contract_hash") or "feature_hash_v1"
    validation_strategy_id = context.get("validation_strategy_id") or "stratified_cv_5"
    stage_3_gate_passed = context.get("stage_3_gate_passed", False)
    cycle_number = context.get("cycle_number") or 1
    remaining_budget = context.get("remaining_budget")
    previous_candidate_history = context.get("previous_candidate_history")

    return b.build_queue(
        scored_hypotheses=scored,
        signature_records=sig_records,
        stage=stage,
        task_type=task_type,
        prepared_data_contract_version=prepared_data_contract_version,
        feature_contract_hash=feature_contract_hash,
        validation_strategy_id=validation_strategy_id,
        stage_3_gate_passed=stage_3_gate_passed,
        cycle_number=cycle_number,
        remaining_budget=remaining_budget,
        previous_candidate_history=previous_candidate_history,
    )


def run_tool(context: Mapping[str, Any] | None = None, output_dir: str | Path | None = None) -> dict[str, Any]:
    ctx = context or {}
    b = CandidateQueueBuilder()

    scored = ctx.get("scored_hypotheses") or []
    if not scored:
        comp_rep = ctx.get("compatibility_report")
        if comp_rep:
            scored = comp_rep.get("top_hypotheses", [])

    sig_records = None
    sig_reg = ctx.get("candidate_signature_registry")
    if sig_reg:
        sig_records = sig_reg.get("records")

    stage = ctx.get("stage") or "stage_2_modeling"
    task_type = ctx.get("task_type") or "binary_classification"
    prepared_data_contract_version = ctx.get("prepared_data_contract_version") or "contract_v1"
    feature_contract_hash = ctx.get("feature_contract_hash") or "feature_hash_v1"
    validation_strategy_id = ctx.get("validation_strategy_id") or "stratified_cv_5"
    stage_3_gate_passed = ctx.get("stage_3_gate_passed", False)
    cycle_number = ctx.get("cycle_number") or 1
    remaining_budget = ctx.get("remaining_budget")
    previous_candidate_history = ctx.get("previous_candidate_history")

    report = b.build_queue(
        scored_hypotheses=scored,
        signature_records=sig_records,
        stage=stage,
        task_type=task_type,
        prepared_data_contract_version=prepared_data_contract_version,
        feature_contract_hash=feature_contract_hash,
        validation_strategy_id=validation_strategy_id,
        stage_3_gate_passed=stage_3_gate_passed,
        cycle_number=cycle_number,
        remaining_budget=remaining_budget,
        previous_candidate_history=previous_candidate_history,
    )

    if output_dir:
        b.save_report(report, output_dir)
        b.save_batch(report.selected_batch, output_dir)

    return report.to_dict()
