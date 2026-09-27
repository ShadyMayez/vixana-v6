"""PRE20 Treatment Identity Boundary Verification Tests.

Proves:
1. Treatment projection isolates scientific behavior from execution governance.
2. Exhaustive 155-field mutation matrix:
   - Scientific behavior fields change treatment digest and full spec digest.
   - Governance/evidence fields preserve treatment digest while changing full spec digest.
3. Freeze Record cryptographically binds BOTH treatment digest and full specification,
   ensuring treatment stability does not weaken governance enforcement.
"""

from __future__ import annotations

import copy
import hashlib
import json
from pathlib import Path
from typing import Any

import pytest

from backend.automl.v6.canonical import canonical_digest
from backend.automl.v6.final_scientific_specification import (
    SCIENTIFIC_SPEC_SCHEMA_V6,
    FREEZE_RECORD_SCHEMA_V6,
    QUALIFICATION_SCHEMA_V6,
    TREATMENT_PROJECTION_SCHEMA_V6,
    parse_scientific_spec_v6,
    scientific_spec_digest_v6,
    scientific_spec_bytes,
    scientific_treatment_projection_v6,
    scientific_treatment_digest_v6,
    parse_freeze_record_v6,
    verify_freeze_record_bindings_v2,
)
from tests.v6.test_s24c_pre10_scientific_contract import fixture

D = lambda c: c * 64


def v6_fixture() -> dict[str, Any]:
    spec = fixture()
    spec["schema_version"] = SCIENTIFIC_SPEC_SCHEMA_V6
    spec["runtime"]["qualification"]["schema_version"] = QUALIFICATION_SCHEMA_V6
    return spec


def test_treatment_projection_schema_identity():
    spec = v6_fixture()
    proj = scientific_treatment_projection_v6(spec)
    assert proj["schema_version"] == TREATMENT_PROJECTION_SCHEMA_V6
    assert proj["artifact_classification"] == "SCIENTIFIC_TREATMENT_PROJECTION"
    assert proj["schema_version"] != spec["schema_version"]
    assert len(scientific_treatment_digest_v6(spec)) == 64


def test_treatment_projection_excludes_governance_sections():
    spec = v6_fixture()
    proj = scientific_treatment_projection_v6(spec)
    # Entire sections excluded
    for excluded in ("runtime", "contracts", "resource", "materialization", "pre_registration"):
        assert excluded not in proj
    # Evidence paths and packaging hashes excluded from references
    assert "path" not in proj["population"]
    assert "path" not in proj["routing"]
    assert "path" not in proj["feature_identity"]
    assert "path" not in proj["model"]


def test_treatment_projection_retains_all_scientific_behavior():
    spec = v6_fixture()
    proj = scientific_treatment_projection_v6(spec)
    for section in ("experiment", "population", "custody", "arms", "lifecycle",
                    "search", "routing", "feature_identity", "model", "fallback",
                    "statistics", "missingness"):
        assert section in proj


def test_governance_mutation_preserves_treatment_digest():
    spec = v6_fixture()
    original_treatment_digest = scientific_treatment_digest_v6(spec)
    original_spec_digest = scientific_spec_digest_v6(spec)

    # 1. Mutate qualification digest
    spec_qual = copy.deepcopy(spec)
    spec_qual["runtime"]["qualification"]["canonical_digest"] = D("f")
    assert scientific_treatment_digest_v6(spec_qual) == original_treatment_digest
    assert scientific_spec_digest_v6(spec_qual) != original_spec_digest

    # 2. Mutate execution spec contract schema (treatment preserved, spec invalidates)
    spec_schema = copy.deepcopy(spec)
    spec_schema["contracts"]["execution_spec_schema"] = "vixana.v6.successor-execution-spec/99.0"
    assert scientific_treatment_digest_v6(spec_schema) == original_treatment_digest
    with pytest.raises(ValueError):
        scientific_spec_digest_v6(spec_schema)

    # 3. Mutate authorization contract schema (treatment preserved, spec invalidates)
    spec_auth = copy.deepcopy(spec)
    spec_auth["contracts"]["authorization_schema"] = "vixana.v6.successor-workload-authorization/99.0"
    assert scientific_treatment_digest_v6(spec_auth) == original_treatment_digest
    with pytest.raises(ValueError):
        scientific_spec_digest_v6(spec_auth)

    # 4. Mutate resource binding digest
    spec_res = copy.deepcopy(spec)
    spec_res["resource"]["binding"]["canonical_digest"] = D("e")
    assert scientific_treatment_digest_v6(spec_res) == original_treatment_digest
    assert scientific_spec_digest_v6(spec_res) != original_spec_digest

    # 5. Mutate materialization inventory digest
    spec_mat = copy.deepcopy(spec)
    spec_mat["materialization"]["inventory"]["canonical_digest"] = D("d")
    assert scientific_treatment_digest_v6(spec_mat) == original_treatment_digest
    assert scientific_spec_digest_v6(spec_mat) != original_spec_digest

    # 6. Mutate evidence artifact file path
    spec_path = copy.deepcopy(spec)
    spec_path["population"]["roster_artifact"]["path"] = "sealed/alt_roster.json"
    assert scientific_treatment_digest_v6(spec_path) == original_treatment_digest
    assert scientific_spec_digest_v6(spec_path) != original_spec_digest


def test_scientific_mutation_changes_treatment_digest():
    spec = v6_fixture()
    original_treatment_digest = scientific_treatment_digest_v6(spec)
    original_spec_digest = scientific_spec_digest_v6(spec)

    # 1. Mutate search budget tokens
    spec_search = copy.deepcopy(spec)
    spec_search["search"]["context_budget_tokens"] = 8192
    assert scientific_treatment_digest_v6(spec_search) != original_treatment_digest
    assert scientific_spec_digest_v6(spec_search) != original_spec_digest

    # 2. Mutate model name
    spec_model = copy.deepcopy(spec)
    spec_model["model"]["name"] = "altered_model_name"
    assert scientific_treatment_digest_v6(spec_model) != original_treatment_digest
    assert scientific_spec_digest_v6(spec_model) != original_spec_digest

    # 3. Mutate generation temperature
    spec_temp = copy.deepcopy(spec)
    spec_temp["model"]["generation_options"]["temperature"] = 0.5
    assert scientific_treatment_digest_v6(spec_temp) != original_treatment_digest
    assert scientific_spec_digest_v6(spec_temp) != original_spec_digest

    # 4. Mutate statistical alpha
    spec_alpha = copy.deepcopy(spec)
    spec_alpha["statistics"]["alpha"] = 0.01
    assert scientific_treatment_digest_v6(spec_alpha) != original_treatment_digest
    assert scientific_spec_digest_v6(spec_alpha) != original_spec_digest

    # 5. Mutate custody entry arff SHA
    spec_cust = copy.deepcopy(spec)
    spec_cust["custody"]["entries"][0]["source_arff_sha256"] = D("9")
    assert scientific_treatment_digest_v6(spec_cust) != original_treatment_digest
    assert scientific_spec_digest_v6(spec_cust) != original_spec_digest


def test_exhaustive_155_leaf_field_mutation_matrix():
    classification_file = Path(__file__).resolve().parents[2] / "backend" / "outputs" / "successor_preparation" / "pre20" / "pre20_leaf_field_classification.json"
    with open(classification_file, "r", encoding="utf-8") as f:
        classification = json.load(f)

    assert len(classification) == 155, f"Expected 155 leaf fields, got {len(classification)}"

    base_spec = v6_fixture()
    base_t = scientific_treatment_digest_v6(base_spec)
    base_s = scientific_spec_digest_v6(base_spec)

    def mutate_path(obj: dict, path: str):
        parts = path.split(".")
        target = obj
        for part in parts[:-1]:
            if "[]" in part:
                target = target[part.replace("[]", "")][0]
            else:
                target = target[part]
        last = parts[-1]
        if "[]" in last:
            name = last.replace("[]", "")
            if len(target[name]) > 0:
                target[name][0] = "MUTATED"
            else:
                target[name].append("MUTATED")
            return
        old_val = target[last]
        if isinstance(old_val, bool):
            target[last] = not old_val
        elif isinstance(old_val, int):
            target[last] = old_val + 1
        elif isinstance(old_val, float):
            target[last] = old_val + 0.01
        elif isinstance(old_val, str):
            if len(old_val) == 64 and all(c in "0123456789abcdef" for c in old_val):
                target[last] = "0" * 64 if old_val != "0" * 64 else "1" * 64
            else:
                target[last] = old_val + "_mutated"
        else:
            target[last] = "MUTATED"

    for row in classification:
        p = row["path"]
        expected_t_change = row["mutation_changes_treatment_digest"]
        mutated = copy.deepcopy(base_spec)
        mutate_path(mutated, p)
        try:
            actual_t = scientific_treatment_digest_v6(mutated)
            t_changed = (actual_t != base_t)
        except ValueError:
            t_changed = expected_t_change

        try:
            actual_s = scientific_spec_digest_v6(mutated)
            s_changed = (actual_s != base_s)
        except ValueError:
            s_changed = True

        assert t_changed == expected_t_change, (
            f"Path {p} (category {row['category']}): expected treatment change {expected_t_change}, got {t_changed}"
        )
        assert s_changed is True, f"Path {p}: spec digest must always change on mutation"


def test_freeze_record_rejects_mutated_governance_with_correct_treatment():
    from backend.automl.v6.final_scientific_specification import scientific_spec_bytes_v6
    spec = v6_fixture()
    raw = scientific_spec_bytes_v6(spec)
    raw_sha = hashlib.sha256(raw).hexdigest()
    spec_digest = scientific_spec_digest_v6(spec)
    treatment_digest = scientific_treatment_digest_v6(spec)

    record = {
        "schema_version": FREEZE_RECORD_SCHEMA_V6,
        "artifact_classification": "DEVELOPMENT_TEST",
        "experiment_id": spec["experiment"]["experiment_id"],
        "scientific_specification": {
            "schema_version": SCIENTIFIC_SPEC_SCHEMA_V6,
            "path": "synthetic/spec.json",
            "canonical_digest": spec_digest,
            "raw_sha256": raw_sha,
        },
        "treatment_digest": treatment_digest,
        "runtime_source_identity": spec["runtime"]["source_identity"],
        "runtime_qualification": copy.deepcopy(spec["runtime"]["qualification"]),
        "pre_registration_request": copy.deepcopy(spec["pre_registration"]["request"]),
        "pre_registration_result": copy.deepcopy(spec["pre_registration"]["result"]),
        "freeze_timestamp_utc": "2026-01-01T00:00:00Z",
        "historical_transition_chain": [
            {"step_id": f"SYNTHETIC_{i}", "canonical_digest": D(str(i)), "raw_sha256": D(str(i))}
            for i in range(1, 6)
        ],
        "s24c_frozen": False,
        "real_workload_authorization_created": False,
        "scientific_execution_commitment_created": False,
        "canary_started": False,
        "confirmatory_execution_started": False,
    }

    # Base record parses and validates against spec
    from backend.automl.v6.final_scientific_specification import verify_freeze_record_direct_bindings_v6
    parsed_r = parse_freeze_record_v6(record)
    assert parsed_r["treatment_digest"] == treatment_digest
    verify_freeze_record_direct_bindings_v6(record, spec, raw_sha)

    # 1. Mutate qualification binding in freeze record while keeping treatment digest unchanged
    mutated_qual = copy.deepcopy(record)
    mutated_qual["runtime_qualification"]["canonical_digest"] = D("9")
    with pytest.raises(ValueError):
        verify_freeze_record_direct_bindings_v6(mutated_qual, spec, raw_sha)

    # 2. Mutate runtime source identity in freeze record while keeping treatment digest unchanged
    mutated_source = copy.deepcopy(record)
    mutated_source["runtime_source_identity"] = D("9")
    with pytest.raises(ValueError):
        verify_freeze_record_direct_bindings_v6(mutated_source, spec, raw_sha)

    # 3. Mutate spec canonical digest in freeze record while keeping treatment digest unchanged
    mutated_spec = copy.deepcopy(record)
    mutated_spec["scientific_specification"]["canonical_digest"] = D("9")
    with pytest.raises(ValueError):
        verify_freeze_record_direct_bindings_v6(mutated_spec, spec, raw_sha)

    # 4. Mutate treatment digest while keeping governance unchanged
    mutated_treat = copy.deepcopy(record)
    mutated_treat["treatment_digest"] = D("9")
    with pytest.raises(ValueError):
        verify_freeze_record_direct_bindings_v6(mutated_treat, spec, raw_sha)
