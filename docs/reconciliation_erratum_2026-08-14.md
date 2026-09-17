# Erratum — the V-1 gate figure needed no correction, and my report said it did

**2026-08-14. Read-only reconciliation follow-up. No artifact was edited on this basis.**

## What I reported

> "The plan's `59 → 14, proposal_ids_considered stays OPEN, T-043 closes 9 of 10` is **stale**.
> Correct or mark superseded."

The owner accepted that and instructed the plan's V-1 gate figure be corrected, noting it as
"the sixth figure to travel from chat into an artifact wrong."

## What is actually true, derived

**1. The figure is not in the plan.** `grep` over
`Vixana_Enhanced_Agent_First_V1_V8_Execution_Plan_2026-08-11.md` finds no `59`, no `14`, no
`proposal_ids_considered`. The plan's V-1 gate says the opposite of a forced target:

> *"Global registry counts are reported exactly; no forced target such as 'approximately 13.'"*

There is nothing in the plan to correct.

**2. Where the figure does live, it is already correctly dispositioned.**

| artifact | line | lifecycle standing |
|---|---|---|
| `docs/v1_agent_contracts_attack.py` | 38 | **SUPERSEDED** — recorded twice (V-1/V-H by V-2/E-K; V-1/V-E by V-3/D-A), preserved byte-identical |
| `docs/agent_contract_conformance_attack.py` | 91 | **SUPERSEDED** by V-3 / C0 zero-gap guard |

Both were **correct when written**. `59 → 14` was the true V-1 transition; V-3 later closed the
remainder to zero, which is exactly the revision-bounded-invariant category the lifecycle record
defines.

**3. Editing them would breach the standing rule** (owner, 2026-08-12):

> *"A frozen check that correctly asserts a revision-bounded state remains valid historical
> evidence. When authorised later work intentionally changes that state, record the check as
> SUPERSEDED, name its successor, and preserve both artifacts. Never silently tolerate it, never
> rewrite it, and never count it as a current pass or failure."*

Both are recorded SUPERSEDED with named successors. The machinery worked; **no correction is due.**

## The actual error was mine, in the reconciliation report

I described a figure as "the plan's" without deriving that the plan contained it, then graded it
stale without checking whether it was already superseded. Two derivations I skipped, on a turn
whose entire premise was deriving from bytes.

⛔ **This is the same declaration-vs-reality family, committed by the reviewer against the
audit itself:** I read a *recalled* attribution as a *derived* one. The figure did not travel
from chat into an artifact wrong — **my characterisation of it did**, and it would have caused a
byte-identical frozen instrument to be rewritten had it been acted on.

## The V-6-exercises-V-1→V-3 ordering

Also not in the plan. `grep -n "V-6"` returns scope, sequencing and isolation clauses; none
asserts that V-6 exercises the V-1→V-3 kernel. **That ordering was an inference I drew**, and it
is correct as an inference — the experiments do bypass the reasoning plane — but there is no
false claim in the plan to mark. The finding stands; the correction target does not exist.

## What IS due

The ceiling, which is a real consequence and is recorded separately in
`docs/architecture_ceiling_agent_loop_unused.md`.
