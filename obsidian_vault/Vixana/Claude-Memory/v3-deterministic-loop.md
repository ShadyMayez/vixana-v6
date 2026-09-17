---
name: v3-deterministic-loop
description: "V-3 LANDED (9c4bc70) — deterministic zero-generative loop; registry reaches zero; T-048 closed"
metadata:
  node_type: memory
  type: project
  originSessionId: f34d1f46-13a5-46e5-804f-380a1dfd3e79
---

# V-3 — deterministic loop. ✅ **LANDED `9c4bc70`** (2026-08-12)

**Gate: 844P / 14F / 3S / 2D — failing set byte-identical to `gate-baseline-14.txt`.**
Registry **zero derived gaps**; **T-048 CLOSED**. Working tree clean at `9c4bc70`.

## Verified state at stop

⛔ **NEVER cite "V-3 blind attack 16/16".** That fraction counts an INVALIDATED check as evidence,
which is the exact error this project has been correcting all session. Report it as:

```
Raw execution: 16 PASS
W-K: INVALIDATED — UNFALSIFIABLE METHOD
Remaining applicable blind checks: PASS
C0: PROVISIONAL
```

| instrument | result |
|---|---|
| V-3 blind attack | raw execution **16 PASS**; W-K INVALIDATED; remaining applicable checks PASS |
| declaredness coverage | **10/10** |
| critique/repair coverage | **8/8** |
| C0 zero-gap guard | **7 PASS — PROVISIONAL**, see the open defect below |
| registry | 87 entries, **0 OPEN** |

> **A raw execution count and an evidence claim are different statements.** W-K executes and reports
> green; it licenses nothing. Rolling it into a fraction re-launders the invalidation the lifecycle
> record exists to preserve.

Seven modified files and their md5 at stop:
`agent_loop.py 2f46edaa…` · `context_packet.py a5b52771…` · `mock_brain.py 483106d6…` ·
`agent_contract_conformance_attack.py 7060130d…` · `agent_contract_conformance.json 9898e553…` ·
`instrument_lifecycle_record.md 4479d25c…` · `c0_zero_gap_conformance_guard.py 773690439…` (untracked)

## C0 — ACCEPTED at 7 PASS after two repairs of its own
1. Its first resolver took the **first matching class** in `backend/`, then skipped modules whose
   **own docstring** said `superseded`. **Both are trust paths the target controls** — the 0-NAME
   family, ticketed as T-059 and already repeated once in the root detector. Replaced by an explicit
   versioned map (`c0.v3.0`) **reported honestly as a maintained commitment**; independence comes
   from **C0-G's cross-check against live class identity**.
2. **C0-G ran both phases in one `try`**, so a construction `TypeError` was caught by the outer
   handler and **discarded the import-identity findings already collected** — a genuine identity
   violation could hide behind an incidental crash. Now two independently reported phases.
3. `spec_fields()` raised `IndexError` on a missing heading, so a broken extraction produced a
   **CRASH, not a FAILED** — and **a crash carries no disposition**.

> ⛔ **THE GENERALISATION, three instances in two sessions: anything the target controls — its name,
> its prose, its position in filesystem order — is not evidence.** Resolution must be an explicit
> versioned map cross-checked against live identity, and the map alone proves nothing.

## Dispositions in force (never report as a fraction)
- **W-K: INVALIDATED — UNFALSIFIABLE METHOD.** Read hardcoded literals; raising the caps changed
  nothing. Successor: `v3_critique_repair_coverage.py`.
- **V-E: SUPERSEDED BY V-3 / D-A.** Its own failure text cites *"no Proposal ids are minted on that
  path"* — V-3 mints them. **A check can outlive its own stated rationale and say so out loud.**
- **V-H: SUPERSEDED BY V-2 / E-K.** **V-G: INVALIDATED — WRONG INVARIANT.**
- **CONTROL: SUPERSEDED BY V-3 / C0** — entry still to be written.
- **V-2 E-K: SUPERSEDED BY V-3 / W-O** — entry still to be written.
- **W-H: VALID, RETAINED.**

## ⛔ THE LESSON THAT MATTERS MOST — the same defect three times in one session
Six instrument defects were mine; four were caught by a discrimination check or by a perturbation
failing to move as predicted. **Two were the identical family:**

1. the root detector classified by **variable name** — an hour after I ticketed **T-059** for
   substring column matching;
2. C0's first resolver **trusted a module's own docstring** saying `superseded`.

> **A module cannot remove itself from conformance authority by saying it is superseded.** Anything
> the target controls — its name, its prose, its position in filesystem order — is not evidence.
> Resolution must be an explicit versioned map **cross-checked against live class identity**; the map
> alone proves nothing and must be reported as a maintained commitment, not a derivation.

Also standing, and earned three times today:
> **A perturbation that fails to move a check is not yet evidence about the check. It is evidence
> about the perturbation until the responsible predicate is identified.**

## Resumption sequence (owner-ruled, in order)
1. `git status` · `git diff --check` · `git diff --stat`; re-hash the seven files.
2. Fix C0-G's error scoping.
3. G1 (docstring removal), G2 (earlier fake class), compatible-shadow G3, incompatible-construction denial.
4. The five C0 perturbations — remove a canonical declared field · reopen T-048 (**also satisfies the
   W-O perturbation; do not double-count**) · delete a registry entry · break spec extraction ·
   redirect the live path.
5. Restore every mutation byte-identically.
6. Add the CONTROL and E-K lifecycle entries.
7. Commit implementation, coverage, registry transition and lifecycle records intentionally.
8. Full V-3 suite, dispositions individually.
9. Full gate vs `gate-baseline-14.txt`.
10. Land only if all current applicable evidence passes.

**Do not open another cleanup detour before V-3 closes.** T-061/T-064/T-065 and the 15 remaining
`docs/` addressing sites stay ticketed.

## Ceilings — V-3 does not move them
Typed-proposal boundary is **advisory by convention** until process isolation. **A2 and C2b are
open**: anything in-process can mint authorizations and sign payloads. No governance claim about
agent authority may rest on anything before **V-8**. **Routing the critic to the supervisor resists
agent-mediated verification; it does not enforce it.**

Related: [[v1-agent-contracts]] · [[t018-confirmation-authority]] · [[decisions]] · [[tickets]]
