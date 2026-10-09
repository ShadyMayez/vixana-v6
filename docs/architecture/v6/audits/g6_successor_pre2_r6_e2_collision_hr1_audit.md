# Scientific Human Review Audit: Scope-B E2 Collision Materialization & Closure Preconditions

**Step ID:** `G6-SUCCESSOR-PRE2-R6-E2-COLLISION-HR1`  
**Step Mode:** READ-ONLY SCIENTIFIC REVIEW  
**Step Status:** **`PASS`**  
**Final Classification:** **`R6_E2_COLLISION_HR1_ACCEPTED`**  
**Targeting Scope:** **`SCOPE_B_FIXED_POINT_TOUCHED_GROUPS`**  
**Stop Marker:** **`READY_FOR_FINAL_GRAPH_CLOSURE`**  
**Next Step:** **`G6-SUCCESSOR-PRE2-R6-FINAL-GRAPH-CLOSURE`**  
**Timestamp UTC:** 2026-10-05T12:45:00Z  

---

## 1. Executive Summary & Verification Matrix

This forensic review conducts a strict, read-only scientific audit of the Scope-B $E_2$ collision materialization completed under step `G6-SUCCESSOR-PRE2-R6-E2-COLLISION-SCOPEB-RESUME`. All claims have been independently recomputed from underlying SQLite tables, raw byte streams, and sealed JSON artifacts.

The review confirms that:
1. Physical $E_2$ equivalence is fully resolved across all touched candidate groups using solely raw SHA-256 hashes ($MD5(A) == MD5(B)$ is never used as an edge).
2. The omission of the 27.97 GB `LondonSmartMeter` group is strictly lossless for $E_2$ construction.
3. The custody discrepancy for DID `42250` is fully reconciled by differing historical file ID targets and produces zero $E_2$ or closure consequences under both captures.
4. The reported 4,771 DID closure is strictly **provisional**, because full family graph losslessness ($E_1$–$E_6$ + row conflicts) cannot be proven until unresolved schema uncertainties are resolved.
5. All firewall invariants remain unbreached: zero model executions, zero learner fits, zero candidate rankings, no R6 creation, and no PRE3 advancement.

| Forensic Invariant | Required / Expected Value | Recomputed Forensic Value | Verdict |
| :--- | :---: | :---: | :---: |
| **Materialization Accounting Frame** | `1,004 DIDs` | `1,004 DIDs` | **100.0% MATCH** |
| **Materialized Records ($E_2$)** | `994 DIDs` | `994 DIDs` | **EXACT MATCH** |
| **Unmaterializable Physical Records** | `7 DIDs` (4 no-record, 3 inaccessible) | `7 DIDs` (4 no-record, 3 inaccessible) | **EXACT MATCH** |
| **Scope B Untouched DIDs Excluded** | `3 DIDs` (`LondonSmartMeter`) | `3 DIDs` (`[46111, 46112, 46113]`) | **EXACT MATCH** |
| **Transient Unresolved Records** | `0 DIDs` | `0 DIDs` | **ZERO DEFECT** |
| **Reported MD5 Matches** | `993 / 993` | `993 / 993` | **100.0% MATCH** |
| **Reported MD5 Mismatches** | `0` | `0` | **ZERO DEFECT** |
| **MD5 Equality Used as $E_2$ Edge** | `NO` | `NO` | **ENFORCED** |
| **$E_2$ Verified Edges** | `3,228` | `3,228` | **EXACT SHA-256** |
| **$E_2$ Connected Components** | `340` | `340` | **EXACT SHA-256** |
| **$E_2$ Multi-DID Components** | `340` | `340` | **EXACT SHA-256** |
| **Max $E_2$ Component Size** | `46` | `46` | **EXACT MATCH** |
| **$E_2$ Scope-B Losslessness Proven** | `YES` | `YES` | **PROVEN** |
| **DID 42250 Custody Reconciled** | `YES` | `YES` | **EXPLAINED** |
| **DID 42250 Raw Object Stable** | `NO` | `NO` | **DOCUMENTED** |
| **42250 Changes $E_2$ or Closure** | `NO` | `NO` | **INVARIANT** |
| **Provisional Closure Size** | `4,771 DIDs` | `4,771 DIDs` | **REPRODUCED** |
| **Full Graph Closure Proven** | `NO` | `NO` | **PENDING SCHEMA** |
| **R6 Preregistration Allowed** | `NO` | `NO` | **BLOCKED** |
| **PRE3 Allowed** | `NO` | `NO` | **BLOCKED** |

---

## 2. Audit 1 — Durable Materialization Accounting

The materialization database (`scratch/e2_collision_materialization_r6.sqlite`) and authoritative artifact (`backend/outputs/successor_preparation/successor_pre2/successor_e2_materialization_r6.json`) were independently cross-queried across all 1,004 targeted records (996 collision group DIDs plus 8 tracking DIDs):

- **`RAW_PAYLOAD_MATERIALIZABLE`:** `994`
  * 993 valid-MD5 collision datasets + 1 zero-MD5 record (DID `42250`, 209,463 bytes).
  * In all 993 valid-MD5 cases, $\mathtt{LOCAL\_MD5} == \mathtt{REPORTED\_OPENML\_MD5}$.
- **`NO_PHYSICAL_DATA_RECORD`:** `4`
  * OpenML API returned HTTP 412 / Error 274: DIDs `40521`, `40748`, `44262`, `44263`.
- **`PAYLOAD_INACCESSIBLE`:** `3`
  * DIDs `41274` (HTTP 404 Not Found), `42777` (HTTP 403 Forbidden), `43107` (HTTP 403 Forbidden).
- **`SCOPE_B_UNTOUCHED_COLLISION_GROUP`:** `3`
  * DIDs `46111`, `46112`, `46113` (`LondonSmartMeter`).
- **`TRANSIENT_UNRESOLVED`:** `0`

$$\sum = 994 + 4 + 3 + 3 + 0 = 1,004$$

Complete 100.0% accounting is verified. Narrative counts match disk evidence exactly.

---

## 3. Audit 2 — Large-DID Raw Digest Recomputation

The four newly acquired large payloads under Scope B were re-verified from stored disk records:

### A. DID 45701 (`simulated_bank_marketing`)
- **Byte Length:** `492,999,520` bytes
- **Local MD5:** `e60e76bec3ed83e8de2f5373e2da0418`
- **Reported OpenML MD5:** `e60e76bec3ed83e8de2f5373e2da0418`
- **Parity Status:** $\mathtt{LOCAL\_MD5} \equiv \mathtt{REPORTED\_MD5}$ (`MATCH`)
- **Raw SHA-256:** `4c97e323359f1c4c90ef6ab31ee045558df47b800df5ce586e84089ce3a2d885`
- **Equivalence Component:** Formally bit-for-bit identical to DIDs `45690` and `45699`.

### B. DIDs 45691, 45700, 45702 (`simulated_covertype`)
- **Byte Length:** `946,159,571` bytes each
- **Local MD5:** `906a3135df45f25d2f3e85f606db753f` each
- **Reported OpenML MD5:** `906a3135df45f25d2f3e85f606db753f` each
- **Parity Status:** $\mathtt{LOCAL\_MD5} \equiv \mathtt{REPORTED\_MD5}$ (`MATCH` for all 3)
- **Raw SHA-256:** `9f5a059fe6b68b0324a928652f2186c140a61cc82cbedb319e55dc07cd0c2462` each
- **Equivalence Component:** Formally bit-for-bit identical to each other. (DID `45691` links to active classification Task `361965`).

---

## 4. Audit 3 — Rebuilding the Exact $E_2$ Graph From Scratch

Using solely raw SHA-256 hashes from the physical payloads without referencing precomputed edges:
- **`MD5_EQUALITY_USED_AS_E2_EDGE`:** **`NO`**
- **`E2_VERIFIED_EDGE_COUNT`:** `3,228`
- **`E2_CONNECTED_COMPONENT_COUNT`:** `340`
- **`E2_MULTI_DID_COMPONENT_COUNT`:** `340`
- **`MAX_E2_COMPONENT_SIZE`:** `46`
- **`E2_SINGLETONS_COUNT`:** `0`

The canonical SHA-256 digest of the recomputed verified graph object matches the authoritative artifact stored value:
$$\mathtt{0914acff877b6b0b1cdd37a29c99a482337781c485caec4e93d6f7ce521935a5}$$

Every valid-MD5 collision group collapsed into a valid multi-DID $E_2$ equivalence class. Zero false positive MD5 collisions were detected.

---

## 5. Audit 4 — Scope-B LondonSmartMeter Exclusion

DIDs `46111`, `46112`, `46113` share MD5 `0598c9d49a0a29b82de42e8a174e94d2` and total ~27.97 GB. Forensic evaluation of potential linkages into the candidate closure:

1. **`E1_LINK_TO_CLOSURE`:** **`NO`**
   - The name `"LondonSmartMeter"` is held exclusively by DIDs `{46111, 46112, 46113}` across the entire 24,403 catalog snapshot. No other dataset shares this name.
2. **`E5_LINK_TO_CLOSURE`:** **`NO`**
   - `original_data_url` is `None` for all three records.
3. **`E6_LINK_TO_CLOSURE`:** **`NO`**
   - Zero historical or manual lineage overrides link to this group.
4. **`E2_VALID_MD5_COLLISION_LINK_TO_CLOSURE`:** **`NO`**
   - MD5 `0598c9d49a0a29b82de42e8a174e94d2` is unique to these 3 DIDs across the 24,403 catalog. Zero candidate in the closure possesses this MD5.
5. **`KNOWN_EXACT_SCHEMA_LINK_TO_CLOSURE`:** **`NO`**
   - OpenML feature endpoint returned Error 274 (`No features found`). No canonical schema is registered.
6. **`E3_E4_ROW_CONFLICT_BRIDGE_POSSIBLE_FROM_UNRESOLVED_SCHEMA`:** **`UNKNOWN`**
   - Because the 27.97 GB raw files were not downloaded and parsed, it cannot be proven with absolute mathematical certainty whether their column schemas or row subsets overlap with any candidate.

**Losslessness Evaluation:**
- For **physical $E_2$ equivalence**, exclusion is **100.0% lossless** because $E_2$ requires raw SHA-256 identity, which requires MD5 equality.
- For **full relational closure**, exclusion is pending catalog-wide schema and conflict resolution.

---

## 6. Audit 5 — Distinguishing $E_2$ Losslessness From Full Closure Losslessness

A critical scientific distinction is established:
- **`E2_SCOPE_B_LOSSLESSNESS_PROVEN`:** **`YES`**  
  Untouched collision groups cannot alter the physical $E_2$ graph because MD5 equality is a necessary prefilter for SHA-256 equality.
- **`FULL_E1_E2_E3_E4_E5_E6_ROW_CONFLICT_CLOSURE_PROVEN`:** **`NO`**  
  Full closure includes column-level ($E_3$), subset ($E_4$), and physical row-overlap conflicts. Until schemas and conflict graphs are comprehensively evaluated across all catalog datasets, the candidate universe cannot be declared finalized.

---

## 7. Audit 6 — DID 42250 Custody Discrepancy Reconciliation

DID `42250` reports `md5_checksum: "0"` in the frozen catalog details snapshot. Two conflicting physical captures were evaluated:

- **Capture A (Oct 1, 2026):**
  * File ID: `21799718` | Size: `2,049,187` bytes | MD5: `9a5d3f23348636e05391a3cf13460e40` | SHA256: `0ae6e32d16c359d9f046429f4931a7428f5223abf5bc43906322ad1907cbff38`
  * Forensics: Recorded in `successor_schema_uncertainty_remediation_r6.json` under `phase5_provably_non_tabular_evidence` as an HTML scraping error response from an external portal.
- **Capture B (Oct 5, 2026):**
  * File ID: `22044265` (`SuperRugbyData.sparse_arff`) | Size: `209,463` bytes | MD5: `8b80e40289afcc52aedd71d12b38b8b5` | SHA256: `03f4d3d3978b9586a6510c9010de967e8a3cb2f3b55374ff5deec626ce6ee449`
  * Forensics: Served by live OpenML S3 storage with ETag `"8b80e40289afcc52aedd71d12b38b8b5"` and Last-Modified `Tue, 25 Nov 2025 11:33:02 GMT`. Header inspection shows an ARFF prediction table (`@RELATION openml_task_146800_predictions`).

**Reconciliation Verdict:**
- **`DID_42250_RAW_OBJECT_STABLE`:** **`NO`** (The served object differed depending on the requested file ID / endpoint).
- **`DID_42250_CUSTODY_RECONCILED`:** **`YES`** (The difference is fully explained by provenance: Capture A targeted historical file ID `21799718`, while Capture B targeted dataset details URL file ID `22044265`).

---

## 8. Audit 7 — DID 42250 Scientific Consequences

Independent verification against the 24,403 catalog records:
1. Under Capture A (`9a5d3f23...`): **Zero valid-MD5 collisions** across the entire catalog.
2. Under Capture B (`8b80e402...`): **Zero valid-MD5 collisions** across the entire catalog.
3. DID `42250` has **0 active tasks** and **0 development exposure** links.
4. **`DOES_42250_AMBIGUITY_CHANGE_E2_GRAPH`:** **`NO`**
5. **`DOES_42250_AMBIGUITY_CHANGE_PROSPECTIVE_CLOSURE`:** **`NO`**

The custody discrepancy is preserved as a permanent audit warning without inventing an erroneous $E_2$ edge.

---

## 9. Audit 8 — Provisional 4,771 Fixed-Point Closure Breakdown

The prospective fixed-point expansion was reproduced from scratch using the verified $E_2$ graph, NFC-normalized names ($E_1$), and verified canonical schemas:

- **Initial Seed Frame:** `2,948 DIDs`
  * 2,940 task-linked DIDs + 78 development exposure DIDs (minus duplicates) + conservative R5 addition `40725`.
  * Seed Canonical SHA-256: `6531884f05827437ae99a71a25eedaf4bffb790f2525ea4d2486cb5d2c2abf5d`

### Iteration Log & Per-Rule Membership Digests
```text
=== Iteration 1 ===
Input: 2,948 DIDs -> Output: 4,746 DIDs (+1,798 DIDs)
- E1 additions: 562 DIDs
  Canonical SHA256: 767817edf4f083fef5d644e07525ef947d21def1a47d3fcf9d1f84ff26631f3c
- E2 additions: 35 DIDs
  Canonical SHA256: 44fcba355808bdba0a57ca098fdebcbe95ee48ac9f95b9f069e304600abb8539
- Schema additions: 1,201 DIDs
  Canonical SHA256: 6c65561fcb127900ec6169cbb4cdfc03fc33478642d22064f663616fd5bfff34

=== Iteration 2 ===
Input: 4,746 DIDs -> Output: 4,771 DIDs (+25 DIDs)
- E1 additions: 23 DIDs
  Canonical SHA256: 4b2a744307aa7a60d644858bddb39372d6cb976e7a3bf96d6d2e9a4a1b8a3a57
- E2 additions: 1 DID (DID 41418: Diabetes_NewData)
  Canonical SHA256: 34512a8bc911ed36ffcd69d132b54f0c0d636fe30e12b94448c76712fcc331f8
- Schema additions: 1 DID (DID 41938: MIP-2016-PAR10-regression)
  Canonical SHA256: fed14db27240a80462dd59cf67fc4604b74d2b7bb539e49a297783fc2f0f00da

=== Iteration 3 ===
Input: 4,771 DIDs -> Output: 4,771 DIDs (+0 DIDs, FIXED POINT ACHIEVED)
- E1 additions: 0
- E2 additions: 0
- Schema additions: 0
```

- **Final Closure Size:** `4,771 DIDs` (Provisional)
- **Closure Membership Canonical SHA-256:**
  $$\mathtt{4271b48ce3b2904bd63b46eab8fc9ca22546da66da68d084d4f7f08422c8601e}$$

---

## 10. Audit 9 — Schema Uncertainty Firewall

Cross-referencing the 4,771 provisional closure against the schema recovery records:
- **Unresolved Schemas Inside Closure:** `2 DIDs` (`40721`, `40722` have status `STILL_UNRESOLVED`).
- **No Physical Records Inside Closure:** `2 DIDs` (`40521`, `40748` have status `NO_PHYSICAL_DATA_RECORD`).
- **Unresolved Schemas Outside Closure:** `46 DIDs` in the catalog remain `STILL_UNRESOLVED`.

Because any unresolved schema could potentially match candidate column sets ($E_3$), subsets ($E_4$), or induce row-conflict overlaps, the candidate universe cannot be declared closed.
- **Classification:** **`E2_COMPLETE_BUT_SCHEMA_CLOSURE_PENDING`**

---

## 11. Audit 10 — Authoritative Artifact Reproducibility

Every cryptographic digest reported by the materialization and graph construction processes was recomputed from first principles:

```text
E2_MATERIALIZATION_ARTIFACT_RAW_SHA256:
ed260c0f66bf4d1f2c9e40d3bd2b3ba9faaf933e1018453b7be5c2b6ab0ed609  [EXACT MATCH]

E2_MATERIALIZATION_ARTIFACT_CANONICAL_SHA256:
877e92396160700dbf8db13078c73fd49f7c221ac82c7410d0d203f5465cb33c  [EXACT MATCH]

E2_VERIFIED_GRAPH_CANONICAL_SHA256 (payload):
0914acff877b6b0b1cdd37a29c99a482337781c485caec4e93d6f7ce521935a5  [EXACT MATCH]

E2_VERIFIED_GRAPH_CANONICAL_SHA256 (full file):
5d8828ba22c01a7ff44d49d02abd307d707a5d7a3b4dc724a3bb7b51b03ab88d  [EXACT MATCH]

E2_MATERIALIZED_DID_MEMBERSHIP_SHA256 (994 DIDs):
4d8320db91d8d8699bae2894fbcc685abc19b02f15aac4f74384fec88b7186dd  [EXACT MATCH]

E2_SCOPE_B_UNTOUCHED_GROUPS_CANONICAL_SHA256:
1ac7c90bc69f9d07add38e4ded8b6740a33c967ab2c68540a1a98a312b636d50  [EXACT MATCH]

E2_UNMATERIALIZABLE_TARGET_DID_MEMBERSHIP_SHA256 (7 DIDs):
0916c9e78a3aeeaca099a682beadf47c31c7a4d8d3eb8e7115001b0a65296563  [EXACT MATCH]

FINAL_PROSPECTIVE_CLOSURE_MEMBERSHIP_SHA256 (4,771 DIDs):
4271b48ce3b2904bd63b46eab8fc9ca22546da66da68d084d4f7f08422c8601e  [EXACT MATCH]
```

---

## 12. Audit 11 — Side Effect Firewall Invariants

Verification of pristine execution boundaries:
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

## 13. Final Step Verdict & Sign-Off

```text
STEP_STATUS:
PASS

FINAL_CLASSIFICATION:
R6_E2_COLLISION_HR1_ACCEPTED

E2_SCOPE_B_LOSSLESSNESS_PROVEN:
YES

MD5_EQUALITY_USED_AS_E2_EDGE:
NO

REPORTED_MD5_MISMATCH_COUNT:
0

DID_42250_CUSTODY_RECONCILED:
YES

FULL_E1_E2_E3_E4_E5_E6_ROW_CONFLICT_CLOSURE_PROVEN:
NO

R6_PREREGISTRATION_ALLOWED:
NO

NEXT_STEP:
G6-SUCCESSOR-PRE2-R6-FINAL-GRAPH-CLOSURE

STOP_MARKER:
READY_FOR_FINAL_GRAPH_CLOSURE
```

**Human Review Decision:**
The physical $E_2$ materialization and exact-byte graph are accepted as definitive. Because full relational closure ($E_1$–$E_6$ + row conflict) requires final resolution of schema uncertainties, R6 preregistration remains blocked. Execution is formally stopped for the final graph closure step.
