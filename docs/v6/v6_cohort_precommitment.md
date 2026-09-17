# V-6 — atomic cohort pre-commitment

**Written and committed BEFORE any split is generated.** Owner-ruled 2026-08-13.

⛔ **NEITHER EXISTING PROTECTED ENTITLEMENT IS USED.** V-4's and V-5's protected partitions are not
consumed, reused, or reset. V-6 registers **two fresh studies** and treats them as **ONE ATOMIC
COHORT** — a single protected event covering both.

---

## 1. Study objectives

| | **V6-CLS** | **V6-REG** |
|---|---|---|
| data | label-valid NFL rows (2781), **fresh registration** | larger deterministic synthetic fixture |
| objective | predict whether a participant was drafted | predict continuous yield |
| task type | binary (committed) | regression (committed) |
| metric / direction | `balanced_accuracy` / **MAXIMIZE** | `rmse` / **MINIMIZE** |
| split policy | **`TEMPORAL_HOLDOUT` by `Year`** | **`GROUPED_TEMPORAL_HOLDOUT`** by `site_id` × `period` |
| seed | 42 | 42 |

⛔ **V6-CLS does NOT reuse V-4's IID finalist or protected partitions.** Development reruns from
scratch under a temporal policy. V-4's IID study remains valid on its own terms and is untouched.

**`School` is treated as a RECURRING FEATURE**, not an identity key, unless the risk audit proves
otherwise. Derived: 236 distinct schools over 2781 rows, max 73 rows per school, 65 singletons —
schools recur across years, which is the signature of a feature, not a row identity. **The Data and
Split-Risk Agent must still audit it; this pre-commitment does not pre-empt that finding.**

## 2. Minimum detectable effect / uncertainty target — DERIVED

**V6-CLS.** Two-arm difference of proportions, α=.05, power=.80, worst case p=.5:

```
  n=300 -> MDE 0.1143      n=400 -> MDE 0.0990      n=500 -> MDE 0.0885
  n=600 -> MDE 0.0808      n=800 -> MDE 0.0700
```

> **Committed target: MDE ≤ 0.10 balanced-accuracy points ⇒ n ≥ 400 per protected partition.**

**V6-REG.** Relative standard error of an RMSE estimate ≈ `1/sqrt(2n)`:

```
  n=200 -> 5.00%      n=300 -> 4.08%      n=400 -> 3.54%      n=500 -> 3.16%
```

> **Committed target: RMSE relative SE ≤ 4% ⇒ n ≥ 300 per protected partition.**

## 3. Minimum protected sample sizes

| study | confirmation | terminal | feasible? |
|---|---|---|---|
| **V6-CLS** | **≥ 400** | **≥ 400** | Year blocks are 177–278 rows each; two years per protected partition clears 400 |
| **V6-REG** | **≥ 300** | **≥ 300** | requires scaling the fixture — see below |

**V-5's fixture cannot meet this**: 24 sites × 55 periods gave confirmation 36, terminal 44. Scaling
derived empirically from that ratio:

```
  48 x 110 =  5280 -> conf ~144  term ~176      60 x 120 =  7200 -> conf ~196  term ~239
  72 x 150 = 10800 -> conf ~294  term ~360      90 x 160 = 14400 -> conf ~392  term ~479
```

> **Committed: 90 sites × 160 periods = 14400 rows**, projecting confirmation ≈392 and terminal ≈479
> — both clearing 300 with margin. Group, time, outlier, irrelevant-ID and weak-signal structure are
> preserved exactly; only scale changes.

⛔ **These are PROJECTIONS from V-5's observed ratio. The actual split is generated and MEASURED
before any protected access. If the realised partitions miss the committed minima, NO PROTECTED
ENTITLEMENT IS CONSUMED.**

## 4. Four-arm budgets

Equal and frozen across both studies. Per §10.1 the arms are:

| arm | definition |
|---|---|
| **A** | versioned deterministic policy, zero-generative |
| **B** | consolidated single-agent profile through the same typed gateway |
| **C** | the six-role agent team |
| **D** | **AMENDED — see §9.** external AutoML baseline (FLAML 2.6.0), not the incumbent V5 pipeline path |

```
  max_experiments per arm : 12          max_generative_calls per arm : 60
  max_wall_seconds per arm: 3600        seed                         : 42
```

**Identical budgets are the fairness condition.** An arm that outspends another has not been
compared with it.

## 5. Atomic cohort rule

> **One protected event covers BOTH studies. Results are released only after the ENTIRE cohort
> finishes.** No per-study release, no partial disclosure, no early peek at either.

Every finalist and every criterion for **all four arms in both studies** is frozen before the event
opens. Terminal partitions remain **sealed throughout** — V-6 opens confirmation only.

## 6. Failure behaviour — consume nothing

⛔ **If ANY of these holds, NO protected entitlement is consumed:**

- either study's realised protected partitions miss the committed minima;
- either study is infeasible under its committed split policy (`INFEASIBLE_SPLIT_POLICY`);
- any arm's finalist or criterion is not frozen;
- any arm failed to complete development;
- the atomic cohort cannot be assembled in full.

The entitlement is **not reset and not reused**. A failed cohort is recorded as a failed cohort.

## 7. What V-6 will NOT claim

The typed-proposal boundary remains **advisory by convention** until process isolation. **A2 and C2b
are open.** V-6 proves a **comparison under committed conditions on these two studies** — not
production readiness, not a general performance claim, and not agent authority containment. **V-8
remains the authority boundary.** V6-REG's evidence stays **synthetic**.

---

## 8. AMENDMENT — finalists vs criteria (owner, 2026-08-13)

⛔ **EIGHT FINALISTS, TWO CRITERIA.** I had written "eight finalists and eight criteria". That was
wrong and the correction matters:

| | count | why |
|---|---|---|
| **finalists** | **8** — four arms × two studies | each arm produces its own candidate; that is what is being compared |
| **criteria** | **2** — one per STUDY | the acceptance rule belongs to the study, not to the competitor |

> **A per-arm threshold is a per-arm advantage.** If each arm were judged against its own committed
> criterion, an arm could be accepted at a bar another arm was denied, and the comparison would
> measure the thresholds rather than the arms. **One common study-level criterion per study; all
> four arms are judged against it identically.**

`V6-CLS-CRITERION` governs all four classification finalists.
`V6-REG-CRITERION` governs all four regression finalists.
Neither is ever varied per arm.

⛔ **CORRECTED.** This line originally read "Both are committed before any development run
and are never varied per arm." The first half turned out to be false — development ran at
`a1d9431` before the criteria were authored — and §10 records the violation and its accepted
recovery. Leaving the original sentence standing would have left two sections of the same
document contradicting each other about whether the ordering held, which is worse than either
being wrong: a later reader could cite whichever half suited them.

---

## 9. AMENDMENT — Arm D is an external AutoML baseline (owner, 2026-08-13)

§4 originally defined **Arm D** as "the incumbent V5 pipeline path". A later owner
ruling superseded that: probe the host in the fixed order AutoGluon → H2O AutoML →
FLAML → auto-sklearn, take the first available, and **never use a stub**. The probe
resolved to **FLAML 2.6.0**, which `docs/v6/v6_arm_registration.json` records as the
registered arm.

⛔ **THE STALE TEXT IS CORRECTED, NOT QUIETLY OVERWRITTEN.** Two authorities disagreeing
on the record is worse than either being wrong, because a later reader cannot tell which
governed the run. The registration was already the newer authority; this amendment makes
§4 agree with it instead of contradicting it.

**What this changes about the comparison.** Arm D is no longer "Vixana's incumbent
pipeline" but "a competent external tool given the same data, budget and folds". The
cohort therefore compares three Vixana arms against an external baseline, and **V-6
makes no claim about the incumbent V5 pipeline whatsoever.** Any such claim would need a
fifth arm that does not exist.

## 10. AMENDMENT — criteria ordering (proposed 2026-08-13, REQUIRES OWNER ACCEPTANCE)

§8 requires both criteria committed **before any development run**. Development ran at
`a1d9431`. The ordering is therefore **violated**, and `docs/v6/v6_criteria.json` records
that in its own text rather than concealing it.

**Proposed recovery — structural, not procedural.** Every numeric input to a criterion
carries a `derived_from` reference tracing to a value fixed in §2 before anything ran
(MDE 0.10; relative SE 4%; α=.05 giving the two-standard-error multiple). `F-D` in
`docs/v6/v6_freeze_attack.py` fails on any bare numeric literal in a rule.

> **A rule with zero degrees of freedom cannot be fitted to observed scores regardless of
> when it was written.** The ordering rule exists to prevent fitting; where fitting is
> structurally impossible, the ordering rule's purpose is served by other means.

⛔ **THIS AMENDMENT IS NOT SELF-AUTHORIZING AND MUST NOT BE TREATED AS ACCEPTED BY
DEFAULT.** Until the owner accepts it, §6's failure clause stands and no protected
entitlement may be consumed.
