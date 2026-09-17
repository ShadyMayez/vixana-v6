from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from .schemas import (
    CalibrationStrategy,
    EnsembleStrategy,
    FeaturePolicy,
    HPOSearchSpace,
    HypothesisKind,
    HypothesisStage,
    HypothesisStatus,
    HypothesisTemplate,
    HypothesisTier,
    ModelPolicy,
    NeuralPolicy,
    PreprocessingPolicy,
    ProblemSignal,
    TaskType,
    ThresholdStrategy,
    validate_template_safety,
)

NEURAL_STAGE3_CATALOG_NAME = "neural_stage3_hypothesis_catalog"
NEURAL_STAGE3_CATALOG_ARTIFACT = "hypothesis_catalog_neural_stage3.json"


def _nn_policy(
    architecture_family: str,
    training_strategy: str,
    hidden_layers: list[int] = None,
    protected_candidate: bool = True,
    adapter_type: str = "",
    metadata: dict[str, Any] = None,
) -> NeuralPolicy:
    return NeuralPolicy(
        architecture_family=architecture_family,
        training_strategy=training_strategy,
        hidden_layers=hidden_layers or [],
        protected_candidate=protected_candidate,
        adapter_type=adapter_type,
        metadata=metadata or {},
    )


def _hpo_space(hpo_space_id: str, search_strategy: str, param_grids: dict[str, Any]) -> HPOSearchSpace:
    return HPOSearchSpace(
        hpo_space_id=hpo_space_id,
        search_strategy=search_strategy,
        param_grids=param_grids,
    )


def _template(
    hypothesis_id: str,
    name: str,
    description: str,
    kind: HypothesisKind,
    task_types: list[TaskType] = None,
    problem_signals: list[ProblemSignal] = None,
    preprocessing: PreprocessingPolicy = None,
    feature_policy: FeaturePolicy = None,
    model_policy: ModelPolicy = None,
    hpo_space: HPOSearchSpace = None,
    neural_policy: NeuralPolicy = None,
    calibration: CalibrationStrategy = CalibrationStrategy.NONE,
    thresholding: ThresholdStrategy = ThresholdStrategy.NONE,
    ensemble: EnsembleStrategy = EnsembleStrategy.NONE,
    estimated_cost: float = 3.0,
    expected_gain: float = 0.0,
    risk_level: str = "medium",
    requires_gpu: bool = False,
    requires_optional_dependency: bool = False,
    optional_dependencies: list[str] = None,
    blocked_if: list[str] = None,
    recommended_if: list[str] = None,
    status: HypothesisStatus = HypothesisStatus.ACTIVE,
) -> HypothesisTemplate:
    # Stage 3 only
    stage = HypothesisStage.STAGE_3_ADVANCED_LAB
    requires_stage_3_gate = True
    tier = HypothesisTier.TIER_4_STAGE_3_NEURAL_ADVANCED

    # Auto-adjust GPU dependencies
    if requires_gpu:
        requires_optional_dependency = True
        if not optional_dependencies:
            optional_dependencies = ["cuda-toolkit"]

    return HypothesisTemplate(
        hypothesis_id=hypothesis_id,
        name=name,
        description=description,
        kind=kind,
        stage=stage,
        tier=tier,
        task_types=task_types or [TaskType.BINARY_CLASSIFICATION, TaskType.MULTICLASS_CLASSIFICATION, TaskType.REGRESSION],
        problem_signals=problem_signals or [],
        preprocessing=preprocessing or PreprocessingPolicy(),
        feature_policy=feature_policy or FeaturePolicy(),
        model_policy=model_policy or ModelPolicy(model_family="nn", model_type="vixana_tabular_nn"),
        hpo_space=hpo_space or HPOSearchSpace(),
        neural_policy=neural_policy or NeuralPolicy(architecture_family="mlp", training_strategy="standard"),
        calibration=calibration,
        thresholding=thresholding,
        ensemble=ensemble,
        estimated_cost=estimated_cost,
        expected_gain=expected_gain,
        risk_level=risk_level,
        requires_stage_3_gate=requires_stage_3_gate,
        requires_gpu=requires_gpu,
        requires_optional_dependency=requires_optional_dependency,
        optional_dependencies=optional_dependencies or [],
        blocked_if=blocked_if or [],
        recommended_if=recommended_if or [],
        status=status,
        keeper_rule="BestModelKeeper only",
        privacy_rule="No raw rows, targets, predictions, private paths, secrets, or unredacted logs",
        execution_authority="scheduler_only",
    )


def _validate_unique_ids(templates: list[HypothesisTemplate]) -> None:
    ids = [t.hypothesis_id for t in templates]
    duplicates = set(x for x in ids if ids.count(x) > 1)
    if duplicates:
        raise ValueError(f"Duplicate hypothesis IDs found in catalog: {duplicates}")


def _safe_catalog_summary(templates: list[HypothesisTemplate]) -> dict[str, Any]:
    summary: dict[str, Any] = {
        "total_count": len(templates),
        "by_tier": {},
        "by_kind": {},
        "by_stage": {},
    }
    for t in templates:
        summary["by_tier"][t.tier.value] = summary["by_tier"].get(t.tier.value, 0) + 1
        summary["by_kind"][t.kind.value] = summary["by_kind"].get(t.kind.value, 0) + 1
        summary["by_stage"][t.stage.value] = summary["by_stage"].get(t.stage.value, 0) + 1
    return summary


def build_neural_stage3_hypotheses() -> list[HypothesisTemplate]:
    templates: list[HypothesisTemplate] = []

    # Default MLP/Neural grids
    mlp_meta = {
        "activation": "relu",
        "dropout": 0.1,
        "protected_candidate": True,
        "stage_3_only": True,
    }

    # ==========================================
    # 1. PROTECTED MLP HYPOTHESES (11 templates)
    # ==========================================
    templates.append(_template(
        hypothesis_id="nn_mlp_small_fast_classification",
        name="Small Fast MLP Classifier",
        description="Lightweight 2-layer MLP classifier for quick Stage 3 neural evaluation.",
        kind=HypothesisKind.NEURAL_ARCHITECTURE,
        task_types=[TaskType.BINARY_CLASSIFICATION, TaskType.MULTICLASS_CLASSIFICATION],
        problem_signals=[ProblemSignal.NUMERIC_FEATURES],
        requires_optional_dependency=True,
        optional_dependencies=["torch"],
        neural_policy=_nn_policy("mlp", "standard", [64, 32], metadata={**mlp_meta, "dropout": 0.0}),
        estimated_cost=2.0,
        expected_gain=0.15,
    ))

    templates.append(_template(
        hypothesis_id="nn_mlp_small_fast_regression",
        name="Small Fast MLP Regressor",
        description="Lightweight 2-layer MLP regressor for quick Stage 3 neural evaluation.",
        kind=HypothesisKind.NEURAL_ARCHITECTURE,
        task_types=[TaskType.REGRESSION],
        problem_signals=[ProblemSignal.NUMERIC_FEATURES],
        requires_optional_dependency=True,
        optional_dependencies=["torch"],
        neural_policy=_nn_policy("mlp", "standard", [64, 32], metadata={**mlp_meta, "dropout": 0.0}),
        estimated_cost=2.0,
        expected_gain=0.12,
    ))

    templates.append(_template(
        hypothesis_id="nn_mlp_medium_dropout_classification",
        name="Medium MLP Classifier with Dropout",
        description="3-layer MLP classifier with 0.2 dropout for overfitting prevention.",
        kind=HypothesisKind.NEURAL_ARCHITECTURE,
        task_types=[TaskType.BINARY_CLASSIFICATION, TaskType.MULTICLASS_CLASSIFICATION],
        requires_optional_dependency=True,
        optional_dependencies=["torch"],
        neural_policy=_nn_policy("mlp", "standard", [128, 64, 32], metadata={**mlp_meta, "dropout": 0.2}),
        estimated_cost=2.5,
        expected_gain=0.2,
    ))

    templates.append(_template(
        hypothesis_id="nn_mlp_medium_dropout_regression",
        name="Medium MLP Regressor with Dropout",
        description="3-layer MLP regressor with 0.2 dropout for overfitting prevention.",
        kind=HypothesisKind.NEURAL_ARCHITECTURE,
        task_types=[TaskType.REGRESSION],
        requires_optional_dependency=True,
        optional_dependencies=["torch"],
        neural_policy=_nn_policy("mlp", "standard", [128, 64, 32], metadata={**mlp_meta, "dropout": 0.2}),
        estimated_cost=2.5,
        expected_gain=0.18,
    ))

    templates.append(_template(
        hypothesis_id="nn_mlp_batchnorm_classification",
        name="Batch Normalization MLP Classifier",
        description="Medium MLP classifier utilizing Batch Normalization layers.",
        kind=HypothesisKind.NEURAL_ARCHITECTURE,
        task_types=[TaskType.BINARY_CLASSIFICATION, TaskType.MULTICLASS_CLASSIFICATION],
        requires_optional_dependency=True,
        optional_dependencies=["torch"],
        neural_policy=_nn_policy("mlp", "standard", [128, 64, 32], metadata={**mlp_meta, "batch_norm": True}),
        estimated_cost=2.8,
        expected_gain=0.22,
    ))

    templates.append(_template(
        hypothesis_id="nn_mlp_batchnorm_regression",
        name="Batch Normalization MLP Regressor",
        description="Medium MLP regressor utilizing Batch Normalization layers.",
        kind=HypothesisKind.NEURAL_ARCHITECTURE,
        task_types=[TaskType.REGRESSION],
        requires_optional_dependency=True,
        optional_dependencies=["torch"],
        neural_policy=_nn_policy("mlp", "standard", [128, 64, 32], metadata={**mlp_meta, "batch_norm": True}),
        estimated_cost=2.8,
        expected_gain=0.2,
    ))

    templates.append(_template(
        hypothesis_id="nn_mlp_residual_blocks_classification",
        name="Residual MLP Classifier",
        description="Residual connection blocks MLP classifier for deeper feature propagation.",
        kind=HypothesisKind.NEURAL_ARCHITECTURE,
        task_types=[TaskType.BINARY_CLASSIFICATION, TaskType.MULTICLASS_CLASSIFICATION],
        requires_optional_dependency=True,
        optional_dependencies=["torch"],
        neural_policy=_nn_policy("mlp", "standard", [256, 256, 128], metadata={**mlp_meta, "residual": True}),
        estimated_cost=3.5,
        expected_gain=0.26,
    ))

    templates.append(_template(
        hypothesis_id="nn_mlp_residual_blocks_regression",
        name="Residual MLP Regressor",
        description="Residual connection blocks MLP regressor for deeper feature propagation.",
        kind=HypothesisKind.NEURAL_ARCHITECTURE,
        task_types=[TaskType.REGRESSION],
        requires_optional_dependency=True,
        optional_dependencies=["torch"],
        neural_policy=_nn_policy("mlp", "standard", [256, 256, 128], metadata={**mlp_meta, "residual": True}),
        estimated_cost=3.5,
        expected_gain=0.24,
    ))

    templates.append(_template(
        hypothesis_id="nn_mlp_wide_shallow_classification",
        name="Wide Shallow MLP Classifier",
        description="Wide single-hidden-layer MLP classifier (e.g. 512 units).",
        kind=HypothesisKind.NEURAL_ARCHITECTURE,
        task_types=[TaskType.BINARY_CLASSIFICATION, TaskType.MULTICLASS_CLASSIFICATION],
        requires_optional_dependency=True,
        optional_dependencies=["torch"],
        neural_policy=_nn_policy("mlp", "standard", [512], metadata=mlp_meta),
        estimated_cost=2.2,
        expected_gain=0.18,
    ))

    templates.append(_template(
        hypothesis_id="nn_mlp_deep_narrow_classification",
        name="Deep Narrow MLP Classifier",
        description="Deep 5-layer narrow MLP classifier (e.g. 32 units per layer).",
        kind=HypothesisKind.NEURAL_ARCHITECTURE,
        task_types=[TaskType.BINARY_CLASSIFICATION, TaskType.MULTICLASS_CLASSIFICATION],
        requires_optional_dependency=True,
        optional_dependencies=["torch"],
        neural_policy=_nn_policy("mlp", "standard", [32, 32, 32, 32, 32], metadata=mlp_meta),
        estimated_cost=3.0,
        expected_gain=0.21,
    ))

    templates.append(_template(
        hypothesis_id="nn_mlp_deep_narrow_regression",
        name="Deep Narrow MLP Regressor",
        description="Deep 5-layer narrow MLP regressor (e.g. 32 units per layer).",
        kind=HypothesisKind.NEURAL_ARCHITECTURE,
        task_types=[TaskType.REGRESSION],
        requires_optional_dependency=True,
        optional_dependencies=["torch"],
        neural_policy=_nn_policy("mlp", "standard", [32, 32, 32, 32, 32], metadata=mlp_meta),
        estimated_cost=3.0,
        expected_gain=0.19,
    ))

    # ==========================================
    # 2. EMBEDDING-BASED CATEGORICAL NN (6 templates)
    # ==========================================
    templates.append(_template(
        hypothesis_id="nn_entity_embedding_low_cardinality",
        name="Entity Embedding Low Cardinality NN",
        description="Applies low-dimensional category embedding maps for categoricals.",
        kind=HypothesisKind.NEURAL_ARCHITECTURE,
        problem_signals=[ProblemSignal.CATEGORICAL_FEATURES, ProblemSignal.LOW_CARDINALITY],
        requires_optional_dependency=True,
        optional_dependencies=["torch"],
        neural_policy=_nn_policy("embedding_mlp", "standard", [128, 64], metadata={"embedding_dim": 8}),
        estimated_cost=2.8,
        expected_gain=0.25,
    ))

    templates.append(_template(
        hypothesis_id="nn_entity_embedding_high_cardinality",
        name="Entity Embedding High Cardinality NN",
        description="Applies larger embedding spaces for high cardinality categories.",
        kind=HypothesisKind.NEURAL_ARCHITECTURE,
        problem_signals=[ProblemSignal.CATEGORICAL_FEATURES, ProblemSignal.HIGH_CARDINALITY],
        requires_optional_dependency=True,
        optional_dependencies=["torch"],
        neural_policy=_nn_policy("embedding_mlp", "standard", [128, 64], metadata={"embedding_dim": 32}),
        estimated_cost=3.2,
        expected_gain=0.28,
    ))

    templates.append(_template(
        hypothesis_id="nn_entity_embedding_mixed_numeric_categorical",
        name="Entity Embedding Mixed Inputs NN",
        description="Concatenates numeric inputs with learned categorical embeddings.",
        kind=HypothesisKind.NEURAL_ARCHITECTURE,
        problem_signals=[ProblemSignal.CATEGORICAL_FEATURES, ProblemSignal.NUMERIC_FEATURES],
        requires_optional_dependency=True,
        optional_dependencies=["torch"],
        neural_policy=_nn_policy("embedding_mlp", "standard", [128, 64]),
        estimated_cost=3.0,
        expected_gain=0.26,
    ))

    templates.append(_template(
        hypothesis_id="nn_embedding_mlp_dropout_classification",
        name="Embedding MLP Classifier with Dropout",
        description="Category embedding MLP classifier with dropout on continuous/latent layers.",
        kind=HypothesisKind.NEURAL_ARCHITECTURE,
        task_types=[TaskType.BINARY_CLASSIFICATION, TaskType.MULTICLASS_CLASSIFICATION],
        problem_signals=[ProblemSignal.CATEGORICAL_FEATURES],
        requires_optional_dependency=True,
        optional_dependencies=["torch"],
        neural_policy=_nn_policy("embedding_mlp", "standard", [128, 64], metadata={"dropout": 0.3}),
        estimated_cost=3.0,
        expected_gain=0.27,
    ))

    templates.append(_template(
        hypothesis_id="nn_embedding_mlp_dropout_regression",
        name="Embedding MLP Regressor with Dropout",
        description="Category embedding MLP regressor with dropout on continuous/latent layers.",
        kind=HypothesisKind.NEURAL_ARCHITECTURE,
        task_types=[TaskType.REGRESSION],
        problem_signals=[ProblemSignal.CATEGORICAL_FEATURES],
        requires_optional_dependency=True,
        optional_dependencies=["torch"],
        neural_policy=_nn_policy("embedding_mlp", "standard", [128, 64], metadata={"dropout": 0.3}),
        estimated_cost=3.0,
        expected_gain=0.24,
    ))

    templates.append(_template(
        hypothesis_id="nn_embedding_regularized_high_cardinality",
        name="Embedding Regularized High Cardinality NN",
        description="Embedding MLP with weight decay and embedding dropout for high cardinality.",
        kind=HypothesisKind.NEURAL_ARCHITECTURE,
        problem_signals=[ProblemSignal.CATEGORICAL_FEATURES, ProblemSignal.HIGH_CARDINALITY],
        requires_optional_dependency=True,
        optional_dependencies=["torch"],
        neural_policy=_nn_policy("embedding_mlp", "standard", [128, 64], metadata={"weight_decay": 1e-4, "embedding_dropout": 0.1}),
        estimated_cost=3.4,
        expected_gain=0.29,
    ))

    # ==========================================
    # 3. TABNET-STYLE HYPOTHESES (6 templates)
    # ==========================================
    templates.append(_template(
        hypothesis_id="tabnet_light_classification_optional",
        name="TabNet Light Classifier",
        description="Lightweight PyTorch-TabNet model for classification tasks.",
        kind=HypothesisKind.NEURAL_ARCHITECTURE,
        task_types=[TaskType.BINARY_CLASSIFICATION, TaskType.MULTICLASS_CLASSIFICATION],
        requires_optional_dependency=True,
        optional_dependencies=["pytorch_tabnet", "torch"],
        neural_policy=_nn_policy("tabnet", "standard", metadata={"n_d": 8, "n_a": 8, "n_steps": 3}),
        estimated_cost=3.8,
        expected_gain=0.3,
    ))

    templates.append(_template(
        hypothesis_id="tabnet_light_regression_optional",
        name="TabNet Light Regressor",
        description="Lightweight PyTorch-TabNet model for regression tasks.",
        kind=HypothesisKind.NEURAL_ARCHITECTURE,
        task_types=[TaskType.REGRESSION],
        requires_optional_dependency=True,
        optional_dependencies=["pytorch_tabnet", "torch"],
        neural_policy=_nn_policy("tabnet", "standard", metadata={"n_d": 8, "n_a": 8, "n_steps": 3}),
        estimated_cost=3.8,
        expected_gain=0.28,
    ))

    templates.append(_template(
        hypothesis_id="tabnet_regularized_classification_optional",
        name="TabNet Regularized Classifier",
        description="TabNet classifier with high sparsity coefficients.",
        kind=HypothesisKind.NEURAL_ARCHITECTURE,
        task_types=[TaskType.BINARY_CLASSIFICATION, TaskType.MULTICLASS_CLASSIFICATION],
        requires_optional_dependency=True,
        optional_dependencies=["pytorch_tabnet", "torch"],
        neural_policy=_nn_policy("tabnet", "standard", metadata={"n_d": 16, "n_a": 16, "lambda_sparse": 1e-3}),
        estimated_cost=4.2,
        expected_gain=0.33,
    ))

    templates.append(_template(
        hypothesis_id="tabnet_regularized_regression_optional",
        name="TabNet Regularized Regressor",
        description="TabNet regressor with high sparsity coefficients.",
        kind=HypothesisKind.NEURAL_ARCHITECTURE,
        task_types=[TaskType.REGRESSION],
        requires_optional_dependency=True,
        optional_dependencies=["pytorch_tabnet", "torch"],
        neural_policy=_nn_policy("tabnet", "standard", metadata={"n_d": 16, "n_a": 16, "lambda_sparse": 1e-3}),
        estimated_cost=4.2,
        expected_gain=0.3,
    ))

    templates.append(_template(
        hypothesis_id="tabnet_sparse_feature_selection_optional",
        name="TabNet Feature Selection Explorer",
        description="Applies TabNet sparse feature mask layers for active selection feedback.",
        kind=HypothesisKind.NEURAL_ARCHITECTURE,
        requires_optional_dependency=True,
        optional_dependencies=["pytorch_tabnet", "torch"],
        neural_policy=_nn_policy("tabnet", "standard", metadata={"n_steps": 5, "lambda_sparse": 1e-2}),
        estimated_cost=4.5,
        expected_gain=0.32,
    ))

    templates.append(_template(
        hypothesis_id="tabnet_imbalanced_classification_optional",
        name="TabNet Imbalanced Classifier",
        description="TabNet classifier with focal/imbalance metrics active.",
        kind=HypothesisKind.NEURAL_ARCHITECTURE,
        task_types=[TaskType.BINARY_CLASSIFICATION, TaskType.MULTICLASS_CLASSIFICATION],
        problem_signals=[ProblemSignal.CLASS_IMBALANCE],
        requires_optional_dependency=True,
        optional_dependencies=["pytorch_tabnet", "torch"],
        neural_policy=_nn_policy("tabnet", "standard", metadata={"class_weighted": True}),
        estimated_cost=4.0,
        expected_gain=0.32,
    ))

    # ==========================================
    # 4. PYTORCH-TABULAR-STYLE (8 templates)
    # ==========================================
    templates.append(_template(
        hypothesis_id="pytorch_tabular_category_embedding_classification_optional",
        name="PyTorch Tabular Category Embedding Classifier",
        description="Category embedding model from pytorch_tabular adapter registry.",
        kind=HypothesisKind.NEURAL_ARCHITECTURE,
        task_types=[TaskType.BINARY_CLASSIFICATION, TaskType.MULTICLASS_CLASSIFICATION],
        requires_optional_dependency=True,
        optional_dependencies=["pytorch_tabular", "torch"],
        neural_policy=_nn_policy("embedding_mlp", "standard", adapter_type="pytorch_tabular"),
        estimated_cost=3.5,
        expected_gain=0.32,
    ))

    templates.append(_template(
        hypothesis_id="pytorch_tabular_category_embedding_regression_optional",
        name="PyTorch Tabular Category Embedding Regressor",
        description="Category embedding model from pytorch_tabular adapter registry.",
        kind=HypothesisKind.NEURAL_ARCHITECTURE,
        task_types=[TaskType.REGRESSION],
        requires_optional_dependency=True,
        optional_dependencies=["pytorch_tabular", "torch"],
        neural_policy=_nn_policy("embedding_mlp", "standard", adapter_type="pytorch_tabular"),
        estimated_cost=3.5,
        expected_gain=0.3,
    ))

    templates.append(_template(
        hypothesis_id="pytorch_tabular_node_classification_optional",
        name="PyTorch Tabular NODE Classifier",
        description="Neural Oblivious Decision Ensembles (NODE) adapter model. Heavy compute.",
        kind=HypothesisKind.NEURAL_ARCHITECTURE,
        task_types=[TaskType.BINARY_CLASSIFICATION, TaskType.MULTICLASS_CLASSIFICATION],
        requires_optional_dependency=True,
        optional_dependencies=["pytorch_tabular", "torch"],
        neural_policy=_nn_policy("tabnet", "standard", adapter_type="pytorch_tabular", metadata={"model": "NODE"}),
        estimated_cost=5.0,
        expected_gain=0.36,
    ))

    templates.append(_template(
        hypothesis_id="pytorch_tabular_node_regression_optional",
        name="PyTorch Tabular NODE Regressor",
        description="Neural Oblivious Decision Ensembles (NODE) adapter model. Heavy compute.",
        kind=HypothesisKind.NEURAL_ARCHITECTURE,
        task_types=[TaskType.REGRESSION],
        requires_optional_dependency=True,
        optional_dependencies=["pytorch_tabular", "torch"],
        neural_policy=_nn_policy("tabnet", "standard", adapter_type="pytorch_tabular", metadata={"model": "NODE"}),
        estimated_cost=5.0,
        expected_gain=0.34,
    ))

    templates.append(_template(
        hypothesis_id="pytorch_tabular_tabtransformer_classification_optional",
        name="PyTorch Tabular TabTransformer Classifier",
        description="TabTransformer adapter model for classification tasks.",
        kind=HypothesisKind.NEURAL_ARCHITECTURE,
        task_types=[TaskType.BINARY_CLASSIFICATION, TaskType.MULTICLASS_CLASSIFICATION],
        requires_optional_dependency=True,
        optional_dependencies=["pytorch_tabular", "torch"],
        neural_policy=_nn_policy("ft_transformer", "standard", adapter_type="pytorch_tabular", metadata={"model": "TabTransformer"}),
        estimated_cost=4.5,
        expected_gain=0.34,
    ))

    templates.append(_template(
        hypothesis_id="pytorch_tabular_tabtransformer_regression_optional",
        name="PyTorch Tabular TabTransformer Regressor",
        description="TabTransformer adapter model for regression tasks.",
        kind=HypothesisKind.NEURAL_ARCHITECTURE,
        task_types=[TaskType.REGRESSION],
        requires_optional_dependency=True,
        optional_dependencies=["pytorch_tabular", "torch"],
        neural_policy=_nn_policy("ft_transformer", "standard", adapter_type="pytorch_tabular", metadata={"model": "TabTransformer"}),
        estimated_cost=4.5,
        expected_gain=0.32,
    ))

    templates.append(_template(
        hypothesis_id="pytorch_tabular_ft_transformer_classification_optional",
        name="PyTorch Tabular FT-Transformer Classifier",
        description="FT-Transformer adapter model for classification tasks.",
        kind=HypothesisKind.NEURAL_ARCHITECTURE,
        task_types=[TaskType.BINARY_CLASSIFICATION, TaskType.MULTICLASS_CLASSIFICATION],
        requires_optional_dependency=True,
        optional_dependencies=["pytorch_tabular", "torch"],
        neural_policy=_nn_policy("ft_transformer", "standard", adapter_type="pytorch_tabular", metadata={"model": "FTTransformer"}),
        estimated_cost=5.0,
        expected_gain=0.38,
    ))

    templates.append(_template(
        hypothesis_id="pytorch_tabular_ft_transformer_regression_optional",
        name="PyTorch Tabular FT-Transformer Regressor",
        description="FT-Transformer adapter model for regression tasks.",
        kind=HypothesisKind.NEURAL_ARCHITECTURE,
        task_types=[TaskType.REGRESSION],
        requires_optional_dependency=True,
        optional_dependencies=["pytorch_tabular", "torch"],
        neural_policy=_nn_policy("ft_transformer", "standard", adapter_type="pytorch_tabular", metadata={"model": "FTTransformer"}),
        estimated_cost=5.0,
        expected_gain=0.35,
    ))

    # ==========================================
    # 5. FT-TRANSFORMER / SAINT-STYLE (7 templates)
    # ==========================================
    templates.append(_template(
        hypothesis_id="ft_transformer_light_classification_optional",
        name="FT-Transformer Light Classifier",
        description="Lightweight feature tokenizer transformer classifier.",
        kind=HypothesisKind.NEURAL_ARCHITECTURE,
        task_types=[TaskType.BINARY_CLASSIFICATION, TaskType.MULTICLASS_CLASSIFICATION],
        requires_optional_dependency=True,
        optional_dependencies=["torch"],
        neural_policy=_nn_policy("ft_transformer", "standard", metadata={"n_blocks": 2, "d_token": 32, "n_heads": 4}),
        estimated_cost=4.5,
        expected_gain=0.36,
    ))

    templates.append(_template(
        hypothesis_id="ft_transformer_light_regression_optional",
        name="FT-Transformer Light Regressor",
        description="Lightweight feature tokenizer transformer regressor.",
        kind=HypothesisKind.NEURAL_ARCHITECTURE,
        task_types=[TaskType.REGRESSION],
        requires_optional_dependency=True,
        optional_dependencies=["torch"],
        neural_policy=_nn_policy("ft_transformer", "standard", metadata={"n_blocks": 2, "d_token": 32, "n_heads": 4}),
        estimated_cost=4.5,
        expected_gain=0.34,
    ))

    templates.append(_template(
        hypothesis_id="ft_transformer_regularized_classification_optional",
        name="FT-Transformer Regularized Classifier",
        description="FT-Transformer with high dropout and weight decay rules.",
        kind=HypothesisKind.NEURAL_ARCHITECTURE,
        task_types=[TaskType.BINARY_CLASSIFICATION, TaskType.MULTICLASS_CLASSIFICATION],
        requires_optional_dependency=True,
        optional_dependencies=["torch"],
        neural_policy=_nn_policy("ft_transformer", "standard", metadata={"n_blocks": 3, "dropout": 0.3, "weight_decay": 1e-4}),
        estimated_cost=5.0,
        expected_gain=0.38,
    ))

    templates.append(_template(
        hypothesis_id="tabtransformer_light_classification_optional",
        name="TabTransformer Light Classifier",
        description="Self-attention over categorical fields, concatenated with numeric inputs.",
        kind=HypothesisKind.NEURAL_ARCHITECTURE,
        task_types=[TaskType.BINARY_CLASSIFICATION, TaskType.MULTICLASS_CLASSIFICATION],
        problem_signals=[ProblemSignal.CATEGORICAL_FEATURES],
        requires_optional_dependency=True,
        optional_dependencies=["torch"],
        neural_policy=_nn_policy("ft_transformer", "standard", metadata={"model_type": "tabtransformer", "n_heads": 4}),
        estimated_cost=4.2,
        expected_gain=0.33,
    ))

    templates.append(_template(
        hypothesis_id="tabtransformer_mixed_cardinality_optional",
        name="TabTransformer Mixed Cardinality",
        description="TabTransformer tuned for mixed low/high cardinality targets.",
        kind=HypothesisKind.NEURAL_ARCHITECTURE,
        problem_signals=[ProblemSignal.CATEGORICAL_FEATURES, ProblemSignal.HIGH_CARDINALITY],
        requires_optional_dependency=True,
        optional_dependencies=["torch"],
        neural_policy=_nn_policy("ft_transformer", "standard", metadata={"model_type": "tabtransformer", "embedding_dropout": 0.1}),
        estimated_cost=4.6,
        expected_gain=0.35,
    ))

    templates.append(_template(
        hypothesis_id="saint_style_attention_classification_inspiration",
        name="SAINT-Style Attention Classifier",
        description="Self-attention and inter-sample attention classifier. High cost/risk.",
        kind=HypothesisKind.NEURAL_ARCHITECTURE,
        task_types=[TaskType.BINARY_CLASSIFICATION, TaskType.MULTICLASS_CLASSIFICATION],
        requires_optional_dependency=True,
        optional_dependencies=["torch"],
        neural_policy=_nn_policy("ft_transformer", "standard", metadata={"model_type": "saint", "inter_sample_attention": True}),
        estimated_cost=6.5,
        expected_gain=0.4,
        risk_level="high",
    ))

    templates.append(_template(
        hypothesis_id="saint_style_attention_regression_inspiration",
        name="SAINT-Style Attention Regressor",
        description="Self-attention and inter-sample attention regressor. High cost/risk.",
        kind=HypothesisKind.NEURAL_ARCHITECTURE,
        task_types=[TaskType.REGRESSION],
        requires_optional_dependency=True,
        optional_dependencies=["torch"],
        neural_policy=_nn_policy("ft_transformer", "standard", metadata={"model_type": "saint", "inter_sample_attention": True}),
        estimated_cost=6.5,
        expected_gain=0.38,
        risk_level="high",
    ))

    # ==========================================
    # 6. NEURAL TRAINING STRATEGY (10 templates)
    # ==========================================
    templates.append(_template(
        hypothesis_id="nn_training_adamw_cosine_schedule",
        name="AdamW Cosine Annealing Strategy",
        description="Applies AdamW optimizer combined with a cosine learning rate scheduler.",
        kind=HypothesisKind.NEURAL_TRAINING,
        neural_policy=_nn_policy("none", "cosine_annealing", metadata={"optimizer": "adamw"}),
        estimated_cost=1.5,
        expected_gain=0.1,
    ))

    templates.append(_template(
        hypothesis_id="nn_training_adam_reduce_on_plateau",
        name="Adam ReduceLROnPlateau Strategy",
        description="Applies Adam optimizer and decreases LR on validation plateau events.",
        kind=HypothesisKind.NEURAL_TRAINING,
        neural_policy=_nn_policy("none", "reduce_on_plateau", metadata={"optimizer": "adam"}),
        estimated_cost=1.6,
        expected_gain=0.12,
    ))

    templates.append(_template(
        hypothesis_id="nn_training_sgd_momentum_optional",
        name="SGD Momentum Learning Rate Strategy",
        description="Applies classical SGD with momentum=0.9 and decay.",
        kind=HypothesisKind.NEURAL_TRAINING,
        neural_policy=_nn_policy("none", "standard", metadata={"optimizer": "sgd", "momentum": 0.9}),
        estimated_cost=1.5,
        expected_gain=0.08,
    ))

    templates.append(_template(
        hypothesis_id="nn_training_early_stopping_strict",
        name="Strict Early Stopping Policy",
        description="Stops training early if validation loss fails to improve for 5 epochs.",
        kind=HypothesisKind.NEURAL_TRAINING,
        neural_policy=_nn_policy("none", "standard", metadata={"patience": 5}),
        estimated_cost=1.0,
        expected_gain=0.05,
    ))

    templates.append(_template(
        hypothesis_id="nn_training_small_batch_regularized",
        name="Small Batch Training Regularized",
        description="Trains with batch size 32 for noisy, highly-regularized gradient steps.",
        kind=HypothesisKind.NEURAL_TRAINING,
        neural_policy=_nn_policy("none", "standard", metadata={"batch_size": 32}),
        estimated_cost=2.2,
        expected_gain=0.12,
    ))

    templates.append(_template(
        hypothesis_id="nn_training_large_batch_fast",
        name="Large Batch Fast Training",
        description="Trains with batch size 256 or 512 for fast epoch computation.",
        kind=HypothesisKind.NEURAL_TRAINING,
        neural_policy=_nn_policy("none", "standard", metadata={"batch_size": 256}),
        estimated_cost=1.2,
        expected_gain=0.08,
    ))

    templates.append(_template(
        hypothesis_id="nn_training_weight_decay_strong",
        name="Strong Weight Decay Regularization",
        description="Applies high weight decay (e.g. 1e-2) to penalize large weights.",
        kind=HypothesisKind.NEURAL_TRAINING,
        neural_policy=_nn_policy("none", "standard", metadata={"weight_decay": 1e-2}),
        estimated_cost=1.2,
        expected_gain=0.1,
    ))

    templates.append(_template(
        hypothesis_id="nn_training_dropout_strong",
        name="Strong Hidden Layer Dropout",
        description="Sets dropout probability to 0.4 on all dense hidden units.",
        kind=HypothesisKind.NEURAL_TRAINING,
        neural_policy=_nn_policy("none", "standard", metadata={"dropout": 0.4}),
        estimated_cost=1.2,
        expected_gain=0.1,
    ))

    templates.append(_template(
        hypothesis_id="nn_training_class_weighted_imbalance",
        name="Class Weighted Neural Loss",
        description="Computes custom CrossEntropy/BCE weights based on batch label proportions.",
        kind=HypothesisKind.NEURAL_TRAINING,
        task_types=[TaskType.BINARY_CLASSIFICATION, TaskType.MULTICLASS_CLASSIFICATION],
        problem_signals=[ProblemSignal.CLASS_IMBALANCE],
        neural_policy=_nn_policy("none", "standard", metadata={"class_weight": "balanced"}),
        estimated_cost=1.4,
        expected_gain=0.15,
    ))

    templates.append(_template(
        hypothesis_id="nn_training_focal_loss_imbalance_optional",
        name="Focal Loss Training Strategy",
        description="Applies Sigmoid Focal Loss to focus on hard misclassified negative targets.",
        kind=HypothesisKind.NEURAL_TRAINING,
        task_types=[TaskType.BINARY_CLASSIFICATION, TaskType.MULTICLASS_CLASSIFICATION],
        problem_signals=[ProblemSignal.CLASS_IMBALANCE],
        neural_policy=_nn_policy("none", "standard", metadata={"loss_fn": "focal_loss"}),
        estimated_cost=1.8,
        expected_gain=0.18,
    ))

    # ==========================================
    # 7. CUSTOM NN ARCHITECTURE (10 templates)
    # ==========================================
    templates.append(_template(
        hypothesis_id="custom_nn_numeric_only_small",
        name="Custom Numeric-Only Dense Net",
        description="Builds simple dense layer networks excluding categorical logic.",
        kind=HypothesisKind.NEURAL_ARCHITECTURE,
        problem_signals=[ProblemSignal.NUMERIC_FEATURES],
        neural_policy=_nn_policy("custom_generated", "standard", metadata={"dense_only": True}),
        estimated_cost=2.0,
        expected_gain=0.12,
    ))

    templates.append(_template(
        hypothesis_id="custom_nn_mixed_inputs_embeddings",
        name="Custom Embeddings Dense Net",
        description="Generates custom architecture concatenating continuous and embedding networks.",
        kind=HypothesisKind.NEURAL_ARCHITECTURE,
        problem_signals=[ProblemSignal.CATEGORICAL_FEATURES, ProblemSignal.NUMERIC_FEATURES],
        neural_policy=_nn_policy("custom_generated", "standard", metadata={"has_embeddings": True}),
        estimated_cost=3.2,
        expected_gain=0.26,
    ))

    templates.append(_template(
        hypothesis_id="custom_nn_high_dimensional_sparse",
        name="Custom Sparse High-Dim Net",
        description="Creates wide initial layer with sparse dropout constraints.",
        kind=HypothesisKind.NEURAL_ARCHITECTURE,
        problem_signals=[ProblemSignal.HIGH_DIMENSIONALITY],
        neural_policy=_nn_policy("custom_generated", "standard", metadata={"wide_sparse": True}),
        estimated_cost=3.6,
        expected_gain=0.28,
    ))

    templates.append(_template(
        hypothesis_id="custom_nn_many_features_bottleneck",
        name="Custom Bottleneck Feature Compression Net",
        description="Forces narrow bottleneck middle layer to compress massive feature counts.",
        kind=HypothesisKind.NEURAL_ARCHITECTURE,
        problem_signals=[ProblemSignal.MANY_FEATURES],
        neural_policy=_nn_policy("custom_generated", "standard", metadata={"bottleneck": True}),
        estimated_cost=3.2,
        expected_gain=0.25,
    ))

    templates.append(_template(
        hypothesis_id="custom_nn_small_dataset_regularized",
        name="Custom Small Dataset Regularized Net",
        description="Small architecture with high weight decay, dropout, and batch norm.",
        kind=HypothesisKind.NEURAL_ARCHITECTURE,
        problem_signals=[ProblemSignal.SMALL_DATASET],
        neural_policy=_nn_policy("custom_generated", "standard", metadata={"high_regularization": True}),
        estimated_cost=2.2,
        expected_gain=0.18,
    ))

    templates.append(_template(
        hypothesis_id="custom_nn_large_dataset_deeper",
        name="Custom Deep Large Dataset Net",
        description="Deep custom residual network designed for datasets with >100k rows.",
        kind=HypothesisKind.NEURAL_ARCHITECTURE,
        problem_signals=[ProblemSignal.LARGE_DATASET],
        neural_policy=_nn_policy("custom_generated", "standard", metadata={"deep_residual": True}),
        estimated_cost=4.5,
        expected_gain=0.35,
    ))

    templates.append(_template(
        hypothesis_id="custom_nn_imbalanced_classifier",
        name="Custom Imbalanced Classifier Net",
        description="Sets custom classification head outputs calibrated for imbalance.",
        kind=HypothesisKind.NEURAL_ARCHITECTURE,
        task_types=[TaskType.BINARY_CLASSIFICATION, TaskType.MULTICLASS_CLASSIFICATION],
        problem_signals=[ProblemSignal.CLASS_IMBALANCE],
        neural_policy=_nn_policy("custom_generated", "standard", metadata={"imbalance_head": True}),
        estimated_cost=3.0,
        expected_gain=0.24,
    ))

    templates.append(_template(
        hypothesis_id="custom_nn_regression_robust_loss",
        name="Custom Robust Loss Regressor Net",
        description="Applies Huber or L1 loss in regressor network to handle target outliers.",
        kind=HypothesisKind.NEURAL_ARCHITECTURE,
        task_types=[TaskType.REGRESSION],
        problem_signals=[ProblemSignal.OUTLIERS],
        neural_policy=_nn_policy("custom_generated", "standard", metadata={"robust_loss": True}),
        estimated_cost=3.0,
        expected_gain=0.22,
    ))

    templates.append(_template(
        hypothesis_id="custom_nn_auto_width_depth_from_profile",
        name="Profile-Driven Dense Net",
        description="Automatically configures layer width and depth based on numeric shape profile.",
        kind=HypothesisKind.NEURAL_ARCHITECTURE,
        neural_policy=_nn_policy("custom_generated", "standard", metadata={"auto_scale": True}),
        estimated_cost=3.5,
        expected_gain=0.28,
    ))

    templates.append(_template(
        hypothesis_id="custom_nn_residual_mlp_from_profile",
        name="Profile-Driven Residual Net",
        description="Automatically configures residual connection networks based on profile.",
        kind=HypothesisKind.NEURAL_ARCHITECTURE,
        neural_policy=_nn_policy("custom_generated", "standard", metadata={"auto_residual": True}),
        estimated_cost=4.0,
        expected_gain=0.3,
    ))

    # ==========================================
    # 8. ADVANCED HPO / TUNING (7 templates)
    # ==========================================
    nn_optuna_grid = {
        "strategy": "nn_optuna_bounded",
        "max_trials": 8,
        "time_budget_seconds": 300,
        "params": {
            "learning_rate": {"type": "float_log", "low": 1e-4, "high": 3e-3},
            "dropout": {"type": "choice", "values": [0.1, 0.2, 0.3, 0.5]},
            "hidden_units": {"type": "choice", "values": [64, 128, 256]},
            "num_layers": {"type": "choice", "values": [1, 2, 3]},
        }
    }
    nn_random_grid = {
        "strategy": "nn_random_search",
        "max_trials": 6,
        "params": {
            "learning_rate": {"type": "choice", "values": [1e-3, 5e-4]},
            "dropout": {"type": "choice", "values": [0.1, 0.2]},
        }
    }

    templates.append(_template(
        hypothesis_id="nn_optuna_bounded_mlp_classification",
        name="Optuna Bounded MLP Classifier Tuning",
        description="Bayesian optimization search over MLP layer architecture and learning rates.",
        kind=HypothesisKind.HPO_SPACE,
        task_types=[TaskType.BINARY_CLASSIFICATION, TaskType.MULTICLASS_CLASSIFICATION],
        requires_optional_dependency=True,
        optional_dependencies=["optuna", "torch"],
        hpo_space=_hpo_space("nn_optuna", "nn_optuna_bounded", nn_optuna_grid),
        estimated_cost=5.0,
        expected_gain=0.35,
    ))

    templates.append(_template(
        hypothesis_id="nn_optuna_bounded_mlp_regression",
        name="Optuna Bounded MLP Regressor Tuning",
        description="Bayesian optimization search over MLP layer architecture and learning rates.",
        kind=HypothesisKind.HPO_SPACE,
        task_types=[TaskType.REGRESSION],
        requires_optional_dependency=True,
        optional_dependencies=["optuna", "torch"],
        hpo_space=_hpo_space("nn_optuna", "nn_optuna_bounded", nn_optuna_grid),
        estimated_cost=5.0,
        expected_gain=0.32,
    ))

    templates.append(_template(
        hypothesis_id="nn_optuna_bounded_embedding_mlp",
        name="Optuna Bounded Embedding MLP Tuning",
        description="Bayesian optimization search over category embedding sizes and dense layers.",
        kind=HypothesisKind.HPO_SPACE,
        requires_optional_dependency=True,
        optional_dependencies=["optuna", "torch"],
        hpo_space=_hpo_space("nn_optuna_embedding", "nn_optuna_bounded", nn_optuna_grid),
        estimated_cost=5.5,
        expected_gain=0.38,
    ))

    templates.append(_template(
        hypothesis_id="nn_random_search_small_budget",
        name="Neural Random Search Small Budget",
        description="Fast time-bounded random exploration over learning rate bounds.",
        kind=HypothesisKind.HPO_SPACE,
        requires_optional_dependency=True,
        optional_dependencies=["torch"],
        hpo_space=_hpo_space("nn_random", "nn_random_search", nn_random_grid),
        estimated_cost=3.0,
        expected_gain=0.25,
    ))

    templates.append(_template(
        hypothesis_id="nn_successive_halving_optional",
        name="Asynchronous Successive Halving",
        description="Early pruning scheduler (SHA) to stop underperforming trials quickly.",
        kind=HypothesisKind.HPO_SPACE,
        requires_optional_dependency=True,
        optional_dependencies=["optuna", "torch"],
        hpo_space=_hpo_space("nn_sha", "successive_halving_optional", {}),
        estimated_cost=4.0,
        expected_gain=0.3,
    ))

    templates.append(_template(
        hypothesis_id="nn_lr_range_test_optional",
        name="Learning Rate Range Finder",
        description="Finds optimum initial learning rate by executing short validation run steps.",
        kind=HypothesisKind.HPO_SPACE,
        requires_optional_dependency=True,
        optional_dependencies=["torch"],
        estimated_cost=2.5,
        expected_gain=0.2,
    ))

    templates.append(_template(
        hypothesis_id="nn_seed_stability_check_top_candidate",
        name="Seed Stability Validation Check",
        description="Re-evaluates the absolute best neural candidates over 3 different random seeds.",
        kind=HypothesisKind.HPO_SPACE,
        requires_optional_dependency=True,
        optional_dependencies=["torch"],
        estimated_cost=4.5,
        expected_gain=0.1,
    ))

    # ==========================================
    # 9. ENSEMBLE / DISTILLATION (6 templates)
    # ==========================================
    templates.append(_template(
        hypothesis_id="stage3_blend_best_classical_with_nn_classification",
        name="Blend Best Classical with NN Classification",
        description="Combines predictions of the top classical tree model and neural network.",
        kind=HypothesisKind.ENSEMBLE,
        task_types=[TaskType.BINARY_CLASSIFICATION, TaskType.MULTICLASS_CLASSIFICATION],
        ensemble=EnsembleStrategy.VOTING,
        estimated_cost=3.5,
        expected_gain=0.28,
    ))

    templates.append(_template(
        hypothesis_id="stage3_blend_best_classical_with_nn_regression",
        name="Blend Best Classical with NN Regression",
        description="Combines predictions of the top classical tree model and neural network.",
        kind=HypothesisKind.ENSEMBLE,
        task_types=[TaskType.REGRESSION],
        ensemble=EnsembleStrategy.VOTING,
        estimated_cost=3.5,
        expected_gain=0.26,
    ))

    templates.append(_template(
        hypothesis_id="stage3_stack_classical_plus_nn_linear_meta",
        name="Stack Classical + NN with Linear Meta",
        description="Stacks classical tree predictions with continuous neural inputs.",
        kind=HypothesisKind.ENSEMBLE,
        ensemble=EnsembleStrategy.STACKING,
        estimated_cost=4.2,
        expected_gain=0.32,
    ))

    templates.append(_template(
        hypothesis_id="stage3_distill_ensemble_to_fast_model_optional",
        name="Neural Ensemble Distillation",
        description="Distills complex neural ensembles into a lightweight model. Inspiration only.",
        kind=HypothesisKind.ENSEMBLE,
        estimated_cost=5.0,
        expected_gain=0.2,
    ))

    templates.append(_template(
        hypothesis_id="stage3_nn_snapshot_ensemble_optional",
        name="Snapshot Ensemble Strategy",
        description="Saves and averages weights from cyclic learning rate cosine minimum points.",
        kind=HypothesisKind.ENSEMBLE,
        requires_optional_dependency=True,
        optional_dependencies=["torch"],
        estimated_cost=4.0,
        expected_gain=0.25,
    ))

    templates.append(_template(
        hypothesis_id="stage3_neural_bagging_optional",
        name="Neural Bagging Ensemble",
        description="Trains 3 MLPs over bootstrap partitions of validation dataset sets.",
        kind=HypothesisKind.ENSEMBLE,
        requires_optional_dependency=True,
        optional_dependencies=["torch"],
        estimated_cost=5.5,
        expected_gain=0.3,
    ))

    # ==========================================
    # 10. FALLBACK / FAILURE HANDLING (6 templates)
    # ==========================================
    templates.append(_template(
        hypothesis_id="stage3_report_nn_dependency_unavailable",
        name="Report NN Dependency Unavailable",
        description="Decision path recommended if torch/cuda packages are missing.",
        kind=HypothesisKind.STAGE_3_ADVANCED,
        estimated_cost=0.5,
        expected_gain=0.0,
    ))

    templates.append(_template(
        hypothesis_id="stage3_skip_nn_small_data_high_overfit_risk",
        name="Skip NN Small Dataset Overfit Risk",
        description="Skips NN runs if row counts are below threshold (e.g. 500 rows).",
        kind=HypothesisKind.STAGE_3_ADVANCED,
        problem_signals=[ProblemSignal.SMALL_DATASET],
        estimated_cost=0.5,
        expected_gain=0.0,
        recommended_if=["small_dataset"],
    ))

    templates.append(_template(
        hypothesis_id="stage3_skip_attention_low_budget",
        name="Skip Attention Models Low Budget",
        description="Skips heavy transformer neural models under restrictive time budgets.",
        kind=HypothesisKind.STAGE_3_ADVANCED,
        estimated_cost=0.5,
        expected_gain=0.0,
    ))

    templates.append(_template(
        hypothesis_id="stage3_fallback_stronger_classical_hpo",
        name="Fallback Stronger Classical HPO",
        description="Abandons neural training to reinvest budget in additional classical HPO rounds.",
        kind=HypothesisKind.STAGE_3_ADVANCED,
        estimated_cost=0.8,
        expected_gain=0.15,
    ))

    templates.append(_template(
        hypothesis_id="stage3_fallback_safe_ensemble_only",
        name="Fallback Safe Classical Ensemble",
        description="Skips neural networks, focuses Stage 3 entirely on classical stacking models.",
        kind=HypothesisKind.STAGE_3_ADVANCED,
        estimated_cost=1.0,
        expected_gain=0.2,
    ))

    templates.append(_template(
        hypothesis_id="stage3_stop_unrealistic_target_report",
        name="Stop Run on Unrealistic Target Report",
        description="Safety route flag indicating suspicious target columns or leakage.",
        kind=HypothesisKind.STAGE_3_ADVANCED,
        problem_signals=[ProblemSignal.LEAKAGE_RISK],
        estimated_cost=0.5,
        expected_gain=0.0,
        recommended_if=["leakage_risk"],
    ))

    # Verification checks
    _validate_unique_ids(templates)
    for t in templates:
        w = validate_template_safety(t)
        if w:
            raise ValueError(f"Template safety check failed for {t.hypothesis_id}: {w}")

    return templates


def get_neural_stage3_hypothesis_catalog() -> list[HypothesisTemplate]:
    return build_neural_stage3_hypotheses()


def summarize_neural_stage3_catalog() -> dict[str, Any]:
    templates = build_neural_stage3_hypotheses()
    return _safe_catalog_summary(templates)


def export_neural_stage3_catalog_json(output_path: str | Path) -> Path:
    templates = build_neural_stage3_hypotheses()
    serializable = [t.to_dict() for t in templates]
    p = Path(output_path)
    p.parent.mkdir(parents=True, exist_ok=True)
    with open(p, "w", encoding="utf-8") as f:
        json.dump(serializable, f, indent=2)
    return p
