# Tickets from the first real production run (2026-08-15)

Run: `backend/run_v5_production.py`, 1460.8s, `passed_line_230: true`, no pytest.
Log `/tmp/v5_prod.log`; artifacts `/tmp/v5_production_run/`. Split hash `9440960189ca`.

---

## T-1 — P1 failed, in a distinguishable direction

Pre-registered at `3521d05` **before the run existed**: confirmation would fail against
`target_metric=0.90` with `CONFIRMATION_FLOOR_NOT_MET` — T-018 firing.

**Observed:** `CONFIRMATION_UNCOMPUTABLE`. The exception type landed; the reason did not.

⛔ **Recorded as a FAILED prediction.** The T-018 observation in B-1 is only claimable because
the prediction was specific enough to be wrong in a distinguishable way. A prediction that fails
this way is worth more than one that lands.

---

## T-2 — EIGHTH declaration-vs-reality instance, and it is auditor-facing

`v5_pipeline.py:1368` logs:

```
[V5 Holdout Validation] Evaluated touchless holdout accuracy: 0.8292
```

The call site is `v5_pipeline.py:1386` — `self._evaluate_holdout(result, df_confirmation,
target_col)`. **It is the CONFIRMATION partition.** The terminal partition was correctly
prohibited (`s_confirmation → s_end`, "terminal partition prohibited").

⛔ **The evaluation is correct, which is exactly what makes the log line dangerous rather than
merely wrong.** An auditor reading run logs — in a system whose entire claim is attributable
evidence — sees "touchless holdout" evidence that was never produced.

---

## T-3 — Stage 4 CodeLab is INERT

All 8 iterations rejected: `Candidate 'node_N' rejected by AST validator: Code body is empty`,
each preceded by `OllamaBrain structured circuit is open; using deterministic fallback`.

It **executed, consumed its budget, and promoted nothing**. Every log line about it reads like
activity.

⛔ **INERT is a fourth Stage-A category**, alongside live / dormant / unreachable. It is likely
the most expensive and the hardest to see, because it is invisible to both a coverage trace
(it ran) and a caller graph (it is reachable).

---

## T-4 — measured numbers, with provenance

| quantity | value | partition | source |
|---|---|---|---|
| raw pre-transform floor | **0.6809 ± 0.0009** | search (1780) | `[Feasibility Probe]`, log line 9 |
| confirmation score | **0.8292** | confirmation (445) | `_evaluate_holdout` via line 1386 |
| terminal | **never evaluated** | — | state machine prohibited it |
| tau optimisation | 0.8006 → **0.8017** (+0.0011) | — | `[VixanaEnsembleSelector]` |

⛔ **A Stage E component measured before Stage E opened:** threshold optimisation buys **0.0011**
against a floor-to-confirmation span of **0.1483**. **Calibration is not where the accuracy is.**

⛔ Not comparable to V-6's 0.6240 — different partition, split and metric basis.

---

## Note for Stage A when it resumes

The coverage trace will observe the run **as it actually completes** — confirmation reached and
INCONCLUSIVE. Everything downstream of a PASS verdict will therefore register as never-entered.

⛔ **That is UNREACHED-ON-THIS-PATH, not DORMANT**, and must be classified separately or it will
inflate the dormant set with code that a passing confirmation would have exercised. Given B-1, no
production run can currently produce a PASS, so that boundary is not observable at all until B-1
is resolved.
