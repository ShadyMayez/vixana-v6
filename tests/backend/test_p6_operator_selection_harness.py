from __future__ import annotations

import json
import re

import numpy as np
import pandas as pd
import pytest

from backend.accuracy import p6_operator_selection_harness as p6
from backend.brain.v5.feature_operator_vocabulary import FeatureOperator, FeatureOperatorKind


class _FakeBrain:
    last_model_used = p6.MODEL_NAME

    def __init__(self) -> None:
        self.calls: list[dict[str, object]] = []

    def reason(self, **kwargs):
        self.calls.append(kwargs)
        return {
            "operator": {
                "kind": "ratio",
                "parameters": {"left_column": "numeric_a", "right_column": "numeric_b"},
            },
            "rationale": "A typed operator instance.",
        }


class _UnavailableBrain:
    last_model_used = p6.MODEL_NAME
    structured_failure_category_counts = {"transport_unreachable": 1}

    def reason(self, **kwargs):
        return {"error": "llm_unavailable", "fallback": True, "operator": "", "rationale": ""}


def _frame() -> tuple[pd.DataFrame, pd.Series]:
    rows = 40
    frame = pd.DataFrame({
        "numeric_a": np.arange(1, rows + 1, dtype=float),
        "numeric_b": np.tile([2.0, 3.0, 5.0, 7.0], rows // 4),
        "category": np.tile(["a", "b"], rows // 2),
    })
    labels = pd.Series(np.tile([0, 1], rows // 2), name="label")
    return frame, labels


def test_static_prompt_is_semantic_not_fixture_coupled() -> None:
    # The supplied runtime schema may contain these names; the immutable prompt
    # text itself may not privilege a bank-marketing fixture column.
    fixture_columns = ["Class", *[f"V{index}" for index in range(1, 17)]]
    lowered = p6.AGENT_PROMPT_TEMPLATE.lower()
    assert all(
        re.search(rf"(?<![a-z0-9_]){re.escape(column.lower())}(?![a-z0-9_])", lowered) is None
        for column in fixture_columns
    )
    for forbidden_example in ("duration", "age", "income"):
        assert re.search(rf"(?<![a-z0-9_]){forbidden_example}(?![a-z0-9_])", lowered) is None


def test_agent_prompt_records_runtime_schema_without_changing_static_prompt() -> None:
    frame, _ = _frame()
    prompt = p6.build_agent_prompt(frame)

    expected_static = p6.AGENT_PROMPT_TEMPLATE.format(
        operator_kinds=", ".join(kind.value for kind in p6.FeatureOperatorKind)
    )
    assert expected_static in prompt
    assert "numeric_a" in prompt
    assert p6.static_prompt_digest()


def test_invalid_frame_bound_operator_is_a_rejection_not_executed_code() -> None:
    frame, labels = _frame()
    folds = p6.make_folds(labels, k_folds=2, seed=1)
    base = p6.evaluate_base_features(frame, labels, folds, seed=1)
    operator = FeatureOperator.create(FeatureOperatorKind.RATIO, left_column="numeric_a", right_column="category")
    proposal = p6._bound_operator_proposal(operator, "test", 0)

    result = p6.evaluate_operator(
        operator, proposal, arm="test", proposal_index=0, features=frame, labels=labels,
        folds=folds, base_scores=base, seed=1,
    )

    assert result.status == "rejected"
    assert result.invalid_operator_instance is True
    assert result.unusable_derived_feature is False
    assert "numeric" in (result.reason or "")


def test_resolution_gate_precedes_directional_branch() -> None:
    best = {"mean_agent_minus_random": 0.02}
    mean = {"mean_agent_minus_random": 0.004}

    branch = p6.classify_branch(best, mean)

    assert branch["name"] == "differences_below_0_015_structurally_undetectable"
    assert branch["post_hoc"] is False


def test_detection_floor_is_derived_from_actual_class_support_and_k() -> None:
    labels = pd.Series(np.r_[np.zeros(39921, dtype=int), np.ones(5290, dtype=int)])

    at_five = p6.detection_floor(labels, k_folds=5)
    at_twenty = p6.detection_floor(labels, k_folds=20)
    at_hundred = p6.detection_floor(labels, k_folds=100)

    assert at_five["value"] == pytest.approx(0.0115, abs=0.0001)
    assert at_twenty["value"] == pytest.approx(0.0105, abs=0.0001)
    assert at_hundred["value"] == pytest.approx(0.0103, abs=0.0001)
    assert at_five["value"] > at_twenty["value"] > at_hundred["value"]
    assert p6.DEFAULT_K_FOLDS == 20


def test_structural_fingerprint_normalizes_concrete_operator_identities() -> None:
    first = FeatureOperator.create(FeatureOperatorKind.RATIO, left_column="numeric_a", right_column="numeric_b")
    second = FeatureOperator.create(FeatureOperatorKind.RATIO, left_column="numeric_b", right_column="numeric_a")
    results = [
        p6.CandidateResult("test", 0, "scored", False, False, None, first, fold_scores=(0.6, 0.7), fold_deltas_vs_base=(0.0, 0.0)),
        p6.CandidateResult("test", 1, "scored", False, False, None, second, fold_scores=(0.6, 0.7), fold_deltas_vs_base=(0.0, 0.0)),
    ]

    diversity = p6._arm_artifact(results, elapsed=0.1, k_folds=2)["diversity"]

    assert diversity["surface_distinct_proposals"] == 2
    assert diversity["structural_distinct_normalized_ast_fingerprints"] == 1


def test_model_unavailable_fallback_refuses_the_entire_measurement(tmp_path) -> None:
    frame, labels = _frame()
    output = tmp_path / "must-not-exist.json"

    with pytest.raises(p6.P6HarnessError, match="transport failure"):
        p6.run_measurement(
            output=output,
            proposals_per_arm=1,
            k_folds=2,
            seed=1,
            frame=frame,
            labels=labels,
            brain=_UnavailableBrain(),
        )
    assert not output.exists()


def test_harness_writes_one_complete_artifact_with_three_equal_arms(tmp_path) -> None:
    frame, labels = _frame()
    brain = _FakeBrain()
    output = tmp_path / "p6.json"

    artifact = p6.run_measurement(
        output=output,
        proposals_per_arm=2,
        k_folds=2,
        seed=1,
        frame=frame,
        labels=labels,
        brain=brain,
    )

    persisted = json.loads(output.read_text(encoding="utf-8"))
    assert persisted == artifact
    assert set(artifact["arms"]) == {"agent_pi_op", "random_average", "random_best_of_n"}
    assert all(arm["requested_n"] == 2 for arm in artifact["arms"].values())
    assert artifact["primary"]["definition"] == "agent-best-of-N versus random-best-of-N"
    assert artifact["proposal_quality_secondary"]["definition"] == "agent-mean-of-N versus random-mean-of-N"
    assert artifact["agent_prompt"]["template_text"] == p6.AGENT_PROMPT_TEMPLATE
    assert artifact["agent_prompt"]["constraint_subject"] == "template_text"
    assert "k=2" in artifact["design"]["floor_statement"]
    assert "NOTHING below" in artifact["design"]["floor_statement"]
    assert artifact["design"]["detection_floor"]["k_folds"] == 2
    assert brain.calls and all(call["temperature"] == pytest.approx(0.4) for call in brain.calls)
