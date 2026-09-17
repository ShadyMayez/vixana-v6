#!/usr/bin/env python3
"""Independent adversarial boundary audit of the WP0 canonicalizer.

Deliberately NOT part of the contract pack and NOT authored by the pack's
implementer. Expectations are derived from RFC 8785 / ECMAScript semantics,
not from the behaviour of the implementation under test:

  RFC 8785 requires JSON numbers to be IEEE-754 doubles. An integer is
  exactly representable iff |n| <= 2**53 - 1. Anything outside that range
  cannot be signed without silently aliasing onto another value, so it must
  be rejected rather than coerced.

This file attacks the DOMAIN BOUNDARY, which the pack's own T01-T09 do not:
straddling values from both directions, the boundary itself, negative
overflow, integers arriving nested inside the three unconstrained schema
objects rather than at top level, and a mutation sweep over nesting depth
and key ordering to confirm rejection cannot be bypassed.

Exit 0 = all expectations met.
"""
from __future__ import annotations

import itertools
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent / "v6_governance_wp0"))
import rfc8785  # noqa: E402

# Derived from the RFC, not from the implementation.
SAFE_MAX = 2**53 - 1  # 9007199254740991

failures: list[str] = []
checks = 0


def canon(obj):
    """Return canonical bytes, or the exception raised."""
    try:
        return rfc8785.dumps(obj)
    except Exception as exc:  # noqa: BLE001 - classification is the point
        return exc


def expect_accept(obj, label):
    global checks
    checks += 1
    r = canon(obj)
    if isinstance(r, Exception):
        failures.append(f"{label}: legitimate value REJECTED ({type(r).__name__})")
        return None
    return r


def expect_reject(obj, label):
    global checks
    checks += 1
    r = canon(obj)
    if not isinstance(r, Exception):
        failures.append(f"{label}: unsafe value ACCEPTED -> {r!r}")
        return None
    return r


# --- B1: the boundary itself, from both directions -------------------------
for n in (0, 1, -1, SAFE_MAX - 1, SAFE_MAX, -(SAFE_MAX - 1), -SAFE_MAX):
    b = expect_accept({"v": n}, f"B1 accept {n}")
    # An accepted integer must round-trip its exact digits, not an alias.
    if b is not None and str(n).encode() not in b:
        failures.append(f"B1 {n}: canonical bytes {b!r} do not contain exact digits")

for n in (SAFE_MAX + 1, SAFE_MAX + 2, -(SAFE_MAX + 1), -(SAFE_MAX + 2),
          2**53, -(2**53), 2**63, 2**64 + 1, -(2**64 + 1), 10**30, -(10**30)):
    expect_reject({"v": n}, f"B1 reject {n}")

# --- B2: no two distinct unsafe integers may share canonical bytes ---------
# (the original D1 collision: ...993 and ...992 both canonicalized to ...992)
seen: dict[bytes, int] = {}
for n in (SAFE_MAX + 1, SAFE_MAX + 2, SAFE_MAX + 3, 2**53 + 1, 2**53 + 2,
          2**60 + 1, 2**60 + 3):
    checks += 1
    r = canon({"v": n})
    if isinstance(r, Exception):
        continue
    if r in seen:
        failures.append(f"B2 COLLISION: {n} and {seen[r]} both canonicalize to {r!r}")
    seen[r] = n

# --- B3: unsafe integers nested inside the unconstrained schema objects ----
UNCONSTRAINED = ("hyperparameters", "feature_plan", "search_fold_protocol")
BAD = SAFE_MAX + 1

for field in UNCONSTRAINED:
    expect_reject({field: {"random_state": BAD}}, f"B3 {field} depth1")
    expect_reject({field: {"a": {"b": {"seed": BAD}}}}, f"B3 {field} depth3")
    expect_reject({field: {"a": {"b": {"c": {"d": {"n": BAD}}}}}}, f"B3 {field} depth5")
    expect_reject({field: [1, 2, BAD]}, f"B3 {field} in array")
    expect_reject({field: [[[BAD]]]}, f"B3 {field} nested array")
    expect_reject({field: {"grid": [{"n_estimators": BAD}]}}, f"B3 {field} array-of-obj")

# --- B4: mutation sweep - key ordering must not bypass rejection -----------
keys = ["alpha", "beta", "gamma", "zzz", "Aaa"]
for perm in itertools.permutations(keys, 3):
    payload = {k: 1 for k in perm}
    payload[perm[-1]] = BAD
    expect_reject(payload, f"B4 order {perm}")

# --- B5: sibling-safe values must not mask an unsafe one ------------------
expect_reject({"ok": 1780, "bad": BAD, "also_ok": 445}, "B5 mixed siblings")
expect_reject({"z": BAD, "a": 1}, "B5 unsafe under last sort key")
expect_reject({"a": 1, "z": BAD}, "B5 unsafe under first sort key")

# --- B6: floats are IEEE-754 doubles already and must NOT be rejected -----
# (guards against an over-eager fix that breaks legitimate metric values)
for f in (0.0, -0.0, 1.0, 0.5, 1e-6, 1e20, 1.2345678901234568e20, 0.8087):
    expect_accept({"m": f}, f"B6 float {f}")

# --- B7: non-finite must still be rejected --------------------------------
for f in (float("nan"), float("inf"), float("-inf")):
    expect_reject({"m": f}, f"B7 non-finite {f}")

print(f"independent boundary audit: {checks} checks, {len(failures)} failures")
for f in failures:
    print(f"  [FAIL] {f}")
sys.exit(1 if failures else 0)
