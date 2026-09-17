# Vixana Baseline 2.1 — Test Catalog & Register

**Controlling Plan Digest:** `71f58e1a7c3a820b46bb061b4988a4340bbe69221612b87afbe4308cce3f5eb4`  
**Audited Inputs:**  
- `vixana_baseline_2_1_normative_spec.md` (SHA-256: `8547b7da0496ec49f879de4eaa956180e04d72e9c306cf0eb6918f8cc9918cc3`)  
- `invariants.yaml` (SHA-256: `e88360601a3c4e2474df497fa132605f20ab2057a5f49fa9fba1b5b042770fe3`)  

---

## Positive & Negative Test Suite Register (40 Unique Tests)

| Test ID | Category | Target Clause | Description | Positive Assert | Negative Assert |
|---|---|---|---|---|---|
| `TC-AUTH-01` | Positive | `BL21-CLAUSE-01` | Valid StudyAuthorization initialization. | Accepts valid token; initializes run. | — |
| `TC-AUTH-02` | Negative | `BL21-CLAUSE-01` | Forged/mismatched StudyAuthorization token. | — | Raises `AuthorizationError`; aborts run. |
| `TC-MAN-01` | Positive | `BL21-CLAUSE-02` | Manifest registration via atomic x-mode. | Freezes manifest; emits `RegisteredManifestReceipt`. | — |
| `TC-MAN-02` | Negative | `BL21-CLAUSE-02` | Duplicate manifest registration attempt. | — | Raises `FileExistsError`; blocks overwrite. |
| `TC-RES-01` | Positive | `BL21-CLAUSE-03` | Partition reservation lifecycle transition. | Transitions UNUSED -> RESERVED -> CONSUMED. | — |
| `TC-RES-02` | Negative | `BL21-CLAUSE-04` | Duplicate partition reservation attempt. | — | Raises `PartitionReservedError`. |
| `TC-SPLIT-01` | Positive | `BL21-CLAUSE-05` | Canonical 3-way split row content hashing. | Verifies 1780/445/556 row counts & SHA-256 digests. | — |
| `TC-SPLIT-02` | Negative | `BL21-CLAUSE-06` | Pairwise row content hash collision across splits. | — | Raises `PartitionOverlapViolation`. |
| `TC-LEDGER-01` | Positive | `BL21-CLAUSE-07` | Append-only partition access logging. | Appends access receipt to separate ledger. | — |
| `TC-LEDGER-02` | Negative | `BL21-CLAUSE-07` | Direct holdout partition file inspection. | — | Raises `LedgerAccessViolation`. |
| `TC-STATE-01` | Positive | `BL21-CLAUSE-08` | Legal state transitions from S_INTAKE to S_END. | State transitions cleanly; logs receipt. | — |
| `TC-STATE-02` | Negative | `BL21-CLAUSE-08` | Illegal state skip (e.g. S_SEARCH -> S_CONFIRMATION). | — | Raises `IllegalStateTransition`. |
| `TC-AGENT-01` | Positive | `BL21-CLAUSE-09` | LLM agent proposal filtering. | Evaluates candidate via code gate. | — |
| `TC-AGENT-02` | Negative | `BL21-CLAUSE-09` | LLM agent attempting to trigger state transition. | — | Raises `AuthorityViolationError`. |
| `TC-POOL-01` | Positive | `BL21-CLAUSE-10` | Closed trial universe locking. | Locks candidate pool into immutable record. | — |
| `TC-POOL-02` | Negative | `BL21-CLAUSE-10` | Modifying trial pool post-lock. | — | Raises `PoolFrozenError`. |
| `TC-SHORT-01` | Positive | `BL21-CLAUSE-11` | TOP_K_V1 deterministic shortlist selection. | Sorts via practical-tie bands, std dev, complexity. | — |
| `TC-SHORT-02` | Negative | `BL21-CLAUSE-11` | Unsorted / randomized candidate shortlisting. | — | Raises `ShortlistSortError`. |
| `TC-GATE-01` | Positive | `BL21-CLAUSE-12` | Pure deterministic select_finalist winner. | Selects top candidate satisfying all gates. | — |
| `TC-GATE-02` | Negative | `BL21-CLAUSE-13` | Zero candidates passing gates (NO_PROMOTION). | Emits NO_PROMOTION; transitions to S_END. | Raises `FinalistSelectionError` if restarted. |
| `TC-STAB-01` | Positive | `BL21-CLAUSE-14` | Sample std dev calculation (ddof=1) across 3 fold ledgers. | Computes exact sample std dev score. | — |
| `TC-STAB-02` | Negative | `BL21-CLAUSE-15` | Missing preregistered stability threshold. | — | Raises `MissingThresholdError`. |
| `TC-CONF-01` | Positive | `BL21-CLAUSE-16, BL21-CLAUSE-17` | Single statistical confirmation PASS evaluation & floor predicate. | Evaluates once; emits ConfirmationReceipt(PASS). | — |
| `TC-CONF-02` | Negative | `BL21-CLAUSE-18` | Confirmation FAIL terminating study immediately. | — | Raises `ConfirmationFailedError`; terminates run. |
| `TC-IDEM-01` | Positive | `BL21-CLAUSE-19` | Idempotent transaction retrieval. | Returns stored receipt on duplicate request. | — |
| `TC-IDEM-02` | Negative | `BL21-CLAUSE-19` | Rescoring duplicate request with changed parameters. | — | Raises `TransactionConflictError`. |
| `TC-EVAL-01` | Positive | `BL21-CLAUSE-20` | Evaluator isolation socket connection. | Authenticates vixana-pipeline UID via SO_PEERCRED. | — |
| `TC-EVAL-02` | Negative | `BL21-CLAUSE-20` | Unauthorized OS user connecting to evaluator socket. | — | Denies connection; raises `PermissionDenied`. |
| `TC-KEY-01` | Positive | `BL21-CLAUSE-21` | Composite transaction key lookup. | Retrives transaction by (study_digest, event_type). | — |
| `TC-KEY-02` | Negative | `BL21-CLAUSE-21` | Duplicate transaction insertion. | — | Raises `DuplicateTransactionError`. |
| `TC-SIG-01` | Positive | `BL21-CLAUSE-22` | Cryptographic signature verification. | Verifies receipt signature using authority public key. | — |
| `TC-SIG-02` | Negative | `BL21-CLAUSE-22` | Tampered receipt payload signature check. | — | Raises `SignatureVerificationError`. |
| `TC-GPU-01` | Positive | `BL21-CLAUSE-24` | Exclusive GPU lease broker allocation. | Allocates lease when VRAM headroom >90%. | — |
| `TC-GPU-02` | Negative | `BL21-CLAUSE-23` | Direct GPU device access from agent process. | — | Blocked by cgroups; raises `GPUDeviceAccessDenied`. |
| `TC-ABL-01` | Positive | `BL21-CLAUSE-25` | Descriptive paired pilot ablation run. | Executes paired seeds across fixed corpora. | — |
| `TC-ABL-02` | Negative | `BL21-CLAUSE-25` | Using confirmation partition in ablation pilot. | — | Raises `AblationRunError`. |
| `TC-BIND-01` | Positive | `BL21-CLAUSE-26` | One-time binding on an existing StudyAuthorization. | Binds finalist and terminal artifact once; an identical retry returns the stored binding. | — |
| `TC-BIND-02` | Negative | `BL21-CLAUSE-26` | Distinct binding retry or terminal binding without a verified PASS confirmation receipt. | — | Raises `BindingConflictError`; rejects distinct retries and `FAIL`, `INCONCLUSIVE`, absent, or unrecognised outcomes. |
| `TC-OUTCOME-01` | Positive | `BL21-CLAUSE-27` | Distinct failed/cancelled/blocked terminals and a provenance-preserving review suspension. | Emits the matching terminal reason code, or resumes to S_SEARCH only from a recorded state from which S_SEARCH is reachable. | — |
| `TC-OUTCOME-02` | Negative | `BL21-CLAUSE-27` | Outgoing terminal transition, reused budget-stop outcome, skipped confirmation, or unsafe review resume. | — | Raises `TerminalOutcomePolicyViolation`; rejects terminal outgoings, non-distinct/missing reason codes, mapping to S_STOP_BUDGET, pause-to-terminal bypass, and a resume whose recorded pre-suspension state cannot reach S_SEARCH. |
| `TC-UNGOV-01` | Positive | `BL21-CLAUSE-28` | A pipeline with no confirmation event completes successfully. | Reaches `S_END_UNGOVERNED` with reason code `RUN_COMPLETED_UNGOVERNED`; the receipt records that no confirmation was performed. | — |
| `TC-UNGOV-02` | Negative | `BL21-CLAUSE-28` | A confirmation-less pipeline routed to `S_END`; `S_END_UNGOVERNED` entered from `S_CONFIRMATION`; an outgoing transition from `S_END_UNGOVERNED`; a successful ungoverned run mapped to `S_FAILED`; ungoverned evidence compared against governed evidence. | — | Raises `UngovernedCompletionPolicyViolation`; rejects each of the five, including the comparison of `S_END_UNGOVERNED` evidence with `S_END` evidence. |
