# G6-SUCCESSOR-PRE2-R4-HR1: Final R4 Pre-Timestamp Forensic Reconciliation

**Step Identifier**: `G6-SUCCESSOR-PRE2-R4-HR1`  
**Step Title**: Final R4 Pre-Timestamp Forensic Reconciliation — Exposure-Only Vertex Identity, Dataset-Frame Reconstruction, Frozen Metadata Coverage, and H_PREREG_R4 Integrity  
**Audit Mode**: `STRICTLY READ-ONLY FORENSIC REVIEW`  
**Candidate Hash Evaluated**: `H_PREREG_R4 = 37aa76d9d61f8fa6efd18727df3ce3b5d2850ea68dedb571cec87dc3cee77720`  
**Subordinate Manifest Merkle Root**: `84c1bdf43a7bd92095798e56328a0156ab0bc178ea946fca6ac71818e25f4ef7`  
**Task Catalog Membership Digest (R3 Frozen)**: `d282f97a18f835110b321c0e015ade67d26c49bfa224bf42364acb0485b9a6cd`  
**Task Catalog Raw SHA-256 (R3 Frozen)**: `8b2e23aab997aacf2a0a848f43ba7669dcfb83ac29972149632f85e00a83d71b`  
**Dataset Catalog Membership Digest (R4 Frozen)**: `e50a5ac6e05d774df69607618e1955b0e92a841a987aff2446880d2b17fcf608`  
**Dataset Graph Frame Membership Digest (R4 Frozen)**: `7e6ec5a09cd30bd1ae49d00e1e3d85294891762b9bf51626d81fe3b94d0d9d52`  
**Mechanism Identity Digest**: `e81935912001f0916cb2f0e53ad808f8fcba3239eae1118adde382b95b4bd878`  
**Investigation Timestamp**: `2026-09-28T17:30:00Z`  
**Status**: `STEP_STATUS: PASS`  
**Final Classification**: `FINAL_CLASSIFICATION: PRE2_R4_FINAL_PRETIMESTAMP_RECONCILED`  
**H_PREREG_R4 Valid for Timestamp**: `YES`  
**Exposure Vertex Identity Valid**: `YES`  
**Exposure-Only Vertex Count**: `1` (`did = 0`)  
**Dataset Catalog Complete**: `YES`  
**Dataset Graph Frame Reconstructed Exact**: `YES`  
**Frozen Hard-Edge Metadata Complete**: `YES`  
**Task-Dataset Frame Join Valid**: `YES`  
**Cryptographic DAG Exact**: `YES`  
**Mechanism Parity Exact**: `YES`  
**Ready for External Timestamp**: `YES`  
**External Timestamp Completed**: `NO`  
**Stop Marker**: `WAITING_FOR_EXTERNAL_PREREG_TIMESTAMP`  

---

## 1. Executive Summary

This forensic audit evaluated candidate pre-registration commitment `H_PREREG_R4` (`37aa76d9d61f8fa6efd18727df3ce3b5d2850ea68dedb571cec87dc3cee77720`) across all 12 forensic dimensions specified in the protocol.

### Key Confirmations:
1. **Exposure-Only Vertex `did: 0` is Authenticated and Non-Sentinel**:
   Forensic tracing confirmed that `did: 0` is not an uninitialized placeholder, sentinel, or missing-value substitute. It represents the historical local benchmark classification dataset `test/nada test/train.csv` (NFL Combine "Drafted" dataset, 3,477 rows, 16 features), which was used in V4 exploration and V5 pipeline baseline calibration. Because it is a local dataset without an OpenML ID, it was assigned ID 0 in `successor_development_exposure_inventory.json`. It is strictly retained in the graph universe as an `EXPOSURE_ONLY_VERTEX` to prevent any prospective OpenML upload of the same dataset from evading cross-family row-conflict quarantine.
2. **Exposure Ledger Exactness Verified (78 datasets)**:
   Mechanically verified 78 unique dataset IDs in the exposure inventory (range: 0 to 42,742). Exactly 1 dataset (`did: 0`) is absent from the OpenML catalog and represented as an exposure-only vertex. 0 fabricated IDs.
3. **100% Pre-Cutoff Frame Reconstruction**:
   Independently parsed all 24,403 `upload_date` timestamps in `successor_dataset_catalog_snapshot_r4.json`. 100% (24,403/24,403) are valid ISO timestamps $\le 	ext{2026-09-28T00:00:00Z}$. The latest upload timestamp in the catalog is `2026-09-27T00:00:00Z`. Exactly 0 datasets are post-cutoff, missing, or unparsable.
4. **Complete Raw Dataset Catalog (24,403 Datasets)**:
   Direct audit of `openml_dataset_catalog_raw_status_all_r4.json` confirmed 24,403 raw records, 24,403 unique IDs, 0 duplicates, 0 conflicting duplicates, min did = 1, max did = 47,317. Terminal pagination probe verified at offset 24403 with HTTP 412 code 482 (0 truncation).
5. **Canonical Membership Digests Rebuilt Bit-Exact**:
   - `DATASET_CATALOG_MEMBERSHIP_SHA256`: `e50a5ac6e05d774df69607618e1955b0e92a841a987aff2446880d2b17fcf608` (exact match).
   - `DATASET_GRAPH_FRAME_MEMBERSHIP_SHA256`: `7e6ec5a09cd30bd1ae49d00e1e3d85294891762b9bf51626d81fe3b94d0d9d52` (exact match, 24,404 vertices).
6. **Task-Dataset Frame Join Verified 100% Closed**:
   All 5,925 frozen tasks from `FROZEN_TASK_CATALOG_SNAPSHOT_R3` point to datasets that belong to `FROZEN_DATASET_GRAPH_FRAME_R4`. Exactly 0 tasks reference out-of-frame datasets.
7. **Cryptographic DAG & Merkle Root Exact**:
   Subordinate manifest Merkle root `84c1bdf43a7bd92095798e56328a0156ab0bc178ea946fca6ac71818e25f4ef7` and `H_PREREG_R4 = 37aa76d9d61f8fa6efd18727df3ce3b5d2850ea68dedb571cec87dc3cee77720` recomputed with 100% bit-exact equality.
8. **Side Effects Strictly Zero**:
   0 production source modifications, 0 model sends, 0 learner fits, 0 real graph construction, 0 final rosters.

---

## 2. Audit 1: Detailed Tracing of Exposure-Only Vertex `did: 0`

| Question | Forensic Finding | Evidence / Citation |
|---|---|---|
| **1. Is did=0 a real OpenML dataset?** | **NO** | OpenML auto-increment dataset IDs start at 1. OpenML API returns HTTP 412 for `/data/0`. |
| **2. Is it an explicitly defined non-OpenML exposure vertex?** | **YES** | Represents local benchmark dataset `test/nada test/train.csv` (NFL Combine "Drafted"). |
| **3. What exact artifact created this identity?** | [`successor_development_exposure_inventory.json`](file:///home/shady/Vixana%20V6/backend/outputs/successor_preparation/successor_pre1/successor_development_exposure_inventory.json) | Task entry: `task_id: 0, underlying_dataset_id: 0, dataset_name: nada_test_drafted`. |
| **4. Is it a sentinel / placeholder / substitute?** | **NO** | Not a null, NaN, None, or uninitialized variable. It corresponds to an actual 332,856-byte CSV file. |
| **5. Does it have real dataset bytes & metadata?** | **YES** | Shape: (3,477 rows, 16 columns), target `Drafted`, located at `/home/shady/Vixana/test/nada test/train.csv`. |
| **6. Can it participate in E1–E6?** | **YES** | Can form E2 (raw file SHA256), E3 (canonical table identity), E4 (multiset subset), and E5 (`local:` URL) edges. |
| **7. Can it participate in row-conflict fingerprinting?** | **YES** | **Primary Purpose**: Quarantines any clean candidate OpenML family that shares rows with development data. |
| **8. Can it collide with future/invalid OpenML identities?** | **NO** | OpenML dataset IDs are strictly positive integers ($\ge 1$). OpenML API rejects `did: 0`. |

**Verdict**: `EXPOSURE_VERTEX_IDENTITY_VALID: YES`. The exposure-only vertex `did: 0` is a genuine, deliberately bound scientific exposure identity required to preserve row-conflict quarantine.

---

## 3. Audit 2: Exposure Ledger Exactness

- Total unique dataset IDs in exposure ledger: **78**
- Minimum `did`: **0**
- Maximum `did`: **42,742**
- Number absent from frozen OpenML catalog: **1** (`did: 0`)
- Number represented as exposure-only vertices: **1** (`did: 0`)
- Durable Historical Provenance: Bound in `successor_development_exposure_inventory.json` (canonical digest `4abac6a894e0306df9a4891176b5a37f59ef1c9b26f59bf53c4d7ec6a03b6038`).
- Fabricated IDs: **0**.

---

## 4. Audit 3: Upload-Date Frame Reconstruction

Independent parsing of all records in `successor_dataset_catalog_snapshot_r4.json`:
- `upload_date <= 2026-09-28T00:00:00Z`: **24,403** (100.0%)
- `upload_date > 2026-09-28T00:00:00Z`: **0** (0.0%)
- Missing `upload_date`: **0**
- Unparsable `upload_date`: **0**
- Latest upload date in catalog: `2026-09-27T00:00:00Z` (did 208).
- **Mechanical Explanation**: The snapshot was acquired prospectively on `2026-09-28T15:02:37Z`. At that time, all existing OpenML datasets had upload dates on or before `2026-09-27`. Consequently, 100% of the catalog records satisfy the pre-cutoff criterion.

---

## 5. Audit 4: Dataset Catalog Completeness

Audit of raw response archive `openml_dataset_catalog_raw_status_all_r4.json` (16,998,859 bytes; SHA256: `c7df6984...`):
- Total raw records: **24,403**
- Unique `did` values: **24,403**
- Duplicate `did` values: **0**
- Conflicting duplicate records: **0**
- Minimum `did`: **1**
- Maximum `did`: **47,317**
- Terminal Probe Verification: Probe at `offset/24403/limit/10` returned OpenML HTTP 412 code 482 ("No results"). Slice `24400-24403` returned exactly 3 datasets ending at did 47317. Zero truncation.

---

## 6. Audit 5: Canonical Membership Rebuild

1. Recomputed `DATASET_CATALOG_MEMBERSHIP_SHA256` from raw integer array `[1, 2, ..., 47317]`:
   $$	ext{Derived Digest} = 	ext{e50a5ac6e05d774df69607618e1955b0e92a841a987aff2446880d2b17fcf608} \quad (	ext{EXACT MATCH})$$
2. Recomputed `DATASET_GRAPH_FRAME_MEMBERSHIP_SHA256` from union of raw catalog IDs and exposure ledger IDs `[0, 1, 2, ..., 47317]`:
   $$	ext{Derived Digest} = 	ext{7e6ec5a09cd30bd1ae49d00e1e3d85294891762b9bf51626d81fe3b94d0d9d52} \quad (	ext{EXACT MATCH})$$

---

## 7. Audit 6: Frozen Metadata Coverage

- `did`: 24,403 / 24,403 (100% present, integer > 0)
- `name`: 24,403 / 24,403 (100% present, Unicode string)
- `version`: 24,403 / 24,403 (100% present, integer)
- `upload_date`: 24,403 / 24,403 (100% present, ISO string)
- `status`: 24,403 / 24,403 (100% present, string)
- `format`: 24,403 / 24,403 (100% present, string)
- `original_data_url`: String for all records (empty string when not supplied by uploader; Rule E5 applies only when a non-empty dataset-specific URL is present)
- `file_id`: 24,399 / 24,403 present. Exactly 4 records have `file_id: null` (dids 23411, 40510, 40521, 40748), which are inactive datasets with no data file on OpenML. Under the protocol, unparsable/unreachable datasets trigger `HARD STOP: FAMILY_GRAPH_INCOMPLETE` only if required by a candidate or bridge.
- `md5_checksum`: Metadata only; Rule E2 strictly uses SHA256 of downloaded raw bytes.

---

## 8. Audit 7: E1 / E5 Immutability

Reconfirmed mechanically:
- Rule E1 evaluates solely against frozen dataset names from `successor_dataset_catalog_snapshot_r4.json`.
- Rule E5 evaluates solely against frozen `original_data_url` from `successor_dataset_catalog_snapshot_r4.json`.
- Simulated live mutations (renaming datasets or editing URLs) trigger `DATASET_DEFINITION_DRIFT` but leave family graph topology completely unchanged.

---

## 9. Audit 8: Task → Dataset Frame Join

Reconciled all 5,925 tasks in `successor_task_catalog_snapshot_r3.json` against `successor_dataset_graph_frame_membership_r4.json`:
- Tasks whose underlying `did` is present in graph frame: **5,925** (100.0%)
- Tasks whose underlying `did` is absent from graph frame: **0** (0.0%)
- Absent dataset IDs: `[]` (empty set)
- **Verdict**: `TASK_DATASET_FRAME_JOIN_VALID: YES`.

---

## 10. Audit 9: Exposure Propagation

- The exposure-only vertex `did: 0` (`test/nada test/train.csv`) participates as an immutable vertex in graph universe $U$.
- If `did: 0` shares rows with any prospective OpenML candidate, the cross-family conflict graph labels the candidate as `ROW_OVERLAP_AMBIGUOUS` and quarantines it.
- If `did: 0` cannot be fingerprinted at runtime, the protocol enforces `HARD STOP: FAMILY_GRAPH_INCOMPLETE`.

---

## 11. Audit 10: Cryptographic DAG & Merkle Integrity

All 8 cryptographic invariants recomputed bit-exact from disk:
1. `openml_dataset_catalog_raw_status_all_r4.json` SHA256: `c7df6984a4af1ba7ded2b2fe7b52394c9867a37564120abb112a42feb6b85e68`
2. `openml_dataset_details_raw_r4.json` SHA256: `69fc4121d11805227a3e3342c2d158fd41793ed7366477673c9d19f7a6b6618f`
3. Raw Response Manifest Root: `8f74b16d01765f5f741d1a3b0f45b45537505f4d18357bae9fd079020aa2067c`
4. Canonical Dataset Catalog Snapshot RFC8785 Digest: `a0ae9e94ea08a08629f008aa151004980b01af35bacf6574947b9767d6d607f3`
5. Dataset Catalog Membership Digest: `e50a5ac6e05d774df69607618e1955b0e92a841a987aff2446880d2b17fcf608`
6. Dataset Graph Frame Membership Digest: `7e6ec5a09cd30bd1ae49d00e1e3d85294891762b9bf51626d81fe3b94d0d9d52`
7. Subordinate Manifest Merkle Root: `84c1bdf43a7bd92095798e56328a0156ab0bc178ea946fca6ac71818e25f4ef7`
8. Locked Preregistration Commit Hash:
   $$\mathbf{H\_PREREG\_R4} = \mathbf{37aa76d9d61f8fa6efd18727df3ce3b5d2850ea68dedb571cec87dc3cee77720} \quad (	ext{EXACT MATCH})$$

---

## 12. Audit 11: Scientific Contract & Mechanism Parity

- **Metric**: Native Binary Log Loss clipped to $[10^{-15}, 1 - 10^{-15}]$.
- **Effect Scale**: `SYMMETRIC_RELATIVE_EFFECT/v1` (`a7ca4fdfe5b6d8650853b01930dc6f4aa297d1c48f6e05c31eb605b8e8ddd7d4`).
- **Primary Hypothesis Test**: `PAIRED_TASK_MEAN_T`, alternative `GREATER`, tail `ONE_SIDED`, $H_0 \le 0, H_1 > 0$, $lpha = 0.05$.
- **Power**: $N = 101$, Cohen's $d = 0.25$, power = `0.802493`. Zero floor rescue.
- **Mechanism Identity**: `e81935912001f0916cb2f0e53ad808f8fcba3239eae1118adde382b95b4bd878` (0 differences with S24C-R3).

---

## 13. Audit 12: Side Effect Invariants

| Invariant | Status | Detail |
|---|---|---|
| Production Source Modifications | PASS | Exactly `0` tracked modifications in `backend/automl` or core source. |
| Predictive Outcomes Evaluated | PASS | Strictly `0` (outcome-blind design). |
| Real Family Graph Construction | PASS | Strictly `0` (deferred to post-timestamp preflight). |
| Candidate Survival Count | PASS | Strictly `0`. |
| MODEL_ADMISSIBLE Population Count | PASS | Strictly `0`. |
| Final Roster Selected | PASS | Strictly `NONE` (`FINAL_ROSTER_SELECTED: NO`). |
| Custody Manifests Created | PASS | Strictly `0`. |
| Successor Experiment ID | PASS | Strictly `UNASSIGNED`. |
| Model Sends & Learner Fits | PASS | Strictly `0`. |
| Root Attestation Executed | PASS | Strictly `0` (`sudo` attestation not run). |
| External Timestamp Completed | PASS | Strictly `NO` (`WAITING_FOR_EXTERNAL_PREREG_TIMESTAMP`). |

---

## 14. Conclusion & Timestamp Readiness

Candidate `PRE2-R4` (`37aa76d9d61f8fa6efd18727df3ce3b5d2850ea68dedb571cec87dc3cee77720`) has successfully satisfied all 12 forensic audits. The presence of `did: 0` as an `EXPOSURE_ONLY_VERTEX` is authenticated as a necessary and deliberately bound scientific identity representing development fixture `test/nada test/train.csv`. The prospective frame is completely closed on both task and dataset dimensions.

`H_PREREG_R4` is **fully verified and ready for external public timestamping**.
