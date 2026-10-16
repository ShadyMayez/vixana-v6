"""Science R5.1 Guarded Execution Bridge (Isolated No-Fit Remediation).

STEP_ID: VIXANA_V6_SCIENCE_R5_1_EXECUTION_BRIDGE_REMEDIATION1
Connects validated HardenedScienceConsumerHarness to typed ModelingProgram and record-only boundary:
- Replaces any callable dispatch with an internal, non-executing boundary record.
- Forbids any user-provided callable or method invocation (fails closed if callable provided).
- Enforces exact canonical full-table SHA256 in profile.dataset_digest (synthetic-only contract);
  recomputes from supplied train table and requires bit-for-bit equality.
- Recomputes build_dataset_processing_profile from supplied table and requires full profile.digest equality.
- Returns exact train and val table SHA256 digests in result details for audit.
- Verifies loaded Modeling runtime modules: module.__file__ resolved paths beneath pinned repo and file hashes.
- Verifies candidate manifest file hash (c4a014...) separately from internal portfolio contract sha256 (8883...).
- Verifies frozen recipe registry file hash (c72de4...) and full candidate record metadata fields.
- Passes only guarded feature view objects and program (no raw Arrow tables).
"""

from __future__ import annotations

import hashlib
import json
import subprocess
from pathlib import Path
from typing import Any, Mapping

import pyarrow as pa

from scripts.successor_preparation.merged_import_boundary import require_merged_v6_imports
from scripts.successor_preparation.unified_repo_binding_v1 import (
    UNIFIED_REPO_ROOT,
    verify_science_source_files,
)

require_merged_v6_imports(__file__)

from backend.automl.v6.dataset_processing_profile import (
    DatasetProcessingProfile,
    build_dataset_processing_profile,
)
from scripts.successor_preparation.science_r5_1_runtime_sentinel_remediation1 import (
    HardenedScienceConsumerHarness,
)
from scripts.successor_preparation.science_r5_1_runtime_sentinel_remediation1.contracts import (
    GuardStatus,
    GuardedExecutionResult,
)
from scripts.successor_preparation.science_r5_1_runtime_sentinel_remediation1.sentinel_guard import (
    RuntimeSentinelGuard,
)

from .contracts import (
    EXPECTED_CANDIDATE_MANIFEST_SHA256,
    EXPECTED_MODELING_GIT_HEAD,
    EXPECTED_MODULE_SHA256,
    EXPECTED_PORTFOLIO_CONTRACT_SHA256,
    EXPECTED_RECIPE_REGISTRY_SHA256,
    FROZEN_CANDIDATE_ID,
    FROZEN_RECIPE_ID,
    BridgeExecutionResult,
    BridgeStatus,
    ExecutionBridgeConfig,
    NonExecutingLearnerBoundaryRecord,
)
from .sandbox_preflight import HostSandboxPreflight


class ScienceR5_1GuardedExecutionBridge:
    """Isolated, no-fit execution bridge for R5.1 synthetic guarded Ridge candidate."""

    def __init__(
        self,
        config: ExecutionBridgeConfig | None = None,
        consumer_harness: HardenedScienceConsumerHarness | None = None,
    ) -> None:
        self._config = config or ExecutionBridgeConfig()
        self._harness = consumer_harness or HardenedScienceConsumerHarness()
        self._probe_counter = 0

    @property
    def config(self) -> ExecutionBridgeConfig:
        return self._config

    @property
    def harness(self) -> HardenedScienceConsumerHarness:
        return self._harness

    def verify_modeling_runtime_source_identity(self) -> tuple[bool, str, dict[str, Any]]:
        """Verifies git HEAD, on-disk manifests/registry, and already-loaded module integrity."""
        repo_path = self._config.modeling_repo_path
        if not repo_path.exists():
            return False, f"Modeling repository not found at {repo_path}", {}

        repo_resolved = repo_path.resolve()
        if repo_resolved != UNIFIED_REPO_ROOT:
            return False, "Modeling source path is not the reviewed unified repository", {}

        # 1. Check Git HEAD commit
        try:
            head_proc = subprocess.run(
                ["git", "rev-parse", "HEAD"],
                cwd=str(repo_path),
                capture_output=True,
                text=True,
                timeout=5.0,
            )
            head_commit = head_proc.stdout.strip()
            if head_commit != EXPECTED_MODELING_GIT_HEAD:
                return False, f"Modeling git HEAD {head_commit} != expected {EXPECTED_MODELING_GIT_HEAD}", {}
        except Exception as exc:
            return False, f"Failed to inspect git HEAD of Modeling repo: {exc}", {}

        science_ok, science_reason = verify_science_source_files()
        if not science_ok:
            return False, science_reason, {}

        # 2. Check Candidate Manifest File SHA256 and Field Values
        manifest_path = repo_path / "artifacts/data_llm/modeling_r5_1_targeted_contract_correction/R5_1_CANDIDATE_PORTFOLIO_BINDING.json"
        if not manifest_path.exists():
            return False, f"Missing candidate portfolio binding: {manifest_path}", {}
        with open(manifest_path, "rb") as f:
            manifest_sha = hashlib.sha256(f.read()).hexdigest()
        if manifest_sha != EXPECTED_CANDIDATE_MANIFEST_SHA256:
            return False, f"Candidate manifest sha {manifest_sha} != expected {EXPECTED_CANDIDATE_MANIFEST_SHA256}", {}

        with open(manifest_path, "r", encoding="utf-8") as f:
            manifest_json = json.load(f)
        if manifest_json.get("portfolio_contract_sha256") != EXPECTED_PORTFOLIO_CONTRACT_SHA256:
            return False, "Candidate manifest internal portfolio contract sha256 mismatch", {}
        if FROZEN_CANDIDATE_ID not in manifest_json.get("candidates", {}):
            return False, f"Candidate {FROZEN_CANDIDATE_ID} not found in verified manifest", {}
        cand_rec = manifest_json["candidates"][FROZEN_CANDIDATE_ID]
        if cand_rec.get("learner_family_id") != "ridge_regression":
            return False, f"Candidate learner_family_id {cand_rec.get('learner_family_id')} != ridge_regression", {}
        if cand_rec.get("supported_tasks") != ["REGRESSION"]:
            return False, f"Candidate supported_tasks {cand_rec.get('supported_tasks')} != ['REGRESSION']", {}
        if cand_rec.get("portfolio_contract_sha256") != EXPECTED_PORTFOLIO_CONTRACT_SHA256:
            return False, "Candidate record internal portfolio contract sha256 mismatch", {}

        portfolio_path = repo_path / (
            "artifacts/modeling_dataset_v2/phase3/phase3c/closeout_r4/"
            "DETERMINISTIC_MODELING_PORTFOLIO_CONTRACT.json"
        )
        if not portfolio_path.is_file():
            return False, f"Missing frozen portfolio contract: {portfolio_path}", {}
        portfolio_sha = hashlib.sha256(portfolio_path.read_bytes()).hexdigest()
        if portfolio_sha != EXPECTED_PORTFOLIO_CONTRACT_SHA256:
            return False, "Frozen portfolio contract file hash mismatch", {}

        # 3. Check Recipe Registry File SHA256 and Field Values
        recipe_path = repo_path / "artifacts/data_llm/modeling_r5_1_targeted_contract_correction/R5_1_RECIPE_REGISTRY.json"
        if not recipe_path.exists():
            return False, f"Missing recipe registry file: {recipe_path}", {}
        with open(recipe_path, "rb") as f:
            recipe_sha = hashlib.sha256(f.read()).hexdigest()
        if recipe_sha != EXPECTED_RECIPE_REGISTRY_SHA256:
            return False, f"Recipe registry sha {recipe_sha} != expected {EXPECTED_RECIPE_REGISTRY_SHA256}", {}

        with open(recipe_path, "r", encoding="utf-8") as f:
            recipe_json = json.load(f)
        if FROZEN_RECIPE_ID not in recipe_json.get("recipes", {}):
            return False, f"Recipe {FROZEN_RECIPE_ID} not found in verified recipe registry", {}
        recipe_rec = recipe_json["recipes"][FROZEN_RECIPE_ID]
        if not recipe_rec.get("is_executable", False):
            return False, f"Recipe {FROZEN_RECIPE_ID} is marked not executable", {}

        # 4. Explicitly Import and Verify Every Required Modeling Module (Fail-Closed)
        import importlib
        checked_modules: dict[str, Any] = {}

        for mod_name, expected_sha in EXPECTED_MODULE_SHA256.items():
            try:
                mod = importlib.import_module(mod_name)
            except Exception as exc:
                return False, f"Failed to import required module {mod_name}: {exc}", {}

            mod_file = getattr(mod, "__file__", None)
            if not mod_file:
                return False, f"Required module {mod_name} has no __file__ attribute", {}

            mod_file_resolved = Path(mod_file).resolve()
            try:
                is_beneath = mod_file_resolved.is_relative_to(repo_resolved)
            except AttributeError:
                is_beneath = str(mod_file_resolved).startswith(str(repo_resolved))
            if not is_beneath:
                return False, f"Loaded module {mod_name} located at {mod_file_resolved} is outside pinned repo {repo_resolved}", {}

            with open(mod_file_resolved, "rb") as f:
                actual_sha = hashlib.sha256(f.read()).hexdigest()
            if actual_sha != expected_sha:
                return False, f"Loaded module {mod_name} sha {actual_sha} != expected {expected_sha}", {}

            checked_modules[mod_name] = mod

        return True, "Modeling runtime source identity and loaded modules verified", checked_modules

    def verify_table_profile_provenance(
        self,
        train_table: pa.Table,
        val_table: pa.Table | None,
        profile: DatasetProcessingProfile,
    ) -> tuple[bool, str, dict[str, str]]:
        """Proves exact synthetic table to profile provenance.

        Enforces synthetic-only contract:
        - Exact canonical full-table SHA256 of train_table must equal profile.dataset_digest.
        - Recomputing profile from train_table with identical parameters must yield bit-for-bit profile.digest equality.
        - Returns train and val exact table digests for audit.
        """
        train_fingerprint = RuntimeSentinelGuard._compute_table_fingerprint(train_table)
        val_fingerprint = RuntimeSentinelGuard._compute_table_fingerprint(val_table) if val_table is not None else "None"
        digests = {
            "train_table_sha256": train_fingerprint,
            "val_table_sha256": val_fingerprint,
        }

        # 1. Exact canonical full-table SHA256 equality against profile.dataset_digest
        if profile.dataset_digest != train_fingerprint:
            return (
                False,
                f"Synthetic contract violation: profile.dataset_digest ({profile.dataset_digest}) "
                f"!= computed table fingerprint ({train_fingerprint})",
                digests,
            )

        # 2. Row count match
        if train_table.num_rows != profile.n_rows:
            return False, f"Table row count ({train_table.num_rows}) != profile.n_rows ({profile.n_rows})", digests

        # 3. Exact column name set match (accounting for feature columns + optional target)
        table_cols = set(train_table.column_names)
        prof_feature_cols = {c.column_name for c in profile.columns}
        target_name = profile.target.target_column if (profile.target and profile.target.target_column) else None
        expected_cols = prof_feature_cols | ({target_name} if target_name else set())
        if table_cols != expected_cols:
            return False, f"Table columns {table_cols} != profile columns {expected_cols}", digests

        # 4. Column type matching
        for c in profile.columns:
            fld = train_table.schema.field(c.column_name)
            expected_inferred = str(c.inferred_type.value if hasattr(c.inferred_type, "value") else c.inferred_type)
            if pa.types.is_floating(fld.type) or pa.types.is_integer(fld.type):
                if "NUMERIC" not in expected_inferred:
                    return False, f"Column {c.column_name} type {fld.type} incompatible with profile {expected_inferred}", digests
            elif pa.types.is_string(fld.type):
                if "CATEGORICAL" not in expected_inferred and "TEXT" not in expected_inferred:
                    return False, f"Column {c.column_name} type {fld.type} incompatible with profile {expected_inferred}", digests

        # 5. Validation table match if present
        if val_table is not None:
            if val_table.column_names != train_table.column_names:
                return False, "Validation table column names do not match train table", digests
            for name in train_table.column_names:
                if train_table.schema.field(name).type != val_table.schema.field(name).type:
                    return False, f"Type mismatch for column {name} between train and val tables", digests

        # 6. Recompute profile directly from train_table and verify bit-for-bit full profile.digest equality
        task_type_arg = profile.target.task_type if profile.target else None
        recomputed_profile = build_dataset_processing_profile(
            data=train_table,
            target_column=target_name,
            task_type=task_type_arg,
            dataset_digest=train_fingerprint,
            split_digest=profile.split_digest,
            metadata=dict(profile.metadata),
        )

        if recomputed_profile.digest != profile.digest:
            return (
                False,
                f"Full profile digest mismatch: recomputed {recomputed_profile.digest} != provided {profile.digest}",
                digests,
            )

        return True, "Provenance verified", digests

    def execute_bridge_candidate(
        self,
        *,
        plan: Mapping[str, Any],
        profile: DatasetProcessingProfile,
        candidate_id: str,
        train_table: pa.Table,
        val_table: pa.Table | None = None,
        learner_backend_mock: Any = None,
    ) -> BridgeExecutionResult:
        """Executes guarded preprocessing, binds ModelingProgram, and records to non-executing boundary.

        FAIL-CLOSED CONTRACT:
        - No user-provided callable or execution method allowed; passing any callable rejects immediately.
        - Genuine learner fit is strictly not admitted.
        - If candidate_id is not FROZEN_CANDIDATE_ID, rejects.
        - If runtime identity or loaded module check fails, rejects.
        - If table/profile provenance (full table SHA256 & profile digest) fails, rejects.
        - If sentinel guard detects invalid tokens, rejects.
        - Exposes ONLY guarded feature views and program to internal boundary record (no raw Arrow tables).
        """
        # Run host sandbox preflight report
        preflight_report = HostSandboxPreflight.probe_host_controls()

        # 1. Enforce fail-closed: Reject any non-None learner_backend_mock parameter (record-only boundary)
        if learner_backend_mock is not None:
            return BridgeExecutionResult(
                is_valid=False,
                status=BridgeStatus.REJECTED_MOCK_PARAMETER_NOT_NONE,
                candidate_id=candidate_id,
                sandbox_preflight=preflight_report,
                error_message=(
                    f"learner_backend_mock must be strictly None; user-provided mock or callable objects "
                    f"are forbidden ({type(learner_backend_mock).__name__} received)."
                ),
            )

        # 2. Enforce frozen candidate qualification
        if candidate_id != FROZEN_CANDIDATE_ID:
            return BridgeExecutionResult(
                is_valid=False,
                status=BridgeStatus.REJECTED_UNAUTHORIZED_CANDIDATE,
                candidate_id=candidate_id,
                sandbox_preflight=preflight_report,
                error_message=f"Candidate {candidate_id!r} is not authorized. Only {FROZEN_CANDIDATE_ID!r} is permitted.",
            )

        # 3. Verify Modeling runtime source identity and loaded modules (Fail-Closed)
        valid_source, src_msg, checked_mods = self.verify_modeling_runtime_source_identity()
        if not valid_source:
            return BridgeExecutionResult(
                is_valid=False,
                status=BridgeStatus.REJECTED_UNSAFE_SOURCE_IDENTITY,
                candidate_id=candidate_id,
                sandbox_preflight=preflight_report,
                error_message=f"Modeling runtime source identity verification failed: {src_msg}",
            )

        # 4. Verify table and profile provenance with full table SHA256 and full profile digest
        valid_prov, prov_msg, table_digests = self.verify_table_profile_provenance(train_table, val_table, profile)
        if not valid_prov:
            return BridgeExecutionResult(
                is_valid=False,
                status=BridgeStatus.REJECTED_PROVENANCE_MISMATCH,
                candidate_id=candidate_id,
                sandbox_preflight=preflight_report,
                error_message=f"Table to profile provenance mismatch: {prov_msg}",
                details={"table_digests": table_digests},
            )

        # 5. Execute guarded candidate preprocessing via HardenedScienceConsumerHarness
        # Note: PreprocessingExecutor and RuntimeSentinelGuard operate strictly on feature columns.
        feature_col_names = [c.column_name for c in profile.columns]
        train_feat_table = train_table.select(feature_col_names) if set(train_table.column_names) != set(feature_col_names) else train_table
        val_feat_table = (val_table.select(feature_col_names) if set(val_table.column_names) != set(feature_col_names) else val_table) if val_table is not None else None

        guarded_res: GuardedExecutionResult = self._harness.execute_guarded_candidate(
            plan=plan,
            profile=profile,
            candidate_id=candidate_id,
            train_table=train_feat_table,
            val_table=val_feat_table,
        )

        if not guarded_res.is_valid:
            return BridgeExecutionResult(
                is_valid=False,
                status=BridgeStatus.REJECTED_GUARD_FAILURE,
                candidate_id=candidate_id,
                sandbox_preflight=preflight_report,
                error_message=f"Guarded preprocessing rejected execution: {guarded_res.error_message}",
                details={"guard_rejection_code": guarded_res.rejection_code, "table_digests": table_digests},
            )

        train_feature_view = guarded_res.train_transformed
        val_feature_view = guarded_res.val_transformed

        # 6. Extract candidate specification from validated plan and bind to typed ModelingProgram
        plan_res = self._harness.validate_and_compile_plan(plan, profile)
        target_cand = None
        for c in plan_res.candidate_results:
            if c.model_candidate_id == candidate_id or c.joint_candidate_id == candidate_id:
                target_cand = c
                break

        if target_cand is None or target_cand.program is None:
            return BridgeExecutionResult(
                is_valid=False,
                status=BridgeStatus.REJECTED_GUARD_FAILURE,
                candidate_id=candidate_id,
                sandbox_preflight=preflight_report,
                error_message="Failed to retrieve compiled candidate program from validated plan.",
                details={"table_digests": table_digests},
            )

        preprocessing_program_digest = target_cand.program.digest

        # Use verified classes directly derived from checked modules
        contracts_mod = checked_mods["backend.automl.v6.contracts"]
        modeling_programs_mod = checked_mods["backend.automl.v6.modeling_programs"]
        modeling_compiler_mod = checked_mods["backend.automl.v6.modeling_compiler"]

        MetricDirection = getattr(contracts_mod, "MetricDirection")
        MetricSpec = getattr(contracts_mod, "MetricSpec")
        TaskSpec = getattr(contracts_mod, "TaskSpec")
        TaskType = getattr(contracts_mod, "TaskType")
        ModelingProgram = getattr(modeling_programs_mod, "ModelingProgram")
        ModelingCompatibilityCompiler = getattr(modeling_compiler_mod, "ModelingCompatibilityCompiler")

        # Load candidate hyperparameters directly from verified frozen binding
        manifest_path = self._config.modeling_repo_path / "artifacts/data_llm/modeling_r5_1_targeted_contract_correction/R5_1_CANDIDATE_PORTFOLIO_BINDING.json"
        with open(manifest_path, "r", encoding="utf-8") as f:
            manifest_data = json.load(f)
        cand_meta = manifest_data["candidates"][candidate_id]
        hyperparameters = dict(cand_meta["hyperparameters"])

        program = ModelingProgram(
            program_id=f"prog_{candidate_id}_{preprocessing_program_digest[:8]}",
            learner_id="ridge_regression",
            preprocessing_program_digest=preprocessing_program_digest,
            hyperparameters=hyperparameters,
            seed=42,
            task_type=TaskType.REGRESSION,
            metric_contract="rmse",
        )

        # 7. Static Compatibility Compilation Gate
        target_col_name = profile.target.target_column if (profile.target and profile.target.target_column) else "target"
        metric_spec = MetricSpec(
            metric_id="rmse",
            direction=MetricDirection.MINIMIZE,
            objective_id="root_mean_squared_error",
            reporting_name="RMSE",
        )
        task_spec = TaskSpec(
            task_id="task_synthetic_regression",
            task_type=TaskType.REGRESSION,
            target_column=target_col_name,
            metric=metric_spec,
        )

        compiler = ModelingCompatibilityCompiler()
        compilation = compiler.compile_and_validate(
            program=program,
            feature_view=train_feature_view,
            task_spec=task_spec,
            expected_preprocessing_digest=preprocessing_program_digest,
        )

        if not compilation.admitted:
            return BridgeExecutionResult(
                is_valid=False,
                status=BridgeStatus.REJECTED_COMPILER_FAILURE,
                candidate_id=candidate_id,
                program=program,
                compilation_result=compilation,
                train_feature_view=train_feature_view,
                val_feature_view=val_feature_view,
                sandbox_preflight=preflight_report,
                error_message=f"ModelingProgram rejected by compatibility compiler: {compilation.rejection_reasons}",
                details={"table_digests": table_digests},
            )

        # 8. Check probe limit ceiling (no genuine fit claims)
        if self._probe_counter >= self._config.max_probes:
            return BridgeExecutionResult(
                is_valid=False,
                status=BridgeStatus.REJECTED_BUDGET_EXCEEDED,
                candidate_id=candidate_id,
                program=program,
                compilation_result=compilation,
                train_feature_view=train_feature_view,
                val_feature_view=val_feature_view,
                sandbox_preflight=preflight_report,
                error_message=f"Probe count limit exceeded: current {self._probe_counter} >= max {self._config.max_probes}",
                details={"table_digests": table_digests},
            )

        self._probe_counter += 1
        record = NonExecutingLearnerBoundaryRecord(
            probe_index=self._probe_counter,
            program_id=program.program_id,
            learner_id=program.learner_id,
            task_type=program.task_type.value,
            hyperparameters=program.hyperparameters,
            train_view_id=id(train_feature_view),
            train_row_count=train_feature_view.row_count,
            train_feature_count=train_feature_view.feature_count,
            train_is_sparse=train_feature_view.is_sparse,
            val_view_id=id(val_feature_view) if val_feature_view else None,
            val_row_count=val_feature_view.row_count if val_feature_view else None,
            val_feature_count=val_feature_view.feature_count if val_feature_view else None,
            val_is_sparse=val_feature_view.is_sparse if val_feature_view else None,
            raw_tables_exposed=False,
            genuine_fit_invoked=False,
        )

        return BridgeExecutionResult(
            is_valid=True,
            status=BridgeStatus.PROBE_SUCCESS,
            candidate_id=candidate_id,
            program=program,
            compilation_result=compilation,
            train_feature_view=train_feature_view,
            val_feature_view=val_feature_view,
            boundary_record=record,
            sandbox_preflight=preflight_report,
            details={"table_digests": table_digests, "profile_digest": profile.digest},
        )
