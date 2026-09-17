"""
Schema-Drift Regression Guard Test

Asserts that every field defined in PlanSchemaV2 is explicitly referenced in
SherlockLeadAgent synthesis prompt / response schema, preventing silent prompt-schema drift.
"""

from __future__ import annotations

import inspect
from backend.brain.v5.plan_schema import PlanSchemaV2
from backend.brain.v5.stage1_data_council import (
    AugmentationAgent,
    BalanceAgent,
    DomainPhysicsAgent,
    FeatureEngineerAgent,
    QualityAgent,
    SherlockLeadAgent,
)


def test_planschema_v2_fields_referenced_in_sherlock_prompt() -> None:
    """Verify that all LLM-configurable PlanSchemaV2 fields are referenced in SherlockLeadAgent instructions."""
    # Python-computed metadata fields injected post-synthesis
    python_computed_fields = {
        "schema_version",
        "numeric_cols",
        "categorical_cols",
        "skewed_cols",
        "max_categorical_cardinality",
        "auto_corrections",
    }
    
    # Get all non-internal field names from PlanSchemaV2
    all_schema_fields = set(PlanSchemaV2.model_fields.keys())
    llm_configurable_fields = all_schema_fields - python_computed_fields
    
    # Get source code of SherlockLeadAgent.synthesise
    source = inspect.getsource(SherlockLeadAgent.synthesise)
    
    missing_fields: list[str] = []
    for field_name in llm_configurable_fields:
        if field_name not in source:
            missing_fields.append(field_name)

    assert not missing_fields, (
        f"The following PlanSchemaV2 fields are missing from SherlockLeadAgent.synthesise prompt/schema: {missing_fields}"
    )


def test_specialist_agents_schema_fields_coverage() -> None:
    """Verify that specialist agents explicitly reference their designated PlanSchemaV2 fields in prompt/schema."""
    agent_field_map = {
        AugmentationAgent.propose: ["augmentation_strategy", "augmentation_multiplier", "mixup_alpha"],
        BalanceAgent.propose: ["balancing", "smote_k", "use_class_weight"],
        FeatureEngineerAgent.propose: ["polynomial", "pca_components", "log_transform_cols"],
        QualityAgent.analyse: ["drop_features"],
        DomainPhysicsAgent.analyse: ["proposed_formulas"],
    }

    for method, expected_fields in agent_field_map.items():
        source = inspect.getsource(method)
        missing = [f for f in expected_fields if f not in source]
        assert not missing, (
            f"Specialist method {method.__name__} is missing fields in prompt/schema: {missing}"
        )
