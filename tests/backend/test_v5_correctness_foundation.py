from __future__ import annotations

import pandas as pd
import pytest

from backend.brain.v5.benchmark_manifest import build_manifest, compare_manifests, write_immutable_manifest
from backend.brain.v5.legacy_adapters import legacy_build_manifest
from backend.brain.v5.data_transforms import FrequencyEncoder, OOFTargetEncoder
from backend.brain.v5.diagnostic_engine import development_classification_report


def test_benchmark_manifest_is_immutable_and_blocks_unlike_scores(tmp_path) -> None:
    df = pd.DataFrame({"x": [1, 2, 3, 4], "target": [0, 0, 1, 1], "_row_id": ["r0", "r1", "r2", "r3"]})
    manifest = legacy_build_manifest(run_id="run", dataset=df, target_name="target", task_type="binary", train_row_ids=["r0", "r1", "r2"], holdout_row_ids=["r3"], fold_assignments={"r0": 0, "r1": 1, "r2": 0})
    from pathlib import Path
    assert Path(write_immutable_manifest(tmp_path, manifest)).exists()
    changed = dict(manifest)
    changed["split_seed"] = 7
    assert compare_manifests(manifest, changed)["status"] == "invalid"
    changed = dict(manifest)
    changed["code_commit"] = "other"
    assert compare_manifests(manifest, changed)["status"] == "informational_only"
    changed["manifest_id"] = "different-contract"
    with pytest.raises(FileExistsError):
        write_immutable_manifest(tmp_path, changed)


def test_fold_local_frequency_and_oof_target_encoding_do_not_see_validation_values() -> None:
    train = pd.DataFrame({"category": ["a", "b", "c", "d"], "n": [1, 2, 3, 4]})
    frequency = FrequencyEncoder(["category"]).fit(train)
    assert frequency.transform(pd.DataFrame({"category": ["unseen"], "n": [5]}))["category_freq"].iloc[0] == 0.0
    # Each category is pure. In-sample encoding would be 0/1, while OOF values
    # receive the fold mean fallback because their category is unseen in train.
    encoded = OOFTargetEncoder(["category"], n_splits=2, random_state=42).fit_transform(train, pd.Series([0, 0, 1, 1]))
    assert set(encoded["category"].round(3)) == {0.5}


def test_development_diagnostic_is_oof_only_and_deterministic() -> None:
    report = development_classification_report([0, 0, 1, 1], [0, 1, 1, 1], [0.1, 0.8, 0.7, 0.9], fold_ids=[0, 1, 0, 1], manifest_id="m")
    assert report["scope"] == "development_oof_only"
    assert report["manifest_id"] == "m"
    assert report["accuracy_ci_95"] == development_classification_report([0, 0, 1, 1], [0, 1, 1, 1])["accuracy_ci_95"]
