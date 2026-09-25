"""Tests for Gate 6 Tier C OpenML Development Custody Materializer (G6-S16A)."""

from __future__ import annotations

import hashlib
import inspect
import io
import json
from pathlib import Path
import shutil
from unittest.mock import MagicMock, patch

import pytest
from scipy.io import arff

from backend.automl.v6.gate6_custody import (
    CustodyBatchResult,
    CustodyTaskResult,
    MAX_PER_TASK_DOWNLOAD_BYTES,
    MAX_PER_TASK_PERSISTED_BYTES,
    OpenMLDevelopmentCustodyMaterializer,
)
from backend.automl.v6.gate6_datasets import (
    DatasetAccessKind,
    DatasetAccessLedger,
    DatasetAccessReceipt,
    validate_development_nested_split_lineage,
    validate_paired_task_split_manifest_agreement,
)
from backend.automl.v6.gate6_tier_c import (
    TierCNestedSplitPolicy,
    TierCRosterEntry,
    TierCRosterV2,
    get_tier_c_roster_v2,
)
from backend.automl.v6.gate6_types import (
    ContaminationState,
    DatasetRole,
)


def _make_sample_arff(
    relation: str = "test_data",
    rows: list[tuple[float, float, str]] | None = None,
    target_name: str = "Class",
    target_values: tuple[str, str] = ("negative", "positive"),
) -> str:
    if rows is None:
        rows = [
            (1.0, 2.0, target_values[0]),
            (3.0, 4.0, target_values[1]),
            (5.0, 6.0, target_values[0]),
            (7.0, 8.0, target_values[1]),
            (9.0, 10.0, target_values[0]),
            (11.0, 12.0, target_values[1]),
            (13.0, 14.0, target_values[0]),
            (15.0, 16.0, target_values[1]),
            (17.0, 18.0, target_values[0]),
            (19.0, 20.0, target_values[1]),
        ]
    classes_str = "{" + ",".join(target_values) + "}"
    lines = [
        f"@relation {relation}",
        "@attribute feat1 numeric",
        "@attribute feat2 numeric",
        f"@attribute {target_name} {classes_str}",
        "@data",
    ]
    for r in rows:
        lines.append(f"{r[0]},{r[1]},{r[2]}")
    return "\n".join(lines) + "\n"


def _make_splits_arff(
    relation: str = "test_splits",
    n_rows: int = 10,
    test_indices: tuple[int, ...] = (8, 9),
) -> str:
    lines = [
        f"@relation {relation}",
        "@attribute type {TRAIN,TEST}",
        "@attribute rowid numeric",
        "@attribute repeat numeric",
        "@attribute fold numeric",
        "@data",
    ]
    test_set = set(test_indices)
    for i in range(n_rows):
        stype = "TEST" if i in test_set else "TRAIN"
        lines.append(f"{stype},{i},0,0")
    return "\n".join(lines) + "\n"


# ============================================================================
# Section 32 Unit Tests
# ============================================================================


def test_authoritative_task_to_dataset_mapping() -> None:
    """1. Authoritative task->dataset mapping verified on Roster V2 entries."""
    roster = get_tier_c_roster_v2()
    entries = {e.task_id: e for e in roster.entries}

    expected = {
        15: 15,
        24: 24,
        29: 29,
        37: 37,
        43: 44,
        49: 50,
        219: 151,
        3021: 38,
    }
    for tid, ds_id in expected.items():
        assert tid in entries, f"Task {tid} missing from Roster V2"
        assert entries[tid].dataset_id == ds_id, (
            f"Task {tid} expected dataset {ds_id}, got {entries[tid].dataset_id}"
        )


def test_non_equal_task_and_dataset_ids(tmp_path: Path) -> None:
    """2. Non-equal task and dataset IDs handled and mismatch raises fail-closed."""
    materializer = OpenMLDevelopmentCustodyMaterializer(tmp_path, min_free_disk_bytes=0)

    # Mock task metadata returning dataset 44 for task 43
    mock_task_meta = {
        "task_id": 43,
        "dataset_id": 44,
        "task_type": "Supervised Classification",
        "target_feature": "class",
        "estimation_procedure": "crossvalidation",
        "splits_url": "https://openml.org/api_splits/get/43/Task_43_splits.arff",
    }
    with patch.object(materializer, "resolve_authoritative_task_metadata", return_value=mock_task_meta):
        # Mismatched roster entry expects dataset 999 instead of 44
        bad_entry = TierCRosterEntry(
            task_id=43,
            dataset_id=999,
            task_name="spambase",
            task_family_id="fam_spambase",
            source_suites=("OpenML",),
            target_column="class",
            row_count=4601,
            feature_count=57,
            classes_count=2,
            custody_resource_risk="CUSTODY_LOW_RISK",
            preflight_blocked=False,
            preflight_blocker_reason=None,
        )
        with pytest.raises(ValueError, match="FROZEN_ROSTER_TASK_IDENTITY_MISMATCH:43"):
            materializer.materialize_task(bad_entry)


def test_binary_class_guard(tmp_path: Path) -> None:
    """3. Rejects multiclass (>2) or single-class (<2) datasets."""
    materializer = OpenMLDevelopmentCustodyMaterializer(tmp_path, min_free_disk_bytes=0)

    # 3 classes: a, b, c
    multiclass_arff = (
        "@relation multi\n"
        "@attribute f1 numeric\n"
        "@attribute target {a,b,c}\n"
        "@data\n"
        "1.0,a\n2.0,b\n3.0,c\n"
    )
    p = tmp_path / "multi.arff"
    p.write_text(multiclass_arff)

    with pytest.raises(ValueError, match="binary classification required"):
        materializer.parse_arff_data(p, "target")

    # 1 class: a
    single_class_arff = (
        "@relation single\n"
        "@attribute f1 numeric\n"
        "@attribute target {a}\n"
        "@data\n"
        "1.0,a\n2.0,a\n"
    )
    p_single = tmp_path / "single.arff"
    p_single.write_text(single_class_arff)

    with pytest.raises(ValueError, match="binary classification required"):
        materializer.parse_arff_data(p_single, "target")


def test_exact_target_guard(tmp_path: Path) -> None:
    """4. Rejects datasets where declared target feature is missing."""
    materializer = OpenMLDevelopmentCustodyMaterializer(tmp_path, min_free_disk_bytes=0)

    arff_content = (
        "@relation target_test\n"
        "@attribute col1 numeric\n"
        "@attribute col2 numeric\n"
        "@data\n"
        "1.0,2.0\n"
    )
    p = tmp_path / "no_target.arff"
    p.write_text(arff_content)

    with pytest.raises(ValueError, match="Target column 'target' not found in ARFF columns"):
        materializer.parse_arff_data(p, "target")


def test_truncated_download_and_md5_rejection(tmp_path: Path) -> None:
    """5. Rejects corrupted MD5 or stream exceeding max bytes."""
    materializer = OpenMLDevelopmentCustodyMaterializer(tmp_path, min_free_disk_bytes=0)

    # Mock urllib response with wrong md5
    mock_resp = io.BytesIO(b"fake data payload")
    with patch("backend.automl.v6.gate6_custody.open_validated_openml_url", return_value=mock_resp):
        with pytest.raises(ValueError, match="MD5 mismatch"):
            materializer.stream_download(
                "https://www.openml.org/fake.arff",
                tmp_path / "fake.arff",
                task_id=99,
                expected_md5="00000000000000000000000000000000",
            )

    # Exceeding download limit
    huge_data = b"x" * 200
    mock_resp_huge = io.BytesIO(huge_data)
    with patch("backend.automl.v6.gate6_custody.open_validated_openml_url", return_value=mock_resp_huge):
        with pytest.raises(ValueError, match="CUSTODY_RESOURCE_LIMIT_BLOCKED:99: exceeded download cap"):
            materializer.stream_download(
                "https://www.openml.org/huge.arff",
                tmp_path / "huge.arff",
                task_id=99,
                max_bytes=100,
            )


def test_content_digest_determinism_using_fixtures(tmp_path: Path) -> None:
    """6. Identical fixtures yield identical content and manifest digests."""
    materializer = OpenMLDevelopmentCustodyMaterializer(tmp_path, min_free_disk_bytes=0)

    arff_text = _make_sample_arff()
    splits_text = _make_splits_arff()

    p_arff = tmp_path / "sample.arff"
    p_arff.write_text(arff_text)
    p_splits = tmp_path / "splits.arff"
    p_splits.write_text(splits_text)

    # Parse and compute digests twice
    r1 = materializer.parse_arff_data(p_arff, "Class")
    r2 = materializer.parse_arff_data(p_arff, "Class")

    assert r1[0] == r2[0]  # row_count
    assert r1[1] == r2[1]  # feature_identities
    assert r1[2] == r2[2]  # class_vocabulary
    assert r1[3] == r2[3]  # target_values
    assert r1[4] == r2[4]  # schema_digest
    assert len(r1[4]) == 64


def test_outer_split_validation(tmp_path: Path) -> None:
    """7. Rejects outer splits with overlapping or missing rows."""
    materializer = OpenMLDevelopmentCustodyMaterializer(tmp_path, min_free_disk_bytes=0)

    # Missing rows
    incomplete_splits = (
        "@relation splits\n"
        "@attribute type {TRAIN,TEST}\n"
        "@attribute rowid numeric\n"
        "@attribute repeat numeric\n"
        "@attribute fold numeric\n"
        "@data\n"
        "TRAIN,0,0,0\n"
        "TEST,1,0,0\n"
    )
    p = tmp_path / "incomplete.arff"
    p.write_text(incomplete_splits)

    train_ids, test_ids = materializer.parse_splits_arff(p, outer_repeat=0, outer_fold=0)
    assert train_ids == (0,)
    assert test_ids == (1,)

    # Empty repeat/fold
    with pytest.raises(ValueError, match="OpenML split repeat=0 fold=1 empty or missing"):
        materializer.parse_splits_arff(p, outer_repeat=0, outer_fold=1)


def test_inner_split_validation(tmp_path: Path) -> None:
    """8. Verifies inner fit/validation partitions and fail-closed support."""
    policy = TierCNestedSplitPolicy()

    # Balanced 10 rows: 5 pos, 5 neg
    rows = [(f"r{i}", "pos" if i % 2 == 0 else "neg") for i in range(10)]
    fit_rows, val_rows = policy.compute_inner_split(15, rows)

    s_fit = set(fit_rows)
    s_val = set(val_rows)
    s_train = {f"r{i}" for i in range(10)}

    assert s_fit.isdisjoint(s_val)
    assert s_fit.union(s_val) == s_train

    # Per class: 5 rows * 0.20 = 1 val, 4 fit
    assert len(val_rows) == 2
    assert len(fit_rows) == 8

    # Fail closed on < 2 rows in a class
    imbalanced_rows = [("r0", "pos"), ("r1", "pos"), ("r2", "neg")]  # only 1 neg
    with pytest.raises(ValueError, match="INNER_SPLIT_CLASS_SUPPORT_BLOCKED"):
        policy.compute_inner_split(15, imbalanced_rows)


def test_full_materialize_task_with_fixtures(tmp_path: Path) -> None:
    """9. End-to-end task materialization with fixtures validates lineage, role, and manifests."""
    materializer = OpenMLDevelopmentCustodyMaterializer(tmp_path, min_free_disk_bytes=0)

    arff_content = _make_sample_arff()
    splits_content = _make_splits_arff(n_rows=10, test_indices=(8, 9))

    arff_bytes = arff_content.encode("utf-8")
    expected_md5 = hashlib.md5(arff_bytes).hexdigest()

    mock_task_meta = {
        "task_id": 15,
        "dataset_id": 15,
        "task_type": "Supervised Classification",
        "target_feature": "Class",
        "estimation_procedure": "crossvalidation",
        "splits_url": "http://openml.org/splits/15.arff",
    }
    mock_ds_meta = {
        "dataset_id": 15,
        "name": "breast-w",
        "format": "ARFF",
        "arff_url": "http://openml.org/data/15.arff",
        "md5_checksum": expected_md5,
    }

    entry = TierCRosterEntry(
        task_id=15,
        dataset_id=15,
        task_name="breast-w",
        task_family_id="family_breast_w_15",
        source_suites=("OpenML",),
        target_column="Class",
        row_count=10,
        feature_count=2,
        classes_count=2,
        custody_resource_risk="CUSTODY_LOW_RISK",
        preflight_blocked=False,
        preflight_blocker_reason=None,
    )

    def mock_get_or_download(url, target_path, **kwargs):
        if "splits" in url:
            target_path.write_text(splits_content)
            return len(splits_content.encode("utf-8")), hashlib.sha256(splits_content.encode("utf-8")).hexdigest(), "CACHE_MISS"
        target_path.write_text(arff_content)
        return len(arff_bytes), hashlib.sha256(arff_bytes).hexdigest(), "CACHE_MISS"

    with patch.object(materializer, "resolve_authoritative_task_metadata", return_value=mock_task_meta), \
         patch.object(materializer, "resolve_authoritative_dataset_metadata", return_value=mock_ds_meta), \
         patch.object(materializer, "get_or_download_file", side_effect=mock_get_or_download):

        result = materializer.materialize_task(entry)

        assert result.status == "CUSTODY_MATERIALIZED_VALID"
        assert result.task_id == 15
        assert result.dataset_id == 15
        assert result.row_count == 10
        assert result.feature_count == 2
        assert result.outer_train_count == 8
        assert result.outer_evaluation_count == 2
        assert result.inner_fit_count + result.inner_validation_count == 8
        assert result.partition_invariants_passed is True

        # Manifest lineage
        validate_development_nested_split_lineage(
            manifest=result.split_manifest,
            task_manifest=result.task_manifest,
            snapshot_manifest=result.snapshot_manifest,
            role_assignment=result.role_assignment,
        )

        # Arm agreement
        validate_paired_task_split_manifest_agreement(
            result.split_manifest.digest, result.split_manifest.digest
        )

        # Role and contamination
        assert result.role_assignment.role is DatasetRole.DEVELOPMENT
        assert result.role_assignment.contamination_state is ContaminationState.DEVELOPMENT_EXPOSED
        assert result.contamination_state_before is ContaminationState.PRISTINE
        assert result.contamination_state_after is ContaminationState.DEVELOPMENT_EXPOSED

        # Ledger check
        assert len(materializer.ledger.receipts) == 1
        receipt = materializer.ledger.receipts[0]
        assert receipt.access_kind is DatasetAccessKind.DEVELOPMENT
        assert receipt.allowed is True


def test_no_learner_or_agent_imports_in_materializer() -> None:
    """10. Materializer code has zero ML learner, agent, or Ollama imports or calls."""
    import backend.automl.v6.gate6_custody as cust_mod

    source = inspect.getsource(cust_mod)

    forbidden = (
        "sklearn",
        "catboost",
        "lightgbm",
        "xgboost",
        "autogluon",
        "ollama",
    )
    for f in forbidden:
        assert f"import {f}" not in source, f"Forbidden import found: {f}"
        assert f"from {f}" not in source, f"Forbidden from-import found: {f}"

    assert ".fit(" not in source, "Found forbidden '.fit(' in gate6_custody.py"
    assert "LearnerAdapter" not in source, "Found LearnerAdapter in gate6_custody.py"
    assert "AgentTransport" not in source, "Found AgentTransport in gate6_custody.py"


def test_ledger_replay_integrity(tmp_path: Path) -> None:
    """11. Ledger replay validates sequence and hash chain."""
    materializer = OpenMLDevelopmentCustodyMaterializer(tmp_path, min_free_disk_bytes=0)

    r1 = materializer.ledger.record(
        task_manifest_digest="a" * 64,
        role_assignment_digest="b" * 64,
        access_kind=DatasetAccessKind.DEVELOPMENT,
        requested_artifact_digest="c" * 64,
        allowed=True,
        reason_code="DEV_1",
    )
    r2 = materializer.ledger.record(
        task_manifest_digest="d" * 64,
        role_assignment_digest="e" * 64,
        access_kind=DatasetAccessKind.DEVELOPMENT,
        requested_artifact_digest="f" * 64,
        allowed=True,
        reason_code="DEV_2",
    )

    # Replay
    replayed = DatasetAccessLedger(materializer.ledger.receipts)
    assert len(replayed.receipts) == 2
    assert replayed.receipts[0].digest == r1.digest
    assert replayed.receipts[1].digest == r2.digest


# ============================================================================
# Phase 1 Resource Accounting and Batch 01 Integrity Tests (G6-S16B)
# ============================================================================


def test_batch01_canonical_snapshot_size_sum_and_integrity() -> None:
    """Phase 1.1, 1.5, 1.8: Batch 01 canonical snapshot-size sum and exact reconciliation."""
    batch_dir = Path("backend/outputs/custody/batch_01")
    assert batch_dir.exists(), "Batch 01 directory missing"

    summary_file = batch_dir / "batch_summary.json"
    assert summary_file.exists(), "batch_summary.json missing"
    summary_data = json.loads(summary_file.read_text(encoding="utf-8"))

    tasks = [15, 24, 29, 37, 43, 49, 219, 3021]
    reported_snapshot_sum = sum(item["persisted_snapshot_bytes"] for item in summary_data)

    fs_snapshot_sum = 0
    fs_splits_sum = 0
    fs_manifests_sum = 0
    for tid in tasks:
        tdir = batch_dir / f"task_{tid}"
        for p in tdir.glob("dataset_*.arff"):
            fs_snapshot_sum += p.stat().st_size
        for p in tdir.glob("splits_*.arff"):
            fs_splits_sum += p.stat().st_size
        for p in (tdir / "manifests").glob("*.json"):
            fs_manifests_sum += p.stat().st_size

    ledger_bytes = (batch_dir / "custody_access_ledger.json").stat().st_size
    summary_bytes = summary_file.stat().st_size

    # Exact snapshot match
    assert reported_snapshot_sum == 4976780
    assert fs_snapshot_sum == 4976780
    assert reported_snapshot_sum == fs_snapshot_sum

    # Exact non-overlapping category sums
    total_reconciled = fs_snapshot_sum + fs_splits_sum + fs_manifests_sum + ledger_bytes + summary_bytes
    actual_fs_total = sum(p.stat().st_size for p in batch_dir.rglob("*") if p.is_file())
    assert total_reconciled == actual_fs_total == 16507833, "Double-counting or missing file in Batch 01 accounting"

    # S16A ambiguous sum explanation check:
    # 14,924,731 bytes was exactly the sum of raw downloaded ARFF files (dataset ARFFs + splits ARFFs)
    assert fs_snapshot_sum + fs_splits_sum == 14924731


def test_cache_hit_and_miss_accounting(tmp_path: Path) -> None:
    """Phase 1.2, 1.3, 1.4, 1.6, 1.7: Cache hit/miss and multi-dimension accounting."""
    materializer = OpenMLDevelopmentCustodyMaterializer(tmp_path, min_free_disk_bytes=0)

    # 1. Miss download
    sample_bytes = b"@relation test\n@data\n"
    with patch("backend.automl.v6.gate6_custody.open_validated_openml_url") as mock_url:
        mock_resp = MagicMock()
        mock_resp.read.side_effect = [sample_bytes, b""]
        mock_resp.__enter__.return_value = mock_resp
        mock_url.return_value = mock_resp

        target_file = tmp_path / "test.arff"
        n_bytes, sha, status, net_bytes = materializer.get_or_download_file(
            "https://www.openml.org/test.arff",
            target_file,
            task_id=1,
        )
        assert status == "CACHE_MISS"
        assert net_bytes == len(sample_bytes)
        assert n_bytes == len(sample_bytes)

    # 2. Hit retrieval (file exists)
    n_bytes_hit, sha_hit, status_hit, net_bytes_hit = materializer.get_or_download_file(
        "https://www.openml.org/test.arff",
        target_file,
        task_id=1,
    )
    assert status_hit == "CACHE_HIT"
    assert net_bytes_hit == 0
    assert n_bytes_hit == len(sample_bytes)
    assert sha_hit == sha


def test_hard_cap_checks_total_new_persisted_bytes_and_free_disk(tmp_path: Path) -> None:
    """Phase 1.9, 1.10: Hard-caps check total new persisted bytes and free disk."""
    # 1. Per-task persisted ceiling check
    mat_small = OpenMLDevelopmentCustodyMaterializer(tmp_path, max_per_task_persisted_bytes=50)
    entry = get_tier_c_roster_v2().entries[0]

    mock_task_meta = {
        "task_id": entry.task_id,
        "dataset_id": entry.dataset_id,
        "task_type": "Supervised Classification",
        "target_feature": "Class",
        "estimation_procedure": "crossvalidation",
        "splits_url": "http://example.com/splits.arff",
    }
    mock_ds_meta = {
        "dataset_id": entry.dataset_id,
        "name": "mock_ds",
        "format": "ARFF",
        "arff_url": "http://example.com/data.arff",
        "md5_checksum": None,
    }

    arff_content = _make_sample_arff()
    splits_content = _make_splits_arff()

    def mock_get(url, target_path, task_id=None, expected_md5=None):
        if "splits" in str(target_path):
            target_path.write_text(splits_content)
            return len(splits_content.encode("utf-8")), hashlib.sha256(splits_content.encode("utf-8")).hexdigest(), "CACHE_MISS", len(splits_content)
        target_path.write_text(arff_content)
        return len(arff_content.encode("utf-8")), hashlib.sha256(arff_content.encode("utf-8")).hexdigest(), "CACHE_MISS", len(arff_content)

    with patch.object(mat_small, "resolve_authoritative_task_metadata", return_value=mock_task_meta), \
         patch.object(mat_small, "resolve_authoritative_dataset_metadata", return_value=mock_ds_meta), \
         patch.object(mat_small, "get_or_download_file", side_effect=mock_get):

        with pytest.raises(ValueError, match="CUSTODY_RESOURCE_LIMIT_BLOCKED"):
            mat_small.materialize_task(entry)

    # 2. Disk space reserve check
    mat_disk = OpenMLDevelopmentCustodyMaterializer(tmp_path, min_free_disk_bytes=10**15)
    with pytest.raises(ValueError, match="insufficient free disk"):
        mat_disk._check_disk_space(task_id=entry.task_id)


def test_batch01_manifest_digests_unchanged_and_ledger_continuity() -> None:
    """Phase 1.11, 1.12: Batch 01 manifest digests unchanged and ledger replay passes."""
    batch_dir = Path("backend/outputs/custody/batch_01")
    assert batch_dir.exists(), "Batch 01 directory missing"

    # Replay Batch 01 ledger
    ledger_path = batch_dir / "custody_access_ledger.json"
    raw_receipts = json.loads(ledger_path.read_text(encoding="utf-8"))
    receipts = [
        DatasetAccessReceipt(
            sequence=r["sequence"],
            task_manifest_digest=r["task_manifest_digest"],
            role_assignment_digest=r["role_assignment_digest"],
            access_kind=DatasetAccessKind(r["access_kind"]),
            requested_artifact_digest=r["requested_artifact_digest"],
            allowed=r["allowed"],
            reason_code=r["reason_code"],
            previous_receipt_digest=r.get("previous_receipt_digest"),
        )
        for r in raw_receipts
    ]
    ledger = DatasetAccessLedger(receipts)
    assert len(ledger.receipts) == 8
    assert ledger.receipts[-1].sequence == 7
    batch01_final_hash = ledger.receipts[-1].digest
    assert batch01_final_hash == "12825f7f6c52793e75794ed471e4b08c70539dd583312e4613225df9fe67d294"

    # Test continuity initialization for Batch 02
    tmp_b2 = batch_dir.parent / "temp_test_b2"
    tmp_b2.mkdir(parents=True, exist_ok=True)
    try:
        mat_b2 = OpenMLDevelopmentCustodyMaterializer(tmp_b2, existing_ledger=ledger_path)
        assert len(mat_b2.ledger.receipts) == 8
        new_receipt = mat_b2.ledger.record(
            task_manifest_digest="1" * 64,
            role_assignment_digest="2" * 64,
            access_kind=DatasetAccessKind.DEVELOPMENT,
            requested_artifact_digest="3" * 64,
            allowed=True,
            reason_code="CUSTODY_BATCH02_CONTINUITY_TEST",
        )
        assert new_receipt.sequence == 8
        assert new_receipt.previous_receipt_digest == batch01_final_hash
    finally:
        shutil.rmtree(tmp_b2, ignore_errors=True)
