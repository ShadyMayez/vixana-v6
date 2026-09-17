from __future__ import annotations

import dataclasses
import datetime
import json
from pathlib import Path
from typing import Any, Mapping

from .candidate_signature_registry import (
    _redact_dict_privacy,
)
from .stage_policy import normalize_stage_name, is_prepared_data_contract_valid, is_trainable_model_template

STAGE2_SELECTOR_ADAPTER_REPORT_ARTIFACT = "stage2_selector_adapter_report.json"
STAGE2_READY_EXECUTION_PLAN_ARTIFACT = "stage2_ready_execution_plan.json"
STAGE2_CANDIDATE_BINDINGS_ARTIFACT = "stage2_candidate_bindings.json"
STAGE2_ADAPTER_TRACE_ARTIFACT = "stage2_selector_adapter_trace.jsonl"

KEEPER_SAFETY = {
    "promotion_rule": "BestModelKeeper only",
    "can_train_models": False,
    "can_promote_model": False,
    "can_export_model": False,
    "can_mutate_scores": False,
    "can_mutate_best_model_keeper": False,
}

TRAINER_FAMILY_MAP = {
    "lightgbm": "gradient_boosting_trainer",
    "xgboost": "gradient_boosting_trainer",
    "catboost": "gradient_boosting_trainer",
    "random_forest": "sklearn_tree_trainer",
    "extra_trees": "sklearn_tree_trainer",
    "hist_gradient_boosting": "sklearn_hist_gradient_boosting_trainer",
    "logistic": "sklearn_linear_trainer",
    "ridge": "sklearn_linear_trainer",
    "lasso": "sklearn_linear_trainer",
    "elasticnet": "sklearn_linear_trainer",
    "svm": "sklearn_svm_trainer",
    "knn": "sklearn_neighbors_trainer",
    "naive_bayes": "sklearn_naive_bayes_trainer",
    "calibration": "calibration_adapter",
    "threshold": "threshold_tuning_adapter",
    "ensemble": "classical_ensemble_adapter",
}


@dataclasses.dataclass
class Stage2SelectorAdapterConfig:
    sanitize_reports: bool = True
    write_artifacts: bool = True

    def to_dict(self) -> dict[str, Any]:
        return dataclasses.asdict(self)


@dataclasses.dataclass
class Stage2CandidateBinding:
    hypothesis_id: str
    candidate_signature_id: str
    model_family: str
    model_type: str
    trainer_family: str
    trainer_adapter: str
    preprocessing_signature: str
    feature_signature: str
    hpo_space_id: str
    validation_strategy_id: str
    binding_status: str
    can_execute_later: bool
    missing_requirements: list[str]
    warnings: list[str]
    metadata: dict[str, Any]

    def to_dict(self) -> dict[str, Any]:
        return dataclasses.asdict(self)


@dataclasses.dataclass
class Stage2ReadyCandidateSpec:
    run_id: str
    candidate_id: str
    hypothesis_id: str
    hypothesis_name: str
    candidate_signature_id: str
    stage: str
    task_type: str
    model_family: str
    model_type: str
    trainer_family: str
    trainer_adapter: str
    preprocessing_signature: str
    feature_signature: str
    hpo_space_id: str
    hpo_metadata: dict[str, Any]
    validation_strategy_id: str
    prepared_data_contract_version: str
    feature_contract_hash: str
    estimated_cost: str
    expected_gain: str
    priority: str
    compatibility_score: float
    policy_allowed: bool
    can_execute_later: bool
    execution_mode: str
    reasons: list[str]
    warnings: list[str]
    keeper_rule: str
    execution_authority: str
    metadata: dict[str, Any]

    def to_dict(self) -> dict[str, Any]:
        return dataclasses.asdict(self)


@dataclasses.dataclass
class Stage2ReadyExecutionPlan:
    run_id: str
    stage: str
    task_type: str
    prepared_data_contract_valid: bool
    prepared_data_contract_version: str
    feature_contract_hash: str
    validation_strategy_id: str
    execution_mode: str
    candidate_count: int
    executable_later_count: int
    blocked_count: int
    candidate_specs: list[Stage2ReadyCandidateSpec]
    bindings: list[Stage2CandidateBinding]
    blocked_reasons_summary: dict[str, int]
    trainer_family_summary: dict[str, int]
    model_family_summary: dict[str, int]
    hpo_summary: dict[str, int]
    warnings: list[str]
    keeper_safety: dict[str, Any]

    def to_dict(self) -> dict[str, Any]:
        return {
            "run_id": self.run_id,
            "stage": self.stage,
            "task_type": self.task_type,
            "prepared_data_contract_valid": self.prepared_data_contract_valid,
            "prepared_data_contract_version": self.prepared_data_contract_version,
            "feature_contract_hash": self.feature_contract_hash,
            "validation_strategy_id": self.validation_strategy_id,
            "execution_mode": self.execution_mode,
            "candidate_count": self.candidate_count,
            "executable_later_count": self.executable_later_count,
            "blocked_count": self.blocked_count,
            "candidate_specs": [s.to_dict() for s in self.candidate_specs],
            "bindings": [b.to_dict() for b in self.bindings],
            "blocked_reasons_summary": self.blocked_reasons_summary,
            "trainer_family_summary": self.trainer_family_summary,
            "model_family_summary": self.model_family_summary,
            "hpo_summary": self.hpo_summary,
            "warnings": self.warnings,
            "keeper_safety": self.keeper_safety,
        }


@dataclasses.dataclass
class Stage2SelectorAdapterReport:
    run_id: str
    stage: str
    task_type: str
    input_batch_artifact: str
    input_bridge_artifact: str
    candidate_count: int
    executable_later_count: int
    blocked_count: int
    execution_plan_artifact: str
    bindings_artifact: str
    trace_artifact: str
    warnings: list[str]
    keeper_safety: dict[str, Any]
    execution_mode: str = "metadata_only_not_executed"

    def to_dict(self) -> dict[str, Any]:
        return dataclasses.asdict(self)


@dataclasses.dataclass
class Stage2AdapterTraceEvent:
    event_id: str
    event_type: str
    stage: str
    run_id: str
    message: str
    metadata: dict[str, Any]
    created_at: str

    def to_dict(self) -> dict[str, Any]:
        return {
            "event_id": self.event_id,
            "event_type": self.event_type,
            "stage": self.stage,
            "run_id": self.run_id,
            "message": self.message,
            "metadata": _redact_dict_privacy(self.metadata),
            "created_at": self.created_at,
        }


def _get_val(obj: Any, key: str, default: Any = None) -> Any:
    if obj is None:
        return default
    if isinstance(obj, dict):
        return obj.get(key, default)
    return getattr(obj, key, default)


class Stage2SelectorAdapter:
    def __init__(self, config: Stage2SelectorAdapterConfig | None = None) -> None:
        self.config = config or Stage2SelectorAdapterConfig()

    def load_stage2_inputs(
        self,
        input_dir: str | Path | None = None,
        context: Mapping[str, Any] | None = None,
    ) -> dict[str, Any]:
        ctx = dict(context) if context else {}

        run_id = ctx.get("run_id") or "unknown_run"
        stage = ctx.get("stage") or ctx.get("active_stage") or ctx.get("current_stage") or "stage_2_modeling"
        task_type = ctx.get("task_type") or ctx.get("target_type") or ctx.get("problem_type") or "binary_classification"

        contract = (
            ctx.get("prepared_data_contract")
            or ctx.get("contract")
            or ctx.get("stage_1_contract")
            or ctx.get("minimum_stage_2_contract")
            or {}
        )

        stage_3_gate_passed = (
            ctx.get("stage_3_gate_passed")
            or ctx.get("stage3_gate_passed")
            or ctx.get("advanced_gate_passed")
            or False
        )

        deps = (
            ctx.get("optional_dependencies_available")
            or ctx.get("installed_optional_dependencies")
            or ctx.get("available_dependencies")
            or []
        )

        candidates = []
        source = "context_fallback"

        if input_dir:
            p_dir = Path(input_dir)
            batch_path = p_dir / "stage_2_ready_candidate_batch.json"
            if batch_path.exists():
                try:
                    with open(batch_path, "r", encoding="utf-8") as f:
                        data = json.load(f)
                    h_ids = data.get("selected_hypothesis_ids") or []
                    if h_ids:
                        candidates = h_ids
                        source = "stage_2_ready_candidate_batch.json"
                except Exception:
                    pass

            if not candidates:
                bridge_path = p_dir / "brain_v2_hypothesis_selector_bridge.json"
                if bridge_path.exists():
                    try:
                        with open(bridge_path, "r", encoding="utf-8") as f:
                            data = json.load(f)
                        h_ids = data.get("stage_plan", {}).get("selected_hypothesis_ids") or []
                        if h_ids:
                            candidates = h_ids
                            source = "brain_v2_hypothesis_selector_bridge.json"
                    except Exception:
                        pass

            if not candidates:
                queue_path = p_dir / "candidate_queue.json"
                if queue_path.exists():
                    try:
                        with open(queue_path, "r", encoding="utf-8") as f:
                            data = json.load(f)
                        batch_items = data.get("selected_batch", {}).get("items") or []
                        h_ids = [item.get("hypothesis_id") for item in batch_items if item.get("hypothesis_id")]
                        if h_ids:
                            candidates = h_ids
                            source = "candidate_queue.json"
                    except Exception:
                        pass

            if not candidates:
                sel_path = p_dir / "hypothesis_selection_report.json"
                if sel_path.exists():
                    try:
                        with open(sel_path, "r", encoding="utf-8") as f:
                            data = json.load(f)
                        queue_rep = data.get("candidate_queue_report") or {}
                        batch_items = queue_rep.get("selected_batch", {}).get("items") or []
                        h_ids = [item.get("hypothesis_id") for item in batch_items if item.get("hypothesis_id")]
                        if not h_ids:
                            h_ids = data.get("selected_hypothesis_ids") or []
                        if h_ids:
                            candidates = h_ids
                            source = "hypothesis_selection_report.json"
                    except Exception:
                        pass

        if not candidates:
            for key in [
                "selected_batch",
                "queue_items",
                "candidate_queue_report",
                "hypothesis_selection_report",
                "bridge",
                "stage_plan",
                "top_hypotheses",
                "selected_hypothesis_ids",
            ]:
                val = ctx.get(key)
                if val:
                    if isinstance(val, list):
                        candidates = val
                        source = f"context_{key}"
                        break
                    elif isinstance(val, dict):
                        items = val.get("items") or val.get("queue_items") or val.get("selected_hypothesis_ids") or []
                        if not items and "selected_batch" in val:
                            items = val["selected_batch"].get("items") or []
                        if items:
                            candidates = items
                            source = f"context_{key}"
                            break

        from .catalog_registry import build_unified_hypothesis_catalog, HypothesisCatalogRegistry
        registry = HypothesisCatalogRegistry(build_unified_hypothesis_catalog())

        resolved_items = []
        from .schemas import HypothesisTemplate, HypothesisKind, HypothesisStage, HypothesisTier, TaskType

        for item in candidates:
            h_id = None
            if isinstance(item, str):
                h_id = item
            elif isinstance(item, dict):
                h_id = item.get("hypothesis_id") or item.get("hypothesis", {}).get("hypothesis_id")
            else:
                h_id = getattr(item, "hypothesis_id", None)

            if h_id:
                template = registry.get(h_id)
                if template:
                    resolved_items.append(template)
                else:
                    kind_val = _get_val(item, "kind", "model_selection")
                    try:
                        kind_enum = HypothesisKind(kind_val)
                    except Exception:
                        kind_enum = HypothesisKind.MODEL_SELECTION

                    stage_val = _get_val(item, "stage", "stage_2_modeling")
                    try:
                        stage_enum = HypothesisStage(stage_val)
                    except Exception:
                        stage_enum = HypothesisStage.STAGE_2_MODELING

                    tier_val = _get_val(item, "tier", "tier_1_standard")
                    try:
                        tier_enum = HypothesisTier(tier_val)
                    except Exception:
                        tier_enum = HypothesisTier.TIER_1_STANDARD_CLASSICAL

                    from .schemas import ModelPolicy, HPOSearchSpace, NeuralPolicy, PreprocessingPolicy, FeaturePolicy
                    template = HypothesisTemplate(
                        hypothesis_id=h_id,
                        name=_get_val(item, "name") or h_id,
                        description=_get_val(item, "description") or "",
                        kind=kind_enum,
                        stage=stage_enum,
                        tier=tier_enum,
                        task_types=[TaskType.BINARY_CLASSIFICATION],
                        preprocessing=PreprocessingPolicy(),
                        feature_policy=FeaturePolicy(),
                        model_policy=ModelPolicy(
                            model_family=_get_val(item, "model_family") or "unknown",
                            model_type=_get_val(item, "model_type") or "unknown",
                        ),
                        hpo_space=HPOSearchSpace(
                            hpo_space_id=_get_val(item, "hpo_space_id") or "default_hpo"
                        ),
                        neural_policy=NeuralPolicy(),
                        keeper_rule=_get_val(item, "keeper_rule") or "BestModelKeeper only",
                        execution_authority=_get_val(item, "execution_authority") or "scheduler_only",
                    )
                    resolved_items.append(template)

        return {
            "candidates": resolved_items,
            "run_id": run_id,
            "stage": stage,
            "task_type": task_type,
            "prepared_data_contract": contract,
            "stage_3_gate_passed": stage_3_gate_passed,
            "optional_dependencies_available": deps,
            "source": source,
        }

    def build_bindings(
        self,
        candidate_items: list[Any],
        context: Mapping[str, Any] | None = None,
    ) -> list[Stage2CandidateBinding]:
        ctx = dict(context) if context else {}

        contract = (
            ctx.get("prepared_data_contract")
            or ctx.get("contract")
            or ctx.get("stage_1_contract")
            or ctx.get("minimum_stage_2_contract")
            or {}
        )
        contract_valid = is_prepared_data_contract_valid(contract)
        contract_version = str(_get_val(contract, "contract_version") or "contract_v1")
        feature_contract_hash = str(_get_val(contract, "feature_contract_hash") or "feature_hash_v1")
        validation_strategy_id = str(_get_val(contract, "validation_strategy_id") or "stratified_cv_5")

        bindings = []
        for t in candidate_items:
            h_id = _get_val(t, "hypothesis_id")

            from .schemas import build_candidate_signature
            sig = build_candidate_signature(
                template=t,
                contract_version=contract_version,
                feature_contract_hash=feature_contract_hash,
                validation_strategy_id=validation_strategy_id,
            )

            is_trainable = is_trainable_model_template(t)

            model_family_raw = _get_val(t.model_policy, "model_family")
            model_family_str = model_family_raw.value if hasattr(model_family_raw, "value") else str(model_family_raw)

            model_type_raw = _get_val(t.model_policy, "model_type")
            model_type_str = model_type_raw.value if hasattr(model_type_raw, "value") else str(model_type_raw)

            trainer_family = None
            binding_status = "bound_metadata_only"
            missing_reqs = []
            warnings = []
            can_execute = True

            if not contract_valid:
                missing_reqs.append("prepared_data_contract_missing_or_invalid")
                can_execute = False

            if not is_trainable:
                trainer_family = "none"
            else:
                # Look up model type or model family
                for key in [model_type_str.lower(), model_family_str.lower()]:
                    if key in TRAINER_FAMILY_MAP:
                        trainer_family = TRAINER_FAMILY_MAP[key]
                        break

                if not trainer_family:
                    trainer_family = "unknown_trainer_family"
                    binding_status = "missing_trainer_binding"
                    missing_reqs.append("missing_trainer_binding")
                    can_execute = False

            bindings.append(Stage2CandidateBinding(
                hypothesis_id=h_id,
                candidate_signature_id=sig.candidate_signature_id,
                model_family=model_family_str,
                model_type=model_type_str,
                trainer_family=trainer_family,
                trainer_adapter=f"{trainer_family}_adapter" if trainer_family != "unknown_trainer_family" else "unknown_adapter",
                preprocessing_signature=sig.preprocessing_signature,
                feature_signature=sig.feature_signature,
                hpo_space_id=sig.hpo_space_id,
                validation_strategy_id=sig.validation_strategy_id,
                binding_status=binding_status,
                can_execute_later=can_execute,
                missing_requirements=missing_reqs,
                warnings=warnings,
                metadata={
                    "stage": sig.stage,
                    "tier": sig.tier,
                },
            ))

        return bindings

    def build_execution_plan(
        self,
        candidate_items: list[Any],
        bindings: list[Stage2CandidateBinding],
        context: Mapping[str, Any] | None = None,
    ) -> Stage2ReadyExecutionPlan:
        ctx = dict(context) if context else {}
        run_id = ctx.get("run_id") or "unknown_run"
        stage = ctx.get("stage") or ctx.get("active_stage") or ctx.get("current_stage") or "stage_2_modeling"
        task_type = ctx.get("task_type") or ctx.get("target_type") or ctx.get("problem_type") or "binary_classification"

        contract = (
            ctx.get("prepared_data_contract")
            or ctx.get("contract")
            or ctx.get("stage_1_contract")
            or ctx.get("minimum_stage_2_contract")
            or {}
        )
        contract_valid = is_prepared_data_contract_valid(contract)
        contract_version = str(_get_val(contract, "contract_version") or "contract_v1")
        feature_contract_hash = str(_get_val(contract, "feature_contract_hash") or "feature_hash_v1")
        validation_strategy_id = str(_get_val(contract, "validation_strategy_id") or "stratified_cv_5")

        binding_by_h_id = {b.hypothesis_id: b for b in bindings}

        candidate_specs = []
        blocked_count = 0
        executable_later_count = 0

        blocked_reasons_summary = {}
        trainer_family_summary = {}
        model_family_summary = {}
        hpo_summary = {}
        warnings = []

        for t in candidate_items:
            h_id = _get_val(t, "hypothesis_id")
            name = _get_val(t, "name") or h_id

            b = binding_by_h_id.get(h_id)

            t_stage_raw = _get_val(t, "stage")
            t_stage_str = t_stage_raw.value if hasattr(t_stage_raw, "value") else str(t_stage_raw)

            t_tier_raw = _get_val(t, "tier")
            t_tier_str = t_tier_raw.value if hasattr(t_tier_raw, "value") else str(t_tier_raw)

            model_family_raw = _get_val(t.model_policy, "model_family")
            model_family_str = model_family_raw.value if hasattr(model_family_raw, "value") else str(model_family_raw)

            model_type_raw = _get_val(t.model_policy, "model_type")
            model_type_str = model_type_raw.value if hasattr(model_type_raw, "value") else str(model_type_raw)

            h_kind_raw = _get_val(t, "kind")
            h_kind_str = h_kind_raw.value if hasattr(h_kind_raw, "value") else str(h_kind_raw)

            hpo_space_id = str(_get_val(t.hpo_space, "hpo_space_id") or "default_hpo")
            hpo_strategy_raw = _get_val(t.hpo_space, "hpo_strategy")
            hpo_strategy_str = hpo_strategy_raw.value if hasattr(hpo_strategy_raw, "value") else str(hpo_strategy_raw)

            reasons = []
            can_execute = True

            if not contract_valid:
                reasons.append("blocked_missing_contract")
                can_execute = False

            is_stage_3 = (t_stage_str == "stage_3_advanced_lab")
            is_neural = ("neural" in t_tier_str.lower() or "advanced" in t_tier_str.lower() or "neural" in h_kind_str.lower())
            requires_gate = bool(_get_val(t, "requires_stage_3_gate"))

            if is_stage_3 or is_neural or requires_gate:
                reasons.append("blocked_stage_3_candidate")
                can_execute = False

            keeper_rule = _get_val(t, "keeper_rule") or "BestModelKeeper only"
            if keeper_rule != "BestModelKeeper only":
                reasons.append("blocked_keeper_rule")
                can_execute = False

            exec_auth = _get_val(t, "execution_authority") or "scheduler_only"
            if exec_auth != "scheduler_only":
                reasons.append("blocked_execution_authority")
                can_execute = False

            if b and b.binding_status == "missing_trainer_binding":
                reasons.append("blocked_missing_trainer_binding")
                can_execute = False

            if can_execute:
                executable_later_count += 1
            else:
                blocked_count += 1
                for r in reasons:
                    blocked_reasons_summary[r] = blocked_reasons_summary.get(r, 0) + 1

            if can_execute:
                model_family_summary[model_family_str] = model_family_summary.get(model_family_str, 0) + 1
                if b:
                    trainer_family_summary[b.trainer_family] = trainer_family_summary.get(b.trainer_family, 0) + 1
                hpo_summary[hpo_strategy_str] = hpo_summary.get(hpo_strategy_str, 0) + 1

            spec = Stage2ReadyCandidateSpec(
                run_id=run_id,
                candidate_id=f"cand_s2_{h_id}",
                hypothesis_id=h_id,
                hypothesis_name=name,
                candidate_signature_id=b.candidate_signature_id if b else "unknown_sig",
                stage=t_stage_str,
                task_type=task_type,
                model_family=model_family_str,
                model_type=model_type_str,
                trainer_family=b.trainer_family if b else "unknown",
                trainer_adapter=b.trainer_adapter if b else "unknown",
                preprocessing_signature=b.preprocessing_signature if b else "unknown",
                feature_signature=b.feature_signature if b else "unknown",
                hpo_space_id=hpo_space_id,
                hpo_metadata={
                    "hpo_space_id": hpo_space_id,
                    "hpo_strategy": hpo_strategy_str,
                    "max_trials": int(_get_val(t.hpo_space, "max_trials") or 10),
                    "time_budget_seconds": float(_get_val(t.hpo_space, "time_budget_seconds") or 60.0),
                    "early_stopping": bool(_get_val(t.hpo_space, "early_stopping")),
                },
                validation_strategy_id=validation_strategy_id,
                prepared_data_contract_version=contract_version,
                feature_contract_hash=feature_contract_hash,
                estimated_cost=str(_get_val(t, "estimated_cost") or "1.0"),
                expected_gain=str(_get_val(t, "expected_gain") or "0.0"),
                priority="medium",
                compatibility_score=1.0,
                policy_allowed=can_execute,
                can_execute_later=can_execute,
                execution_mode="metadata_only_not_executed",
                reasons=reasons,
                warnings=[],
                keeper_rule=keeper_rule,
                execution_authority=exec_auth,
                metadata={
                    "stage": t_stage_str,
                    "tier": t_tier_str,
                },
            )
            candidate_specs.append(spec)

        return Stage2ReadyExecutionPlan(
            run_id=run_id,
            stage=stage,
            task_type=task_type,
            prepared_data_contract_valid=contract_valid,
            prepared_data_contract_version=contract_version,
            feature_contract_hash=feature_contract_hash,
            validation_strategy_id=validation_strategy_id,
            execution_mode="metadata_only_not_executed",
            candidate_count=len(candidate_items),
            executable_later_count=executable_later_count,
            blocked_count=blocked_count,
            candidate_specs=candidate_specs,
            bindings=bindings,
            blocked_reasons_summary=blocked_reasons_summary,
            trainer_family_summary=trainer_family_summary,
            model_family_summary=model_family_summary,
            hpo_summary=hpo_summary,
            warnings=warnings,
            keeper_safety=KEEPER_SAFETY,
        )

    def adapt(
        self,
        context: Mapping[str, Any] | None = None,
        input_dir: str | Path | None = None,
        output_dir: str | Path | None = None,
    ) -> Stage2SelectorAdapterReport:
        inputs = self.load_stage2_inputs(input_dir, context)
        candidates = inputs["candidates"]
        run_id = inputs["run_id"]
        stage = inputs["stage"]
        task_type = inputs["task_type"]
        source = inputs["source"]

        trace_events = []
        trace_events.append(Stage2AdapterTraceEvent(
            event_id=f"evt_s2_load_{run_id}",
            event_type="stage2_inputs_loaded",
            stage=stage,
            run_id=run_id,
            message=f"Loaded {len(candidates)} candidates from source: {source}",
            metadata={"source": source, "candidate_count": len(candidates)},
            created_at=datetime.datetime.utcnow().isoformat() + "Z",
        ))

        bindings = self.build_bindings(candidates, context)
        trace_events.append(Stage2AdapterTraceEvent(
            event_id=f"evt_s2_bind_{run_id}",
            event_type="stage2_bindings_built",
            stage=stage,
            run_id=run_id,
            message=f"Built trainer bindings for {len(bindings)} candidates",
            metadata={"binding_count": len(bindings)},
            created_at=datetime.datetime.utcnow().isoformat() + "Z",
        ))

        plan = self.build_execution_plan(candidates, bindings, context)
        trace_events.append(Stage2AdapterTraceEvent(
            event_id=f"evt_s2_plan_{run_id}",
            event_type="stage2_execution_plan_created",
            stage=stage,
            run_id=run_id,
            message=f"Created ready execution plan: executable={plan.executable_later_count}, blocked={plan.blocked_count}",
            metadata={
                "candidate_count": plan.candidate_count,
                "executable_later_count": plan.executable_later_count,
                "blocked_count": plan.blocked_count,
            },
            created_at=datetime.datetime.utcnow().isoformat() + "Z",
        ))

        if output_dir:
            self.save_execution_plan(plan, output_dir)
            self.save_bindings(bindings, output_dir)

            trace_path = Path(output_dir) / STAGE2_ADAPTER_TRACE_ARTIFACT
            with open(trace_path, "w", encoding="utf-8") as f:
                for ev in trace_events:
                    ev_dict = ev.to_dict()
                    if self.config.sanitize_reports:
                        ev_dict = _redact_dict_privacy(ev_dict)
                    f.write(json.dumps(ev_dict) + "\n")

        report = Stage2SelectorAdapterReport(
            run_id=run_id,
            stage=stage,
            task_type=task_type,
            input_batch_artifact="stage_2_ready_candidate_batch.json",
            input_bridge_artifact="brain_v2_hypothesis_selector_bridge.json",
            candidate_count=plan.candidate_count,
            executable_later_count=plan.executable_later_count,
            blocked_count=plan.blocked_count,
            execution_plan_artifact=STAGE2_READY_EXECUTION_PLAN_ARTIFACT,
            bindings_artifact=STAGE2_CANDIDATE_BINDINGS_ARTIFACT,
            trace_artifact=STAGE2_ADAPTER_TRACE_ARTIFACT,
            warnings=plan.warnings,
            keeper_safety=KEEPER_SAFETY,
            execution_mode="metadata_only_not_executed",
        )

        if output_dir:
            self.save_report(report, output_dir)

        return report

    def save_execution_plan(
        self,
        plan: Stage2ReadyExecutionPlan,
        output_dir: str | Path,
    ) -> Path:
        p = Path(output_dir)
        p.mkdir(parents=True, exist_ok=True)
        path = p / STAGE2_READY_EXECUTION_PLAN_ARTIFACT
        plan_dict = plan.to_dict()
        if self.config.sanitize_reports:
            plan_dict = _redact_dict_privacy(plan_dict)
        with open(path, "w", encoding="utf-8") as f:
            json.dump(plan_dict, f, indent=2)
        return path

    def save_bindings(
        self,
        bindings: list[Stage2CandidateBinding],
        output_dir: str | Path,
    ) -> Path:
        p = Path(output_dir)
        p.mkdir(parents=True, exist_ok=True)
        path = p / STAGE2_CANDIDATE_BINDINGS_ARTIFACT
        bindings_list = [b.to_dict() for b in bindings]
        if self.config.sanitize_reports:
            bindings_list = [_redact_dict_privacy(b) for b in bindings_list]
        with open(path, "w", encoding="utf-8") as f:
            json.dump(bindings_list, f, indent=2)
        return path

    def save_report(
        self,
        report: Stage2SelectorAdapterReport,
        output_dir: str | Path,
    ) -> Path:
        p = Path(output_dir)
        p.mkdir(parents=True, exist_ok=True)
        path = p / STAGE2_SELECTOR_ADAPTER_REPORT_ARTIFACT
        rep_dict = report.to_dict()
        if self.config.sanitize_reports:
            rep_dict = _redact_dict_privacy(rep_dict)
        with open(path, "w", encoding="utf-8") as f:
            json.dump(rep_dict, f, indent=2)
        return path


def adapt_stage2_selector_outputs(
    context: Mapping[str, Any] | None = None,
    input_dir: str | Path | None = None,
    output_dir: str | Path | None = None,
) -> Stage2SelectorAdapterReport:
    adapter = Stage2SelectorAdapter()
    return adapter.adapt(context, input_dir, output_dir)


def build_stage2_ready_execution_plan(
    context: Mapping[str, Any],
) -> Stage2ReadyExecutionPlan:
    adapter = Stage2SelectorAdapter()
    inputs = adapter.load_stage2_inputs(context=context)
    candidates = inputs["candidates"]
    bindings = adapter.build_bindings(candidates, context)
    return adapter.build_execution_plan(candidates, bindings, context)


def run_tool(
    context: Mapping[str, Any] | None = None,
    input_dir: str | Path | None = None,
    output_dir: str | Path | None = None,
) -> dict[str, Any]:
    ctx = context or {}
    report = adapt_stage2_selector_outputs(ctx, input_dir, output_dir)
    ret = report.to_dict()
    return _redact_dict_privacy(ret)
