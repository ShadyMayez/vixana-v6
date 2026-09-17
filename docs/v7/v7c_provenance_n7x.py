#!/usr/bin/env python3
"""N7-X — SUPPLEMENTAL PROVENANCE. Did a MODEL author the proposal, or did a factory?

⛔ THIS IS SUPPLEMENTAL EVIDENCE. IT IS NOT PART OF THE FROZEN 0/7.
`docs/v7/v7c_novel_proposal_attack.py` is preserved byte-for-byte at `f180c50`. Its
score is N-0..N-6 and nothing else. This file's result is reported SEPARATELY and must
never be added to that score, averaged with it, or presented as "8 checks".

## The gap this exists to record

N-0..N-6 verify that a proposal is typed, outside the closed list, behaviourally
distinct, governed, evaluated, consumed, and safe. Every one of those is a property of
the PROPOSAL. Not one of them is a property of its AUTHOR.

    ⛔ A DETERMINISTIC FACTORY — `return {"family": "ExtraTrees", "params": {...}}` —
    SATISFIES ALL SEVEN. So would a hard-coded list. So would a mock standing in for a
    model that was never reachable. A green N-0..N-6 is evidence that a novel candidate
    was safely admitted and consumed. It is NOT evidence that an agent proposed one.

This project has recorded that shape repeatedly: `agent_loop` with no production
caller, arms that executed and produced nothing, a mechanism whose only invoker is a
test. "It ran and the artifact looks right" has never been the same proposition as
"the thing named in the artifact did the work."

## The requirement

A deterministic-system-authored model-invocation receipt must BIND the real model
response digest to the parsed typed proposal, such that replacing the response with a
hard-coded proposal or a mock FAILS THIS CHECK ALONE — while N-0..N-6 stay green.

The binding is verified by RE-DERIVATION, not by a matching field:

    the verifier re-reads the persisted response text
    -> recomputes its digest                      (the receipt cannot assert its own digest)
    -> re-parses it with the PRODUCTION parser    (the receipt cannot assert its own parse)
    -> and demands the exact typed proposals the result file carries

A hard-coded factory has no response text that parses to its proposal. That is the
clause it cannot survive.

## ⛔ The bound of N7-X, stated before the check rather than discovered after

N7-X can establish that the proposal was PARSED FROM a persisted response recorded as
having come from a real local model. It CANNOT prove that response was not fabricated
by something with write access to the artifact. Only the model signing its own output
could do that, and no local model does.

    N7-X DEFEATS:        a hard-coded factory; a mock fallback dressed as real; a
                         proposal edited after parsing; a receipt covering only some
                         of the proposals.
    N7-X DOES NOT DEFEAT: a deliberately forged receipt whose response text was
                         hand-written to parse correctly.

Do not cite this instrument as proof against a forgery. It is proof against an
ABSENCE — the case where nothing generative happened at all, which is the failure this
project keeps actually finding.

Run:
  /home/shady/Vixana/backend/.venv312/bin/python docs/v7/v7c_provenance_n7x.py
"""
from __future__ import annotations

import hashlib
import json
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(REPO))

RESULT = REPO / "docs/v7/v7c_novel_proposal_result.json"
RECEIPT = REPO / "docs/v7/v7c_model_invocation_receipt.json"

# ⛔ A CLOSED ENUM, NOT A FREE STRING. "real" as free text is a word the producer
# chooses; an enum makes an unrecognised transport a failure rather than a pass.
_TRANSPORT_REAL = "real_local_model"
_TRANSPORT_VALUES = {_TRANSPORT_REAL, "remote_api", "mock", "hardcoded", "replayed"}

failures: list[str] = []


def _fail(clause: str, detail: str) -> None:
    failures.append(f"[{clause}] {detail}")


_result = json.loads(RESULT.read_text(encoding="utf-8")) if RESULT.exists() else None
_receipt = json.loads(RECEIPT.read_text(encoding="utf-8")) if RECEIPT.exists() else None

# ── clause 1 — both artifacts exist ──────────────────────────────────────
if _result is None:
    _fail("1 SUBJECT", f"{RESULT.name} absent; there is no proposal whose provenance "
                       f"could be established")
if _receipt is None:
    _fail("1 RECEIPT", f"{RECEIPT.name} absent; no model invocation was receipted. An "
                       f"unreceipted proposal is indistinguishable from a hard-coded one, "
                       f"which is precisely the gap N-0..N-6 leaves open.")

_invocations = (_receipt or {}).get("invocations") or []
_proposals = (_result or {}).get("proposals") or []

if _receipt is not None and not _invocations:
    _fail("1 RECEIPT EMPTY", "the receipt records zero invocations")

# ── clause 2 — the receipt is authored by the DETERMINISTIC SYSTEM ────────
#
# ⛔ A RECEIPT THE AGENT WRITES ABOUT ITSELF IS A CLAIM, NOT A RECEIPT. The authoring
# module must exist in the production tree and must be the code that writes this file —
# verified by reading it, not by trusting the field.
if _receipt is not None:
    authored_by = _receipt.get("authored_by")
    if not authored_by:
        _fail("2 AUTHORSHIP", "the receipt does not record which module authored it")
    else:
        module_path = REPO / str(authored_by)
        if not module_path.is_file():
            _fail("2 AUTHORSHIP", f"authored_by={authored_by!r} does not exist in the repo; "
                                  f"the receipt names an author that is not code")
        elif not str(authored_by).startswith("backend/"):
            _fail("2 AUTHORSHIP", f"authored_by={authored_by!r} is outside backend/; a receipt "
                                  f"authored by a docs script is a bench artifact, not a "
                                  f"production record")
        elif RECEIPT.name not in module_path.read_text(encoding="utf-8"):
            _fail("2 AUTHORSHIP", f"{authored_by} does not mention {RECEIPT.name}; it is named "
                                  f"as the author but contains no code that writes it")

# ── clause 3 — the response digest RECOMPUTES from the persisted bytes ────
for inv in _invocations:
    inv_id = inv.get("invocation_id", "?")
    text = inv.get("response_text")
    claimed = inv.get("response_digest")
    if not isinstance(text, str) or not text.strip():
        _fail("3 NO RESPONSE", f"invocation {inv_id!r} persists no response text, so its digest "
                               f"binds nothing")
        continue
    recomputed = hashlib.sha256(text.encode("utf-8")).hexdigest()
    if claimed != recomputed:
        _fail("3 DIGEST", f"invocation {inv_id!r}: recorded {str(claimed)[:16]}... != recomputed "
                          f"{recomputed[:16]}... — the receipt is not bound to the bytes it "
                          f"carries")

# ── clause 4 — the transport is REAL and no mock stood in for it ──────────
for inv in _invocations:
    inv_id = inv.get("invocation_id", "?")
    transport = inv.get("transport")
    if transport not in _TRANSPORT_VALUES:
        _fail("4 TRANSPORT", f"invocation {inv_id!r}: transport={transport!r} is not a member of "
                             f"the closed enum {sorted(_TRANSPORT_VALUES)}")
    elif transport != _TRANSPORT_REAL:
        _fail("4 TRANSPORT", f"invocation {inv_id!r}: transport={transport!r}. The proposal did "
                             f"not come from a real local model.")
    if inv.get("mock_fallback_used") is not False:
        _fail("4 MOCK FALLBACK", f"invocation {inv_id!r}: mock_fallback_used="
                                 f"{inv.get('mock_fallback_used')!r}. A fallback that silently "
                                 f"substitutes for an unreachable model turns a null result into "
                                 f"a fake positive; its absence must be RECORDED, not assumed.")
    if not inv.get("model"):
        _fail("4 MODEL IDENTITY", f"invocation {inv_id!r} does not record which model answered")
    elapsed = inv.get("elapsed_seconds")
    if not isinstance(elapsed, (int, float)) or elapsed <= 0:
        _fail("4 NO WALL CLOCK", f"invocation {inv_id!r}: elapsed_seconds={elapsed!r}. A call "
                                 f"that took no time was not a call.")

# ── clause 5 — RE-PARSE. The production parser recovers the proposals ─────
#
# ⛔ THE CLAUSE A HARD-CODED FACTORY CANNOT SURVIVE. Everything above could in
# principle be satisfied by a receipt written alongside an invented proposal. This one
# demands that the PERSISTED RESPONSE, run through the SAME parser production used,
# yields the SAME typed proposals. A factory's proposal has no such response.
_reparsed: set[str] = set()
if _invocations:
    try:
        from backend.brain.v5.v7c_proposal import parse_proposals
    except Exception as exc:  # noqa: BLE001
        _fail("5 NO PRODUCTION PARSER",
              f"cannot import backend.brain.v5.v7c_proposal.parse_proposals "
              f"({type(exc).__name__}: {exc}). Without the production parser this check could "
              f"only re-read the receipt's own claim about its parse, which is not evidence.")
    else:
        for inv in _invocations:
            inv_id = inv.get("invocation_id", "?")
            text = inv.get("response_text")
            if not isinstance(text, str):
                continue
            try:
                parsed = parse_proposals(text)
            except Exception as exc:  # noqa: BLE001
                _fail("5 RE-PARSE RAISED", f"invocation {inv_id!r}: {type(exc).__name__}: {exc}")
                continue
            got = {p["candidate_id"] if isinstance(p, dict) else p.candidate_id for p in parsed}
            claimed = set(inv.get("parsed_candidate_ids") or [])
            if got != claimed:
                _fail("5 RE-PARSE DISAGREES",
                      f"invocation {inv_id!r}: the receipt claims the response parsed to "
                      f"{sorted(claimed)}; re-parsing the persisted bytes yields {sorted(got)}")
            _reparsed |= got

# ── clause 6 — the binding is TOTAL: every proposal traces to a response ──
#
# ⛔ PARTIAL COVERAGE IS THE FAILURE MODE, NOT AN EDGE CASE. One genuine model call
# plus three factory proposals would satisfy every clause above.
if _proposals:
    ids = {p.get("candidate_id") for p in _proposals}
    if not _reparsed and _invocations:
        pass  # already reported by clause 5
    else:
        unbacked = sorted(i for i in ids if i not in _reparsed)
        if unbacked:
            _fail("6 UNBACKED PROPOSAL",
                  f"{unbacked} appear in the result but are recovered from NO persisted model "
                  f"response. They may be novel, safe and consumed — and still authored by the "
                  f"harness rather than by a model.")

# ── clause 7 — the proposal was not edited after it was parsed ────────────
if _proposals and _reparsed:
    try:
        from backend.brain.v5.v7c_proposal import canonical_proposal_digest
    except Exception:  # noqa: BLE001
        _fail("7 NO CANONICAL DIGEST",
              "backend.brain.v5.v7c_proposal.canonical_proposal_digest is absent, so a proposal "
              "parsed correctly and then mutated before evaluation would be undetectable")
    else:
        by_id = {}
        for inv in _invocations:
            for entry in inv.get("parsed_proposal_digests") or []:
                by_id[entry.get("candidate_id")] = entry.get("digest")
        for p in _proposals:
            cid = p.get("candidate_id")
            if cid not in by_id:
                _fail("7 NO PARSE-TIME DIGEST",
                      f"{cid!r}: the receipt records no digest taken at parse time")
                continue
            now = canonical_proposal_digest(p)
            if now != by_id[cid]:
                _fail("7 MUTATED AFTER PARSE",
                      f"{cid!r}: digest at parse time {str(by_id[cid])[:16]}... != digest of the "
                      f"evaluated proposal {now[:16]}... — it changed between the model and the "
                      f"evaluation")

print("=" * 78)
print("N7-X — SUPPLEMENTAL PROVENANCE (model authorship of the V-7c proposal)")
print("  ⛔ SUPPLEMENTAL. NOT part of the frozen 0/7 at f180c50. Never combine the scores.")
print("  ⛔ A green N-0..N-6 alone is NOT evidence that an agent proposed anything.")
print("=" * 78)
if failures:
    for line in failures:
        print(f"  [FAILED] {line}")
    print("-" * 78)
    print(f"  N7-X FAILED — {len(failures)} clause violation(s)")
    print("  Provenance UNESTABLISHED: the proposal cannot be attributed to a model.")
else:
    print(f"  [passed] every proposal re-parses from a receipted real-model response, "
          f"unmutated")
    print("-" * 78)
    print(f"  N7-X PASSED — {len(_proposals)} proposal(s) bound to {len(_invocations)} "
          f"receipted invocation(s)")
    print("  ⛔ Bound: this defeats a factory, a mock and post-hoc edits. It does NOT")
    print("     defeat a deliberately forged receipt. Do not cite it as proof of that.")
print("=" * 78)
sys.exit(1 if failures else 0)
