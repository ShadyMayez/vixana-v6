# Vixana Baseline 2.1 — Acceptance Evidence Matrix

**Controlling Plan Digest:** `71f58e1a7c3a820b46bb061b4988a4340bbe69221612b87afbe4308cce3f5eb4`  
**Audited Input Specifications:**  
- `vixana_baseline_2_1_normative_spec.md` (SHA-256: `8547b7da0496ec49f879de4eaa956180e04d72e9c306cf0eb6918f8cc9918cc3`)  
- `invariants.yaml` (SHA-256: `e88360601a3c4e2474df497fa132605f20ab2057a5f49fa9fba1b5b042770fe3`)  

---

## Normative Clause to Acceptance Proof Mapping

| Normative Clause | Target Invariant | Required Acceptance Proof Artifact | Verifying Test Case |
|---|---|---|---|
| `BL21-CLAUSE-01` | `INV-01` | Signed `StudyAuthorizationReceipt` token JSON with valid signature. | `TC-AUTH-01`, `TC-AUTH-02` |
| `BL21-CLAUSE-02` | `INV-02` | `RegisteredManifestReceipt` persisted via atomic creation. | `TC-MAN-01`, `TC-MAN-02` |
| `BL21-CLAUSE-03` | `INV-03` | `PartitionReservationReceipt` verifying UNUSED -> RESERVED state. | `TC-RES-01` |
| `BL21-CLAUSE-04` | `INV-04` | `ReservationDenialLog` confirming rejection of concurrent reservation. | `TC-RES-02` |
| `BL21-CLAUSE-05` | `INV-05` | `RowContentCommitmentManifest` containing 1780/445/556 row content digests. | `TC-SPLIT-01` |
| `BL21-CLAUSE-06` | `INV-06` | `PartitionOverlapAuditReport` certifying zero pairwise content overlap. | `TC-SPLIT-02` |
| `BL21-CLAUSE-07` | `INV-07` | Append-only `PartitionAccessReceipt` ledgers for conf/holdout rows. | `TC-LEDGER-01`, `TC-LEDGER-02` |
| `BL21-CLAUSE-08` | `INV-08` | `StateTransitionRecord` sequence matching legal state machine topology. | `TC-STATE-01`, `TC-STATE-02` |
| `BL21-CLAUSE-09` | `INV-09` | `RoleAuthorityAuditLog` proving zero LLM agent decision authority. | `TC-AGENT-01`, `TC-AGENT-02` |
| `BL21-CLAUSE-10` | `INV-10` | Immutable `ClosedTrialPoolRecord` locked prior to finalist selection. | `TC-POOL-01`, `TC-POOL-02` |
| `BL21-CLAUSE-11` | `INV-11` | `ShortlistSelectionReceipt` demonstrating TOP_K_V1 tie-band sorting. | `TC-SHORT-01`, `TC-SHORT-02` |
| `BL21-CLAUSE-12` | `INV-12` | Deterministic `FinalistSelectionOutcome` receipt. | `TC-GATE-01` |
| `BL21-CLAUSE-13` | `INV-13` | `PromotionOutcomeReceipt` certifying distinct NO_PROMOTION state. | `TC-GATE-02` |
| `BL21-CLAUSE-14` | `INV-14` | `StabilityCheckReceipt` recording sample std dev ($s$, `ddof=1`) across 3 fold ledgers. | `TC-STAB-01` |
| `BL21-CLAUSE-15` | `INV-15` | `PreregisteredStabilityCatalog` entry matching manifest primary metric. | `TC-STAB-02` |
| `BL21-CLAUSE-16` | `INV-16` | `ConfirmationReceipt` verifying single statistical evaluation event. | `TC-CONF-01` |
| `BL21-CLAUSE-17` | `INV-17` | `ConfirmationPredicateReceipt` verifying absolute-floor evaluation. | `TC-CONF-01` |
| `BL21-CLAUSE-18` | `INV-18` | `StudyTerminationReceipt` on confirmation FAIL / INCONCLUSIVE. | `TC-CONF-02` |
| `BL21-CLAUSE-19` | `INV-19` | `IdempotentRetrievalLog` proving identical receipt returned without rescoring. | `TC-IDEM-01`, `TC-IDEM-02` |
| `BL21-CLAUSE-20` | `INV-20` | `SafeAdapterVerificationReceipt` & socket permissions (mode 0660, dir 0710). | `TC-EVAL-01`, `TC-EVAL-02` |
| `BL21-CLAUSE-21` | `INV-21` | `TransactionKeyRegistry` confirming (study_digest, event_type) primary key. | `TC-KEY-01`, `TC-KEY-02` |
| `BL21-CLAUSE-22` | `INV-22` | Asymmetric `SignedReceiptSignature` with full build-to-eval hash lineage. | `TC-SIG-01`, `TC-SIG-02` |
| `BL21-CLAUSE-23` | `INV-23` | `GPULeaseAuditLog` confirming cgroup device isolation for agents/pipeline. | `TC-GPU-02` |
| `BL21-CLAUSE-24` | `INV-24` | `GPULeaseReceipt` from ExclusiveGPULeaseBroker via NVML polling. | `TC-GPU-01` |
| `BL21-CLAUSE-25` | `INV-25` | `GovernanceAblationReport` covering paired pilot ablation run. | `TC-ABL-01`, `TC-ABL-02` |
| `BL21-CLAUSE-26` | `INV-26` | `StudyAuthorizationBindingReceipt` proving one-time bindings, idempotent identical retry, distinct-retry denial, and trusted verified `PASS` precondition. | `TC-BIND-01`, `TC-BIND-02` |
| `BL21-CLAUSE-27` | `INV-27` | `TerminalOutcomeReceipt` proving distinct failed/cancelled/blocked reason codes, no terminal outgoings, budget-stop preservation, and constrained review-suspension provenance/resume. | `TC-OUTCOME-01`, `TC-OUTCOME-02` |
| `BL21-CLAUSE-28` | `INV-28` | `UngovernedCompletionReceipt` proving a confirmation-less pipeline reaches `S_END_UNGOVERNED` with reason code `RUN_COMPLETED_UNGOVERNED`, that it is terminal and unreachable from `S_CONFIRMATION`, that `S_END` is unreachable without a confirmation event, and that its evidence is refused for comparison against `S_END` evidence. | `TC-UNGOV-01`, `TC-UNGOV-02` |
