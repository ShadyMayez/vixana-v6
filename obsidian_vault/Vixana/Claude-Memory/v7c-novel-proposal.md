---
name: v7c-novel-proposal
description: "V-7c — a local model proposed 3 candidates outside the frozen list; the provenance gap N-0..N-6 could not close, and the four negative controls that proved it"
metadata: 
  node_type: memory
  type: project
  originSessionId: f34d1f46-13a5-46e5-804f-380a1dfd3e79
---

V-7c asked whether an agent can produce a valid, genuinely novel candidate the fixed
harness did not already contain. Two instruments, frozen red before implementation,
reported **separately and never summed**:

- `docs/v7/v7c_novel_proposal_attack.py` — N-0..N-6, frozen `f180c50`, byte-identical since → **7/7**
- `docs/v7/v7c_provenance_n7x.py` — N7-X **supplemental**, frozen `a7fdea7` → **PASSED**

## The gap the operator caught, and why it matters beyond V-7c

N-0..N-6 verify the proposal is typed, outside the list, behaviourally distinct,
governed, evaluated, consumed and safe. **Every one is a property of the PROPOSAL.
None is a property of its AUTHOR.** A deterministic factory returning a dict satisfies
all seven.

Proven by substitution, not argued — all four left N-0..N-6 at **7/7 GREEN**:

| control | N7-X clause that caught it |
|---|---|
| no receipt at all (hard-coded factory) | 1 RECEIPT |
| `transport="mock"` | 4 TRANSPORT |
| injected proposal no model produced | 6 UNBACKED PROPOSAL |
| params edited after parsing | 7 MUTATED AFTER PARSE |

**This is a reusable instrument shape, not a V-7c detail.** Any future claim of the form
"the agent did X" needs an authorship instrument separate from the correctness one, and
the two scores must never be combined. See [[agent-loop-unused-ceiling]] and
[[v6-arm-capability]] — the same absence, found twice before by other means.

The clause a factory cannot survive is **re-parse**: the persisted response, through the
*production* parser, must yield the same typed proposals. A receipt cannot be its own
witness, so every binding is re-derived (digest recomputed, parse re-run), never matched
as a field.

## Bounds — stated before the runs, in the files

- **Novelty is bounded by the candidate LIST, not the harness's expressive capacity.**
  Code execution is prohibited, so `v6.candidates.1.0.0` (5 candidates / 4 families) is
  the frontier. The registry knows 5 families it cannot build. Never cite this as
  "outside anything the harness could express."
- **N7-X proves absence of fabrication, not absence of forgery.** It defeats a factory, a
  mock, an injection and a post-parse edit. A hand-written receipt that parses correctly
  defeats it. Only the model signing its output would close that, and no local model does.

## What actually happened, stated honestly

3 admitted on `v6_cls` development data, OOF, 5-fold. Selection moved
`hgb_shallow` 0.6532 → `prop_c4a71dcc3c` 0.6541. **That 0.0009 is not the finding** —
one seed, no repetition, inside known noise. Two of three proposals score *worse* than
every listed candidate and pass exactly as hard, because the pre-committed success
condition excluded performance.

**4 calls produced only 2 distinct responses** (seed variation at temp 0.6 did not
diversify); every admitted proposal came from attempt 1, so **one response did all the
work**. The model's fourth proposal was `Linear {}` — byte-identical to the listed
`linear`, caught by structural dedup. Re-proposing what it was just shown is the same
behaviour [[v7-role-ablation]] found in the six-role team.

## The widened seam, and where it is bounded

V-6 admitted one token (a `candidate_id` already in a closed list). V-7c admits
`family` + `params`. `backend/brain/v5/v7c_proposal.py`:

- family allowlist **AST-derived** from `v6_arms._estimator` and asserted equal at import,
  so the gate and the harness cannot drift
- params type-checked and range-bounded **on both sides** — an unbounded `max_iter` is a
  one-token DoS
- **`Linear` accepts no parameters** because `_estimator` ignores them; a parameterised
  `Linear` is structurally new and behaviourally identical. Refused at the schema, not
  left for N-2 — a gate that passes what it knows is inadmissible is what produced four
  inert arms in [[v6-arm-capability]].
- no mock fallback anywhere; every failure raises

## Limitation recorded, not corrected retroactively

N-5 passes if the evaluated set **or** the selection changes. The set always changes by
construction, so only the selection clause carries signal. It did change here — but N-5
would have passed either way. The frozen instrument was left alone rather than
strengthened after seeing the result.

No protected data, no V-6 rerun, no cohort, no entitlement. See [[v6-cohort-result]].
