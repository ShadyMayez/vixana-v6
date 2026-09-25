from __future__ import annotations

import json
from pathlib import Path

import pytest

from backend.automl.v6.authorization import AuthorizationRefused
from backend.automl.v6.gate3_engine import Gate3ScriptedEngine
from backend.automl.v6.protected_evaluation import PromotionSupportStatus
from backend.automl.v6.receipts import ProtectedReceiptStore, ReceiptKind
from tests.v6.gate3_fixtures import make_gate3_fixture


def test_gate3_scripted_path_mechanizes_full_protected_sequence(tmp_path) -> None:
    fixture = make_gate3_fixture(tmp_path, challenger_count=2)

    result = Gate3ScriptedEngine().execute(
        fixture.request,
        authorization=fixture.authorization,
    )

    assert result.scientific_evidence is False
    assert result.promotion_decision.selected_candidate_id == "challenger_2"
    assert all(
        comparison.status is PromotionSupportStatus.SUPPORTED
        for comparison in result.promotion_decision.comparisons
    )
    assert result.artifact_freeze.frozen_artifact_digest == fixture.refit_artifact.digest
    assert result.terminal_report.frozen_artifact_digest == fixture.refit_artifact.digest
    assert {entry.capability for entry in result.trace} == {
        "preregistration",
        "one_shot_promotion",
        "locked_refit",
        "artifact_freeze",
        "one_shot_terminal",
    }
    assert len(result.receipt_paths) == 9
    assert all(Path(path).is_file() for path in result.receipt_paths)


def test_gate3_manifest_is_versioned_immutable_and_non_scientific(tmp_path) -> None:
    fixture = make_gate3_fixture(tmp_path)
    result = Gate3ScriptedEngine().execute(
        fixture.request,
        authorization=fixture.authorization,
    )

    payload = json.loads(Path(result.manifest_path).read_text(encoding="utf-8"))

    assert payload["manifest_digest"] == result.manifest_digest
    assert payload["schema_version"] == "vixana.v6.protected-evaluation-manifest/1.0"
    assert payload["scientific_evidence"] is False
    assert payload["hypothesis_family_digest"] == (
        fixture.preregistration.hypothesis_family_digest
    )
    with pytest.raises(FileExistsError, match="immutable V6 artifact"):
        Gate3ScriptedEngine().execute(
            fixture.request,
            authorization=fixture.authorization,
        )


def test_gate3_receipts_capture_the_only_legal_success_path(tmp_path) -> None:
    fixture = make_gate3_fixture(tmp_path)
    Gate3ScriptedEngine().execute(
        fixture.request,
        authorization=fixture.authorization,
    )
    store = ProtectedReceiptStore.load(
        tmp_path / fixture.request.run_id,
        run_id=fixture.request.run_id,
    )

    assert [receipt.kind for receipt in store.receipts] == [
        ReceiptKind.PREREGISTRATION,
        ReceiptKind.PROMOTION_ACCESS,
        ReceiptKind.PROMOTION_DECISION,
        ReceiptKind.REFIT_LOCK,
        ReceiptKind.REFIT_OUTCOME,
        ReceiptKind.ARTIFACT_FREEZE,
        ReceiptKind.TERMINAL_ACCESS,
        ReceiptKind.TERMINAL_REPORT,
        ReceiptKind.FINALIZED,
    ]


def test_gate3_refuses_missing_authorization_before_writing_artifacts(tmp_path) -> None:
    fixture = make_gate3_fixture(tmp_path)

    with pytest.raises(AuthorizationRefused, match="no authorization"):
        Gate3ScriptedEngine().execute(fixture.request, authorization=None)

    assert not (tmp_path / fixture.request.run_id).exists()
