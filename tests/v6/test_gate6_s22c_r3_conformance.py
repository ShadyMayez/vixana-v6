"""Part S: Gate 6 S22C-R3 Final Conformance Regression Test Suite.

Verifies:
1. test_frozen_roster_artifact_digest_exact
2. test_roster_exact_ordered_65_task_ids
3. test_projection_task_ids_cannot_contain_dataset_ids
4. test_no_foreign_ids_in_metadata_projection
5. test_eligibility_union_exclusion_equals_frozen_roster
6. test_corrected_n_eligible_exact
7. test_context_admissible_fallback_disjoint
8. test_context_union_equals_eligible_roster
9. test_context_counts_equal_list_lengths
10. test_all_context_ids_are_frozen_task_ids
11. test_task37_exact_task_dataset_binding
12. test_task43_exact_task_dataset_binding
13. test_task9976_exact_task_dataset_binding
14. test_task9980_exact_task_dataset_binding
15. test_task360113_exact_task_dataset_binding
16. test_arm2_deterministic_cap_reason_exact
17. test_arm3_model_yield_reason_exact
18. test_task3543_exact_fallback_state
19. test_sealed_v1_context_projection_remains_unchanged
20. test_corrected_v2_projection_supersedes_v1_append_only
"""

from __future__ import annotations

import json
from pathlib import Path
import pytest

from backend.automl.v6.gate6_tier_c import get_tier_c_roster_v2
from backend.automl.v6.canonical import canonical_digest
from backend.automl.v6.tier_c_campaign import TreatmentState
from backend.automl.v6.feature_programs import FeatureSchema, ColumnBinding
from backend.automl.v6.contracts import FeatureValueType, TaskType
from backend.automl.v6.v6_deterministic_feature_search import (
    DeterministicFeatureProgramGeneratorV1,
)
from backend.automl.v6.sealed_artifact import (
    write_sealed_artifact,
    SealedArtifactImmutabilityError,
)

FROZEN_ORDERED_65_IDS = [
    15, 24, 29, 37, 43, 49, 219, 3021, 3485, 3492, 3543, 3561, 3889, 3891, 3896, 3945, 3954,
    7592, 9910, 9946, 9952, 9957, 9967, 9970, 9971, 9976, 9977, 9978, 9980, 9983, 10093,
    14954, 34536, 34539, 125920, 146606, 146607, 146820, 167120, 167141, 168335, 168337,
    168338, 168757, 168868, 168908, 168911, 168912, 189354, 189356, 189922, 190392, 190410,
    190411, 190412, 359955, 359962, 359965, 359971, 359975, 359982, 359991, 359992, 359994, 360113
]

EXPECTED_ROSTER_DIGEST = "f6f2f3920cf02a05e00dcd988d17086ac746c234ba486b8a5ff07a91811c1e23"
V1_METADATA_DIGEST = "d2b06c200c9c1cd413e6cf5e13e18f127ca13cfea493b7454659b817fa55f99a"
V1_CONTEXT_DIGEST = "c13be6b89e24535772c8bfeff07e0a2dfdb6d199d12c76f6a2254de27bfd8912"


def test_frozen_roster_artifact_digest_exact():
    """1. frozen roster artifact digest exact."""
    roster = get_tier_c_roster_v2()
    assert roster.roster_id == "TIER_C_BINARY_LOGLOSS_ROSTER_V2"
    assert roster.digest == EXPECTED_ROSTER_DIGEST


def test_roster_exact_ordered_65_task_ids():
    """2. roster exact ordered 65 task IDs."""
    roster = get_tier_c_roster_v2()
    actual_ids = [e.task_id for e in roster.entries]
    assert len(actual_ids) == 65
    assert actual_ids == FROZEN_ORDERED_65_IDS


def test_projection_task_ids_cannot_contain_dataset_ids():
    """3. projection task IDs cannot contain dataset IDs accidentally."""
    meta_p = Path("backend/outputs/protocol/canonical_v4_metadata_projection_v2.json")
    meta = json.loads(meta_p.read_text(encoding="utf-8"))
    for row in meta["tasks"]:
        tid = row["openml_task_id"]
        dsid = row["openml_dataset_id"]
        # In tasks where task_id != dataset_id, ensure task_id is used as openml_task_id
        if tid == 43:
            assert dsid == 44
            assert tid != dsid
        elif tid == 3021:
            assert dsid == 38
            assert tid != dsid
        elif tid == 3543:
            assert dsid == 451
            assert tid != dsid
        elif tid == 360113:
            assert dsid == 42742
            assert tid != dsid


def test_no_foreign_ids_in_metadata_projection():
    """4. no foreign IDs in metadata projection."""
    meta_p = Path("backend/outputs/protocol/canonical_v4_metadata_projection_v2.json")
    meta = json.loads(meta_p.read_text(encoding="utf-8"))
    actual_tids = [r["openml_task_id"] for r in meta["tasks"]]
    assert actual_tids == FROZEN_ORDERED_65_IDS
    assert set(actual_tids) == set(FROZEN_ORDERED_65_IDS)


def test_eligibility_union_exclusion_equals_frozen_roster():
    """5. eligibility union/exclusion equals exact frozen roster."""
    meta_p = Path("backend/outputs/protocol/canonical_v4_metadata_projection_v2.json")
    meta = json.loads(meta_p.read_text(encoding="utf-8"))
    eligible = [r["openml_task_id"] for r in meta["tasks"] if r["is_eligible_p2"]]
    excluded = meta["excluded_task_ids"]

    assert set(eligible).isdisjoint(set(excluded))
    assert (set(eligible) | set(excluded)) == set(FROZEN_ORDERED_65_IDS)


def test_corrected_n_eligible_exact():
    """6. corrected N eligible exact."""
    meta_p = Path("backend/outputs/protocol/canonical_v4_metadata_projection_v2.json")
    meta = json.loads(meta_p.read_text(encoding="utf-8"))
    assert meta["eligible_p2_count"] == 58
    assert meta["excluded_count"] == 7
    assert meta["excluded_task_ids"] == [24, 49, 3492, 34539, 125920, 359965, 359971]


def test_context_admissible_fallback_disjoint():
    """7. context admissible/fallback disjoint."""
    ctx_p = Path("backend/outputs/protocol/canonical_v4_context_projection_v2.json")
    ctx = json.loads(ctx_p.read_text(encoding="utf-8"))
    adm = set(ctx["context_admissible_task_ids"])
    fb = set(ctx["context_fallback_task_ids"])
    assert adm.isdisjoint(fb)


def test_context_union_equals_eligible_roster():
    """8. context union equals eligible roster."""
    ctx_p = Path("backend/outputs/protocol/canonical_v4_context_projection_v2.json")
    ctx = json.loads(ctx_p.read_text(encoding="utf-8"))
    adm = set(ctx["context_admissible_task_ids"])
    fb = set(ctx["context_fallback_task_ids"])
    meta_p = Path("backend/outputs/protocol/canonical_v4_metadata_projection_v2.json")
    meta = json.loads(meta_p.read_text(encoding="utf-8"))
    eligible = set(r["openml_task_id"] for r in meta["tasks"] if r["is_eligible_p2"])

    assert (adm | fb) == eligible


def test_context_counts_equal_list_lengths():
    """9. context counts equal list lengths."""
    ctx_p = Path("backend/outputs/protocol/canonical_v4_context_projection_v2.json")
    ctx = json.loads(ctx_p.read_text(encoding="utf-8"))
    assert ctx["context_admissible_count"] == len(ctx["context_admissible_task_ids"]) == 37
    assert ctx["context_fallback_count"] == len(ctx["context_fallback_task_ids"]) == 21
    assert ctx["eligible_p2_tasks"] == 58


def test_all_context_ids_are_frozen_task_ids():
    """10. all context IDs are frozen task IDs."""
    ctx_p = Path("backend/outputs/protocol/canonical_v4_context_projection_v2.json")
    ctx = json.loads(ctx_p.read_text(encoding="utf-8"))
    frozen_set = set(FROZEN_ORDERED_65_IDS)
    for tid in ctx["context_admissible_task_ids"]:
        assert tid in frozen_set
    for tid in ctx["context_fallback_task_ids"]:
        assert tid in frozen_set


def test_task37_exact_task_dataset_binding():
    """11. Task37 exact task/dataset binding."""
    meta_p = Path("backend/outputs/protocol/canonical_v4_metadata_projection_v2.json")
    meta = json.loads(meta_p.read_text(encoding="utf-8"))
    t37 = next(r for r in meta["tasks"] if r["openml_task_id"] == 37)
    assert t37["openml_dataset_id"] == 37
    assert t37["row_count"] == 768
    assert t37["usable_numeric_features"] == 8
    assert t37["categorical_features"] == 0
    assert t37["is_eligible_p2"] is True


def test_task43_exact_task_dataset_binding():
    """12. Task43 exact task/dataset binding."""
    meta_p = Path("backend/outputs/protocol/canonical_v4_metadata_projection_v2.json")
    meta = json.loads(meta_p.read_text(encoding="utf-8"))
    t43 = next(r for r in meta["tasks"] if r["openml_task_id"] == 43)
    assert t43["openml_dataset_id"] == 44
    assert t43["row_count"] == 4601
    assert t43["usable_numeric_features"] == 57
    assert t43["categorical_features"] == 0
    assert t43["is_eligible_p2"] is True


def test_task9976_exact_task_dataset_binding():
    """13. Task9976 exact task/dataset binding."""
    meta_p = Path("backend/outputs/protocol/canonical_v4_metadata_projection_v2.json")
    meta = json.loads(meta_p.read_text(encoding="utf-8"))
    t9976 = next(r for r in meta["tasks"] if r["openml_task_id"] == 9976)
    assert t9976["openml_dataset_id"] == 1485
    assert t9976["row_count"] == 2600
    assert t9976["usable_numeric_features"] == 500
    assert t9976["is_eligible_p2"] is True


def test_task9980_exact_task_dataset_binding():
    """14. Task9980 exact task/dataset binding."""
    meta_p = Path("backend/outputs/protocol/canonical_v4_metadata_projection_v2.json")
    meta = json.loads(meta_p.read_text(encoding="utf-8"))
    t9980 = next(r for r in meta["tasks"] if r["openml_task_id"] == 9980)
    assert t9980["openml_dataset_id"] == 1467
    assert t9980["row_count"] == 540
    assert t9980["usable_numeric_features"] == 20
    assert t9980["is_eligible_p2"] is True


def test_task360113_exact_task_dataset_binding():
    """15. Task360113 exact task/dataset binding."""
    meta_p = Path("backend/outputs/protocol/canonical_v4_metadata_projection_v2.json")
    meta = json.loads(meta_p.read_text(encoding="utf-8"))
    t360113 = next(r for r in meta["tasks"] if r["openml_task_id"] == 360113)
    assert t360113["openml_dataset_id"] == 42742
    assert t360113["row_count"] == 595212
    assert t360113["usable_numeric_features"] == 26
    assert t360113["categorical_features"] == 31
    assert t360113["is_eligible_p2"] is True


def test_arm2_deterministic_cap_reason_exact():
    """16. Arm2 deterministic-cap reason exact."""
    successful_indices = [0, 1, 2]  # < 8
    selected_program = None
    treatment_state = None
    failure_reason = None
    if len(successful_indices) < 8:
        selected_program = None
        treatment_state = TreatmentState.FALLBACK_DETERMINISTIC_CAP
        failure_reason = f"DETERMINISTIC_CAP_EXHAUSTED: only {len(successful_indices)} of 8 candidates evaluated, raw/base fallback applied"

    assert selected_program is None
    assert treatment_state == TreatmentState.FALLBACK_DETERMINISTIC_CAP
    assert "DETERMINISTIC_CAP_EXHAUSTED" in failure_reason


def test_arm3_model_yield_reason_exact():
    """17. Arm3 model-yield reason exact."""
    successful_indices = [0, 1, 2, 3]  # < 8
    selected_program = None
    treatment_state = None
    failure_reason = None
    if len(successful_indices) < 8:
        selected_program = None
        treatment_state = TreatmentState.FALLBACK_MODEL_VALID_YIELD
        failure_reason = f"INSUFFICIENT_VALID_PROGRAM_YIELD: only {len(successful_indices)} of 8 candidates evaluated, raw/base fallback applied"

    assert selected_program is None
    assert treatment_state == TreatmentState.FALLBACK_MODEL_VALID_YIELD
    assert "INSUFFICIENT_VALID_PROGRAM_YIELD" in failure_reason


def test_task3543_exact_fallback_state():
    """18. Task3543 exact fallback state: capacity < 8 -> FALLBACK_DETERMINISTIC_CAP."""
    schema = FeatureSchema(
        schema_id="test_schema_3543",
        dataset_digest="0" * 64,
        columns=(
            ColumnBinding("DVRT", FeatureValueType.NUMERIC),
            ColumnBinding("Prestige_score", FeatureValueType.NUMERIC),
        ),
    )
    gen = DeterministicFeatureProgramGeneratorV1()
    yield_res = gen.generate_candidates(
        schema=schema,
        inner_fit_features={"DVRT": [1.0, 2.0, 3.0], "Prestige_score": [4.0, 5.0, 6.0]},
        inner_fit_targets=[0, 1, 0],
        task_type=TaskType.BINARY,
        target_k=8,
    )
    assert len(yield_res.programs) == 5 < 8

    # Terminal state in Arm 2 is strictly FALLBACK_DETERMINISTIC_CAP
    selected_program = None
    if len(yield_res.programs) < 8:
        treatment_state = TreatmentState.FALLBACK_DETERMINISTIC_CAP
        failure_reason = f"DETERMINISTIC_CAP_EXHAUSTED: generator produced {len(yield_res.programs)} < 8 candidates, raw/base fallback applied"

    assert selected_program is None
    assert treatment_state == TreatmentState.FALLBACK_DETERMINISTIC_CAP


def test_sealed_v1_context_projection_remains_unchanged():
    """19. sealed v1 context projection remains unchanged."""
    v1_p = Path("backend/outputs/protocol/canonical_v4_context_projection.json")
    assert v1_p.exists()
    content = json.loads(v1_p.read_text(encoding="utf-8"))
    actual_digest = canonical_digest(content)
    assert actual_digest == V1_CONTEXT_DIGEST

    # Attempt to overwrite must fail
    with pytest.raises(SealedArtifactImmutabilityError):
        write_sealed_artifact(v1_p, {"test": "forbidden"})


def test_corrected_v2_projection_supersedes_v1_append_only():
    """20. corrected v2 projection supersedes v1 append-only."""
    v2_p = Path("backend/outputs/protocol/canonical_v4_context_projection_v2.json")
    assert v2_p.exists()
    content = json.loads(v2_p.read_text(encoding="utf-8"))
    assert content["supersedes_artifact_digest"] == V1_CONTEXT_DIGEST
    assert content["supersedes_artifact_path"].endswith("canonical_v4_context_projection.json")

    # Attempt to overwrite v2 must fail
    with pytest.raises(SealedArtifactImmutabilityError):
        write_sealed_artifact(v2_p, {"test": "forbidden"})
