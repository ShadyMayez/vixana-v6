# Stage A — the downstream-of-PASS trace

**Subject:** the real confirmation PASS produced by the acceptance run at `dbe036e`.
**Method:** persisted runtime evidence + byte-level call sites. Names, comments and log
wording are not treated as proof of wiring anywhere below.
**Scope:** trace only. No V-6 confirmation, no terminal cohort reserved, no protected data.

## The trace

| # | site | evidence | classification |
|---|---|---|---|
| 1 | `evaluate_confirmation` returns `PASS` | `production_run_outcome.json` status COMPLETED; no failure receipt | **live-and-reachable** |
| 2 | `record_confirmation("PASS")` (`run_state.py`) | validates the enum, sets `_confirmation_outcome` **in memory only** | **live-and-reachable** |
| 3 | `self.confirmation_outcome = outcome` (`v5_pipeline.py:1556`) | instance attribute | **live-and-reachable** |
| 4 | `transition(S_TERMINAL_ELIGIBLE)` | `state_transitions.jsonl` line carries `"confirmation_outcome": "PASS"` | **live-and-reachable** |
| 5 | **custody confirmation receipt for PASS** | `issue_confirmation_receipt` called at `v5_pipeline.py:1485` ONLY, inside `_confirmation_failure_receipt`, itself called only when `outcome != "PASS"` | ⛔ **unwired/dead on the PASS path** |
| 6a | `decline_terminal_audit` branch | reached this run; `record_evaluation` never fired | **live-and-reachable** |
| 6b | `_terminal_audit_and_export` | gated by `confirmation_outcome != "PASS"` raise (`:1659`) | **live-but-blocked** (declined by config this run) |
| 7 | `main.py:2053` `confirmation_outcome != "PASS"` | production consumer of the verdict | **live-and-reachable** |
| 8 | `main.py:2083+` PASS branch | reads `val_score`, `model`, `metric_name`, `metrics` | **live-but-blocked on the decline path** — see A-3 |
| 9 | `orchestration/run_state.py:156` `COMPLETED if confirmation_outcome == "PASS"` | projection to run stage | **live-and-reachable** |
| 10 | `main.py:554,558` machine → API state | `confirmation_outcome` surfaced to callers | **display-only** |

## ⛔ The first reachable boundary after PASS that lacks coverage

> **Site 5 — a PASS issues no custody confirmation receipt.**

It is the **first** site after the verdict where the chain stops, and it is the one that
matters most, because of what it is asymmetric with:

```
outcome != PASS  ->  _confirmation_failure_receipt()
                 ->  CustodyBoundary.issue_confirmation_receipt()
                 ->  ConfirmationFailureReceipt.issue()
                 ->  confirmation_failure_receipt.json   (SIGNED, on disk)

outcome == PASS  ->  record_confirmation()   (in-memory attribute)
                 ->  transition()            (one jsonl line)
```

**The verdict that AUTHORISES protected terminal access is the one with no signed
evidence.** A failure is cryptographically receipted; a success is a log line with the
same durability and tamper-resistance as any other log line.

⛔ **The capability exists and is not missing.** `issue_confirmation_receipt(...,
outcome="PASS")` works and is unit-tested at
`tests/backend/test_confirmation_outcomes.py:88`. **Its only invoker is a test** — the
exact shape `docs/standing_satisfier_detector.py` was built to find, and the detector's
config axis does not reach it because this is a call site, not a config key.

## Two further findings, both on the actual downstream-of-PASS path

**A-3 — the decline dict is unreadable by the production consumer.** `main.py`'s PASS
branch reads `val_score`, `model`, `metric_name`, `metrics`; the decline return provides
none of them. A PASS-but-declined run reaching `main.py` records
`status="completed"` with `best_score=0.0` — **a completed run reporting no score.**

This is my own defect, introduced with the decline flag. It is currently only reachable
from `run_v5_production.py`, but `main.py` builds its config from
`load_swarm_config()["scientific_loop"]`, so a `decline_terminal_audit` key in swarm
config reaches it. **The path is not closed.**

**A-4 — the decline path has zero test coverage.** No file under `tests/` mentions
`decline_terminal_audit`. It gates access to a one-shot, non-recoverable protected
resource and is verified by exactly one production run.

## Backlog — NOT folded into this package

The trace did **not** put any of these on the downstream-of-PASS path, so they stay
separate: S-1 (key creation is a default not a boundary), S-2
(`sentence_transformers` absent and unobservable), S-3 (model routing overhead), T-2
(the "touchless holdout" log line, which is upstream of the verdict), T-3 (Stage 4
CodeLab inert, upstream), and the 17 untriaged satisfier candidates.

⛔ T-2 is worth one line because it is adjacent and tempting to fold in: it mislabels the
**confirmation** evaluation as "touchless holdout" in the log. That is a reporting defect
one step BEFORE the verdict, not a downstream consumer, and it does not belong here.
