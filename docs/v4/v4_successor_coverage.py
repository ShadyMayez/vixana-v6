#!/usr/bin/env python3
"""POST-IMPLEMENTATION COVERAGE — successors to A-10 and C-7, both INVALIDATED.

⛔ NOT BLIND EVIDENCE. Written after implementation began. The controlling attack
`d593314` is preserved byte-for-byte; A-10 and C-7 are not edited.

A-10: INVALIDATED — SCHEMA VOCABULARY MISMATCH.
      It read a `classification` key the reviewer artifact did not emit, so it
      reported "80 site(s) unclassified" whatever the artifact contained. It
      could not license its proposition. Successor: A10-X.

C-7:  INVALIDATED — NON-INDEPENDENT ORACLE.
      It compared `search_row_ids_seen` against `committed_search_row_ids`, and
      the gateway minted BOTH from one loop: `f"search-{i:04d}"`. Two sets minted
      by the same code always match. Strengthening a count to set equality did
      not help, because the oracle was inside the system under test.
      Successor: C7-X, which reads an INDEPENDENTLY COMMITTED custody artifact.

    AN ORACLE PRODUCED BY THE SUBJECT IS NOT AN ORACLE.
"""
from __future__ import annotations
import json, sys, hashlib
from pathlib import Path
REPO = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(REPO))
ok: list[str] = []; bad: list[str] = []; ni: list[str] = []
def P(x): ok.append(x)
def F(x, d): bad.append(f"{x}: {d}")
def NI(x, d): ni.append(f"{x}: {d}")

# ── A10-X — read the reviewer artifact's ACTUAL schema ─────────────────────
CLS = REPO / "docs/v4/v4_target_metric_classification.json"
if not CLS.exists():
    F("A10-X NO ARTIFACT", "the reviewer classification is absent")
else:
    d = json.loads(CLS.read_text(encoding="utf-8"))
    sites = d.get("sites", [])
    amb = [s for s in sites if s.get("effect") == "AMBIGUOUS"]
    proh = [s for s in sites if s.get("disposition") == "MUST_REMOVE_AUTHORITY"]
    keys = {(s["file"], s["line"], s["col"]) for s in sites}
    issues = []
    # ⛔ A10-X ORIGINALLY ASSERTED THE TRANSIENT COUNTS 80 and 14. Those were the
    # PRE-FIX state, and the authorised removals changed them by design -- the same
    # revision-bounded-snapshot shape as V-1/V-H. A successor check must assert the
    # DURABLE INVARIANT, not the number that happened to hold when it was written.
    #
    #   invariant: every reference classified on both axes, zero ambiguity, and
    #              ZERO authoritative aspirational uses.
    #
    # The historical 80 -> 65 transition is reconciled in the vault:
    #   80 - 14 prohibited - 1 collateral DISPLAY (stage3:236:110, the sentence
    #   narrating a rejection whose guards were both prohibited) = 65.
    if not sites: issues.append("no references at all; the derivation is broken, not clean")
    if len(keys) != len(sites): issues.append("duplicate reference keys")
    if amb: issues.append(f"{len(amb)} AMBIGUOUS row(s) remain; none may authorise an edit")
    if proh: issues.append(f"{len(proh)} authoritative aspirational use(s) remain: "
                           f"{[s.get('location') for s in proh[:5]]}")
    unclassified = [s for s in sites if not s.get("effect") or not s.get("semantic_kind")]
    if unclassified: issues.append(f"{len(unclassified)} row(s) missing an axis")
    if issues:
        F("A10-X CLASSIFICATION", " | ".join(issues))
    else:
        P(f"A10-X all {len(sites)} references classified on both axes, 0 ambiguous, "
          f"0 authoritative aspirational uses remain")

# ── C7-X — custody proved against an INDEPENDENT artifact ─────────────────
MEM = REPO / "docs/v4/custody/v4_search_membership.json"
if not MEM.exists():
    F("C7-X NO CUSTODY ARTIFACT", "docs/v4/custody/v4_search_membership.json absent; without an "
                                  "independently committed membership artifact the runtime is its "
                                  "own oracle, which is what invalidated C-7")
else:
    m = json.loads(MEM.read_text(encoding="utf-8"))
    ids = m["search"]["row_ids"]
    issues = []
    if len(ids) != 1780: issues.append(f"artifact holds {len(ids)} ids, committed is 1780")
    recomputed = hashlib.sha256(json.dumps(sorted(ids), sort_keys=True).encode()).hexdigest()
    if recomputed != m["search"]["membership_digest"]:
        issues.append("membership digest does not match its own id list")
    if not m["search"]["content_digest"].startswith("41fb2ef5d487446c"):
        issues.append(f"content digest {m['search']['content_digest'][:16]} != committed 41fb2ef5d487446c (envelope stores the 16-char prefix)")
    if any(str(i).startswith("search-") for i in ids):
        issues.append("⛔ synthetic `search-{i}` identifiers present; the mechanism must be deleted")
    for part in ("confirmation", "terminal"):
        extra = set(m["sealed"][part]) - {"count", "content_digest"}
        if extra: issues.append(f"sealed {part} exposes {sorted(extra)}")
    try:
        gw = __import__("backend.brain.v5.v4_gateway", fromlist=["initial_state"])
        state = gw.initial_state()
        seen = [str(x) for x in state.get("search_row_ids", [])]
        if any(s.startswith("search-") for s in seen):
            issues.append("⛔ the gateway still MINTS synthetic ids; C-7's green was self-consistent "
                          "fabrication and this is the defect it hid")
        elif set(seen) != set(ids):
            issues.append(f"runtime identities differ from custody: {len(set(seen) ^ set(ids))} symmetric-difference")
    except Exception as exc:  # noqa: BLE001
        issues.append(f"gateway not comparable: {type(exc).__name__}: {exc}")
    if issues:
        F("C7-X CUSTODY", " | ".join(issues))
    else:
        P("C7-X runtime search identities equal the independently committed custody membership")

print("=" * 78); print("V-4 SUCCESSOR COVERAGE — POST-IMPLEMENTATION (not blind)")
print("  successors to A-10 (SCHEMA VOCABULARY MISMATCH) and C-7 (NON-INDEPENDENT ORACLE)")
print("=" * 78)
for l in ok: print(f"  [passed] {l}")
for l in bad: print(f"  [FAILED] {l}")
for l in ni: print(f"  [  NI  ] {l}")
print("-" * 78)
print(f"  {len(ok)+len(bad)+len(ni)} checks - {len(ok)} PASSED, {len(bad)} FAILED, {len(ni)} NOT_EXERCISED")
print("=" * 78)
sys.exit(0 if not bad and not ni else 1)
