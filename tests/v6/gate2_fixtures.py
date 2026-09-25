from __future__ import annotations

from backend.automl.v6.canonical import canonical_digest
from backend.automl.v6.contracts import (
    EvaluationScope,
    FeatureValueType,
    FitLineage,
    MetricDirection,
    MetricSpec,
    PredictionBlock,
    PredictionKind,
    TaskSpec,
    TaskType,
)
from backend.automl.v6.feature_views import (
    CategoricalState,
    ColumnSpec,
    DatetimeState,
    FeatureViewKind,
    FittedFeatureView,
    NumericState,
)
from backend.automl.v6.lineage import (
    ExclusionLineageAuthority,
    FitStageKind,
    RowSetIdentity,
)


def digest(label: str) -> str:
    return canonical_digest({"label": label})


def binary_task() -> TaskSpec:
    return TaskSpec(
        task_id="task_gate2_binary",
        task_type=TaskType.BINARY,
        target_column="target",
        metric=MetricSpec(
            "log_loss",
            MetricDirection.MINIMIZE,
            "binary_probability",
            "Log loss",
        ),
        class_labels=("no", "yes"),
    )


def fitted_view(kind: FeatureViewKind, label: str = "view") -> FittedFeatureView:
    target_values = (
        (("cairo", 0.25), ("london", 0.75), ("__UNKNOWN__", 0.5))
        if kind is FeatureViewKind.ENHANCED_BOOSTING
        else ()
    )
    training_rows = (f"{label}_train_1", f"{label}_train_2")
    training_digest = RowSetIdentity.from_rows(training_rows).digest
    evaluation_rows = ("r1", "r2", "r3")
    feature_stages = (
        (
            f"{label}:preprocessing",
            FitStageKind.PREPROCESSING,
            evaluation_rows,
            training_rows,
        ),
    )
    if kind is FeatureViewKind.ENHANCED_BOOSTING:
        feature_stages += (
            (
                f"{label}:target_encoding",
                FitStageKind.TARGET_ENCODING,
                evaluation_rows,
                training_rows,
            ),
        )
    exclusion_evidence = ExclusionLineageAuthority().direct(
        subject_id=f"feature-view:{label}",
        stages=feature_stages,
    )
    return FittedFeatureView(
        view_id=f"{label}_{kind.value.lower()}",
        kind=kind,
        columns=(
            ColumnSpec("age", FeatureValueType.NUMERIC),
            ColumnSpec("city", FeatureValueType.CATEGORICAL),
            ColumnSpec("signup", FeatureValueType.DATETIME),
        ),
        numeric_states=(NumericState("age", missing_value=30.0, center=20.0, scale=10.0),),
        categorical_states=(
            CategoricalState(
                "city",
                categories=("cairo", "london"),
                target_values=target_values,
            ),
        ),
        datetime_states=(DatetimeState("signup"),),
        training_partition_digest=training_digest,
        recipe_digest=digest(f"{label}-recipe"),
        excluded_row_ids_digest=RowSetIdentity.from_rows(evaluation_rows).digest,
        exclusion_evidence=exclusion_evidence,
    )


def prediction_block(
    label: str,
    values: tuple[tuple[float, ...], ...],
    *,
    learner_id: str = "catboost",
    fitted_state_digest: str | None = None,
    complete: bool = True,
    row_ids: tuple[str, ...] = ("r1", "r2", "r3"),
) -> PredictionBlock:
    state_digest = fitted_state_digest or digest(f"{label}-state")
    training_rows = (f"{label}_train_1", f"{label}_train_2")
    training_digest = RowSetIdentity.from_rows(training_rows).digest
    recipe_digest = digest(f"{label}-recipe")
    exclusion_evidence = ExclusionLineageAuthority().direct(
        subject_id=f"prediction:{label}",
        stages=(
            (f"{label}:learner", FitStageKind.LEARNER, row_ids, training_rows),
            (
                f"{label}:preprocessing",
                FitStageKind.PREPROCESSING,
                row_ids,
                training_rows,
            ),
        ),
    )
    lineage = FitLineage(
        training_membership_digest=training_digest,
        preprocessing_state_digest=state_digest,
        learner_fit_digest=digest(f"{label}-fit"),
        excluded_row_ids_digest=RowSetIdentity.from_rows(row_ids).digest,
        dataset_digest=digest("dataset"),
        task_digest=binary_task().digest,
        training_partition_id="search-train",
        recipe_digest=recipe_digest,
        learner_id=learner_id,
        random_seed=42,
        resource_policy_digest=digest("resource-policy"),
        software_digest=digest("software"),
        configuration_digest=digest(f"{label}-configuration"),
        exclusion_evidence=exclusion_evidence,
    )
    return PredictionBlock(
        block_id=f"pred_{label}",
        row_ids=row_ids,
        values=values,
        class_order=("no", "yes"),
        completeness_mask=tuple(complete for _row_id in row_ids),
        evaluation_scope=EvaluationScope.SEARCH,
        fit_lineage=lineage,
        prediction_kind=PredictionKind.PROBABILITY,
        partition_id="search-validation",
        fold_id="fold-0",
        learner_id=learner_id,
        recipe_digest=recipe_digest,
        fitted_state_digest=state_digest,
        training_partition_digest=training_digest,
    )


ROWS = (
    {"age": 20.0, "city": "cairo", "signup": "2025-01-01"},
    {"age": None, "city": "london", "signup": "2025-02-03T10:00:00"},
    {"age": 40.0, "city": "unknown-city", "signup": None},
)
