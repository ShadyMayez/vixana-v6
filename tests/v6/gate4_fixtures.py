from __future__ import annotations

import json
from pathlib import Path

from backend.automl.v6.agent_context import (
    AgentContextAuthority,
    ColumnSummarySource,
    SearchDiagnosticSource,
)
from backend.automl.v6.agent_transport import AgentRole, ModelIdentity
from backend.automl.v6.authorization import ExecutionAuthorization
from backend.automl.v6.canonical import canonical_digest
from backend.automl.v6.contracts import FeatureValueType
from backend.automl.v6.feature_programs import (
    ColumnBinding,
    FeatureSchema,
    SyntheticDataset,
)
from backend.automl.v6.feature_search import ScriptedEvaluationOutcome
from backend.automl.v6.gate4_engine import (
    Gate4ScriptedRequest,
    ScriptedGeneration,
)
from backend.automl.v6.gate4_policies import Gate4PolicySet
from backend.automl.v6.gate4_types import EvaluationOutcome
from backend.automl.v6.lineage import RowSetIdentity
from backend.automl.v6.policies import PolicySet
from tests.v6.gate2_fixtures import binary_task


def digest(label: str) -> str:
    return canonical_digest({"gate4": label})


def feature_schema() -> FeatureSchema:
    return FeatureSchema(
        schema_id="schema_gate4",
        columns=(
            ColumnBinding("amount", FeatureValueType.NUMERIC),
            ColumnBinding("duration", FeatureValueType.NUMERIC),
            ColumnBinding("segment", FeatureValueType.CATEGORICAL, cardinality=3),
            ColumnBinding("event_time", FeatureValueType.DATETIME),
            ColumnBinding("target", FeatureValueType.CATEGORICAL, cardinality=2),
        ),
        dataset_digest=digest("dataset"),
        protected_columns=("target",),
    )


def agent_context(schema: FeatureSchema):
    sources = tuple(
        ColumnSummarySource(
            column_id=column.column_id,
            source_artifact_digest=digest(f"summary-{column.column_id}"),
            missing_fraction=0.0,
            numeric_quantiles=(1.0, 5.0, 10.0)
            if column.value_type is FeatureValueType.NUMERIC
            else (),
            category_sketch=(("a", 50), ("b", 25))
            if column.value_type is FeatureValueType.CATEGORICAL
            else (),
        )
        for column in schema.columns
    )
    return AgentContextAuthority(Gate4PolicySet().context).build(
        context_id="context_gate4",
        schema=schema,
        task_type=binary_task().task_type,
        metric_id=binary_task().metric.metric_id,
        target_name="target",
        class_names=("no", "yes"),
        column_sources=sources,
        diagnostic_sources=(
            SearchDiagnosticSource(
                diagnostic_id="slice_large_error",
                source_artifact_digest=digest("diagnostic"),
                slice_label="segment=a",
                support=50,
                bounded_value=0.12345,
                diagnostic_kind="ERROR_RATE_BUCKET",
            ),
        ),
    )


def valid_program_payload(
    program_id: str = "proposal_ratio",
    *,
    parent_proposal_id: str | None = None,
) -> dict[str, object]:
    return {
        "program_id": program_id,
        "grammar_version": "vixana.feature-program/1.0",
        "input_columns": ["amount", "duration"],
        "nodes": [
            {
                "node_id": "ratio",
                "operator_id": "SAFE_DIVIDE",
                "input_refs": ["column:amount", "column:duration"],
                "output_type": "NUMERIC",
                "parameters": {},
            }
        ],
        "output_node_id": "ratio",
        "rationale": "bounded ratio proposal",
        "parent_proposal_id": parent_proposal_id,
    }


def proposal_response(*programs: dict[str, object]) -> str:
    return json.dumps(
        {
            "protocol_version": "vixana.v6.feature-proposal-response/1.0",
            "proposals": list(programs),
        },
        sort_keys=True,
    )


def synthetic_dataset(schema: FeatureSchema) -> SyntheticDataset:
    return SyntheticDataset(
        dataset_id="synthetic_gate4_execution",
        schema_digest=schema.digest,
        row_ids=("e1", "e2", "e3"),
        rows=(
            (("amount", 10.0), ("duration", 2.0), ("segment", "a"), ("event_time", "2026-01-01T01:00:00Z")),
            (("amount", -4.0), ("duration", 0.0), ("segment", "b"), ("event_time", "2026-01-02T03:00:00+02:00")),
            (("amount", None), ("duration", 2.0), ("segment", "new"), ("event_time", "invalid")),
        ),
    )


def make_gate4_request(output_root: Path, *, agent_requested: bool = True):
    schema = feature_schema()
    context = agent_context(schema)
    generations = (
        (
            ScriptedGeneration(
                role=AgentRole.SEMANTIC_ANALYST,
                logical_call_id="semantic_1",
                response_text=json.dumps({"summary": "search-only semantic hints"}),
                token_usage=20,
                elapsed_ms=5,
            ),
            ScriptedGeneration(
                role=AgentRole.FEATURE_PROPOSER,
                logical_call_id="proposal_round_1",
                response_text=proposal_response(valid_program_payload()),
                token_usage=40,
                elapsed_ms=8,
            ),
        )
        if agent_requested
        else ()
    )
    request = Gate4ScriptedRequest(
        run_id=(
            "run_v6_gate4_scripted"
            if agent_requested
            else "run_v6_gate4_disabled"
        ),
        task=binary_task(),
        base_policies=PolicySet(),
        gate4_policies=Gate4PolicySet(),
        schema=schema,
        context=context,
        model=ModelIdentity(
            model_name="qwen3:4b-q4_K_M",
            model_digest=digest("model-weights"),
            generation_config_digest=digest("thinking-off-structured"),
        ),
        generations=generations,
        synthetic_dataset=synthetic_dataset(schema),
        search_membership=RowSetIdentity.from_rows(
            ("f1", "f2", "f3", "e1", "e2", "e3")
        ),
        evaluation_outcomes=(
            ScriptedEvaluationOutcome(
                proposal_id="proposal_ratio",
                outcome=EvaluationOutcome.SCORED,
                score=0.81,
                standard_error=0.02,
                consumed_resource_units=3,
                reason_code="SCRIPTED_FAKE_SCORE",
            ),
        ),
        cpu_incumbent_id="cpu_incumbent",
        cpu_incumbent_digest=digest("cpu-incumbent"),
        baseline_recipe_digest=digest("baseline-recipe"),
        evaluation_method_id="scripted_feature_eval_v1",
        evaluation_config_digest=digest("evaluation-config"),
        fidelity_id="SCRIPTED_SYNTHETIC",
        resource_regime_digest=digest("resource-regime"),
        output_root=str(output_root),
        code_identity="working-tree-gate4",
        agent_requested=agent_requested,
    )
    authorization = ExecutionAuthorization.implementation_only(
        authorization_id="auth_v6_gate4_scripted",
        declared_run_id=request.run_id,
        scope_digest=request.scope_digest,
    )
    return request, authorization
