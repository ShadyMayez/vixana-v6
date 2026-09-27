"""PRE13 managed outcome reconciliation; all fits are synthetic DEVELOPMENT_TEST."""

from __future__ import annotations

import json
import runpy
from pathlib import Path

import pytest

from backend.automl.v6.canonical import canonical_digest
from backend.automl.v6.gate6_authority import Gate6Receipt, Gate6ReceiptKind
from backend.automl.v6.final_runtime_qualification_v2 import (
    build_physical_fit_census_v1, verify_physical_fit_census_v1,
)
from backend.automl.v6.physical_fit_provenance import census_physical_fits


@pytest.fixture(autouse=True)
def cleanup_reconciliation_scratch(tmp_path: Path):
    yield
    import shutil
    shutil.rmtree(tmp_path, ignore_errors=True)


def _mixed_root(root: Path) -> Path:
    previous = runpy.run_path(str(Path(__file__).with_name("test_s24c_pre11_fit_provenance.py")))
    previous["test_mixed_census_gate6_completion_and_fault_terminal"](root)
    return root / "ledger" / "managed_completed_fit_attempt_finished.json"


def _terminal(path: Path, outcome: str) -> None:
    item = json.loads(path.read_text())
    item["payload"]["outcome"] = outcome
    item["payload_digest"] = canonical_digest(item["payload"])
    item["receipt_digest"] = Gate6Receipt(
        sequence=item["sequence"], kind=Gate6ReceiptKind(item["kind"]),
        payload_digest=item["payload_digest"],
        previous_receipt_digest=item["previous_receipt_digest"],
    ).digest
    path.write_text(json.dumps(item))


def test_pre12_completed_worker_integrity_failed_gate6_is_not_clean(tmp_path: Path) -> None:
    terminal = _mixed_root(tmp_path)
    roots = ("direct", "managed_completed", "managed_fault", "ledger")
    clean_census = build_physical_fit_census_v1(tmp_path, roots)
    _terminal(terminal, "INTEGRITY_FAILED")
    result = census_physical_fits((tmp_path,))
    assert result["total_real_physical_fits"] == 3
    assert result["completed"] == 1
    assert result["failed"] >= 1
    assert result["unresolved"] + result["unprovenanced"] > 0
    with pytest.raises(ValueError):
        build_physical_fit_census_v1(tmp_path, roots)
    with pytest.raises(ValueError):
        verify_physical_fit_census_v1(clean_census, tmp_path)


@pytest.mark.parametrize(
    ("gate6_outcome", "physical_outcome", "expected_class", "defect"),
    [
        ("COMPLETED", "COMPLETED", "completed", False),
        ("FIT_FAILED", "COMPLETED", "failed", True),
        ("TIMED_OUT", "COMPLETED", "failed", True),
        ("CANCELLED", "COMPLETED", "failed", True),
        ("RESOURCE_LIMIT_EXCEEDED", "COMPLETED", "failed", True),
        ("INTEGRITY_FAILED", "COMPLETED", "failed", True),
        ("FIT_FAILED", "FAILED", "failed", False),
        ("COMPLETED", "FAILED", "failed", True),
        ("INTEGRITY_FAILED", None, "fault_injected_terminal", False),
        ("COMPLETED", None, "unresolved", True),
    ],
)
def test_managed_outcome_cross_product(
    tmp_path: Path, gate6_outcome: str, physical_outcome: str | None,
    expected_class: str, defect: bool,
) -> None:
    terminal = _mixed_root(tmp_path)
    _terminal(terminal, gate6_outcome)
    finish_path = tmp_path / "managed_completed" / "gate6_physical_provenance" / "managed_completed" / "gate6_physical_fit_finished.json"
    if physical_outcome is None:
        finish_path.unlink()
    elif physical_outcome == "FAILED":
        finish = json.loads(finish_path.read_text())
        finish["terminal_outcome"] = "FAILED"
        finish["failure_classification"] = "TEST_FAILURE"
        finish_path.write_text(json.dumps(finish))
    summary = census_physical_fits((tmp_path,))
    assert summary[expected_class] >= 1
    assert summary["completed"] == (2 if expected_class == "completed" else 1)
    assert (summary["unprovenanced"] > 0) == defect
    roots = ("direct", "managed_completed", "managed_fault", "ledger")
    if defect:
        with pytest.raises(ValueError, match="physical fit census has defects"):
            build_physical_fit_census_v1(tmp_path, roots)
    else:
        census = build_physical_fit_census_v1(tmp_path, roots)
        row = next(row for row in census["fits"] if row["fit_identity"] == "managed_completed")
        assert row["terminal_outcome"] == (physical_outcome or "FAULT_INJECTED_TERMINAL")


@pytest.mark.parametrize("mutation", [
    "missing_terminal", "wrong_attempt", "wrong_fit", "wrong_pid",
    "wrong_start_token", "receipt_substitution", "physical_substitution",
    "duplicate_terminal", "conflicting_terminal", "missing_proof",
    "missing_started_receipt", "conflicting_started_receipt",
])
def test_managed_custody_mutations_fail_closed(tmp_path: Path, mutation: str) -> None:
    terminal = _mixed_root(tmp_path)
    start = tmp_path / "managed_completed" / "gate6_physical_provenance" / "managed_completed" / "gate6_physical_fit_started.json"
    finish = start.with_name("gate6_physical_fit_finished.json")
    proof = tmp_path / "managed_completed" / "gate6_fit_start_proofs" / "nonce-managed_completed.json"
    if mutation == "missing_terminal":
        terminal.unlink()
    elif mutation in {"wrong_attempt", "wrong_fit", "wrong_pid", "wrong_start_token", "receipt_substitution"}:
        item = json.loads(terminal.read_text())
        if mutation == "wrong_attempt":
            item["payload"]["attempt_id"] = "other_attempt"
        elif mutation == "wrong_fit":
            item["payload"]["planned_fit_id"] = "other_fit"
        elif mutation == "wrong_pid":
            item["payload"]["physical_identity"]["worker_pid"] += 1
        elif mutation == "wrong_start_token":
            item["payload"]["physical_identity"]["worker_start_token"] += 1
        else:
            item["payload"]["previous_receipt_digest"] = "a" * 64
        item["payload_digest"] = canonical_digest(item["payload"])
        item["receipt_digest"] = Gate6Receipt(
            sequence=item["sequence"], kind=Gate6ReceiptKind(item["kind"]),
            payload_digest=item["payload_digest"],
            previous_receipt_digest=item["previous_receipt_digest"],
        ).digest
        terminal.write_text(json.dumps(item))
    elif mutation == "physical_substitution":
        item = json.loads(finish.read_text())
        item["worker_pid"] += 1
        finish.write_text(json.dumps(item))
    elif mutation in {"duplicate_terminal", "conflicting_terminal"}:
        second = terminal.with_name("duplicate_fit_attempt_finished.json")
        second.write_bytes(terminal.read_bytes())
        if mutation == "conflicting_terminal":
            _terminal(second, "INTEGRITY_FAILED")
    elif mutation == "missing_proof":
        proof.unlink()
    elif mutation == "missing_started_receipt":
        terminal.with_name("managed_completed_fit_attempt_started.json").unlink()
    elif mutation == "conflicting_started_receipt":
        original = terminal.with_name("managed_completed_fit_attempt_started.json")
        item = json.loads(original.read_text())
        item["payload"]["evidence_digest"] = "f" * 64
        item["payload_digest"] = canonical_digest(item["payload"])
        item["receipt_digest"] = Gate6Receipt(
            sequence=item["sequence"], kind=Gate6ReceiptKind(item["kind"]),
            payload_digest=item["payload_digest"],
            previous_receipt_digest=item["previous_receipt_digest"],
        ).digest
        original.with_name("conflicting_fit_attempt_started.json").write_text(json.dumps(item))
    summary = census_physical_fits((tmp_path,))
    assert summary["completed"] == 1
    assert summary["unresolved"] + summary["unprovenanced"] + summary["duplicates"] > 0
    with pytest.raises(ValueError, match="physical fit census has defects"):
        build_physical_fit_census_v1(tmp_path, ("direct", "managed_completed", "managed_fault", "ledger"))


def test_success_terminal_without_matching_physical_start_fails_closed(tmp_path: Path) -> None:
    _mixed_root(tmp_path)
    start = tmp_path / "managed_completed" / "gate6_physical_provenance" / "managed_completed" / "gate6_physical_fit_started.json"
    finish = start.with_name("gate6_physical_fit_finished.json")
    start.unlink()
    finish.unlink()
    summary = census_physical_fits((tmp_path,))
    assert summary["completed"] == 1
    assert summary["unprovenanced"] > 0
    with pytest.raises(ValueError, match="physical fit census has defects"):
        build_physical_fit_census_v1(tmp_path, ("direct", "managed_completed", "managed_fault", "ledger"))
