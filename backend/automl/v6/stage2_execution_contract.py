"""Dormant Stage 2 plan commitment and no-fit supervisor decision contract.

The plan is built before any learned operation.  Actual fitted states and
prediction bytes are completion evidence and deliberately absent from this
pre-dispatch commitment.  This module cannot issue a genuine trial token.
"""

from __future__ import annotations

from dataclasses import dataclass
import hashlib
import importlib.metadata
import json
from pathlib import Path
import sys
from typing import Any, Mapping

from .canonical import canonical_digest, to_primitive
from .contracts import TaskType
from .data_transformation_pipeline import FeatureViewSpec
from .modeling_search import ModelCandidate
from .preprocessing_programs import (
    OperatorInvocation, PreprocessingProgram, PreprocessingProgramMetadata,
)
from .preprocessing_search import generate_development_folds, validate_development_folds
from .scientific_integrity import ScientificIntegrityError
from .trusted_fixtures import GLOBAL_TRUSTED_FIXTURE_REGISTRY


STAGE2_STEP_ID = "VIXANA_V6_STAGE2_NATIVE_SCIENTIFIC_QUALIFICATION1"
STAGE2_SCOPE = "STAGE2_SYNTHETIC_NATIVE_QUALIFICATION_ONLY"
STAGE2_PLAN_SCHEMA = "vixana.v6.stage2-execution-plan/1"
STAGE2_COMPLETION_SCHEMA = "vixana.v6.stage2-completion-evidence/1"
MAX_STAGE2_ATTEMPTS = 3  # Proposed future ceiling; it is not an active grant.
FROZEN_NATIVE_CANDIDATE_DIGEST = "0070ac341c9ef45b641166ceec7447542362a486b664f533fb2a6a96110eeb9c"
FROZEN_NATIVE_RECIPE_DIGEST = "59c29545b4294e06d6f0b8204caea1c7f2a498b5a7f2fd3d46b5bdef43d818b7"
FROZEN_NATIVE_FEATURE_VIEW_DIGEST = "1c6d1f225d8dcb53c54805331682430a2ffec68c449638590331b69551349cd2"
_STRUCTURAL = {"STRUCTURAL_DROP_ALL_MISSING", "STRUCTURAL_DROP_CONSTANT"}
_SKLEARN_PREPROCESSOR_FITS = {"TRUNCATED_SVD_128", "PCA_VAR_95"}


class Stage2PlanError(ScientificIntegrityError):
    """A deterministic Stage 2 execution plan failed closed verification."""


def runtime_environment_digest(source_manifest_sha256: str, dependency_lock_path: Path) -> str:
    """Bind interpreter, reviewed dependency lock bytes and installed versions."""
    lock_path = Path(dependency_lock_path)
    if lock_path.is_symlink() or not lock_path.is_file():
        raise Stage2PlanError("Dependency provenance lock is missing or symlinked")
    lock_bytes = lock_path.read_bytes()
    lock = json.loads(lock_bytes)
    names = ("numpy", "scipy", "scikit-learn", "pyarrow", "rfc8785", "joblib",
             "cryptography", "cffi")
    versions = {}
    for name in names:
        expected = lock.get("distributions", {}).get(name, {}).get("version")
        actual = importlib.metadata.version(name)
        distribution = importlib.metadata.distribution(name)
        origin = Path(distribution.locate_file("")).resolve()
        if actual != expected or not origin.is_relative_to(Path(sys.prefix).resolve()):
            raise Stage2PlanError(f"Dependency version or isolated origin mismatch: {name}")
        files = lock.get("distributions", {}).get(name, {}).get("files")
        if not isinstance(files, list) or not files:
            raise Stage2PlanError(f"Dependency file provenance absent: {name}")
        for entry in files:
            if (not isinstance(entry, list) or len(entry) != 2
                    or not isinstance(entry[0], str) or not isinstance(entry[1], str)):
                raise Stage2PlanError(f"Malformed dependency file provenance: {name}")
            rel = Path(entry[0])
            installed = origin / rel
            if (rel.is_absolute() or ".." in rel.parts or installed.is_symlink()
                    or not installed.is_file()
                    or hashlib.sha256(installed.read_bytes()).hexdigest() != entry[1]):
                raise Stage2PlanError(f"Dependency byte provenance mismatch: {name}/{rel}")
        versions[name] = actual
    return canonical_digest({
        "python": sys.version,
        "executable": str(Path(sys.executable).resolve()),
        "dependency_lock_sha256": hashlib.sha256(lock_bytes).hexdigest(),
        "versions": versions,
        "source_manifest_sha256": source_manifest_sha256,
    })


def decode_preprocessing_program(value: Mapping[str, Any]) -> PreprocessingProgram:
    if not isinstance(value, Mapping):
        raise Stage2PlanError("Preprocessing program must be an object")
    def branch(name: str) -> tuple[OperatorInvocation, ...]:
        raw = value.get(name, ())
        if not isinstance(raw, (tuple, list)):
            raise Stage2PlanError(f"Invalid preprocessing branch {name}")
        return tuple(OperatorInvocation(
            operator_id=entry["operator_id"],
            parameter_profile_id=entry.get("parameter_profile_id", "default"),
            parameters=dict(entry.get("parameters", {})),
            input_columns=tuple(entry.get("input_columns", ())),
        ) for entry in raw)
    meta = value.get("metadata", {})
    program = PreprocessingProgram(
        program_id=value["program_id"],
        numeric_branch=branch("numeric_branch"),
        categorical_branch=branch("categorical_branch"),
        text_branch=branch("text_branch"),
        global_transforms=branch("global_transforms"),
        metadata=PreprocessingProgramMetadata(
            program_version=meta.get("program_version", "1.0.0"),
            profile_digest=meta.get("profile_digest", ""),
            description=meta.get("description", ""),
            seed=meta.get("seed"),
            tags=tuple(meta.get("tags", ())),
        ),
        schema_version=value.get("schema_version", ""),
    )
    if to_primitive(program) != dict(value):
        raise Stage2PlanError("Preprocessing program has unknown or noncanonical fields")
    return program


def decode_feature_view(value: Mapping[str, Any]) -> FeatureViewSpec:
    """Reconstruct only the closed feature-program dataclasses, never code objects."""
    if not isinstance(value, Mapping):
        raise Stage2PlanError("Feature view must be an object")
    if value.get("is_raw_baseline") is True:
        view = FeatureViewSpec(
            view_id=value["view_id"], is_raw_baseline=True,
            declared_complexity=value.get("declared_complexity", 0.0),
            schema_version=value.get("schema_version", ""),
        )
    else:
        from .contracts import FeatureValueType
        from .feature_programs import (
            ColumnBinding, CompiledFeatureArtifact, FeatureProgram, FeatureSchema,
            FittedStateRequirement, ProgramNode,
        )
        from .gate4_types import Origin
        p = value["feature_program"]
        s = value["feature_schema"]
        a = value["compiled_artifact"]
        program = FeatureProgram(
            program_id=p["program_id"], grammar_version=p["grammar_version"],
            input_columns=tuple(p["input_columns"]),
            nodes=tuple(ProgramNode(
                node_id=n["node_id"], operator_id=n["operator_id"],
                input_refs=tuple(n["input_refs"]),
                output_type=FeatureValueType(n["output_type"]),
                parameters=tuple(tuple(pair) for pair in n.get("parameters", ())),
            ) for n in p["nodes"]),
            output_node_id=p["output_node_id"], origin=Origin(p["origin"]),
            rationale=p.get("rationale", ""), parent_proposal_id=p.get("parent_proposal_id"),
            schema_version=p["schema_version"],
        )
        schema = FeatureSchema(
            schema_id=s["schema_id"],
            columns=tuple(ColumnBinding(
                column_id=c["column_id"], value_type=FeatureValueType(c["value_type"]),
                cardinality=c.get("cardinality"), description=c.get("description"),
            ) for c in s["columns"]),
            dataset_digest=s["dataset_digest"],
            protected_columns=tuple(s.get("protected_columns", ())),
            schema_version=s["schema_version"],
        )
        if a["program"] != p or a["schema_digest"] != schema.digest:
            raise Stage2PlanError("Compiled feature artifact program/schema substitution")
        artifact = CompiledFeatureArtifact(
            artifact_id=a["artifact_id"], program=program,
            schema_digest=a["schema_digest"],
            grammar_policy_digest=a["grammar_policy_digest"],
            compiler_version=a["compiler_version"],
            operator_semantics=tuple(tuple(pair) for pair in a["operator_semantics"]),
            fitted_state_requirements=tuple(FittedStateRequirement(**req) for req in a["fitted_state_requirements"]),
            node_depths=tuple(tuple(pair) for pair in a["node_depths"]),
            schema_version=a["schema_version"],
        )
        view = FeatureViewSpec(
            view_id=value["view_id"], is_raw_baseline=False,
            feature_program=program, feature_schema=schema, compiled_artifact=artifact,
            declared_complexity=value.get("declared_complexity", 0.0),
            schema_version=value["schema_version"],
        )
    if to_primitive(view) != dict(value):
        raise Stage2PlanError("Feature view has unknown or noncanonical fields")
    return view


def planned_operation_vector(program: PreprocessingProgram, view: FeatureViewSpec) -> dict[str, int]:
    if program.text_branch:
        raise Stage2PlanError("Stage 2 text preprocessing is outside the declared single-fixture scope")
    if view.is_raw_baseline:
        feature_count = 0
    else:
        if view.compiled_artifact is None or view.feature_program is None or view.feature_schema is None:
            raise Stage2PlanError("Engineered view lacks compiled program and schema")
        feature_count = len(view.compiled_artifact.fitted_state_requirements)
    stages = len(program.numeric_branch) + len(program.categorical_branch) + len(program.global_transforms)
    # Structural operators are counted once in the pre-pass, not twice in a branch.
    stages += len(program.text_branch)
    return {
        "pipeline_fit": 1,
        "preprocessing_state_stage": stages,
        "feature_state_stage": feature_count,
        "sklearn_preprocessor_fit": sum(inv.operator_id in _SKLEARN_PREPROCESSOR_FITS for inv in program.global_transforms),
        "estimator_fit": 1,
    }


@dataclass(frozen=True)
class Stage2ExecutionPlan:
    step_id: str
    scope: str
    fixture_id: str
    content_commitment: str
    split_digest: str
    fold_idx: int
    fold_digest: str
    train_row_ids: tuple[str, ...]
    val_row_ids: tuple[str, ...]
    candidate: dict[str, Any]
    candidate_digest: str
    preprocessing_program: dict[str, Any]
    preprocessing_program_digest: str
    feature_view: dict[str, Any]
    feature_view_digest: str
    class_order: tuple[str, ...]
    metric_name: str
    environment_digest: str
    source_manifest_sha256: str
    memory_max_bytes: int
    aggregate_ceiling_bytes: int
    deadline_seconds: float
    thread_limit: int
    planned_fit_operations: dict[str, int]
    schema_version: str = STAGE2_PLAN_SCHEMA

    @property
    def digest(self) -> str:
        return canonical_digest(self)

    def to_dict(self) -> dict[str, Any]:
        return to_primitive(self)

    @classmethod
    def from_dict(cls, value: Mapping[str, Any]) -> "Stage2ExecutionPlan":
        if set(value) != set(cls.__dataclass_fields__):
            raise Stage2PlanError("Stage 2 plan fields are missing or unknown")
        data = dict(value)
        for field_name in ("train_row_ids", "val_row_ids", "class_order"):
            data[field_name] = tuple(data[field_name])
        plan = cls(**data)
        if plan.to_dict() != dict(value):
            raise Stage2PlanError("Noncanonical Stage 2 plan encoding")
        validate_stage2_plan(plan)
        return plan


def validate_stage2_plan(plan: Stage2ExecutionPlan) -> tuple[PreprocessingProgram, FeatureViewSpec, ModelCandidate]:
    if plan.schema_version != STAGE2_PLAN_SCHEMA or plan.step_id != STAGE2_STEP_ID or plan.scope != STAGE2_SCOPE:
        raise Stage2PlanError("Stage 2 plan version, step or scope mismatch")
    if (plan.memory_max_bytes != 192 * 1024 * 1024
            or plan.aggregate_ceiling_bytes != 256 * 1024 * 1024
            or plan.deadline_seconds != 15.0 or plan.thread_limit != 1):
        raise Stage2PlanError("Stage 2 resource contract mismatch")
    if len(plan.source_manifest_sha256) != 64 or len(plan.environment_digest) != 64:
        raise Stage2PlanError("Source or environment identity is not a SHA-256 digest")
    fixture = GLOBAL_TRUSTED_FIXTURE_REGISTRY.get(plan.fixture_id)
    if fixture is None or fixture.fixture_id != "VIXANA_TRUSTED_FIXTURE_TABULAR_MIXED_V1":
        raise Stage2PlanError("Untrusted Stage 2 fixture")
    if (plan.content_commitment != fixture.content_commitment
            or plan.split_digest != fixture.split_digest or plan.metric_name != fixture.metric_name):
        raise Stage2PlanError("Fixture content, split or metric mismatch")
    dev = tuple(fixture.outer_split_manifest["development"])
    index = {row_id: i for i, row_id in enumerate(fixture.row_ids)}
    targets = [fixture.dataset_records[fixture.target_column][index[row_id]] for row_id in dev]
    folds = generate_development_folds(dev, num_folds=3, seed=42, task_type=fixture.task_type, targets=targets)
    validate_development_folds(folds, dev)
    if type(plan.fold_idx) is not int or plan.fold_idx not in (0, 1, 2):
        raise Stage2PlanError("Invalid fold index")
    fold = folds[plan.fold_idx]
    if (plan.fold_digest != fold.fold_digest or plan.train_row_ids != fold.fold_train_row_ids
            or plan.val_row_ids != fold.fold_val_row_ids):
        raise Stage2PlanError("Fold membership or digest mismatch")
    if plan.class_order != ("0", "1") or fixture.task_type is not TaskType.BINARY:
        raise Stage2PlanError("Class order or task mismatch")
    program = decode_preprocessing_program(plan.preprocessing_program)
    view = decode_feature_view(plan.feature_view)
    if program.digest != plan.preprocessing_program_digest or view.digest != plan.feature_view_digest:
        raise Stage2PlanError("Program or feature view digest mismatch")
    if not view.is_raw_baseline and view.feature_schema.dataset_digest != fixture.content_commitment:
        raise Stage2PlanError("Feature schema refers to another dataset")
    candidate = ModelCandidate(**{
        **plan.candidate,
        "task_type": TaskType(plan.candidate["task_type"]),
    })
    if (candidate.candidate_digest != plan.candidate_digest
            or candidate.preprocessing_recipe_digest != program.digest
            or candidate.feature_program_digest not in ("", view.digest, getattr(view.feature_program, "digest", ""))
            or candidate.learner_id != "logistic_regression"):
        raise Stage2PlanError("Candidate identity, recipe, feature view or learner mismatch")
    if plan.planned_fit_operations != planned_operation_vector(program, view):
        raise Stage2PlanError("Fit-operation vector differs from executable plan")
    return program, view, candidate


def validate_frozen_native_qualification_plan(plan: Stage2ExecutionPlan) -> tuple[PreprocessingProgram, FeatureViewSpec, ModelCandidate]:
    """Enforce the single approved future native scope at every physical entry point.

    Generic Stage 2 plans remain useful for non-fitting feature-contract tests,
    but they cannot authorize a native child merely by passing structural checks.
    """
    program, view, candidate = validate_stage2_plan(plan)
    if (plan.candidate_digest != FROZEN_NATIVE_CANDIDATE_DIGEST
            or plan.preprocessing_program_digest != FROZEN_NATIVE_RECIPE_DIGEST
            or plan.feature_view_digest != FROZEN_NATIVE_FEATURE_VIEW_DIGEST
            or not view.is_raw_baseline
            or plan.planned_fit_operations != {
                "pipeline_fit": 1, "preprocessing_state_stage": 2,
                "feature_state_stage": 0, "sklearn_preprocessor_fit": 0,
                "estimator_fit": 1,
            }):
        raise Stage2PlanError("Native Stage 2 plan differs from the frozen candidate, recipe, view or operation vector")
    return program, view, candidate


def build_stage2_plan(*, fixture_id: str, fold_idx: int, candidate: ModelCandidate,
                      program: PreprocessingProgram, feature_view: FeatureViewSpec,
                      environment_digest: str, source_manifest_sha256: str) -> Stage2ExecutionPlan:
    fixture = GLOBAL_TRUSTED_FIXTURE_REGISTRY.get(fixture_id)
    if fixture is None:
        raise Stage2PlanError("Unregistered fixture")
    dev = tuple(fixture.outer_split_manifest["development"])
    index = {row_id: i for i, row_id in enumerate(fixture.row_ids)}
    targets = [fixture.dataset_records[fixture.target_column][index[row_id]] for row_id in dev]
    folds = generate_development_folds(dev, num_folds=3, seed=42, task_type=fixture.task_type, targets=targets)
    validate_development_folds(folds, dev)
    fold = folds[fold_idx]
    plan = Stage2ExecutionPlan(
        step_id=STAGE2_STEP_ID, scope=STAGE2_SCOPE, fixture_id=fixture.fixture_id,
        content_commitment=fixture.content_commitment, split_digest=fixture.split_digest,
        fold_idx=fold.fold_idx, fold_digest=fold.fold_digest,
        train_row_ids=fold.fold_train_row_ids, val_row_ids=fold.fold_val_row_ids,
        candidate=to_primitive(candidate), candidate_digest=candidate.candidate_digest,
        preprocessing_program=to_primitive(program), preprocessing_program_digest=program.digest,
        feature_view=to_primitive(feature_view), feature_view_digest=feature_view.digest,
        class_order=("0", "1"), metric_name=fixture.metric_name,
        environment_digest=environment_digest, source_manifest_sha256=source_manifest_sha256,
        memory_max_bytes=192 * 1024 * 1024, aggregate_ceiling_bytes=256 * 1024 * 1024,
        deadline_seconds=15.0, thread_limit=1,
        planned_fit_operations=planned_operation_vector(program, feature_view),
    )
    validate_stage2_plan(plan)
    return plan


def learned_state_evidence_bytes(fitted: Any) -> bytes:
    """Canonical, data-only state identity emitted by the fitted child."""
    from .preprocessing_executor import _learned_state_identity
    pre = fitted.fitted_preprocessing_pipeline
    evidence = {
        "schema_version": "vixana.v6.stage2-learned-state-evidence/1",
        "feature_view_digest": fitted.feature_view_spec.digest,
        "training_partition_digest": fitted.training_partition_digest,
        "search_membership_digest": fitted.search_membership.digest if fitted.search_membership else None,
        "preprocessing": {
            "pipeline_digest": pre.digest,
            "numeric": _learned_state_identity(pre.fitted_numeric_transformers),
            "categorical": _learned_state_identity(pre.fitted_categorical_transformers),
            "global": _learned_state_identity(pre.fitted_global_transformers),
            "vocabularies": _learned_state_identity(pre.categorical_vocabularies),
            "native_indices": list(pre.native_categorical_indices),
            "sparse": pre.is_sparse_output,
        },
        "feature_states": [to_primitive(state) for state in fitted.fitted_feature_states],
    }
    return json.dumps(evidence, sort_keys=True, separators=(",", ":"), allow_nan=False).encode("utf-8")


def verify_stage2_learned_state(plan: Stage2ExecutionPlan, state_bytes: bytes) -> str:
    """Recompute the aggregate state digest from canonical evidence bytes."""
    from .lineage import RowSetIdentity
    if len(state_bytes) > 16 * 1024 * 1024:
        raise Stage2PlanError("Learned-state evidence exceeds size ceiling")
    try:
        state = json.loads(state_bytes)
        if json.dumps(state, sort_keys=True, separators=(",", ":"), allow_nan=False).encode() != state_bytes:
            raise ValueError("Noncanonical state evidence")
        if (state["schema_version"] != "vixana.v6.stage2-learned-state-evidence/1"
                or state["feature_view_digest"] != plan.feature_view_digest
                or state["training_partition_digest"] != plan.fold_digest
                or state["search_membership_digest"] != RowSetIdentity.from_rows(
                    (*plan.train_row_ids, *plan.val_row_ids)).digest):
            raise ValueError("State evidence is not bound to the committed fold")
        pre = state["preprocessing"]
        preprocessing_digest = canonical_digest({
            "schema": "vixana.v6.learned-preprocessing-state/1.0",
            "pipeline_digest": pre["pipeline_digest"],
            "numeric": pre["numeric"], "categorical": pre["categorical"],
            "global": pre["global"], "vocabularies": pre["vocabularies"],
            "native_indices": pre["native_indices"], "sparse": pre["sparse"],
        })
        feature_digests = [canonical_digest(item) for item in state["feature_states"]]
        return canonical_digest({
            "schema": "vixana.v6.fitted-data-transformation-state/1.0",
            "feature_view": state["feature_view_digest"],
            "preprocessing_state": preprocessing_digest,
            "feature_states": feature_digests,
            "training_partition": state["training_partition_digest"],
            "search_membership": state["search_membership_digest"],
        })
    except (KeyError, TypeError, ValueError) as exc:
        raise Stage2PlanError("Invalid learned-state evidence") from exc


def verify_stage2_completion(plan: Stage2ExecutionPlan, completion: Mapping[str, Any],
                             prediction_bytes: bytes, state_bytes: bytes | None = None) -> None:
    """Supervisor-side verification of post-fit state and prediction bytes."""
    validate_stage2_plan(plan)
    if completion.get("schema_version") != STAGE2_COMPLETION_SCHEMA or completion.get("plan_digest") != plan.digest:
        raise Stage2PlanError("Completion does not bind the pre-dispatch plan")
    if completion.get("execution_kind") != "PHYSICAL_FIT":
        raise Stage2PlanError("Sentinel completion cannot be scientific fit evidence")
    if completion.get("prediction_sha256") != hashlib.sha256(prediction_bytes).hexdigest():
        raise Stage2PlanError("Prediction artifact bytes differ from supervisor receipt")
    if (not isinstance(completion.get("fitted_state_digest"), str)
            or len(completion["fitted_state_digest"]) != 64):
        raise Stage2PlanError("Missing post-fit learned-state digest")
    if (state_bytes is None
            or completion.get("learned_state_sha256") != hashlib.sha256(state_bytes).hexdigest()
            or completion["fitted_state_digest"] != verify_stage2_learned_state(plan, state_bytes)):
        raise Stage2PlanError("Learned state is not authenticated by supervisor-readable bytes")
    if completion.get("fit_operations") != plan.planned_fit_operations:
        raise Stage2PlanError("Primitive fit-operation count differs from committed ceiling")
    payload = json.loads(prediction_bytes)
    if (payload.get("plan_digest") != plan.digest
            or payload.get("val_row_ids") != list(plan.val_row_ids)
            or payload.get("class_order") != list(plan.class_order)
            or payload.get("fitted_state_digest") != completion["fitted_state_digest"]):
        raise Stage2PlanError("Prediction identity, rows, classes or state mismatch")
    from .prediction_contracts import prediction_vectors
    try:
        labels, probabilities = prediction_vectors(payload["y_proba"], plan.class_order)
    except (KeyError, TypeError, ValueError) as exc:
        raise Stage2PlanError("Invalid prediction probabilities") from exc
    if (len(labels) != len(plan.val_row_ids)
            or list(labels) != payload.get("y_pred")
            or len(probabilities or ()) != len(plan.val_row_ids)):
        raise Stage2PlanError("Prediction labels or row count differ from probabilities")
