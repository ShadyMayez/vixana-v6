---
name: r0-realignment
description: "Gate R0 — reconciliation of WP0–WP3 deliverables onto the agent-first roadmap, keep/modify/retire, constant sweep"
metadata: 
  node_type: memory
  type: project
  originSessionId: cf4529d8-43be-470f-a965-57c51b53855c
---

# Gate R0 — Realignment Report (2026-08-11, read-only)

**Method: reconciled, not re-derived.** Only facts that expire under rule 0f were re-checked
against git; everything else is carried from [[wp0-audit]], [[decisions]], [[tickets]],
[[architecture-reality]], [[wp3-divergence-diff]].

## R0.1 — Expiring facts, reconciled against git ✅
| fact | memory | git | verdict |
|---|---|---|---|
| branch / HEAD | — | `main` @ `ce1bb67` | ✅ (worktree branch `claude/happy-tesla-40f7dd` remains stranded at `d0fdc8e`; all work is on `main`) |
| commits since V5 baseline | — | **71** | ✅ |
| pack digest | `30ac9bb7` | `30ac9bb7` | ⛔ **RETRACTED 2026-08-11 — FALSE PASS.** Both sides of this comparison were **memory**. The archive on disk is `9bca4682` and `30ac9bb7` was never built. Rule 0 exactly: the success condition was satisfiable without the archive existing. Compare a digest against **bytes**, never against the number you wrote down. → **T-028** |
| pack files tracked | 14 non-manifest of 15 | 14 of 15 | ✅ |
| gate baseline | 14 | 14 lines, gate 14F/839P identical | ✅ |

## R0.2 — Deliverables mapped onto the agent-first roadmap
| built | agent-first role | keep / modify / retire |
|---|---|---|
| WP0 pack + validator (5 amendments) | **authority plane contract** | **KEEP** |
| Runtime conformance gate + two-part deferral | **the mechanism that keeps spec and runtime honest as agents churn the runtime** | **KEEP — load-bearing** |
| Ed25519 signing, JCS canonicalization | authority plane | **KEEP** |
| Custody (`StudyAuthorization`, reservations, `BIND_*`) | authority plane | **KEEP**, still **test-only** — pipeline bypasses it ([[wp2-divergence-diff]]) |
| `RunStateMachine`, 16 states | authority plane | **KEEP** |
| Confirmation event + outcome-as-value | authority plane | **KEEP** |
| `LiveRunState` derived | actuator/telemetry | **KEEP** |
| Stage 0 intake detector | validator | **MODIFY** → agentic Stage 0 (last in sequence) |
| V5 pipeline | **control arm / fallback** | **KEEP, demote** — no longer the primary path |
| V4, legacy linear, Brain V2 | ungoverned | **RETIRE or gate** — see T-024/T-013 |
| 7 independent attack suites | verification | **KEEP**, extend to agent boundary |
| `target_metric` confirmation floor | — | **RETIRE** → T-018, blocks dataset independence |

## R0.3 — Dataset-specific constant sweep ✅ **cleaner than expected**
Run as an **AST detector**, not recall (rules 0ae/0ai).

- **Row-count constants (2781/1780/445/556/696/1803) in `backend/`: ZERO.** The split arithmetic
  lives in data, not code.
- **Titanic-specific strings: 0 real.** Three matches, all false positives — two are the English
  word "survived" in log messages; `target_guard.py:10` `"survived"` is one of **ten generic
  classification hints** (`drafted`, `churned`, `fraud`, …), a heuristic vocabulary, not coupling.
- **Hardcoded `target_metric`: 4** — `regression/run_suite.py:74` = 0.75, and
  `run_live_v5_run{1,2,3}.py:32` = **0.90**. These are entry-point scripts, not library code.

> **Dataset independence is not blocked by embedded constants. It is blocked by T-018 alone** —
> confirmation comparing against `target_metric`. That is a one-predicate fix with a spec question
> attached (preregistered absolute floor), not a sweep.

## R0.4 — ADR
`docs/architecture/ADR-001-agent-first-architecture.md` — agents = reasoning plane, deterministic
services = authority plane; carries the advisory-boundary ceiling as a standing consequence.

## Sequence (owner-set)
**T-024 → WP3 step 5 → T-018 → agent kernel + prompt registry (mock adapters first) → evidence
retrieval / memory separation → supervisor + bounded reasoning controller → agentic Stage 0.**

## Standing ceilings that bound every claim from here
1. **Advisory boundary** — agents can sign; nothing rejects them ([[wp0-audit]], A2/C2b, WP7).
2. **Three of four pipelines complete with no confirmation** — nameable since
   `WP0-AMEND-UNGOVERNED-001`, still unwired until T-024.
3. **T-018** — confirmation compares against the wrong thing.
4. **Custody is test-only** — the pipeline bypasses it.
