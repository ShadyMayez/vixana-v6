"""Package C — v6_arms de-branching, byte-level equivalence and fail-closed behaviour.

The frame/search digests below were frozen BEFORE any edit to ``v6_arms.py``. They are
external reference values: a test that recomputed them from the code under test could not
detect that code being wrong.
"""
from __future__ import annotations

import hashlib
import json
from pathlib import Path

import pandas as pd
import pytest

from backend.brain.v5 import v6_arms

REPO = Path(__file__).resolve().parents[2]

# Frozen before Package C. Do not recompute these from v6_arms.
FROZEN = {
    "v6_cls": {
        "target": "Drafted",
        "frame_rows": 2781,
        "frame_cols": 17,
        "frame_digest": "563def873e75bdeb2b71f7a85d85938d3f8116a92053f9c5b6415da2dc761051",
        "search_rows": 1820,
        "search_digest": "72f8b6bfb841fc4dd77018d1666309c6cf618d8722bf911f16ff78cedc207454",
    },
    "v6_reg": {
        "target": "yield_grams",
        "frame_rows": 14400,
        "frame_cols": 10,
        "frame_digest": "5f65ceb375f9cc04fddd2dfde07148f8478b7a447cba99c791dfa375bd8c1b36",
        "search_rows": 5916,
        "search_digest": "0effde612416068dadb37a553d5e413a2d6880ecfce869e03a8cca91e00faf17",
    },
}


def _digest(frame: pd.DataFrame) -> str:
    return hashlib.sha256(
        pd.util.hash_pandas_object(frame, index=True).values.tobytes()
    ).hexdigest()


@pytest.mark.parametrize("study", sorted(FROZEN))
def test_c1_committed_source_frame_is_byte_identical_to_the_pre_package_frame(study: str) -> None:
    """C-1/C-2: de-branching must not move a single byte of either study's frame."""
    expected = FROZEN[study]
    frame, target = v6_arms._committed_source_frame(study)
    assert target == expected["target"]
    assert len(frame) == expected["frame_rows"]
    assert len(frame.columns) == expected["frame_cols"]
    assert _digest(frame) == expected["frame_digest"]


@pytest.mark.parametrize("study", sorted(FROZEN))
def test_c3_custody_selected_frame_is_byte_identical_to_the_pre_package_selection(study: str) -> None:
    """C-3/C-4: SEARCH delivery, including order and content bindings, is unchanged."""
    expected = FROZEN[study]
    frame, target = v6_arms._committed_source_frame(study)
    identities, _digest_unused, _sealed = v6_arms._load_custody_membership(study)
    selected = v6_arms._custody_selected_frame(frame, identities, study, target)
    assert len(selected) == expected["search_rows"]
    assert _digest(selected) == expected["search_digest"]


def test_c6_unknown_study_never_silently_becomes_regression() -> None:
    """C-6: THE defect this package exists to remove.

    The old ``if study == 'v6_cls' / else`` sent every unrecognised study down the
    regression branch, yielding a real frame with target ``yield_grams``.
    """
    with pytest.raises(Exception) as excinfo:
        v6_arms._committed_source_frame("definitely_not_a_study")
    # The failure must name the study and must not be a silent regression delivery.
    assert "definitely_not_a_study" in str(excinfo.value)


def test_c6b_unknown_study_is_rejected_by_request_validation() -> None:
    with pytest.raises(ValueError, match="definitely_not_a_study"):
        v6_arms._validate_request("A_deterministic", "definitely_not_a_study")


def _third_study_repo(root: Path) -> Path:
    """Build a repo root whose ONLY study is a third one v6_arms has never seen.

    Deliberately not a copy of a v6 manifest: different target, group and time names,
    a single digest, and no recorded_evidence. A fixture shaped to match the existing
    studies would test the schema against itself.
    """
    (root / "docs" / "studies").mkdir(parents=True)
    (root / "data").mkdir()
    (root / "custody").mkdir()
    source = root / "data" / "assay.csv"
    rows = ["spec_id,run_block,lab_code,reading,positive"]
    rows += [f"{i},{700 + (i % 3)},L{i % 2},{i * 1.5},{i % 2}" for i in range(30)]
    source.write_text("\n".join(rows) + "\n", encoding="utf-8")
    digest = hashlib.sha256(source.read_bytes()).hexdigest()
    empty = hashlib.sha256(b"").hexdigest()
    (root / "custody" / "assay_custody.json").write_text(
        json.dumps({
            "study": "lab_assay",
            "search": {
                "count": 30,
                "row_ids": [f"r{i}" for i in range(30)],
                "membership_digest": hashlib.sha256(b"lab_assay-membership").hexdigest(),
            },
            # A new study still owes explicit sealed commitments. Declaring zero is a
            # statement; omitting the section would let a study skip the accounting.
            "sealed": {
                "confirmation": {"count": 0, "content_digest": empty},
                "terminal": {"count": 0, "content_digest": empty},
            },
        }),
        encoding="utf-8",
    )
    (root / "docs" / "studies" / "lab_assay.json").write_text(
        json.dumps({
            "study_id": "lab_assay",
            "source_path": "data/assay.csv",
            "task_type": "binary",
            "target_column": "positive",
            "target_normalization": None,
            "feature_exclusions": ["spec_id"],
            "group_key": "lab_code",
            "time_key": "run_block",
            "time_policy": {"ordering": "ascending", "expected_order": None},
            "custody_receipt_path": "custody/assay_custody.json",
            "expectations": {
                "dataset_sha256": {"binding_expectation": {
                    "value": digest, "source": "test fixture", "reason": "test fixture"}},
                "row_count": 30,
                "search_count": 30,
            },
        }),
        encoding="utf-8",
    )
    return root


def test_c7_studies_are_derived_from_manifests_not_a_literal_tuple(tmp_path: Path) -> None:
    """C-7: CAPABILITY PROBE, not an equality check.

    Comparing ``_STUDIES`` to ``available_studies(REPO)`` proves nothing: both are
    ('v6_cls','v6_reg') whether the tuple is derived or hardcoded. The only thing that
    distinguishes them is a study neither list already contains.
    """
    root = _third_study_repo(tmp_path)
    assert v6_arms._studies(repo_root=root) == ("lab_assay",)


def test_c8_a_third_study_loads_through_v6_arms_without_source_edits(tmp_path: Path) -> None:
    """C-8: the two-key custody dict and the two-branch source switch are both gone."""
    root = _third_study_repo(tmp_path)
    frame, target = v6_arms._committed_source_frame("lab_assay", repo_root=root)
    assert target == "positive"
    assert len(frame) == 30
    identities, _digest_unused, _sealed = v6_arms._load_custody_membership(
        "lab_assay", repo_root=root
    )
    assert len(identities) == 30

    # Fill in the content bindings the way a custody producer would, then prove the
    # full selection path resolves per study rather than through a two-key dict.
    from backend.brain.v5.split_policy import binding_feature_columns, row_content_binding

    # Mirror the verifier's access pattern exactly. ``indexed.loc[label]`` and
    # ``iterrows()`` render mixed-dtype values differently, and the binding digests the
    # STRING rendering, so the two paths produce different digests for the same row.
    ordered = frame.set_index("_row_id", drop=False).loc[list(identities)]
    features = binding_feature_columns(ordered.columns, target)
    receipt_path = root / "custody" / "assay_custody.json"
    receipt = json.loads(receipt_path.read_text(encoding="utf-8"))
    receipt["search"]["row_content_bindings"] = {
        str(row["_row_id"]): row_content_binding(row, features)
        for _label, row in ordered.iterrows()
    }
    receipt_path.write_text(json.dumps(receipt), encoding="utf-8")

    selected = v6_arms._custody_selected_frame(
        frame, identities, "lab_assay", target, repo_root=root
    )
    assert len(selected) == 30


def test_c8b_custody_paths_resolve_through_the_study_spec() -> None:
    from backend.studies import load_study_spec

    for study in ("v6_cls", "v6_reg"):
        spec = load_study_spec(study, repo_root=REPO)
        artifact = json.loads(spec.custody_receipt_path.read_text(encoding="utf-8"))
        assert artifact["study"] == study


@pytest.mark.parametrize(
    "module_name",
    [
        "backend.brain.v5.isolated_scorer",
        "backend.brain.v5.v6_confirmation",
        "backend.brain.v5.v7b_deliberation",
        "backend.brain.v5.v7_ablation",
        "backend.brain.v5.v6_arms_frozen",
    ],
)
def test_c9_v6_evidence_modules_keep_their_frozen_two_study_cohort(module_name: str) -> None:
    """C-9: PROTECTION TEST — the V-6 cohort is a historical fact, not configuration.

    These modules describe the cohort as it was frozen and the entitlement as it was
    consumed. Making them manifest-driven would let a new manifest retroactively change
    what the V-6 cohort was.
    """
    import importlib

    module = importlib.import_module(module_name)
    assert module._STUDIES == ("v6_cls", "v6_reg")
