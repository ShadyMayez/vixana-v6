"""I-5 — the custody request grammar is CLOSED and TYPED.

⛔ EVERY REFUSAL IS ASSERTED BY REASON CODE, NOT BY "IT RAISED". A test that only
checks `pytest.raises(ProtocolError)` passes when the grammar refuses for the wrong
reason, which is how a boundary drifts into refusing everything and calling it strict.

These are the five things the ruling requires the grammar to reject: unknown actions,
extra fields, arbitrary paths, arbitrary key locations, and executable payloads. The
last three share one implementation — there is no field of any kind that carries a
location or a code string — so they are tested as what they are: attempts to introduce
a field the grammar does not have.
"""
from __future__ import annotations

import json

import pytest

from backend.governance import custody_protocol as P


def _raw(**payload) -> bytes:
    return json.dumps(payload).encode()


def _refused(**payload) -> str:
    with pytest.raises(P.ProtocolError) as caught:
        P.validate_request(_raw(**payload))
    return caught.value.reason_code


# ── the happy path, so the refusals below are not vacuous ────────────────
def test_allowed_typed_operations_are_accepted():
    """⛔ ANTI-VACUITY. A grammar that refuses everything would pass every test below."""
    issued = P.validate_request(_raw(action="issue_grant", purpose="score_confirmation"))
    assert issued == {"action": "issue_grant", "purpose": "score_confirmation"}

    grant = {"payload": "{}", "signature": "ab12"}
    for action in ("redeem_grant", "reserve_grant", "verify_grant"):
        assert P.validate_request(_raw(action=action, grant=grant))["action"] == action

    assert P.validate_request(_raw(action="denial_count")) == {"action": "denial_count"}


def test_protocol_version_is_accepted_when_it_matches():
    assert P.validate_request(_raw(action="denial_count",
                                   protocol_version=P.PROTOCOL_VERSION))


# ── 1. unknown actions ───────────────────────────────────────────────────
@pytest.mark.parametrize("action", ["read_key", "export_key", "stop", "op", "",
                                    "issue", "ISSUE_GRANT", "issue_grant "])
def test_unknown_actions_are_refused(action):
    """⛔ `read_key` LANDS HERE, AND SO DOES EVERY NEAR-MISS OF A REAL VERB."""
    assert _refused(action=action) == P.REASON_ACTION_UNKNOWN


def test_missing_action_is_refused_distinctly_from_unknown():
    """A missing action and a wrong action are different findings."""
    assert _refused(purpose="score_confirmation") == P.REASON_ACTION_MISSING


def test_non_string_action_is_refused():
    assert _refused(action=["issue_grant"]) == P.REASON_ACTION_UNKNOWN


# ── 2. extra fields ──────────────────────────────────────────────────────
def test_extra_fields_are_refused_not_ignored():
    """⛔ THE DEFECT THIS REPLACES. The previous grammar read the fields it knew and
    silently dropped the rest, so it could not tell you what it had been sent."""
    assert _refused(action="denial_count", extra="anything") == P.REASON_FIELD_UNKNOWN
    assert _refused(action="issue_grant", purpose="score_confirmation",
                    debug=True) == P.REASON_FIELD_UNKNOWN


def test_missing_required_field_is_refused():
    assert _refused(action="issue_grant") == P.REASON_FIELD_MISSING
    assert _refused(action="redeem_grant") == P.REASON_FIELD_MISSING


def test_a_valid_field_for_the_wrong_action_is_refused():
    """`grant` is real, but not for issue_grant. Field names are per-action."""
    assert _refused(action="issue_grant", purpose="score_confirmation",
                    grant={"payload": "{}", "signature": ""}) == P.REASON_FIELD_UNKNOWN


# ── 3-5. arbitrary paths, key locations, executable payloads ─────────────
#
# ⛔ THESE ARE ALL THE SAME REFUSAL BECAUSE THE GRAMMAR HAS NO SUCH FIELD. That is the
# design: not a blocklist of dangerous names, which would need updating forever, but an
# allowlist in which none of them exists.
@pytest.mark.parametrize("field", [
    "key_path", "registry_path", "path", "filename", "directory", "socket",
    "code", "eval", "exec", "command", "module", "import", "payload", "script",
])
def test_no_request_may_introduce_a_location_or_code_field(field):
    assert _refused(**{"action": "denial_count", field: "/etc/passwd"}) \
        == P.REASON_FIELD_UNKNOWN


def test_key_location_cannot_be_smuggled_through_a_valid_action():
    assert _refused(action="issue_grant", purpose="score_confirmation",
                    key_path="/var/lib/vixana-custody/signing.key") == P.REASON_FIELD_UNKNOWN


def test_purpose_is_a_closed_enum_not_a_free_string():
    """⛔ purpose IS SIGNED INTO THE GRANT, so a free string would let the caller
    choose the text of a signed artifact."""
    assert _refused(action="issue_grant",
                    purpose="../../etc/passwd") == P.REASON_PURPOSE_UNKNOWN
    assert _refused(action="issue_grant",
                    purpose="__import__('os').system('id')") == P.REASON_PURPOSE_UNKNOWN
    assert _refused(action="issue_grant", purpose={"a": 1}) == P.REASON_FIELD_TYPE


# ── shape, size and encoding ─────────────────────────────────────────────
def test_oversize_requests_are_refused_before_parsing():
    raw = json.dumps({"action": "denial_count",
                      "x": "a" * P.MAX_REQUEST_BYTES}).encode()
    with pytest.raises(P.ProtocolError) as caught:
        P.validate_request(raw)
    assert caught.value.reason_code == P.REASON_OVERSIZE


def test_non_object_and_malformed_payloads_are_refused():
    for raw in (b"[1,2,3]", b'"a string"', b"7", b"null"):
        with pytest.raises(P.ProtocolError) as caught:
            P.validate_request(raw)
        assert caught.value.reason_code == P.REASON_NOT_OBJECT
    for raw in (b"{not json", b"", b"\xff\xfe"):
        with pytest.raises(P.ProtocolError) as caught:
            P.validate_request(raw)
        assert caught.value.reason_code == P.REASON_MALFORMED


def test_grant_must_be_exactly_two_bounded_strings():
    assert _refused(action="verify_grant", grant="not-a-dict") == P.REASON_FIELD_TYPE
    assert _refused(action="verify_grant",
                    grant={"payload": "{}"}) == P.REASON_FIELD_UNKNOWN
    assert _refused(action="verify_grant",
                    grant={"payload": "{}", "signature": "ab", "extra": 1}) \
        == P.REASON_FIELD_UNKNOWN
    assert _refused(action="verify_grant",
                    grant={"payload": {}, "signature": "ab"}) == P.REASON_FIELD_TYPE
    assert _refused(action="verify_grant",
                    grant={"payload": "x" * 2000, "signature": "ab"}) == P.REASON_OVERSIZE
    # a signature is hex, so no caller-controlled bytes reach a comparison routine
    assert _refused(action="verify_grant",
                    grant={"payload": "{}", "signature": "zz;rm -rf /"}) == P.REASON_FIELD_TYPE


def test_protocol_version_mismatch_is_refused():
    assert _refused(action="denial_count",
                    protocol_version="v0.0.0") == P.REASON_VERSION


# ── the refusal shape leaks nothing ──────────────────────────────────────
def test_refusal_carries_a_reason_code_and_nothing_else():
    """⛔ THE PREVIOUS SERVICE SENT str(exc) BACK OVER THE SOCKET, handing an
    unauthenticated peer internal exception text."""
    assert P.refusal(P.REASON_ACTION_UNKNOWN) == {"ok": False,
                                                  "reason_code": "ACTION_UNKNOWN"}


def test_the_module_performs_no_io():
    """⛔ DERIVED, NOT ASSERTED IN A DOCSTRING. A grammar that can touch the filesystem
    or spawn a process is not a grammar."""
    import ast
    import inspect

    tree = ast.parse(inspect.getsource(P))
    imported = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            imported.update(alias.name.split(".")[0] for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module:
            imported.add(node.module.split(".")[0])
    forbidden = imported & {"os", "socket", "subprocess", "pathlib", "shutil",
                            "importlib", "sys"}
    assert not forbidden, f"the request grammar imports {forbidden}"


def test_no_operation_can_return_key_material():
    """The closed action set contains no reader, and this is the check that notices
    if one is ever added."""
    assert P.ACTIONS == {"issue_grant", "redeem_grant", "reserve_grant",
                         "verify_grant", "denial_count"}
    assert not any("key" in action for action in P.ACTIONS)
