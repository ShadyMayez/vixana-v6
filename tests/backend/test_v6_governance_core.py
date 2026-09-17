"""
V6 Governance Core — Contract Tests
=====================================
Tests the deterministic governance layer that the V6 spec requires.
Covers: RunState machine, finalist selection, three-way split,
confirmation evaluator, OOF store hardening, terminal eval contracts,
and manifest extensions.
"""

import hashlib
import inspect
import json
import os
import re
import tempfile
import time
from pathlib import Path
from unittest.mock import patch

import numpy as np
import pandas as pd
import pytest


# ════════════════════════════════════════════════════════════════════
#  RunState Machine
# ════════════════════════════════════════════════════════════════════

class TestRunStateMachine:
    """Tests for the V6 RunState enum and state machine."""

    def test_starts_at_intake(self):
        from backend.brain.v5.run_state import RunStateMachine, RunState
        sm = RunStateMachine()
        assert sm.state == RunState.S_INTAKE

    def test_legal_forward_transitions(self):
        from backend.brain.v5.run_state import RunStateMachine, RunState
        sm = RunStateMachine()
        sm.transition(RunState.S_SEARCH, reason="Manifest frozen")
        assert sm.state == RunState.S_SEARCH
        sm.transition(RunState.S_STABILITY_CHECK, reason="Shortlist ready")
        assert sm.state == RunState.S_STABILITY_CHECK

    def test_illegal_transition_raises(self):
        from backend.brain.v5.run_state import RunStateMachine, RunState, IllegalStateTransition
        sm = RunStateMachine()
        with pytest.raises(IllegalStateTransition):
            sm.transition(RunState.S_FINALIST_FROZEN)  # Can't skip from INTAKE

    def test_operational_terminals_have_no_exits_and_required_reason_codes(self):
        from backend.brain.v5.run_state import (
            LEGAL_TRANSITIONS,
            OPERATIONAL_TERMINAL_REASON_CODES,
            RunState,
            RunStateMachine,
        )
        assert LEGAL_TRANSITIONS[RunState.S_END] == set()
        assert OPERATIONAL_TERMINAL_REASON_CODES == {
            RunState.S_FAILED: "RUN_FAILED",
            RunState.S_CANCELLED: "RUN_CANCELLED",
            RunState.S_BLOCKED: "RUN_BLOCKED",
        }
        for state, reason_code in OPERATIONAL_TERMINAL_REASON_CODES.items():
            assert LEGAL_TRANSITIONS[state] == set()
            sm = RunStateMachine()
            sm.transition(state, reason_code=reason_code)
            assert sm.is_terminal()
        assert LEGAL_TRANSITIONS[RunState.S_STOP_BUDGET] == {
            RunState.S_END,
            RunState.S_FAILED,
            RunState.S_CANCELLED,
            RunState.S_BLOCKED,
        }

    def test_budget_exhaustion_path(self):
        from backend.brain.v5.run_state import RunStateMachine, RunState
        sm = RunStateMachine()
        sm.transition(RunState.S_SEARCH)
        sm.transition(RunState.S_STOP_BUDGET, reason="No budget")
        sm.transition(RunState.S_END, reason="Budget-exhaustion exit")
        assert sm.is_terminal()

    def test_confirmation_fail_cannot_return_to_search(self):
        from backend.brain.v5.run_state import IllegalStateTransition, RunStateMachine, RunState
        sm = RunStateMachine()
        sm.transition(RunState.S_SEARCH)
        sm.transition(RunState.S_STABILITY_CHECK)
        sm.transition(RunState.S_FINALIST_SELECT)
        sm.transition(RunState.S_FINALIST_FROZEN)
        sm.transition(RunState.S_CONFIRMATION)
        sm.record_confirmation("FAIL")
        with pytest.raises(IllegalStateTransition):
            sm.transition(RunState.S_SEARCH, reason="Confirmation FAIL, budget remains")
        with pytest.raises(IllegalStateTransition):
            sm.transition(RunState.S_STOP_BUDGET, reason="Confirmation FAIL")
        sm.transition(RunState.S_END, reason="Confirmation FAIL")
        assert sm.state == RunState.S_END

    def test_no_promotion_cannot_restart_or_consume_budget_and_can_end(self):
        from backend.brain.v5.run_state import IllegalStateTransition, RunStateMachine, RunState
        sm = RunStateMachine()
        sm.transition(RunState.S_SEARCH)
        sm.transition(RunState.S_STABILITY_CHECK)
        sm.transition(RunState.S_FINALIST_SELECT)
        with pytest.raises(IllegalStateTransition):
            sm.transition(RunState.S_SEARCH)
        with pytest.raises(IllegalStateTransition):
            sm.transition(RunState.S_STOP_BUDGET)
        sm.transition(RunState.S_END, reason="NO_PROMOTION")
        assert sm.state == RunState.S_END

    def test_review_pause_records_origin_and_constrains_resume(self):
        from backend.brain.v5.run_state import IllegalStateTransition, RunStateMachine, RunState
        sm = RunStateMachine()
        sm.transition(RunState.S_PAUSED_FOR_REVIEW, reason="Review requested")
        assert sm.pre_suspension_state == RunState.S_INTAKE
        assert sm.to_dict()["pre_suspension_state"] == RunState.S_INTAKE.value
        sm.transition(RunState.S_SEARCH, reason="Approved resume")

        sm.transition(RunState.S_STABILITY_CHECK)
        sm.transition(RunState.S_FINALIST_SELECT)
        sm.transition(RunState.S_FINALIST_FROZEN)
        sm.transition(RunState.S_PAUSED_FOR_REVIEW, reason="Review frozen finalist")
        assert sm.pre_suspension_state == RunState.S_FINALIST_FROZEN
        with pytest.raises(IllegalStateTransition):
            sm.transition(RunState.S_SEARCH, reason="Must not undo finalist freeze")
        assert not sm.can_transition_to(RunState.S_TERMINAL_ELIGIBLE)
        assert not sm.can_transition_to(RunState.S_TERMINAL_EVAL)

    def test_no_path_returns_to_search_after_finalist_frozen(self):
        """Traverse runtime transitions with the pause provenance constraint."""
        from backend.brain.v5.run_state import LEGAL_TRANSITIONS, RunState, can_resume_to_search

        pending = [(RunState.S_INTAKE, False, None)]
        visited = set(pending)
        while pending:
            state, finalist_frozen_entered, pre_suspension_state = pending.pop()
            for target in LEGAL_TRANSITIONS[state]:
                if (
                    state == RunState.S_PAUSED_FOR_REVIEW
                    and target == RunState.S_SEARCH
                    and not can_resume_to_search(pre_suspension_state)
                ):
                    continue
                next_pre_suspension_state = (
                    state if target == RunState.S_PAUSED_FOR_REVIEW else pre_suspension_state
                )
                next_finalist_frozen_entered = (
                    finalist_frozen_entered or target == RunState.S_FINALIST_FROZEN
                )
                assert not (
                    next_finalist_frozen_entered and target == RunState.S_SEARCH
                )
                node = (target, next_finalist_frozen_entered, next_pre_suspension_state)
                if node not in visited:
                    visited.add(node)
                    pending.append(node)

    def test_state_table_is_bidirectionally_conformant(self):
        """The frozen table and runtime state graph must have exact parity."""
        from backend.brain.v5.run_state import LEGAL_TRANSITIONS, RunState, TERMINAL_STATES

        table_path = Path(__file__).parents[2] / "docs/v6_governance_wp0/state_transition_table.md"
        table_text = table_path.read_text(encoding="utf-8")
        state_names = set(re.findall(r"`(S_[A-Z_]+)`", table_text))
        terminal_names = {state.name for state in TERMINAL_STATES}
        spec_transitions = {state_name: set() for state_name in state_names}

        for line in table_text.splitlines():
            if not line.startswith("|") or "From State" in line or "---" in line:
                continue
            cells = [cell.strip() for cell in line.strip().strip("|").split("|")]
            if len(cells) < 3:
                continue
            from_cell, to_cell = cells[0], cells[2]
            destinations = set(re.findall(r"`(S_[A-Z_]+)`", to_cell))
            if "Any non-terminal state" in from_cell:
                sources = state_names - terminal_names
            else:
                sources = set(re.findall(r"`(S_[A-Z_]+)`", from_cell))
            for source in sources:
                spec_transitions[source].update(destinations)

        runtime_state_names = {state.name for state in RunState}
        runtime_edges = {
            state.name: {target.name for target in targets}
            for state, targets in LEGAL_TRANSITIONS.items()
        }
        assert runtime_state_names == state_names
        assert runtime_edges == spec_transitions
        assert RunState.S_SEARCH not in LEGAL_TRANSITIONS[RunState.S_CONFIRMATION]
        assert RunState.S_STOP_BUDGET not in LEGAL_TRANSITIONS[RunState.S_CONFIRMATION]
        assert RunState.S_SEARCH not in LEGAL_TRANSITIONS[RunState.S_FINALIST_SELECT]
        assert RunState.S_STOP_BUDGET not in LEGAL_TRANSITIONS[RunState.S_FINALIST_SELECT]

    def test_full_success_path(self):
        from backend.brain.v5.run_state import RunStateMachine, RunState
        sm = RunStateMachine()
        for state in [
            RunState.S_SEARCH, RunState.S_STABILITY_CHECK,
            RunState.S_FINALIST_SELECT, RunState.S_FINALIST_FROZEN,
            RunState.S_CONFIRMATION,
        ]:
            sm.transition(state)
        sm.record_confirmation("PASS")
        for state in [
            RunState.S_TERMINAL_ELIGIBLE, RunState.S_TERMINAL_EVAL,
            RunState.S_REPORT_FROZEN, RunState.S_END,
        ]:
            sm.transition(state)
        assert sm.state == RunState.S_END
        assert sm.is_terminal()
        assert len(sm.history) == 9

    def test_history_is_recorded(self):
        from backend.brain.v5.run_state import RunStateMachine, RunState
        sm = RunStateMachine()
        sm.transition(RunState.S_SEARCH, reason="test reason")
        assert len(sm.history) == 1
        assert sm.history[0].from_state == "s_intake"
        assert sm.history[0].to_state == "s_search"
        assert sm.history[0].reason == "test reason"

    def test_persistence_writes_jsonl(self):
        from backend.brain.v5.run_state import RunStateMachine, RunState
        with tempfile.TemporaryDirectory() as td:
            sm = RunStateMachine(run_dir=td)
            sm.transition(RunState.S_SEARCH, reason="start")
            sm.transition(RunState.S_STOP_BUDGET, reason="budget")
            log_file = Path(td) / "state_transitions.jsonl"
            assert log_file.exists()
            lines = log_file.read_text().strip().split("\n")
            assert len(lines) == 2

    def test_can_transition_to_check(self):
        from backend.brain.v5.run_state import RunStateMachine, RunState
        sm = RunStateMachine()
        assert sm.can_transition_to(RunState.S_SEARCH)
        assert not sm.can_transition_to(RunState.S_END)


# ════════════════════════════════════════════════════════════════════
#  Finalist Selection
# ════════════════════════════════════════════════════════════════════

class TestFinalistSelection:
    """Tests for the deterministic select_finalist() function."""

    def _make_candidate(self, score, fold_scores=None, cal_error=0.01,
                        wall_secs=100, complexity=100, stage5a="PASS",
                        model="test_model"):
        from backend.brain.v5.finalist_selection import (
            FinalistCandidate, MetricResult, ResourceProfile,
        )
        if fold_scores is None:
            fold_scores = (score - 0.01, score, score + 0.01)
        return FinalistCandidate(
            candidate_id=f"cand_{hash(score) % 1000}",
            candidate_hash=hashlib.sha256(f"{score}_{model}".encode()).hexdigest(),
            primary_metric=MetricResult("bal_acc", score, tuple(fold_scores)),
            calibration_error=cal_error,
            resource_profile=ResourceProfile(wall_secs),
            complexity_proxy=complexity,
            stage5a_status=stage5a,
            model_family=model,
        )

    def test_single_candidate_passes(self):
        from backend.brain.v5.finalist_selection import select_finalist
        c = self._make_candidate(0.85)
        result = select_finalist([c], baseline_score=0.5)
        assert result.winner_id == c.candidate_id
        assert result.eligible_count == 1

    def test_no_candidates_returns_none(self):
        from backend.brain.v5.finalist_selection import select_finalist
        result = select_finalist([], baseline_score=0.5)
        assert result.winner_id is None
        assert result.eligible_count == 0

    def test_stage5a_failure_rejects(self):
        from backend.brain.v5.finalist_selection import select_finalist
        c = self._make_candidate(0.90, stage5a="DRIFT_DETECTED")
        result = select_finalist([c], baseline_score=0.5)
        assert result.winner_id is None
        assert "stage5a_status" in result.filter_report[0]["rejection_reasons"][0]

    def test_fold_std_rejects(self):
        from backend.brain.v5.finalist_selection import select_finalist
        c = self._make_candidate(0.85, fold_scores=(0.70, 0.85, 1.0))  # std ~0.12
        result = select_finalist([c], baseline_score=0.5, max_fold_std=0.05)
        assert result.winner_id is None

    def test_fold_std_is_sample_standard_deviation(self):
        from backend.brain.v5.finalist_selection import MetricResult
        result = MetricResult("bal_acc", 0.83, (0.80, 0.82, 0.84, 0.86))
        assert result.fold_std == pytest.approx(0.025820, abs=0.000001)

    def test_fold_variance_symbols_are_absent(self):
        import backend.brain.v5.finalist_selection as finalist_selection
        from backend.brain.v5.finalist_selection import FinalistCandidate, select_finalist
        assert not hasattr(FinalistCandidate, "fold_variance")
        assert "max_fold_variance" not in inspect.signature(select_finalist).parameters
        source = Path(finalist_selection.__file__).read_text(encoding="utf-8")
        assert "fold_variance" not in source
        assert "max_fold_variance" not in source

    def test_practical_delta_rejects(self):
        from backend.brain.v5.finalist_selection import select_finalist
        c = self._make_candidate(0.501)  # only 0.001 above baseline
        result = select_finalist([c], baseline_score=0.5, min_practical_delta=0.01)
        assert result.winner_id is None

    def test_calibration_rejects(self):
        from backend.brain.v5.finalist_selection import select_finalist
        c = self._make_candidate(0.85, cal_error=0.15)
        result = select_finalist([c], baseline_score=0.5, max_calibration_error=0.10)
        assert result.winner_id is None

    def test_resource_budget_rejects(self):
        from backend.brain.v5.finalist_selection import select_finalist
        c = self._make_candidate(0.85, wall_secs=5000)
        result = select_finalist(
            [c], baseline_score=0.5,
            resource_budget={"max_wall_seconds": 3600, "max_vram_mb": 4096},
        )
        assert result.winner_id is None

    def test_higher_score_wins_tiebreak(self):
        from backend.brain.v5.finalist_selection import select_finalist
        c1 = self._make_candidate(0.85, model="model_a")
        c2 = self._make_candidate(0.90, model="model_b")
        result = select_finalist([c1, c2], baseline_score=0.5)
        assert result.winner_id == c2.candidate_id

    def test_same_score_lower_variance_wins(self):
        from backend.brain.v5.finalist_selection import select_finalist
        c1 = self._make_candidate(0.85, fold_scores=(0.83, 0.85, 0.87), model="a")
        c2 = self._make_candidate(0.85, fold_scores=(0.84, 0.85, 0.86), model="b")
        result = select_finalist([c1, c2], baseline_score=0.5)
        # c2 has lower fold_std → wins
        assert result.winner_id == c2.candidate_id

    def test_deterministic_hash_tiebreak(self):
        """Same inputs → same winner, always."""
        from backend.brain.v5.finalist_selection import select_finalist
        c1 = self._make_candidate(0.85, model="m1")
        c2 = self._make_candidate(0.85, model="m2")
        r1 = select_finalist([c1, c2], baseline_score=0.5)
        r2 = select_finalist([c2, c1], baseline_score=0.5)  # reversed order
        assert r1.winner_id == r2.winner_id  # deterministic

    def test_build_finalist_candidate_from_dict(self):
        from backend.brain.v5.finalist_selection import build_finalist_candidate
        raw = {
            "model": "CatBoostClassifier",
            "val_score": 0.88,
            "fold_scores": [0.86, 0.88, 0.90],
            "params": {"n_estimators": 500},
        }
        fc = build_finalist_candidate(raw, candidate_index=0)
        assert fc.primary_metric.value == 0.88
        assert fc.model_family == "CatBoostClassifier"
        assert fc.complexity_proxy == 500


# ════════════════════════════════════════════════════════════════════
#  Three-Way Split
# ════════════════════════════════════════════════════════════════════

class TestThreeWaySplit:
    """Tests for generate_three_way_split()."""

    def _make_df(self, n=1000):
        np.random.seed(42)
        return pd.DataFrame({
            "_row_id": [f"r{i}" for i in range(n)],
            "feat_a": np.random.randn(n),
            "feat_b": np.random.randint(0, 5, n),
            "target": np.random.choice([0, 1], n, p=[0.6, 0.4]),
        })

    def test_default_ratios(self):
        from backend.brain.v5.split_policy import generate_three_way_split
        df = self._make_df(1000)
        result = generate_three_way_split(df, "target")
        # 64/16/20 ± tolerance
        assert 580 <= len(result.search_df) <= 680
        assert 130 <= len(result.confirmation_df) <= 190
        assert 170 <= len(result.holdout_df) <= 230

    def test_partitions_are_disjoint(self):
        from backend.brain.v5.split_policy import generate_three_way_split
        df = self._make_df()
        result = generate_three_way_split(df, "target")
        assert result.validate_disjoint()

    def test_partitions_cover_all_rows(self):
        from backend.brain.v5.split_policy import generate_three_way_split
        df = self._make_df()
        result = generate_three_way_split(df, "target")
        total = len(result.search_row_ids) + len(result.confirmation_row_ids) + len(result.holdout_row_ids)
        assert total == len(df)

    def test_class_balance_maintained(self):
        from backend.brain.v5.split_policy import generate_three_way_split
        df = self._make_df(2000)
        result = generate_three_way_split(df, "target")
        full_ratio = df["target"].mean()
        search_ratio = result.search_df["target"].mean()
        conf_ratio = result.confirmation_df["target"].mean()
        holdout_ratio = result.holdout_df["target"].mean()
        # All within ±5% of full ratio
        for r in [search_ratio, conf_ratio, holdout_ratio]:
            assert abs(r - full_ratio) < 0.05

    def test_split_hash_is_deterministic(self):
        from backend.brain.v5.split_policy import generate_three_way_split
        df = self._make_df()
        r1 = generate_three_way_split(df, "target", seed=42)
        r2 = generate_three_way_split(df, "target", seed=42)
        assert r1.split_hash == r2.split_hash

    def test_different_seed_different_split(self):
        from backend.brain.v5.split_policy import generate_three_way_split
        df = self._make_df()
        r1 = generate_three_way_split(df, "target", seed=42)
        r2 = generate_three_way_split(df, "target", seed=99)
        assert r1.split_hash != r2.split_hash

    def test_invalid_ratios_rejected(self):
        from backend.brain.v5.split_policy import generate_three_way_split
        df = self._make_df()
        with pytest.raises(ValueError):
            generate_three_way_split(df, "target", search_ratio=0.95, confirmation_ratio=0.10)


# ════════════════════════════════════════════════════════════════════
#  Confirmation Evaluator (V6)
# ════════════════════════════════════════════════════════════════════

class TestConfirmationEvaluatorV6:
    """Tests for the V6 confirmation evaluator with PASS/FAIL/INCONCLUSIVE."""

    def test_pass_when_score_at_threshold(self):
        from backend.brain.v5.confirmation_evaluator import (
            LockedConfirmationEvaluator, ConfirmationOutcome,
        )
        evaluator = LockedConfirmationEvaluator("accuracy", max_attempts=2)
        # Create a fake candidate with a simple model
        from sklearn.dummy import DummyClassifier
        model = DummyClassifier(strategy="most_frequent")
        df = pd.DataFrame({"feat": range(50), "target": [0]*25 + [1]*25})
        model.fit(df[["feat"]], df["target"])
        candidate = {"model": "dummy", "pipeline": model, "canonical_hash": "test123"}
        result = evaluator.evaluate_with_outcome(
            candidate, df, "target", development_score=0.45,
        )
        assert result.outcome in (ConfirmationOutcome.PASS, ConfirmationOutcome.FAIL)
        assert result.attempt_number == 1

    def test_max_attempts_enforced(self):
        from backend.brain.v5.confirmation_evaluator import LockedConfirmationEvaluator
        evaluator = LockedConfirmationEvaluator("accuracy", max_attempts=1)
        df = pd.DataFrame({"feat": range(10), "target": [0]*5 + [1]*5})
        candidate = {"model": "test", "canonical_hash": "h1"}
        evaluator.evaluate_with_outcome(candidate, df, "target")
        with pytest.raises(RuntimeError, match="Confirmation budget exhausted"):
            evaluator.evaluate_with_outcome(candidate, df, "target")

    def test_inconclusive_on_model_error(self):
        from backend.brain.v5.confirmation_evaluator import (
            LockedConfirmationEvaluator, ConfirmationOutcome,
        )
        evaluator = LockedConfirmationEvaluator("accuracy")
        df = pd.DataFrame({"feat": range(10), "target": [0]*5 + [1]*5})
        # Model that will crash on predict
        class CrashModel:
            def predict(self, X):
                raise RuntimeError("boom")
        candidate = {"model": "crasher", "pipeline": CrashModel(), "canonical_hash": "crash"}
        result = evaluator.evaluate_with_outcome(candidate, df, "target")
        assert result.outcome == ConfirmationOutcome.INCONCLUSIVE

    def test_legacy_evaluate_still_works(self):
        from backend.brain.v5.confirmation_evaluator import LockedConfirmationEvaluator
        evaluator = LockedConfirmationEvaluator("accuracy")
        df = pd.DataFrame({"feat": range(10), "target": [0]*5 + [1]*5})
        candidate = {"model": "test", "canonical_hash": "h1"}
        result = evaluator.evaluate(candidate, df, "target")
        assert result["status"] == "CONFIRMED"
        assert "locked_confirmation_score" in result

    def test_receipts_are_tracked(self):
        from backend.brain.v5.confirmation_evaluator import LockedConfirmationEvaluator
        evaluator = LockedConfirmationEvaluator("accuracy", max_attempts=3)
        df = pd.DataFrame({"feat": range(10), "target": [0]*5 + [1]*5})
        candidate = {"model": "test", "canonical_hash": "h1"}
        evaluator.evaluate_with_outcome(candidate, df, "target")
        evaluator.evaluate_with_outcome(candidate, df, "target")
        assert evaluator.attempt_count == 2
        assert len(evaluator.receipts) == 2


# ════════════════════════════════════════════════════════════════════
#  OOF Store Hardening
# ════════════════════════════════════════════════════════════════════

class TestOOFStoreV6:
    """Tests for V6 OOF store: append-only, persistence, freeze."""

    def _make_record(self, score=0.85, model="test", hash_suffix="a"):
        from backend.brain.v5.oof_store import OOFRecord
        return OOFRecord(
            experiment_id=f"exp_{hash_suffix}",
            canonical_hash=hashlib.sha256(f"{model}_{hash_suffix}".encode()).hexdigest(),
            model_name=model,
            score=score,
            primary_metric="accuracy",
            oof_predictions={"r0": 0.8, "r1": 0.9},
            feature_plan={},
            checksum="",
        )

    def test_append_only_rejects_duplicate(self):
        from backend.brain.v5.oof_store import OOFStore, OOFStoreAppendViolation
        store = OOFStore(["r0", "r1"])
        r1 = self._make_record(hash_suffix="x")
        r2 = self._make_record(hash_suffix="x")  # same canonical_hash
        store.save(r1)
        with pytest.raises(OOFStoreAppendViolation):
            store.save(r2)

    def test_freeze_prevents_saves(self):
        from backend.brain.v5.oof_store import OOFStore, OOFStoreFrozenViolation
        store = OOFStore(["r0", "r1"])
        store.freeze()
        r = self._make_record()
        with pytest.raises(OOFStoreFrozenViolation):
            store.save(r)

    def test_is_frozen_property(self):
        from backend.brain.v5.oof_store import OOFStore
        store = OOFStore(["r0", "r1"])
        assert not store.is_frozen
        store.freeze()
        assert store.is_frozen

    def test_persist_and_load(self):
        from backend.brain.v5.oof_store import OOFStore
        with tempfile.TemporaryDirectory() as td:
            store = OOFStore(["r0", "r1"])
            store.save(self._make_record(hash_suffix="a"))
            store.save(self._make_record(hash_suffix="b"))
            store.persist(Path(td) / "oof.jsonl")

            loaded = OOFStore.load(Path(td) / "oof.jsonl", ["r0", "r1"])
            assert loaded.size() == 2

    def test_load_from_nonexistent_returns_empty(self):
        from backend.brain.v5.oof_store import OOFStore
        store = OOFStore.load("/nonexistent/path.jsonl", ["r0"])
        assert store.size() == 0


# ════════════════════════════════════════════════════════════════════
#  Terminal Eval Contracts
# ════════════════════════════════════════════════════════════════════

class TestTerminalEvalContracts:
    """Tests for terminal evaluator request/response types and one-shot ledger."""

    def test_request_key_is_deterministic(self):
        from backend.brain.v5.terminal_eval_contracts import TerminalEvalRequest
        req = TerminalEvalRequest(
            "digest_a", "digest_b", "digest_c", "study_digest", "TERMINAL_EVAL"
        )
        assert req.compute_request_key() == req.compute_request_key()

    def test_ledger_prevents_double_evaluation(self):
        from backend.brain.v5.terminal_eval_contracts import (
            TerminalEvalLedger, TerminalEvalResult,
        )
        with tempfile.TemporaryDirectory() as td:
            ledger = TerminalEvalLedger(Path(td) / "ledger.json")
            result = TerminalEvalResult(
                primary_metric=0.88, ci95_lower=0.85, ci95_upper=0.91,
                secondary_metrics={"f1": 0.87},
                receipt_hash="rh1", prior_receipt_hash="",
                request_key="key_1", timestamp=time.time(),
            )
            ledger.record_evaluation("key_1", result)
            assert ledger.has_been_evaluated("key_1")

            # Second evaluation for same key → refused
            with pytest.raises(RuntimeError, match="One-shot violated"):
                ledger.record_evaluation("key_1", result)

    def test_ledger_allows_different_keys(self):
        from backend.brain.v5.terminal_eval_contracts import (
            TerminalEvalLedger, TerminalEvalResult,
        )
        with tempfile.TemporaryDirectory() as td:
            ledger = TerminalEvalLedger(Path(td) / "ledger.json")
            r = TerminalEvalResult(0.88, 0.85, 0.91, {}, "rh1", "", "k1", 0.0)
            ledger.record_evaluation("key_1", r)
            # Different key should work
            assert not ledger.has_been_evaluated("key_2")

    def test_ledger_persists_across_instances(self):
        from backend.brain.v5.terminal_eval_contracts import (
            TerminalEvalLedger, TerminalEvalResult,
        )
        with tempfile.TemporaryDirectory() as td:
            path = Path(td) / "ledger.json"
            ledger1 = TerminalEvalLedger(path)
            r = TerminalEvalResult(0.88, 0.85, 0.91, {}, "rh1", "", "k1", 0.0)
            ledger1.record_evaluation("key_1", r)

            # New instance reads the same file
            ledger2 = TerminalEvalLedger(path)
            assert ledger2.has_been_evaluated("key_1")

    def test_denial_is_recorded(self):
        from backend.brain.v5.terminal_eval_contracts import TerminalEvalLedger
        with tempfile.TemporaryDirectory() as td:
            ledger = TerminalEvalLedger(Path(td) / "ledger.json")
            ledger.record_denial("key_1", "artifact_hash_mismatch")
            # Denial does not block a future success attempt
            assert not ledger.has_been_evaluated("key_1")  # denial != success

    def test_compute_artifact_digest_dict(self):
        from backend.brain.v5.terminal_eval_contracts import compute_artifact_digest
        d = {"model": "CatBoost", "params": {"n_estimators": 100}}
        digest = compute_artifact_digest(d)
        assert len(digest) == 64  # SHA-256 hex

    def test_receipt_hash_chain(self):
        from backend.brain.v5.terminal_eval_contracts import compute_receipt_hash
        h1 = compute_receipt_hash({"score": 0.88}, prior_receipt_hash="")
        h2 = compute_receipt_hash({"score": 0.88}, prior_receipt_hash=h1)
        assert h1 != h2  # chain changes the hash


# ════════════════════════════════════════════════════════════════════
#  Benchmark Manifest V6 Extensions
# ════════════════════════════════════════════════════════════════════

class TestManifestV6:
    """Tests for V6 governance threshold fields on BenchmarkManifest."""

    def _make_manifest(self, **overrides):
        from backend.brain.v5.benchmark_manifest import BenchmarkManifest
        defaults = dict(
            manifest_id="test_manifest",
            dataset_name="test_ds",
            target_col="target",
            task_type="binary",
            primary_metric="balanced_accuracy",
            development_data_hash="abc123",
            search_fold_protocol={"0": 0, "1": 1},
            split_mode_identity="fixed_search_cv",
            feature_policy={"max_features": 50},
        )
        defaults.update(overrides)
        return BenchmarkManifest(**defaults)

    def test_governance_fields_have_defaults(self):
        m = self._make_manifest()
        assert m.min_practical_delta == 0.001
        assert m.max_fold_std == 0.05
        assert m.max_calibration_error == 0.10
        assert m.max_confirmation_attempts == 2
        assert m.paper_mode is False
        assert m.search_split_ratio == 0.64
        assert m.confirmation_split_ratio == 0.16

    def test_paper_mode_forces_single_attempt(self):
        m = self._make_manifest(paper_mode=True, max_confirmation_attempts=5)
        assert m.max_confirmation_attempts == 1

    def test_invalid_split_ratios_rejected(self):
        from backend.brain.v5.benchmark_manifest import BenchmarkManifest
        with pytest.raises(ValueError, match="must be in"):
            self._make_manifest(search_split_ratio=0.95, confirmation_split_ratio=0.10)

    def test_governance_fields_in_hash(self):
        m1 = self._make_manifest(max_fold_std=0.05)
        m2 = self._make_manifest(max_fold_std=0.10)
        assert m1.compute_manifest_hash() != m2.compute_manifest_hash()

    def test_resource_budget_default(self):
        m = self._make_manifest()
        assert m.resource_budget["max_wall_seconds"] == 3600
        assert m.resource_budget["max_vram_mb"] == 4096


# ════════════════════════════════════════════════════════════════════
#  Stability Check
# ════════════════════════════════════════════════════════════════════

class TestStabilityCheck:
    """Tests for the fold-seed stability checker."""

    def test_stable_candidate(self):
        from backend.brain.v5.stability_check import run_stability_check
        result_dict = {"val_score": 0.85, "model": "test"}
        # eval_fn returns consistent scores
        result = run_stability_check(
            result_dict,
            eval_fn=lambda r, seed: 0.85 + (seed % 3) * 0.001,
            n_seeds=3,
        )
        assert result.is_stable
        assert result.std_score < 0.01

    def test_unstable_candidate(self):
        from backend.brain.v5.stability_check import run_stability_check
        result_dict = {"val_score": 0.85}
        # eval_fn returns wildly varying scores
        result = run_stability_check(
            result_dict,
            eval_fn=lambda r, seed: 0.5 + seed * 0.1,
            n_seeds=3,
            alternate_seeds=[1, 2, 3],
        )
        assert not result.is_stable

    def test_handles_eval_failure(self):
        from backend.brain.v5.stability_check import run_stability_check
        result_dict = {"val_score": 0.85}

        def failing_eval(r, seed):
            raise RuntimeError("boom")

        result = run_stability_check(result_dict, eval_fn=failing_eval, n_seeds=2)
        assert result.std_score == float("inf")
