# Measured floor — V5 production run, 2026-08-15

**Recorded at the moment of observation, with provenance, before it becomes recall.**
This figure will be load-bearing in Stage E's accuracy decomposition, and this project has
watched figures go stale by being carried in chat.

## The floor

```
[Feasibility Probe] Pre-transform (raw) baseline probe: mean=0.6809, std=0.0009
```

| field | value |
|---|---|
| **value** | **0.6809 ± 0.0009** |
| provenance | `/tmp/v5_prod.log`, line 9, emitted `2026-08-15 00:41:24,712` by `backend.brain.v5.v5_pipeline` |
| producer | V5's own `[Feasibility Probe]`, pre-transform, on raw features |
| partition | **search only** — 1780 rows |
| dataset | `/home/shady/Vixana/test/nada test/train.csv`, shape (3477, 16), target `Drafted` |
| task | binary; fingerprint `6bec9eb5eed78b05`, 15 features, complexity 0.10 |
| split | search 1780 / confirmation 445 / terminal 556, hash `9440960189ca` |
| commit | `3521d05` + the production package (uncommitted at observation) |

## What it is and is not

**It is** the raw, pre-transform baseline the pipeline itself computes — Stage E's floor,
arriving free rather than needing to be constructed.

**It is not** the trivial floor. A majority-class predictor on this target is a *different*
number and has not been measured here. Both are needed: `0.6809` is "raw features, no feature
work", not "no model".

⛔ **Not comparable to V-6's 0.6240 confirmation figure.** Different partition (search vs
confirmation), different split (`9440960189ca` vs the V-6 custody split), different metric basis.
Comparing them would be the estimand error recorded in the instrument lifecycle record.

## Why it matters for P1

The production runner passes `target_metric=0.90`. A raw baseline of `0.6809` on the search
partition makes it very unlikely the finalist reaches 0.90 on confirmation. **P1 predicted
exactly this**: confirmation terminating against an aspirational target rather than a
preregistered floor — T-018.
