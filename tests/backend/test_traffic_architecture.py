from __future__ import annotations

import json

import pandas as pd

from backend.brain.traffic import (
    CandidateScheduler,
    EvidenceStore,
    FLAMLStage2Adapter,
    PreparedDataContractValidator,
    TrafficController,
    TrafficState,
    TransitionLedger,
    TransitionRequest,
)


def test_stage2_transition_blocked_without_valid_stage1_contract() -> None:
    controller = TrafficController()
    decision = controller.request_transition(
        TrafficState(
            current_stage="stage_1_data_reasoning",
            prepared_data_contract_valid=False,
            target_score=0.9,
        ),
        TransitionRequest(
            transition="stage1_to_stage2",
            from_stage="stage_1_data_reasoning",
            to_stage="stage_2_modeling",
        ),
    )

    assert decision.allowed is False
    assert "prepared_data_contract_valid" in decision.required_evidence
    assert decision.next_action == "repair_stage_1_preparation_contract"


def test_stage2_transition_allowed_with_valid_stage1_contract() -> None:
    controller = TrafficController()
    decision = controller.request_transition(
        TrafficState(
            current_stage="stage_1_data_reasoning",
            prepared_data_contract_valid=True,
            target_score=0.9,
        ),
        TransitionRequest(
            transition="stage1_to_stage2",
            from_stage="stage_1_data_reasoning",
            to_stage="stage_2_modeling",
        ),
    )

    assert decision.allowed is True
    assert decision.next_action == "start_stage_2_micro_cycle"


def test_stage3_transition_blocked_before_gate_evidence() -> None:
    controller = TrafficController()
    decision = controller.request_transition(
        TrafficState(
            current_stage="stage_2_modeling",
            prepared_data_contract_valid=True,
            evaluated_candidates=2,
            best_score=0.72,
            target_score=0.9,
        ),
        TransitionRequest(
            transition="stage2_to_stage3",
            from_stage="stage_2_modeling",
            to_stage="stage_3_advanced_lab",
            evidence={
                "below_target": True,
                "stage_1_feature_ablation_completed": True,
                "stage_2_stuck_evidence": True,
                "loopback_or_family_diversity": False,
                "supervisor_recommends_stage3": True,
            },
        ),
    )

    assert decision.allowed is False
    assert "evaluated_candidates>=3" in decision.required_evidence
    assert "loopback_or_family_diversity" in decision.required_evidence


def test_export_transition_blocked_without_keeper_model() -> None:
    controller = TrafficController()
    decision = controller.request_transition(
        TrafficState(current_stage="evaluation", keeper_has_model=False),
        TransitionRequest(
            transition="stage2_to_export",
            from_stage="evaluation",
            to_stage="export",
        ),
    )

    assert decision.allowed is False
    assert decision.next_action == "train_or_abort_without_export"


def test_prepared_data_contract_validator_accepts_valid_contract() -> None:
    df = pd.DataFrame({"x": [1, 2, 3], "target": [0, 1, 0]})
    contract = {
        "version": 1,
        "status": "ready",
        "affects_stage_2_training": True,
        "target_col": "target",
        "validation_strategy": "stratified_holdout",
        "feature_ablation_completed": True,
        "selected_feature_families": ["baseline"],
        "training_frame_path": "stage_1_training_frame.csv",
    }

    result = PreparedDataContractValidator().validate(
        df,
        {"prepared_data_contract": contract, "target_col": "target"},
    )

    assert result.valid is True
    assert result.summary["target_col"] == "target"
    assert result.summary["validation_strategy"] == "stratified_holdout"


def test_candidate_scheduler_dedupes_signature_by_contract_version() -> None:
    plan = {
        "steps": [
            {"step_id": "a", "action": "train_family", "model_name": "LightGBM", "source": "tabular"},
            {"step_id": "b", "action": "train_family", "model_name": "LightGBM", "source": "tabular"},
            {"step_id": "c", "action": "train_family", "model_name": "CatBoost", "source": "tabular"},
        ]
    }

    batch = CandidateScheduler().build_queue(plan, contract_version=1)

    assert len(batch.candidates) == 2
    assert len(batch.skipped_duplicates) == 1
    assert {item["model_name"] for item in batch.candidates} == {"LightGBM", "CatBoost"}


def test_evidence_store_writes_safe_jsonl_and_summary(tmp_path) -> None:
    store = EvidenceStore("run_test", tmp_path)
    store.record_event(
        "candidate_recorded",
        model_name="LightGBM",
        score=0.77,
        dataframe="raw rows should not be stored",
        model_path="/private/path/model.joblib",
    )

    lines = (tmp_path / "traffic_evidence.jsonl").read_text(encoding="utf-8").splitlines()
    payload = json.loads(lines[0])

    assert payload["event"] == "candidate_recorded"
    assert payload["payload"]["dataframe"] == "[redacted]"
    assert payload["payload"]["model_path"] == "model.joblib"
    assert store.query_run()["safe_metadata_only"] is True


def test_transition_ledger_writes_decision_artifacts(tmp_path) -> None:
    controller = TrafficController()
    ledger = TransitionLedger(tmp_path)
    state = TrafficState(current_stage="stage_1_data_reasoning", prepared_data_contract_valid=True)
    decision = controller.request_transition(
        state,
        TransitionRequest(
            transition="stage1_to_stage2",
            from_stage="stage_1_data_reasoning",
            to_stage="stage_2_modeling",
        ),
    )

    ledger.record(decision, state)

    assert (tmp_path / "transition_ledger.jsonl").exists()
    assert (tmp_path / "transition_decisions.json").exists()
    assert (tmp_path / "traffic_state.json").exists()
    assert (tmp_path / "runtime_discipline_report.json").exists()


def test_flaml_adapter_report_is_optional_and_keeper_safe(tmp_path) -> None:
    report = FLAMLStage2Adapter().report(run_dir=tmp_path, time_budget_seconds=12)

    assert report["adapter"] == "flaml"
    assert report["promotion_authority"] == "BestModelKeeper"
    assert (tmp_path / "flaml_stage2_report.json").exists()
