# Vixana Baseline 2.1 — Normative Architecture Specification

**Controlling Source Plan Digest:** `71f58e1a7c3a820b46bb061b4988a4340bbe69221612b87afbe4308cce3f5eb4`  
**Specification Version:** `Vixana Baseline 2.1 (Candidate for Freeze Normative Spec)`  
**Status:** `NORMATIVE SPECIFICATION (WP0 DOCUMENTATION — CANDIDATE FOR FREEZE)`  

---

## 1. Domain 1 — Authority, Authorization & Benchmark Custody

### BL21-CLAUSE-01: Authority-Issued Study Authorization & Atomic Reservation
Every pipeline run SHALL require a cryptographically signed `StudyAuthorization` token issued atomically by the system authority prior to initialization. The caller CANNOT issue, clone, rename, or substitute an entitlement. The token MUST explicitly bind:
- Registered benchmark snapshot digest (`dataset_snapshot_digest`)
- Cryptographic partition commitments (`partition_commitments` with search_partition_digest, confirmation_partition_digest, terminal_partition_digest, and 1780 search, 445 conf, 556 terminal row counts)
- Benchmark protocol digest (`benchmark_protocol_digest`)
- Permitted protected events (`permitted_events`: `["CONFIRMATION_EVAL", "TERMINAL_EVAL"]`, with `minItems: 2`, `maxItems: 2`, `uniqueItems: true`)
- Immutable study lineage digest (`immutable_lineage_digest`)
- Protocol version (`protocol_version: "2.1.0"`) and expiration timestamp
- Caller permissions (`caller_permissions`) and contingent terminal entitlement (`contingent_terminal_entitlement: true`)

### BL21-CLAUSE-02: Benchmark Manifest Custody
The `BenchmarkManifest` SHALL be registered with the central custodian and frozen prior to run intake. Manifest files MUST be persisted using atomic `x`-mode creation to prevent overwrites. Any modification to manifest parameters MUST produce a distinct `manifest_id` and SHA-256 digest.

### BL21-CLAUSE-03: Complete Partition Reservation Lifecycle & Single Active Reservation
Partitions SHALL transition through an explicit atomic lifecycle bound to `(study_digest, event_type)`:
`UNUSED -> RESERVED(study_digest, event_type) -> CONSUMED_PROTECTED`
Additional governance state transitions:
- `RELEASED_UNTOUCHED`: Custodian-only release of an untouched reservation if confirmation/terminal evaluation is canceled prior to access.
- `RECLASSIFIED_TO_DEVELOPMENT`: Irreversible independence waiver moving a partition to development data upon explicit signed authority reclassification.
Single Active Reservation Rule: Across a study universe, there SHALL NEVER be more than ONE reservation in state `RESERVED` for the same `study_digest` at any given time, regardless of reservation ID or event type.

### BL21-CLAUSE-04: Concurrent Reservation & Single-Entitlement Denial
If a requested partition is currently in state `RESERVED` or `CONSUMED_PROTECTED`, the custodian SHALL immediately reject duplicate reservation requests with `PartitionReservedError`. Attempting to request multiple active reservations for a single study MUST be rejected.

---

## 2. Domain 2 — Dataset Partitioning & Content Commitments

### BL21-CLAUSE-05: Canonical Row-Content Commitments
For the registered Vixana benchmark dataset, the pipeline SHALL freeze exactly 1,780 search, 445 confirmation, and 556 terminal rows. Partition identity MUST bind dataset snapshot, row index, role, and SHA-256 row content digest (`SHA256(row_values)`). A hash of row IDs alone is non-compliant.

### BL21-CLAUSE-06: Pairwise Overlap & Content Tamper Audit
The split engine SHALL perform pairwise row content hash checks across search, confirmation, and holdout partitions. Any subset, superset, or partial overlap across partitions SHALL raise `PartitionOverlapViolation` and abort run intake.

### BL21-CLAUSE-07: Separate Partition-Use Ledgers
Access to confirmation rows and terminal holdout rows MUST be recorded in separate, append-only access ledgers (`ConfirmationAccessLedger` and `TerminalAccessLedger`).

---

## 3. Domain 3 — State Machine Topology & Deterministic Gate

### BL21-CLAUSE-08: Legal Pipeline State Topology & SEARCH_ONLY Deterministic First Slice
The pipeline SHALL enforce legal state transitions using a typed `RunStateMachine`:
`S_INTAKE -> S_SEARCH -> S_STABILITY_CHECK -> S_FINALIST_SELECT -> S_FINALIST_FROZEN -> S_CONFIRMATION -> S_TERMINAL_ELIGIBLE -> S_TERMINAL_EVAL -> S_REPORT_FROZEN -> S_END`
Immediately upon transition into `S_SEARCH` (transition `S_INTAKE -> S_SEARCH`), the pipeline MUST execute an initial deterministic CPU-only `SEARCH_ONLY` first slice before enabling agent proposal generation.
Error or budget exhaustion paths MUST transition explicitly to `S_STOP_BUDGET` or `S_END`.

### BL21-CLAUSE-09: Removal of Indirect Agent Authority
LLM agents (including `GodSupervisor`, `Stage1DataCouncil`, `Stage2ModelCouncil`) SHALL have ZERO authority over loop stopping, state transitions, or finalist selection. Agent outputs MUST be strictly scoped as unverified proposals (`FeatureCandidate`, `ResearchQuery`).

### BL21-CLAUSE-10: Closed Trial Universe
Before finalist selection, the trial universe MUST be closed into an immutable `ClosedTrialPoolRecord` containing all completed, failed, timed-out, and quarantined attempts (`CandidateRecord`).

### BL21-CLAUSE-11: Deterministic Shortlist Selection (`TOP_K_V1`)
Shortlist selection MUST execute the deterministic `TOP_K_V1` algorithm:
1. Filter candidates passing Stage 5a mismatch audit.
2. Group candidates within `min_practical_delta` practical-tie bands based on normalized metric score.
3. Order candidates within tie bands by lowest fold standard deviation, then lowest complexity proxy, then candidate hash.

### BL21-CLAUSE-12: Pure Deterministic Finalist Selection (`select_finalist`)
`select_finalist()` MUST be a pure deterministic function consuming the `ClosedTrialPoolRecord` and manifest thresholds. If zero candidates satisfy all multi-criteria gates, `select_finalist()` MUST return `NO_PROMOTION`.

### BL21-CLAUSE-13: Distinct `NO_PROMOTION` Outcome
`NO_PROMOTION` is a terminal search selection outcome for that closed study universe. It SHALL NOT automatically restart search, return to hypothesis revision, or map to budget exhaustion (`S_STOP_BUDGET`).

---

## 4. Domain 4 — Stability Metric & Standard Deviation Estimator

### BL21-CLAUSE-14: Sample Standard Deviation Estimator
Fold sensitivity MUST be evaluated across exactly three fold ledgers (canonical fold ledger plus two alternate fold ledgers) using sample standard deviation with `ddof=1`:
$$s = \sqrt{\frac{1}{N-1}\sum_{i=1}^N (x_i - \bar{x})^2}$$
The standard deviation calculation MUST NOT be labeled or calculated as variance.

### BL21-CLAUSE-15: Grounded Preregistered Stability Threshold
Production stability checks MUST consume a preregistered stability threshold from `PreregisteredStabilityCatalog` corresponding to the manifest's primary metric. Using arbitrary default thresholds (e.g. `0.05`) without pilot evidence in production is PROHIBITED.

---

## 5. Domain 5 — Confirmation & Evaluation Boundary

### BL21-CLAUSE-16: Single Statistical Confirmation Event & Entitlement Cancellation
Each authorized study receives exactly ONE statistical confirmation evaluation event (`CONFIRMATION_EVAL`). An infrastructure retry before a statistical outcome is committed SHALL NOT increment the statistical event counter. If confirmation returns `FAIL` or `INCONCLUSIVE`, the contingent terminal entitlement is IMMEDIATELY CANCELED.

### BL21-CLAUSE-17: Preregistered Absolute-Floor Confirmation Predicate
The first production implementation SHALL evaluate confirmation strictly against a preregistered absolute-floor contract:
- `INCONCLUSIVE`: prediction evidence is missing, malformed, non-finite, or uncomputable. Requires `inconclusive_reason`; score may be null.
- `FAIL`: authoritative constraint fails computation. Requires finite `confirmation_score`.
- `PASS`: all required constraints pass AND `normalized(score) + comparison_tolerance >= normalized(absolute_floor) + minimum_meaningful_margin`. Requires finite `confirmation_score`.
- `FAIL`: otherwise.

### BL21-CLAUSE-18: Terminal Study Outcome on Confirmation Failure
If confirmation returns `FAIL` or `INCONCLUSIVE`, the study SHALL terminate immediately via `ConfirmationFailedError` / `ConfirmationFailureReceipt` directly to `S_END`. Confirmation failure MUST NOT be treated as search budget exhaustion (`S_STOP_BUDGET`).

### BL21-CLAUSE-19: Idempotent Transaction Retrieval & Counters State Machine
An identical confirmation or terminal request MUST return the stored receipt from the database transaction without re-scoring rows. The evaluator transaction state machine SHALL maintain separate, immutable counters:
- `inference_counter`: Number of model execution passes.
- `prediction_counter`: Number of prediction array writes.
- `scoring_counter`: Monotonic count of statistical scoring events.
- `receipt_counter`: Monotonic count of issued signed receipts.

---

## 6. Domain 6 — Protected Evaluator & Process Isolation

### BL21-CLAUSE-20: Evaluator Isolation Boundary & Systemd Socket Provisioning
The terminal (`TERMINAL_EVAL`) and confirmation (`CONFIRMATION_EVAL`) evaluator MUST execute within a restricted execution space featuring:
- Separate restricted OS user identity (`vixana-evaluator`) or container boundary
- Protected holdout label custody (denied to main pipeline and agents)
- Evaluator signing key and secret isolation (`chmod 400`)
- Unix domain socket transport path at `/run/vixana/evaluator/evaluator.sock` with systemd `RuntimeDirectory=vixana/evaluator` (`RuntimeDirectoryMode=0710`) and socket unit `vixana-evaluator.socket`:
  - `SocketUser=vixana-evaluator`, `SocketGroup=vixana-pipeline-group`
  - `SocketMode=0660`, `DirectoryMode=0710`
  - Evaluator kernel peer-credential authorization: The evaluator application inspects caller UID credentials provided by the Linux kernel via `SO_PEERCRED` and explicitly rejects/closes connections where calling UID != `vixana-pipeline` (`1001`).
- Evaluator-owned safe model loading adapters (zero unpickling of arbitrary pipeline objects)
- Confinement of predictions to evaluator memory (only scalar metrics returned)

### BL21-CLAUSE-21: Composite Transaction Key
Protected evaluation transactions MUST be keyed by composite primary key `(study_digest, event_type)`.

### BL21-CLAUSE-22: RFC 8785 / JCS Canonical Serialization, Ed25519 Signatures & End-to-End Entitlement Lineage (WP0 Exit Requirement)
Canonical identity and RFC 8785 canonicalization are WP0 exit requirements, moved from WP1 because WP0's own validator previously depended on a non-hermetic canonicalizer. The canonicalizer MUST be the vetted `rfc8785==0.1.4` implementation; its embedded RFC 8785 Appendix B vectors are the authority, not the library's own test suite.
All confirmation and terminal receipts MUST be signed with the evaluator's private key using Ed25519 asymmetric signatures (`Ed25519PrivateKey.sign()`) verified against public keys loaded via `evaluator_key_id`.
Normative Receipt Verification Standard (RFC 8785 / JCS):
1. I-JSON & RFC 8785 / JCS Canonicalization: Exclude `evaluator_signature`. Input MUST be parsed using a strict JSON loader that rejects duplicate property names (top-level or nested). Canonicalize payload using RFC 8785 JSON Canonicalization Scheme:
   - Sort dictionary keys strictly by UTF-16 code units (`key.encode('utf-16be')`).
   - Format numbers under RFC 8785 / IEEE-754 (`-0.0` -> `0`, `1e-6` -> `0.000001`, `1.2345678901234568e20` -> `123456789012345680000`), rejecting non-finite values (`NaN`, `Infinity`, `-Infinity`) and Python integers outside the interoperable safe-integer domain (including `9007199254740993`).
   - Strip unneeded whitespace (`separators=(',', ':')`).
   - Escape control characters, backslashes, and quotes strictly per JCS, rejecting lone surrogates (`U+D800` through `U+DFFF`).
   - Encode output as UTF-8 bytes.
   - Every timestamp is an integer count of milliseconds since the Unix epoch (for example `1700000000000`); float seconds and nanosecond-scale values are invalid.
2. Domain Separation Prefix: Prepend domain separation string `vixana_evaluator_v2.1_receipt:`.
3. Cryptographic Signature Verification: Sign and verify `vixana_evaluator_v2.1_receipt:<JCS_bytes>` using Ed25519.
4. Hash Lineage & Prior Chain: Compute `receipt_hash = SHA256(canonical_bytes_without_signature_and_hash)` and verify `prior_receipt_hash` matches the preceding receipt in the study ledger chain.
5. End-to-End Integrated Entitlement Path: `TerminalRequest` processing MUST verify the persisted `ConfirmationReceipt` signature, trusted key, receipt hash, prior-hash-chain link, partition reservation state, and `PASS` outcome in the evaluator database before granting terminal evaluation access.

---

## 7. Domain 7 — Hardware & Resource Management

### BL21-CLAUSE-23: Enforced Dynamic GPU Device Discovery & eBPF Isolation Policy
Linux cgroup v2 device eBPF rules (`cgroup2` controller denying discovered host NVIDIA device major/minor nodes via `BPF_CGROUP_DEVICE`) MUST strictly deny GPU device node access to main pipeline processes, Stage 1/2 models, LLM agents, and local LLMs.
The fail-closed dynamic device discovery protocol SHALL:
1. Interrogate host `/dev/` nodes at runtime via `stat()` to resolve active major/minor device numbers for `/dev/nvidia*`, `/dev/nvidiactl`, `/dev/nvidia-uvm`, `/dev/dri/*`, `/dev/nvidia-caps/*`.
2. Attach fail-closed eBPF program (`BPF_CGROUP_DEVICE`) to `vixana-pipeline.slice` and `vixana-agent.slice` cgroup v2 Unified Hierarchy mounts denying read, write, mmap, ioctl-capable open, and device node creation (`BPF_DEVT_CHAR`, `BPF_DEVT_BLOCK`).
3. Perform startup verification by attempting read, write, and ioctl operations from a spawned probe process inside the cgroup; any non-denied access causes immediate startup abort before untrusted processes execute.
4. An inotify watch on `/dev/` triggers immediate eBPF rule re-evaluation and probe re-verification if new device nodes appear.
5. Dedicated GPU workers execute exclusively inside `vixana-gpu-worker.slice` which has explicit device allowance.

### BL21-CLAUSE-24: Exclusive GPU Lease Broker & Worker Launcher
`ExclusiveGPULeaseBroker` MUST manage GPU allocations by launching dedicated GPU worker processes inside the permitted `vixana-gpu-worker.slice` cgroup eBPF container ONLY after confirming NVML >90% VRAM headroom and acquiring an exclusive process lock.

---

## 8. Domain 8 — Scientific Ablation & Governance Experiments

### BL21-CLAUSE-25: Failure-Aware Fixed-Budget Descriptive Pilot
The initial governance ablation experiment MUST be frozen as a fixed-budget descriptive paired pilot comparing `DETERMINISTIC_SEARCH` vs `GOVERNED_AGENT_POLICY` across fixed corpora, paired seeds, counterbalanced arm order, intention-to-run ledgers, and zero confirmation/terminal partition usage. Inferential superiority claims are PROHIBITED without separate preregistration.

---

## 9. Amendment — One-Time Binding Custody

### BL21-CLAUSE-26: One-Time Binding Transitions

`BIND_FINALIST` and `BIND_TERMINAL_ARTIFACT` are one-time state transitions on an EXISTING `StudyAuthorization`. Neither creates, extends, or substitutes an entitlement.
Each MUST be idempotent-on-identical-retry and MUST fail closed on a second DISTINCT invocation for the same `(study_digest, event_type)`.
`BIND_TERMINAL_ARTIFACT` MUST be refused unless a `ConfirmationReceipt` exists whose `outcome` is exactly `PASS` and which verifies against the trusted key registry.
A confirmation outcome of `FAIL` or `INCONCLUSIVE` does NOT satisfy this precondition. Absence of an outcome does not satisfy it. Only `PASS` satisfies it. Any other value, including an unrecognised one, MUST fail closed.

### Amendment Record — `WP0-AMEND-BIND-001`

This amendment adds `BL21-CLAUSE-26`, its two binding transitions, invariant, tests, closure row, and acceptance evidence because the custody control was absent from the frozen WP0 pack. It is a contract-completeness correction; it does not create, extend, or substitute an entitlement.

---

## 10. Amendment — Terminal Outcome States and Suspension

### BL21-CLAUSE-27: Terminal Outcome States and Suspension

`S_FAILED`, `S_CANCELLED` and `S_BLOCKED` are terminal states with **no outgoing transitions**. Each MUST carry a distinct reason code, so the evidence package records *which* ending occurred rather than merely that one did. `S_STOP_BUDGET` retains its existing meaning — budget exhausted — and MUST NOT be used for any of the three.

`S_PAUSED_FOR_REVIEW` is a **suspension, not a terminal state**. It may be entered from any non-terminal state and, on resume, re-enters `S_SEARCH`. A run in `S_PAUSED_FOR_REVIEW` MUST NOT transition to `S_TERMINAL_ELIGIBLE` or `S_TERMINAL_EVAL` without first passing through `S_CONFIRMATION`.

Suspension MUST record the state it was entered from. Resume into `S_SEARCH` is legal only when the pre-suspension state was itself one from which `S_SEARCH` is reachable. Otherwise suspension becomes a universal teleport: pausing from `S_FINALIST_FROZEN` and resuming into `S_SEARCH` would silently undo the finalist freeze by a UI action.

### Amendment Record — `WP0-AMEND-STATES-001`

This amendment adds `BL21-CLAUSE-27`, four distinct operational outcome states, their state-machine controls, invariant, tests, closure row, and acceptance evidence. The frozen WP0 pack could express budget exhaustion but not failed, cancelled, blocked, or review suspension without falsifying the evidence package; this is a contract-completeness correction and does not alter an existing state meaning or transition.
### BL21-CLAUSE-28: Ungoverned Completion

A pipeline that has **no confirmation event** MUST NOT reach `S_END`.

`S_END` is defined downstream of `S_CONFIRMATION`. A pipeline that completes without confirming has, by construction, no PASS to record; routing it to `S_END` asserts a confirmation that never occurred. That assertion is invisible in the evidence package afterwards, because `S_END` is the outcome a legitimate run also reaches.

`S_END_UNGOVERNED` is a **terminal state with no outgoing transitions**, carrying a distinct reason code, and denotes: *this run completed on its own terms and carries no confirmation guarantee.* It is not a failure. `S_FAILED` MUST NOT be used for a run that completed successfully without confirmation, as that misrepresents the outcome in the opposite direction.

`S_END_UNGOVERNED` MUST NOT be reachable from `S_CONFIRMATION`. A run that reached confirmation has a governed outcome available to it — `S_TERMINAL_ELIGIBLE` on PASS, `S_END` on FAIL or INCONCLUSIVE — and MUST use it. The two terminal vocabularies are disjoint by construction, not by convention.

**Evidence bearing `S_END_UNGOVERNED` MUST NOT be compared against evidence bearing `S_END`.** Scores, metrics, rankings and manifests from an ungoverned completion MUST NOT be presented alongside, ranked against, or aggregated with those from a governed one. Without this, the two produce comparable-looking artefacts and the attribution problem reappears one layer up: a reader cannot tell whether a number survived a confirmation gate or merely never met one. This is the same defect as a partition that is committed and never evaluated — the artefact records the preparation, not the exercise.

This clause is **declaratory of existing behaviour, not a restriction of it**. Three of the four implemented pipelines already complete without any confirmation event. The clause does not remove that capability; it makes it nameable, so that the ungoverned surface is visible in the state machine rather than tracked in a ticket.

### Amendment Record — `WP0-AMEND-UNGOVERNED-001`

This amendment adds `BL21-CLAUSE-28`, the terminal state `S_END_UNGOVERNED`, its state-machine controls, invariant, tests, closure row, and acceptance evidence. The frozen pack could express a governed completion but had no vocabulary for an ungoverned one, so the three pipelines lacking a confirmation event could only be represented by borrowing `S_END` — asserting a PASS that never happened — or `S_FAILED` — denying a success that did. This is a contract-completeness correction; it does not alter an existing state meaning or transition, and adds no edge to or from any state other than the new one.

**Runtime obligation (BL21-CLAUSE-01 / rule 0p).** `S_END_UNGOVERNED` has no runtime implementation at the time of this amendment; the obligation is owned by ticket **T-024**. The conformance gate MUST assert this as a **two-part condition** — that the state is unreachable in the runtime **and** that T-024 is open — so that closing T-024 without making the state reachable **fails the gate**. A deferral asserted only as "a ticket exists" has no failure mode and can be satisfied indefinitely by the ticket continuing to exist; `BL21-CLAUSE-27`'s constrained-resume requirement was deferred in that weaker form and remains unread by production two packages later.

