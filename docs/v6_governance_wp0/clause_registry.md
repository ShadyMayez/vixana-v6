# Vixana Baseline 2.1 — Stable Clause Registry & Index

**Controlling Plan Digest:** `71f58e1a7c3a820b46bb061b4988a4340bbe69221612b87afbe4308cce3f5eb4`  

---

| Clause ID | Domain Title | Short Summary |
|---|---|---|
| `BL21-CLAUSE-01` | Domain 1 — Authority | Authority-issued signed study authorization token required. |
| `BL21-CLAUSE-02` | Domain 1 — Manifest | Benchmark manifest registered & frozen with atomic creation. |
| `BL21-CLAUSE-03` | Domain 1 — Partition | Atomic reservation lifecycle (`UNUSED -> RESERVED -> CONSUMED`). |
| `BL21-CLAUSE-04` | Domain 1 — Concurrency | Immediate rejection of duplicate active partition reservations. |
| `BL21-CLAUSE-05` | Domain 2 — Commitments | Frozen 1,780 search, 445 conf, 556 terminal row content digests. |
| `BL21-CLAUSE-06` | Domain 2 — Overlap | Pairwise row content overlap check aborts on any collision. |
| `BL21-CLAUSE-07` | Domain 2 — Ledgers | Separate append-only access ledgers for conf vs holdout partitions. |
| `BL21-CLAUSE-08` | Domain 3 — Topology | Enforce legal pipeline state machine transitions (`S_INTAKE` .. `S_END`). |
| `BL21-CLAUSE-09` | Domain 3 — Agent Authority | LLM agents stripped of stopping/selection authority (proposal only). |
| `BL21-CLAUSE-10` | Domain 3 — Trial Pool | Trial universe closed into `ClosedTrialPoolRecord` before gate. |
| `BL21-CLAUSE-11` | Domain 3 — Shortlist | Shortlist selection via deterministic `TOP_K_V1` algorithm. |
| `BL21-CLAUSE-12` | Domain 3 — Finalist | Pure deterministic `select_finalist()` emitting winner or `NO_PROMOTION`. |
| `BL21-CLAUSE-13` | Domain 3 — Outcome | `NO_PROMOTION` is a distinct terminal selection outcome. |
| `BL21-CLAUSE-14` | Domain 4 — Stability | Sample standard deviation estimator ($s$, `ddof=1`) across 3 fold ledgers. |
| `BL21-CLAUSE-15` | Domain 4 — Preregistration | Grounded preregistered stability threshold from pilot catalog. |
| `BL21-CLAUSE-16` | Domain 5 — Single Event | Exactly ONE statistical confirmation evaluation event per study. |
| `BL21-CLAUSE-17` | Domain 5 — Absolute Floor | Confirmation evaluated strictly against absolute-floor predicate. |
| `BL21-CLAUSE-18` | Domain 5 — Failure Term | Confirmation `FAIL` or `INCONCLUSIVE` terminates study immediately. |
| `BL21-CLAUSE-19` | Domain 5 — Idempotency | Identical evaluation request returns stored receipt without rescoring. |
| `BL21-CLAUSE-20` | Domain 6 — Evaluator OS | Restricted OS user/container boundary, socket `0660`, dir `0710`. |
| `BL21-CLAUSE-21` | Domain 6 — Composite Key | Composite primary key `(study_digest, event_type)` for transactions. |
| `BL21-CLAUSE-22` | Domain 6 — Cryptography | Evaluator-signed receipts with monotonic counter and hash lineage. |
| `BL21-CLAUSE-23` | Domain 7 — Hardware | Cgroup device isolation denying GPU access to pipeline/agents. |
| `BL21-CLAUSE-24` | Domain 7 — Broker | `ExclusiveGPULeaseBroker` managing allocations via pid locks & NVML. |
| `BL21-CLAUSE-25` | Domain 8 — Ablation | Preregistered descriptive paired pilot (`DETERMINISTIC` vs `AGENT`). |
| `BL21-CLAUSE-26` | Amendment — Binding Custody | One-time `BIND_FINALIST` / `BIND_TERMINAL_ARTIFACT` transitions on an existing authorization; identical retries idempotent, distinct retries fail closed, and terminal binding requires verified `PASS`. |
| `BL21-CLAUSE-27` | Amendment — Outcome States | Distinct failed/cancelled/blocked terminal outcomes and constrained review suspension/resume. |

## Amendment Record

| Amendment ID | Change | Reason |
|---|---|---|
| `WP0-AMEND-BIND-001` | Added `BL21-CLAUSE-26` and its binding-transition custody controls. | The control was absent from the frozen WP0 pack. |
| `WP0-AMEND-STATES-001` | Added `BL21-CLAUSE-27`, `S_FAILED`, `S_CANCELLED`, `S_BLOCKED`, and `S_PAUSED_FOR_REVIEW` with terminality, reason-code, and constrained-suspension controls. | The frozen pack represented only budget exhaustion, which would falsify evidence for failed, cancelled, blocked, or paused-for-review production outcomes. |
| `WP0-AMEND-UNGOVERNED-001` | Added `BL21-CLAUSE-28` and the terminal state `S_END_UNGOVERNED`, disjoint from `S_END`, with a non-comparability control on its evidence. | Three of four implemented pipelines complete with no confirmation event and could only be represented by borrowing `S_END` (asserting a PASS that never happened) or `S_FAILED` (denying a success that did). |
