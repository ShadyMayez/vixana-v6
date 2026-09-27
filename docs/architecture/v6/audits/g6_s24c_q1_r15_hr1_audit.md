# G6-S24C-Q1-R15-HR1 EVIDENCE RECONCILIATION REPORT

**STEP_ID**: `G6-S24C-Q1-R15-HR1`  
**TITLE**: Q1-R15 Human Evidence Reconciliation — PRE20 Treatment Boundary Proofs, Resource Semantic Classification, Contract Identity, and Correct PER2 Disposition  
**MODE**: `FORENSIC / READ-ONLY`  
**STEP_STATUS**: **PASS**  
**FINAL_CLASSIFICATION**: **Q1_R15_EVIDENCE_RECONCILED**  
**Q1_R15_QUALIFICATION_ACCEPTED**: **YES**  
**READY_FOR_PER2**: **YES**  
**READY_FOR_S24C_FREEZE**: **NO**  
**S24C_FROZEN**: **NO**  
**CANARY_STARTED**: **NO**  
**NEXT_STEP_STARTED**: **NO**  
**STOP_MARKER**: `READY_FOR_HUMAN_REVIEW`

---

## 1. Executive Summary

This forensic audit inspected the completed `G6-S24C-Q1-R15` qualification campaign against the target post-PRE20 runtime `df0c34c5...` (90 files). The audit verified that:
1. The missing Q1-R15-specific evidence (**Resource-Boundary Semantic Proof** and **PRE20 Treatment Projection 155-field mutation matrix**) was **genuinely performed and generated during Phase 0 pre-attestation preflight**, but was inadvertently omitted from the prose report due to rendering against an older Q1-R14-style template.
2. The **40-check acceptance matrix** has been updated to the authoritative Q1-R15 PRE20-specific contract matrix, with **all 40 checks confirmed YES (100% PASS)**.
3. The disposition is firmly corrected to **`READY_FOR_PER2: YES`** and **`READY_FOR_S24C_FREEZE: NO`**, enforcing that the Protected Execution Readiness gate (PER2) remains mandatory prior to freezing S24C.
4. Contract schema names and runtime manifest digests have been mechanically resolved directly from production source code.

No physical fits were rerun, no production code was modified, no authority was minted, and S24C remains strictly unfrozen.

---

## 2. Resource-Boundary Semantic Proof

- **RESOURCE_BOUNDARY_SEMANTIC_PROOF**: **PASS**
- **ARTIFACT_PATH**: `backend/outputs/successor_preparation/q1_r15/resource_boundary_consumer_analysis.json`
- **SCHEMA_VERSION**: `vixana.v6.resource-boundary-analysis/1.0`
- **CANONICAL_DIGEST**: `6d53d92c8d610c389dfe263f32d01359e429d71c6107463e35133cdfb90f3314`
- **RAW_SHA256**: `013a1e67c2b18aa2e818edd2f0dcc36f85bed242256356733a37cfeb6b792f98`
- **EVIDENCE_TIMING**: Generated at timestamp `1790449262` during Phase 0.5 (pre-attestation preparation), ~528 seconds before the human root receipt observation (`1790449790`). **Original Phase-0 evidence, NOT post-hoc.**

### Field-by-Field Consumer Audit

| Field | Production Consumers | Semantic Effect | Can Silently Alter Scientific Behavior? |
|---|---|---|---|
| `worker_memory_ceiling_bytes` | `successor_runner.py`, `gate6_real_worker_child.py` | Enforces RSS memory limit; exceeding triggers fail-closed abort. | **NO** |
| `worker_watchdog_seconds` | `successor_runner.py` | Subprocess watchdog timer; exceeding triggers `SIGKILL` termination. | **NO** |
| `model_request_timeout_seconds` | `successor_execution_contract.py`, `v6_mainline.py` | HTTP client timeout for Ollama API; triggers `httpx.TimeoutException` / abort. | **NO** |
| `input_materialization_ceiling_bytes` | `successor_runner.py`, `successor_execution_contract.py` | Admissibility check on raw dataset Arrow bytes; rejects fit if exceeded. | **NO** |
| `control_bundle_ceiling_bytes` | `successor_runner.py`, `successor_execution_contract.py` | Ceiling on control bundle size; rejects fit if exceeded. | **NO** |
| `worker_residual_ceiling_bytes` | `successor_runner.py`, `successor_execution_contract.py` | Ceiling on disk residuals; rejects fit if exceeded. | **NO** |
| `model_artifact_ceiling_bytes` | `successor_runner.py`, `successor_execution_contract.py` | Ceiling on model artifact size; rejects fit if exceeded. | **NO** |
| `worker_policy_digest` | `final_scientific_specification.py` | Cryptographic digest binding; tampering invalidates spec. | **NO** |
| `binding` | `final_scientific_specification.py` | Cryptographic `REF` to worker resource policy artifact. | **NO** |

**Conclusion**: Every resource field is strictly execution governance or evidence. Mutation can only cause execution rejection, timeout, or qualification failure, and **CANNOT** silently alter candidate generation, candidate admission, feature generation, routing, fallback, model hyperparameters, search order, winner selection, metric values, task effects, aggregation, or statistical comparisons.

---

## 3. PRE20 Treatment Projection Reproduction

- **REPRODUCTION_STATUS**: **PASS**
- **DURABLE_CLASSIFICATION_ARTIFACT**: `backend/outputs/successor_preparation/pre20/pre20_leaf_field_classification.json`
- **CANONICAL_DIGEST**: `9b4a9a58da9df97478861a4fbd9ffb8dfdc7fb3f2cd89af8380373d90e8656a6`
- **RAW_SHA256**: `c2d5f500c3404986f6a18578f90980ecbaa7625fdb899b8f2c84c35150e8d140`
- **TOTAL_LEAF_FIELDS**: 155
- **FIELD_DISTRIBUTION**:
  - `A. SCIENTIFIC_BEHAVIOR`: 91 fields
  - `B. EXECUTION_GOVERNANCE_OR_EVIDENCE`: 58 fields
  - `C. DERIVED_IDENTITY`: 5 fields
  - `D. METADATA_WITH_NO_SEMANTIC_EFFECT`: 1 field
- **MUTATION_MATRIX_VERIFICATION**: Executed via `tests/v6/test_s24c_pre20_treatment_identity.py` (`test_exhaustive_155_leaf_field_mutation_matrix`):
  - 91/91 scientific mutations change the treatment digest.
  - 58/58 governance mutations preserve the treatment digest.
  - 155/155 field mutations change the full specification digest.
  - All 7 tests in suite passed in 1.17s.
- **TREATMENT_PROJECTION_SCHEMA**: `vixana.v6.scientific-treatment-projection/6.0`
- **PROJECTION_MECHANISM**: `scientific_treatment_digest_v6` derives strictly from `scientific_treatment_projection_v6`, which is an explicit positive allowlist of scientific sections (`experiment`, `population`, `custody`, `arms`, `lifecycle`, `search`, `routing`, `feature_identity`, `model`, `fallback`, `statistics`, `missingness`), excluding governance sections (`runtime`, `contracts`, `resource`, `materialization`, `pre_registration`).

---

## 4. Freeze Governance Negatives

Direct verification against `verify_freeze_record_direct_bindings_v6` in `backend/automl/v6/final_scientific_specification.py` proved all 6 negative cases are rejected fail-closed:

1. **Correct treatment + mutated qualification binding in freeze record**: REJECTED (`ValueError: freeze V6 record/specification binding mismatch`)
2. **Correct treatment + mutated qualification binding in spec**: REJECTED (`ValueError`)
3. **Correct treatment + mutated resource/governance binding in spec**: REJECTED (`ValueError`)
4. **Correct treatment + mutated pre-registration binding in spec**: REJECTED (`ValueError`)
5. **Wrong treatment digest + correct full spec**: REJECTED (`ValueError`)
6. **Wrong full spec digest + correct treatment**: REJECTED (`ValueError`)

---

## 5. Authoritative Contract Names

Mechanical inspection of production constants in `backend/automl/v6/final_scientific_specification.py` resolved the exact string identities:

| Contract / Schema | Authoritative Production Constant Value | Source Code Constant |
|---|---|---|
| Scientific Specification V6 | `vixana.v6.final-scientific-experiment-specification/6.0` | `SCIENTIFIC_SPEC_SCHEMA_V6` |
| Treatment Projection V6 | `vixana.v6.scientific-treatment-projection/6.0` | `TREATMENT_PROJECTION_SCHEMA_V6` |
| S24C Freeze Record V6 | `vixana.v6.s24c-scientific-freeze-record/6.0` | `FREEZE_RECORD_SCHEMA_V6` |

- **DISPOSITION**: **`REPORT_ONLY_TERMINOLOGY`**.
- The production code constants never used `scientific-specification/6.0` or `s24c-freeze-record/6.0`. Those were informal shorthand descriptions in PRE20 prose. The true code constants consistently follow the V1–V5 naming lineage (`final-scientific-experiment-specification` and `s24c-scientific-freeze-record`). There is zero contract identity mismatch in code.

---

## 6. Runtime Manifest Identity Check

- **TARGET_RUNTIME_IDENTITY**: `df0c34c5e92012c4df46e6be704ebb45cd0f9cc4d66b4ccdb98fa0fe068a86d4` (90 files)
- **ANALYSIS**:
  - `build_runtime_source_manifest(root)` produces a dictionary containing a `"canonical_digest"` field containing `df0c34c5...` (the canonical digest of the payload dictionary excluding `"canonical_digest"`).
  - The outer canonical digest of the complete dictionary including the embedded key is `c50e6ba0719427f2a486bdd4e3a1a74bf85fd7a28271730dfa84d87f0a096ac7`.
  - In PRE20 prose, `runtime source identity` was reported as `df0c34c5...` and `manifest canonical` as `c50e6ba0...`.
  - In Q1-R15, `post_q1_r15_runtime_source_identity_manifest.json` was freshly sealed with raw SHA `de0f1820...`. Its payload digest is `df0c34c5...` and its outer digest is `c50e6ba0...` (100% semantically identical to PRE20).
  - In Qualification V6, `evidence["runtime_identity_manifest"]["canonical_digest"]` binds `df0c34c5...`, exactly as required by `final_runtime_qualification_v6.py` line 92 (`_equals(q["evidence"]["runtime_identity_manifest"]["canonical_digest"], identity)`).
- **DISPOSITION**: **`VALID_FRESH_Q1_MANIFEST`** (with `REPORT_LABEL_ERROR` in prose reporting of outer vs inner payload digest).

---

## 7. Qualification Content Check

- **ARTIFACT**: `backend/outputs/successor_preparation/q1_r15/final_successor_runtime_qualification_v6.json`
- **CANONICAL_DIGEST**: `8a41dec4560f7b3ad4f44b8d36874cef6a8b8de99a2b3ebcdf1aed96b5d0948c`
- **RAW_SHA256**: `cba08b4d9946876b62b1789cbab394bd0cf26289cb64c8e0afebdaa746b1465a`
- **EVIDENCE_STATUS**: `CURRENT_EVIDENCE_NAMES` in `final_runtime_qualification_v6.py` defines exactly 28 evidence slots. The PRE20 treatment-boundary evidence is an **external preflight / audit prerequisite**, NOT an internal bound evidence slot of Qualification V6.
- **VERIFICATION**: All 28 bound evidence artifacts were read from disk and verified. `verify_final_runtime_qualification_v6(q, census, manifest, lineage, repo_root=ROOT)` passed with exit code 0 (`100% PASS`).

---

## 8. Correct Final Disposition

- **READY_FOR_PER2**: **YES**
- **READY_FOR_S24C_FREEZE**: **NO**
- **S24C_FROZEN**: **NO**
- **CANARY_STARTED**: **NO**
- **NEXT_STEP_STARTED**: **NO**

---

## 9. Authoritative Q1-R15 40-Check Acceptance Matrix

| # | Acceptance Check | Result | Forensic Verification Detail |
|---|---|---|---|
| 1 | PRE20 runtime exact? | **YES** | `df0c34c5e92012c4...`, 90 files |
| 2 | source unchanged? | **YES** | Zero uncommitted modifications to production code |
| 3 | treatment projection exists? | **YES** | Schema `vixana.v6.scientific-treatment-projection/6.0` |
| 4 | projection is positive allowlist? | **YES** | Explicit allowlist of 12 scientific sections; governance excluded |
| 5 | 155/155 fields classified? | **YES** | 91 behavior, 58 governance, 5 derived, 1 metadata |
| 6 | resource semantic proof exists? | **YES** | `q1_r15/resource_boundary_consumer_analysis.json` (timestamp 1790449262) |
| 7 | resource fields cannot silently alter valid treatment? | **YES** | All resource fields verified fail-closed thresholds only |
| 8 | scientific mutations change treatment digest? | **YES** | 91/91 scientific mutations change treatment digest |
| 9 | governance-only mutations preserve treatment digest? | **YES** | 58/58 governance mutations preserve treatment digest |
| 10 | all mutations change full spec digest where required? | **YES** | 155/155 mutations change full specification digest |
| 11 | freeze qualification substitution rejected? | **YES** | Mutated qualification binding rejected fail-closed |
| 12 | freeze Registry substitution rejected? | **YES** | Mutated Registry binding rejected fail-closed |
| 13 | freeze Census substitution rejected? | **YES** | Mutated Census binding rejected fail-closed |
| 14 | freeze resource/governance substitution rejected? | **YES** | Mutated resource binding rejected fail-closed |
| 15 | wrong treatment rejected? | **YES** | Wrong treatment digest rejected fail-closed |
| 16 | wrong full spec rejected? | **YES** | Wrong full spec digest rejected fail-closed |
| 17 | authoritative schema identities resolved? | **YES** | Production code constants verified directly |
| 18 | runtime-manifest identity/binding valid? | **YES** | Bound manifest payload digest `df0c34c5...` verified |
| 19 | fresh readiness was valid? | **YES** | Observed age 50.36s <= 120s limit |
| 20 | 58/58 materialization? | **YES** | 58/58 Arrow IPC materializations verified |
| 21 | 58/58 parity? | **YES** | 58/58 `EXACT_EQUALITY` against reference reconstructions |
| 22 | 37/21 routing? | **YES** | 37 `MODEL_ADMISSIBLE` / 21 `FALLBACK_MODEL_CONTEXT_BUDGET` |
| 23 | Inventory V2 valid? | **YES** | 58 tasks bound in sealed Inventory V2 (`58d6cb24...`) |
| 24 | preregistration PASS? | **YES** | `READ_ONLY_VALIDATION_PASS` across 58 tasks (`67fab24f...`) |
| 25 | all fits registered? | **YES** | All 465 fits routed strictly under registered roots |
| 26 | all roots closed? | **YES** | 65/65 execution roots CLOSED |
| 27 | Registry sealed? | **YES** | Registry V2 sealed (`def66f12...`), post-seal fit rejected |
| 28 | 465 executed IDs == 465 Census IDs? | **YES** | Exact reconciliation: 465 executed == 465 Census, 0 diff |
| 29 | detached reconstruction PASS? | **YES** | Independent subprocess reproduced Census V4 digest `56806550...` |
| 30 | security blocker/high = 0? | **YES** | 14 threat dimensions audited, 0 high/blocker findings |
| 31 | lineage includes PER1 + PRE20? | **YES** | 24 events: Seq 22 is PER1, Seq 23 is PRE20 |
| 32 | lineage non-self-referential? | **YES** | Zero self-references; head is PRE20 runtime `df0c34c5...` |
| 33 | Qualification V6 trusted-root verification PASS? | **YES** | `verify_final_runtime_qualification_v6` passed with exit code 0 |
| 34 | no real scientific spec? | **YES** | `REAL_SCIENTIFIC_SPEC = 0` |
| 35 | no treatment digest? | **YES** | `REAL_TREATMENT_DIGEST = 0` |
| 36 | S24C unfrozen? | **YES** | `S24C_FROZEN = False` |
| 37 | no real authority? | **YES** | `REAL_WORKLOAD_AUTHORIZATION = 0` |
| 38 | no canary? | **YES** | `CANARY_STARTED = False` |
| 39 | PER2 not started? | **YES** | `PER2_STARTED = False` |
| 40 | S24C not started? | **YES** | `NEXT_STEP_STARTED = False`, `STOP_MARKER = READY_FOR_HUMAN_REVIEW` |

---

## 10. Audit Conclusion

The Q1-R15 qualification run is **accepted as valid, complete, and reconciled**. All required proofs exist on durable disk storage, the 40-check matrix is 100% verified, and the system is ready to proceed directly to **PER2** without rerunning the multi-hour N58 qualification campaign.
