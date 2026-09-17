"""Runtime proof that governance payloads are validated, canonicalized, and signed."""

from __future__ import annotations

import ast
import json
import os
import stat
from dataclasses import fields
from pathlib import Path
from typing import get_type_hints

import pytest
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from backend.governance.canonical import canonicalize
from backend.governance.identity import SchemaValidationError
from backend.governance.signer import (
    KEY_PATH_ENV,
    TRUSTED_KEYS_PATH_ENV,
    SignedPayload,
    SigningConfigurationError,
    issue_signing_capability,
    derive_evaluator_key_id,
    provision_signing_material,
    sign_payload,
    verify_payload,
)


def _artifact_build_receipt(timestamp: int | float = 1_786_000_000_000) -> dict[str, object]:
    return {
        "build_receipt_id": "bld_runtime_001",
        "finalist_recipe_digest": "a" * 64,
        "artifact_digest": "b" * 64,
        "builder_identity": "vixana-builder",
        "refit_policy": "fold_safe_dev_refit",
        "build_timestamp": timestamp,
        "builder_signature": "upstream-builder-attestation",
    }


def _confirmation_request(study_digest: str) -> dict[str, object]:
    return {
        "request_id": "req_conf_runtime_001",
        "study_digest": study_digest,
        "reservation_id": "res_runtime_001",
        "artifact_digest": "a" * 64,
        "authorization_id": "auth_runtime_001",
        "protocol_version": "2.1.0",
        "predecessor_state": "S_FINALIST_FROZEN",
        "build_receipt_id": "bld_runtime_001",
        "finalist_recipe_id": "rec_runtime_001",
        "idempotency_hash": "b" * 64,
        "timestamp": 1_786_000_000_000,
    }


@pytest.fixture
def signing_key(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> Path:
    key_path = tmp_path / "governance-signing.key"
    monkeypatch.setenv(KEY_PATH_ENV, str(key_path))
    monkeypatch.setenv(TRUSTED_KEYS_PATH_ENV, str(tmp_path / "trusted-keys.json"))
    return key_path


@pytest.fixture
def signing_capability(signing_key: Path):
    """⛔ NOW DEPENDS ON signing_key AND ON PROVISIONED MATERIAL.

    It used to be a zero-argument constructor call, which is exactly why it proved
    nothing: the capability existed before any key did. An attested capability cannot
    be issued until the host has been provisioned, so the ordering is now real rather
    than incidental.
    """
    provision_signing_material()
    return issue_signing_capability(principal="test", issuer="tests.backend")


def test_u1_round_trip_uses_registered_trusted_key(
    signing_key: Path, signing_capability
) -> None:
    """A valid signature verifies only after its key is present in the trusted registry."""
    payload = _artifact_build_receipt()
    registered_key_id = provision_signing_material()
    signed = sign_payload(payload, "ArtifactBuildReceipt", signing_capability)

    assert signed.canonical_bytes == canonicalize(payload, "ArtifactBuildReceipt")
    assert signed.evaluator_key_id == registered_key_id
    assert verify_payload(payload, signed).reason_code == "VERIFIED"
    assert stat.S_IMODE(signing_key.stat().st_mode) == 0o600


def test_t2_schema_invalid_payload_is_refused_before_signing(
    monkeypatch: pytest.MonkeyPatch, signing_key: Path, signing_capability
) -> None:
    """T2: no signing operation can occur when the schema rejects the payload."""
    import backend.governance.signer as signer

    signing_called = False

    def cannot_sign():
        nonlocal signing_called
        signing_called = True
        raise AssertionError("private key access must not occur for invalid data")

    monkeypatch.setattr(signer, "_private_key", cannot_sign)
    with pytest.raises(SchemaValidationError):
        sign_payload(
            _artifact_build_receipt(timestamp=1_786_000_000.123),
            "ArtifactBuildReceipt",
            signing_capability,
        )
    assert not signing_called
    # ⛔ THE OLD ASSERTION HERE WAS `not signing_key.exists()` — A PROXY, AND IT IS NOW
    # SUPERSEDED RATHER THAN DELETED. It read "no key file appeared" as "no signing
    # occurred", which only held while a mint GENERATED the key on first use. That
    # bootstrap was the defect removed in this package: the fixture now provisions the
    # key before the test body runs, so the file legitimately exists and the proxy
    # measures nothing.
    #
    # The proposition T2 actually asserts — that schema rejection happens BEFORE any
    # private-key access — is carried directly by `signing_called` above, which patches
    # the accessor itself. A byte-level check replaces a file-existence stand-in.
    assert signing_key.exists(), (
        "the key must be provisioned before the test body; if it is absent the "
        "signing_called assertion above passes vacuously"
    )


def test_t3_float_seconds_timestamp_is_rejected(signing_key: Path, signing_capability) -> None:
    """T3: canonicalization must not turn float seconds into a signed payload."""
    with pytest.raises(SchemaValidationError):
        sign_payload(_artifact_build_receipt(timestamp=1_786_000_000.123), "ArtifactBuildReceipt", signing_capability)


def test_t4_integer_seconds_timestamp_is_rejected_by_floor(signing_key: Path, signing_capability) -> None:
    """T4: the minimum structurally rejects the 1000x integer unit mistake."""
    with pytest.raises(SchemaValidationError):
        sign_payload(_artifact_build_receipt(timestamp=1_786_000_000), "ArtifactBuildReceipt", signing_capability)


def test_t5_integer_milliseconds_timestamp_is_accepted(signing_key: Path, signing_capability) -> None:
    """T5: legitimate integer Unix milliseconds remain signable."""
    provision_signing_material()
    signed = sign_payload(_artifact_build_receipt(), "ArtifactBuildReceipt", signing_capability)
    assert verify_payload(_artifact_build_receipt(), signed)


def test_t6_integer_nanoseconds_timestamp_is_rejected(signing_key: Path, signing_capability) -> None:
    """T6: nanosecond-scale integers exceed the schema maximum."""
    with pytest.raises(SchemaValidationError):
        sign_payload(_artifact_build_receipt(timestamp=1_786_000_000_000_000_000), "ArtifactBuildReceipt", signing_capability)


def test_t7_malformed_study_digest_is_rejected(signing_key: Path, signing_capability) -> None:
    """T7: the one-shot transaction-key digest cannot be an arbitrary string."""
    with pytest.raises(SchemaValidationError):
        sign_payload(_confirmation_request("not-a-sha256-digest"), "ConfirmationRequest", signing_capability)


def test_t8_well_formed_study_digest_is_accepted(signing_key: Path, signing_capability) -> None:
    """T8: a 64-character lowercase hexadecimal study digest is accepted."""
    payload = _confirmation_request("c" * 64)
    provision_signing_material()
    signed = sign_payload(payload, "ConfirmationRequest", signing_capability)
    assert verify_payload(payload, signed)


def test_t9_tampering_with_a_signed_field_fails_verification(signing_key: Path, signing_capability) -> None:
    """T9: canonicalized payload bytes bind every signed field."""
    payload = _artifact_build_receipt()
    provision_signing_material()
    signed = sign_payload(payload, "ArtifactBuildReceipt", signing_capability)
    tampered = dict(payload, builder_identity="attacker")
    assert not verify_payload(tampered, signed)


def test_t10_runtime_has_one_canonicalization_path_and_no_json_signing_path() -> None:
    """T10: repository-level guard against a second runtime canonicalizer drifting in."""
    backend_root = Path(__file__).resolve().parents[2] / "backend"
    imports: list[Path] = []
    for source_path in backend_root.rglob("*.py"):
        if any(part.startswith(".venv") for part in source_path.relative_to(backend_root).parts):
            continue
        source = source_path.read_bytes()
        if b"import rfc8785" in source or b"from rfc8785 import" in source:
            imports.append(source_path)

    assert imports == [backend_root / "governance" / "canonical.py"]
    signer_tree = ast.parse((backend_root / "governance" / "signer.py").read_text(encoding="utf-8"))
    assert not any(
        isinstance(node, ast.Call)
        and isinstance(node.func, ast.Attribute)
        and isinstance(node.func.value, ast.Name)
        and node.func.value.id == "json"
        and node.func.attr == "dumps"
        for node in ast.walk(signer_tree)
    )


def test_t11_signer_fails_closed_without_key_environment_variable(
    monkeypatch: pytest.MonkeyPatch, signing_capability
) -> None:
    """T11: an unset configuration has an explicit, path-free failure reason."""
    monkeypatch.delenv(KEY_PATH_ENV, raising=False)
    with pytest.raises(SigningConfigurationError) as raised:
        sign_payload(_artifact_build_receipt(), "ArtifactBuildReceipt", signing_capability)

    assert raised.value.reason_code == "SIGNING_KEY_ENV_UNSET"
    assert KEY_PATH_ENV in str(raised.value)
    assert os.sep not in str(raised.value)


def test_u2_attacker_keypair_is_unknown_to_the_registry(signing_key: Path, signing_capability) -> None:
    payload = _artifact_build_receipt()
    provision_signing_material()
    genuine = sign_payload(payload, "ArtifactBuildReceipt", signing_capability)
    attacker_key = Ed25519PrivateKey.generate()
    attacker_public_key = attacker_key.public_key().public_bytes(
        encoding=serialization.Encoding.Raw,
        format=serialization.PublicFormat.Raw,
    )
    forged = SignedPayload(
        genuine.schema_name,
        genuine.canonical_bytes,
        attacker_key.sign(b"vixana_governance_wp1:" + genuine.canonical_bytes),
        derive_evaluator_key_id(attacker_public_key),
    )

    assert verify_payload(payload, forged).reason_code == "UNKNOWN_KEY_ID"


def test_u3_payload_key_id_absent_from_registry_is_unknown(signing_key: Path, signing_capability) -> None:
    payload = _artifact_build_receipt()
    provision_signing_material()
    signed = sign_payload(payload, "ArtifactBuildReceipt", signing_capability)
    absent_key = SignedPayload(
        signed.schema_name, signed.canonical_bytes, signed.signature, "key_" + "0" * 64
    )

    assert verify_payload(payload, absent_key).reason_code == "UNKNOWN_KEY_ID"


def test_u4_unset_trusted_registry_environment_fails_closed_without_path(
    monkeypatch: pytest.MonkeyPatch, signing_key: Path, signing_capability
) -> None:
    payload = _artifact_build_receipt()
    provision_signing_material()
    signed = sign_payload(payload, "ArtifactBuildReceipt", signing_capability)
    monkeypatch.delenv(TRUSTED_KEYS_PATH_ENV)

    result = verify_payload(payload, signed)

    assert not result
    assert result.reason_code == "TRUSTED_KEYS_ENV_UNSET"
    assert os.sep not in result.reason_code


def test_u5_unparseable_trusted_registry_fails_closed(signing_key: Path, signing_capability) -> None:
    payload = _artifact_build_receipt()
    provision_signing_material()
    signed = sign_payload(payload, "ArtifactBuildReceipt", signing_capability)
    Path(os.environ[TRUSTED_KEYS_PATH_ENV]).write_text("not json", encoding="utf-8")

    assert verify_payload(payload, signed).reason_code == "TRUSTED_KEYS_FILE_UNPARSEABLE"


def test_trusted_registry_missing_file_and_malformed_entry_have_distinct_failures(
    signing_key: Path, signing_capability
) -> None:
    payload = _artifact_build_receipt()
    provision_signing_material()
    signed = sign_payload(payload, "ArtifactBuildReceipt", signing_capability)
    registry_path = Path(os.environ[TRUSTED_KEYS_PATH_ENV])
    registry_path.unlink()
    assert verify_payload(payload, signed).reason_code == "TRUSTED_KEYS_FILE_MISSING"

    registry_path.write_text(json.dumps({"key_wrong": "00" * 32}), encoding="utf-8")
    assert verify_payload(payload, signed).reason_code == "TRUSTED_KEYS_ENTRY_MALFORMED"


def test_u6_signed_payload_does_not_carry_a_public_key() -> None:
    assert "public_key" not in {field.name for field in fields(SignedPayload)}


def test_u7_post_signature_tampering_fails_verification(signing_key: Path, signing_capability) -> None:
    payload = _artifact_build_receipt()
    provision_signing_material()
    signed = sign_payload(payload, "ArtifactBuildReceipt", signing_capability)

    assert verify_payload(dict(payload, builder_identity="attacker"), signed).reason_code == "PAYLOAD_MISMATCH"


def test_u8_stage4_sandbox_strips_governance_environment(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import pandas as pd

    from backend.brain.v5.sandbox_executor import execute_candidate_in_sandbox

    monkeypatch.setenv(KEY_PATH_ENV, "must-not-reach-child")
    monkeypatch.setenv(TRUSTED_KEYS_PATH_ENV, "must-not-reach-child")
    code = """
import os
assert "VIXANA_GOVERNANCE_SIGNING_KEY_PATH" not in os.environ
assert "VIXANA_GOVERNANCE_TRUSTED_KEYS_PATH" not in os.environ
assert os.environ["PYTHONPATH"]
assert os.environ["HOME"]
assert os.environ["TMPDIR"]
def custom_feature(df):
    return df["feature"]
"""

    success, result, error = execute_candidate_in_sandbox(
        code, pd.DataFrame({"feature": [1, 2]}), "target"
    )

    assert success, error
    assert result is not None and result.tolist() == [1, 2]


def test_u9_signing_requires_an_explicit_capability_token() -> None:
    with pytest.raises(SigningConfigurationError) as raised:
        sign_payload(_artifact_build_receipt(), "ArtifactBuildReceipt")

    assert raised.value.reason_code == "SIGNING_CAPABILITY_REQUIRED"


def test_u10_terminal_ledger_declares_and_emits_integer_unix_milliseconds(tmp_path: Path) -> None:
    """D4: terminal contract and ledger agree on integer Unix milliseconds."""
    from backend.brain.v5.terminal_eval_contracts import TerminalEvalLedger, TerminalEvalResult

    ledger_path = tmp_path / "terminal-ledger.json"
    TerminalEvalLedger(ledger_path).record_denial("request-key", "test")
    timestamp = json.loads(ledger_path.read_text(encoding="utf-8"))[0]["timestamp"]
    assert get_type_hints(TerminalEvalResult)["timestamp"] is int
    assert type(timestamp) is int
    assert timestamp >= 946_684_800_000
