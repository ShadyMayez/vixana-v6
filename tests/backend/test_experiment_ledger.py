"""Phase 15 — ledger and promotion protocol.

EL-6 is the mechanism the phase exists for: querying before evaluating, so a rejected
specification is not silently re-run. EL-10 keeps the futility exit reachable.
"""
from __future__ import annotations

import pytest

from backend.accuracy import experiment_ledger as EL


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


def _entry(**kw) -> EL.LedgerEntry:
    spec = kw.pop("specification", {"family": "lightgbm", "features": ["a", "b"]})
    base = dict(
        experiment_id=EL.specification_hash(spec),
        phase="6", hypothesis="a default GBDT beats the linear pipeline",
        specification=spec, fold_digest="d" * 16,
        result={"mean": 0.62, "sd": 0.02},
        paired_delta={"comparator": "linear_default", "mean_delta": 0.025, "paired_mde": 0.017},
        verdict="promoted", reason="exceeds paired MDE",
    )
    base.update(kw)
    return EL.LedgerEntry(**base)


def test_el1_identical_specifications_hash_identically() -> None:
    a = EL.specification_hash({"family": "x", "n": 1})
    b = EL.specification_hash({"n": 1, "family": "x"})
    assert a == b


def test_el2_a_different_specification_hashes_differently() -> None:
    assert EL.specification_hash({"n": 1}) != EL.specification_hash({"n": 2})


def test_el3_an_empty_hypothesis_is_refused() -> None:
    """Written before the run, or it is not a hypothesis."""
    with pytest.raises(EL.LedgerError, match="hypothesis"):
        _entry(hypothesis="   ")


def test_el4_a_paired_delta_without_a_named_comparator_is_refused() -> None:
    with pytest.raises(EL.LedgerError, match="name its comparator"):
        _entry(paired_delta={"mean_delta": 0.02, "paired_mde": 0.01})


def test_el5_unknown_verdicts_and_tiers_are_refused() -> None:
    with pytest.raises(EL.LedgerError, match="unknown verdict"):
        _entry(verdict="looks_good")
    with pytest.raises(EL.LedgerError, match="unknown tier"):
        _entry(tier="vibes")


def test_el6_a_rejected_specification_cannot_be_rerun_without_a_new_reason() -> None:
    """THE MECHANISM. Query before evaluating."""
    spec = {"family": "extra_trees", "features": ["a"]}
    ledger = EL.ExperimentLedger()
    ledger.record(_entry(specification=spec, experiment_id=EL.specification_hash(spec),
                         verdict="rejected", reason="delta -0.0112, within noise"))
    with pytest.raises(EL.RejectionReRun, match="stated new reason"):
        ledger.assert_not_previously_rejected(spec)


def test_el7_a_stated_new_reason_permits_the_rerun() -> None:
    spec = {"family": "extra_trees"}
    ledger = EL.ExperimentLedger()
    ledger.record(_entry(specification=spec, experiment_id=EL.specification_hash(spec),
                         verdict="rejected", reason="within noise"))
    ledger.assert_not_previously_rejected(spec, new_reason="baseline changed after de-leaking")


def test_el8_a_promoted_specification_does_not_block_reuse() -> None:
    spec = {"family": "lightgbm"}
    ledger = EL.ExperimentLedger()
    ledger.record(_entry(specification=spec, experiment_id=EL.specification_hash(spec)))
    ledger.assert_not_previously_rejected(spec)


@pytest.mark.parametrize(
    ("delta", "mde", "consistency", "expected"),
    [
        (0.025, 0.017, 1.00, "promoted"),
        (0.010, 0.017, 1.00, "rejected"),   # inside the MDE
        (-0.030, 0.017, 1.00, "rejected"),  # wrong direction
        (0.030, 0.017, 0.60, "rejected"),   # inconsistent
    ],
)
def test_el9_one_promotion_rule_applied_identically(delta, mde, consistency, expected) -> None:
    verdict, reason = EL.ExperimentLedger().promotion_decision(
        mean_delta=delta, paired_mde=mde, directional_consistency=consistency
    )
    assert verdict == expected
    assert reason


def test_el10_futility_is_reachable_and_states_the_result() -> None:
    """A negative answer is a RESULT, not a reason to keep spending."""
    ledger = EL.ExperimentLedger()
    ledger.record(_entry(verdict="rejected", reason="within noise",
                         paired_delta={"comparator": "lightgbm_default", "mean_delta": 0.001}))
    out = ledger.futility_check(baseline_name="lightgbm_default")
    assert out["futile"] is True
    assert "the remaining lever is data, not modelling" in out["statement"]


def test_el11_futility_is_not_declared_when_something_did_beat_the_baseline() -> None:
    ledger = EL.ExperimentLedger()
    ledger.record(_entry(paired_delta={"comparator": "lightgbm_default", "mean_delta": 0.03}))
    assert ledger.futility_check(baseline_name="lightgbm_default")["futile"] is False


def test_el12_the_ledger_round_trips_through_disk(tmp_path) -> None:
    ledger = EL.ExperimentLedger()
    ledger.record(_entry())
    path = tmp_path / "ledger.json"
    ledger.write(path)
    reloaded = EL.ExperimentLedger.load(path)
    assert len(reloaded) == 1
    assert reloaded.entries[0].experiment_id == ledger.entries[0].experiment_id


def test_el13_begin_reserves_the_specification_before_a_result_exists() -> None:
    ledger = EL.ExperimentLedger()
    reservation = ledger.begin(
        phase="7", hypothesis="fold-local pooling improves the baseline",
        specification={"family": "linear", "feature_group": "rare_pooling"},
        fold_digest="f" * 16,
    )
    entry = ledger.complete(
        reservation,
        result={"mean": 0.61},
        paired_delta={"comparator": "linear_default", "mean_delta": 0.0},
        verdict="rejected",
        reason="within paired MDE",
    )
    assert entry.experiment_id == reservation.experiment_id
    assert len(ledger) == 1


def test_el14_complete_cannot_record_a_rejected_specification_without_a_new_reason() -> None:
    spec = {"family": "linear", "feature_group": "rare_pooling"}
    ledger = EL.ExperimentLedger()
    first = ledger.begin(phase="7", hypothesis="test pooling", specification=spec,
                         fold_digest="f" * 16)
    ledger.complete(first, result={"mean": 0.6},
                    paired_delta={"comparator": "linear_default", "mean_delta": 0.0},
                    verdict="rejected", reason="within paired MDE")
    with pytest.raises(EL.RejectionReRun, match="stated new reason"):
        ledger.begin(phase="7", hypothesis="repeat pooling", specification=spec,
                     fold_digest="f" * 16)


def test_el15_record_refuses_an_identifier_not_bound_to_the_specification() -> None:
    with pytest.raises(EL.LedgerError, match="content hash"):
        EL.ExperimentLedger().record(_entry(experiment_id="not-a-specification-hash"))


def test_el16_no_fixture_column_name_appears_in_the_module() -> None:
    from pathlib import Path
    source = Path(EL.__file__).read_text(encoding="utf-8")
    assert _fixture_tokens_in(source) == []
