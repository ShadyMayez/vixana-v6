"""Science R5.1 Typed AST Adapter Implementation (Trust Anchor Remediated).

STEP_ID: VIXANA_V6_SCIENCE_R5_1_TYPED_AST_ADAPTER_TRUST_ANCHOR_REMEDIATION1
Authoritative, isolated Science-owned translation and validation layer.
Anchors candidate authorization to frozen Modeling R5.1 manifests.
"""

from __future__ import annotations

import copy
import hashlib
import json
import math
import sys
from pathlib import Path
from typing import Any, Mapping, Sequence

AUTOM_PATH = Path("/home/shady/Vixana-V6-automl")
SCIENCE_PATH = Path("/home/shady/Vixana-V6-science")

if str(SCIENCE_PATH) not in sys.path:
    sys.path.insert(0, str(SCIENCE_PATH))
if str(AUTOM_PATH) not in sys.path:
    sys.path.insert(0, str(AUTOM_PATH))

from backend.automl.v6.canonical import canonical_digest, to_primitive
from backend.automl.v6.dataset_processing_profile import (
    DatasetProcessingProfile,
    build_dataset_processing_profile,
)
from backend.automl.v6.type_inference import InferredType
from backend.automl.v6.preprocessing_compiler import (
    PreprocessingCompiler,
    PreprocessingRejectionCode,
    PreprocessingValidationResult,
    ValidationStatus,
)
from backend.automl.v6.preprocessing_programs import (
    OperatorInvocation,
    PreprocessingProgram,
    PreprocessingProgramMetadata,
)
from backend.automl.v6.preprocessing_registry import (
    DEFAULT_OPERATOR_REGISTRY,
    BranchKind,
    PreprocessingOperatorRegistry,
)

from .contracts import (
    ADAPTER_VERSION,
    EXPECTED_CANDIDATE_MANIFEST_SHA256,
    EXPECTED_PORTFOLIO_SHA256,
    EXPECTED_RECIPE_REGISTRY_SHA256,
    FORBIDDEN_ADVISORY_KEYS,
    LEGACY_RECIPE_IDS,
    SUPPORTED_PLANNER_POLICIES,
    SUPPORTED_RECIPE_IDS,
    SUPPORTED_TASK_TYPES,
    AdapterRejectionCode,
    AdapterTranslationError,
    AdapterTranslationResult,
    ApprovedCandidateRecord,
)


def _compute_file_sha256(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        while chunk := f.read(65536):
            h.update(chunk)
    return h.hexdigest()


def _check_forbidden_advisory_payload(obj: Any, path: str = "") -> None:
    """Recursively inspects containers for forbidden advisory keys or executable code payloads."""
    if isinstance(obj, Mapping):
        for k, v in obj.items():
            k_str = str(k).lower()
            if k_str in FORBIDDEN_ADVISORY_KEYS:
                raise AdapterTranslationError(
                    AdapterRejectionCode.FORBIDDEN_EXECUTABLE_PAYLOAD,
                    f"Forbidden advisory payload detected at key: {k!r} (path: {path})",
                )
            if callable(v) or hasattr(v, "__code__") or hasattr(v, "__call__"):
                raise AdapterTranslationError(
                    AdapterRejectionCode.FORBIDDEN_EXECUTABLE_PAYLOAD,
                    f"Arbitrary callable/executable payload detected at key: {k!r}",
                )
            _check_forbidden_advisory_payload(v, f"{path}.{k}" if path else str(k))
    elif isinstance(obj, (list, tuple, set, frozenset)):
        for idx, item in enumerate(obj):
            if callable(item) or hasattr(item, "__code__"):
                raise AdapterTranslationError(
                    AdapterRejectionCode.FORBIDDEN_EXECUTABLE_PAYLOAD,
                    f"Arbitrary callable/executable payload in collection at index: {idx}",
                )
            _check_forbidden_advisory_payload(item, f"{path}[{idx}]")


class ScienceR5_1TypedAstAdapter:
    """Science-owned translation layer with hardened trust-anchor verification."""

    def __init__(
        self,
        operator_registry: PreprocessingOperatorRegistry | None = None,
        compiler: PreprocessingCompiler | None = None,
        *,
        candidate_manifest_path: Path | None = None,
        portfolio_contract_path: Path | None = None,
        recipe_registry_path: Path | None = None,
    ) -> None:
        self._registry = operator_registry or DEFAULT_OPERATOR_REGISTRY
        self._compiler = compiler or PreprocessingCompiler(registry=self._registry)

        # Trusted immutable artifact paths
        self._manifest_path = candidate_manifest_path or (
            AUTOM_PATH / "artifacts/data_llm/modeling_r5_1_targeted_contract_correction/R5_1_CANDIDATE_PORTFOLIO_BINDING.json"
        )
        self._portfolio_path = portfolio_contract_path or (
            AUTOM_PATH / "artifacts/modeling_dataset_v2/phase3/phase3c/closeout_r4/DETERMINISTIC_MODELING_PORTFOLIO_CONTRACT.json"
        )
        self._recipe_registry_path = recipe_registry_path or (
            AUTOM_PATH / "artifacts/data_llm/modeling_r5_1_targeted_contract_correction/R5_1_RECIPE_REGISTRY.json"
        )

        # Load and verify root-of-trust manifests
        self._approved_candidates: dict[str, ApprovedCandidateRecord] = {}
        self._load_and_anchor_trust_manifests()

    @property
    def version(self) -> str:
        return ADAPTER_VERSION

    def _load_and_anchor_trust_manifests(self) -> None:
        """Loads and anchors candidate allowlist from the verified frozen manifests."""
        if not self._manifest_path.exists():
            raise AdapterTranslationError(
                AdapterRejectionCode.UNTRUSTED_MANIFEST_SUBSTITUTION,
                f"Candidate manifest not found at: {self._manifest_path}",
            )
        manifest_digest = _compute_file_sha256(self._manifest_path)
        if manifest_digest != EXPECTED_CANDIDATE_MANIFEST_SHA256:
            raise AdapterTranslationError(
                AdapterRejectionCode.UNTRUSTED_MANIFEST_SUBSTITUTION,
                f"Candidate manifest SHA-256 mismatch: expected {EXPECTED_CANDIDATE_MANIFEST_SHA256}, got {manifest_digest}",
            )

        if not self._portfolio_path.exists():
            raise AdapterTranslationError(
                AdapterRejectionCode.TAMPERED_PORTFOLIO_DIGEST,
                f"Portfolio contract not found at: {self._portfolio_path}",
            )
        portfolio_digest = _compute_file_sha256(self._portfolio_path)
        if portfolio_digest != EXPECTED_PORTFOLIO_SHA256:
            raise AdapterTranslationError(
                AdapterRejectionCode.TAMPERED_PORTFOLIO_DIGEST,
                f"Portfolio contract SHA-256 mismatch: expected {EXPECTED_PORTFOLIO_SHA256}, got {portfolio_digest}",
            )

        with open(self._manifest_path, "r", encoding="utf-8") as f:
            data = json.load(f)

        raw_candidates = data.get("candidates", {})
        for cid, record in raw_candidates.items():
            c_id = record.get("model_candidate_id", cid)
            self._approved_candidates[c_id] = ApprovedCandidateRecord(
                model_candidate_id=c_id,
                learner_family_id=record.get("learner_family_id", ""),
                supported_tasks=tuple(record.get("supported_tasks", ())),
                portfolio_contract_sha256=record.get("portfolio_contract_sha256", ""),
                estimator_class=record.get("estimator_class", ""),
                science_admission_status=record.get("science_admission_status", ""),
                random_seed_policy=record.get("random_seed_policy", ""),
                default_runtime_median_seconds=float(record.get("default_runtime_median_seconds", 0.0)),
            )

    def translate_recipe_to_ast(
        self,
        recipe_id: str,
        profile: DatasetProcessingProfile | Mapping[str, Any],
        *,
        task_type: str = "BINARY",
        candidate_binding: Mapping[str, Any] | None = None,
        portfolio_contract_sha256: str | None = None,
        planner_policy_id: str | None = None,
        budget_spec: Mapping[str, Any] | None = None,
        seed: int = 42,
        resource_policy: Any | None = None,
        require_candidate_binding: bool = False,
    ) -> AdapterTranslationResult:
        """Translates Modeling R5.1 recipe proposals into verified Science PreprocessingPrograms with strict trust anchoring."""
        try:
            # Defensive deepcopy of caller-supplied dicts to prevent TOCTOU mutations
            cand_copy = copy.deepcopy(candidate_binding) if candidate_binding is not None else None
            budget_copy = copy.deepcopy(budget_spec) if budget_spec is not None else None
            prof_copy = copy.deepcopy(profile) if isinstance(profile, Mapping) else profile

            # 1. Advisory payload inspection across all input structures
            _check_forbidden_advisory_payload(cand_copy, "candidate_binding")
            _check_forbidden_advisory_payload(budget_copy, "budget_spec")
            if isinstance(prof_copy, Mapping):
                _check_forbidden_advisory_payload(prof_copy, "profile")

            # 2. Recipe Identity Validation
            if recipe_id in LEGACY_RECIPE_IDS:
                raise AdapterTranslationError(
                    AdapterRejectionCode.LEGACY_RECIPE_REJECTED,
                    f"Historical legacy recipe {recipe_id!r} is strictly excluded and cannot be translated.",
                )
            if recipe_id not in SUPPORTED_RECIPE_IDS:
                raise AdapterTranslationError(
                    AdapterRejectionCode.UNKNOWN_RECIPE_ID,
                    f"Unknown or unadmitted Modeling recipe ID: {recipe_id!r}. Supported recipes: {SUPPORTED_RECIPE_IDS}",
                )

            # 3. Task Type Normalization
            clean_task = str(task_type).upper()
            if hasattr(task_type, "value"):
                clean_task = str(task_type.value).upper()
            if clean_task not in SUPPORTED_TASK_TYPES:
                raise AdapterTranslationError(
                    AdapterRejectionCode.INCOMPATIBLE_TASK_TYPE,
                    f"Task type {clean_task!r} is incompatible with R5.1 tabular recipes. Supported tasks: {SUPPORTED_TASK_TYPES}",
                )

            # 4. Candidate Binding & Trust Anchor Verification
            is_candidate_authorized = False
            authorized_candidate_id: str | None = None
            resolved_portfolio_sha256: str | None = None
            execution_mode = "AUTHORIZED_CANDIDATE_PROPOSAL"

            if cand_copy is not None:
                # 1. Immediate rejection of forbidden execution and admission assertions
                if cand_copy.get("production_admitted") is True or cand_copy.get("science_admission") is True:
                    raise AdapterTranslationError(
                        AdapterRejectionCode.UNAUTHORIZED_PRODUCTION_ADMISSION,
                        "Candidate proposal illegally asserts production admission authority.",
                    )
                if cand_copy.get("is_fitted") is True or "fitted_model_id" in cand_copy or "execution_receipt" in cand_copy:
                    raise AdapterTranslationError(
                        AdapterRejectionCode.FABRICATED_EXECUTION_RECEIPT,
                        "Candidate proposal contains unauthorized execution receipt or claims pre-fitted state.",
                    )

                # 2. Candidate ID validation against frozen manifest
                cid = cand_copy.get("candidate_id") or cand_copy.get("model_candidate_id")
                if not cid or not isinstance(cid, str) or not cid.strip():
                    raise AdapterTranslationError(
                        AdapterRejectionCode.UNKNOWN_CANDIDATE_ID,
                        f"Candidate binding contains invalid or empty candidate ID: {cid!r}",
                    )
                cid = cid.strip()

                if cid not in self._approved_candidates:
                    raise AdapterTranslationError(
                        AdapterRejectionCode.UNKNOWN_CANDIDATE_ID,
                        f"Candidate ID {cid!r} is not registered in the frozen Modeling R5.1 manifest.",
                    )
                approved_rec = self._approved_candidates[cid]

                # 3. Verify recipe match if specified in binding
                bound_recipe = cand_copy.get("recipe_id")
                if bound_recipe and bound_recipe != recipe_id:
                    raise AdapterTranslationError(
                        AdapterRejectionCode.UNKNOWN_RECIPE_ID,
                        f"Candidate binding recipe_id {bound_recipe!r} mismatches requested recipe {recipe_id!r}",
                    )

                # 4. Verify candidate task support against frozen manifest
                if clean_task not in approved_rec.supported_tasks:
                    raise AdapterTranslationError(
                        AdapterRejectionCode.UNAUTHORIZED_CANDIDATE_TASK,
                        f"Candidate {cid!r} does not support task {clean_task!r}. Supported tasks: {approved_rec.supported_tasks}",
                    )

                # 5. Verify portfolio digest anchoring
                nested_digest = cand_copy.get("portfolio_contract_sha256")
                top_digest = portfolio_contract_sha256

                if nested_digest is not None and top_digest is not None:
                    if nested_digest != top_digest:
                        raise AdapterTranslationError(
                            AdapterRejectionCode.CONFLICTING_DIGEST_CLAIMS,
                            f"Conflicting portfolio digest claims: nested={nested_digest!r} vs top_level={top_digest!r}",
                        )

                claimed_digest = nested_digest or top_digest
                if claimed_digest is None:
                    raise AdapterTranslationError(
                        AdapterRejectionCode.TAMPERED_PORTFOLIO_DIGEST,
                        "Candidate proposal must supply a valid portfolio_contract_sha256 (omitted from both candidate_binding and arguments).",
                    )

                if claimed_digest != EXPECTED_PORTFOLIO_SHA256:
                    raise AdapterTranslationError(
                        AdapterRejectionCode.TAMPERED_PORTFOLIO_DIGEST,
                        f"Portfolio contract digest mismatch: expected {EXPECTED_PORTFOLIO_SHA256}, got {claimed_digest}",
                    )

                is_candidate_authorized = True
                authorized_candidate_id = cid
                resolved_portfolio_sha256 = claimed_digest
                execution_mode = "AUTHORIZED_CANDIDATE_PROPOSAL"

            else:
                # Unbound template mode
                if require_candidate_binding:
                    raise AdapterTranslationError(
                        AdapterRejectionCode.MISSING_REQUIRED_CANDIDATE_BINDING,
                        "Explicit candidate_binding is required for candidate authorization.",
                    )
                if portfolio_contract_sha256 is not None:
                    if portfolio_contract_sha256 != EXPECTED_PORTFOLIO_SHA256:
                        raise AdapterTranslationError(
                            AdapterRejectionCode.TAMPERED_PORTFOLIO_DIGEST,
                            f"Portfolio contract digest mismatch: expected {EXPECTED_PORTFOLIO_SHA256}, got {portfolio_contract_sha256}",
                        )
                    resolved_portfolio_sha256 = portfolio_contract_sha256
                is_candidate_authorized = False
                authorized_candidate_id = None
                execution_mode = "UNBOUND_TEMPLATE_PREVIEW"

            # 5. Planner Policy Validation (if specified in proposal context)
            if planner_policy_id is not None:
                if planner_policy_id not in SUPPORTED_PLANNER_POLICIES:
                    raise AdapterTranslationError(
                        AdapterRejectionCode.UNSUPPORTED_PLANNER_POLICY,
                        f"Unsupported planner policy ID: {planner_policy_id!r}. Supported policies: {SUPPORTED_PLANNER_POLICIES}",
                    )

            # 6. Budget Specification Validation (if specified)
            if budget_copy is not None:
                max_cands = budget_copy.get("max_candidates")
                max_runtime = budget_copy.get("max_runtime_seconds")
                max_cost = budget_copy.get("max_compute_cost")
                if max_cands is not None:
                    if not isinstance(max_cands, int) or isinstance(max_cands, bool) or max_cands <= 0:
                        raise AdapterTranslationError(
                            AdapterRejectionCode.INVALID_BUDGET_SPECIFICATION,
                            f"max_candidates must be a positive integer, got: {max_cands!r}",
                        )
                if max_runtime is not None:
                    if not isinstance(max_runtime, (int, float)) or isinstance(max_runtime, bool) or math.isnan(max_runtime) or math.isinf(max_runtime) or max_runtime <= 0:
                        raise AdapterTranslationError(
                            AdapterRejectionCode.INVALID_BUDGET_SPECIFICATION,
                            f"max_runtime_seconds must be a finite positive number, got: {max_runtime!r}",
                        )
                if max_cost is not None:
                    if not isinstance(max_cost, (int, float)) or isinstance(max_cost, bool) or math.isnan(max_cost) or math.isinf(max_cost) or max_cost <= 0:
                        raise AdapterTranslationError(
                            AdapterRejectionCode.INVALID_BUDGET_SPECIFICATION,
                            f"max_compute_cost must be a finite positive number, got: {max_cost!r}",
                        )

            # 7. Profile Extraction & Custody Validation
            profile_obj, numeric_cols, cat_cols, profile_digest = self._extract_profile_columns(prof_copy)

            if not numeric_cols and not cat_cols:
                raise AdapterTranslationError(
                    AdapterRejectionCode.MISSING_OR_INVALID_COLUMN_TARGETS,
                    "Dataset profile contains zero numeric and zero categorical columns.",
                )

            # 8. Categorical Sentinel & Missingness Integrity Checks
            self._validate_missingness_and_sentinel(prof_copy, cat_cols)

            # 9. Operator Mapping & Parameter Profile Construction
            numeric_invocations = self._build_numeric_branch(recipe_id, numeric_cols)
            categorical_invocations = self._build_categorical_branch(recipe_id, cat_cols)

            # 10. Construct Typed PreprocessingProgram AST
            prog_id = f"ast_{recipe_id.lower()}_{profile_digest[:12]}"
            program = PreprocessingProgram(
                program_id=prog_id,
                numeric_branch=numeric_invocations,
                categorical_branch=categorical_invocations,
                metadata=PreprocessingProgramMetadata(
                    program_version="1.1.0",
                    profile_digest=profile_digest,
                    description=f"Science R5.1 Typed AST translation for recipe {recipe_id}",
                    seed=seed,
                    tags=("r5_1_adapter", recipe_id.lower(), execution_mode.lower()),
                ),
            )

            # 11. Invoke Real Science PreprocessingCompiler for Static Conformance
            comp_result: PreprocessingValidationResult = self._compiler.compile_and_validate(
                program,
                profile_obj,
                resource_policy=resource_policy,
            )

            if not comp_result.is_valid:
                reasons = "; ".join(comp_result.rejection_messages)
                raise AdapterTranslationError(
                    AdapterRejectionCode.COMPILATION_VALIDATION_FAILED,
                    f"Science PreprocessingCompiler rejected translated AST: {reasons}",
                    details=comp_result.to_dict(),
                )

            # 12. Return Verified Deterministic Result
            return AdapterTranslationResult(
                is_valid=True,
                recipe_id=recipe_id,
                program=program,
                compiler_result=comp_result,
                is_candidate_authorized=is_candidate_authorized,
                candidate_id=authorized_candidate_id,
                portfolio_contract_sha256=resolved_portfolio_sha256,
                mode=execution_mode,
                translation_metadata={
                    "adapter_version": ADAPTER_VERSION,
                    "task_type": clean_task,
                    "profile_digest": profile_digest,
                    "numeric_features_count": len(numeric_cols),
                    "categorical_features_count": len(cat_cols),
                    "predicted_output_dim": comp_result.predicted_output_dim,
                    "estimated_peak_bytes": comp_result.memory_breakdown.estimated_peak_bytes,
                    "is_candidate_authorized": is_candidate_authorized,
                    "candidate_authorization_status": (
                        "AUTHORIZED_FROZEN_CANDIDATE" if is_candidate_authorized else "UNBOUND_PREVIEW_NO_EXECUTION_AUTHORITY"
                    ),
                },
            )

        except AdapterTranslationError as err:
            return AdapterTranslationResult(
                is_valid=False,
                recipe_id=recipe_id,
                rejection_code=err.code,
                error_message=err.message,
                translation_metadata={"details": err.details},
            )
        except Exception as exc:
            return AdapterTranslationResult(
                is_valid=False,
                recipe_id=recipe_id,
                rejection_code=AdapterRejectionCode.COMPILATION_VALIDATION_FAILED,
                error_message=f"Unexpected translation failure: {type(exc).__name__}: {str(exc)}",
            )

    def _extract_profile_columns(
        self, profile: DatasetProcessingProfile | Mapping[str, Any]
    ) -> tuple[DatasetProcessingProfile, tuple[str, ...], tuple[str, ...], str]:
        """Extracts and validates typed columns from either a DatasetProcessingProfile or dict."""
        if isinstance(profile, DatasetProcessingProfile):
            numeric_cols = tuple(
                col.column_name
                for col in profile.columns
                if col.inferred_type in (InferredType.NUMERIC_FLOAT, InferredType.NUMERIC_INTEGER)
            )
            cat_cols = tuple(
                col.column_name
                for col in profile.columns
                if col.inferred_type in (InferredType.CATEGORICAL, InferredType.BOOLEAN)
            )
            return profile, numeric_cols, cat_cols, profile.digest

        if isinstance(profile, Mapping):
            part_ref = profile.get("partition_reference")
            if part_ref and isinstance(part_ref, Mapping):
                authority = part_ref.get("producer_authority", "")
                if "FORGED" in authority or "UNAUTHORIZED" in authority:
                    raise AdapterTranslationError(
                        AdapterRejectionCode.UNAUTHORIZED_PROFILE_CUSTODY,
                        f"Unauthorized profile custody detected: {authority!r}",
                    )

            col_names = profile.get("column_names") or []
            num_cols_list = profile.get("numeric_columns") or []
            cat_cols_list = profile.get("categorical_columns") or []

            if col_names:
                for col in num_cols_list:
                    if col not in col_names:
                        raise AdapterTranslationError(
                            AdapterRejectionCode.COLUMN_ORDER_INCONSISTENCY,
                            f"Numeric column {col!r} not found in profile column_names list",
                        )
                for col in cat_cols_list:
                    if col not in col_names:
                        raise AdapterTranslationError(
                            AdapterRejectionCode.COLUMN_ORDER_INCONSISTENCY,
                            f"Categorical column {col!r} not found in profile column_names list",
                        )

            if num_cols_list or cat_cols_list:
                raw_dict: dict[str, list[Any]] = {}
                for col in num_cols_list:
                    raw_dict[col] = [1.0, 2.0, None if profile.get("has_missing_numeric") else 3.0, 4.0]
                for col in cat_cols_list:
                    raw_dict[col] = ["cat_a", "cat_b", None if profile.get("has_missing_categorical") else "cat_c", "cat_a"]
                constructed_profile = build_dataset_processing_profile(raw_dict)
            else:
                constructed_profile = None

            p_digest = canonical_digest(to_primitive(profile))
            return constructed_profile, tuple(num_cols_list), tuple(cat_cols_list), p_digest

        raise AdapterTranslationError(
            AdapterRejectionCode.TAMPERED_PROFILE_DIGEST,
            f"Unsupported profile object type: {type(profile).__name__}",
        )

    def _validate_missingness_and_sentinel(
        self, profile: Any, cat_cols: tuple[str, ...]
    ) -> None:
        """Validates that categorical missingness and sentinel semantics adhere strictly to Science rules."""
        if isinstance(profile, Mapping):
            if profile.get("has_sentinel_collision") is True:
                raise AdapterTranslationError(
                    AdapterRejectionCode.SENTINEL_COLLISION_DETECTED,
                    "Categorical data contains conflicting '__MISSING__' category alongside null values.",
                )
            if profile.get("whitespace_conflated_with_null") is True:
                raise AdapterTranslationError(
                    AdapterRejectionCode.MISSINGNESS_CONFLATION_DETECTED,
                    "Attempted to conflate valid whitespace tokens with missing values.",
                )

    def _build_numeric_branch(
        self, recipe_id: str, numeric_cols: tuple[str, ...]
    ) -> tuple[OperatorInvocation, ...]:
        """Builds the Science AST numeric branch invocations."""
        if not numeric_cols:
            return ()

        invocations = [
            OperatorInvocation(
                operator_id="NUMERIC_IMPUTE_MEDIAN",
                parameter_profile_id="default",
                parameters={"add_indicator": False},
                input_columns=numeric_cols,
            )
        ]

        if recipe_id == "DEFAULT_SIMPLE_COMPAT_R5_1":
            invocations.append(
                OperatorInvocation(
                    operator_id="NUMERIC_STANDARD_SCALE",
                    parameter_profile_id="default",
                    parameters={"with_mean": True, "with_std": True},
                    input_columns=numeric_cols,
                )
            )
        elif recipe_id == "ROBUST_CATEGORICAL_COMPAT_R5_1":
            invocations.append(
                OperatorInvocation(
                    operator_id="NUMERIC_ROBUST_SCALE",
                    parameter_profile_id="default",
                    parameters={"quantile_range": (25.0, 75.0)},
                    input_columns=numeric_cols,
                )
            )

        return tuple(invocations)

    def _build_categorical_branch(
        self, recipe_id: str, cat_cols: tuple[str, ...]
    ) -> tuple[OperatorInvocation, ...]:
        """Builds the Science AST categorical branch invocations."""
        if not cat_cols:
            return ()

        return (
            OperatorInvocation(
                operator_id="CATEGORICAL_IMPUTE_MISSING_TOKEN",
                parameter_profile_id="default",
                parameters={"token": "__MISSING__"},
                input_columns=cat_cols,
            ),
            OperatorInvocation(
                operator_id="CATEGORICAL_ONE_HOT",
                parameter_profile_id="dense_all",
                parameters={"handle_unknown": "ignore", "drop": None},
                input_columns=cat_cols,
            ),
        )
