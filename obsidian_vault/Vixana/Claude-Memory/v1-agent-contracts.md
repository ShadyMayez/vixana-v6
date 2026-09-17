---
name: v1-agent-contracts
description: "V-1 — four agent contracts built to §5.1; registry 59→14; the blind attack's V-G invalidated"
metadata:
  node_type: memory
  type: project
  originSessionId: f34d1f46-13a5-46e5-804f-380a1dfd3e79
---

# V-1 — agent contracts (LANDED `db7bd5a`, 2026-08-12)

`Observation` (12), `VerifierResult` (13), `AgentProfile` (14) built in **`context_packet.py`**;
`AgentDecision` extended to 12 of 13. `agent_kernel.py` marked **superseded** in its docstring —
3 insertions, nothing else; its own `AgentDecision` keeps its 8 fields.

## Registry 59 → 14, by derivation
| contract | was | now | ticket |
|---|---|---|---|
| Observation | 12 | 0 | T-046 CLOSED |
| VerifierResult | 13 | 0 | T-045 CLOSED |
| AgentProfile | 11 | 0 | T-047 CLOSED |
| AgentDecision | 10 | **1** | **T-048** partially discharged, 9 of 10 |
| EvidenceBundle | 13 | 13 | T-043 untouched — the intended residual |

⛔ **CORRECTION: the ticket closing at 9 of 10 is T-048, NOT T-043.** T-043 owns EvidenceBundle,
which V-1 never touches. Carried wrong in discussion; derived right from the registry bytes.

`proposal_ids_considered` stays **unbuilt, entry OPEN** — the spec wants references and no
`Proposal` ids are minted on that path. Partial discharge is possible only because the uniformity
clause was dropped by ruling; the per-entry two-part condition still governs.

**Two independent derivations converge at 14.** They share no lookup table and *disagreed* before
implementation (59 vs 62 — different premises about the authoritative module). Convergence was the
designed cross-check, and it held.

## ⛔ THE FINDING — 10/10 on the blind attack while WEAKENING a constraint it never measured
Adding nine defaulted fields forced defaults onto the fourteen previously required (a dataclass
cannot place a non-defaulted field after a defaulted one):

```
BEFORE:  AgentDecision()  ->  TypeError, 14 required positional arguments
AFTER :  AgentDecision()  ->  decision_id='' decision='continue_local'
```

An untraceable empty decision, bypassing `fallback()`. **The unsafe path became cheaper than the
safe one.** The blind attack could not see it: **every check I wrote is satisfiable by a class that
ACCEPTS everything and REQUIRES nothing.** I wrote positive space and no negative space.

> **A frozen attack is a MINIMUM COMMITTED TEST SURFACE. It is not permission to accept defects
> outside it.**

Fixed with `@dataclass(kw_only=True)` + `__post_init__` raising `ValueError`, per
`confirmation_criterion.py`. Keyword-only is safe because **every** construction of these four
classes in `backend/` and `tests/` passes **zero positional arguments** — enumerated by AST.

## ⛔ V-G INVALIDATED — a frozen instrument can be wrong, and freezing does not make it right
V-G probed reachability as `cls(**{field: sentinel})` — **one field only**. That asserts
*"individually sufficient"* while claiming to test *"reachable"*; the second does not entail the
first. Under correct constructor integrity that construction **must fail**, so V-G could only ever
pass against a permissive class. **The blind instrument inherited the defect it was meant to guard
against**, because that was the shape in front of me when I wrote it.

Owner ruling (Option D): preserve byte-for-byte at `f087dc5b8d8b7a7cf1d955745999133d`, **invalidate
V-G**, withdraw the `10/10` acceptance requirement as unsatisfiable-without-the-defect.

> **Report it as `9 valid checks: PASS` + `V-G: INVALIDATED`. NEVER as `9/10` — a fraction silently
> merges a failed implementation with an invalid test, and they are not the same category.**

> **A frozen pre-commitment may be invalidated when its measurement contradicts the intended
> property. Freezing prevents silent REWRITING; it does not give a defective instrument permanent
> authority over correct code.** The attack is now an **immutable audit artifact**, not a
> permanently red gate. Erratum: `docs/v1_erratum_vg_invalidated.md`.

The corrected probe (N-I) builds a **minimal valid instance**, overrides **one** field with a
**type-appropriate** value derived from its annotation (a different `Literal` member, a flipped
bool, a non-empty collection — an arbitrary string is wrong where the field carries an enum), and
reads it back. **69 fields reached**, vs V-G's 51. Its score is **never combined numerically** with
the blind checks. Evidential loss recorded, not glossed: reachability for these four is now
**post-implementation coverage** — but the field inventory and the proposition were committed at
`4b2ca07`, only the method was replaced, and **step 7a was never blind to begin with**.

## Verified by mutation, not asserted
- `proposal_ids_considered` added → residual **13**, caught by **V-E and V-H only** — the owner's
  predicted failure mode, reproduced live.
- `Observation.stage` clobbered in `__post_init__` → **N-I only** goes red.
- `context_packet.py` restored **byte-identical** after each (md5).

## Gate
**844 passed / 14 failed / 3 skipped / 2 deselected**, failing set **byte-identical to
`gate-baseline-14.txt`**. Frozen instruments 7/7, 9/9, 6/6. Root detector exit 0.

⚠ **Codex's report was lost to a dropped MCP thread for the SECOND time this session.** Every figure
is mine from bytes. Verify-from-bytes is what makes a lost report a non-event.

Related: [[t018-confirmation-authority]] · [[conformance-registry-precommitment]] · [[decisions]] · [[tickets]]
