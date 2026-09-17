"""Phase 16 — freeze manifest, dry run, and readiness."""
from __future__ import annotations

import pytest

from backend.accuracy import confirmation_freeze as CF


def _fixture_tokens_in(source: str) -> list[str]:
    """Identifier-boundary match, not substring.

    Substring matching flags "Age" inside "Agent" and would flag a column named "ID"
    almost everywhere. The rule is about identifiers, so the match must be too.
    """
    import re

    tokens = ("Drafted", "School", "Position", "Position_Type", "Player_Type",
              "Sprint_40yd", "Vertical_Jump", "Bench_Press_Reps", "Broad_Jump",
              "Agility_3cone", "Shuttle", "yield_grams", "Age", "Year", "Id")
    return [t for t in tokens if re.search(rf"\b{re.escape(t)}\b", source)]


def _items(**over):
    base = {k: f"value_of_{k}" for k in CF.REQUIRED_FREEZE_KEYS}
    base["model_bytes_digest"] = "a" * 64
    base["confirmation_criterion"] = {"criterion_ref": "crit-001", "floor": 0.60,
                                      "direction": "greater_is_better", "metric": "balanced_accuracy"}
    base.update(over)
    return base


def test_cf1_an_incomplete_manifest_is_refused() -> None:
    items = _items(); del items["decision_threshold"]
    with pytest.raises(CF.FreezeError, match="missing required items"):
        CF.FreezeManifest.build(items)


def test_cf2_the_manifest_digest_is_content_bound() -> None:
    a = CF.FreezeManifest.build(_items())
    b = CF.FreezeManifest.build(_items(budget="different"))
    assert a.manifest_digest != b.manifest_digest
    assert CF.FreezeManifest.build(_items()).manifest_digest == a.manifest_digest


@pytest.mark.parametrize("value", [None, "", {}, []])
def test_cf2b_required_freeze_values_cannot_be_null_or_empty(value) -> None:
    with pytest.raises(CF.FreezeError, match="unbound required items"):
        CF.FreezeManifest.build(_items(model_bytes_digest=value))


def test_cf2c_model_bytes_must_bind_a_real_sha256_digest() -> None:
    with pytest.raises(CF.FreezeError, match="SHA-256"):
        CF.FreezeManifest.build(_items(model_bytes_digest="model.pkl"))


def test_cf3_a_null_criterion_ref_is_caught_at_freeze_not_at_the_event() -> None:
    """B-1. Discovering this at the event means discovering it after reservation."""
    m = CF.FreezeManifest.build(_items(confirmation_criterion={"criterion_ref": None}))
    with pytest.raises(CF.CriterionUnavailable, match="INCONCLUSIVE"):
        m.assert_criterion_registered()


def test_cf4_readiness_lists_every_blocker_independently() -> None:
    m = CF.FreezeManifest.build(_items(confirmation_criterion={"criterion_ref": None}))
    out = m.readiness(dry_run_passed=False, entitlement_fresh=False)
    assert out["ready"] is False
    assert len(out["blockers"]) == 3


def test_cf5_readiness_requires_all_three() -> None:
    m = CF.FreezeManifest.build(_items())
    assert m.readiness(dry_run_passed=True, entitlement_fresh=True)["ready"] is True
    assert m.readiness(dry_run_passed=True, entitlement_fresh=False)["ready"] is False
    assert m.readiness(dry_run_passed=False, entitlement_fresh=True)["ready"] is False


def test_cf6_a_dry_run_handed_protected_rows_is_refused() -> None:
    """The one thing a dry run must never do is spend what it protects."""
    m = CF.FreezeManifest.build(_items())
    with pytest.raises(CF.FreezeError, match="protected rows"):
        CF.dry_run(m, ["r1", "r2", "sealed_7"], lambda p, r: {}, protected_row_ids=["sealed_7"])


def test_cf7_a_clean_dry_run_executes_the_whole_path() -> None:
    m = CF.FreezeManifest.build(_items())
    seen = {}

    def evaluate(payload, rows):
        seen["payload"] = payload
        seen["rows"] = rows
        return {"score": 0.61, "verdict": "PASS"}

    out = CF.dry_run(m, ["r1", "r2"], evaluate, protected_row_ids=["sealed_1"])
    assert out["executed"] is True
    assert out["protected_rows_touched"] == 0
    assert out["outcome"]["verdict"] == "PASS"
    assert seen["payload"]["confirmation_criterion"]["criterion_ref"] == "crit-001"


def test_cf8_an_empty_dry_run_slice_is_refused() -> None:
    m = CF.FreezeManifest.build(_items())
    with pytest.raises(CF.FreezeError, match="non-empty"):
        CF.dry_run(m, [], lambda p, r: {})


def test_cf9_a_prediction_with_nothing_surprising_is_refused() -> None:
    p = CF.Prediction(0.62, 0.59, 0.65, 0.0, "sampling_variance", True, [])
    with pytest.raises(CF.FreezeError, match="not a prediction"):
        p.to_dict()


def test_cf10_a_complete_prediction_records_its_surprises() -> None:
    p = CF.Prediction(0.62, 0.59, 0.65, 0.0, "sampling_variance", True,
                      ["a score above 0.70 would mean the leak is still present"])
    assert p.to_dict()["what_would_surprise"]


def test_cf11_no_fixture_column_name_appears_in_the_module() -> None:
    from pathlib import Path
    source = Path(CF.__file__).read_text(encoding="utf-8")
    assert _fixture_tokens_in(source) == []
