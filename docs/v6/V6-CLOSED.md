# ⛔ V-6 IS CLOSED. DO NOT RESUME IT.

**Owner ruling 2026-08-18.** This file exists because a resumption was attempted on that
date — an instruction to "proceed with the eight fair development runs" when all eight had
already run, been frozen, and been confirmed five days earlier.

## The record

| fact | evidence |
|---|---|
| **V-6 CLOSED** | `c67687f` |
| eight development finalists frozen | `docs/v6/v6_finalists.json`, 4 arms × 2 studies, `cbd52de` |
| two STUDY-LEVEL criteria frozen | `docs/v6/v6_criteria.json` — never per-arm |
| **confirmation consumed ONCE** | `docs/v6/v6_entitlement_ledger.json` → `consumed: true`, cohort `ca017e1f…` |
| eight verdicts recorded | `docs/v6/v6_cohort_result.json` |

```
v6_cls   A 0.6168 ACCEPT · B 0.5907 deny · C 0.6240 ACCEPT · D 0.6074 ACCEPT
v6_reg   A 15.3222 ACCEPT · B 12.9562 ACCEPT · C 12.8903 ACCEPT · D 12.8645 ACCEPT
```

## Why it cannot be resumed

**1. The entitlement is spent and is not resettable.** The ledger says so, and
`run_confirmation_cohort` refuses a second cohort — verified by attempting it after the
event. There is no confirmation left to authorise.

**2. A re-run would not reproduce the frozen evidence.** `v6_arms.py` changed at `61c11b4`:
Arm D moved from `time_budget: 60` (wall-clock bounded, non-reproducible) to an iteration
bound. Re-running development now yields different Arm D numbers than the frozen finalists.

> ⛔ **LATER ARM CHANGES CANNOT REWRITE HISTORICAL V-6 EVIDENCE.**
> `backend/brain/v5/v6_arms_frozen.py` is the byte-faithful snapshot of the configuration
> that produced the record. That is why it exists. See
> `docs/v6/TICKET-arm-d-nondeterminism.md`.

**3. Re-running would create a second, conflicting development record** whose only possible
use — a confirmation — is unavailable.

## What a future cohort requires

⛔ **NO FRESH COHORT WITHOUT A BRAND-NEW, EXPLICITLY REGISTERED STUDY AND PRE-COMMITMENT.**

Pre-commitment §6 permits registering fresh studies. It explicitly forbids resetting,
recreating or reusing the historical event *"merely to make the comparison possible."* A new
cohort is a new package with its own registration, its own custody artifacts, its own frozen
finalists and criteria, and its own entitlement — not a resumption of this one.

## How to read the V-6 verdicts

⛔ **BOUNDED BY V-7.** Arm C accepted on both studies and led on classification, but V-7
(`e1fdbfd`) found that an arbitrary three-candidate shortlist chosen with **zero model calls**
matched the full six-role team on the same candidate space. **V-6's arm-C result must not be
cited as evidence for multi-role agents** until that is scoped — which is the work now open.

Also standing: development did not predict confirmation. `A_deterministic` went from 12.5727
(3rd) in development to 15.3222 (last) at confirmation; Arm D would have been DENIED on
development evidence and was ACCEPTED at confirmation.
