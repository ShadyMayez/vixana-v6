from __future__ import annotations

from copy import deepcopy
import json
import os
from pathlib import Path
import pwd
import subprocess
import sys

import pytest

from backend.accuracy.phase0_harness import (
    HarnessBindingError,
    build_harness_receipt,
    canonical_digest,
    mutated_component_digest,
    require_current_receipt,
    validate_receipt_integrity,
)
from backend.brain.v5 import v6_arms


REPO = Path(v6_arms.__file__).resolve().parents[3]
RECEIPT_PATH = REPO / "docs/accuracy/phase0_harness_receipt.json"
BOUND_COMPONENTS = (
    "code_revision",
    "dataset_manifest",
    "feature_schema_and_transforms",
    "split_and_fold_identities",
    "metric_and_threshold_policy",
    "seeds",
    "candidate_registry",
    "budget",
    "locked_environment",
)


@pytest.fixture(scope="module")
def current_receipt() -> dict[str, object]:
    return require_current_receipt(RECEIPT_PATH, repo_root=REPO)


def test_canonical_receipt_is_current_complete_and_deterministic(current_receipt):
    assert set(current_receipt["components"]) == set(BOUND_COMPONENTS)
    validate_receipt_integrity(current_receipt)
    rebuilt = build_harness_receipt(repo_root=REPO)
    assert rebuilt == current_receipt
    assert canonical_digest({
        key: value for key, value in current_receipt.items() if key != "receipt_digest"
    }) == current_receipt["receipt_digest"]


@pytest.mark.parametrize("component", BOUND_COMPONENTS)
def test_every_bound_component_discriminates_receipt(current_receipt, component):
    original_digest = current_receipt["receipt_digest"]
    changed_digest = mutated_component_digest(current_receipt, component)
    assert changed_digest != original_digest

    stale = deepcopy(current_receipt)
    stale["components"][component] = {
        "controlled_mutation": True,
        "original_component_digest": canonical_digest(current_receipt["components"][component]),
    }
    with pytest.raises(HarnessBindingError, match="receipt digest is invalid"):
        validate_receipt_integrity(stale)


def test_resigned_component_mutation_is_not_the_current_harness(current_receipt, tmp_path):
    changed = deepcopy(current_receipt)
    changed["components"]["budget"]["max_experiments"] += 1
    changed["receipt_digest"] = canonical_digest({
        key: value for key, value in changed.items() if key != "receipt_digest"
    })
    validate_receipt_integrity(changed)
    changed_path = tmp_path / "resigned-but-stale.json"
    changed_path.write_text(json.dumps(changed), encoding="utf-8")

    with pytest.raises(HarnessBindingError, match="does not match the current bound harness"):
        require_current_receipt(changed_path, repo_root=REPO)


def test_phase0_runner_fails_closed_outside_vixana_agent(tmp_path):
    artifact = tmp_path / "must-not-exist.json"
    invalid_declared_root = tmp_path / "deliberately-invalid-declared-root"
    environment = os.environ.copy()
    environment["VIXANA_PROJECT_ROOT"] = str(invalid_declared_root)
    completed = subprocess.run(
        [
            sys.executable,
            str(REPO / "backend/accuracy/phase0_run.py"),
            "--output",
            str(artifact),
        ],
        cwd=str(REPO),
        capture_output=True,
        text=True,
        check=False,
        env=environment,
    )
    assert completed.returncode == 2
    if pwd.getpwuid(os.geteuid()).pw_name == "vixana-agent":
        assert "PHASE0_REFUSED: Phase0RootMismatch: root mismatch:" in completed.stderr
        assert f"declared={invalid_declared_root}" in completed.stderr
    else:
        assert "required 'vixana-agent'" in completed.stderr
    assert not artifact.exists()
