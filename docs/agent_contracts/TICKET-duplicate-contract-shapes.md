# TICKET — non-canonical contract shapes survive in `agent_kernel.py` (open)

**Found:** 2026-08-14, during state reconciliation.
**Status:** OPEN. Not fixed — flagged during a read-only recon and left for a ruling.

## The defect

Three of the seven §5.1 kernel contracts have a **second class definition** in
`backend/brain/v5/agent_kernel.py`, alongside the canonical one in
`backend/brain/v5/context_packet.py`. Derived by AST over `backend/**/*.py`:

| contract | canonical (`context_packet.py`) | surviving duplicate (`agent_kernel.py`) |
|---|---|---|
| `VerifierResult` | **13 / 13** spec fields | **0 / 13** |
| `AgentProfile` | **14 / 14** | **3 / 14** |
| `AgentDecision` | **13 / 13** | **1 / 13** |

## Why it matters

These are the **losers of a resolved divergence**. The three-shapes `AgentDecision` problem was
settled in favour of `context_packet.AgentDecision`, and `docs/c0_zero_gap_conformance_guard.py`
pins that choice explicitly (`CANONICAL_CONTRACTS`, map version `c0.v3.0`), with C0-G asserting
object identity against what the live path imports.

But the losing definitions were never removed. **To a future reader they read as alternatives,
not as residue** — which is exactly how the three-shapes divergence started in the first place.
A reader importing `VerifierResult` from `agent_kernel` gets a class with none of the spec's
thirteen fields and no indication it is superseded.

## What is NOT claimed

The C0 guard passes 7/7 and its resolution is by **explicit mapping**, not by search order or
by module docstring, so the duplicates cannot currently redirect the conformance derivation.
This is a readability and future-divergence risk, **not** a live conformance breach.

## Options, not taken here

1. Delete the duplicates. Cheapest; risks breaking an importer not found by this recon.
2. Keep them and mark each superseded in its own docstring, naming the canonical module.
   ⛔ A docstring alone is the 0as pattern — see `docs/v6/v6_frozen_snapshot_check.py` for the
   shape that closes it (a call site, not a comment).
3. Re-export the canonical class from `agent_kernel` so the name resolves to one object.

Requires a ruling. Do not fix without one.
