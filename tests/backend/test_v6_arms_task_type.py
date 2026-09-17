"""Package F — the modelling path branches on task_type, not on a study's name.

Before F, ``_estimator``, ``_fold_assignment``, ``_metric_score``,
``_baseline_out_of_fold`` and ``_fit_search_candidate`` each asked
``study == "v6_cls"`` with an implicit ``else`` meaning regression. Package C removed
that fallback from data *loading*; it survived in *modelling*, so a third study would
have been silently scored as a regression.

The digests below were frozen by running ``run_development_arm`` BEFORE the edit.
"""
from __future__ import annotations

import hashlib
import json
from pathlib import Path

import pytest

from backend.brain.v5 import v6_arms

# Frozen pre-Package-F. External reference values; do not recompute from the code.
FROZEN = {
    "v6_cls": {
        "candidate_digest": "7fc5ee4cf3a4309287c1490dd20e9d2b84820357ec68e387f211595c7a7579bd",
        "identity_digest": "4e7aa955e1646da6da8b3694eab6278d95bba75db7a3b5b19c9712c396a51721",
        "finalist_digest": "82ed8ee5ca798eb580fec4f51df74e1866257332824069a4685f2c49b6613c35",
        "fit_evidence_digest": "ee5b7684e122f2f2ed488e669048546aa69894610756cc98b7b06e7d3b92fd6c",
        "search_n": 1820,
    },
    "v6_reg": {
        "candidate_digest": "56b8bdd885ee853cfc6c6a1d646a1add71b6fa9e42bdd42a7eaef25fa418e470",
        "identity_digest": "427effbe8d463757b042495e459a292973b68df5826c5d15652c147173744cd0",
        "finalist_digest": "c4a6f0f121b14bc9432a2cb7b9f9d4b17918f6d3058c80a7efacd77e380780f3",
        "fit_evidence_digest": "c13664db750ea1b9cb4807aeb687cef85abe3e03737395d33ea05401429d0f4e",
        "search_n": 5916,
    },
}


def _digest(value: object) -> str:
    return hashlib.sha256(json.dumps(value, sort_keys=True, default=str).encode()).hexdigest()


@pytest.mark.parametrize("study", sorted(FROZEN))
def test_f1_development_arm_is_byte_identical_after_de_branching(study: str) -> None:
    expected = FROZEN[study]
    result = v6_arms.run_development_arm(arm="A_deterministic", study=study, dry_run=False)
    assert result.candidate_digest == expected["candidate_digest"]
    assert result.identity_digest == expected["identity_digest"]
    assert _digest(result.finalist) == expected["finalist_digest"]
    assert _digest(result.fit_evidence) == expected["fit_evidence_digest"]
    assert len(result.search_identities_received) == expected["search_n"]
    assert result.protected_rows_received == 0


def _minimal_manifest(root: Path, study: str, task_type: str) -> None:
    (root / "docs" / "studies").mkdir(parents=True, exist_ok=True)
    (root / "docs" / "studies" / f"{study}.json").write_text(
        json.dumps({
            "study_id": study,
            "source_path": "data/x.csv",
            "task_type": task_type,
            "target_column": "outcome",
            "target_normalization": None,
            "feature_exclusions": [],
            "group_key": None,
            "time_key": None,
            "time_policy": {"ordering": None, "expected_order": None},
            "custody_receipt_path": "custody/x.json",
            "expectations": {
                "dataset_sha256": {"binding_expectation": {
                    "value": "0" * 64, "source": "unit test", "reason": "unit test"}},
                "row_count": 1,
                "search_count": 1,
            },
        }),
        encoding="utf-8",
    )


@pytest.mark.parametrize(
    ("task_type", "expect_classification"),
    [("binary", True), ("regression", False)],
)
def test_f2_task_type_not_study_name_decides_the_modelling_branch(
    tmp_path: Path, task_type: str, expect_classification: bool
) -> None:
    """CAPABILITY PROBE.

    A study named nothing like ``v6_cls`` but declaring ``task_type: binary`` must be
    treated as a classification. Under the old ``study == "v6_cls"`` test it would have
    fallen through to the regression branch.
    """
    study = "totally_unrelated_study"
    _minimal_manifest(tmp_path, study, task_type)
    assert v6_arms._task_type(study, str(tmp_path)) == task_type
    assert v6_arms._is_classification(study, str(tmp_path)) is expect_classification


def test_f3_no_study_name_comparison_remains_in_the_modelling_path() -> None:
    """The literal is gone from code, not merely shadowed by the helper."""
    source = Path(v6_arms.__file__).read_text(encoding="utf-8")
    code_lines = [
        line for line in source.splitlines()
        if 'study == "v6_cls"' in line and not line.strip().startswith(("#", '"', "'"))
        and "Before Package F" not in line
    ]
    assert code_lines == []
