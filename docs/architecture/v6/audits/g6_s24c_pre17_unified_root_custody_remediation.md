# G6-S24C-PRE17 UNIFIED PHYSICAL-FIT ROOT CUSTODY REMEDIATION REPORT

## A. Status

`STEP_ID: G6-S24C-PRE17`; `FINAL_CLASSIFICATION: UNIFIED_PHYSICAL_FIT_ROOT_CUSTODY_REMEDIATION`.
Engineering and evidence-custody remediation only.
`READY_TO_RESTART_FINAL_RUNTIME_QUALIFICATION: YES` (for Q1-R14, pending human review and explicit authorization).
`READY_FOR_S24C_FREEZE: NO`. S24C remains unfrozen (`s24c_frozen = false`).
No Q1-R14 execution or scientific freeze was performed.

---

## B. HR1 Finding and Exact Defect

The forensic audit `G6-S24C-PRE16-HR1` classified the PRE16 runtime state as:
`REPOSITORY_ROOT_CUSTODY_BYPASS_CONFIRMED`.

### Exact Defect
In PRE16:
- External execution roots were strongly guarded by an append-only lifecycle ledger, choke-point enforcement, zero-fit proofs, and Census V3 completeness.
- However, repository-resident directories bypassed root registration at the fit choke point (`guarded_backend_fit`):
  ```python
  if is_repo:
      root_id = "REPOSITORY"
  ```
- This permitted ANY directory lexically beneath the repository root to execute real `.fit()` operations without prior registration, without a unique root ID, and without verifying containment in an approved qualification repository directory.
- Consequently, an arbitrary in-repo directory could execute physical fits that might be omitted from the final census if the driver did not explicitly enumerate that directory.

### Historical Immutability
- Q1-R13, PRE16, and PRE16-HR1 artifacts remain completely immutable.
- Deleted fits from Q1-R13 were NOT retrofitted.
- PRE16-HR1 failure is permanently recorded in the qualification lineage as event 15 (`REPOSITORY_ROOT_CUSTODY_BYPASS_CONFIRMED`).

---

## C. Architecture & Remediation Components

PRE17 implements a fully unified execution-root custody model where repository and external roots are treated under a single symmetric governance architecture:

### 1. Unified Execution-Root Model & Complete Bypass Abolition
Located in `backend/automl/v6/physical_fit_provenance.py` and `backend/automl/v6/physical_fit_execution_root_registry.py`:
- Generic `execution_root_id = "REPOSITORY"` bypass is completely eliminated.
- Every physical fit (in-repo or external) must resolve to exactly ONE `ACTIVE` registered root in the execution root registry ledger via `verify_execution_root_custody(work_dir)`.
- If `work_dir` is not covered by any active registered root, `guarded_backend_fit` immediately aborts before `.fit()` with `PermissionError: UNREGISTERED_REPOSITORY_EXECUTION_ROOT` (for in-repo paths) or `PermissionError: UNREGISTERED_EXTERNAL_EXECUTION_ROOT` (for external paths).
- If `work_dir` matches multiple registered roots, it immediately aborts with `PermissionError: AMBIGUOUS_EXECUTION_ROOT`.

### 2. Registry V2 & Strict Root Typing
Located in `backend/automl/v6/physical_fit_execution_root_registry.py`:
- Schema: `vixana.v6.physical-fit-execution-root-registry-event/2.0`.
- All roots are explicitly typed by class:
  - `ROOT_CLASS_REPOSITORY = "REPOSITORY_QUALIFICATION_ROOT"`
  - `ROOT_CLASS_EXTERNAL = "EXTERNAL_EPHEMERAL_ROOT"`
- Repository roots:
  - Must reside under `backend/outputs/successor_preparation/<step_id>/<subdir>`.
  - Are forbidden from targeting historical sealed steps (`HISTORICAL_SEALED_STEPS`).
  - Are forbidden from targeting code, test, documentation, or VCS directories (`.git`, `automl`, `tests`, `docs`).
  - Must not contain symlinks.
  - Are sealed in place via `seal_repository_execution_root` emitting `vixana.v6.repository-execution-root-manifest/1.0`.
  - Must NEVER be deleted (`safe_delete_registered_execution_root` raises `PermissionError: REPOSITORY_ROOT_DELETION_FORBIDDEN`).
- External roots:
  - Must reside under `/tmp/vixana-` or `/tmp/pytest-`.
  - Are sealed via external snapshot or verified zero-fit proof before deletion.

### 3. Overlap Rejection Matrix at Registration Time
Located in `_check_root_overlap`:
- Prevents registering overlapping, identical, or nested execution roots.
- Checks:
  - `duplicate_root_id` -> raises `ValueError`
  - `exact_path_duplicate` -> raises `ValueError`
  - `new_nested_in_existing` -> raises `ValueError: OVERLAPPING_EXECUTION_ROOT`
  - `existing_nested_in_new` -> raises `ValueError: OVERLAPPING_EXECUTION_ROOT`

### 4. Global Registry Seal Event
Located in `seal_execution_root_registry`:
- Event kind: `REGISTRY_SEALED`.
- Verifies that all registered roots have reached terminal `CLOSED` lifecycle state.
- Derives and records:
  - `root_count`
  - `ordered_root_ids`
  - `root_set_digest`
  - `pre_seal_projection_digest`
- After `REGISTRY_SEALED`, the registry is locked: any attempt to register new roots or execute further fits raises `PermissionError: REGISTRY_ALREADY_SEALED`.

### 5. Census V4 Completeness
Located in `backend/automl/v6/physical_fit_census_v4.py`:
- Schema: `vixana.v6.physical-fit-census/4.0`.
- Closed root set equation:
  `REGISTERED_ROOT_SET == CLOSED_ROOT_SET`
  `CLOSED_ROOT_SET == SEALED_REPO_ROOT_SET ∪ SNAPSHOT_EXTERNAL_ROOT_SET ∪ ZERO_FIT_ROOT_SET` (disjoint union).
- Every single registered root must be verified and accounted for.
- Every physical fit row in Census V4 is audited against its underlying execution root:
  - Must belong to a valid closed root.
  - Must have matching `execution_root_id` and directory containment.
- Omitting any repository or external root causes Census V4 construction and verification to fail closed.

### 6. Qualification V6
Located in `backend/automl/v6/final_runtime_qualification_v6.py`:
- Schema: `vixana.v6.final-successor-runtime-qualification/6.0`.
- Requires Census V4, Registry V2 sealed projection, and exactly 29 current-run evidence references (including `post_qualification_lineage_baseline` and `qualification_execution_root_registry`).
- Audits and verifies all sealed repository root manifests and external snapshots.

### 7. Scientific Specification & Freeze Record V6
Located in `backend/automl/v6/final_scientific_specification.py`:
- Spec Schema: `vixana.v6.final-scientific-experiment-specification/6.0`.
- Freeze Schema: `vixana.v6.s24c-scientific-freeze-record/6.0`.
- Mechanical version dispatch supporting V6 qualification and freeze bindings.

---

## D. Historical Lineage Chain

The PRE17 baseline lineage (`pre17_nonfinal_qualification_lineage_baseline.json`) contains 17 events in sequence:

0. Q1-R8 Pass (`HISTORICAL_RUNTIME_QUALIFICATION_PASS`)
1. S24C Freeze Schema Failure (`SCIENTIFIC_FREEZE_FAILURE`)
2. PRE10 Scientific Specification Remediation (`CONTRACT_REMEDIATION`)
3. Q1-R9 Missing Treatment Evidence Failure (`QUALIFICATION_FAILURE`)
4. PRE11 Test-Only Direct Fit Remediation (`CONTRACT_REMEDIATION`)
5. Q1-R10 Qualification V2 Schema Mismatch (`QUALIFICATION_FAILURE`)
6. PRE12 Qualification V2 Contract Remediation (`CONTRACT_REMEDIATION`)
7. PRE12 Security Blocker (`SECURITY_STOP`)
8. PRE13 Managed Fit Reconciliation Remediation (`CONTRACT_REMEDIATION`)
9. Q1-R11 Managed Fit Trace Mismatch (`QUALIFICATION_FAILURE`)
10. PRE14 External Execution Root Snapshot Remediation (`CONTRACT_REMEDIATION`)
11. Q1-R12 Managed Replay Mismatch (`QUALIFICATION_FAILURE`)
12. PRE15 Final Qualification Lineage Contract Remediation (`CONTRACT_REMEDIATION`)
13. Q1-R13-HR1 Physical Fit Evidence Incomplete (`QUALIFICATION_FAILURE`)
14. PRE16 Exhaustive Execution Root Closure Remediation (`CONTRACT_REMEDIATION`)
15. PRE16-HR1 Repository Root Custody Bypass Confirmed (`QUALIFICATION_FAILURE`)
16. PRE17 Unified Physical-Fit Root Custody Remediation (`CONTRACT_REMEDIATION`)

All 17 events have valid predecessor linkage and strict byte/hash integrity.

---

## E. Sealed Artifact Inventory

1. **Runtime Manifest:**
   - Path: `backend/outputs/successor_preparation/pre17/post_pre17_runtime_source_identity_manifest.json`
   - Schema: `vixana.v6.runtime-source-identity-manifest/2.0`
   - Canonical Digest: `b4cd8fb622a625c519a2d438f2fd70854200779840cd94cf20c14c212d077bf6`
   - Raw SHA256: `6b69c323e64d6e3e7386f537220bb9395eca63dd756af554e6fa220da0283db8`
   - File Count: 89 files (87 prior + `final_runtime_qualification_v6.py`, `physical_fit_census_v4.py`)

2. **PRE17 Runtime Transition:**
   - Path: `backend/outputs/successor_preparation/pre17/pre17_runtime_transition.json`
   - Schema: `vixana.v6.runtime-remediation-lineage-event/1.0`
   - Canonical Digest: `bca0e29d252aa39d0882e364f70cbc96486dfdcaeaffde3bc3ac455fcac7be6d`
   - Raw SHA256: `cef16410966b8aae032da6259a933d519de11344d964fc815b94dd5c18529f43`

3. **Lineage Baseline:**
   - Path: `backend/outputs/successor_preparation/pre17/pre17_nonfinal_qualification_lineage_baseline.json`
   - Schema: `vixana.v6.final-runtime-qualification-lineage/1.0`
   - Canonical Digest: `ef600e8f1e4f4860a3f2c4792735d2d978a649750c96533c8b1c6d65b4ea0664`
   - Raw SHA256: `b7481c7b385c69b30b2e84441360775e3164d07b3bb1ba17a9bba61c22ba420b`
   - Total Events: 17

---

## F. Verification Summary

- PRE17 Targeted TDD Suite: `pytest tests/v6/test_s24c_pre17_unified_registry.py` -> 9 passed in 1.32s.
- Targeted PRE Gates (PRE1-PRE17): `pytest tests/v6/test_s24c_pre*.py` -> 429 passed in 72.41s.
- Mainline Core Suite: `pytest tests/v6/test_v6_mainline_core.py` -> 11 passed in 96.49s.
- Operational Gate 6 Suite: `pytest tests/v6/test_gate6_s20c_operational.py` -> 16 passed in 183.47s.
- Full V6 Test Gate: `pytest tests/v6/` -> 1,654 passed in 392.85s (0 failures).
- Code Hygiene: `python3 -m compileall backend tests` passed with 0 errors; `git diff --check` passed clean.
