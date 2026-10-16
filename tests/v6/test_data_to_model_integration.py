"""Tests for Data Processing -> Modeling -> Training Integration.

STEP_ID: VIXANA_V6_D1_DATA_TO_MODEL_EMPIRICAL_INTEGRATION1
"""

from __future__ import annotations

import copy
import pytest

from backend.automl.v6.contracts import (
    FeatureValueType,
    MetricDirection,
    TaskType,
)
from backend.automl.v6.data_transformation_pipeline import (
    DataTransformationPipeline,
    FeatureViewSpec,
    FittedDataTransformationPipeline,
    TransformationPipelineError,
)
from backend.automl.v6.dataset_processing_profile import build_dataset_processing_profile
from backend.automl.v6.feature_programs import (
    ColumnBinding,
    FeatureAdmissionAuthority,
    FeatureProgram,
    FeatureSchema,
    ProgramNode,
)
from backend.automl.v6.gate4_policies import FeatureGrammarPolicy
from backend.automl.v6.gate4_types import Origin
from backend.automl.v6.modeling_search import (
    DeterministicModelingCandidateGenerator,
    ModelCandidate,
    SurvivorRecipeDescriptor,
)
from backend.automl.v6.preprocessing_planner import PreprocessingCandidatePlanner
from backend.automl.v6.trial_authority import (
    AUTHORIZED_FIXTURE_ID,
    AUTHORIZED_SCOPE,
    AUTHORIZED_STEP_ID,
    MAX_EXPERIMENT_FITS,
    ScopeViolationError,
    SyntheticTrialAuthority,
)
from backend.automl.v6.trusted_fixtures import GLOBAL_TRUSTED_FIXTURE_REGISTRY


@pytest.fixture
def sample_feature_views():
    bindings = (
        ColumnBinding("num_1", FeatureValueType.NUMERIC),
        ColumnBinding("num_2", FeatureValueType.NUMERIC),
        ColumnBinding("cat_1", FeatureValueType.CATEGORICAL),
    )
    schema = FeatureSchema(
        schema_id="sch_test_v1",
        columns=bindings,
        dataset_digest="a" * 64,
        protected_columns=(),
    )
    node = ProgramNode(
        node_id="add_node_1",
        operator_id="ADD",
        input_refs=("column:num_1", "column:num_2"),
        output_type=FeatureValueType.NUMERIC,
    )
    prog = FeatureProgram(
        program_id="feat_prog_add",
        grammar_version="vixana.feature-program/1.0",
        input_columns=("num_1", "num_2"),
        nodes=(node,),
        output_node_id="add_node_1",
        origin=Origin.DETERMINISTIC,
    )
    policy = FeatureGrammarPolicy()
    auth = FeatureAdmissionAuthority(policy)
    decision = auth.admit(prog, schema)
    artifact = auth.compile(prog, schema, decision)

    raw_spec = FeatureViewSpec(
        view_id="raw_baseline",
        is_raw_baseline=True,
        declared_complexity=0.0,
    )
    eng_spec = FeatureViewSpec(
        view_id="engineered_add",
        is_raw_baseline=False,
        feature_program=prog,
        feature_schema=schema,
        compiled_artifact=artifact,
        declared_complexity=1.0,
    )
    return raw_spec, eng_spec


def test_feature_view_specs_and_digests(sample_feature_views):
    raw_spec, eng_spec = sample_feature_views
    assert raw_spec.is_raw_baseline is True
    assert eng_spec.is_raw_baseline is False
    assert len(raw_spec.digest) == 64
    assert len(eng_spec.digest) == 64
    assert raw_spec.digest != eng_spec.digest


def test_data_transformation_pipeline_execution(sample_feature_views):
    raw_spec, eng_spec = sample_feature_views
    fix = GLOBAL_TRUSTED_FIXTURE_REGISTRY.get("VIXANA_TRUSTED_FIXTURE_BINARY_V1")
    dev_ids = set(fix.outer_split_manifest["development"])
    dev_indices = [i for i, r in enumerate(fix.row_ids) if r in dev_ids]
    dev_data = {
        col: [vals[i] for i in dev_indices]
        for col, vals in fix.dataset_records.items()
        if col != fix.target_column
    }

    profile = build_dataset_processing_profile(
        dev_data, dataset_digest=fix.content_commitment, split_digest=fix.split_digest
    )
    planner = PreprocessingCandidatePlanner()
    census = planner.plan(profile)
    p_minimal = census.admitted_candidates[0].program
    p_scaled = census.admitted_candidates[1].program

    # 1. Raw + Minimal Pipeline
    dtp_raw = DataTransformationPipeline(
        pipeline_id="dtp_raw_min",
        feature_view_spec=raw_spec,
        preprocessing_program=p_minimal,
        declared_complexity=1.0,
    )
    # Split dev into fold train (20 rows) and fold val (10 rows)
    train_data = {k: v[:20] for k, v in dev_data.items()}
    val_data = {k: v[20:] for k, v in dev_data.items()}

    fitted_raw = dtp_raw.fit(train_data, seed=42, training_partition_digest="part_train")
    tr_view_raw = fitted_raw.transform(train_data)
    val_view_raw = fitted_raw.transform(val_data)
    assert tr_view_raw.row_count == 20
    assert val_view_raw.row_count == 10
    assert "eng_feat_prog_add" not in tr_view_raw.feature_names

    # 2. Engineered + Scaled Pipeline
    dtp_eng = DataTransformationPipeline(
        pipeline_id="dtp_eng_scaled",
        feature_view_spec=eng_spec,
        preprocessing_program=p_scaled,
        declared_complexity=3.0,
    )
    fitted_eng = dtp_eng.fit(train_data, seed=42, training_partition_digest="part_train")
    tr_view_eng = fitted_eng.transform(train_data)
    val_view_eng = fitted_eng.transform(val_data)
    assert tr_view_eng.row_count == 20
    assert val_view_eng.row_count == 10
    assert "eng_feat_prog_add" in tr_view_eng.feature_names

    # Verify fold training data-dependence: validation transformed without refitting
    val_mat = val_view_eng.to_dense_matrix()
    assert val_mat.shape == (10, len(tr_view_eng.feature_names))


def test_factorial_candidate_generation(sample_feature_views):
    raw_spec, eng_spec = sample_feature_views
    survivors = (
        SurvivorRecipeDescriptor(
            candidate_id="cand_01",
            program_digest="1" * 64,
            program=None,  # type: ignore
            champion_for_probe_families=("linear",),
            best_probe_id="p1",
            best_metric_value=None,
            selection_reason="min",
            empirical_evaluation_status="PLANNED",
        ),
        SurvivorRecipeDescriptor(
            candidate_id="cand_02",
            program_digest="2" * 64,
            program=None,  # type: ignore
            champion_for_probe_families=("linear",),
            best_probe_id="p2",
            best_metric_value=None,
            selection_reason="scale",
            empirical_evaluation_status="PLANNED",
        ),
    )

    all_candidates = DeterministicModelingCandidateGenerator.generate_candidates(
        survivors=survivors,
        task_type=TaskType.BINARY,
        feature_views=(raw_spec, eng_spec),
    )

    # Filter to logistic_regression learner for targeted factorial grid
    lr_candidates = [c for c in all_candidates if c.learner_id == "logistic_regression"]

    # 2 feature views * 2 recipes * 1 learner = 4 candidates
    assert len(lr_candidates) == 4
    cand_ids = [c.candidate_id for c in lr_candidates]
    assert "cand_raw_baseline_cand_01_logistic_regression" in cand_ids
    assert "cand_raw_baseline_cand_02_logistic_regression" in cand_ids
    assert "cand_engineered_add_cand_01_logistic_regression" in cand_ids
    assert "cand_engineered_add_cand_02_logistic_regression" in cand_ids

    # Candidate digests must all be pairwise distinct
    digests = [c.candidate_digest for c in lr_candidates]
    assert len(set(digests)) == 4

    # Complexity ranking: raw minimal (2.0) < raw scaled (3.0) == eng minimal (3.0) < eng scaled (4.0)
    complexities = {c.candidate_id: c.declared_complexity for c in lr_candidates}
    assert complexities["cand_raw_baseline_cand_01_logistic_regression"] == 2.0
    assert complexities["cand_raw_baseline_cand_02_logistic_regression"] == 3.0
    assert complexities["cand_engineered_add_cand_01_logistic_regression"] == 3.0
    assert complexities["cand_engineered_add_cand_02_logistic_regression"] == 4.0


def test_trial_authority_token_feature_program_digest_binding():
    authority = SyntheticTrialAuthority()
    tok = authority.issue_token(
        trial_id="trial_eng_f0",
        fixture_id=AUTHORIZED_FIXTURE_ID,
        content_commitment="comm_valid",
        split_digest="split_valid",
        candidate_digest="cand_eng",
        authorized_learner_id="logistic_regression",
        fold_idx=0,
        worker_request_digest="req_digest_eng_f0",
        feature_program_digest="feat_prog_digest_12345",
    )
    assert tok.feature_program_digest == "feat_prog_digest_12345"

    # Mismatched feature_program_digest fails closed
    with pytest.raises(ScopeViolationError, match="feature_program_digest mismatch"):
        authority.validate_and_consume(
            tok,
            trial_id="trial_eng_f0",
            fixture_id=AUTHORIZED_FIXTURE_ID,
            content_commitment="comm_valid",
            split_digest="split_valid",
            candidate_digest="cand_eng",
            learner_id="logistic_regression",
            environment_digest="DEFAULT_ENV",
            fold_idx=0,
            worker_request_digest="req_digest_eng_f0",
            feature_program_digest="forged_feature_digest",
        )

    # Valid match succeeds
    authority.validate_and_consume(
        tok,
        trial_id="trial_eng_f0",
        fixture_id=AUTHORIZED_FIXTURE_ID,
        content_commitment="comm_valid",
        split_digest="split_valid",
        candidate_digest="cand_eng",
        learner_id="logistic_regression",
        environment_digest="DEFAULT_ENV",
        fold_idx=0,
        worker_request_digest="req_digest_eng_f0",
        feature_program_digest="feat_prog_digest_12345",
    )


def test_feature_view_substitution_and_integrity_violations_rejected(sample_feature_views):
    from backend.automl.v6.deterministic_coordinator import DeterministicAutoMLCoordinator, DeterministicCoordinatorConfig
    from backend.automl.v6.scientific_integrity import ScientificIntegrityError
    raw_spec, eng_spec = sample_feature_views

    coord = DeterministicAutoMLCoordinator(
        config=DeterministicCoordinatorConfig(
            trial_execution_tokens={},
            feature_views=(raw_spec, eng_spec),
            feature_view_map={
                "": raw_spec,
                raw_spec.digest: raw_spec,
                eng_spec.digest: eng_spec,
            },
        )
    )

    # 1. Candidate claims engineered feature digest that cannot be resolved
    cand_unresolved = ModelCandidate(
        candidate_id="cand_unresolved",
        learner_id="logistic_regression",
        task_type=TaskType.BINARY,
        hyperparameters={},
        preprocessing_recipe_digest="p" * 64,
        seed=42,
        search_origin="grid",
        search_round=0,
        declared_complexity=3.0,
        feature_program_digest="unknown_program_digest_64" + "0" * 38,
    )

    from backend.automl.v6.preprocessing_search import DevelopmentOOFFold
    fold = DevelopmentOOFFold(
        fold_idx=0,
        fold_id="fold_0",
        fold_train_row_ids=("r1", "r2"),
        fold_val_row_ids=("r3",),
        fold_digest="fold_0_digest",
    )
    surv = SurvivorRecipeDescriptor(
        candidate_id="rec_01",
        program_digest="p" * 64,
        program=sample_feature_views[1].compiled_artifact,  # dummy
        champion_for_probe_families=(),
        best_probe_id="p1",
        best_metric_value=None,
        selection_reason="",
        empirical_evaluation_status="PLANNED",
    )

    dev_data = {"num_1": [1.0, 2.0, 3.0], "num_2": [4.0, 5.0, 6.0], "cat_1": ["a", "b", "a"]}
    dev_targets = [0, 1, 0]
    dev_row_ids = ("r1", "r2", "r3")

    with pytest.raises(ScientificIntegrityError, match="Feature view resolution failed"):
        coord._execute_candidate_via_worker_bridge(
            cand=cand_unresolved,
            survivor=surv,
            dev_data=dev_data,
            dev_row_ids=dev_row_ids,
            dev_targets=dev_targets,
            inner_folds=(fold,),
            task_type=TaskType.BINARY,
            metric_name="balanced_accuracy",
            metric_direction=MetricDirection.MAXIMIZE,
            class_labels=("0", "1"),
            source_hash="s" * 64,
            split_digest="split" * 12,
            environment_digest="DEFAULT_ENV",
        )

    # 2. Candidate claims engineered features but map resolves to raw baseline
    coord_bad_map = DeterministicAutoMLCoordinator(
        config=DeterministicCoordinatorConfig(
            trial_execution_tokens={},
            feature_view_map={"claimed_eng_digest": raw_spec},
        )
    )
    cand_claimed_eng = ModelCandidate(
        candidate_id="cand_claimed_eng",
        learner_id="logistic_regression",
        task_type=TaskType.BINARY,
        hyperparameters={},
        preprocessing_recipe_digest="p" * 64,
        seed=42,
        search_origin="grid",
        search_round=0,
        declared_complexity=3.0,
        feature_program_digest="claimed_eng_digest",
    )
    with pytest.raises(ScientificIntegrityError, match="Feature view substitution violation.*resolved to raw baseline"):
        coord_bad_map._execute_candidate_via_worker_bridge(
            cand=cand_claimed_eng,
            survivor=surv,
            dev_data=dev_data,
            dev_row_ids=dev_row_ids,
            dev_targets=dev_targets,
            inner_folds=(fold,),
            task_type=TaskType.BINARY,
            metric_name="balanced_accuracy",
            metric_direction=MetricDirection.MAXIMIZE,
            class_labels=("0", "1"),
            source_hash="s" * 64,
            split_digest="split" * 12,
            environment_digest="DEFAULT_ENV",
        )

    # 3. Missing feature program on engineered view
    spec_missing_prog = FeatureViewSpec(
        view_id="eng_missing_prog",
        is_raw_baseline=False,
        feature_program=None,
        feature_schema=eng_spec.feature_schema,
        compiled_artifact=eng_spec.compiled_artifact,
    )
    coord_missing_prog = DeterministicAutoMLCoordinator(
        config=DeterministicCoordinatorConfig(
            trial_execution_tokens={},
            feature_view_map={eng_spec.digest: spec_missing_prog},
        )
    )
    cand_valid_eng = ModelCandidate(
        candidate_id="cand_valid_eng",
        learner_id="logistic_regression",
        task_type=TaskType.BINARY,
        hyperparameters={},
        preprocessing_recipe_digest="p" * 64,
        seed=42,
        search_origin="grid",
        search_round=0,
        declared_complexity=3.0,
        feature_program_digest=eng_spec.digest,
    )
    with pytest.raises(ScientificIntegrityError, match="missing feature program"):
        coord_missing_prog._execute_candidate_via_worker_bridge(
            cand=cand_valid_eng,
            survivor=surv,
            dev_data=dev_data,
            dev_row_ids=dev_row_ids,
            dev_targets=dev_targets,
            inner_folds=(fold,),
            task_type=TaskType.BINARY,
            metric_name="balanced_accuracy",
            metric_direction=MetricDirection.MAXIMIZE,
            class_labels=("0", "1"),
            source_hash="s" * 64,
            split_digest="split" * 12,
            environment_digest="DEFAULT_ENV",
        )

    # 4. Missing compiled artifact on engineered view
    spec_missing_art = FeatureViewSpec(
        view_id="eng_missing_art",
        is_raw_baseline=False,
        feature_program=eng_spec.feature_program,
        feature_schema=eng_spec.feature_schema,
        compiled_artifact=None,
    )
    coord_missing_art = DeterministicAutoMLCoordinator(
        config=DeterministicCoordinatorConfig(
            trial_execution_tokens={},
            feature_view_map={eng_spec.digest: spec_missing_art},
        )
    )
    with pytest.raises(ScientificIntegrityError, match="missing compiled artifact"):
        coord_missing_art._execute_candidate_via_worker_bridge(
            cand=cand_valid_eng,
            survivor=surv,
            dev_data=dev_data,
            dev_row_ids=dev_row_ids,
            dev_targets=dev_targets,
            inner_folds=(fold,),
            task_type=TaskType.BINARY,
            metric_name="balanced_accuracy",
            metric_direction=MetricDirection.MAXIMIZE,
            class_labels=("0", "1"),
            source_hash="s" * 64,
            split_digest="split" * 12,
            environment_digest="DEFAULT_ENV",
        )

    # 5. Dataset-hash mismatch between schema and request
    coord_hash_mismatch = DeterministicAutoMLCoordinator(
        config=DeterministicCoordinatorConfig(
            trial_execution_tokens={},
            feature_view_map={eng_spec.digest: eng_spec},
        )
    )
    with pytest.raises(ScientificIntegrityError, match="Feature schema dataset mismatch"):
        coord_hash_mismatch._execute_candidate_via_worker_bridge(
            cand=cand_valid_eng,
            survivor=surv,
            dev_data=dev_data,
            dev_row_ids=dev_row_ids,
            dev_targets=dev_targets,
            inner_folds=(fold,),
            task_type=TaskType.BINARY,
            metric_name="balanced_accuracy",
            metric_direction=MetricDirection.MAXIMIZE,
            class_labels=("0", "1"),
            source_hash="different_source_hash" + "0" * 43,
            split_digest="split" * 12,
            environment_digest="DEFAULT_ENV",
        )
