from __future__ import annotations

from dataclasses import replace

import pytest

from backend.automl.v6.lineage import RowSetIdentity
from backend.automl.v6.policies import MultiplicityMethod
from backend.automl.v6.preregistration import MdePlan, MdeStatus, OrderedRowIdentity
from tests.v6.gate3_fixtures import digest, make_gate3_fixture


def test_preregistration_binds_exact_hypothesis_family_and_comparison_config(tmp_path) -> None:
    fixture = make_gate3_fixture(tmp_path, challenger_count=2)
    preregistration = fixture.preregistration

    changed_config = replace(
        preregistration,
        comparison_config_digest=digest("different-comparison-config"),
    )

    assert preregistration.hypothesis_family_digest != changed_config.hypothesis_family_digest
    assert tuple(item.challenger_id for item in preregistration.hypotheses) == (
        "challenger_1",
        "challenger_2",
    )


def test_preregistration_rejects_hypothesis_family_with_missing_challenger(tmp_path) -> None:
    fixture = make_gate3_fixture(tmp_path, challenger_count=2)

    with pytest.raises(ValueError, match="exactly cover"):
        replace(fixture.preregistration, hypotheses=fixture.preregistration.hypotheses[:1])


def test_preregistration_rejects_single_comparison_policy_for_family(tmp_path) -> None:
    fixture = make_gate3_fixture(tmp_path, challenger_count=2)

    with pytest.raises(ValueError, match="single-comparison"):
        replace(
            fixture.preregistration,
            multiplicity_method=MultiplicityMethod.NONE_SINGLE_COMPARISON,
        )


def test_preregistration_rejects_partition_overlap(tmp_path) -> None:
    fixture = make_gate3_fixture(tmp_path)
    search, promotion, terminal = fixture.preregistration.partitions
    overlapping = replace(
        promotion,
        rows=RowSetIdentity.from_rows(("s1", "p2")),
        ordered_rows=OrderedRowIdentity(("p2", "s1")),
    )

    with pytest.raises(ValueError, match="must be disjoint"):
        replace(
            fixture.preregistration,
            partitions=(search, overlapping, terminal),
        )


def test_mde_unavailable_is_honest_and_does_not_invent_an_estimate() -> None:
    plan = MdePlan(
        status=MdeStatus.UNAVAILABLE,
        estimate=None,
        variance_source=None,
        assumptions=(),
        unavailable_reason="variance is unavailable before protected evaluation",
    )

    assert plan.estimate is None


def test_estimated_mde_requires_variance_source_and_assumptions() -> None:
    with pytest.raises(ValueError, match="variance source"):
        MdePlan(
            status=MdeStatus.ESTIMATED,
            estimate=0.05,
            variance_source=None,
            assumptions=("normal approximation",),
        )


def test_policy_identities_must_be_versioned_digest_identities(tmp_path) -> None:
    fixture = make_gate3_fixture(tmp_path)
    malformed = tuple(
        (name, "not-a-versioned-policy") if name == "promotion" else (name, identity)
        for name, identity in fixture.preregistration.policy_identities
    )

    with pytest.raises(ValueError, match="malformed"):
        replace(fixture.preregistration, policy_identities=malformed)


def test_row_paired_design_count_must_equal_promotion_membership(tmp_path) -> None:
    fixture = make_gate3_fixture(tmp_path)
    wrong_count = replace(
        fixture.preregistration.comparison_design,
        observed_sample_count=2,
    )

    with pytest.raises(ValueError, match="must equal Promotion membership"):
        replace(fixture.preregistration, comparison_design=wrong_count)


def test_partition_order_identity_must_have_exact_same_membership(tmp_path) -> None:
    fixture = make_gate3_fixture(tmp_path)
    promotion = fixture.preregistration.partitions[1]

    with pytest.raises(ValueError, match="exactly match canonical membership"):
        replace(promotion, ordered_rows=OrderedRowIdentity(("p1", "p2", "x3")))
