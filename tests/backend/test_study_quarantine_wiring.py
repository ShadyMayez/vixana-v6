"""The study's quarantine must reach the code that builds model inputs.

The audit disqualified two columns and nothing enforced it. A finding the next stage does
not consume is decoration, and this project has been burned by exactly that shape before
(machinery with no production caller).
"""
from __future__ import annotations

import pandas as pd
import pytest

from backend.brain.v5 import v6_arms
from backend.studies import IncompleteStudySpec, load_study_spec

REPO = v6_arms._REPO


def test_qw1_the_study_declares_its_quarantine() -> None:
    spec = load_study_spec("v6_cls", repo_root=REPO)
    assert spec.quarantined_columns == ("Age", "Id")


def test_qw2_a_study_declaring_none_gets_none() -> None:
    assert load_study_spec("v6_reg", repo_root=REPO).quarantined_columns == ()


def test_qw3_feature_frame_without_a_quarantine_is_unchanged() -> None:
    """Byte-equivalence for every existing caller, including the frozen evidence path.

    Default-empty is what lets this land without rewriting results whose only proof of
    integrity is that they still reproduce.
    """
    frame, target = v6_arms._committed_source_frame("v6_cls")
    default = v6_arms._feature_frame(frame, target)
    assert "Age" in default.columns and "Id" in default.columns
    assert list(default.columns) == [c for c in frame.columns if c not in (target, "_row_id")]


def test_qw4_feature_frame_honours_a_declared_quarantine() -> None:
    frame, target = v6_arms._committed_source_frame("v6_cls")
    spec = load_study_spec("v6_cls", repo_root=REPO)
    guarded = v6_arms._feature_frame(frame, target, quarantine=spec.quarantined_columns)
    assert "Age" not in guarded.columns
    assert "Id" not in guarded.columns
    assert len(guarded.columns) == len(v6_arms._feature_frame(frame, target).columns) - 2


def test_qw5_quarantining_a_column_that_does_not_exist_is_harmless() -> None:
    frame, target = v6_arms._committed_source_frame("v6_reg")
    assert list(v6_arms._feature_frame(frame, target, quarantine=["nope"]).columns) == \
           list(v6_arms._feature_frame(frame, target).columns)


def test_qw6_a_malformed_quarantine_declaration_fails_closed(tmp_path) -> None:
    import json

    (tmp_path / "docs" / "studies").mkdir(parents=True)
    base = json.loads((REPO / "docs" / "studies" / "v6_reg.json").read_text())
    base["study_id"] = "bad_quarantine"
    base["quarantined_columns"] = "Age"  # a string, not a list
    (tmp_path / "docs" / "studies" / "bad_quarantine.json").write_text(json.dumps(base))
    with pytest.raises(IncompleteStudySpec, match="quarantined_columns must be a list"):
        load_study_spec("bad_quarantine", repo_root=tmp_path)


def test_qw7_the_rationale_is_recorded_next_to_the_decision() -> None:
    """A quarantine without a stated reason becomes folklore."""
    import json

    manifest = json.loads((REPO / "docs" / "studies" / "v6_cls.json").read_text())
    rationale = manifest["quarantine_rationale"]
    assert set(rationale) == {"Age", "Id"}
    assert "POST-OUTCOME" in rationale["Age"]
    assert "0.6935" in rationale["Age"]


def test_qw8_the_confirmation_scorer_resolves_the_studys_quarantine() -> None:
    """THE LIVE PATH. This is the component that produced 0.8292 with Age in the features."""
    from backend.brain.v5.v6_confirmation_scorer import _study_quarantine

    assert _study_quarantine("v6_cls") == ("Age", "Id")
    assert _study_quarantine("v6_reg") == ()


def test_qw9_the_scorer_actually_passes_the_quarantine_to_the_feature_builder() -> None:
    """Resolving the list is not the same as using it.

    A recording wrapper captures what _feature_frame was actually called with, so this
    fails if someone computes the quarantine and then forgets to pass it -- which is the
    likely way this regresses.
    """
    import pandas as pd
    import pytest as _pytest

    from backend.brain.v5 import v6_confirmation_scorer as scorer

    seen: list[tuple] = []
    real = v6_arms._feature_frame

    def recording(frame, target, **kwargs):
        seen.append(tuple(kwargs.get("quarantine", ())))
        return real(frame, target, **kwargs)

    frame, target = v6_arms._committed_source_frame("v6_cls")
    small = frame.head(40).copy()
    original = scorer.v6_arms._feature_frame
    scorer.v6_arms._feature_frame = recording
    try:
        with _pytest.raises(Exception):
            # The fit itself is irrelevant and may fail on a 40-row slice; what matters is
            # what _feature_frame was handed before anything else happens.
            scorer._fit_and_score("v6_cls", "not_a_real_candidate", small, small, target)
    finally:
        scorer.v6_arms._feature_frame = original

    assert seen, "the scorer never called the feature builder"
    assert all(q == ("Age", "Id") for q in seen), f"quarantine not passed through: {seen}"
