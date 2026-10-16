"""Vixana V6 Decision Trace & Explainable Workflow Test Suite.

STEP_ID: VIXANA_V6_D2_DECISION_TRACE_INTEGRATION1
Scope & Guarantees:
- Non-fitting synthetic tests only. ZERO native fits.
- Full qualification of decision trace invariants:
  1) Strict stage ordering across AutoML workflow.
  2) Strict categorization of DecisionKind (DATA_OBSERVATION, DETERMINISTIC_POLICY,
     EXPERIMENT_CONSTRAINT, EMPIRICAL_RESULT, NOT_EVALUATED).
  3) Accurate recording of unevaluated recipes and model family constraints.
  4) Transparent hyperparameter provenance.
  5) Grounded winner rationale and tie-breaking evidence.
  6) Tamper detection: altered digests, modified rationales, sequence gaps fail closed.
  7) Deterministic reproduction of Merkle ledger digests.
  8) Bounded size and credential/leakage redaction.
  9) Consistency between summary, table, and ledger events.
  10) Live coordinator integration without native fits.
"""

from __future__ import annotations

import json
from pathlib import Path
import pytest

from backend.automl.v6.canonical import canonical_digest
from backend.automl.v6.contracts import MetricDirection, TaskType
from backend.automl.v6.decision_trace import (
    DECISION_EVENT_SCHEMA_VERSION,
    DECISION_LEDGER_SCHEMA_VERSION,
    DecisionEvent,
    DecisionKind,
    DecisionLedger,
    DecisionStage,
    EvidenceStatus,
    GovernanceMode,
    reconstruct_decision_trace_from_d2_receipt,
)
from backend.automl.v6.deterministic_coordinator import (
    DeterministicAutoMLCoordinator,
    DeterministicCoordinatorConfig,
    DeterministicExecutionRequest,
    DeterministicRunReport,
)
from backend.automl.v6.scientific_integrity import ScientificIntegrityError
from backend.automl.v6.trusted_fixtures import GLOBAL_TRUSTED_FIXTURE_REGISTRY


D2_RECEIPT_PATH = Path("artifacts/d2_evidence_and_d3_readiness_receipt.json")


@pytest.fixture
def d2_receipt_dict() -> dict:
    assert D2_RECEIPT_PATH.exists(), f"D2 receipt missing at {D2_RECEIPT_PATH}"
    with open(D2_RECEIPT_PATH, "r", encoding="utf-8") as f:
        return json.load(f)


@pytest.fixture
def d2_fixture_descriptor(d2_receipt_dict: dict):
    fix_id = d2_receipt_dict["fixture"]["fixture_id"]
    desc = GLOBAL_TRUSTED_FIXTURE_REGISTRY.get(fix_id)
    assert desc is not None, f"Trusted fixture {fix_id} not registered"
    return desc


def test_decision_ledger_creation_and_integrity():
    """Validates append-only creation, sequential indexing, and Merkle digest."""
    ledger = DecisionLedger(ledger_id="test_ledger_001")
    assert len(ledger.events) == 0
    empty_digest = ledger.ledger_digest
    assert len(empty_digest) == 64

    ev1 = ledger.record(
        stage=DecisionStage.DATASET_VALIDATION,
        kind=DecisionKind.DATA_OBSERVATION,
        topic="dataset_admission",
        decision="Admitted synthetic dataset",
        eligible_alternatives=("fixture_01",),
        selected_options=("fixture_01",),
        rejected_options=(),
        rationale="Content commitment verified against pinned hash",
        triggering_facts={"rows": 100},
        governance_mode=GovernanceMode.PRECOMMITTED,
        is_empirical=False,
        evidence_status=EvidenceStatus.POLICY_ENFORCED,
    )
    assert ev1.sequence_idx == 0
    assert ev1.event_id == "evt_0000_dataset_admissio"
    assert len(ev1.event_digest) == 64
    assert ledger.ledger_digest != empty_digest

    ev2 = ledger.record(
        stage=DecisionStage.DATA_PROFILING,
        kind=DecisionKind.DATA_OBSERVATION,
        topic="column_profiling",
        decision="Detected 5 numerical columns",
        eligible_alternatives=("col_0", "col_1"),
        selected_options=("col_0", "col_1"),
        rejected_options=(),
        rationale="Profile confirmed continuous distributions",
        triggering_facts={"num_cols": 2},
        governance_mode=GovernanceMode.AUTOMATED,
        is_empirical=False,
        evidence_status=EvidenceStatus.POLICY_ENFORCED,
    )
    assert ev2.sequence_idx == 1
    assert ledger.verify_integrity() is True
    assert len(ledger.events) == 2


def test_strict_decision_kind_separation():
    """Guarantees that policy choices are never labeled as empirical results or vice-versa."""
    ledger = DecisionLedger(ledger_id="test_separation")
    policy_event = ledger.record(
        stage=DecisionStage.PREPROCESSING_PLANNING,
        kind=DecisionKind.DETERMINISTIC_POLICY,
        topic="policy_rule",
        decision="Impute missing numbers with median",
        eligible_alternatives=("mean", "median"),
        selected_options=("median",),
        rejected_options=("mean",),
        rationale="Median imputation is preferred for skewed distributions by deterministic rule",
        governance_mode=GovernanceMode.AUTOMATED,
        is_empirical=False,
        evidence_status=EvidenceStatus.POLICY_ENFORCED,
    )
    assert policy_event.kind == DecisionKind.DETERMINISTIC_POLICY
    assert not policy_event.is_empirical
    assert policy_event.evidence_status == EvidenceStatus.POLICY_ENFORCED

    empirical_event = ledger.record(
        stage=DecisionStage.FOLD_EXECUTION,
        kind=DecisionKind.EMPIRICAL_RESULT,
        topic="fold_eval",
        decision="Model evaluated on fold 0 with score 0.85",
        eligible_alternatives=("cand_01",),
        selected_options=("cand_01",),
        rejected_options=(),
        rationale="Actual out-of-fold prediction evaluated under cgroup",
        triggering_facts={"reported_metric": 0.85},
        governance_mode=GovernanceMode.AUTOMATED,
        is_empirical=True,
        evidence_status=EvidenceStatus.EMPIRICALLY_VERIFIED,
    )
    assert empirical_event.kind == DecisionKind.EMPIRICAL_RESULT
    assert empirical_event.is_empirical
    assert empirical_event.evidence_status == EvidenceStatus.EMPIRICALLY_VERIFIED


def test_reconstruct_decision_trace_from_d2_receipt(d2_receipt_dict: dict, d2_fixture_descriptor):
    """Verifies complete, auditable reconstruction of the authentic D2 milestone."""
    ledger = reconstruct_decision_trace_from_d2_receipt(d2_receipt_dict, d2_fixture_descriptor)
    assert ledger.verify_integrity() is True
    assert len(ledger.events) == 13

    # 1. Event ordering covers stages chronologically
    stages = [e.stage for e in ledger.events]
    assert stages[0] == DecisionStage.DATASET_VALIDATION.value
    assert stages[1] == DecisionStage.DATA_PROFILING.value
    assert stages[2] == DecisionStage.DATA_PROFILING.value
    assert stages[3] == DecisionStage.PREPROCESSING_PLANNING.value
    assert stages[4] == DecisionStage.BUDGET_ALLOCATION.value
    assert stages[5] == DecisionStage.MODELING_SEARCH.value
    assert stages[6] == DecisionStage.HYPERPARAMETER_SELECTION.value
    assert stages[7] == DecisionStage.FOLD_EXECUTION.value
    assert stages[8] == DecisionStage.INDEPENDENT_VERIFICATION.value
    assert stages[9] == DecisionStage.FOLD_EXECUTION.value
    assert stages[10] == DecisionStage.INDEPENDENT_VERIFICATION.value
    assert stages[11] == DecisionStage.SELECTION_AND_RANKING.value
    assert stages[12] == DecisionStage.EXECUTION_OUTCOME.value

    # 2. Unevaluated recipes accurately explained
    budget_ev = ledger.events[4]
    assert budget_ev.stage == DecisionStage.BUDGET_ALLOCATION.value
    assert budget_ev.kind == DecisionKind.EXPERIMENT_CONSTRAINT.value
    assert budget_ev.evidence_status == EvidenceStatus.NOT_EVALUATED.value
    assert len(budget_ev.selected_options) == 2
    assert len(budget_ev.rejected_options) == 5
    assert "max_recipe_candidates=2" in budget_ev.rationale
    assert "cand_03_robust_scaled_linear" in budget_ev.rejected_options
    assert "cand_07_drop_nulls_variant" in budget_ev.rejected_options

    # 3. Model family restriction accurately explained
    learner_ev = ledger.events[5]
    assert learner_ev.stage == DecisionStage.MODELING_SEARCH.value
    assert learner_ev.kind == DecisionKind.EXPERIMENT_CONSTRAINT.value
    assert "target_learners=['logistic_regression']" in learner_ev.rationale
    assert learner_ev.selected_options == ("logistic_regression",)
    assert "catboost" in learner_ev.rejected_options

    # 4. Hyperparameter source accurately recorded
    hp_ev = ledger.events[6]
    assert hp_ev.stage == DecisionStage.HYPERPARAMETER_SELECTION.value
    assert hp_ev.selected_options == ("registered_default",)
    assert "LearnerCapabilityRegistry" in hp_ev.rationale
    assert hp_ev.triggering_facts == {"C": 1.0, "penalty": "l2", "solver": "lbfgs"}

    # 5. Numerical verification & replay
    verif_events = [e for e in ledger.events if e.stage == DecisionStage.INDEPENDENT_VERIFICATION.value]
    assert len(verif_events) == 2
    for ve in verif_events:
        assert ve.kind == DecisionKind.EMPIRICAL_RESULT.value
        assert ve.is_empirical is True
        assert ve.evidence_status == EvidenceStatus.EMPIRICALLY_VERIFIED.value
        assert ve.triggering_facts["metric_discrepancy"] == 0.0

    # 6. Winner selection grounded on empirical lift
    win_ev = ledger.events[11]
    assert win_ev.stage == DecisionStage.SELECTION_AND_RANKING.value
    assert win_ev.kind == DecisionKind.EMPIRICAL_RESULT.value
    assert "cand_raw_baseline_cand_02_logistic_regression" in win_ev.selected_options
    assert "cand_raw_baseline_cand_01_logistic_regression" in win_ev.rejected_options
    assert "+3.33% accuracy lift" in win_ev.rationale
    assert "tie-breaking not required" in win_ev.rationale

    # 7. Scientific limitations bounded
    out_ev = ledger.events[12]
    assert out_ev.stage == DecisionStage.EXECUTION_OUTCOME.value
    assert "REASON_NOT_ESTABLISHED pending D3" in out_ev.rationale
    assert out_ev.triggering_facts["real_data_qualified"] is False


def test_deterministic_reproducibility(d2_receipt_dict: dict, d2_fixture_descriptor):
    """Replaying decision trace twice produces bit-identical event and Merkle digests."""
    ledger1 = reconstruct_decision_trace_from_d2_receipt(d2_receipt_dict, d2_fixture_descriptor)
    ledger2 = reconstruct_decision_trace_from_d2_receipt(d2_receipt_dict, d2_fixture_descriptor)

    assert ledger1.ledger_digest == ledger2.ledger_digest
    assert len(ledger1.events) == len(ledger2.events)
    for e1, e2 in zip(ledger1.events, ledger2.events):
        assert e1.event_digest == e2.event_digest
        assert e1.to_dict() == e2.to_dict()


def test_tamper_detection_fails_closed():
    """Modifying event content, sequence, or digests raises integrity violations."""
    ledger = DecisionLedger(ledger_id="test_tamper")
    ev = ledger.record(
        stage=DecisionStage.DATASET_VALIDATION,
        kind=DecisionKind.DATA_OBSERVATION,
        topic="admission",
        decision="Valid dataset",
        eligible_alternatives=("ds",),
        selected_options=("ds",),
        rejected_options=(),
        rationale="Cryptographically checked",
        triggering_facts={},
    )
    original_digest = ev.event_digest

    # Tampering with rationale changes digest
    tampered_ev = DecisionEvent(
        event_id=ev.event_id,
        sequence_idx=ev.sequence_idx,
        timestamp_utc=ev.timestamp_utc,
        prev_event_digest=ev.prev_event_digest,
        stage=ev.stage,
        kind=ev.kind,
        topic=ev.topic,
        decision=ev.decision,
        eligible_alternatives=ev.eligible_alternatives,
        selected_options=ev.selected_options,
        rejected_options=ev.rejected_options,
        rationale="TAMPERED RATIONALE HERE",
        triggering_facts=ev.triggering_facts,
        policy_reference=ev.policy_reference,
        input_identities=ev.input_identities,
        related_digests=ev.related_digests,
        governance_mode=ev.governance_mode,
        is_empirical=ev.is_empirical,
        evidence_status=ev.evidence_status,
    )
    assert tampered_ev.event_digest != original_digest

    # Sequence index tampering detected
    ledger._events[0] = DecisionEvent(
        event_id=ev.event_id,
        sequence_idx=999,  # Sequence gap
        timestamp_utc=ev.timestamp_utc,
        prev_event_digest=ev.prev_event_digest,
        stage=ev.stage,
        kind=ev.kind,
        topic=ev.topic,
        decision=ev.decision,
        eligible_alternatives=ev.eligible_alternatives,
        selected_options=ev.selected_options,
        rejected_options=ev.rejected_options,
        rationale=ev.rationale,
        triggering_facts=ev.triggering_facts,
        policy_reference=ev.policy_reference,
        input_identities=ev.input_identities,
        related_digests=ev.related_digests,
        governance_mode=ev.governance_mode,
        is_empirical=ev.is_empirical,
        evidence_status=ev.evidence_status,
    )
    with pytest.raises(ScientificIntegrityError, match="Sequence index mismatch"):
        ledger.verify_integrity()


def test_tamper_detection_prev_digest_breakage():
    """Tampering with prev_event_digest breaks cryptographic hash chain verification."""
    ledger = DecisionLedger(ledger_id="test_chain")
    ledger.record(
        stage=DecisionStage.DATASET_VALIDATION,
        kind=DecisionKind.DATA_OBSERVATION,
        topic="t1",
        decision="d1",
        rationale="r1",
    )
    ev2 = ledger.record(
        stage=DecisionStage.DATA_PROFILING,
        kind=DecisionKind.DATA_OBSERVATION,
        topic="t2",
        decision="d2",
        rationale="r2",
    )
    # Tamper with prev_event_digest of second event
    tampered_ev2 = DecisionEvent(
        event_id=ev2.event_id,
        sequence_idx=ev2.sequence_idx,
        timestamp_utc=ev2.timestamp_utc,
        prev_event_digest="f" * 64,  # forged previous digest
        stage=ev2.stage,
        kind=ev2.kind,
        topic=ev2.topic,
        decision=ev2.decision,
        eligible_alternatives=ev2.eligible_alternatives,
        selected_options=ev2.selected_options,
        rejected_options=ev2.rejected_options,
        rationale=ev2.rationale,
        triggering_facts=ev2.triggering_facts,
        policy_reference=ev2.policy_reference,
        input_identities=ev2.input_identities,
        related_digests=ev2.related_digests,
        governance_mode=ev2.governance_mode,
        is_empirical=ev2.is_empirical,
        evidence_status=ev2.evidence_status,
    )
    ledger._events[1] = tampered_ev2
    with pytest.raises(ScientificIntegrityError, match="Hash chain linkage broken"):
        ledger.verify_integrity()


def test_tamper_detection_timestamp_regression():
    """Timestamp regression (time moving backwards) is rejected fail-closed."""
    ledger = DecisionLedger(ledger_id="test_time")
    ev1 = ledger.record(
        stage=DecisionStage.DATASET_VALIDATION,
        kind=DecisionKind.DATA_OBSERVATION,
        topic="t1",
        decision="d1",
        rationale="r1",
        timestamp_utc="2026-10-12T12:00:00Z",
    )
    # Event 2 has timestamp earlier than Event 1
    ev2 = DecisionEvent(
        event_id="evt_0001_time_regress",
        sequence_idx=1,
        timestamp_utc="2026-10-12T11:59:59Z",  # Regression!
        prev_event_digest=ev1.event_digest,
        stage=DecisionStage.DATA_PROFILING.value,
        kind=DecisionKind.DATA_OBSERVATION.value,
        topic="t2",
        decision="d2",
        eligible_alternatives=(),
        selected_options=(),
        rejected_options=(),
        rationale="r2",
        triggering_facts=ev1.triggering_facts,
        policy_reference="vixana.v6.test/1.0",
        input_identities=ev1.input_identities,
        related_digests=ev1.related_digests,
        governance_mode=GovernanceMode.AUTOMATED.value,
        is_empirical=False,
        evidence_status=EvidenceStatus.POLICY_ENFORCED.value,
    )
    ledger._events.append(ev2)
    with pytest.raises(ScientificIntegrityError, match="Timestamp regression"):
        ledger.verify_integrity()


def test_tamper_detection_expected_root_mismatch():
    """verify_integrity(expected_root=...) detects any discrepancy against preserved expected root."""
    ledger = DecisionLedger(ledger_id="test_root")
    ledger.record(
        stage=DecisionStage.DATASET_VALIDATION,
        kind=DecisionKind.DATA_OBSERVATION,
        topic="t1",
        decision="d1",
        rationale="r1",
    )
    expected = ledger.ledger_digest
    assert ledger.verify_integrity(expected_root=expected) is True

    # Check with wrong expected root
    wrong_root = "0" * 64
    with pytest.raises(ScientificIntegrityError, match="Ledger root commitment mismatch"):
        ledger.verify_integrity(expected_root=wrong_root)


def test_tamper_detection_jsonl_corruption():
    """Corrupted, altered, or truncated JSONL lines fail closed on load."""
    ledger = DecisionLedger(ledger_id="test_jsonl")
    ledger.record(
        stage=DecisionStage.DATASET_VALIDATION,
        kind=DecisionKind.DATA_OBSERVATION,
        topic="t1",
        decision="d1",
        rationale="r1",
    )
    jsonl_str = ledger.to_jsonl()

    # Valid load passes
    loaded = DecisionLedger.load_from_jsonl(jsonl_str, expected_root=ledger.ledger_digest)
    assert len(loaded.events) == 1

    # Malformed JSON line
    with pytest.raises(ScientificIntegrityError, match="Malformed or truncated JSONL"):
        DecisionLedger.load_from_jsonl(jsonl_str + "\n{INVALID_JSON\n")

    # Altered digest in JSON line
    tampered_jsonl = jsonl_str.replace(ledger.events[0].event_digest, "a" * 64)
    with pytest.raises(ScientificIntegrityError, match="Event digest mismatch"):
        DecisionLedger.load_from_jsonl(tampered_jsonl)


def test_immutability_mapping_proxy():
    """Nested mappings in DecisionEvent are frozen as MappingProxyType and cannot be mutated."""
    ledger = DecisionLedger(ledger_id="test_freeze")
    ev = ledger.record(
        stage=DecisionStage.DATASET_VALIDATION,
        kind=DecisionKind.DATA_OBSERVATION,
        topic="admission",
        decision="Valid dataset",
        rationale="Cryptographically checked",
        triggering_facts={"nested": {"count": 10}},
        input_identities={"source": "hash_123"},
    )
    # Attempting to mutate mapping proxy raises TypeError
    with pytest.raises(TypeError):
        ev.triggering_facts["new_key"] = "forbidden"  # type: ignore

    with pytest.raises(TypeError):
        ev.input_identities["source"] = "tampered"  # type: ignore


def test_streaming_persistence_fsync(tmp_path):
    """Events recorded with sink_path are immediately appended to disk with fsync."""
    sink = tmp_path / "live_trace.jsonl"
    ledger = DecisionLedger(ledger_id="test_stream", sink_path=sink)

    ledger.record(
        stage=DecisionStage.DATASET_VALIDATION,
        kind=DecisionKind.DATA_OBSERVATION,
        topic="t1",
        decision="d1",
        rationale="r1",
    )
    assert sink.exists()
    lines = sink.read_text(encoding="utf-8").strip().splitlines()
    assert len(lines) == 1

    ledger.record(
        stage=DecisionStage.DATA_PROFILING,
        kind=DecisionKind.DATA_OBSERVATION,
        topic="t2",
        decision="d2",
        rationale="r2",
    )
    lines2 = sink.read_text(encoding="utf-8").strip().splitlines()
    assert len(lines2) == 2


def test_live_emitter_canonical_tags():
    """Live emitter callback receives events in real time matching all 12 canonical tags."""
    emitted_tags: list[str] = []

    def emitter(ev: DecisionEvent) -> None:
        tag = ev.to_terminal_string().split("]")[0].replace("[", "")
        emitted_tags.append(tag)

    ledger = DecisionLedger(ledger_id="test_emitter", live_emitter=emitter)
    canonical_stages = [
        (DecisionStage.DATASET_VALIDATION, "DATA"),
        (DecisionStage.DATA_PROFILING, "PROFILE"),
        (DecisionStage.PREPROCESSING_PLANNING, "PREPROCESSING"),
        (DecisionStage.FEATURE_ENGINEERING, "FEATURES"),
        (DecisionStage.MODELING_SEARCH, "MODELING"),
        (DecisionStage.HYPERPARAMETER_SELECTION, "HYPERPARAMETERS"),
        (DecisionStage.BUDGET_ALLOCATION, "SEARCH"),
        (DecisionStage.TRAINING_DISPATCH, "TRAINING"),
        (DecisionStage.FOLD_EXECUTION, "EVALUATION"),
        (DecisionStage.INDEPENDENT_VERIFICATION, "VERIFICATION"),
        (DecisionStage.SELECTION_AND_RANKING, "SELECTION"),
        (DecisionStage.EXECUTION_OUTCOME, "OUTCOME"),
    ]

    for st, expected_tag in canonical_stages:
        ledger.record(
            stage=st,
            kind=DecisionKind.DETERMINISTIC_POLICY,
            topic=f"topic_{expected_tag.lower()}",
            decision=f"decision_{expected_tag.lower()}",
            rationale=f"rationale_{expected_tag.lower()}",
        )

    assert len(emitted_tags) == 12
    for (_, expected_tag), actual_tag in zip(canonical_stages, emitted_tags):
        assert actual_tag == expected_tag


def test_bounded_size_and_redaction(d2_receipt_dict: dict, d2_fixture_descriptor):
    """Guarantees reasonable artifact sizes and absence of leaked credentials or host paths."""
    ledger = reconstruct_decision_trace_from_d2_receipt(d2_receipt_dict, d2_fixture_descriptor)
    jsonl = ledger.to_jsonl()
    summary = ledger.to_final_summary()
    table = ledger.to_comparison_table()
    trace = ledger.to_terminal_trace()

    # Bounded sizes
    assert len(jsonl.encode("utf-8")) < 50_000, "JSONL trace exceeds 50 KB bound"
    assert len(summary.encode("utf-8")) < 5_000, "Summary exceeds 5 KB bound"
    assert len(table.encode("utf-8")) < 5_000, "Table exceeds 5 KB bound"

    # Redaction checks
    full_text = f"{jsonl}\n{summary}\n{table}\n{trace}"
    forbidden_tokens = ["/home/shady/.gemini", "hmac_key", "secret", "password", "token_value"]
    for token in forbidden_tokens:
        assert token not in full_text, f"Forbidden sensitive token {token!r} leaked in decision trace"


def test_consistency_between_summary_comparison_table_and_ledger(d2_receipt_dict: dict, d2_fixture_descriptor):
    """Ensures human-readable outputs exactly match machine-readable ledger events."""
    ledger = reconstruct_decision_trace_from_d2_receipt(d2_receipt_dict, d2_fixture_descriptor)
    table = ledger.to_comparison_table()
    summary = ledger.to_final_summary()

    # The winner candidate ID and scores must appear consistently
    winner_cid = "cand_raw_baseline_cand_02_logistic_regression"
    assert winner_cid in table
    assert winner_cid in summary
    assert "0.858333" in table
    assert "0.858333" in summary

    # Runner-up must appear in table
    runner_up_cid = "cand_raw_baseline_cand_01_logistic_regression"
    assert runner_up_cid in table
    assert "0.825000" in table


def test_live_deterministic_coordinator_decision_trace():
    """Guarantees live coordinator run builds and binds a verified DecisionLedger (zero real fits)."""
    fixture = GLOBAL_TRUSTED_FIXTURE_REGISTRY.get("VIXANA_TRUSTED_FIXTURE_TABULAR_MIXED_V1")
    assert fixture is not None

    req = DeterministicExecutionRequest(
        source_id=fixture.fixture_id,
        source_hash=fixture.content_commitment,
        dataset_records=fixture.dataset_records,
        row_ids=fixture.row_ids,
        target_column=fixture.target_column,
        task_type=fixture.task_type,
        metric_name=fixture.metric_name,
        metric_direction=fixture.metric_direction,
        outer_split_manifest=fixture.outer_split_manifest,
        split_digest=fixture.split_digest,
        is_synthetic=True,
        fixture_id=fixture.fixture_id,
    )

    config = DeterministicCoordinatorConfig(
        max_fits=6,
        max_model_candidates=2,
        max_recipe_candidates=2,
        num_folds=3,
        seed=42,
    )
    coord = DeterministicAutoMLCoordinator(config=config)
    report = coord.run(req)

    # Decision trace metadata attached to report
    assert report.decision_ledger_digest is not None
    assert len(report.decision_ledger_digest) == 64
    assert len(report.decision_events) > 5

    # Ledger property reconstructs functional DecisionLedger
    ledger = report.decision_ledger
    assert isinstance(ledger, DecisionLedger)
    assert ledger.ledger_digest == report.decision_ledger_digest
    assert ledger.verify_integrity() is True

    # Terminal trace, jsonl, and summary methods
    term_trace = report.to_terminal_decision_trace()
    assert "[DATA]" in term_trace
    assert "[PREPROCESSING]" in term_trace
    assert "[SEARCH]" in term_trace
    assert "[SELECTION]" in term_trace
    assert "[OUTCOME]" in term_trace

    jsonl_trace = report.to_decision_jsonl()
    assert DECISION_EVENT_SCHEMA_VERSION in jsonl_trace

    summary = report.to_decision_summary()
    assert "Deterministic Decision Summary" in summary

    # Report to_dict works cleanly without CanonicalizationError
    report_dict = report.to_dict()
    assert report_dict["decision_ledger_digest"] == report.decision_ledger_digest
    assert len(report_dict["decision_events"]) == len(report.decision_events)
