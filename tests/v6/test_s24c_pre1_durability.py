from __future__ import annotations

from pathlib import Path

import pytest
import shutil


@pytest.fixture(autouse=True)
def cleanup_durability_scratch(tmp_path: Path):
    yield
    shutil.rmtree(tmp_path, ignore_errors=True)

from backend.automl.v6.manifest import write_json_exclusive
from backend.automl.v6.sealed_artifact import write_sealed_artifact
from backend.automl.v6.materialization import materialize_dataset


def test_sealed_writer_rejects_symlink_target_and_parent(tmp_path: Path) -> None:
    outside = tmp_path / "outside.json"
    outside.write_text("original")
    target = tmp_path / "linked.json"
    target.symlink_to(outside)
    with pytest.raises(ValueError, match="symlink"):
        write_sealed_artifact(target, {"changed": True})
    assert outside.read_text() == "original"

    actual_dir = tmp_path / "actual"
    actual_dir.mkdir()
    linked_dir = tmp_path / "linked_dir"
    linked_dir.symlink_to(actual_dir, target_is_directory=True)
    with pytest.raises(ValueError, match="symlink"):
        write_sealed_artifact(linked_dir / "artifact.json", {"changed": True})
    assert not (actual_dir / "artifact.json").exists()


def test_receipt_writer_fsyncs_parent_directory(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    called: list[Path] = []

    def record(path: Path) -> None:
        called.append(path)

    monkeypatch.setattr("backend.automl.v6.manifest.fsync_parent_directory", record)
    write_json_exclusive(tmp_path / "receipt.json", {"kind": "TEST"})
    assert called == [tmp_path]


def test_scientific_seal_fails_closed_on_directory_fsync_error(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    def fail(path: Path) -> None:
        raise OSError("directory fsync unavailable")

    monkeypatch.setattr("backend.automl.v6.sealed_artifact.fsync_parent_directory", fail)
    with pytest.raises(OSError, match="directory fsync unavailable"):
        write_sealed_artifact(tmp_path / "artifact.json", {"kind": "TEST"})


def test_materializer_never_replaces_existing_arrow_or_manifest(tmp_path: Path) -> None:
    source = tmp_path / "source.arff"
    source.write_text(
        "@relation test\n@attribute x numeric\n@attribute class {0,1}\n"
        "@data\n1,0\n2,1\n3,0\n4,1\n", encoding="utf-8",
    )
    arrow = tmp_path / "output.arrow"
    manifest = tmp_path / "output.json"
    kwargs = dict(
        arff_path=source, target_col="class", class_vocabulary=("0", "1"),
        snapshot_manifest_digest="a" * 64, task_manifest_digest="b" * 64,
        output_artifact_path=arrow, output_manifest_path=manifest,
    )
    materialize_dataset(**kwargs)
    first_arrow, first_manifest = arrow.read_bytes(), manifest.read_bytes()
    with pytest.raises(FileExistsError):
        materialize_dataset(**kwargs)
    assert (arrow.read_bytes(), manifest.read_bytes()) == (first_arrow, first_manifest)
