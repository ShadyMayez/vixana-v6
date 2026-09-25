from __future__ import annotations

from dataclasses import FrozenInstanceError

import pytest

from backend.automl.v6.policies import (
    PolicySet,
    ProbabilityPolicy,
    ResourcePolicy,
    SplitPolicy,
    SplitStrategy,
)


def test_default_policy_set_has_six_versioned_canonical_identities() -> None:
    policies = PolicySet()
    entries = policies.manifest_entries()

    assert [name for name, _identity in entries] == [
        "split",
        "shortlist",
        "probability",
        "resource",
        "promotion",
        "provenance",
    ]
    for name, identity in entries:
        policy_version, digest = identity.split(":")[1:]
        assert identity.startswith(f"{name}:")
        assert policy_version == "1.0.0"
        assert len(digest) == 64


def test_policy_digest_is_stable_and_changes_with_content() -> None:
    first = ResourcePolicy()
    second = ResourcePolicy()
    changed = ResourcePolicy(deadline_seconds=1800)

    assert first.canonical_bytes() == second.canonical_bytes()
    assert first.digest == second.digest
    assert first.digest != changed.digest


def test_policies_are_frozen_and_use_immutable_nested_values() -> None:
    policies = PolicySet()
    assert isinstance(policies.provenance.admitted_success_origins, tuple)
    with pytest.raises(FrozenInstanceError):
        policies.resource.deadline_seconds = 1  # type: ignore[misc]
    with pytest.raises(FrozenInstanceError):
        policies.split = SplitPolicy()  # type: ignore[misc]


def test_split_policy_enforces_declared_boundaries_and_semantics() -> None:
    assert SplitPolicy().search_fraction == 0.64
    assert SplitPolicy().promotion_fraction == 0.16
    assert SplitPolicy().terminal_fraction == 0.20

    with pytest.raises(ValueError, match="sum to 1.0"):
        SplitPolicy(search_fraction=0.70)
    with pytest.raises(ValueError, match="group_column"):
        SplitPolicy(strategy=SplitStrategy.GROUP)


def test_probability_floor_is_disabled_by_default_and_never_hidden() -> None:
    assert ProbabilityPolicy().numerical_floor is None
    with pytest.raises(ValueError, match="must record activation"):
        ProbabilityPolicy(numerical_floor=1e-6, record_floor_activation=False)

