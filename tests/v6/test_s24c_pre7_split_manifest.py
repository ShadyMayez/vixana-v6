"""PRE7 frozen-custody split validation without scientific execution."""

from __future__ import annotations

import json
import shutil
from copy import deepcopy
from pathlib import Path

import pytest


@pytest.fixture(autouse=True)
def cleanup_pre7_scratch(tmp_path: Path):
    yield
    shutil.rmtree(tmp_path, ignore_errors=True)

from backend.automl.v6.canonical import canonical_digest
from backend.automl.v6.successor_runner import FROZEN_SPLIT_MANIFEST_LIMIT_BYTES, SuccessorRunner


ROOT = Path(__file__).resolve().parents[2]
ROSTER = json.loads(
    (ROOT / "backend/outputs/protocol/tier_c_binary_logloss_p2_roster_v1.json").read_text()
)


def _frozen_case(task_id: int) -> dict:
    entry = next(row for row in ROSTER["entries"] if row["openml_task_id"] == task_id)
    snapshot = json.loads((ROOT / entry["snapshot_manifest_path"]).read_text())
    task_manifest = json.loads((ROOT / entry["task_manifest_path"]).read_text())
    role_assignment = json.loads((ROOT / entry["dataset_role_assignment_path"]).read_text())
    return {
        "path_value": entry["development_nested_split_manifest_path"],
        "expected_digest": entry["development_nested_split_manifest_digest"],
        "task_id": task_id,
        "dataset_id": entry["openml_dataset_id"],
        "snapshot": snapshot,
        "task_manifest": task_manifest,
        "role_assignment": role_assignment,
    }


def _copied_case(tmp_path: Path) -> tuple[SuccessorRunner, dict, Path, dict]:
    case = _frozen_case(15)
    source = ROOT / case["path_value"]
    target = tmp_path / case["path_value"]
    target.parent.mkdir(parents=True)
    shutil.copy2(source, target)
    return SuccessorRunner(tmp_path), case, target, json.loads(source.read_text())


def _replace(path: Path, payload: dict) -> None:
    path.write_text(json.dumps(payload, sort_keys=True))


@pytest.mark.parametrize("task_id", [189354, 359994])
def test_genuine_frozen_large_split_manifest_has_a_dedicated_reader(task_id: int) -> None:
    runner = SuccessorRunner(ROOT)
    case = _frozen_case(task_id)
    path = ROOT / case["path_value"]
    assert path.stat().st_size > 8 * 1024 * 1024
    payload = runner._read_frozen_split_manifest(**case)
    assert payload["schema_version"] == "vixana.v6.development-nested-split-manifest/1.0"
    assert payload["openml_task_id"] == task_id
    assert canonical_digest(payload) == case["expected_digest"]


def test_generic_json_reader_still_rejects_eight_mib_plus_one(tmp_path: Path) -> None:
    oversized = tmp_path / "ordinary.json"
    with oversized.open("wb") as stream:
        stream.truncate(8 * 1024 * 1024 + 1)
    with pytest.raises(ValueError, match="size limit"):
        SuccessorRunner(tmp_path)._read_json(oversized)


def test_split_reader_rejects_64_mib_plus_one_before_parsing(tmp_path: Path) -> None:
    runner, case, path, _payload = _copied_case(tmp_path)
    with path.open("wb") as stream:
        stream.truncate(FROZEN_SPLIT_MANIFEST_LIMIT_BYTES + 1)
    with pytest.raises(ValueError, match="split size limit"):
        runner._read_frozen_split_manifest(**case)


def test_split_reader_rejects_untrusted_root_and_symlink(tmp_path: Path) -> None:
    runner, case, path, _payload = _copied_case(tmp_path)
    outside = tmp_path / "outside" / "split_manifest.json"
    outside.parent.mkdir()
    with outside.open("wb") as stream:
        stream.truncate(20 * 1024 * 1024)
    with pytest.raises(ValueError, match="trusted root"):
        runner._read_frozen_split_manifest(**{**case, "path_value": str(outside.relative_to(tmp_path))})
    alias = path.parent / "split_alias.json"
    alias.symlink_to(path)
    with pytest.raises(ValueError, match="symlink"):
        runner._read_frozen_split_manifest(**{**case, "path_value": str(alias.relative_to(tmp_path))})


@pytest.mark.parametrize("mutation", [
    lambda p: p.update(schema_version="development.split/1.0"),
    lambda p: p.update(unexpected_scientific_field="bad"),
    lambda p: p.pop("inner_fit_row_ids"),
    lambda p: p.update(openml_task_id=999),
    lambda p: p["outer_train_row_ids"].__setitem__(0, "-1"),
    lambda p: p["outer_train_row_ids"].__setitem__(0, "699"),
    lambda p: p["outer_train_row_ids"].__setitem__(0, 5),
    lambda p: p["outer_train_row_ids"].__setitem__(0, p["outer_train_row_ids"][1]),
    lambda p: p["outer_train_row_ids"].__setitem__(0, "9" * 1000),
    lambda p: p.update(split_id="x" * (9 * 1024 * 1024)),
])
def test_split_reader_rejects_malformed_structure(tmp_path: Path, mutation) -> None:
    runner, case, path, original = _copied_case(tmp_path)
    payload = deepcopy(original)
    mutation(payload)
    _replace(path, payload)
    case["expected_digest"] = canonical_digest(payload)
    with pytest.raises(ValueError, match="frozen split manifest"):
        runner._read_frozen_split_manifest(**case)


@pytest.mark.parametrize("raw", [
    b'{"schema_version":"a","schema_version":"b"}',
    b"[" * 1500 + b"0" + b"]" * 1500,
    b"\xff",
    b'{"junk":true}',
])
def test_split_reader_rejects_adversarial_json(tmp_path: Path, raw: bytes) -> None:
    runner, case, path, _payload = _copied_case(tmp_path)
    path.write_bytes(raw)
    with pytest.raises((ValueError, UnicodeError, RecursionError)):
        runner._read_frozen_split_manifest(**case)


def test_split_reader_rejects_wrong_dataset_digest_and_provenance(tmp_path: Path) -> None:
    runner, case, path, payload = _copied_case(tmp_path)
    with pytest.raises(ValueError, match="parent identity"):
        runner._read_frozen_split_manifest(**{**case, "dataset_id": 999})
    with pytest.raises(ValueError, match="parent identity"):
        runner._read_frozen_split_manifest(**{
            **case, "role_assignment": {**case["role_assignment"], "role": "LOCKED_EVALUATION"},
        })
    with pytest.raises(ValueError, match="canonical identity"):
        runner._read_frozen_split_manifest(**{**case, "expected_digest": "0" * 64})
    payload["inner_seed"] += 1
    _replace(path, payload)
    with pytest.raises(ValueError, match="inner_seed|canonical identity"):
        runner._read_frozen_split_manifest(**case)
