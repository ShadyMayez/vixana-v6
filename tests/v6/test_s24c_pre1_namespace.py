from __future__ import annotations

from pathlib import Path

import pytest

from backend.automl.v6.tier_c_campaign import run_full_campaign
from backend.automl.v6.successor_runner import SuccessorRunner


def test_historical_campaign_execution_is_refused_before_side_effects(tmp_path: Path) -> None:
    manifest = tmp_path / "historical.json"
    manifest.write_text('{"experiment_identity":"TIER_C_ARM3_VS_ARM2_SUPERIORITY_V4"}')
    output = tmp_path / "confirmatory_run_v4"
    with pytest.raises(RuntimeError, match="LEGACY_CAMPAIGN_EXECUTION_DISABLED"):
        run_full_campaign(manifest, output, execute_authorized=True)
    assert not output.exists()


def test_successor_runner_requires_future_sealed_spec_before_side_effects(tmp_path: Path) -> None:
    runner = SuccessorRunner(tmp_path)
    with pytest.raises(ValueError, match="SEALED_SUCCESSOR_SPECIFICATION_REQUIRED"):
        runner.preflight(
            specification_path=None,
            expected_specification_digest="0" * 64,
        )
    assert not runner.output_root.exists()


def test_successor_runner_rejects_historical_namespace_without_writes(tmp_path: Path) -> None:
    from backend.automl.v6.canonical import canonical_digest
    import json

    runner = SuccessorRunner(tmp_path)
    runner.specification_root.mkdir(parents=True)
    spec = {
        "schema_version": "vixana.v6.successor-experiment-specification/1.0",
        "run_namespace_id": "confirmatory_run_v4",
        "scientific_mode": "NEW_SUCCESSOR_EXPERIMENT",
    }
    path = runner.specification_root / "synthetic.json"
    path.write_text(json.dumps(spec), encoding="utf-8")
    with pytest.raises(ValueError, match="closed historical experiment namespace"):
        runner.preflight(
            specification_path=path,
            expected_specification_digest=canonical_digest(spec),
        )
    assert not runner.output_root.exists()
