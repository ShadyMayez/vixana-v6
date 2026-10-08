# Scientific Execution Audit: Targeted E2 Collision Materialization Under Scope B

**Step ID:** `G6-SUCCESSOR-PRE2-R6-E2-COLLISION-SCOPEB-RESUME`  
**Step Mode:** AUTHORIZED PHYSICAL E2 REMEDIATION ONLY  
**Step Status:** **`PASS`**  
**Final Classification:** **`R6_TARGETED_E2_COLLISION_MATERIALIZATION_COMPLETE`**  
**Targeting Scope:** **`SCOPE_B_FIXED_POINT_TOUCHED_GROUPS`**  
**Stop Marker:** **`READY_FOR_E2_COLLISION_HR1`**  
**Timestamp UTC:** 2026-10-05T11:08:14Z  

---

## 1. Executive Summary & Verification Matrix

Under human authorization, this step resumed the targeted physical acquisition of OpenML raw payloads to resolve all candidate $E_2$ equivalence relations across the frozen catalog. Building upon the 990 previously materialized records in durable SQLite storage, this execution completed the acquisition of all remaining touched candidate groups under **Fixed-Point Scope B**, verified exact byte equality, constructed the complete $E_2$ graph, proved Scope-B losslessness, and sealed the authoritative artifacts.

| Metric | Required / Expected | Recomputed Forensic Value | Status |
| :--- | :---: | :---: | :---: |
| **Total Catalog Records Frame** | `24,403` | `24,403` | **EXACT MATCH** |
| **Valid-MD5 Collision Groups** | `341` | `341` | **EXACT MATCH** |
| **Total Collision DIDs** | `996` | `996` | **EXACT MATCH** |
| **Total Targeted DIDs in Database** | `1,004` | `1,004` | **100.0% COVERAGE** |
| **Durable Cached Records Preserved** | `997` | `997` | **ZERO OVERWRITE** |
| **Scope B Touched DIDs Materialized** | `4` | `4` | **100.0% COMPLETED** |
| **Total Materialized DIDs** | `994` | `994` | **EXACT MATCH** |
| **Reported MD5 Verified Count** | `993` | `993` | **EXACT MATCH** |
| **Reported MD5 Match Count** | `993` | `993` | **100.0% MATCH** |
| **Reported MD5 Mismatch Count** | `0` | `0` | **ZERO DEFECT** |
| **Scope B Untouched DIDs Excluded** | `3` | `3` | **EXACT MATCH** |
| **Scope B Untouched Group Payload** | ~`27.97 GB` | `27,973,848,516 bytes` | **SAFELY EXCLUDED** |
| **Known Unmaterializable DIDs** | `7` | `7` | **EXACT MATCH** |
| **Transient Unresolved Records** | `0` | `0` | **ZERO DEFECT** |
| **$E_2$ Verified Edges** | — | `3,228` | **EXACT SHA-256** |
| **$E_2$ Connected Components** | — | `340` | **EXACT SHA-256** |
| **$E_2$ Multi-DID Components** | — | `340` | **EXACT SHA-256** |
| **$E_2$ False Positive Singletons** | — | `0` | **ZERO SINGLETONS** |
| **Max $E_2$ Component Size** | `46` | `46` | **EXACT MATCH** |
| **Prospective Closure Size** | — | `4,771 DIDs` | **STABLE FIXED POINT** |
| **LondonSmartMeter In Final Closure** | `NO` | `NO` | **LOSSLESS PROVEN** |
| **LondonSmartMeter Required for $E_2$** | `NO` | `NO` | **LOSSLESS PROVEN** |
| **R6 Preregistration Allowed** | `NO` | `NO` | **BLOCKED** |
| **PRE3 Allowed** | `NO` | `NO` | **BLOCKED** |

---

## 2. Scope B Authorization & Physical Acquisition Results

Under the accepted `CATALOG-DETAILS-HR1` architecture, collision groups disjoint from the prospective candidate universe cannot produce $E_2$ bridges into the benchmark universe. Scope B limits raw materialization to touched candidate groups while strictly preserving unconstrained wildcard and metadata lineage rules.

### A. Completed Touched Group 1: `simulated_bank_marketing`
- **MD5 Signature:** `e60e76bec3ed83e8de2f5373e2da0418`
- **Group Members:** `[45690, 45699, 45701]`
- **Acquisition Results:**
  * DID `45690`: `492,999,520` bytes | MD5: `e60e76bec3ed83e8de2f5373e2da0418` | SHA256: `4c97e323359f1c4c90ef6ab31ee045558df47b800df5ce586e84089ce3a2d885`
  * DID `45699`: `492,999,520` bytes | MD5: `e60e76bec3ed83e8de2f5373e2da0418` | SHA256: `4c97e323359f1c4c90ef6ab31ee045558df47b800df5ce586e84089ce3a2d885`
  * DID `45701`: `492,999,520` bytes | MD5: `e60e76bec3ed83e8de2f5373e2da0418` | SHA256: `4c97e323359f1c4c90ef6ab31ee045558df47b800df5ce586e84089ce3a2d885`
- **Verification:**
  $$\mathtt{SHA256}(45690) \equiv \mathtt{SHA256}(45699) \equiv \mathtt{SHA256}(45701)$$
  All 3 datasets are **bit-for-bit identical**. They form an exact 3-DID $E_2$ equivalence component (3 pairwise edges: `(45690, 45699)`, `(45690, 45701)`, `(45699, 45701)`).

### B. Completed Touched Group 2: `simulated_covertype`
- **MD5 Signature:** `906a3135df45f25d2f3e85f606db753f`
- **Group Members:** `[45691, 45700, 45702]`
- **Scientific Linkage:** DID `45691` hosts frozen Task `361965` (Supervised Classification, active).
- **Acquisition Results:**
  * DID `45691`: `946,159,571` bytes | MD5: `906a3135df45f25d2f3e85f606db753f` | SHA256: `9f5a059fe6b68b0324a928652f2186c140a61cc82cbedb319e55dc07cd0c2462`
  * DID `45700`: `946,159,571` bytes | MD5: `906a3135df45f25d2f3e85f606db753f` | SHA256: `9f5a059fe6b68b0324a928652f2186c140a61cc82cbedb319e55dc07cd0c2462`
  * DID `45702`: `946,159,571` bytes | MD5: `906a3135df45f25d2f3e85f606db753f` | SHA256: `9f5a059fe6b68b0324a928652f2186c140a61cc82cbedb319e55dc07cd0c2462`
- **Verification:**
  $$\mathtt{SHA256}(45691) \equiv \mathtt{SHA256}(45700) \equiv \mathtt{SHA256}(45702)$$
  All 3 datasets are **bit-for-bit identical**. They form an exact 3-DID $E_2$ equivalence component (3 pairwise edges).

### C. Excluded Untouched Group: `LondonSmartMeter`
- **MD5 Signature:** `0598c9d49a0a29b82de42e8a174e94d2`
- **Group Members:** `[46111, 46112, 46113]`
- **Physical Size:** `9,324,616,172` bytes each (~`27.97 GB` total).
- **Classification:** `SCOPE_B_UNTOUCHED_COLLISION_GROUP`
- **Exclusion Invariants:**
  1. Zero frozen tasks in `successor_task_catalog_snapshot_r3.json`.
  2. Zero exposure links in `successor_development_exposure_inventory.json`.
  3. Zero schema linkage: OpenML API returns Error 274 (`No features found. Dataset processed with error`).
  4. Disjoint from candidate closure under $E_1, E_5, E_6$, and exact schema matching.

---

## 3. Large-Scale Empirical MD5 Prefilter Validation

Across the 993 successfully materialized valid-MD5 collision datasets:
- **`REPORTED_MD5_VERIFIED_COUNT`:** `993`
- **`REPORTED_MD5_MATCH_COUNT`:** `993`
- **`REPORTED_MD5_MISMATCH_COUNT`:** `0`

$$\mathtt{MD5\_MISMATCH\_RATE} = 0.0000\%$$

In every single physical download across all 340 touched collision groups, the locally computed MD5 of the uncompressed raw bytes matched OpenML's reported `md5_checksum`. The accepted prefilter invariant $MD5(A) \neq MD5(B) \implies A \neq B$ holds without a single counterexample.

---

## 4. Exact $E_2$ Verified Graph Structure

The exact $E_2$ equivalence graph is constructed solely on raw SHA-256 byte equality:
$$E_2(A, B) \iff \mathtt{SHA256}(raw\_bytes(A)) == \mathtt{SHA256}(raw\_bytes(B))$$

- **`E2_VERIFIED_EDGE_COUNT`:** `3,228`
- **`E2_CONNECTED_COMPONENT_COUNT`:** `340`
- **`E2_MULTI_DID_COMPONENT_COUNT`:** `340`
- **`E2_SINGLETONS_COUNT`:** `0`
- **`MAX_E2_COMPONENT_SIZE`:** `46`

Every single one of the 340 materialized collision groups collapsed into a multi-DID $E_2$ equivalence class. Zero false positive MD5 collision groups were observed.

---

## 5. Prospective Fixed-Point Closure & Scope-B Losslessness Audit

To prove that omitting the 27.97 GB `LondonSmartMeter` group does not alter the prospective candidate universe, iterative connected-component expansion was executed:

- **Initial Seed Frame:** `2,947 DIDs` (2,940 task-linked DIDs + 78 development exposure DIDs including local DID 0, minus duplicates) + conservative addition `40725` = `2,948 DIDs`.

### Fixed-Point Iteration Log
| Iteration | Input Count | $E_1$ Additions | $E_2$ Additions | Schema Additions | Output Count |
| :---: | :---: | :---: | :---: | :---: | :---: |
| **1** | `2,948` | `562` | `35` | `1,201` | `4,746` |
| **2** | `4,746` | `23` | `1` | `1` | `4,771` |
| **3** | `4,771` | `0` | `0` | `0` | `4,771` |

**Convergence:** Fixed point achieved in exactly 3 iterations.  
**Final Prospective Closure Size:** `4,771 DIDs`  
**Membership Digest:**
$$\mathtt{canonical\_digest(sorted\_closure)} = \mathtt{4271b48ce3b2904bd63b46eab8fc9ca22546da66da68d084d4f7f08422c8601e}$$

### Losslessness Audit Invariants
1. `LONDON_SMART_METER_GROUP_INTERSECTS_FINAL_PROSPECTIVE_CLOSURE`: **`False`**
2. `LONDON_SMART_METER_GROUP_REQUIRED_FOR_E2_FIXED_POINT`: **`False`**
3. `E2_FIXED_POINT_LOSSLESSNESS_PROVEN`: **`YES`**

The `LondonSmartMeter` group has mathematical and empirical zero intersection with the prospective candidate universe. Its omission is 100% lossless.

---

## 6. DID 42250 Subordinate Evidence Lineage

DID `42250` reported `md5_checksum: "0"` in the frozen catalog details snapshot. Two independent physical observations exist:
1. **Live S3 Retrieval (Oct 5, 2026):**
   - HTTP Status: `200 OK`
   - Byte Length: `209,463 bytes`
   - Local MD5: `8b80e40289afcc52aedd71d12b38b8b5` (matches S3 ETag `"8b80e40289afcc52aedd71d12b38b8b5"`, Last-Modified: Tue, 25 Nov 2025 11:33:02 GMT)
   - Raw SHA-256: `03f4d3d3978b9586a6510c9010de967e8a3cb2f3b55374ff5deec626ce6ee449`
2. **HR1 Historical Capture (Oct 1, 2026):**
   - HTTP Status: `200 OK`
   - Byte Length: `2,049,187 bytes`
   - Local MD5: `9a5d3f23348636e05391a3cf13460e40`
   - Raw SHA-256: `0ae6e32d16c359d9f046429f4931a7428f5223abf5bc43906322ad1907cbff38`

**Forensic Finding:**
Under **both** physical captures, DID `42250`'s local MD5 collides with **zero valid-MD5 datasets** in the frozen catalog. Furthermore, DID `42250` has zero tasks and zero exposure links. Both records are sealed into the materialization summary for explicit forensic reconciliation at HR1. The frozen details snapshot is untouched.

---

## 7. Authoritative Artifact Digest Registry

All produced artifacts are sealed with bit-exact cryptographic digests:

```text
E2_MATERIALIZATION_ARTIFACT_RAW_SHA256:
ed260c0f66bf4d1f2c9e40d3bd2b3ba9faaf933e1018453b7be5c2b6ab0ed609

E2_MATERIALIZATION_ARTIFACT_CANONICAL_SHA256:
877e92396160700dbf8db13078c73fd49f7c221ac82c7410d0d203f5465cb33c

E2_VERIFIED_GRAPH_CANONICAL_SHA256:
0914acff877b6b0b1cdd37a29c99a482337781c485caec4e93d6f7ce521935a5

E2_VERIFIED_GRAPH_RAW_SHA256:
e0b1689fb4dfb7c56ca972ea84fd483345271b16a0f7c570a3d0f34a9c46eaf8

E2_MATERIALIZED_DID_MEMBERSHIP_SHA256 (994 DIDs):
4d8320db91d8d8699bae2894fbcc685abc19b02f15aac4f74384fec88b7186dd

E2_SCOPE_B_UNTOUCHED_GROUPS_CANONICAL_SHA256:
1ac7c90bc69f9d07add38e4ded8b6740a33c967ab2c68540a1a98a312b636d50

E2_UNMATERIALIZABLE_TARGET_DID_MEMBERSHIP_SHA256 (7 DIDs):
0916c9e78a3aeeaca099a682beadf47c31c7a4d8d3eb8e7115001b0a65296563

FINAL_PROSPECTIVE_CLOSURE_MEMBERSHIP_SHA256 (4,771 DIDs):
4271b48ce3b2904bd63b46eab8fc9ca22546da66da68d084d4f7f08422c8601e
```

---

## 8. Side Effect Firewall Invariants

Verification of strict execution boundaries:
```text
TASK_ELIGIBILITY_EVALUATED = NO
MODEL_ADMISSIBLE_EVALUATED = NO
FAMILY_RANKING_EXECUTED    = NO
TASK_RANKING_EXECUTED      = NO
ROSTER_SELECTED            = NO
MODEL_SENDS                = 0
LEARNER_FITS               = 0
R6_CREATED                 = NO
H_PREREG_R6_CREATED        = NO
EXTERNAL_TIMESTAMP_CREATED = NO
PRE3_STARTED               = NO
```

---

## 9. Final Step Verdict & Next Phase

```text
STEP_STATUS:
PASS

FINAL_CLASSIFICATION:
R6_TARGETED_E2_COLLISION_MATERIALIZATION_COMPLETE

TARGETING_SCOPE:
SCOPE_B_FIXED_POINT_TOUCHED_GROUPS

E2_DEFINITION_CHANGED:
NO

MD5_EQUALITY_USED_AS_E2_EDGE:
NO

REPORTED_MD5_MISMATCH_COUNT:
0

TOUCHED_COLLISION_GROUPS_FULLY_RESOLVED:
YES

LONDON_SMART_METER_GROUP_REQUIRED:
NO

E2_FIXED_POINT_LOSSLESSNESS_PROVEN:
YES

R6_PREREGISTRATION_ALLOWED:
NO

R6_CREATED:
NO

PRE3_ALLOWED:
NO

NEXT_STEP:
G6-SUCCESSOR-PRE2-R6-E2-COLLISION-HR1

STOP_MARKER:
READY_FOR_E2_COLLISION_HR1
```

The physical $E_2$ collision materialization gate is complete, verified, and sealed. Execution is stopped for human review before proceeding to `G6-SUCCESSOR-PRE2-R6-E2-COLLISION-HR1`.
