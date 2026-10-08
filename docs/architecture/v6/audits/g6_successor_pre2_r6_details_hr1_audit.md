# Forensic Human Review: Full-Catalog Details Snapshot

**Step ID:** `G6-SUCCESSOR-PRE2-R6-CATALOG-DETAILS-HR1`  
**Step Mode:** READ-ONLY FORENSIC REVIEW  
**Input Catalog Frame:** `successor_dataset_catalog_snapshot_r4.json` (24,403 DIDs; Membership SHA-256: `e50a5ac6e05d774df69607618e1955b0e92a841a987aff2446880d2b17fcf608`)  
**Input Details Snapshot:** `successor_dataset_details_snapshot_r6.json` (SHA-256: `0ed713bfdd8f84fcbd35476b8e33909abd18f42d0b331ef3d1f6aab41a58457b`)  
**Input Details Manifest:** `successor_dataset_details_manifest_r6.json` (Root: `0bb4f7d44ce75ee640671c2d3515e81dd66dbed7ed57d67d3b660316be32eba8`)  
**Status:** **`PASS`**  
**Final Classification:** **`R6_FULL_CATALOG_DETAILS_HR1_ACCEPTED`**  
**Stop Marker:** **`READY_FOR_TARGETED_E2_COLLISION_VERIFICATION`**  

---

## 1. Executive Summary & Verification Matrix

This forensic human review evaluated the full-catalog dataset details acquisition artifacts produced by `G6-SUCCESSOR-PRE2-R6-CATALOG-DETAILS-CAPTURE`. Every single detail record across all 24,403 frozen OpenML DIDs was re-evaluated, re-classified, and mechanically verified against raw HTTP responses, canonical JSON representations, and cryptographic digests.

| Metric | Captured Claim | HR1 Recomputed Value | HR1 Forensic Status |
| :--- | :---: | :---: | :---: |
| **Catalog Membership Frame** | `24,403` | `24,403` | **EXACT MATCH** |
| **Total Captured Detail Records** | `24,403` | `24,403` | **EXACT MATCH** |
| **Unique DIDs** | `24,403` | `24,403` | **EXACT MATCH** |
| **Missing DIDs** | `0` | `0` | **ZERO DEFECT** |
| **Duplicate DIDs** | `0` | `0` | **ZERO DEFECT** |
| **Unclassified Transients** | `0` | `0` | **ZERO DEFECT** |
| **HTTP Status 200 Descriptions** | `24,399` | `24,399` | **EXACT MATCH** |
| **HTTP Status 412 Terminal Errors** | `4` | `4` | **EXACT MATCH** |
| **Valid MD5 Records** | `24,396` | `24,396` | **EXACT MATCH** |
| **Unknown MD5 Records** | `7` | `7` | **EXACT MATCH** |
| **Unique Valid MD5 Values** | `23,741` | `23,741` | **EXACT MATCH** |
| **MD5 Singletons** | `23,400` | `23,400` | **EXACT MATCH** |
| **MD5 Collision Groups** | `341` | `341` | **EXACT MATCH** |
| **DIDs in Collision Groups** | `996` | `996` | **EXACT MATCH** |
| **Max Collision Group Size** | `46` | `46` | **EXACT MATCH** |
| **Raw Materializability Proven** | `NO` | `NO` | **SEPARATED** |
| **Targeted E2 SHA-256 Allowed** | — | **`YES`** | **AUTHORIZED** |
| **R6 Preregistration Allowed** | `NO` | `NO` | **BLOCKED** |
| **PRE3 Allowed** | `NO` | `NO` | **BLOCKED** |

---

## 2. Audit 1 — Frame and Manifest Reproduction

Mechanical re-evaluation confirms:
1. `TOTAL_DETAIL_RECORDS` = `24,403`
2. `UNIQUE_DID_COUNT` = `24,403`
3. `MISSING_DIDS` = `0`
4. `DUPLICATE_DIDS` = `0`
5. $\mathtt{set(detail\_DIDs)} \equiv \mathtt{set(frozen\_catalog\_DIDs)}$
6. `DATASET_CATALOG_MEMBERSHIP_SHA256`:
   $$\mathtt{canonical\_digest(sorted\_dids)} = \mathtt{e50a5ac6e05d774df69607618e1955b0e92a841a987aff2446880d2b17fcf608}$$
7. `DETAILS_RESPONSE_MANIFEST_ROOT`:
   $$\mathtt{canonical\_digest(manifest\_entries)} = \mathtt{0bb4f7d44ce75ee640671c2d3515e81dd66dbed7ed57d67d3b660316be32eba8}$$
8. `DETAILS_SNAPSHOT_CANONICAL_SHA256`:
   $$\mathtt{canonical\_digest(dataset\_details)} = \mathtt{5a33ce4cac66e5f96434c4bb7bcbdac5c1fe7b6fc3559ea28f5d52be3a44d5e8}$$
9. `DETAILS_SNAPSHOT_RAW_SHA256`:
   $$\mathtt{sha256(raw\_file\_bytes)} = \mathtt{0ed713bfdd8f84fcbd35476b8e33909abd18f42d0b331ef3d1f6aab41a58457b}$$

---

## 3. Audit 2 — MD5 Classification Reproduction

Every record was independently re-evaluated according to the strict normative classification rule:
- `VALID_MD5`: Exactly 32 hexadecimal characters, normalized lowercase, non-empty, $\neq \mathtt{"0" * 32}$.
- `UNKNOWN_MD5`: Empty string, missing value, literal `"0"`, malformed hex string, or HTTP 412 / endpoint error.

Recomputed counts:
- `VALID_MD5_COUNT`: `24,396`
- `UNKNOWN_MD5_COUNT`: `7`
- Sum: `24,396 + 7 = 24,403` (Exact match).

**UNKNOWN_MD5 Sorted DID List:**
`[23411, 40510, 40521, 40748, 42250, 43036, 43086]`

**UNKNOWN_MD5 Membership Digest:**
$$\mathtt{canonical\_digest(unknown\_dids)} = \mathtt{cd5e818d8d682d24e454c221d6a377aab2ac190a7467cc574f553caf24e3ccf7}$$

---

## 4. Audit 3 — UNKNOWN_MD5 vs Unmaterializable Sets Are Distinct

A critical finding of this review is that the set of datasets with unknown MD5 signatures is **not** identical to the set of physically unmaterializable datasets:

$$\mathtt{UNKNOWN\_MD5\_SET} \neq \mathtt{KNOWN\_UNMATERIALIZABLE\_SET}$$

- $\mathtt{UNKNOWN\_MD5\_SET} = \{23411, 40510, 40521, 40748, 42250, 43036, 43086\}$
- $\mathtt{KNOWN\_UNMATERIALIZABLE\_SET} = \{23411, 40510, 40521, 40748, 42226, 43036, 43086\}$

**Key Distinctions:**
1. **DID `42226`** has a **VALID_MD5** (`820afd637c3f497dba9e624075f03e00`), but is physically unmaterializable (payload download returns HTTP 404).
2. **DID `42250`** has an **UNKNOWN_MD5** (reported literal `'0'`), but is physically accessible (download of `SuperRugbyData.sparse_arff` succeeds, yielding 2,049,187 bytes).

Therefore:
$$\mathtt{MD5\_STATUS\_USED\_AS\_MATERIALIZABILITY\_PROXY} = \mathtt{NO}$$
Metadata presence does not imply materializability, and metadata abnormality does not imply physical absence.

---

## 5. Audit 4 & 5 — Reproduction of Full MD5 Partition & Collision Groups

Grouping all 24,396 `VALID_MD5` records by exact normalized MD5 string independently reproduces:
- **`UNIQUE_VALID_MD5_COUNT`**: `23,741`
- **`MD5_SINGLETON_GROUP_COUNT`**: `23,400`
- **`MD5_COLLISION_GROUP_COUNT`**: `341`
- **`DIDS_IN_COLLISION_GROUPS_COUNT`**: `996`
- **`MAX_COLLISION_GROUP_SIZE`**: `46`

**Arithmetic Verification:**
- $23,400 \text{ (singletons)} + 996 \text{ (collision DIDs)} = 24,396 \text{ (valid-MD5 DIDs)}$
- $23,400 \text{ (singletons)} + 341 \text{ (collision groups)} = 23,741 \text{ (unique valid MD5 values)}$

**Collision Groups Digest:**
Reconstructing all 341 groups in deterministic canonical order yields:
$$\mathtt{MD5\_COLLISION\_GROUPS\_CANONICAL\_SHA256} = \mathtt{de6d6b4efde057e2573f102faaac50544504da51551fa806a68c46b2377c2f12}$$
Exact byte-level reproduction confirmed.

---

## 6. Audit 6 — MD5 Semantics Status & Terminology Correction

The scientific status of OpenML's `md5_checksum` remains:
$$\mathtt{OPENML\_MD5\_EXACT\_E2\_OBJECT\_SEMANTICS} = \mathtt{EMPIRICALLY\_SUPPORTED\_ONLY}$$

**Terminology Correction:**
The capture report narrative previously used the phrase *"provably disjoint"* for the 23,400 MD5 singletons. Under strict scientific review, this phrasing is **rejected as overly strong**. Because OpenML's server-side hash computation pipeline is empirically observed rather than mathematically proved against raw server source code, the correct normative designation is:
> **"Excluded under the accepted MD5 prefilter assumption"**

MD5 equality is never treated as an $E_2$ edge. Rule $E_2$ strictly remains:
$$E_2(A, B) \iff \mathtt{SHA256}(raw\_bytes(A)) == \mathtt{SHA256}(raw\_bytes(B))$$

---

## 7. Audit 7 — Zero-False-Negative Decision

**Decision:**
$$\mathtt{MD5\_MISMATCH\_ACCEPTED\_AS\_LOSSLESS\_E2\_PREFILTER} = \mathtt{YES}$$

**Scientific Justification:**
1. **Mathematical Invariant:** For any deterministic byte representation $B$, if two files are identical ($A = B$), then $MD5(A) \equiv MD5(B)$. Therefore, $MD5(A) \neq MD5(B) \implies A \neq B$ is a mathematical tautology.
2. **Empirical Uniformity:** In all audited OpenML datasets across R4, R5, and R6 where raw files were downloaded, `md5_checksum` matches the MD5 of the uncompressed raw payload.
3. **Negative Filter Only:** MD5 is never used to accept an $E_2$ identity; it is only used to exclude candidate pairs where the hashes differ.
4. **Conservative Wildcards:** All 7 records lacking a valid 32-hex MD5 remain unconstrained wildcards.

---

## 8. Audit 8 — Singleton Terminology Clarification

An **MD5 singleton** is strictly defined as:
> A dataset whose valid MD5 signature is shared by zero other valid-MD5 datasets in the catalog.

It does **not** mean:
- $E_2$ proven unique by SHA-256;
- Disjoint from the 7 `UNKNOWN_MD5` wildcards.

$$\mathtt{MD5\_SINGLETON\_EXCLUDES\_UNKNOWN\_MD5} = \mathtt{NO}$$

---

## 9. Audit 9 — UNKNOWN_MD5 Wildcard Analysis & Special Inspection of DID 42250

Forensic analysis of all 7 `UNKNOWN_MD5` DIDs:

| DID | Name | OpenML Status / Format | Raw Payload Status | Actual Raw Hashes | Tier-1 Lineage / Seed / Exposure Link |
| :---: | :---: | :---: | :---: | :---: | :--- |
| **`23411`** | `None` | `deactivated` | Inaccessible (412 Code 113) | None | Zero links. Excluded physical record. |
| **`40510`** | `None` | `deactivated` | Inaccessible (412 Code 113) | None | Zero links. Excluded physical record. |
| **`40521`** | `None` | `in_preparation` | Inaccessible (412 Code 113) | None | Shares name with DID 1493 ($E_1$). Preserved as metadata-only vertex. |
| **`40748`** | `None` | `deactivated` | Inaccessible (412 Code 113) | None | Referenced by Task 146246 ($E_5$). Inadmissible under `DEC_LOCK_09`. |
| **`42250`** | `SuperRugbyData` | `active` / `Sparse_ARFF` | **Accessible** (2,049,187 bytes) | MD5: `9a5d3f23...`<br>SHA256: `0ae6e32d...` | Zero task/exposure links. Non-tabular HTML scraping artifact (remediated in R6). |
| **`43036`** | `randombotng_svm` | `active` / `ARFF` | Inaccessible (403 Forbidden) | None | Zero task/exposure links. Preserved as metadata-only vertex. |
| **`43086`** | `Happy1` | `active` / `ARFF` | Inaccessible (403 Forbidden) | None | Zero task/exposure links. Preserved as metadata-only vertex. |

**Special Inspection of DID 42250:**
- OpenML metadata reported `md5_checksum: "0"`, placing it into `UNKNOWN_MD5`.
- Live download confirmed the physical payload is accessible (`2,049,187 bytes`).
- Inspection confirmed it is an HTML error page stored under `Sparse_ARFF`, already audited as provably non-tabular in `successor_schema_uncertainty_remediation_r6.json`.
- Its actual raw MD5 (`9a5d3f23348636e05391a3cf13460e40`) collides with **zero** other datasets in the 24,403 catalog.

---

## 10. Audit 10 — Re-verification of Known Unmaterializable Set

All 7 known unmaterializable records were verified against the details capture:

1. `23411`: HTTP 412 Code 113 (`Could not find data file record`). File ID: None.
2. `40510`: HTTP 412 Code 113 (`Could not find data file record`). File ID: None.
3. `40521`: HTTP 412 Code 113 (`Could not find data file record`). File ID: None.
4. `40748`: HTTP 412 Code 113 (`Could not find data file record`). File ID: None.
5. `42226`: HTTP 200 description, but payload returns HTTP 404. Valid MD5 (`820afd63...`). Singleton (0 collisions).
6. `43036`: HTTP 200 description, but payload returns HTTP 403. MD5 reported `'0'`.
7. `43086`: HTTP 200 description, but payload returns HTTP 403. MD5 reported `'0'`.

Metadata-only vertices are preserved for all 7 records to guarantee exposure propagation and graph completeness.

---

## 11. Audit 11 — Collision Download Scope & Targeted Verification Protocol

**Scope Evaluation:**
- **Total Valid-MD5 Collision Groups:** `341`
- **Total DIDs in Collision Groups:** `996`

**Programmatic Materialization Rule:**
Rather than unbounded full-catalog raw downloading, targeted physical materialization in step `G6-SUCCESSOR-PRE2-R6-E2-COLLISION-MATERIALIZATION` shall follow:
$$\mathtt{TARGETED\_E2\_FIXED\_POINT\_CLOSURE}$$

1. **Seed & Candidate Touching:** Any collision group containing at least one DID belonging to:
   - Seed tasks / exposure tasks;
   - Lineage-connected candidates ($E_1, E_5, E_6$);
   - Remediated schema universe;
   shall be marked as **active** for raw payload download and exact SHA-256 computation.
2. **Untouched Groups Invariant:** If a collision group $G$ has no intersection with the prospective candidate universe ($G \cap U_{cand} = \emptyset$), it cannot create an $E_2$ edge into $U_{cand}$ because:
   - Every valid-MD5 dataset in $U_{cand}$ has an MD5 different from $G$'s MD5;
   - All 7 `UNKNOWN_MD5` wildcards are explicitly audited.
3. **Recursive Expansion:** Any newly verified $E_2$ edge that adds a DID into the candidate universe triggers immediate transitive evaluation. If the new vertex touches another collision group, that group is recursively materialized until fixed-point closure is reached.
4. **Feasibility:** Because the total candidate pool across the *entire OpenML database* is only 996 DIDs, verifying all touched collision groups (or even all 996 if advantageous) is computationally trivial (~15–20 minutes).

---

## 12. Audit 12 — Strict Raw Materializability Ordering

$$\mathtt{RAW\_MATERIALIZABILITY\_PROVEN\_BEFORE\_B0} = \mathtt{YES}$$
Physical payload accessibility and byte integrity must be established before any dataset is admitted into the final benchmark universe $B_0$. Metadata presence alone will never be accepted as materialization evidence.

---

## 13. Audit 13 — Cryptographic Reproducibility Matrix

All cryptographic digests independently re-evaluated and confirmed:

```text
DETAILS_SNAPSHOT_RAW_SHA_MATCH:           YES (0ed713bfdd8f84fcbd35476b8e33909abd18f42d0b331ef3d1f6aab41a58457b)
DETAILS_SNAPSHOT_CANONICAL_SHA_MATCH:     YES (5a33ce4cac66e5f96434c4bb7bcbdac5c1fe7b6fc3559ea28f5d52be3a44d5e8)
DETAILS_RESPONSE_MANIFEST_ROOT_MATCH:     YES (0bb4f7d44ce75ee640671c2d3515e81dd66dbed7ed57d67d3b660316be32eba8)
VALID_MD5_MEMBERSHIP_SHA_MATCH:           YES (8236a13379538328515467f42f9f2799516ad6284232acadbb91cecf07f23210)
UNKNOWN_MD5_MEMBERSHIP_SHA_MATCH:         YES (cd5e818d8d682d24e454c221d6a377aab2ac190a7467cc574f553caf24e3ccf7)
MD5_COLLISION_GROUPS_SHA_MATCH:           YES (de6d6b4efde057e2573f102faaac50544504da51551fa806a68c46b2377c2f12)
```

---

## 14. Audit 14 — Side Effect Firewall Invariants

```text
TASK_ELIGIBILITY_EVALUATED    = NO
MODEL_ADMISSIBLE_EVALUATED    = NO
FAMILY_RANKING_EXECUTED       = NO
TASK_RANKING_EXECUTED         = NO
ROSTER_SELECTED               = NO
MODEL_SENDS                   = 0
LEARNER_FITS                  = 0
R6_CREATED                    = NO
H_PREREG_R6_CREATED           = NO
EXTERNAL_TIMESTAMP_CREATED    = NO
PRE3_STARTED                  = NO
```

---

## 15. Final Human Review Verdict

```text
STEP_STATUS:
PASS

FINAL_CLASSIFICATION:
R6_FULL_CATALOG_DETAILS_HR1_ACCEPTED

MD5_MISMATCH_ACCEPTED_AS_LOSSLESS_E2_PREFILTER:
YES

OPENML_MD5_EXACT_E2_OBJECT_SEMANTICS:
EMPIRICALLY_SUPPORTED_ONLY

UNKNOWN_MD5_POLICY:
CONSERVATIVE

RAW_MATERIALIZABILITY_PROVEN:
NO

TARGETED_E2_SHA256_VERIFICATION_ALLOWED:
YES

R6_PREREGISTRATION_ALLOWED:
NO

R6_CREATED:
NO

PRE3_ALLOWED:
NO

NEXT_STEP:
G6-SUCCESSOR-PRE2-R6-E2-COLLISION-MATERIALIZATION

STOP_MARKER:
READY_FOR_TARGETED_E2_COLLISION_VERIFICATION
```
