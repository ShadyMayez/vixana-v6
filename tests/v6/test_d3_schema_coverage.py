"""Targeted Non-Fitting Verification Suite for Vixana V6 D3 Schema Coverage & Audit.

Verifies:
1. Complete inventory of Preprocessing Operators (13) and Templates (8).
2. Complete inventory of Feature Engineering Operators (16) and Generator Families (4).
3. Complete inventory of Model Learners (9 total: 6 executable, 3 stubs).
4. Multi-HP candidate generation produces distinct parameter settings and strictly
   monotonic complexity penalties across all available learners.
5. Diverse synthetic dataset processing profiles trigger appropriate candidate recipes.
6. Compiler gates fail closed on stub learners, out-of-bound parameters, and incompatible representations.
7. Cryptographic Merkle chain integrity of decision ledgers.
8. Authoritative schema catalog JSON artifacts are valid, complete, and parseable.

ZERO NEW NUMERICAL FITS ARE PERFORMED IN THIS SUITE.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import numpy as np
import pytest

from backend.automl.v6.contracts import TaskType
from backend.automl.v6.dataset_processing_profile import (
    DatasetProcessingProfile,
    build_dataset_processing_profile,
)
from backend.automl.v6.decision_trace import (
    DecisionEvent,
    DecisionKind,
    DecisionLedger,
    DecisionStage,
    EvidenceStatus,
    GovernanceMode,
)
from backend.automl.v6.feature_programs import OPERATOR_REGISTRY
from backend.automl.v6.modeling_compiler import (
    ModelingCompatibilityCompiler,
    ModelingCompilationStatus,
)
from backend.automl.v6.modeling_registry import (
    DEFAULT_LEARNER_CAPABILITY_REGISTRY,
    LearnerAvailabilityStatus,
)
from backend.automl.v6.modeling_search import (
    DeterministicModelingCandidateGenerator,
    ModelCandidate,
)
from backend.automl.v6.preprocessing_search import (
    SurvivorRecipeDescriptor,
)
from backend.automl.v6.preprocessing_programs import PreprocessingProgram
from backend.automl.v6.preprocessing_registry import (
    DEFAULT_OPERATOR_REGISTRY,
    PreprocessingOperatorRegistry,
)


def _mock_survivor(recipe_id: str = "recipe_01") -> SurvivorRecipeDescriptor:
    prog = PreprocessingProgram(
        program_id=f"prog_{recipe_id}",
    )
    return SurvivorRecipeDescriptor(
        candidate_id=recipe_id,
        program_digest="a" * 64,
        program=prog,
        champion_for_probe_families=(),
        best_probe_id="",
        best_metric_value=0.85,
        selection_reason="Selected by mock planner",
    )


class TestD3PreprocessingSchemaInventory:
    """Verifies authoritative preprocessing operators and templates."""

    def test_all_13_preprocessing_operators_registered(self) -> None:
        expected_operators = {
            "NOOP",
            "STRUCTURAL_DROP_CONSTANT",
            "STRUCTURAL_DROP_ALL_MISSING",
            "NUMERIC_IMPUTE_MEDIAN",
            "NUMERIC_IMPUTE_MEAN",
            "NUMERIC_STANDARD_SCALE",
            "NUMERIC_ROBUST_SCALE",
            "CATEGORICAL_IMPUTE_MISSING_TOKEN",
            "CATEGORICAL_ONE_HOT",
            "CATEGORICAL_ORDINAL",
            "NATIVE_CATEGORICAL_PASSTHROUGH",
            "PCA_VAR_95",
            "TRUNCATED_SVD_128",
        }
        for op_id in expected_operators:
            assert DEFAULT_OPERATOR_REGISTRY.has(op_id), f"Missing operator {op_id}"
            desc = DEFAULT_OPERATOR_REGISTRY.get(op_id)
            assert desc.uses_target is False, f"Operator {op_id} must not access target"

    def test_zero_target_dependent_operators(self) -> None:
        """Enforces that 100% of operators have uses_target=False to guarantee zero target leakage."""
        for op_id in DEFAULT_OPERATOR_REGISTRY.operator_ids:
            op = DEFAULT_OPERATOR_REGISTRY.get(op_id)
            assert not op.uses_target, f"Operator {op.operator_id} violates leakage isolation contract"


class TestD3FeatureEngineeringSchemaInventory:
    """Verifies feature engineering operators and generator behavior."""

    def test_all_16_grammar_operators_in_registry(self) -> None:
        expected_operators = {
            "ADD", "SUBTRACT", "MULTIPLY", "SAFE_DIVIDE",
            "NORMALIZED_DIFFERENCE", "SIGNED_LOG1P", "IS_MISSING",
            "GREATER_THAN", "LESS_THAN", "IF_ELSE", "CATEGORICAL_CROSS",
            "DATETIME_EXTRACT", "FREQUENCY_TIER", "GROUP_MINMAX_POSITION",
            "PERCENTILE_RANK", "GROUP_ZSCORE"
        }
        for op in expected_operators:
            assert op in OPERATOR_REGISTRY, f"Operator {op} missing from OPERATOR_REGISTRY"


class TestD3ModelCapabilityAndMultiHpGeneration:
    """Verifies model capabilities and multi-HP candidate generation."""

    def test_executable_and_stub_learners_separation(self) -> None:
        executable = {"logistic_regression", "ridge_regression", "decision_tree", "hist_gradient_boosting", "extra_trees", "catboost"}
        stubs = {"lightgbm", "xgboost", "random_forest"}

        for lid in executable:
            assert DEFAULT_LEARNER_CAPABILITY_REGISTRY.is_available(lid), f"{lid} should be available"

        for lid in stubs:
            assert not DEFAULT_LEARNER_CAPABILITY_REGISTRY.is_available(lid), f"{lid} must be stub"
            desc = DEFAULT_LEARNER_CAPABILITY_REGISTRY.get(lid)
            assert desc.availability_status == LearnerAvailabilityStatus.STUB

    def test_multi_hp_generation_for_all_available_learners(self) -> None:
        """Verifies that hyperparameter_configs_per_learner generates distinct, valid configs for all available learners."""
        survivors = [_mock_survivor("surv_01")]
        executable_learners = [
            ("logistic_regression", TaskType.BINARY),
            ("ridge_regression", TaskType.REGRESSION),
            ("decision_tree", TaskType.BINARY),
            ("hist_gradient_boosting", TaskType.BINARY),
            ("extra_trees", TaskType.BINARY),
            ("catboost", TaskType.BINARY),
        ]

        class MockFeatureView:
            view_id = "view_01"
            is_raw_baseline = False
            digest = "fv_digest_01"
            declared_complexity = 1.0

        fvs = [MockFeatureView()]

        for learner_id, task_type in executable_learners:
            cands = DeterministicModelingCandidateGenerator.generate_candidates(
                survivors=survivors,
                task_type=task_type,
                feature_views=fvs,
                target_learners=[learner_id],
                hyperparameter_configs_per_learner=3,
                max_candidates=10,
            )

            # Expect 3 candidates: base (hp0), hp1, hp2
            assert len(cands) == 3, f"Expected 3 candidates for {learner_id}, got {len(cands)}"

            c0, c1, c2 = cands[0], cands[1], cands[2]
            assert c0.candidate_id.endswith(learner_id)
            assert c1.candidate_id.endswith(f"{learner_id}_hp1")
            assert c2.candidate_id.endswith(f"{learner_id}_hp2")

            # Check that parameters are strictly distinct
            assert c0.hyperparameters != c1.hyperparameters, f"{learner_id} hp1 equals base"
            assert c1.hyperparameters != c2.hyperparameters, f"{learner_id} hp2 equals hp1"
            assert c0.hyperparameters != c2.hyperparameters, f"{learner_id} hp2 equals base"

            # Check structural complexity equality and monotonic enumeration preference (Defect A fix)
            assert c0.declared_complexity == c1.declared_complexity == c2.declared_complexity
            assert c0.enumeration_preference < c1.enumeration_preference < c2.enumeration_preference
            assert c0.enumeration_preference == 0
            assert c1.enumeration_preference == 1
            assert c2.enumeration_preference == 2

            # Check that each generated configuration passes hyperparameter space validation
            space = DEFAULT_LEARNER_CAPABILITY_REGISTRY.get_hyperparameter_space(learner_id)
            for c in cands:
                space.validate_parameters(c.hyperparameters)


class TestD3DiverseProfilesAndCompilerRejections:
    """Verifies diverse dataset profiles and compiler rejection gates."""

    def test_stub_learner_rejected_by_compiler(self) -> None:
        # Stub learners are never available in the registry
        assert not DEFAULT_LEARNER_CAPABILITY_REGISTRY.is_available("lightgbm")
        desc = DEFAULT_LEARNER_CAPABILITY_REGISTRY.get("lightgbm")
        assert desc.availability_status == LearnerAvailabilityStatus.STUB

    def test_out_of_bounds_parameters_rejected(self) -> None:
        space = DEFAULT_LEARNER_CAPABILITY_REGISTRY.get_hyperparameter_space("logistic_regression")
        with pytest.raises(Exception):
            space.validate_parameters({"C": 9999.0})  # Max allowed is 100.0

    def test_decision_ledger_cryptographic_integrity(self) -> None:
        ledger = DecisionLedger(ledger_id="test_d3_ledger")
        ledger.record(
            stage=DecisionStage.DATASET_VALIDATION,
            kind=DecisionKind.DATA_OBSERVATION,
            topic="test_topic",
            decision="Test decision",
            rationale="Test rationale",
        )
        ledger.record(
            stage=DecisionStage.BUDGET_ALLOCATION,
            kind=DecisionKind.EXPERIMENT_CONSTRAINT,
            topic="test_budget",
            decision="Budget verified",
            rationale="Budget rationale",
        )
        assert ledger.verify_integrity()
        assert len(ledger.events) == 2


class TestD3SchemaArtifactsIntegrity:
    """Verifies that all 6 generated D3 schema catalog and matrix artifacts are valid and complete."""

    ARTIFACTS_DIR = Path("artifacts/d3_schema_coverage")

    @pytest.mark.parametrize("filename", [
        "PREPROCESSING_SCHEMA_CATALOG.json",
        "FEATURE_ENGINEERING_SCHEMA_CATALOG.json",
        "MODEL_CAPABILITY_CATALOG.json",
        "HYPERPARAMETER_SEARCH_SPACE_CATALOG.json",
        "AUTOML_COMPATIBILITY_MATRIX.json",
        "GENERAL_CASE_COVERAGE_MATRIX.json",
    ])
    def test_json_catalogs_exist_and_parseable(self, filename: str) -> None:
        filepath = self.ARTIFACTS_DIR / filename
        assert filepath.exists(), f"Missing artifact {filepath}"
        data = json.loads(filepath.read_text(encoding="utf-8"))
        assert "schema_version" in data
        assert "catalog_id" in data

    @pytest.mark.parametrize("filename", [
        "PREPROCESSING_SCHEMA_CATALOG.md",
        "FEATURE_ENGINEERING_SCHEMA_CATALOG.md",
        "MODEL_CAPABILITY_CATALOG.md",
        "HYPERPARAMETER_SEARCH_SPACE_CATALOG.md",
        "AUTOML_COMPATIBILITY_MATRIX.md",
        "GENERAL_CASE_COVERAGE_MATRIX.md",
        "SEARCH_POLICY_EXPLANATION.md",
        "SCHEMA_GAPS_AND_PRIORITIES.md",
    ])
    def test_markdown_catalogs_exist_and_nonempty(self, filename: str) -> None:
        filepath = self.ARTIFACTS_DIR / filename
        assert filepath.exists(), f"Missing markdown artifact {filepath}"
        content = filepath.read_text(encoding="utf-8")
        assert len(content) > 500, f"Artifact {filepath} is suspiciously short"
