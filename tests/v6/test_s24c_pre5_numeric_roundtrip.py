"""Task 146606 numeric parsing regression, with a bounded source-derived fixture."""

from __future__ import annotations

import json
from pathlib import Path

from backend.automl.v6.materialization import materialize_dataset
from backend.automl.v6.materialization_parity import verify_materialization_parity


def test_source_decimal_survives_arrow_materialization(tmp_path: Path) -> None:
    source = tmp_path / "source.arff"
    source.write_text(
        "@relation task_146606_numeric_probe\n"
        "@attribute class {0,1}\n"
        "@attribute lepton_eta numeric\n"
        "@data\n"
        "0,-0.00395003100857139\n"
        "1,-0.000819110195152462\n"
        "0,0.00152630265802145\n"
        "1,0.00297095812857151\n",
        encoding="utf-8",
    )
    split = tmp_path / "split.json"
    split.write_text(json.dumps({
        "inner_fit_row_ids": ["0", "1"],
        "inner_search_validation_row_ids": ["2"],
        "outer_train_row_ids": ["0", "1", "2"],
        "outer_evaluation_row_ids": ["3"],
    }), encoding="utf-8")
    manifest, _ = materialize_dataset(
        arff_path=source,
        target_col="class",
        class_vocabulary=("0", "1"),
        snapshot_manifest_digest="a" * 64,
        task_manifest_digest="b" * 64,
        output_artifact_path=tmp_path / "source.arrow",
    )
    attestation = verify_materialization_parity(
        task_id=146606,
        source_arff_path=source,
        materialization_manifest=manifest,
        split_manifest_path=split,
    )
    assert attestation.parity_result == "EXACT_EQUALITY"
