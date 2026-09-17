# TICKET — Arm D is not bit-reproducible (RESOLVED)

**Found:** 2026-08-13, during the V-6 finalist freeze.
**Status:** **RESOLVED 2026-08-13 via option C at `61c11b4`.**

⛔ **THIS HEADER READ "OPEN. Deliberately NOT fixed in place." UNTIL 2026-08-14, WHICH WAS
FALSE FOR A FULL DAY.** Option C landed at `61c11b4`: `v6_arms.py` now carries
`"time_budget": -1` (iteration-bounded, deterministic — two consecutive runs return
12.5179632977 exactly) and `backend/brain/v5/v6_arms_frozen.py` (38,502 bytes) preserves
`"time_budget": 60`, the configuration that produced the frozen record. The body below was
appended correctly; only the status line was left stale.

**This is the SIXTH instance of the declaration-vs-reality family** catalogued in
`TICKET-id-column-as-feature.md`: a status line kept saying OPEN while the code underneath it
was fixed. The label stayed constant while the thing beneath it moved — the same shape as a
transform name vs its materialised target, a declared metric vs its produced values, a declared
task type vs its measured scale, a column dtype vs its cardinality, and a statistic's name vs
its sampling frame.

Read the reason below only as the historical rationale for option C, not as current status.

## The defect

`backend/brain/v5/v6_arms.py::_fit_search_candidate` configures FLAML with
`"time_budget": 60`. That bounds the search by WALL CLOCK, so the number of trials
completed depends on machine load. Arm D's development score on `v6_reg` moved between two
freeze runs on the same commit:

```
  12.3906   first freeze
  12.3989   second freeze
```

A finalist whose recorded score changes between runs is not fully frozen.

## Why it did not corrupt V-6

Confirmation refits from `chosen_candidate`, never from a stored development score, so no
verdict depended on the drifting number. The V-6 cohort result stands.

## ⛔ Why this is NOT fixed in place

The obvious repair — bound FLAML by iterations instead of wall clock — would make future
runs reproducible while making `run_development_arm("D_external_automl", ...)` at HEAD
produce numbers that differ from the ones in the frozen `v6_finalists.json`.

V-6 is confirmed and its protected entitlement is spent and not resettable. The record
cannot be regenerated. Silently changing the code that produced it would leave a repository
whose HEAD claims to implement a run it can no longer reproduce, and no note explaining the
divergence.

**Both options lose something and the owner should choose:**

| option | gains | costs |
|---|---|---|
| leave as is | HEAD still describes what V-6 ran | arm D stays non-reproducible for all future work |
| bound by iterations | future arm D runs are deterministic | HEAD no longer reproduces V-6's arm D numbers; requires a note in the V-6 record |
| fork a `v6_arms_frozen` snapshot | both | duplicate code to maintain |

## Related

The same wall-clock dependence means arm D's "12 experiments" ledger entry is a cap, not a
count. See `docs/v6/v6_arm_capability.md` for the accounting definition it sits under.

## ⛔ Correction to the option table above (owner review, 2026-08-13)

The "leave as is" row claimed the gain "HEAD still describes what V-6 ran". **That is
false and the ticket should not have said it.**

`v6_finalists.json` is **already not regenerable**: arm D drifted 12.3906 -> 12.3989
between two freeze runs on one commit. Leaving the wall-clock config in place does not
preserve reproducibility, because there is no reproducibility to preserve. Option A buys
nothing at all — it only preserves the status quo.

So the real choice is between:

| option | preserves the frozen JSON byte-for-byte | makes HEAD reproduce it | future runs deterministic |
|---|---|---|---|
| A leave as is | yes (nobody rewrites it) | **no — and never could** | no |
| B bound by iterations | yes | no | **yes** |
| C fork a frozen snapshot | yes | **yes, from the snapshot** | **yes, from HEAD** |

**No option rewrites `v6_finalists.json`.** The record is safe in all three; the question
is only what HEAD can reproduce.

**Recommendation: C.** It is the only option that both preserves an executable path back to
V-6's arm D configuration and gives determinism going forward. Its cost is one duplicated
module that must be marked frozen and never edited.

## Instance of a known pattern

The §8/§10 contradiction corrected at `4126704` is the same family as this ticket's
original error and as the unwired-guarantee pattern: **two records of one fact
disagreeing, where a later reader cites whichever half suits them.** In that case §8 said
the criteria preceded development and §10 said they did not; here the option table claimed
a reproducibility that the drift measurement had already disproved. Recorded as an
instance, not as a new rule.
