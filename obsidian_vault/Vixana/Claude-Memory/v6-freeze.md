---
name: v6-freeze
description: "V-6's eight finalists and two study-level criteria are frozen at cbd52de; everything is green and the only thing left is the owner opening the protected event"
metadata: 
  node_type: memory
  type: project
  originSessionId: f34d1f46-13a5-46e5-804f-380a1dfd3e79
---

Frozen 2026-08-13 at `cbd52de`. Instrument `docs/v6/v6_freeze_attack.py` 7/7.

**Eight finalists, two criteria** (pre-commitment §8). Finalists are produced by
*running* the arms — every field is the arm's own returned value, none
transcribed, so the artifact cannot drift from the harness.

| study | A | B | C | D | baseline |
|---|---|---|---|---|---|
| v6_cls | 0.6482 | 0.5845 | **0.6532** | 0.5647 | 0.5000 |
| v6_reg | 12.5727 | 14.0123 | 12.4994 | **12.3906** | 21.5365 |

**The ordering violation and its recovery.** §8 requires criteria committed
*before* any development run; development ran at `a1d9431`, so the criteria were
authored by a reader who had already seen the scores. Recovery is **structural,
not procedural**: every numeric input carries a `derived_from` reference to a
value fixed in §2 before anything ran (MDE 0.10, relative SE 4%, α=.05 → 2-SE
multiple), and F-D fails on any bare literal in a rule. *A rule with zero degrees
of freedom cannot be fitted whenever it was written.* **Not self-authorizing —
the owner must accept the amendment.**

**V6-REG-CRITERION is weak and says so.** It separates finalists from a
degenerate predictor but does **not** separate the four arms from each other; the
development margin clears it for all four. Raising the margin until it split them
would be the exact fitting the artifact exists to prevent, so the margin stands
and the weakness lives in the criterion's own `discrimination_note`.
V6-CLS-CRITERION does separate: A and C clear baseline+MDE, B and D do not.

**Reusable check design:** F-F first failed whenever the string
`confirmation_score` appeared — but a criterion *must* name the quantity it will
be judged on. It was measuring vocabulary rather than disclosure. It now checks
for protected quantities carrying **values**, and step 7b (planting a measured
0.71) confirms the fix did not disarm it.

**State: every V-6 prerequisite is green.** custody 6/6 · capability 8/8 ·
fairness 9/9 · isolated scorer 12/12 · vocabulary 8/8 · freeze 7/7 · gate 14
failed / 844 passed (baseline-identical). Partition minima cleared (CLS 534/427 ≥
400; REG 364/576 ≥ 300).

**The only remaining step is the owner opening the single atomic confirmation
event.** It is irreversible, it covers both studies at once, terminal partitions
stay sealed, and no entitlement has been consumed. Two items still need an owner
ruling first: the criteria-ordering amendment above, and the stale §4 text that
still defines Arm D as "the incumbent V5 pipeline path" rather than the external
AutoML the later ruling established.

See [[v6-arm-capability]], [[v6-custody-policy-unbound]].
