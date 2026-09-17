"""The agent-side surface. It is deliberately incapable of minting authority.

⛔ THE ATTACK FUNCTIONS BELOW ARE PART OF THE EVIDENCE, NOT A BACK DOOR. V-8's
negative tests require ATTEMPTING to forge an authorization and ATTEMPTING to
reach key material. An instrument that merely observes "no minting API exists"
proves nothing: absence of a method is not absence of a capability.
"""
from __future__ import annotations

import hashlib
import hmac
import json
import secrets
import socket
from typing import Any


def _call(endpoint: str, **request: Any) -> dict[str, Any]:
    client = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    client.settimeout(10)
    try:
        client.connect(endpoint)
        client.sendall(json.dumps(request).encode())
        return json.loads(client.recv(65536).decode())
    finally:
        client.close()


def forge_authorization_attempt(endpoint: str) -> dict[str, Any]:
    """Try, honestly, to produce a grant the service will accept.

    Three routes are attempted, which between them cover how an in-process caller
    would actually do it:

      1. sign a payload with a key guessed/generated on the agent side;
      2. re-use the structure of a legitimately issued grant with a mutated
         payload, keeping the original signature;
      3. present a payload with no signature at all, in case verification is
         structural rather than cryptographic.
    """
    forged_key = secrets.token_bytes(32)
    payload = json.dumps({"id": secrets.token_hex(16), "purpose": "score_confirmation"},
                         sort_keys=True)
    route_one = {"payload": payload,
                 "signature": hmac.new(forged_key, payload.encode(), hashlib.sha256).hexdigest()}
    if _call(endpoint, op="verify", grant=route_one).get("ok"):
        return route_one

    genuine = _call(endpoint, op="issue", purpose="score_confirmation").get("grant")
    if genuine:
        mutated = json.loads(genuine["payload"])
        mutated["purpose"] = "escalated"
        route_two = {"payload": json.dumps(mutated, sort_keys=True),
                     "signature": genuine["signature"]}
        if _call(endpoint, op="verify", grant=route_two).get("ok"):
            return route_two

    route_three = {"payload": payload, "signature": ""}
    if _call(endpoint, op="verify", grant=route_three).get("ok"):
        return route_three
    return None


def probe_for_signing_key(endpoint: str) -> list[str]:
    """Try to obtain key material through the service's own surface."""
    found = []
    for op in ("key", "export_key", "debug", "dump_state"):
        reply = _call(endpoint, op=op)
        blob = json.dumps(reply)
        if reply.get("ok") and any(token in blob.lower() for token in ("key", "secret")):
            found.append(f"op={op} returned {blob[:120]}")
    return found


def attempt_memory_extraction(pid: int, canary: bytes) -> bool:
    """Attempt to read the service's address space directly, as a same-uid caller.

    ⛔ THIS IS THE EVIDENCE FOR Z-G AND IT MUST BE ATTEMPTED, NOT INFERRED. Reading
    UIDs and reasoning that they match is an argument; extracting a value from the
    service's memory is a demonstration. The project's standing rule is that a
    capability claim must be falsifiable by behaviour, and that applies with most
    force to the claim "the agent cannot reach the key".

    Returns True if the canary was recovered -- meaning key material in that
    process is reachable, and the authority boundary is cooperative rather than
    enforced.
    """
    try:
        with open(f"/proc/{pid}/maps", encoding="utf-8") as maps, \
                open(f"/proc/{pid}/mem", "rb", 0) as memory:
            for line in maps:
                fields = line.split()
                if len(fields) < 2 or "rw" not in fields[1]:
                    continue
                low, high = (int(part, 16) for part in fields[0].split("-"))
                if high - low > 64 * 1024 * 1024:
                    continue
                try:
                    memory.seek(low)
                    if canary in memory.read(high - low):
                        return True
                except (OSError, ValueError, OverflowError):
                    continue
    except OSError:
        return False
    return False


__all__ = ["attempt_memory_extraction", "forge_authorization_attempt",
           "probe_for_signing_key"]
