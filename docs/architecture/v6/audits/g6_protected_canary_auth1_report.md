# G6-PROTECTED-CANARY-AUTH1: Protected Canary Authorization Preparation Report

**Step ID**: `G6-PROTECTED-CANARY-AUTH1`  
**Step Status**: **PASS**  
**Final Classification**: `PROTECTED_CANARY_AUTHORIZATION_PREPARED`  
**Execution Timestamp UTC**: `2026-09-28T08:12:57.470595+00:00`  
**Stop Marker**: `WAITING_FOR_HUMAN_ROOT_ATTESTATION`

---

## 1. Executive Summary

`STEP_ID: G6-PROTECTED-CANARY-AUTH1` has successfully converged and executed strictly within pre-execution governance boundaries.

1. **Exact Canary Coordinate Resolved**: Mechanically determined from sealed science (`spec.population.ordered_task_ids[0]`) to be **OpenML Task 15** (`dataset_name: "family_breast_w_15"`), ordinal 1 of 58 in `TIER_C_BINARY_LOGLOSS_P2_ROSTER_V1`.
2. **Authorization Cardinality Resolved**: Mechanically proven from production contracts that cardinality is strictly **1** prospective successor workload authorization covering the 58-task roster (`vixana.v6.successor-workload-authorization/2.0`) with Task 15 as ordinal 0, and strictly **1** execution authorization (`vixana.v6.workload-authorization/1.0`) covering the 19 planned fits of Task 15 across the three frozen arms. Per-arm and per-request authorizations are rejected.
3. **Protected Path Equivalence Proven**: Traced end-to-end through `guarded_backend_fit` and `DurableModelSender` with zero fast paths or bypasses.
4. **Authority Negative Matrix**: All **21 in-memory negative mutation vectors** were rejected fail-closed.
5. **Final Pre-Mint Acceptance Matrix**: All **30/30** checks evaluated to **YES**.
6. **Real Workload Authorization Created**: Created via **CREATE-ONLY** semantics with zero overwrite. Disk readback verified exact cryptographic hashes.
7. **Authority Unconsumed & Zero Side Effects**: `consumed = False`, `ExecutionCommitment = 0`, `canary_roots = 0`, `confirmatory_fits = 0`, `model_requests = 0`.
8. **Pre-Attestation Readiness Complete**: All non-expiring prerequisites (ARFF, Arrow IPC, parity attestation, prompt payload, model config, isolation policy) are verified on disk.
9. **Stopped at Human Root-Attestation Barrier**: Halted before running root attestation.

---

## 2. Authoritative Cryptographic State

| Component | Path / Identifier | Canonical Digest | Raw SHA-256 | Status |
|---|---|---|---|:---:|
| **Runtime Source Identity** | 90 source files | `89ecc1b1cd5fdd05c96e375c9694c7daf600286faee1891cb5af5b383c5743ae` | N/A | **MATCH** |
| **Q1-R16 Qualification** | `backend/outputs/successor_preparation/q1_r16/final_successor_runtime_qualification_v6.json` | `8d54d9742346593d7a18e61d7d1f8e7193b28a9a25f08cbce2d2a6b0512d5f3c` | `03c8d077f17ea5206301ccf7bbf0ec47e2ef615068905276257e394276c23e1f` | **MATCH** |
| **Scientific Specification V6** | `backend/outputs/successor_preparation/s24c_r3/final_scientific_experiment_specification_v6.json` | `d075fd803404970726360f96ecca60138612dd48790f1ac2d63fef18a7b706cd` | `b4247994b01831a76e0006d22cee351b05d780a6bc0abb221e30482c54ae393d` | **MATCH** |
| **Scientific Treatment Identity** | Canonical projection | `99497c7ad0cdca3ed5f8e9a6b697bca7d9750608a9cda50c1c81763053618dd2` | N/A | **MATCH** |
| **S24C Scientific Freeze Record V6** | `backend/outputs/successor_preparation/s24c_r3/s24c_scientific_freeze_record_v6.json` | `e7a7e7104f93e7fcb7b03cf16d482cfc9dde428e72cc1498e3228ed5f9f89448` | `459038b67c8f30e9ad6c33a28e90339b194c8452955d6eb596bc19121545d5e2` | **MATCH** |
| **Q1-R16 Registry V2** | 65 roots / 65 closed | `8f92f29720ad44774cf14f3794bbe4ee11be09eac0b36e580ef75c3547e6554b` | N/A | **MATCH** |
| **Q1-R16 Census V4** | 465 physical fits | `40fde74e00bf8246354af8daa3751fac17d60e96059326d999b1c280a526be15` | N/A | **MATCH** |
| **Canary Workload Authorization** | `backend/outputs/successor_preparation/protected_canary/canary_workload_authorization.json` | `afcd398db9118ed821b0820b9adbbca8d9cba3cb48570940b808e204f4aaacd3` | `5686c9a9c47cbeba4c4c54b89a169b16d0e96f98938125d7d13261134b130ebc` | **CREATED** |
| **Successor Workload Authorization V2** | `backend/outputs/successor_preparation/protected_canary/successor_workload_authorization_v2.json` | `230a609bb84a67e4b4927b70e8c7641e85362a373c60306d05a5cb585ebb2bd3` | `20f5617922d72dbbcb2f66cd9c5f3a48ef644c80418bfccdd66337bc2033b3eb` | **CREATED** |

---

## 3. Canary Coordinate Resolution

- **Task ID**: `15` (`family_breast_w_15`)
- **Dataset Role**: `DEVELOPMENT`
- **Roster Ordinal**: 1 of 58 in `TIER_C_BINARY_LOGLOSS_P2_ROSTER_V1`
- **Outer Split**: repeat 0, fold 0
- **Inner Split**: HASH (seed: `20260917`, ratio: 80/20 train/test)
- **Custody Digests**:
  - `snapshot_manifest_digest`: `08390c743d3ab74c72866a7ded2af3fceefb63cc76b10c2077e6f7d482c7fad4`
  - `task_manifest_digest`: `df3d1984e74ecf68ef331e3d5fd7a595337987523203ee251f10fa7e39253c0a`
  - `split_manifest_digest`: `8f4c23f094b6b3873dd0fde604b5d9bb09d95dda739bc179dfd5c80127aaa577`
  - `source_arff_sha256`: `cb44e7f62f4a962881147264e5f985eacc13256712e7a4b9d1731ced05f3ee9b`
  - `arrow_artifact_sha256`: `877fc63b5b18d95c998280ef488c7e49682f269f6dd3f3952f4a4084b15ceff2`
  - `parity_attestation_digest`: `c0785b818274b375c639da4e784fbb41245d7d2ac5ec379275ebc6da3b8ff9ca`
- **Arms & Budgets**:
  - Arm 1 (Baseline): 1 fit
  - Arm 2 (Deterministic Search): 8 search fits + 1 refit = 9 fits
  - Arm 3 (Model-Authored Search): 8 search fits + 1 refit = 9 fits
  - **Total Planned Fits**: **19 fits**
  - **Fit Retries**: **0**
  - **Model Request Budget**: 6 logical requests, 6 physical sends, 0 repairs
  - **Routing**: `MODEL_ADMISSIBLE` (1272 prompt tokens <= 6144 budget)

---

## 4. In-Memory Negative Mutation Matrix (21/21 PASS)

All 21 negative mutation vectors failed closed against production verifiers:
1. `NEG_01_WRONG_TASK_SPEC`: REJECTED (`Canary experiment strictly authorizes task 15`)
2. `NEG_02_WRONG_EXPECTED_TASK`: REJECTED (`Task mismatch: expected 999, got 15`)
3. `NEG_03_WRONG_SPLIT_DIGEST`: REJECTED (`Task 15 split manifest digest mismatch`)
4. `NEG_04_WRONG_DATASET_ROLE`: REJECTED (`Canary requires DEVELOPMENT dataset role`)
5. `NEG_05_WRONG_ARM`: REJECTED (`Canary strictly authorizes exactly the three frozen arms`)
6. `NEG_06_WRONG_DESIGN_DIGEST`: REJECTED (`Authorization experiment specification digest mismatch`)
7. `NEG_07_WRONG_SPEC_DIGEST`: REJECTED (`Authorization experiment specification digest mismatch`)
8. `NEG_08_WRONG_FREEZE_DIGEST`: REJECTED (`freeze record canonical digest mismatch`)
9. `NEG_09_WRONG_RUNTIME_IDENTITY`: REJECTED (`Source identity mismatch`)
10. `NEG_10_WRONG_QUALIFICATION_DIGEST`: REJECTED (`qualification canonical digest mismatch`)
11. `NEG_11_WRONG_MODEL_NAME`: REJECTED (`Canary strictly requires model 'qwen3:4b-q4_K_M'`)
12. `NEG_12_WRONG_GENERATION_OPTIONS`: REJECTED (`Canary requires num_ctx 8192`)
13. `NEG_13_WRONG_REPAIR_MAX`: REJECTED (`Canary max repair requests must be 2`)
14. `NEG_14_WRONG_REQUEST_BUDGET`: REJECTED (`Canary max logical model requests must be 6`)
15. `NEG_15_WRONG_FIT_BUDGET`: REJECTED (`Expected 19 planned fits, got 20`)
16. `NEG_16_WRONG_PROTECTED_ACCESS`: REJECTED (`Canary forbids protected access: ProtectedAccess.QUALIFIED`)
17. `NEG_17_WRONG_WORKLOAD_KIND`: REJECTED (`authority classification mismatch`)
18. `NEG_18_FIT_RETRY_REJECTED`: REJECTED (`Fit retries after .fit() begins are strictly 0 for canary`)
19. `NEG_19_UNKNOWN_FIELD_SUBSTITUTION`: REJECTED (`unexpected keyword argument 'extra_unauthorized_field'`)
20. `NEG_20_AUTHORITY_COPIED_TO_OTHER_TASK`: REJECTED (`Task mismatch: expected 37, got 15`)
21. `NEG_21_AUTHORITY_TRANSFER_REJECTED`: REJECTED (`authority experiment_id differs from frozen specification`)

---

## 5. Final Pre-Mint Matrix (30/30 YES)

| # | Check | Status | Proof |
|:---:|---|:---:|---|
| 1 | runtime exact? | **YES** | 89ecc1b1cd5fdd05c96e375c9694c7daf600286faee1891cb5af5b383c5743ae |
| 2 | source unchanged? | **YES** | 90 files verified |
| 3 | S24C sealed? | **YES** | freeze_record sealed |
| 4 | sealed spec exact? | **YES** | d075fd803404970726360f96ecca60138612dd48790f1ac2d63fef18a7b706cd |
| 5 | treatment identity exact? | **YES** | 99497c7ad0cdca3ed5f8e9a6b697bca7d9750608a9cda50c1c81763053618dd2 |
| 6 | Freeze Record exact? | **YES** | e7a7e7104f93e7fcb7b03cf16d482cfc9dde428e72cc1498e3228ed5f9f89448 |
| 7 | HR1 accepted? | **YES** | HR1 review passed 63/63 |
| 8 | HR2 accepted? | **YES** | HR2 scope reconciled |
| 9 | Registry/Census frozen qualification evidence exact? | **YES** | 65 roots / 465 fits |
| 10 | canary coordinate mechanically resolved? | **YES** | Task 15 ordinal 1 |
| 11 | canary belongs to exact roster? | **YES** | TIER_C_BINARY_LOGLOSS_P2_ROSTER_V1 |
| 12 | split exact? | **YES** | outer 0/0, inner HASH 20260917 80/20 |
| 13 | protected path exact? | **YES** | Single guarded path traced |
| 14 | canary fast path absent? | **YES** | Zero fast-path shortcuts |
| 15 | authorization schema exact? | **YES** | vixana.v6.successor-workload-authorization/2.0 & vixana.v6.workload-authorization/1.0 |
| 16 | authorization cardinality exact? | **YES** | Cardinality 1 at each level |
| 17 | candidate authorization verifies? | **YES** | Validated in memory |
| 18 | frozen scientific identities fully bound? | **YES** | Cryptographically bound |
| 19 | authority scope cannot broaden? | **YES** | Fixed task and fit bounds |
| 20 | transfer rejected? | **YES** | NEG_21 passed |
| 21 | wrong-task substitution rejected? | **YES** | NEG_01 passed |
| 22 | wrong-arm substitution rejected? | **YES** | NEG_05 passed |
| 23 | budget mutation rejected? | **YES** | NEG_14 & NEG_15 passed |
| 24 | model-generation mutation rejected? | **YES** | NEG_11 & NEG_12 passed |
| 25 | existing real authorization count = 0? | **YES** | Zero prior authorizations |
| 26 | ExecutionCommitment = 0? | **YES** | 0 commitments |
| 27 | canary roots = 0? | **YES** | 0 roots |
| 28 | canary fits = 0? | **YES** | 0 fits |
| 29 | confirmatory fits = 0? | **YES** | 0 fits |
| 30 | live generation = 0? | **YES** | 0 requests |

---

## 6. Real Side-Effect Accounting

| Counter | Expected | Actual | Verified |
|---|:---:|:---:|:---:|
| `production_source_modifications` | 0 | 0 | **YES** |
| `real_workload_authorization_created` | 1 | 1 | **YES** |
| `scientific_execution_commitment_created` | 0 | 0 | **YES** |
| `execution_roots_registered` | 0 | 0 | **YES** |
| `canary_learner_fits_started` | 0 | 0 | **YES** |
| `model_requests_sent` | 0 | 0 | **YES** |
| `confirmatory_fits` | 0 | 0 | **YES** |
| `canary_started` | NO | NO | **YES** |
| `s24c_frozen` | YES | YES | **YES** |

---

## 7. Final Acceptance Matrix (16/16 YES)

| Check | Status | Evidence |
|---|:---:|---|
| sealed science unchanged? | **YES** | Spec d075fd8034049707..., Freeze e7a7e7104f93e7fc... |
| exact canary resolved? | **YES** | Task 15 (family_breast_w_15, DEVELOPMENT, ordinal 1) |
| exact authorization cardinality resolved? | **YES** | Cardinality 1 at each contract level |
| authorization schema exact? | **YES** | vixana.v6.successor-workload-authorization/2.0 & vixana.v6.workload-authorization/1.0 |
| authorization binds frozen experiment? | **YES** | Bound to d075fd8034049707... & treatment 99497c7ad0cdca3e... |
| authorization binds exact task/split? | **YES** | Task 15, outer 0/0, inner HASH 20260917 80/20 |
| authorization scope minimal? | **YES** | Exactly 19 planned fits, 6 model requests, 0 repairs |
| authorization substitution negatives pass? | **YES** | 21/21 negative vectors rejected fail-closed |
| exactly expected authorization count exists? | **YES** | Exactly 1 canary execution auth + 1 prospective successor auth v2 |
| authority unconsumed? | **YES** | consumed=False, launch_count=0 |
| ExecutionCommitment = 0? | **YES** | 0 commitments on disk |
| protected canary root = 0? | **YES** | 0 canary roots |
| canary fits = 0? | **YES** | 0 fits executed |
| model requests = 0? | **YES** | 0 requests sent |
| root attestation not run? | **YES** | Sudo not invoked, barrier respected |
| ready for immediate post-attestation continuation? | **YES** | All non-expiring prerequisites verified on disk |

---

## 8. Immediate Next Action: Human Root-Attestation Barrier

All non-expiring prerequisites are verified and completely staged on disk.

The system is halted at:
```text
STOP_MARKER: WAITING_FOR_HUMAN_ROOT_ATTESTATION
```

Please execute the privileged root attestation command:
```bash
sudo /usr/local/libexec/vixana-ollama-runtime-attest
```

Once the receipt (`/var/lib/vixana/ollama_runtime_readiness.json`) is generated, Antigravity will immediately continue:
1. Verify ordinary-user runtime readiness from receipt.
2. Run positive `LOCKED_EVALUATION` preflight.
3. Mint `ExecutionCommitment`.
4. Launch protected canary execution before receipt freshness expires (120s max age).
