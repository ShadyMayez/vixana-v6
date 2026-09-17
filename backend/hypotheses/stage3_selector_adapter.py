from __future__ import annotations

import dataclasses
import datetime
import json
from pathlib import Path
from typing import Any, Mapping

from .candidate_signature_registry import (
    _redact_dict_privacy,
)
from .stage_policy import normalize_stage_name, is_prepared_data_contract_valid

STAGE3_SELECTOR_ADAPTER_REPORT_ARTIFACT = "stage3_selector_adapter_report.json"
STAGE3_READY_EXECUTION_PLAN_ARTIFACT = "stage3_ready_execution_plan.json"
STAGE3_CANDIDATE_BINDINGS_ARTIFACT = "stage3_candidate_bindings.json"
STAGE3_PROTECTED_CANDIDATE_GUARD_ARTIFACT = "stage3_protected_candidate_guard.json"
STAGE3_ADAPTER_TRACE_ARTIFACT = "stage3_selector_adapter_trace.jsonl"

KEEPER_SAFETY = {
    "promotion_rule": "BestModelKeeper only",
    "can_train_models": False,
    "can_promote_model": False,
    "can_export_model": False,
    "can_mutate_scores": False,
    "can_mutate_best_model_keeper": False,
}

STAGE3_ADAPTER_FAMILY_MAP = {
    "mlp": "torch_mlp_adapter",
    "embedding_mlp": "torch_embedding_mlp_adapter",
    "entity_embedding": "torch_embedding_mlp_adapter",
    "tabnet": "tabnet_adapter",
    "pytorch_tabular": "pytorch_tabular_adapter",
    "ft_transformer": "tabular_transformer_adapter",
    "tabtransformer": "tabular_transformer_adapter",
    "transformer": "tabular_transformer_adapter",
    "custom_nn": "custom_nn_architecture_adapter",
    "neural_training": "neural_training_policy_adapter",
    "nn_optuna": "neural_hpo_adapter",
    "nn_random_search": "neural_hpo_adapter",
    "stage3_ensemble": "stage3_ensemble_adapter",
    "distillation": "distillation_adapter",
    "fallback": "stage3_fallback_decision_adapter",
}


@dataclasses.dataclass
class Stage3SelectorAdapterConfig:
    require_stage_3_gate: bool = True
    require_valid_prepared_contract: bool = True
    require_protected_candidate: bool = True
    block_gpu_when_unavailable: bool = True
    allow_unavailable_optional_dependencies_as_adapter_only: bool = True
    max_stage_3_candidates: int = 2
    execution_mode: str = "metadata_only_not_executed"
    sanitize_reports: bool = True

    def to_dict(self) -> dict[str, Any]:
        return dataclasses.asdict(self)


@dataclasses.dataclass
class Stage3CandidateBinding:
    hypothesis_id: str
    candidate_signature_id: str
    model_family: str
    model_type: str
    advanced_family: str
    adapter_family: str
    adapter_name: str
    architecture_family: str
    training_strategy: str
    hpo_space_id: str
    validation_strategy_id: str
    requires_gpu: bool
    requires_optional_dependency: bool
    optional_dependencies: list[str]
    dependency_status: str
    binding_status: str
    can_execute_later: bool
    missing_requirements: list[str]
    warnings: list[str]
    metadata: dict[str, Any]

    def to_dict(self) -> dict[str, Any]:
        return dataclasses.asdict(self)


@dataclasses.dataclass
class Stage3ProtectedCandidateGuard:
    run_id: str
    stage: str
    stage_3_gate_passed: bool
    prepared_data_contract_valid: bool
    protected_candidate_required: bool
    protected_candidate_count: int
    unprotected_candidate_count: int
    gpu_available: bool
    gpu_blocked_count: int
    dependency_warning_count: int
    stage_3_gate_block_count: int
    guard_passed: bool
    blocked_reasons: list[str]
    warnings: list[str]
    keeper_safety: dict[str, Any]

    def to_dict(self) -> dict[str, Any]:
        return dataclasses.asdict(self)


@dataclasses.dataclass
class Stage3ReadyCandidateSpec:
    run_id: str
    candidate_id: str
    hypothesis_id: str
    hypothesis_name: str
    candidate_signature_id: str
    stage: str
    task_type: str
    model_family: str
    model_type: str
    advanced_family: str
    adapter_family: str
    adapter_name: str
    architecture_family: str
    training_strategy: str
    neural_policy_metadata: dict[str, Any]
    hpo_space_id: str
    hpo_metadata: dict[str, Any]
    validation_strategy_id: str
    prepared_data_contract_version: str
    feature_contract_hash: str
    estimated_cost: str
    expected_gain: str
    priority: str
    compatibility_score: float
    requires_stage_3_gate: bool
    requires_gpu: bool
    requires_optional_dependency: bool
    optional_dependencies: list[str]
    dependency_status: str
    protected_candidate: bool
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
class Stage3ReadyExecutionPlan:
    run_id: str
    stage: str
    task_type: str
    stage_3_gate_passed: bool
    prepared_data_contract_valid: bool
    prepared_data_contract_version: str
    feature_contract_hash: str
    validation_strategy_id: str
    execution_mode: str
    candidate_count: int
    executable_later_count: int
    blocked_count: int
    protected_candidate_count: int
    candidate_specs: list[Stage3ReadyCandidateSpec]
    bindings: list[Stage3CandidateBinding]
    protected_guard: Stage3ProtectedCandidateGuard
    blocked_reasons_summary: dict[str, int]
    adapter_family_summary: dict[str, int]
    architecture_family_summary: dict[str, int]
    hpo_summary: dict[str, int]
    dependency_summary: dict[str, int]
    warnings: list[str]
    keeper_safety: dict[str, Any]

    def to_dict(self) -> dict[str, Any]:
        return {
            "run_id": self.run_id,
            "stage": self.stage,
            "task_type": self.task_type,
            "stage_3_gate_passed": self.stage_3_gate_passed,
            "prepared_data_contract_valid": self.prepared_data_contract_valid,
            "prepared_data_contract_version": self.prepared_data_contract_version,
            "feature_contract_hash": self.feature_contract_hash,
            "validation_strategy_id": self.validation_strategy_id,
            "execution_mode": self.execution_mode,
            "candidate_count": self.candidate_count,
            "executable_later_count": self.executable_later_count,
            "blocked_count": self.blocked_count,
            "protected_candidate_count": self.protected_candidate_count,
            "candidate_specs": [s.to_dict() for s in self.candidate_specs],
            "bindings": [b.to_dict() for b in self.bindings],
            "protected_guard": self.protected_guard.to_dict(),
            "blocked_reasons_summary": self.blocked_reasons_summary,
            "adapter_family_summary": self.adapter_family_summary,
            "architecture_family_summary": self.architecture_family_summary,
            "hpo_summary": self.hpo_summary,
            "dependency_summary": self.dependency_summary,
            "warnings": self.warnings,
            "keeper_safety": self.keeper_safety,
        }


@dataclasses.dataclass
class Stage3SelectorAdapterReport:
    run_id: str
    stage: str
    task_type: str
    input_batch_artifact: str
    input_bridge_artifact: str
    candidate_count: int
    executable_later_count: int
    blocked_count: int
    protected_candidate_count: int
    guard_passed: bool
    execution_plan_artifact: str
    bindings_artifact: str
    protected_guard_artifact: str
    trace_artifact: str
    warnings: list[str]
    keeper_safety: dict[str, Any]
    execution_mode: str = "metadata_only_not_executed"

    def to_dict(self) -> dict[str, Any]:
        return dataclasses.asdict(self)


@dataclasses.dataclass
class Stage3AdapterTraceEvent:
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


class Stage3SelectorAdapter:
    def __init__(self, config: Stage3SelectorAdapterConfig | None = None) -> None:
        self.config = config or Stage3SelectorAdapterConfig()

    def load_stage3_inputs(
        self,
        input_dir: str | Path | None = None,
        context: Mapping[str, Any] | None = None,
    ) -> dict[str, Any]:
        ctx = dict(context) if context else {}

        run_id = ctx.get("run_id") or "unknown_run"
        stage = ctx.get("stage") or ctx.get("active_stage") or ctx.get("current_stage") or "stage_3_advanced_lab"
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
            batch_path = p_dir / "stage_3_ready_candidate_batch.json"
            if batch_path.exists():
                try:
                    with open(batch_path, "r", encoding="utf-8") as f:
                        data = json.load(f)
                    h_ids = data.get("selected_hypothesis_ids") or []
                    if h_ids:
                        candidates = h_ids
                        source = "stage_3_ready_candidate_batch.json"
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

                    stage_val = _get_val(item, "stage", "stage_3_advanced_lab")
                    try:
                        stage_enum = HypothesisStage(stage_val)
                    except Exception:
                        stage_enum = HypothesisStage.STAGE_3_ADVANCED_LAB

                    tier_val = _get_val(item, "tier", "tier_3_neural")
                    try:
                        tier_enum = HypothesisTier(tier_val)
                    except Exception:
                        tier_enum = HypothesisTier.TIER_3_NEURAL_SWARM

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
                            model_family=_get_val(item, "model_family") or "nn",
                            model_type=_get_val(item, "model_type") or "nn",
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
    ) -> list[Stage3CandidateBinding]:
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

        optional_deps_available = (
            ctx.get("optional_dependencies_available")
            or ctx.get("installed_optional_dependencies")
            or ctx.get("available_dependencies")
            or []
        )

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

            arch_raw = _get_val(t.neural_policy, "architecture_family")
            arch_str = arch_raw.value if hasattr(arch_raw, "value") else str(arch_raw or "")

            strat_raw = _get_val(t.neural_policy, "training_strategy")
            strat_str = strat_raw.value if hasattr(strat_raw, "value") else str(strat_raw or "")

            model_type_raw = _get_val(t.model_policy, "model_type")
            model_type_str = model_type_raw.value if hasattr(model_type_raw, "value") else str(model_type_raw or "")

            model_family_raw = _get_val(t.model_policy, "model_family")
            model_family_str = model_family_raw.value if hasattr(model_family_raw, "value") else str(model_family_raw or "")

            h_id_lower = h_id.lower()

            advanced_family = "unknown"
            adapter_family = "unknown"

            # Match priority
            for candidate_key in [
                arch_str.lower(),
                strat_str.lower(),
                model_type_str.lower(),
                model_family_str.lower()
            ]:
                if candidate_key in STAGE3_ADAPTER_FAMILY_MAP:
                    advanced_family = candidate_key
                    adapter_family = STAGE3_ADAPTER_FAMILY_MAP[candidate_key]
                    break

            if adapter_family == "unknown":
                if "fallback" in h_id_lower:
                    advanced_family = "fallback"
                    adapter_family = STAGE3_ADAPTER_FAMILY_MAP["fallback"]
                elif "distill" in h_id_lower:
                    advanced_family = "distillation"
                    adapter_family = STAGE3_ADAPTER_FAMILY_MAP["distillation"]
                elif "ensemble" in h_id_lower or "blend" in h_id_lower or "stack" in h_id_lower:
                    advanced_family = "stage3_ensemble"
                    adapter_family = STAGE3_ADAPTER_FAMILY_MAP["stage3_ensemble"]
                elif "optuna" in h_id_lower:
                    advanced_family = "nn_optuna"
                    adapter_family = STAGE3_ADAPTER_FAMILY_MAP["nn_optuna"]
                elif "random_search" in h_id_lower:
                    advanced_family = "nn_random_search"
                    adapter_family = STAGE3_ADAPTER_FAMILY_MAP["nn_random_search"]
                elif "training" in h_id_lower:
                    advanced_family = "neural_training"
                    adapter_family = STAGE3_ADAPTER_FAMILY_MAP["neural_training"]

            missing_reqs = []
            warnings = []
            can_execute = True

            if not contract_valid:
                missing_reqs.append("prepared_data_contract_missing_or_invalid")
                can_execute = False

            if adapter_family == "unknown":
                binding_status = "missing_stage3_adapter_binding"
                missing_reqs.append("missing_stage3_adapter_binding")
                can_execute = False
            else:
                binding_status = "bound_metadata_only"

            req_deps = _get_val(t, "optional_dependencies") or []
            requires_dep = bool(_get_val(t, "requires_optional_dependency"))

            missing_deps = []
            if requires_dep:
                for dep in req_deps:
                    if dep not in optional_deps_available:
                        missing_deps.append(dep)

            if missing_deps:
                dependency_status = "missing_optional_dependency_adapter_only"
                if not self.config.allow_unavailable_optional_dependencies_as_adapter_only:
                    can_execute = False
                    missing_reqs.append("missing_optional_dependencies")
            else:
                dependency_status = "all_dependencies_available"

            bindings.append(Stage3CandidateBinding(
                hypothesis_id=h_id,
                candidate_signature_id=sig.candidate_signature_id,
                model_family=model_family_str,
                model_type=model_type_str,
                advanced_family=advanced_family,
                adapter_family=adapter_family,
                adapter_name=f"{adapter_family}_executor",
                architecture_family=arch_str if arch_str else "mlp",
                training_strategy=strat_str if strat_str else "adamw_cosine",
                hpo_space_id=sig.hpo_space_id,
                validation_strategy_id=sig.validation_strategy_id,
                requires_gpu=bool(_get_val(t, "requires_gpu")),
                requires_optional_dependency=requires_dep,
                optional_dependencies=req_deps,
                dependency_status=dependency_status,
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

    def build_protected_guard(
        self,
        candidate_items: list[Any],
        bindings: list[Stage3CandidateBinding],
        context: Mapping[str, Any] | None = None,
    ) -> Stage3ProtectedCandidateGuard:
        ctx = dict(context) if context else {}
        run_id = ctx.get("run_id") or "unknown_run"
        stage = ctx.get("stage") or ctx.get("active_stage") or ctx.get("current_stage") or "stage_3_advanced_lab"

        stage_3_gate_passed = bool(
            ctx.get("stage_3_gate_passed")
            or ctx.get("stage3_gate_passed")
            or ctx.get("advanced_gate_passed")
            or False
        )

        contract = (
            ctx.get("prepared_data_contract")
            or ctx.get("contract")
            or ctx.get("stage_1_contract")
            or ctx.get("minimum_stage_2_contract")
            or {}
        )
        contract_valid = is_prepared_data_contract_valid(contract)

        gpu_available = False
        budget = ctx.get("remaining_budget") or {}
        if budget:
            gpu_available = bool(budget.get("gpu_available", False))
        else:
            gpu_available = bool(ctx.get("gpu_available", False))

        binding_by_h_id = {b.hypothesis_id: b for b in bindings}

        protected_candidate_count = 0
        unprotected_candidate_count = 0
        gpu_blocked_count = 0
        dependency_warning_count = 0
        stage_3_gate_block_count = 0

        blocked_reasons = []
        warnings = []

        if not stage_3_gate_passed:
            blocked_reasons.append("blocked_stage_3_gate")

        if not contract_valid:
            blocked_reasons.append("prepared_data_contract_missing_or_invalid")

        for t in candidate_items:
            h_id = _get_val(t, "hypothesis_id")
            b = binding_by_h_id.get(h_id)

            t_stage_raw = _get_val(t, "stage")
            t_stage_str = t_stage_raw.value if hasattr(t_stage_raw, "value") else str(t_stage_raw)

            is_protected = False
            if _get_val(t, "protected_candidate") is True:
                is_protected = True
            elif _get_val(t.neural_policy, "protected_candidate") is True:
                is_protected = True
            elif _get_val(t, "requires_stage_3_gate") is True:
                is_protected = True
            elif "stage_3" in t_stage_str.lower():
                is_protected = True

            if is_protected:
                protected_candidate_count += 1
            else:
                unprotected_candidate_count += 1
                if self.config.require_protected_candidate:
                    blocked_reasons.append("blocked_unprotected_stage3_candidate")

            requires_gpu = bool(_get_val(t, "requires_gpu"))
            if requires_gpu and not gpu_available:
                gpu_blocked_count += 1
                if self.config.block_gpu_when_unavailable:
                    blocked_reasons.append("blocked_gpu_unavailable")

            if b and b.dependency_status == "missing_optional_dependency_adapter_only":
                dependency_warning_count += 1
                warnings.append(f"Candidate {h_id} has missing optional dependencies but allowed as adapter-only.")

            if not stage_3_gate_passed:
                stage_3_gate_block_count += 1

        guard_passed = len(blocked_reasons) == 0

        return Stage3ProtectedCandidateGuard(
            run_id=run_id,
            stage=stage,
            stage_3_gate_passed=stage_3_gate_passed,
            prepared_data_contract_valid=contract_valid,
            protected_candidate_required=self.config.require_protected_candidate,
            protected_candidate_count=protected_candidate_count,
            unprotected_candidate_count=unprotected_candidate_count,
            gpu_available=gpu_available,
            gpu_blocked_count=gpu_blocked_count,
            dependency_warning_count=dependency_warning_count,
            stage_3_gate_block_count=stage_3_gate_block_count,
            guard_passed=guard_passed,
            blocked_reasons=list(set(blocked_reasons)),
            warnings=list(set(warnings)),
            keeper_safety=KEEPER_SAFETY,
        )

    def build_execution_plan(
        self,
        candidate_items: list[Any],
        bindings: list[Stage3CandidateBinding],
        protected_guard: Stage3ProtectedCandidateGuard,
        context: Mapping[str, Any] | None = None,
    ) -> Stage3ReadyExecutionPlan:
        ctx = dict(context) if context else {}
        run_id = ctx.get("run_id") or "unknown_run"
        stage = ctx.get("stage") or ctx.get("active_stage") or ctx.get("current_stage") or "stage_3_advanced_lab"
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

        stage_3_gate_passed = protected_guard.stage_3_gate_passed
        gpu_available = protected_guard.gpu_available

        binding_by_h_id = {b.hypothesis_id: b for b in bindings}

        candidate_specs = []
        blocked_count = 0
        executable_later_count = 0
        protected_candidate_count = 0

        blocked_reasons_summary = {}
        adapter_family_summary = {}
        architecture_family_summary = {}
        hpo_summary = {}
        dependency_summary = {}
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

            is_protected = False
            if _get_val(t, "protected_candidate") is True:
                is_protected = True
            elif _get_val(t.neural_policy, "protected_candidate") is True:
                is_protected = True
            elif _get_val(t, "requires_stage_3_gate") is True:
                is_protected = True
            elif "stage_3" in t_stage_str.lower():
                is_protected = True

            if is_protected:
                protected_candidate_count += 1
            else:
                if self.config.require_protected_candidate:
                    reasons.append("blocked_unprotected_stage3_candidate")
                    can_execute = False

            if self.config.require_stage_3_gate and not stage_3_gate_passed:
                reasons.append("blocked_stage_3_gate")
                can_execute = False

            if self.config.require_valid_prepared_contract and not contract_valid:
                reasons.append("blocked_missing_contract")
                can_execute = False

            # Is it stage 3?
            is_stage_3_id = (
                "stage3" in h_id.lower()
                or "nn" in h_id.lower()
                or "neural" in h_id.lower()
                or "tabnet" in h_id.lower()
                or "transformer" in h_id.lower()
                or "pytorch_tabular" in h_id.lower()
                or "distill" in h_id.lower()
                or "ensemble" in h_id.lower()
                or t_stage_str == "stage_3_advanced_lab"
            )
            if not is_stage_3_id:
                reasons.append("blocked_not_stage3_candidate")
                can_execute = False

            requires_gpu = bool(_get_val(t, "requires_gpu"))
            if requires_gpu and not gpu_available:
                if self.config.block_gpu_when_unavailable:
                    reasons.append("blocked_gpu_unavailable")
                    can_execute = False

            keeper_rule = _get_val(t, "keeper_rule") or "BestModelKeeper only"
            if keeper_rule != "BestModelKeeper only":
                reasons.append("blocked_keeper_rule")
                can_execute = False

            exec_auth = _get_val(t, "execution_authority") or "scheduler_only"
            if exec_auth != "scheduler_only":
                reasons.append("blocked_execution_authority")
                can_execute = False

            if b and b.binding_status == "missing_stage3_adapter_binding":
                reasons.append("blocked_missing_stage3_adapter_binding")
                can_execute = False

            if b and b.dependency_status == "missing_optional_dependency_adapter_only":
                if not self.config.allow_unavailable_optional_dependencies_as_adapter_only:
                    reasons.append("blocked_missing_dependencies")
                    can_execute = False

            if can_execute:
                if executable_later_count >= self.config.max_stage_3_candidates:
                    reasons.append("blocked_budget_max_candidates_reached")
                    can_execute = False

            if can_execute:
                executable_later_count += 1
            else:
                blocked_count += 1
                for r in reasons:
                    blocked_reasons_summary[r] = blocked_reasons_summary.get(r, 0) + 1

            if can_execute:
                if b:
                    adapter_family_summary[b.adapter_family] = adapter_family_summary.get(b.adapter_family, 0) + 1
                    architecture_family_summary[b.architecture_family] = architecture_family_summary.get(b.architecture_family, 0) + 1
                hpo_summary[hpo_strategy_str] = hpo_summary.get(hpo_strategy_str, 0) + 1
                if b:
                    dependency_summary[b.dependency_status] = dependency_summary.get(b.dependency_status, 0) + 1

            n_policy = t.neural_policy
            arch_raw = _get_val(n_policy, "architecture_family")
            arch_str = arch_raw.value if hasattr(arch_raw, "value") else str(arch_raw or "mlp")

            strat_raw = _get_val(n_policy, "training_strategy")
            strat_str = strat_raw.value if hasattr(strat_raw, "value") else str(strat_raw or "adamw_cosine")

            h_layers_raw = _get_val(n_policy, "hidden_layers")
            if isinstance(h_layers_raw, list):
                h_layers = [int(x) for x in h_layers_raw]
            elif isinstance(h_layers_raw, (int, float)):
                h_layers = [int(h_layers_raw)]
            elif isinstance(h_layers_raw, str):
                try:
                    h_layers = [int(x.strip()) for x in h_layers_raw.split(",") if x.strip()]
                except Exception:
                    h_layers = [128, 64]
            else:
                h_layers = [128, 64]

            neural_meta = {
                "architecture_family": arch_str,
                "training_strategy": strat_str,
                "hidden_layers": h_layers,
                "hidden_units": h_layers[0] if h_layers else 128,
                "dropout": float(_get_val(n_policy, "dropout") or 0.1),
                "batch_norm": bool(_get_val(n_policy, "batch_norm")),
                "activation": str(_get_val(n_policy, "activation") or "relu"),
                "optimizer": str(_get_val(n_policy, "optimizer") or "adamw"),
                "learning_rate_range": [float(x) for x in _get_val(n_policy, "learning_rate_range") or [1e-4, 1e-2]],
                "weight_decay_range": [float(x) for x in _get_val(n_policy, "weight_decay_range") or [1e-6, 1e-3]],
                "batch_size": int(_get_val(n_policy, "batch_size") or 256),
                "max_epochs": int(_get_val(n_policy, "max_epochs") or 100),
                "early_stopping_patience": int(_get_val(n_policy, "early_stopping_patience") or 10),
                "protected_candidate": is_protected,
                "stage_3_only": True,
            }

            spec = Stage3ReadyCandidateSpec(
                run_id=run_id,
                candidate_id=f"cand_s3_{h_id}",
                hypothesis_id=h_id,
                hypothesis_name=name,
                candidate_signature_id=b.candidate_signature_id if b else "unknown_sig",
                stage=t_stage_str,
                task_type=task_type,
                model_family=model_family_str,
                model_type=model_type_str,
                advanced_family=b.advanced_family if b else "unknown",
                adapter_family=b.adapter_family if b else "unknown",
                adapter_name=b.adapter_name if b else "unknown",
                architecture_family=b.architecture_family if b else "unknown",
                training_strategy=b.training_strategy if b else "unknown",
                neural_policy_metadata=neural_meta,
                hpo_space_id=hpo_space_id,
                hpo_metadata={
                    "hpo_space_id": hpo_space_id,
                    "hpo_strategy": hpo_strategy_str,
                    "max_trials": int(_get_val(t.hpo_space, "max_trials") or 10),
                    "time_budget_seconds": float(_get_val(t.hpo_space, "time_budget_seconds") or 60.0),
                    "early_stopping": bool(_get_val(t.hpo_space, "early_stopping")),
                    "seed_stability_check": bool(_get_val(t.hpo_space, "seed_stability_check") or "stability" in h_id.lower()),
                },
                validation_strategy_id=validation_strategy_id,
                prepared_data_contract_version=contract_version,
                feature_contract_hash=feature_contract_hash,
                estimated_cost=str(_get_val(t, "estimated_cost") or "1.0"),
                expected_gain=str(_get_val(t, "expected_gain") or "0.0"),
                priority="high" if is_protected else "medium",
                compatibility_score=1.0,
                requires_stage_3_gate=bool(_get_val(t, "requires_stage_3_gate")),
                requires_gpu=requires_gpu,
                requires_optional_dependency=bool(_get_val(t, "requires_optional_dependency")),
                optional_dependencies=_get_val(t, "optional_dependencies") or [],
                dependency_status=b.dependency_status if b else "unknown",
                protected_candidate=is_protected,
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

        return Stage3ReadyExecutionPlan(
            run_id=run_id,
            stage=stage,
            task_type=task_type,
            stage_3_gate_passed=stage_3_gate_passed,
            prepared_data_contract_valid=contract_valid,
            prepared_data_contract_version=contract_version,
            feature_contract_hash=feature_contract_hash,
            validation_strategy_id=validation_strategy_id,
            execution_mode="metadata_only_not_executed",
            candidate_count=len(candidate_items),
            executable_later_count=executable_later_count,
            blocked_count=blocked_count,
            protected_candidate_count=protected_candidate_count,
            candidate_specs=candidate_specs,
            bindings=bindings,
            protected_guard=protected_guard,
            blocked_reasons_summary=blocked_reasons_summary,
            adapter_family_summary=adapter_family_summary,
            architecture_family_summary=architecture_family_summary,
            hpo_summary=hpo_summary,
            dependency_summary=dependency_summary,
            warnings=warnings,
            keeper_safety=KEEPER_SAFETY,
        )

    def adapt(
        self,
        context: Mapping[str, Any] | None = None,
        input_dir: str | Path | None = None,
        output_dir: str | Path | None = None,
    ) -> Stage3SelectorAdapterReport:
        inputs = self.load_stage3_inputs(input_dir, context)
        candidates = inputs["candidates"]
        run_id = inputs["run_id"]
        stage = inputs["stage"]
        task_type = inputs["task_type"]
        source = inputs["source"]

        trace_events = []
        trace_events.append(Stage3AdapterTraceEvent(
            event_id=f"evt_s3_load_{run_id}",
            event_type="stage3_inputs_loaded",
            stage=stage,
            run_id=run_id,
            message=f"Loaded {len(candidates)} candidates from source: {source}",
            metadata={"source": source, "candidate_count": len(candidates)},
            created_at=datetime.datetime.utcnow().isoformat() + "Z",
        ))

        bindings = self.build_bindings(candidates, context)
        trace_events.append(Stage3AdapterTraceEvent(
            event_id=f"evt_s3_bind_{run_id}",
            event_type="stage3_bindings_built",
            stage=stage,
            run_id=run_id,
            message=f"Built advanced bindings for {len(bindings)} candidates",
            metadata={"binding_count": len(bindings)},
            created_at=datetime.datetime.utcnow().isoformat() + "Z",
        ))

        guard = self.build_protected_guard(candidates, bindings, context)
        trace_events.append(Stage3AdapterTraceEvent(
            event_id=f"evt_s3_guard_{run_id}",
            event_type="stage3_protected_guard_created",
            stage=stage,
            run_id=run_id,
            message=f"Protected candidate guard created: passed={guard.guard_passed}",
            metadata={"guard_passed": guard.guard_passed, "blocked_reasons": guard.blocked_reasons},
            created_at=datetime.datetime.utcnow().isoformat() + "Z",
        ))

        plan = self.build_execution_plan(candidates, bindings, guard, context)
        trace_events.append(Stage3AdapterTraceEvent(
            event_id=f"evt_s3_plan_{run_id}",
            event_type="stage3_execution_plan_created",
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
            self.save_protected_guard(guard, output_dir)

            trace_path = Path(output_dir) / STAGE3_ADAPTER_TRACE_ARTIFACT
            with open(trace_path, "w", encoding="utf-8") as f:
                for ev in trace_events:
                    ev_dict = ev.to_dict()
                    if self.config.sanitize_reports:
                        ev_dict = _redact_dict_privacy(ev_dict)
                    f.write(json.dumps(ev_dict) + "\n")

        report = Stage3SelectorAdapterReport(
            run_id=run_id,
            stage=stage,
            task_type=task_type,
            input_batch_artifact="stage_3_ready_candidate_batch.json",
            input_bridge_artifact="brain_v2_hypothesis_selector_bridge.json",
            candidate_count=plan.candidate_count,
            executable_later_count=plan.executable_later_count,
            blocked_count=plan.blocked_count,
            protected_candidate_count=plan.protected_candidate_count,
            guard_passed=guard.guard_passed,
            execution_plan_artifact=STAGE3_READY_EXECUTION_PLAN_ARTIFACT,
            bindings_artifact=STAGE3_CANDIDATE_BINDINGS_ARTIFACT,
            protected_guard_artifact=STAGE3_PROTECTED_CANDIDATE_GUARD_ARTIFACT,
            trace_artifact=STAGE3_ADAPTER_TRACE_ARTIFACT,
            warnings=plan.warnings,
            keeper_safety=KEEPER_SAFETY,
            execution_mode=self.config.execution_mode,
        )

        if output_dir:
            self.save_report(report, output_dir)

        return report

    def save_execution_plan(
        self,
        plan: Stage3ReadyExecutionPlan,
        output_dir: str | Path,
    ) -> Path:
        p = Path(output_dir)
        p.mkdir(parents=True, exist_ok=True)
        path = p / STAGE3_READY_EXECUTION_PLAN_ARTIFACT
        plan_dict = plan.to_dict()
        if self.config.sanitize_reports:
            plan_dict = _redact_dict_privacy(plan_dict)
        with open(path, "w", encoding="utf-8") as f:
            json.dump(plan_dict, f, indent=2)
        return path

    def save_bindings(
        self,
        bindings: list[Stage3CandidateBinding],
        output_dir: str | Path,
    ) -> Path:
        p = Path(output_dir)
        p.mkdir(parents=True, exist_ok=True)
        path = p / STAGE3_CANDIDATE_BINDINGS_ARTIFACT
        bindings_list = [b.to_dict() for b in bindings]
        if self.config.sanitize_reports:
            bindings_list = [_redact_dict_privacy(b) for b in bindings_list]
        with open(path, "w", encoding="utf-8") as f:
            json.dump(bindings_list, f, indent=2)
        return path

    def save_protected_guard(
        self,
        guard: Stage3ProtectedCandidateGuard,
        output_dir: str | Path,
    ) -> Path:
        p = Path(output_dir)
        p.mkdir(parents=True, exist_ok=True)
        path = p / STAGE3_PROTECTED_CANDIDATE_GUARD_ARTIFACT
        guard_dict = guard.to_dict()
        if self.config.sanitize_reports:
            guard_dict = _redact_dict_privacy(guard_dict)
        with open(path, "w", encoding="utf-8") as f:
            json.dump(guard_dict, f, indent=2)
        return path

    def save_report(
        self,
        report: Stage3SelectorAdapterReport,
        output_dir: str | Path,
    ) -> Path:
        p = Path(output_dir)
        p.mkdir(parents=True, exist_ok=True)
        path = p / STAGE3_SELECTOR_ADAPTER_REPORT_ARTIFACT
        rep_dict = report.to_dict()
        if self.config.sanitize_reports:
            rep_dict = _redact_dict_privacy(rep_dict)
        with open(path, "w", encoding="utf-8") as f:
            json.dump(rep_dict, f, indent=2)
        return path


def adapt_stage3_selector_outputs(
    context: Mapping[str, Any] | None = None,
    input_dir: str | Path | None = None,
    output_dir: str | Path | None = None,
) -> Stage3SelectorAdapterReport:
    adapter = Stage3SelectorAdapter()
    return adapter.adapt(context, input_dir, output_dir)


def build_stage3_ready_execution_plan(
    context: Mapping[str, Any],
) -> Stage3ReadyExecutionPlan:
    adapter = Stage3SelectorAdapter()
    inputs = adapter.load_stage3_inputs(context=context)
    candidates = inputs["candidates"]
    bindings = adapter.build_bindings(candidates, context)
    guard = adapter.build_protected_guard(candidates, bindings, context)
    return adapter.build_execution_plan(candidates, bindings, guard, context)


def run_tool(
    context: Mapping[str, Any] | None = None,
    input_dir: str | Path | None = None,
    output_dir: str | Path | None = None,
) -> dict[str, Any]:
    ctx = context or {}
    report = adapt_stage3_selector_outputs(ctx, input_dir, output_dir)
    ret = report.to_dict()
    return _redact_dict_privacy(ret)
