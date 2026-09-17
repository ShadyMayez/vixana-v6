# Vixana Baseline 2.1 — Normative Clauses, Formal Invariants & Contract Registry

**Controlling Source Plan Digest:** `71f58e1a7c3a820b46bb061b4988a4340bbe69221612b87afbe4308cce3f5eb4`  
**Document Series:** `Scientific Paper Laboratory — Part 2`  
**Classification:** `NORMATIVE CLAUSE & INVARIANT REGISTRY`  

---

## 1. Complete Register of 25 Normative Spec Clauses

The normative specification (`vixana_baseline_2_1_normative_spec.md`) defines 25 immutable clauses across eight functional domains:

| Clause ID | Domain | Short Title | Governance Contract Requirement Summary |
| :--- | :--- | :--- | :--- |
| **BL21-CLAUSE-01** | Domain 1 | Authority Study Authorization | Requires signed `StudyAuthorization` token binding snapshot, commitments, permitted events, and protocol version. |
| **BL21-CLAUSE-02** | Domain 2 | Manifest Custody | Manifests registered with custodian, frozen prior to intake, persisted using atomic `x`-mode creation. |
| **BL21-CLAUSE-03** | Domain 1 | Partition Reservation Lifecycle | Enforces `UNUSED -> RESERVED -> CONSUMED_PROTECTED` and Single Active Reservation Rule per study. |
| **BL21-CLAUSE-04** | Domain 1 | Concurrent Reservation Denial | Custodian immediately rejects duplicate active reservation requests with `PartitionReservedError`. |
| **BL21-CLAUSE-05** | Domain 2 | Row Content Commitments | Benchmark data freezes 1,780 search, 445 conf, 556 terminal rows with SHA-256 row-value digests. |
| **BL21-CLAUSE-06** | Domain 2 | Pairwise Overlap Audit | Split engine executes pairwise row content hash checks; overlap raises `PartitionOverlapViolation`. |
| **BL21-CLAUSE-07** | Domain 2 | Separate Access Ledgers | Confirmation and terminal partition access recorded in separate append-only ledgers. |
| **BL21-CLAUSE-08** | Domain 3 | State Machine Topology | Typed 11-state machine topology with immediate deterministic `SEARCH_ONLY` CPU first slice. |
| **BL21-CLAUSE-09** | Domain 3 | Agent Authority Removal | Autonomous LLM agents have zero state transition or selection authority; proposals only. |
| **BL21-CLAUSE-10** | Domain 3 | Closed Trial Universe | Trial universe closed into immutable `ClosedTrialPoolRecord` containing all attempts before selection. |
| **BL21-CLAUSE-11** | Domain 3 | Deterministic Shortlist Selection | Shortlist selection executes deterministic `TOP_K_V1` (practical-tie banding, fold std dev, complexity). |
| **BL21-CLAUSE-12** | Domain 3 | Pure Finalist Selection | `select_finalist()` is a pure deterministic function; returns `NO_PROMOTION` if zero candidates pass. |
| **BL21-CLAUSE-13** | Domain 3 | Distinct `NO_PROMOTION` Outcome | `NO_PROMOTION` is a terminal selection outcome; does not restart search or map to budget stop. |
| **BL21-CLAUSE-14** | Domain 4 | Sample Std Dev Estimator | Fold sensitivity evaluated across 3 fold ledgers using sample std dev ($s$, `ddof=1`). |
| **BL21-CLAUSE-15** | Domain 4 | Preregistered Stability Catalog | Production stability checks consume preregistered threshold from `PreregisteredStabilityCatalog`. |
| **BL21-CLAUSE-16** | Domain 5 | Single Confirmation Event | Exactly one statistical confirmation evaluation per study; failure cancels terminal entitlement. |
| **BL21-CLAUSE-17** | Domain 5 | Absolute-Floor Predicate | Evaluation against preregistered absolute floor (`PASS`, `FAIL`, `INCONCLUSIVE`). |
| **BL21-CLAUSE-18** | Domain 5 | Confirmation Failure Outcome | `FAIL` or `INCONCLUSIVE` confirmation terminates study immediately via `ConfirmationFailedError` to `S_END`. |
| **BL21-CLAUSE-19** | Domain 5 | Idempotent Transaction Counters | Identical request returns stored receipt; transaction state machine tracks 4 separate counters. |
| **BL21-CLAUSE-20** | Domain 6 | Socket Process Isolation | Evaluator executes under restricted user `vixana-evaluator`, systemd socket `0660`, kernel `SO_PEERCRED`. |
| **BL21-CLAUSE-21** | Domain 6 | Composite Transaction Key | Protected evaluation transactions keyed by composite key `(study_digest, event_type)`. |
| **BL21-CLAUSE-22** | Domain 6 | RFC 8785 JCS & Ed25519 Lineage | Receipts signed via RFC 8785 JCS canonicalization, Ed25519, domain separation, prior-hash chain. |
| **BL21-CLAUSE-23** | Domain 7 | Dynamic eBPF GPU Isolation | Linux cgroup v2 eBPF (`BPF_CGROUP_DEVICE`) blocks NVIDIA device nodes for pipeline and agent slices. |
| **BL21-CLAUSE-24** | Domain 7 | Exclusive GPU Lease Broker | GPU workers launched in `vixana-gpu-worker.slice` after confirming NVML >90% VRAM headroom. |
| **BL21-CLAUSE-25** | Domain 8 | Descriptive Pilot Design | Ablation pilot frozen as descriptive paired pilot (`DETERMINISTIC_SEARCH` vs `GOVERNED_AGENT_POLICY`). |

---

## 2. Formal Invariants & Failure-State Semantic Mapping

The 25 canonical invariants (`invariants.yaml`) map every normative requirement to explicit failure states, positive test IDs, and negative test IDs:

```mermaid
classDiagram
    class InvariantRecord {
        +string id
        +string clause_id
        +string title
        +string classification
        +string[] domain_tags
        +string description
        +string enforcing_component
        +string positive_test
        +string negative_test
        +string failure_state
        +string evidence_artifact
        +string implementation_status
    }
    class FailureStateMapping {
        +INV-08 -> IllegalStateTransition
        +INV-16 -> ConfirmationFailedError
        +INV-18 -> ConfirmationFailedError
        +INV-06 -> PartitionOverlapViolation
        +INV-04 -> PartitionReservedError
    }
    InvariantRecord --> FailureStateMapping : Enforces Semantic Exception
```

### Invariant Registry (Selected Key Invariants)

- **INV-01 (Authority Token Enforcement):**
  - *Clause:* `BL21-CLAUSE-01` | *Classification:* Production
  - *Enforcing Component:* `RunStateMachine`
  - *Failure State:* `UnauthorizedRunError`
  - *Positive Test:* `TC-CONF-01` | *Negative Test:* `TC-CONF-02`
- **INV-03 (Single Active Reservation Rule):**
  - *Clause:* `BL21-CLAUSE-03` | *Classification:* Both
  - *Enforcing Component:* `PartitionCustodian`
  - *Failure State:* `PartitionReservedError`
  - *Positive Test:* `TC-RES-01` | *Negative Test:* `TC-RES-02`
- **INV-08 (Pipeline State Topology & First Slice):**
  - *Clause:* `BL21-CLAUSE-08` | *Classification:* Both
  - *Enforcing Component:* `RunStateMachine`
  - *Failure State:* `IllegalStateTransition`
  - *Positive Test:* `TC-STATE-01` | *Negative Test:* `TC-STATE-02`
- **INV-12 (Pure Finalist Selection):**
  - *Clause:* `BL21-CLAUSE-12` | *Classification:* Both
  - *Enforcing Component:* `select_finalist()`
  - *Failure State:* `FinalistSelectionError`
  - *Positive Test:* `TC-SEL-01` | *Negative Test:* `TC-SEL-02`
- **INV-16 (Single Confirmation & Entitlement Cancellation):**
  - *Clause:* `BL21-CLAUSE-16` | *Classification:* Production
  - *Enforcing Component:* `LockedConfirmationEvaluator`
  - *Failure State:* `ConfirmationFailedError`
  - *Positive Test:* `TC-EVAL-01` | *Negative Test:* `TC-EVAL-02`
- **INV-18 (Confirmation Failure Direct Transition to END):**
  - *Clause:* `BL21-CLAUSE-18` | *Classification:* Production
  - *Enforcing Component:* `RunStateMachine`
  - *Failure State:* `ConfirmationFailedError`
  - *Positive Test:* `TC-EVAL-05` | *Negative Test:* `TC-EVAL-06`
- **INV-22 (RFC 8785 JCS, Ed25519 & Terminal Lineage):**
  - *Clause:* `BL21-CLAUSE-22` | *Classification:* Both
  - *Enforcing Component:* `ProtectedTerminalEvaluator`
  - *Failure State:* `InvalidReceiptSignatureError`
  - *Positive Test:* `TC-EVAL-09` | *Negative Test:* `TC-EVAL-10`

---

## 3. Normative Schema Registry (19 Draft-07 JSON Schemas)

The 19 normative Draft-07 JSON schemas specify rigid typing and closed property rules (`additionalProperties: false`):

1. `StudyAuthorization`
2. `DatasetSnapshot`
3. `BenchmarkSnapshot`
4. `BenchmarkManifest`
5. `PartitionReservation`
6. `StateEvent`
7. `CandidateRecord`
8. `FinalistCandidate`
9. `FinalistRecipe`
10. `ArtifactBuildReceipt`
11. `ConfirmationRequest`
12. `ConfirmationReceipt`
13. `TerminalRequest`
14. `TerminalReceipt`
15. `RunModelBinding`
16. `ResearchObservation`
17. `ResearchValidationReceipt`
18. `AcceptanceBundle`
19. `PreregisteredStabilityCatalog`
