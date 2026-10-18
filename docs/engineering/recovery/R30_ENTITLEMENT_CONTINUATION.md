# R30 entitlement wire intake and authority-confusion refusals

This continuation owns a complete inert JSON intake/serialization boundary for
`SubscriptionEntitlementV1`. `parse_bytes` accepts exact bytes, limits the input
to 65,536 bytes before decoding, requires UTF-8, and uses the existing strict
JSON decoder for duplicate-field, malformed, nonfinite and nesting refusals.
The exact entitlement schema then rejects missing/unknown fields and execution
record substitutions. `to_bytes` emits the existing canonical JSON format and
refuses output exceeding the same limit. Output serialization computes the bytes
before measuring them; it is not a streaming allocator or a bound on arbitrary
caller-created Python objects. These methods do not perform file or network IO.

Historical unsigned bytes, feature ordering (including duplicate feature names),
tiers, timestamp bounds and opaque signature lengths remain unchanged. Direct
Python input now requires exact list/tuple and string field types, matching the
inert types the JSON decoder produces. This refuses subclass callbacks before
freezing feature lists or serializing data. Unknown feature names remain product
metadata; they neither enable capabilities nor grant scientific authority.

The negative scientific-grant guard now also rejects known execution-plan and
completion-proof schemas. Its historical early return for objects advertising an
entitlement schema was removed: a dictionary subclass cannot hide a conflicting
`plan_digest` behind that attribute. Passing either negative guard still does
not validate an arbitrary value or authenticate anything. Callers needing an
entitlement structure use the exact parser. The guards are Python convenience
checks, not a sandbox for arbitrary objects with executable properties.

## Provenance and approval scope

Both originals were re-read directly, without importing them, from
`/home/shady/.codex/VIXANA_V6_LOCAL_PRODUCT_FOUNDATION_SCIENCE_HANDOFF_20261016.zip`.
The source hashes match the recovery catalog:

| Original ID | Archive member | SHA-256 |
|---|---|---|
| REC-0488 | `src/vixana_commercial/licensing.py` | `d7d5bff6473a35904e1114038925608a38e569dd8b21224bee36dcb86d167059` |
| REC-1007 | `tests/test_licensing.py` | `162b7565c677caa67845325c2a061ff2d9c3547e980954204e137350694717be` |

The archive contains source, tests, deployment candidates and test/preservation
receipts, but no independent approval document. The prior G2 recovery report's
bounded architecture acceptance is not an acceptance of this later operational
licensing implementation. The current owner's Workstream E explicitly authorizes
pure validation, serialization and negative type-confusion recovery. This change
uses that approval; it makes no inferred claim of production licensing approval.

REC-1007's original fixtures generate private signing keys and instantiate real
historical authority objects. None is imported or executed. Its two confusion
assertions are extended using only current inert grant and completion-proof
records with obvious opaque placeholder signatures. The tests do not mint or
consume grants. Cryptographic verification, active/grace status, expired/future
verification decisions and real authority rejection remain unqualified.
**REC-0488 and REC-1007 remain partially recovered and unresolved.** No supplemental
catalog identity or verified supersession is introduced by this work.

## Validation and review

`tests/v6/test_r30_entitlement_contracts.py` contains 17 tests (nine added here),
with 75 subtests. Normal and optimized Python 3.14 both pass, with only pytest's
expected optimized-assertion warning in the latter. New cases cover exact byte
limits, multi-byte UTF-8, malformed/truncated/deep JSON, duplicate fields,
nonfinite numbers, timestamp coercion, subclass refusal, grant/proof/schema
substitution, hybrid records and unchanged canonical ordering. A fresh process
checks that only the two owned inert commercial modules load, with no V6 or
cryptographic dependency; optimized mode propagates to that child.

Review against the owner's inert Workstream E scope: source and tests match the
plan; the boundary remains in the commercial contract package; failures raise
`Refused`, accepted wire identity is preserved, and operational authority stays
absent. No newly found issue prevents this bounded integration. Production
licensing remains unqualified. These tests establish neither genuine signature
trust nor protected host custody, and Python 3.14 results do not establish
Python 3.12/Ubuntu runtime compatibility.
