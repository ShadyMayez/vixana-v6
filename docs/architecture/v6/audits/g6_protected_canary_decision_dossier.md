# Forensic Decision Dossier: G6-PROTECTED-CANARY-DECISION-DOSSIER

**Step ID**: `G6-PROTECTED-CANARY-DECISION-DOSSIER`  
**Title**: Exhaustive Existing-Path Analysis Before Canary Architecture Decision — Can the Sealed S24C Experiment Reach a Valid Protected Canary Without Changing Runtime Source, Frozen Science, or Custody?  
**Mode**: STRICTLY READ-ONLY FORENSIC ARCHITECTURE ANALYSIS  
**Purpose**: FACT FINDING ONLY — NO LIVE EXECUTION — NO MUTATION  
**Timestamp**: 2026-09-28T12:37:00Z  
**Step Status**: **`PASS`**  
**Final Classification**: **`NO_EXISTING_COMPLIANT_CANARY_PATH`**  
**Ready for Architectural Decision**: **`YES`**  
**Ready for Root Attestation**: **`NO`**  
**Canary Started**: **`NO`**  
**Stop Marker**: **`READY_FOR_HUMAN_REVIEW`**  

---

## 1. Executive Synthesis & Answer to the Primary Question

### The Primary Question:
> *Does ANY already-existing, pre-S24C, production-supported route allow a scientifically/governance-valid protected canary under the SEALED experiment WITHOUT changing source, changing frozen spec, changing Freeze Record, changing treatment, changing custody assignment, or adding a post-hoc scientific rule?*

### The Mechanical Answer:
**`NO`**.

An exhaustive, mechanically verified analysis across all 90 production files, all 58 task custody manifests, the sealed S24C scientific specification, the S24C freeze record, and all historical protocol records confirms that **no existing compliant route exists**.

Any attempt to run a protected canary under the current codebase without an authoritative human architectural decision encounters at least four independent, fail-closed barriers:

1. **SuccessorRunner Roster Scope Barrier (Technical/Runner)**:
   The production runner [`SuccessorRunner._verify_authority()`](file:///home/shady/Vixana%20V6/backend/automl/v6/successor_runner.py#L550-L553) strictly enforces:
   ```python
   counts = Counter(fit["task_id"] for fit in authorization["planned_fits"])
   if set(counts) != set(spec["roster_order"]):
       raise ValueError("authority fit coordinates exceed or omit frozen task scope")
   ```
   `SuccessorRunner` completely **rejects any single-task authorization**. It has no production mechanism to slice, derive, or execute a single-task canary from `successor_workload_authorization_v2.json`. Passing the full 58-task authorization preflights and executes the entire 58-task campaign, not a canary.
2. **Unanimous Custody Conflict Barrier (Data Governance)**:
   An exhaustive audit of all 58 tasks in `TIER_C_BINARY_LOGLOSS_P2_ROSTER_V1` reveals that **100% of tasks (58/58)** have role `DEVELOPMENT` in their custody manifests, and every single one explicitly declares:
   ```json
   "forbidden_downstream_uses": ["LOCKED_EVALUATION", "PROSPECTIVE_EVALUATION"]
   ```
   Meanwhile, `SuccessorRunner` preflight requires `spec["task_role"] == "LOCKED_EVALUATION"` and `PROSPECTIVE_AUTHORITY`. There is **zero tasks** in the frozen population currently permitted to undergo `LOCKED_EVALUATION`.
3. **Absence of Prospective Canary Designation (Scientific Protocol)**:
   Neither [`final_scientific_experiment_specification_v6.json`](file:///home/shady/Vixana%20V6/backend/outputs/successor_preparation/s24c_r3/final_scientific_experiment_specification_v6.json) nor [`s24c_scientific_freeze_record_v6.json`](file:///home/shady/Vixana%20V6/backend/outputs/successor_preparation/s24c_r3/s24c_scientific_freeze_record_v6.json) contains any field, parameter, or formula designating Task 15 (or `ordered_task_ids[0]`) as the official canary. The S24C freeze treats all 58 tasks symmetrically. Designating Task 15 post-freeze based solely on `ordered_task_ids[0]` is a post hoc operational heuristic.
4. **Legacy Canary Harness Stale Contract Barrier (Runtime Source)**:
   The only executable single-task canary code in the repository is [`create_task15_canary_workload_authorization()`](file:///home/shady/Vixana%20V6/backend/automl/v6/gate6_orchestration.py#L1035) and [`TierCCanaryExperimentSpecification`](file:///home/shady/Vixana%20V6/backend/automl/v6/gate6_orchestration.py#L889) in `gate6_orchestration.py`. As proven in HR1, this code is a development predecessor from Step S17B1 that hardcodes `qwen3:4b-q4_K_M`, `repair max = 2`, the obsolete 65-task roster, and a 3-arm / 19-fit workload. It is fundamentally incompatible with sealed S24C science.

---

## 2. Invariant & Side-Effect Verification

Throughout this dossier investigation, absolute read-only containment was preserved:

| Invariant | Target Value | Observed Value | Status |
|---|---|---|---|
| **Root Attestation Executed** | FORBIDDEN / NO | Never invoked; zero sudo calls | **PASS** |
| **Existing Authorizations Consumed** | FORBIDDEN / NO | `consumed: false` on both files | **PASS** |
| **Existing Authorizations Launch Count** | MUST BE 0 | `launch_count: 0` on both files | **PASS** |
| **Existing Authorizations Mutated** | FORBIDDEN / NO | Raw bytes identical to pre-review | **PASS** |
| **Execution Commitments Created** | MUST BE 0 | `backend/outputs/commitments/`: 0 files | **PASS** |
| **Canary Execution Roots Registered** | MUST BE 0 | `backend/outputs/execution_roots/`: 0 roots | **PASS** |
| **Physical Fits Launched** | MUST BE 0 | 0 fit processes launched | **PASS** |
| **Ollama Model Sends** | MUST BE 0 | 0 HTTP requests transmitted | **PASS** |
| **Production Source Modifications** | MUST BE 0 | `git status --porcelain`: 0 source changes | **PASS** |
| **Runtime Source Identity** | `89ecc1b1...` (90 files) | Exact match across all 90 files | **PASS** |
| **Sealed Science State** | `d075fd80...` / `e7a7e710...` | Exact match on disk | **PASS** |

---

## 3. Exhaustive 58-Task Custody Role Audit (Phase 2)

Every single one of the 58 tasks in `TIER_C_BINARY_LOGLOSS_P2_ROSTER_V1` was audited by reading its authoritative [`role_assignment.json`](file:///home/shady/Vixana%20V6/backend/outputs/custody/batch_01/task_15/manifests/role_assignment.json) from custody:

- **Total Tasks Audited**: 58
- **Role Breakdown**:
  - `DEVELOPMENT`: **58** (100.0%)
  - `LOCKED_EVALUATION`: **0** (0.0%)
  - `PROSPECTIVE_EVALUATION`: **0** (0.0%)
- **Forbidden Downstream Uses Breakdown**:
  - `LOCKED_EVALUATION`: **58** (100.0% of tasks explicitly forbid locked evaluation)
  - `PROSPECTIVE_EVALUATION`: **58** (100.0% of tasks explicitly forbid prospective evaluation)
- **Contamination State**: `DEVELOPMENT_EXPOSED` (58/58)
- **Permitted Claims**: `DEVELOPMENT_FEATURE_SEARCH` (58/58)

### Custody Audit Finding:
There is **not a single task** in the frozen population whose custody manifest permits `LOCKED_EVALUATION`. Task 15 is completely representative of the entire 58-task roster.
Consequently, **no task can be substituted for Task 15 to bypass the custody conflict**.

---

## 4. SuccessorRunner Requirements & Authority V2 Forensics (Phases 3 & 4)

### SuccessorRunner Requirements
In [`backend/automl/v6/successor_runner.py`](file:///home/shady/Vixana%20V6/backend/automl/v6/successor_runner.py):
1. **Schema Check**:
   Requires `authorization["schema_version"] == "vixana.v6.successor-workload-authorization/2.0"` (`successor_runner.py:564-565`). Rejects `vixana.v6.workload-authorization/1.0`.
2. **Classification Check**:
   Requires `authorization["artifact_classification"] == "PROSPECTIVE_AUTHORITY"` when `spec["task_role"] == "LOCKED_EVALUATION"` (`successor_runner.py:532-534`).
3. **Roster Completeness Check**:
   ```python
   if authorization["task_ids"] != spec["roster_order"]:
       raise ValueError("authority spec, resource, or roster binding mismatch")
   counts = Counter(fit["task_id"] for fit in authorization["planned_fits"])
   if set(counts) != set(spec["roster_order"]):
       raise ValueError("authority fit coordinates exceed or omit frozen task scope")
   ```
   The runner requires that every single one of the 58 tasks in `roster_order` has planned fits in `authorization["planned_fits"]`.
4. **Namespace Check**:
   Allocates `{spec["experiment_id"]}_g{generation}` under output root for the full campaign.

### Can Successor Authority V2 Execute a Single Canary Task?
**`NO`**.
- [`successor_workload_authorization_v2.json`](file:///home/shady/Vixana%20V6/backend/outputs/successor_preparation/protected_canary/successor_workload_authorization_v2.json) is a **roster-wide prospective authorization** covering all 58 tasks.
- If passed to `SuccessorRunner`, it preflights and authorizes the full 58-task campaign.
- Slicing `successor_workload_authorization_v2.json` to create a 1-task authority causes `SuccessorRunner` to fail closed at line 550 with:
  `ValueError: authority fit coordinates exceed or omit frozen task scope`.
- `SuccessorRunner` possesses **no production mechanism or call path** for task-level sub-authorization or single-task canary execution.

---

## 5. Canary Semantics: Science vs Operational Safety Gate (Phase 5)

An audit of the lineage history reveals a critical evolution that was never reconciled in S24C:

1. **In Predecessor Step S17B1 / S18C (65-Task Prototype)**:
   The canary on Task 15 was explicitly designed as **both an operational safety gate and confirmatory task 1 of 65**.
   In [`backend/outputs/protocol/post_task15_operational_durability_patch.json`](file:///home/shady/Vixana%20V6/backend/outputs/protocol/post_task15_operational_durability_patch.json#L21):
   ```json
   "comparability_decision": {
     "task15_retained_as_confirmatory_1_of_65": true
   }
   ```
2. **In S24C-R3 (Sealed 58-Task Successor Experiment)**:
   - S24C dropped Arm 1, adopted `qwen2.5-coder`, set `repair_request_max = 0`, and sealed the statistical plan over the 58 tasks (`TIER_C_BINARY_LOGLOSS_P2_ROSTER_V1`).
   - The sealed specification [`final_scientific_experiment_specification_v6.json`](file:///home/shady/Vixana%20V6/backend/outputs/successor_preparation/s24c_r3/final_scientific_experiment_specification_v6.json) **completely omitted canary semantics**.
   - It does not state whether a canary is run before the campaign.
   - It does not specify whether canary data enters `PAIRED_TASK_MEAN_T`.
   - It does not define how double-execution of Task 15 would be avoided if Task 15 is run as a canary.
   - It does not define missingness rules if a canary fails.

### Status:
In the sealed S24C experiment, **canary semantics are completely undefined**.

---

## 6. Evaluation of Pre-Existing No-Change Options (Phase 9)

| Evaluation Criteria | Option A: SuccessorRunner V2 with Task 15 | Option B: SuccessorRunner V2 with Other Task | Option C: Operational Fixture Outside N58 | Option D: No Compliant Route (Fail-Closed Stop) |
|---|:---:|:---:|:---:|:---:|
| **Scientifically Valid** | ❌ (Single task breaks roster) | ❌ (0/58 custody eligible) | ❌ (Not in sealed spec) | ✅ (Halts honestly) |
| **Governance Valid** | ❌ (Rejected by runner verifier) | ❌ (Rejected by runner verifier) | ❌ (Rejected by runner preflight) | ✅ (Adheres to fail-closed) |
| **Custody Valid** | ❌ (Forbids LOCKED_EVAL) | ❌ (All 58 forbid LOCKED_EVAL) | ❌ (No custody manifest) | ✅ (Respects covenants) |
| **Prospectively Defined** | ❌ (No canary rule in S24C) | ❌ (No canary rule in S24C) | ❌ (No fixture rule in S24C) | ✅ (Default fail-closed rule) |
| **Current Runtime Supported** | ❌ (Requires runner edits) | ❌ (Requires runner edits) | ❌ (Rejected by preflight) | ✅ (Runtime halts cleanly) |
| **No Source Change Required** | ❌ (Would require modifying runner) | ❌ (Would require modifying runner) | ❌ (Would require modifying runner) | ✅ (0 source edits) |
| **No Freeze Change Required** | ❌ (Requires spec/auth changes) | ❌ (Requires spec/auth changes) | ❌ (Requires spec/auth changes) | ✅ (0 freeze edits) |

**Conclusion**: **Option D is the ONLY valid existing path.** All other options fail on multiple technical, custody, and governance boundaries.

---

## 7. Status of the Invalid V1 Authorization (Phase 10)

- **Artifact**: [`canary_workload_authorization.json`](file:///home/shady/Vixana%20V6/backend/outputs/successor_preparation/protected_canary/canary_workload_authorization.json) (`afcd398db9118ed8...`)
- **Status**: **Unconsumed** (`consumed: false`, `launch_count: 0`).
- **Impact on Science**: **ZERO**. Its creation did not touch sealed S24C artifacts, did not create execution commitments, did not register execution roots, did not launch child processes, and did not transmit model requests.
- **Classification**: A failed, unusable governance artifact originating from an obsolete predecessor helper.
- **Handling**: It must remain preserved byte-identically on disk as immutable audit evidence, to be formally superseded via `supersedes_authorization_digest` once an authoritative governance amendment is adopted.

---

## 8. Final 22-Point Verification Matrix

| Check ID | Verification Item | Status | Finding / Evidence |
|---|---|:---:|---|
| **Q01** | Pre-S24C canary coordinate rule exists? | **NO** | Zero rules in sealed spec, freeze record, or PRE4 contract |
| **Q02** | Task 15 specifically prospectively designated? | **NO** | Index 0 in roster, but no rule designates index 0 as canary |
| **Q03** | Any eligible canary-class rule exists? | **NO** | No rule defining a class of eligible canary tasks |
| **Q04** | Task 15 custody permits locked evaluation? | **NO** | Manifest explicitly lists `forbidden_downstream_uses: ["LOCKED_EVALUATION"]` |
| **Q05** | Any N58 task custody permits locked evaluation? | **NO** | Unanimously forbidden across all 58 tasks (0/58) |
| **Q06** | Pre-existing custody exemption exists? | **NO** | `CUSTODY_EXEMPTION_STATUS = NONE` |
| **Q07** | Canary is statistical vs operational vs undefined? | **UNDEFINED** | Undefined in S24C; historical S17B1 retained it as confirmatory 1 of 65 |
| **Q08** | SuccessorRunner V2 supports sealed model? | **YES** | `qwen2.5-coder:3b-instruct-q4_K_M` (`f72c60ca...`) |
| **Q09** | SuccessorRunner V2 supports repair = 0? | **YES** | `repair_request_max = 0`, `repair_request_slots = []` |
| **Q10** | SuccessorRunner V2 supports exact Arm2/Arm3? | **YES** | Arm 2 deterministic search vs Arm 3 model-authored search |
| **Q11** | Legacy v1 path avoidable without source changes? | **YES** | Legacy code in `gate6_orchestration.py` is not called by `SuccessorRunner` |
| **Q12** | Successor V2 authority directly usable for canary? | **NO** | Only usable for full 58-task campaign; runner rejects single-task authority |
| **Q13** | Task-specific authority derivation defined? | **NO** | Runner requires all 58 tasks in planned_fits |
| **Q14** | Exact existing no-change route exists? | **NO** | Option D is the only valid route (fail-closed halt) |
| **Q15** | Invalid v1 authority remains unconsumed? | **YES** | `consumed: false`, `launch_count: 0` |
| **Q16** | Creating invalid v1 authority altered science? | **NO** | S24C sealed bytes identical |
| **Q17** | Creating invalid v1 authority consumed access? | **NO** | Zero fits, zero sends, zero roots |
| **Q18** | Root attestation still not run? | **YES** | Never invoked; zero sudo calls |
| **Q19** | Commitment count still 0? | **YES** | Exactly 0 commitments on disk |
| **Q20** | Fit/model-send count still 0? | **YES** | Exactly 0 fits, 0 Ollama requests |
| **Q21** | Production source unchanged? | **YES** | Exact runtime identity `89ecc1b1...` (90 files, 0 diffs) |
| **Q22** | Sealed bytes unchanged? | **YES** | `d075fd80...` / `e7a7e710...` preserved byte-exact |

---

## 9. Taxonomy of Required Conceptual Changes for Human Architectural Decision

Because no existing compliant route exists without changes, any future path forward requires one or more of the following explicit architectural interventions:

1. **`GOVERNANCE_ONLY_VERSIONED_AMENDMENT`**:
   - Issue a formal, versioned post-freeze protocol amendment that:
     a) Formally designates Task 15 as the operational canary coordinate for S24C;
     b) Clarifies whether canary execution is an operational safety gate or confirmatory task 1 of 58;
     c) Resolves the custody covenant for Task 15 canary execution (e.g. recognizing an operational qualification exemption).
2. **`PRODUCTION_RUNTIME_CHANGE`**:
   - If `backend/automl/v6/successor_runner.py` or `gate6_orchestration.py` must be modified to support single-task canary execution or update the legacy canary spec, this **alters the runtime digest away from `89ecc1b1...`**.
   - This would require a fresh qualification cycle (**Q1-R17**) and a subsequent re-freeze (**S24C-R4**).
3. **`CUSTODY_PROTOCOL_CHANGE`**:
   - If the 58 tasks must undergo `LOCKED_EVALUATION` during the full campaign, their custody manifests in `backend/outputs/custody/` must be formally reconciled or re-assigned to permit `LOCKED_EVALUATION`, or the runner preflight contract must be aligned.
4. **`NEW_PROSPECTIVE_EXPERIMENT_REQUIRED`**:
   - If the sealed S24C-R3 experiment specification cannot be legally executed under its current frozen bindings, a new successor specification (e.g. S24D) incorporating prospective canary bindings must be drafted and sealed.

---

## 10. Dossier Artifact Inventory

The following 11 JSON forensic artifacts have been written to disk:
1. [`canary_decision_dossier_contract_inventory.json`](file:///home/shady/Vixana%20V6/backend/outputs/successor_preparation/protected_canary/canary_decision_dossier_contract_inventory.json)
2. [`canary_decision_dossier_58_task_custody.json`](file:///home/shady/Vixana%20V6/backend/outputs/successor_preparation/protected_canary/canary_decision_dossier_58_task_custody.json)
3. [`canary_decision_dossier_successor_runner_requirements.json`](file:///home/shady/Vixana%20V6/backend/outputs/successor_preparation/protected_canary/canary_decision_dossier_successor_runner_requirements.json)
4. [`canary_decision_dossier_v2_authority_analysis.json`](file:///home/shady/Vixana%20V6/backend/outputs/successor_preparation/protected_canary/canary_decision_dossier_v2_authority_analysis.json)
5. [`canary_decision_dossier_science_vs_operational.json`](file:///home/shady/Vixana%20V6/backend/outputs/successor_preparation/protected_canary/canary_decision_dossier_science_vs_operational.json)
6. [`canary_decision_dossier_selection_rules.json`](file:///home/shady/Vixana%20V6/backend/outputs/successor_preparation/protected_canary/canary_decision_dossier_selection_rules.json)
7. [`canary_decision_dossier_custody_exemptions.json`](file:///home/shady/Vixana%20V6/backend/outputs/successor_preparation/protected_canary/canary_decision_dossier_custody_exemptions.json)
8. [`canary_decision_dossier_reachability.json`](file:///home/shady/Vixana%20V6/backend/outputs/successor_preparation/protected_canary/canary_decision_dossier_reachability.json)
9. [`canary_decision_dossier_existing_options.json`](file:///home/shady/Vixana%20V6/backend/outputs/successor_preparation/protected_canary/canary_decision_dossier_existing_options.json)
10. [`canary_decision_dossier_invalid_authority_status.json`](file:///home/shady/Vixana%20V6/backend/outputs/successor_preparation/protected_canary/canary_decision_dossier_invalid_authority_status.json)
11. [`canary_decision_dossier_final_matrix.json`](file:///home/shady/Vixana%20V6/backend/outputs/successor_preparation/protected_canary/canary_decision_dossier_final_matrix.json)
12. Comprehensive Report: [`g6_protected_canary_decision_dossier.md`](file:///home/shady/Vixana%20V6/backend/outputs/successor_preparation/protected_canary/g6_protected_canary_decision_dossier.md) (mirrored to [`docs/architecture/v6/audits/g6_protected_canary_decision_dossier.md`](file:///home/shady/Vixana%20V6/docs/architecture/v6/audits/g6_protected_canary_decision_dossier.md)).

---

**ABSOLUTE STOP ENFORCED. ROOT ATTESTATION HAS NOT BEEN RUN. DOSSIER IS COMPLETE AND READY FOR HUMAN ARCHITECTURAL DECISION.**
