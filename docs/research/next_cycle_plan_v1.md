# Next cycle (V5.8 / G2) — plan v1 (registered after reviewer round 1)

RESEARCH_ONLY_NOT_PRODUCTION_QUALIFIED. Registered 2026-11-05 with the reviewer's round-1 changes (S1-S4 and the
candidate fixes below); sha256 logged and snapshot saved; any change is an amendment. Nothing here touches the pre-XL plan, the XL freeze or the final
evaluation; work starts after the XL freeze (no counted cell of the current cycle shares the machine with it).

Owner goal: keep improving until Vixana beats AutoGluon on unseen data, by general improvements only.

## Where AutoGluon still wins (evidence from S/M/L)

1. **Unused budget.** Stage S median wall: V5.7.1 94 s, G1.1 142 s of 300 s; AutoGluon ~309 s. The real small-table
   losses are variance problems (selection overfit T6; network variance; 5 CV repeats moved heart-c −2.09% → −1.63%).
2. **Idle GPU.** Kumo ends at ~100-150 s; the GPU then idles while 2 CPUs carry everything; on large tables only 4-6
   of 25 CPU candidates finish (T4/T8); budget pressure pushed linear members out on 41022 (T11 system check).
3. **Bagged networks.** AutoGluon's 50-100% network weight on seeds, heart-c, USPS, Indicators; our network stops after
   1-7 epochs on small tables (inner 10% early-stopping split, ~15 rows on seeds).

## Structure

**S1 — sealed confirmation set.** After the final evaluation the 14 reserve and 10 XL tasks are seen, and gen_v3
becomes development data over the cycle. A fresh **vs_autogluon_v2** confirmation set is drawn (same strata and
two-tier copy audit; excluding everything used so far and gen_v3), its manifest hashed and logged, and it is not used
until this cycle's freeze: no system is run on it and no data statistics from it are used in any development
decision; the copy audit reads it only to record copy verdicts, and the manifest hash is logged after the audit's
removals so it names the final set. This cycle's "beats AutoGluon" claim comes only from that set. The number of
eligible OpenML tables left after both draws is reported.

**S2 — replication against false adoption.** gen_v3 is split into halves A and B by a seeded split written before any
run. A candidate is adopted only if its screen and its system check pass on **both** halves. Each half needs **at
least 10 tables where the candidate fires** (≥ 20 per bucket), so the system-check rule is 6 of 10 per half (≈ 0.14 to
pass both halves by luck, before the median and floor rules). A bucket that cannot reach 20 is reported by the draw,
and that candidate is judged on the pooled set with a one-sided sign test p ≤ 0.10 added to the rules.

**S3 — slot for the final evaluation's losses.** After the final evaluation's loss review the candidate list is
re-ranked (e.g. text/date tables if the raw-strings AutoGluon arm wins there; regression vs classification splits).
Final-evaluation tasks never enter a check; they only inform which candidates are built.

**S4 — budget levels.** P1 and P2 system checks run at 300 s and at 1,800 s (the 1,800 s level on the large bucket). A
fix is adopted only if it passes at the level where it is meant to fire and does not fail at the other.

## Candidates (each: model-alone screen → system-level check; same rules as pre_xl_fix_plan.md, plus S2/S4)

**P1 — budget-filling repeated bagging.** Trigger: budget left after the normal pipeline (not a data trait). While
time remains before the core's own deadline, repeat k-fold bagging of the top members with new fold seeds, best
first; average OOF and test predictions; re-run Caruana and temperature on the averaged OOF; keep the pre-repeat
ensemble unless the averaged OOF improves on a **cross-fitted** comparison (P4's half-split) or by at least the
fold-to-fold standard error (a plain averaged-OOF comparison favours more repeats by construction). Time compliance:
max system wall ≤ 1.2 × budget (a loss otherwise) and median ≤ 1.05 × budget, with AutoGluon's walls reported beside
Vixana's (S/M/L pooled today: Vixana V5.7.1 median 189 s, max 359 s = 1.20×; AutoGluon best median 312 s, max 564 s =
1.88×).

**P2 — GPU lane as a second worker.** After the foundation models (Kumo memory freed first): (a) above 10k rows,
GPU XGBoost / CatBoost fold models on the core's folds; (b) a bagged TabM-style network on GPU. Members enter only via
Caruana. Gate (T2 rule): never worse than the CPU core; the lane worker pinned to one thread, core CPU time measured
lane-on vs lane-off. Memory: the GPU fold models must fit in 4 GB with Kumo freed; peak GPU memory recorded per cell; a
GPU out-of-memory error counts as a loss, not a skip. Before the screen, determinism across reruns is checked on 2-3
dev tables (same seeds; spread reported if not exact).

**P3a — fold-level early stopping of candidates** (large tables): after at least 2 folds, stop a candidate behind
the current best by more than the current best's fold-to-fold spread (or a fixed margin calibrated on dev timings,
registered before the screen); frees budget for more members and the stack level.

**P4 — cross-fitted selector** (tables < 1,000 rows): split the OOF rows in halves; fit Caruana weights, best-single,
ridge stacker and the final temperature on one half, score on the other, both ways; choose the method by the
cross-fitted score. After P1. Also run on 1k-5k rows as a second bucket, reported apart and never adopted from it.

**Queued from the XL freeze** (removed there for lack of a system check): the network fix, re-done at its root
(validation share ≥ 20% / ≥ 40 rows, minimum epochs, seed averaging; mlp_variants evidence: seed averaging halved the
network's log loss on seeds) and lane TabICLv2 below 1,000 rows. Each gets a pre-registered system check. The network variants (validation share, minimum epochs, number of seeds) are registered before the screen, and AutoGluon's FastAI-style network is a
reference arm on the same tables, so "our network reaches AutoGluon's level" is measured.

## Data

A fresh generality set **gen_v3** drawn before any run (same tool and two-tier copy check; excludes dev, S/M/L/XL,
reserve, gen_v1/v2/xl and their removals): quotas by size bucket (small < 1k, medium 1k-10k, large 10k-100k) and task
type, so each candidate is tested where it fires: at least 10 tables per bucket where a candidate fires, a
pre-registered spare list, Amendment 5's missing-target rule and copy_audit_v3's two-tier check. Reviewer clears the
manifest before any run. Draws happen after the gen_xl cells finish (downloads must not disturb the memory-gated
cells).

## Pass rules (unchanged in shape)

Screen: per table, wins > losses and median > 0. System check: new vs prior version, same seeds, 300 s; wins ≥
⌈0.6·n⌉, median > 0, no table worse than −2% (−3% for log loss on small tables), failures and over-budget runs count as
losses; per-table absolute differences and a near-zero-loss flag reported. Combined check of adopted fixes vs the
frozen XL version before the next freeze.
