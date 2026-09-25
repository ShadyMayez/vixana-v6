from __future__ import annotations

import json
from pathlib import Path


ROOT = Path(__file__).resolve().parents[2]
AUDIT_DIR = ROOT / "docs" / "architecture" / "v6" / "audits"

EXPECTED_S1_S2 = {
    "V-001",
    "V-002",
    "V-003",
    "V-004",
    "V-005",
    "V-006",
    "V-007",
    "V-008",
    "V-009",
    "V-010",
    "V-013",
    "V-014",
    "V-016",
    "V-017",
    "V-018",
    "V-019",
    "V-020",
    "V-021",
    "V-022",
    "V-025",
    "V-029",
    "V-030",
    "V-031",
    "V-032",
    "V-033",
    "V-034",
}

REUSE_DECISIONS = {
    "REUSE_AS_IS",
    "PORT_WITH_FIXES",
    "REIMPLEMENT",
    "DO_NOT_PORT",
}


def _load(name: str) -> dict:
    return json.loads((AUDIT_DIR / name).read_text(encoding="utf-8"))


def _source_path(reference: str) -> Path:
    return ROOT / reference.split(":", 1)[0]


def test_gate0_records_no_experiment_execution() -> None:
    audit = _load("gate0_current_state_audit.json")

    assert audit["gate"] == 0
    assert audit["scientific_evidence"] is False
    assert audit["gate_status"] == "VERIFIED"
    assert audit["gate_conclusion"]["gate_0_complete"] is True
    assert audit["gate_conclusion"]["gate_0_verified"] is True
    assert audit["gate_conclusion"]["tracked_audit_path"] == (
        "docs/architecture/v6/audits/gate0_current_state_audit.md"
    )
    assert audit["gate_conclusion"]["scientific_claims_permitted"] is False
    assert all(
        status == "NOT_RUN_NOT_AUTHORIZED"
        for status in audit["execution"].values()
    )


def test_production_path_is_ordered_and_backed_by_current_source() -> None:
    audit = _load("gate0_current_state_audit.json")
    path = audit["production_entry_path"]

    assert [entry["order"] for entry in path] == list(range(1, len(path) + 1))
    assert path[0]["symbol"] == "start_run"
    assert path[-1]["symbol"] == "V5Pipeline.run"
    for entry in path:
        assert (ROOT / entry["source"]).is_file(), entry

    for finding in audit["findings"]:
        assert finding["evidence"], finding["id"]
        for reference in finding["evidence"]:
            assert _source_path(reference).exists(), reference


def test_every_considered_legacy_component_has_exactly_one_valid_decision() -> None:
    record = _load("gate0_legacy_reuse_decisions.json")
    decisions = record["decisions"]
    component_ids = [item["component_id"] for item in decisions]

    assert record["allowed_decisions"] == [
        "REUSE_AS_IS",
        "PORT_WITH_FIXES",
        "REIMPLEMENT",
        "DO_NOT_PORT",
    ]
    assert len(component_ids) == len(set(component_ids))
    assert len(decisions) >= 20

    for item in decisions:
        assert "production_callers" in item, item["component_id"]
        assert "downstream_consumers" in item, item["component_id"]
        assert item["decision"] in REUSE_DECISIONS, item["component_id"]
        assert item["rationale"].strip()
        assert item["v6_verification"].strip()
        assert item["dependency_cost"].strip()
        assert item["source_locations"]
        for source in item["source_locations"]:
            assert (ROOT / source).exists(), source
        for test_path in item["current_test_evidence"]:
            assert (ROOT / test_path).is_file(), test_path


def test_all_s1_s2_legacy_findings_have_a_v6_disposition_and_proof() -> None:
    trace = _load("gate0_defect_traceability.json")
    defects = trace["defects"]
    ids = [item["id"] for item in defects]

    assert set(ids) == EXPECTED_S1_S2
    assert len(ids) == len(set(ids))

    for item in defects:
        assert item["severity"] in {"S1", "S2"}
        assert item["current_status"] in trace["status_vocabulary"]
        assert item["evidence"]
        assert item["v6_disposition"].strip()
        assert item["planned_proof"].strip()
        assert 1 <= item["closure_gate"] <= 6
        for reference in item["evidence"]:
            assert _source_path(reference).exists(), reference


def test_v6_scope_keeps_autogluon_out_of_implementation_tree() -> None:
    v6_root = ROOT / "backend" / "automl" / "v6"
    if not v6_root.exists():
        return

    offending = []
    for source in v6_root.rglob("*.py"):
        if "autogluon" in source.read_text(encoding="utf-8").lower():
            offending.append(str(source.relative_to(ROOT)))
    assert offending == []


def test_gate_status_separates_implementation_from_experiment_authority() -> None:
    status = _load("gate_status.json")

    assert status["implementation_authorized"] is True
    assert status["training_authorized"] is False
    assert status["benchmarks_authorized"] is False
    assert status["comparative_experiments_authorized"] is False
    assert status["live_ollama_authorized"] is False
    assert status["gates"]["0"]["status"] == "VERIFIED"
    assert status["gates"]["0"]["tracked_audit_path"] == (
        "docs/architecture/v6/audits/gate0_current_state_audit.md"
    )
    assert status["gates"]["6"]["status"] == "BLOCKED_PENDING_EXPLICIT_AUTHORIZATION"


def test_tracked_gate0_pack_is_complete_and_all_internal_paths_resolve() -> None:
    audit = _load("gate0_current_state_audit.json")
    reuse = _load("gate0_legacy_reuse_decisions.json")
    defects = _load("gate0_defect_traceability.json")
    status = _load("gate_status.json")

    assert len(reuse["decisions"]) == 24
    assert len(defects["defects"]) == 26
    assert any(
        finding["capability"] == "Ollama structured reasoning"
        for finding in audit["findings"]
    )
    assert any(
        finding["capability"] == "TabPFN identity"
        for finding in audit["findings"]
    )

    for evidence_path in status["gates"]["0"]["evidence"]:
        assert (ROOT / evidence_path).exists(), evidence_path

    audit_markdown = (
        AUDIT_DIR / "gate0_current_state_audit.md"
    ).read_text(encoding="utf-8")
    for evidence_path in status["gates"]["0"]["evidence"][1:4]:
        assert evidence_path in audit_markdown
