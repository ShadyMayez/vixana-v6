# Forensic Audit & Contract Reconciliation: G6-PROTECTED-CANARY-AUTH1-HR1

**Step ID**: `G6-PROTECTED-CANARY-AUTH1-HR1`  
**Title**: Pre-Attestation Canary Authorization Contract Reconciliation — Frozen Model / Repair / Arm Semantics vs Actual Minted Authority and Production Canary Verifier  
**Mode**: STRICTLY READ-ONLY FORENSIC RECONCILIATION  
**Severity**: CRITICAL PRE-PROTECTED-EXECUTION BARRIER  
**Timestamp**: 2026-09-28T11:49:00Z  
**Step Status**: **`STOPPED`**  
**Final Classification**: **`SEALED_RUNTIME_CANARY_CONTRACT_MISMATCH`**  
**Secondary Classification**: **`MINTED_CANARY_AUTHORIZATION_MISMATCH`**  
**Ready for Root Attestation**: **`NO`**  
**Stop Marker**: `WAITING_FOR_HUMAN_ARCHITECTURAL_DECISION`  

---

## Executive Summary

Following the completion of `G6-PROTECTED-CANARY-AUTH1`, an independent forensic audit identified serious internal contradictions between the negative test matrix results, the minted workload authorizations on disk, and the sealed S24C V6 scientific baseline:

1. **Model & Repair Ceiling Discrepancy (Phase 5)**: The canary negative matrix reported `Canary strictly requires model 'qwen3:4b-q4_K_M'` and `Canary max repair requests must be 2`. Forensic probing reveals this is **NOT** cosmetic report prose or test-harness text. The production dataclass `TierCCanaryExperimentSpecification` in `backend/automl/v6/gate6_orchestration.py` (an active member of the 90-file runtime manifest) **genuinely and strictly requires** `qwen3:4b-q4_K_M` and `max_repair_requests == 2`. When evaluated against the sealed V6 scientific configuration (`qwen2.5-coder:3b-instruct-q4_K_M` and `repair_request_max = 0`), it unconditionally raises a `ValueError`.
2. **Arm Cardinality & 19-Fit Workload Discrepancy (Phase 6)**: The minted canary authorization (`canary_workload_authorization.json`) authorizes a 3-arm, 19-fit workload: Arm 1 (1 baseline fit) + Arm 2 (8 search + 1 refit) + Arm 3 (8 search + 1 refit). However, sealed S24C science explicitly defines a **2-arm comparative experiment** (`ARM3_MINUS_ARM2`), with Arm 1 (`CPU_ONLY`) completely absent. Arm 1 cannot be derived from any frozen S24C contract and has no prospective authorization as an operational baseline.
3. **Dataset Role vs Execution Mode Discrepancy (Phase 8)**: In task 15 custody manifest `role_assignment.json`, `role` is `DEVELOPMENT` and explicitly lists `forbidden_downstream_uses: ["LOCKED_EVALUATION", "PROSPECTIVE_EVALUATION"]`. Conversely, `SuccessorRunner` preflight requires `spec["task_role"] == "LOCKED_EVALUATION"` and `PROSPECTIVE_AUTHORITY`. Entering protected confirmatory execution under `LOCKED_EVALUATION` with a dataset explicitly marked forbidden for `LOCKED_EVALUATION` creates an unresolvable custody contract breach.
4. **Canary Selection Forensics (Phase 7)**: Task 15 is ordinal index 0 of `population.ordered_task_ids` in the sealed S24C specification. However, the sealed specification and freeze record contain **zero prospective rules or fields designating index 0 as the canary**. The choice of Task 15 derives entirely from historical Step S17B1 / S18C predecessor documents.

Pursuant to the fail-closed governance rules of `G6-PROTECTED-CANARY-AUTH1-HR1`, execution has **HALTED IMMEDIATELY**. Root attestation (`sudo /usr/local/libexec/vixana-ollama-runtime-attest`) was **NOT** executed. Existing authorizations remain strictly **UNCONSUMED** (`consumed=false`, `launch_count=0`). Zero commitments, roots, fits, or model requests have been created. Zero production source modifications have occurred.

---

## 1. Absolute Stop Verification & Side-Effect Invariants

Prior to and throughout this review, the sandbox was strictly confined to read-only analysis:

| Invariant | Required State | Actual Observed State | Status |
|---|---|---|---|
| **Root Attestation Executed** | FORBIDDEN / NO | Never invoked; zero sudo calls | **PASS** |
| **Existing Authority Consumed** | FORBIDDEN / NO | `consumed: false` on both files | **PASS** |
| **Existing Authority Launch Count** | MUST BE 0 | `launch_count: 0` on both files | **PASS** |
| **Authority Files Mutated** | FORBIDDEN / NO | Raw bytes identical to pre-review | **PASS** |
| **Execution Commitments Created** | MUST BE 0 | `backend/outputs/commitments/`: 0 files | **PASS** |
| **Canary Execution Roots Registered** | MUST BE 0 | `backend/outputs/execution_roots/`: 0 canary roots | **PASS** |
| **Physical Fits Launched** | MUST BE 0 | 0 fit processes launched | **PASS** |
| **Ollama Model Sends** | MUST BE 0 | 0 HTTP requests transmitted | **PASS** |
| **Production Source Modifications** | MUST BE 0 | `git status --porcelain`: 0 source changes | **PASS** |
| **Runtime Source Identity** | `89ecc1b1...` (90 files) | Exact match across all 90 files | **PASS** |
| **Sealed Science State** | `d075fd80...` / `e7a7e710...` | Exact match on disk | **PASS** |

---

## 2. Authoritative Sealed State vs On-Disk Authorities (Phases 1 & 2)

### Authoritative Sealed S24C Baseline
- **Runtime Source Identity**: `89ecc1b1cd5fdd05c96e375c9694c7daf600286faee1891cb5af5b383c5743ae` (90 files)
- **Scientific Specification Canonical Digest**: `d075fd803404970726360f96ecca60138612dd48790f1ac2d63fef18a7b706cd`
- **Treatment Identity Digest**: `99497c7ad0cdca3ed5f8e9a6b697bca7d9750608a9cda50c1c81763053618dd2`
- **Freeze Record Canonical Digest**: `e7a7e7104f93e7fcb7b03cf16d482cfc9dde428e72cc1498e3228ed5f9f89448`
- **Frozen Model**: `qwen2.5-coder:3b-instruct-q4_K_M` (`f72c60cabf6237b07f6e632b2c48d533cef25eda2efbd34bed21c5e9c01e6225`)
- **Frozen Generation Semantics**: `df1f3fcd7fff0c4345af8a7a26b2b908456be84fcd8c0d5198acde81a4c62c21`
- **Frozen Repair Request Max**: `0`
- **Frozen Arms**: Arm 2 (Control: `CPU_PLUS_DETERMINISTIC_TYPED_FEATURE_SEARCH`) vs Arm 3 (Treatment: `CPU_PLUS_BOUNDED_MODEL_AUTHORED_FEATURE_SEARCH`)

### Detailed Comparison Table (26 Fields)

| Field | Sealed S24C Value | `canary_workload_authorization.json` | Canary Match? | `successor_workload_authorization_v2.json` | Successor Match? | Governance Role |
|---|---|---|:---:|---|:---:|---|
| **schema_version** | `vixana.v6.final-scientific-experiment-specification/6.0` | `vixana.v6.workload-authorization/1.0` | ❌ | `vixana.v6.successor-workload-authorization/2.0` | ✅ | Schema Version Binding |
| **experiment_id** | `TIER_C_ARM3_VS_ARM2_SUPERIORITY_V5_R6` | *(omitted; purpose string only)* | ❌ | `TIER_C_ARM3_VS_ARM2_SUPERIORITY_V5_R6` | ✅ | Experiment Identity |
| **roster_id** | `TIER_C_BINARY_LOGLOSS_P2_ROSTER_V1` | *(omitted; bound spec has obsolete roster)* | ❌ | `TIER_C_BINARY_LOGLOSS_P2_ROSTER_V1` | ✅ | Population Identity |
| **roster_digest** | `ebcbb066...` (58 tasks) | `f6f2f392...` (obsolete 65 tasks) | ❌ | `ebcbb066...` (58 tasks) | ✅ | Population Integrity |
| **population_count** | 58 | 1 | ❌ | 58 | ✅ | Population Cardinality |
| **target_task_id** | 58 ordered tasks (`[15, 29, ...]`) | 15 | ✅ | `[15, 29, 37, 43, 219, ...]` | ✅ | Target Scope |
| **authorized_arms** | Arm 2, Arm 3 | Arm 1, Arm 2, Arm 3 | ❌ | Arm 2, Arm 3 | ✅ | Workload Scope |
| **control_arm** | `CPU_PLUS_DETERMINISTIC_TYPED_...` | `CPU_PLUS_DETERMINISTIC_TYPED_...` | ✅ | `CPU_PLUS_DETERMINISTIC_TYPED_...` | ✅ | Control Arm |
| **treatment_arm** | `CPU_PLUS_BOUNDED_MODEL_...` | `CPU_PLUS_BOUNDED_MODEL_...` | ✅ | `CPU_PLUS_BOUNDED_MODEL_...` | ✅ | Treatment Arm |
| **scientific_comparison**| `ARM3_MINUS_ARM2` | Older hypothesis string | ❌ | `ARM3_MINUS_ARM2` | ✅ | Comparison Metric |
| **model_name** | `qwen2.5-coder:3b-instruct-q4_K_M` | `qwen3:4b-q4_K_M` (in bound spec) | ❌ | `qwen2.5-coder:3b-instruct-q4_K_M` | ✅ | Model Runtime Name |
| **model_digest** | `f72c60ca...` | `2bfd38a7...` (in bound spec) | ❌ | `f72c60ca...` | ✅ | Model Weight Digest |
| **generation_semantics**| `df1f3fcd...` | `5e698ea0...` (in bound spec) | ❌ | `df1f3fcd...` | ✅ | Sampling Semantics |
| **repair_request_max** | `0` | `2` (in bound spec) | ❌ | `0` | ✅ | Repair Ceiling |
| **logical_request_max** | `6` | `6` | ✅ | `6` | ✅ | Request Ceiling |
| **physical_send_max** | `6` | `18` (permits 3 HTTP retries) | ❌ | `6` | ✅ | Physical Send Ceiling |
| **evaluated_program_k** | `8` | `8` | ✅ | `8` | ✅ | Search Budget |
| **split_protocol** | fold 0/repeat 0 + 80/20 hash | fold 0/repeat 0 + 80/20 hash | ✅ | fold 0/repeat 0 + 80/20 hash | ✅ | Resampling Protocol |
| **dataset_role** | `DEVELOPMENT` (in custody) | `DEVELOPMENT` | ✅ | `DEVELOPMENT` | ✅ | Data Custody Role |
| **execution_mode** | `LOCKED_EVALUATION` | `NONE` / `TIER_C` | ❌ | `LOCKED_EVALUATION` | ✅ | Execution Mode |
| **runtime_source_id** | `89ecc1b1...` (90 files) | `34cd9b28...` (old runtime) | ❌ | `89ecc1b1...` (90 files) | ✅ | Runtime Hash |
| **scientific_spec_digest**| `d075fd80...` | `55b64ab0...` (S17B1 prototype) | ❌ | `d075fd80...` | ✅ | Spec Binding Digest |
| **treatment_digest** | `99497c7a...` | *(none)* | ❌ | `99497c7a...` | ✅ | Treatment Identity |
| **freeze_digest** | `e7a7e710...` | *(none)* | ❌ | `e7a7e710...` (via spec) | ✅ | Freeze Digest |
| **consumed** | `false` | `false` | ✅ | `false` | ✅ | Unconsumed State |
| **launch_count** | `0` | `0` | ✅ | `0` | ✅ | Launch Invariant |

---

## 3. Canary Builder Trace & Forensic Value Provenance (Phase 3)

The trace of `create_task15_canary_workload_authorization()` and its call chain reveals the exact historical source of every conflicting parameter:

1. **Origin in Historical Step S17B1**:
   `backend/automl/v6/gate6_orchestration.py:1035` defines `create_task15_canary_workload_authorization()`. The function hardcodes `evidence_ref = "STEP_ID:G6-S17B1:TIER_C_CANARY_AUTHORIZATION"` and mints `vixana.v6.workload-authorization/1.0`.
2. **Dataclass `TierCCanaryExperimentSpecification` (`gate6_orchestration.py:889`)**:
   Authored during Step S17B1 development as a mock/prototype canary harness. It hardcodes:
   - `model_name = "qwen3:4b-q4_K_M"`
   - `model_digest = "2bfd38a7daaf4b1037efe517ccb73d1a3bbd4822cf89f1a82be1569050a114e0"`
   - `max_repair_requests = 2`
   - `roster_digest = "f6f2f392..."` (predecessor 65-task roster)
   - `authorized_arms = ("CPU_ONLY", "CPU_PLUS_DETERMINISTIC_TYPED_FEATURE_SEARCH", "CPU_PLUS_BOUNDED_MODEL_AUTHORED_FEATURE_SEARCH")`
3. **Runner Incompatibility**:
   `SuccessorRunner` (`backend/automl/v6/successor_runner.py:564-565`) strictly enforces:
   ```python
   if spec["schema_version"] == SUCCESSOR_SPEC_SCHEMA_V3:
       if authorization["schema_version"] != SUCCESSOR_AUTHORITY_SCHEMA_V2:
           raise ValueError("exact successor request authority v2 required")
   ```
   `SuccessorRunner` completely **rejects** `vixana.v6.workload-authorization/1.0`. `canary_workload_authorization.json` cannot be parsed or executed by `SuccessorRunner`.

### Classification of Conflicting Values:
- `qwen3:4b-q4_K_M` → **`LEGACY_PREDECESSOR_CONSTANT`**
- `repair max = 2` → **`LEGACY_PREDECESSOR_CONSTANT`**
- `three-arm authorization` → **`LEGACY_PREDECESSOR_CONSTANT`**
- `19 fit budget` → **`LEGACY_PREDECESSOR_CONSTANT`**
- `Task 15 canary` → **`LEGACY_PREDECESSOR_CONSTANT`**
- `dataset role DEVELOPMENT` → **`CURRENT_V6_PRODUCTION_CONSTANT`** (Custody manifest invariant)

---

## 4. Negative Matrix Forensics (Phase 5)

In `backend/outputs/successor_preparation/protected_canary/canary_authorization_negative_matrix.json`:

### Vector `NEG_11_WRONG_MODEL_NAME`
- **Original Valid Value**: `"qwen3:4b-q4_K_M"`
- **Mutated Value**: `"unauthorized-model"`
- **Expected Value**: `"qwen3:4b-q4_K_M"`
- **Raised Exception**: `ValueError: Canary strictly requires model 'qwen3:4b-q4_K_M', got unauthorized-model`
- **In-Memory Probe with Sealed V6 Model**: Passing `model_name="qwen2.5-coder:3b-instruct-q4_K_M"` raises:
  `ValueError: Canary strictly requires model 'qwen3:4b-q4_K_M', got qwen2.5-coder:3b-instruct-q4_K_M`

### Vector `NEG_13_WRONG_REPAIR_MAX`
- **Original Valid Value**: `2`
- **Mutated Value**: `3`
- **Expected Value**: `2`
- **Raised Exception**: `ValueError: Canary max repair requests must be 2, got 3`
- **In-Memory Probe with Sealed V6 Repair Max**: Passing `max_repair_requests=0` raises:
  `ValueError: Canary max repair requests must be 2, got 0`

### Definitive Finding
**CASE B applies.** The production canary verifier `TierCCanaryExperimentSpecification` in `gate6_orchestration.py` actively enforces obsolete S17B1 prototype parameters (`qwen3` and `repair2`) and strictly rejects sealed S24C parameters.

---

## 5. Arm Cardinality & 19-Fit Forensics (Phase 6)

1. **Is Arm 1 part of the S24C frozen scientific comparison?**  
   **NO.** In `final_scientific_experiment_specification_v6.json`, the primary comparison is strictly `ARM3_MINUS_ARM2`. Arm 1 is absent.
2. **Is Arm 1 prospectively frozen as a canary-only operational baseline?**  
   **NO.** `CPU_ONLY` appears nowhere in `final_scientific_experiment_specification_v6.json` or `s24c_scientific_freeze_record_v6.json`.
3. **Where is that permission encoded BEFORE protected execution?**  
   **NOWHERE IN S24C.** It existed only in predecessor Step S17B1 / S18C files.
4. **Does Arm 1 contribute to confirmatory evaluator data?**  
   **NO.** Evaluator logic in `gate6_statistics.py` evaluates only paired differences between Arm 3 and Arm 2.
5. **Are only Arm 2 vs Arm 3 task effects used scientifically?**  
   **YES.** Confirmatory hypothesis testing is strictly `ARM3_MINUS_ARM2`.
6. **Why are there 19 planned fits?**  
   1 baseline fit (Arm 1) + 8 search fits (Arm 2) + 1 refit (Arm 2) + 8 search fits (Arm 3) + 1 refit (Arm 3) = **19 fits**.
7. **Can 19 fits be derived mechanically from frozen contracts?**  
   **NO.** In sealed S24C contracts, Arm 1 does not exist. A 2-arm single-task evaluation requires 18 fits (9 Arm 2 + 9 Arm 3). The number 19 can only be derived by including the unauthorized Arm 1.
8. **Could removing Arm 1 alter treatment/evaluator behavior?**  
   **NO.** Arm 1 does not interact with feature search or model generation. However, executing Arm 1 without prospective authorization violates governance.

---

## 6. Canary Selection Forensics (Phase 7)

- **Prospective Proof Status**: **FAILED**.
- **Audit Findings**:
  - `final_scientific_experiment_specification_v6.json`: Task 15 is ordinal 0 of `population.ordered_task_ids`. The spec contains **zero rules** stating "the first task is the canary."
  - `s24c_scientific_freeze_record_v6.json`: Binds the 58-task roster, runtime identity, and treatment components. No canary designation exists.
  - `G6_S24C_PRE4_QUALIFICATION_CONTRACT.md`: States "followed by the canary", but mentions no task ID.
  - Historical protocol files (`post_task15_operational_durability_patch.json`): Designate Task 15 as canary, but apply to the obsolete 65-task prototype roster.
- **Conclusion**: Selecting Task 15 post-freeze based solely on `ordered_task_ids[0]` is a post hoc operational heuristic. Human architectural authorization is required to establish this coordinate.

---

## 7. Dataset Role vs Execution Mode Forensics (Phase 8)

- **Semantic Role of DatasetRoleAssignment**: Tracks data custody, contamination exposure, and permitted claims.
  In `backend/outputs/custody/batch_01/task_15/manifests/role_assignment.json`:
  ```json
  "role": "DEVELOPMENT",
  "contamination_state": "DEVELOPMENT_EXPOSED",
  "forbidden_downstream_uses": [
    "LOCKED_EVALUATION",
    "PROSPECTIVE_EVALUATION"
  ]
  ```
- **Semantic Role of Execution Mode**: Governs runner preflight gates and authorization classification.
  In `successor_runner.py:532`:
  ```python
  expected_class = PROSPECTIVE_AUTHORITY if spec["task_role"] == "LOCKED_EVALUATION" else DEVELOPMENT_FIXTURE
  ```
- **Conflict**: If protected canary execution proceeds under `LOCKED_EVALUATION`, it directly violates the custody covenant of Task 15 which forbids `LOCKED_EVALUATION`. No production contract or freeze document waives this prohibition for canary execution.

---

## 8. Success Matrix & Final Check Table (Phase 10)

| Check ID | Description | Status | Evidence / Finding |
|---|---|:---:|---|
| CHK_01 | Sealed science byte exact? | **PASS** | `d075fd80...` preserved byte-exact |
| CHK_02 | Authorization bytes read directly? | **PASS** | Both files parsed directly from disk |
| CHK_03 | Authority model equals frozen model? | **FAIL** | `canary_auth` binds `qwen3:4b-q4_K_M` |
| CHK_04 | Model digest equals frozen digest? | **FAIL** | `canary_auth` binds `2bfd38a7...` |
| CHK_05 | Generation semantics exact? | **FAIL** | `canary_auth` binds `5e698ea0...` |
| CHK_06 | Repair request max = 0? | **FAIL** | `canary_auth` verifier requires `2` |
| CHK_07 | No verifier expects repair = 2? | **FAIL** | `TierCCanaryExperimentSpecification` requires `2` |
| CHK_08 | No reachable verifier expects qwen3? | **FAIL** | `TierCCanaryExperimentSpecification` requires `qwen3` |
| CHK_09 | Arm 1 role fully explained from prospective evidence? | **FAIL** | Arm 1 absent from sealed S24C science |
| CHK_10 | Arm 2 vs Arm 3 comparison preserved? | **PASS** | Sealed spec preserves `ARM3_MINUS_ARM2` |
| CHK_11 | Exact 19-fit derivation valid? | **FAIL** | 19 fits requires unauthorized Arm 1 |
| CHK_12 | Canary Task 15 prospective selection proven? | **FAIL** | No prospective rule designates Task 15 |
| CHK_13 | Dataset role DEVELOPMENT proven compatible? | **FAIL** | Custody manifest explicitly forbids `LOCKED_EVALUATION` |
| CHK_14 | LOCKED_EVALUATION protected execution proven? | **FAIL** | Custody-runner conflict unresolved |
| CHK_15 | Existing authority still unconsumed? | **PASS** | `consumed: false`, `launch_count: 0` |
| CHK_16 | No execution commitments? | **PASS** | Exactly 0 commitments on disk |
| CHK_17 | No canary execution roots? | **PASS** | Exactly 0 canary roots on disk |
| CHK_18 | No physical fits? | **PASS** | Exactly 0 fit executions |
| CHK_19 | No model requests? | **PASS** | Exactly 0 HTTP requests |
| CHK_20 | Production source unchanged? | **PASS** | Exactly `89ecc1b1...` (90 files, 0 diffs) |
| CHK_21 | Root attestation not run? | **PASS** | Attestor never invoked; sudo never run |

**Final Score**: **8 PASS / 13 FAIL** (Fail-closed condition triggered).

---

## 9. Failure Classification & Architectural Decision Required

Pursuant to Phase 9:
- **CASE B — PRODUCTION CANARY CONTRACT IS STALE**:
  Current production code `backend/automl/v6/gate6_orchestration.py` (which is in the 90-file runtime manifest) contains `TierCCanaryExperimentSpecification` and `create_task15_canary_workload_authorization`, both of which require `qwen3:4b-q4_K_M`, `repair2`, 3 arms, and 19 fits.
- **CASE C — EXISTING AUTHORIZATION BYTES ARE WRONG**:
  `canary_workload_authorization.json` was minted by `create_task15_canary_workload_authorization` and reflects the obsolete S17B1 prototype contract.

### What is Required to Proceed:
1. **DO NOT MODIFY PRODUCTION CODE DIRECTLY**: Modifying `gate6_orchestration.py` would change the runtime digest away from qualified `89ecc1b1...`, invalidating qualification Q1-R16 and scientific freeze S24C-R3.
2. **AUTHORITATIVE HUMAN ARCHITECTURAL DECISION**:
   - Confirm whether the canary execution path should use `SuccessorRunner` with a single-task `vixana.v6.successor-workload-authorization/2.0` (matching sealed S24C science: `qwen2.5-coder`, `repair=0`, 2 arms: Arm 2 & Arm 3).
   - Resolve the custody role conflict: confirm whether Task 15 canary execution runs under a recognized operational qualification exemption or if custody role semantics must be formally reconciled.
   - Authorize the prospective selection of Task 15 as the designated canary coordinate for S24C.

**ABSOLUTE STOP ENFORCED. ROOT ATTESTATION AND PROTECTED EXECUTION REMAIN BLOCKED.**
