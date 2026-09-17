"""The custody service's request grammar. CLOSED, TYPED, and PURE.

⛔ THIS MODULE LIVES UNDER backend.governance, NOT backend.brain, AND THAT PLACEMENT IS
LOAD-BEARING. It was originally written under backend.brain.v8 and that placement was a
real incident: `backend/brain/__init__.py` eagerly imports the ENTIRE agent brain
package the moment ANY backend.brain.* submodule is imported — tools, adapters,
planners, litellm, and transitively `opik`. Under systemd's vixana-custody service
(HOME=/home/vixana-custody, a home directory that does not exist because the identity
is --no-create-home), opik's pydantic-settings config loader called
`Path("~/.opik.config").expanduser().is_file()` without catching the resulting
PermissionError, and the service CRASHED ON IMPORT before it ever bound a socket or
touched key material. backend.governance's own __init__.py imports only canonical,
identity and signer — no agent tooling, no network client libraries. A process whose
only job is to broker grants and mint signatures must not share an import graph with
the agent's entire toolset; every extra dependency is attack surface and, in this case,
an outright crash.

⛔ THIS MODULE PERFORMS NO I/O. No sockets, no filesystem, no subprocess, no imports of
caller data, no clock, no randomness. It turns bytes into either a validated request or
a refusal with a stable reason code. Keeping it pure is what makes the grammar testable
without a running service, and what makes "narrow" a property you can check rather than
a word in a docstring.

## What the previous grammar admitted

`custody_service.py`'s original embedded script dispatched on `request.get("op")` and
read fields with `.get()`. Derived from those bytes, not from its description of itself:

    1. EXTRA FIELDS WERE SILENTLY IGNORED. A request could carry any keys at all; the
       service read the three it knew and dropped the rest without comment. A grammar
       that ignores what it does not understand cannot tell you what it was sent.
    2. `purpose` WAS UNVALIDATED AND WENT STRAIGHT INTO THE SIGNED PAYLOAD. Any JSON
       value — an object, a list, a megabyte of text — was signed by the service and
       returned as a grant.
    3. ERRORS ECHOED `str(exc)` BACK TO THE CALLER, handing an unauthenticated peer
       internal exception text.

None of those is a key disclosure. All three are the same shape: the boundary accepted
more than it could describe.

## The rule this encodes

⛔ A REQUEST IS REFUSED UNLESS IT IS EXACTLY WHAT THE GRAMMAR EXPECTS. Not "sanitised",
not "coerced", not "best-effort parsed" — refused. Unknown action, unknown field,
missing field, wrong type, oversize, malformed encoding: every one is a refusal with a
reason code, and the reason code is the ONLY thing the caller learns.

⛔ NO REQUEST NAMES A FILESYSTEM LOCATION. There is no field for a key location, a
registry location, a socket, a directory or a filename, and there is no field carrying
code, an expression, a module name or a command. The service operates on material it
holds; a caller that could name a location would not need to steal anything.
"""
from __future__ import annotations

import json
from typing import Any

PROTOCOL_VERSION = "v8c.custody.1.0.0"

# ⛔ THE CLOSED ACTION SET. Adding a member is a deliberate edit to this line, which is
# what makes the set reviewable. `read_key` is deliberately absent and always will be.
ACTION_ISSUE_GRANT = "issue_grant"
ACTION_REDEEM_GRANT = "redeem_grant"
ACTION_RESERVE_GRANT = "reserve_grant"
ACTION_VERIFY_GRANT = "verify_grant"
ACTION_DENIAL_COUNT = "denial_count"

ACTIONS = frozenset({ACTION_ISSUE_GRANT, ACTION_REDEEM_GRANT, ACTION_RESERVE_GRANT,
                     ACTION_VERIFY_GRANT, ACTION_DENIAL_COUNT})

# Per-action required field names. A field not named here is not accepted for that
# action — there is no "additional properties" case.
_FIELDS: dict[str, frozenset[str]] = {
    ACTION_ISSUE_GRANT: frozenset({"purpose"}),
    ACTION_REDEEM_GRANT: frozenset({"grant"}),
    ACTION_RESERVE_GRANT: frozenset({"grant"}),
    ACTION_VERIFY_GRANT: frozenset({"grant"}),
    ACTION_DENIAL_COUNT: frozenset(),
}

# ⛔ A CLOSED ENUM, NOT A FREE STRING. `purpose` is signed into the grant, so a free
# string would let a caller choose the text of a signed artifact.
#
# ⛔ DERIVED, NOT INVENTED — the hard way. The first version of this set held five
# values (confirmation_receipt, partition_reservation, study_authorization,
# finalist_binding, terminal_binding) that were pattern-matched against
# `backend.governance.custody`'s SCHEMA NAMES for a completely different signing
# system — the persistent Ed25519 signer, not this ephemeral AF_UNIX grant broker.
# FOUR OF THE FIVE HAD ZERO REAL CALL SITES ANYWHERE IN THIS REPOSITORY. It went
# undetected for hours because the frozen V-8 attack (`docs/v8/v8_isolation_attack.py`,
# byte-frozen at `b7a9d12`) uses the one real value, "score_confirmation", and I re-ran
# that attack after the enum landed and only checked that its PASS COUNT looked
# plausible (5/8) rather than reading which three checks failed — the count matched no
# recorded baseline, it just looked like a number the enforcement-limit finding (Z-G)
# would produce. The attack had silently dropped from 7/8 to 5/8: Z-D (replay
# rejection) and Z-E (crash-recovery idempotency) both failed with PURPOSE_UNKNOWN.
#
# The only value with an actual caller is "score_confirmation"
# (backend/brain/v8/agent_client.py, docs/v8/v8_isolation_attack.py). Extending this
# set requires a real call site, not a plausible-sounding string.
PURPOSES = frozenset({"score_confirmation"})

MAX_REQUEST_BYTES = 4096
_MAX_GRANT_PAYLOAD = 1024
_MAX_SIGNATURE = 128

REASON_OK = "OK"
REASON_OVERSIZE = "REQUEST_OVERSIZE"
REASON_MALFORMED = "REQUEST_MALFORMED"
REASON_NOT_OBJECT = "REQUEST_NOT_OBJECT"
REASON_ACTION_MISSING = "ACTION_MISSING"
REASON_ACTION_UNKNOWN = "ACTION_UNKNOWN"
REASON_FIELD_UNKNOWN = "FIELD_UNKNOWN"
REASON_FIELD_MISSING = "FIELD_MISSING"
REASON_FIELD_TYPE = "FIELD_TYPE_INVALID"
REASON_PURPOSE_UNKNOWN = "PURPOSE_UNKNOWN"
REASON_VERSION = "PROTOCOL_VERSION_MISMATCH"


class ProtocolError(ValueError):
    """A request was refused. Carries a stable reason code and nothing else.

    ⛔ THE REASON CODE IS THE ONLY THING THE CALLER LEARNS. The previous service sent
    `str(exc)` back over the socket, handing an unauthenticated peer internal exception
    text. Refusals are now indistinguishable from one another except by the code.
    """

    def __init__(self, reason_code: str) -> None:
        super().__init__(reason_code)
        self.reason_code = reason_code


def _validate_grant(value: Any) -> dict[str, str]:
    """A grant is exactly two bounded strings. It is never re-parsed here."""
    if not isinstance(value, dict):
        raise ProtocolError(REASON_FIELD_TYPE)
    if set(value) != {"payload", "signature"}:
        raise ProtocolError(REASON_FIELD_UNKNOWN)
    payload, signature = value["payload"], value["signature"]
    if not isinstance(payload, str) or not isinstance(signature, str):
        raise ProtocolError(REASON_FIELD_TYPE)
    if len(payload) > _MAX_GRANT_PAYLOAD or len(signature) > _MAX_SIGNATURE:
        raise ProtocolError(REASON_OVERSIZE)
    # ⛔ THE SIGNATURE IS HEX AND NOTHING ELSE. Constrained here so that no
    # caller-controlled bytes reach a comparison routine downstream.
    if signature and any(character not in "0123456789abcdef" for character in signature):
        raise ProtocolError(REASON_FIELD_TYPE)
    return {"payload": payload, "signature": signature}


def validate_request(raw: bytes | str) -> dict[str, Any]:
    """Bytes in, a validated request out, or ProtocolError. ⛔ NEVER A COERCED VALUE.

    Size is checked BEFORE parsing: a grammar that parses first has already spent the
    work an oversize request was sent to cause.
    """
    if isinstance(raw, str):
        raw = raw.encode("utf-8", errors="strict")
    if not isinstance(raw, (bytes, bytearray)):
        raise ProtocolError(REASON_MALFORMED)
    if len(raw) > MAX_REQUEST_BYTES:
        raise ProtocolError(REASON_OVERSIZE)
    try:
        parsed = json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise ProtocolError(REASON_MALFORMED) from exc
    if not isinstance(parsed, dict):
        raise ProtocolError(REASON_NOT_OBJECT)

    version = parsed.get("protocol_version")
    if version is not None and version != PROTOCOL_VERSION:
        raise ProtocolError(REASON_VERSION)

    action = parsed.get("action")
    if action is None:
        raise ProtocolError(REASON_ACTION_MISSING)
    if not isinstance(action, str) or action not in ACTIONS:
        # ⛔ AN UNKNOWN ACTION IS REFUSED, NOT LOGGED-AND-IGNORED. `read_key` and every
        # other invention lands here.
        raise ProtocolError(REASON_ACTION_UNKNOWN)

    expected = _FIELDS[action]
    supplied = set(parsed) - {"action", "protocol_version"}
    unknown = supplied - expected
    if unknown:
        # ⛔ THE EXTRA-FIELD CASE. The previous grammar silently dropped these.
        raise ProtocolError(REASON_FIELD_UNKNOWN)
    if expected - supplied:
        raise ProtocolError(REASON_FIELD_MISSING)

    request: dict[str, Any] = {"action": action}
    if action == ACTION_ISSUE_GRANT:
        purpose = parsed["purpose"]
        if not isinstance(purpose, str):
            raise ProtocolError(REASON_FIELD_TYPE)
        if purpose not in PURPOSES:
            raise ProtocolError(REASON_PURPOSE_UNKNOWN)
        request["purpose"] = purpose
    elif action in (ACTION_REDEEM_GRANT, ACTION_RESERVE_GRANT, ACTION_VERIFY_GRANT):
        request["grant"] = _validate_grant(parsed["grant"])
    return request


def refusal(reason_code: str) -> dict[str, Any]:
    """The only shape a refusal ever takes on the wire."""
    return {"ok": False, "reason_code": reason_code}
