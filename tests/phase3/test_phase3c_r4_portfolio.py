"""Custody and behavior tests for the isolated deterministic reference."""
import math

import pandas as pd
import pytest

from scripts.modeling_dataset_phase3c_r4_portfolio import compile_portfolio
from scripts.modeling_dataset_phase3c_r4_closeout import minimum_n, power_at


CONFIGS = [
    {"candidate_id": "a", "learner_id": "tree", "validated": True, "applicable_tasks": ["BINARY"]},
    {"candidate_id": "b", "learner_id": "tree", "validated": True, "applicable_tasks": ["BINARY"]},
    {"candidate_id": "c", "learner_id": "linear", "validated": True, "applicable_tasks": ["BINARY"]},
]


def rows():
    return pd.DataFrame([
        {"family_id": f, "task_type": "BINARY", "candidate_id": c, "status": "COMPLETED",
         "canonical_loss": loss, "runtime_seconds": 5.0}
        for f in ("train1", "train2") for c, loss in (("a", .1), ("b", .2), ("c", .3))
    ])


def compile_fixture(configs=CONFIGS, data=None, families=("train1", "train2")):
    return compile_portfolio("BINARY", configs, rows() if data is None else data,
                             families, "sealed-hash", strict_seal=False)


def test_training_boundary_and_deterministic_diversity_order():
    base = compile_fixture()
    rerun = compile_fixture(data=rows().sample(frac=1, random_state=7), families=("train2", "train1"))
    assert base.candidate_order == ("a", "c", "b")
    assert base == rerun
    injected = rows()
    injected.loc[len(injected)] = ["heldout", "BINARY", "a", "COMPLETED", .0, 1.0]
    with pytest.raises(ValueError, match="boundary"):
        compile_fixture(data=injected)


def test_legal_applicability_budget_and_failure_continuation():
    policy = compile_fixture()
    shortlist = policy.shortlist(k=2, budget_seconds=10, applicable_candidate_ids=["b", "c"])
    assert shortlist["candidate_ids"] == ["c", "b"]
    assert shortlist["planned_seconds"] == 10
    assert shortlist["candidate_universe_sha256"] == "sealed-hash"
    assert policy.next_after_attempts(attempted=[("a", "FAILED", 6)], budget_seconds=12,
                                      k=2) == "c"
    assert policy.next_after_attempts(attempted=[("a", "TIMEOUT", 12)], budget_seconds=12,
                                      k=2) is None
    assert policy.shortlist(k=3, budget_seconds=1)["status"] == "NO_AFFORDABLE_APPLICABLE_CANDIDATE"
    with pytest.raises(ValueError, match="unsealed"):
        policy.shortlist(k=1, budget_seconds=10, applicable_candidate_ids=["unknown"])
    with pytest.raises(ValueError, match="status-only"):
        policy.next_after_attempts(attempted=[("a", "GOOD_SCORE", 1)], budget_seconds=10, k=2)


def test_rejects_illegal_or_malformed_compilation():
    bad = [dict(x) for x in CONFIGS]
    bad[0]["validated"] = False
    with pytest.raises(ValueError, match="legally"):
        compile_fixture(configs=bad)
    with pytest.raises(ValueError, match="duplicated"):
        compile_fixture(configs=CONFIGS + [CONFIGS[0]])
    with pytest.raises(ValueError, match="Duplicate"):
        compile_fixture(data=pd.concat([rows(), rows().iloc[:1]]))
    policy = compile_fixture()
    with pytest.raises(ValueError, match="Budget"):
        policy.shortlist(k=1, budget_seconds=math.nan)
    with pytest.raises(ValueError, match="sealed task universe"):
        compile_portfolio("BINARY", CONFIGS, rows(), ["train1", "train2"], "sealed-hash")


def test_practical_threshold_prevents_eighty_percent_joint_power_at_boundary():
    sd = .2611670326032139
    at_previous_n = power_at(1339, -.02, sd)
    assert .79 < at_previous_n["statistical_significance_only"] < .81
    assert at_previous_n["practical_threshold_only"] == .5
    assert at_previous_n["significance_and_practical_threshold"] == .5
    assert at_previous_n["complete_preregistered_decision_rule"] == "NOT_ESTIMABLE"
    assert minimum_n(-.02, sd, .8, "significance_and_practical_threshold") is None
