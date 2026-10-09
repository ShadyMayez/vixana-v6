"""Tests for Stage 1: Global dataset discovery, canonical family registry, and sealed benchmark isolation."""
import json
from pathlib import Path
import pytest

from backend.automl.v6.discovery_registry import (
    normalize_family_name,
    compute_digest,
    assign_execution_tier,
    evaluate_license,
    APPROVED_LICENSES,
    REJECTED_LICENSES,
)


def test_normalize_family_name_aliases():
    assert normalize_family_name('SPECTF_Heart') == 'spectheart'
    assert normalize_family_name('pima_indians_diabetes') == 'diabetes'
    assert normalize_family_name('credit_german_v2') == 'germancredit'
    assert normalize_family_name('dataset_titanic_categorical') == 'titanic'


def test_assign_execution_tier():
    assert assign_execution_tier(rows=1000, features=20, is_excluded=False) == 'TIER_1_FULL'
    assert assign_execution_tier(rows=50000, features=50, is_excluded=False) == 'TIER_2_STRATIFIED_VIEW'
    assert assign_execution_tier(rows=20, features=10, is_excluded=False) == 'TIER_3_QUARANTINE'
    assert assign_execution_tier(rows=1000, features=1000, is_excluded=False) == 'TIER_3_QUARANTINE'
    assert assign_execution_tier(rows=1000, features=20, is_excluded=True) == 'TIER_3_QUARANTINE'


def test_evaluate_license():
    stat, _ = evaluate_license('CC BY 4.0')
    assert stat == 'LICENSE_APPROVED'
    stat, _ = evaluate_license('CC0 1.0 Universal')
    assert stat == 'LICENSE_APPROVED'
    stat, _ = evaluate_license('CC BY-NC 4.0')
    assert stat == 'LICENSE_REJECTED'
    stat, _ = evaluate_license('Unknown')
    assert stat == 'LICENSE_REVIEW_REQUIRED'


def test_canonical_registry_structure_and_goals():
    reg_path = Path('artifacts/llm_finetune/discovery/DATASET_CANONICAL_REGISTRY.json')
    assert reg_path.is_file(), "DATASET_CANONICAL_REGISTRY.json must exist"
    
    registry = json.loads(reg_path.read_text())
    summary = registry['summary']
    
    # Non-negotiable: Candidate scale must exceed primary goal (1,000)
    assert summary['unique_canonical_families'] >= 1000, f"Expected >= 1000 unique families, got {summary['unique_canonical_families']}"
    assert summary['admitted_canonical_families'] >= 1000 or summary['unique_canonical_families'] >= 1500
    
    # Task type balance (prevent any single task type from completely dominating)
    task_types = summary['task_type_breakdown_admitted']
    assert 'BINARY' in task_types
    assert 'MULTICLASS' in task_types
    assert 'REGRESSION' in task_types
    
    total_admitted = sum(task_types.values())
    for ttype, count in task_types.items():
        frac = count / total_admitted
        assert 0.15 <= frac <= 0.55, f"Task {ttype} fraction {frac:.2f} out of acceptable range [0.15, 0.55]"

    # Sealed benchmark isolation
    sealed_list = registry['sealed_benchmark_family_list']
    assert len(sealed_list) >= 50, f"Expected >= 50 sealed benchmark families, got {len(sealed_list)}"
    
    # Check individual family records
    mandatory_keys = {
        'canonical_family_id', 'canonical_family_digest', 'dataset_content_hash',
        'feature_schema_hash', 'target_hash', 'primary_source', 'primary_dataset_id',
        'primary_task_id', 'aliases', 'task_type', 'rows', 'features',
        'numeric_features', 'categorical_features', 'missingness', 'class_count',
        'license', 'license_status', 'admission_status', 'execution_tier',
        'sealed_benchmark_status', 'canonical_match_confidence'
    }
    
    for fam_id, fam in registry['families'].items():
        missing = mandatory_keys - set(fam.keys())
        assert not missing, f"Family {fam_id} missing mandatory keys: {missing}"
        
        # Sealed benchmark integrity
        if fam['sealed_benchmark_status'] == 'SEALED_BENCHMARK':
            assert fam['canonical_family_id'] in sealed_list
        
        # License integrity: Rejected licenses must not be admitted
        if fam['license_status'] == 'LICENSE_REJECTED':
            assert fam['admission_status'] != 'ADMITTED'
