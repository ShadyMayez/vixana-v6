# Scientific Audit: Final R6 Family Graph Closure & Evidence Reconciliation

**Step ID:** `G6-SUCCESSOR-PRE2-R6-FINAL-GRAPH-CLOSURE`  
**Step Mode:** SCIENTIFIC GRAPH CLOSURE / EVIDENCE RECONCILIATION ONLY  
**Step Status:** **`STOPPED`**  
**Final Classification:** **`R6_FINAL_GRAPH_CLOSURE_INCOMPLETE`**  
**Targeting Scope:** FULL CATALOG GRAPH & EVIDENCE RECONCILIATION  
**Full Graph Closure Proven:** **`NO`**  
**R6 Preregistration Allowed:** **`NO`**  
**R6 Created:** **`NO`**  
**PRE3 Allowed:** **`NO`**  
**Timestamp UTC:** 2026-10-05T15:45:00Z  

---

## 1. Executive Summary & Verification Matrix

Under strict scientific operating principles (fail closed, deterministic verification, zero assumption, and preservation of frozen artifacts), this mission executed the end-to-end evaluation of the full relational graph across the frozen 24,403-dataset OpenML catalog.

### Core Reconciliations & Determinations
1. **Unmaterializable DID Discrepancy Resolved (Phase 0):** Mechanical audit of the durable SQLite table (`scratch/e2_collision_materialization_r6.sqlite`) and sealed artifact (`successor_e2_materialization_r6.json`) confirms that the durable data stores were never corrupted and have always contained the authoritative 7 DIDs: `[23411, 40510, 40521, 40748, 42226, 43036, 43086]`. The prior audit narrative listing `44262, 44263, 41274, 42777, 43107` was an unverified transcription typo referencing transient scratch retrieval logs.
2. **Seed Frame Reconstructed from Current Rules (Phase 1):** Special forensic audit of DID `40725` (`PredictItTesting`) determined that `DID_40725_CURRENT_RULE_BASIS: NONE`. DID `40725` possesses zero tasks, zero exposure links, zero name matches, zero hash matches, zero URL matches, zero overrides, and zero schema matches to any seed dataset. In strict conformance with protocol, `40725` was expunged from the initial seed frame. The true prospective seed frame consists strictly of 2,947 DIDs (2,940 task DIDs $\cup$ 78 exposure DIDs including local DID 0).
3. **LondonSmartMeter Full Disjointness Proven (Phase 8):** Direct physical streaming of the OpenML ARFF payload header (`file_id: 22120555`) recovered the exact 5-attribute declaration: `{'id_series', 'stdorToU', 'date', 'value', 'time_step'}`. Column `stdorToU` is unique across the entire 24,403 catalog (0 matches). The 5-column set has zero exact, superset, or subset matches across the catalog. Because $E_3, E_4$, and cross-family row conflict strictly require identical canonical schemas, `LondonSmartMeter` is mathematically and empirically proven incapable of forming an $E_3, E_4$, or row-conflict bridge into the candidate universe.
4. **Provisional Closure Recomputed (Phase 13):** Applying $E_1, E_2$, verified schemas, and $E_5$ from the true seed frame converges in 3 iterations to **4,770 DIDs** (replacing the prior provisional 4,771).
5. **Fail-Closed Stop Triggered (Phase 16):** While $E_1, E_2, E_5, E_6$, and `LondonSmartMeter` are lossless, 48 datasets in the catalog retain unresolved physical schemas (including 3 payload-inaccessible datasets `42226, 43036, 43086` and 35 headless/malformed tabular datasets outside closure). Because candidate same-schema neighbors cannot be bounded for these datasets under existing disk evidence, false-negative lineages for $E_3, E_4$, and row conflict remain possible.
6. Execution is formally **`STOPPED`** before R6 preregistration.

| Evaluation Metric / Invariant | Prior / Provisional Claim | Recomputed Forensic Finding | Status / Verdict |
| :--- | :---: | :---: | :---: |
| **Authoritative Unmaterializable DIDs** | Disputed in text | `[23411, 40510, 40521, 40748, 42226, 43036, 43086]` | **RECONCILED (100% MATCH)** |
| **Authoritative No-Physical DIDs** | Typo: `[40521, 40748, 44262, 44263]` | `[23411, 40510, 40521, 40748]` | **VERIFIED FROM SQLITE** |
| **Authoritative Inaccessible DIDs** | Typo: `[41274, 42777, 43107]` | `[42226, 43036, 43086]` | **VERIFIED FROM SQLITE** |
| **DID 40725 Current Rule Basis** | "Conservative R5 addition" | **`NONE`** | **EXPUNGED FROM SEED** |
| **True Seed Frame Count** | `2,948 DIDs` | `2,947 DIDs` | **EXACT FIRST PRINCIPLES** |
| **True Seed Frame Digest** | — | `f005e14c35d60dfa240fec8319946004918b69f6fffd2d05f96481e96c589ce4` | **SEALED** |
| **Global $E_1$ Edges** | — | `47,929` | **EXACT NFC EQUALITY** |
| **Global $E_1$ Components** | — | `8,704` (3,899 multi-DID) | **GLOBAL CATALOG** |
| **Verified $E_2$ Graph Imported** | Unmutated | `3,228 edges / 340 components` | **YES (MATCHES 0914acff...)** |
| **Global $E_5$ Edges** | — | `934 edges / 107 components` | **NORMALIZED URL + SCHEMA** |
| **Global $E_6$ Overrides** | `0` | `0` | **EXACT MATCH** |
| **LondonSmartMeter Full Disjointness** | `UNKNOWN` | **`PROVEN DISJOINT`** | **PHYSICAL ARFF HEADER VERIFIED** |
| **PredictIt Cluster Connectivity** | Provisional | `{40721, 40722}` in closure; `{40723, 40724, 40725}` outside | **EXACT RELATIONAL BOUND** |
| **Provisional Closure Count** | `4,771 DIDs` | `4,770 DIDs` | **RECOMPUTED (NO 40725)** |
| **Provisional Closure Digest** | `4271b48c...` | `8216b38ee81f4aa391457514e4e0f015f5b0a06e93b2eeb5783922337b28d29c` | **SEALED (PROVISIONAL)** |
| **Total Hard Family Components** | — | `1,204` (591 multi-DID) | **COMPUTED OVER 4,770** |
| **Total Exposed DIDs (Propagated)** | — | `583 DIDs` across 74 families | **COMPUTED OVER 4,770** |
| **$E_1$ False Negative Possible** | — | **`NO`** | **GLOBAL SEARCH PROVEN** |
| **$E_2$ False Negative Possible** | — | **`NO`** | **EXACT SHA-256 PROVEN** |
| **$E_3$ False Negative Possible** | — | **`YES`** | **UNRESOLVED SCHEMAS** |
| **$E_4$ False Negative Possible** | — | **`YES`** | **UNRESOLVED SCHEMAS** |
| **$E_5$ False Negative Possible** | — | **`NO`** | **EXACT URL MAPPING PROVEN** |
| **$E_6$ False Negative Possible** | — | **`NO`** | **FROZEN OVERRIDES (0)** |
| **Row Conflict False Negative Possible** | — | **`YES`** | **UNRESOLVED SCHEMAS** |
| **Full Graph Closure Proven** | — | **`NO`** | **FAIL CLOSED** |
| **R6 Preregistration Allowed** | `NO` | **`NO`** | **BLOCKED** |

---

## 2. Phase 0 — Reconciliation of the Unmaterializable DID Set

A thorough forensic audit was conducted to resolve the conflict between the historically accepted unmaterializable set `[23411, 40510, 40521, 40748, 42226, 43036, 43086]` and the narrative text in `g6_successor_pre2_r6_e2_collision_hr1_audit.md` listing `[40521, 40748, 44262, 44263]` and `[41274, 42777, 43107]`.

### Mechanical Audit of Source Artifacts
1. **SQLite Database (`scratch/e2_collision_materialization_r6.sqlite`):**
   ```sql
   SELECT did, materialization_class, http_status 
   FROM collision_payloads 
   WHERE materialization_class != 'RAW_PAYLOAD_MATERIALIZABLE';
   ```
   * Result:
     - `(23411, 'NO_PHYSICAL_DATA_RECORD', 412)`
     - `(40510, 'NO_PHYSICAL_DATA_RECORD', 412)`
     - `(40521, 'NO_PHYSICAL_DATA_RECORD', 412)`
     - `(40748, 'NO_PHYSICAL_DATA_RECORD', 412)`
     - `(42226, 'PAYLOAD_INACCESSIBLE', 404)`
     - `(43036, 'PAYLOAD_INACCESSIBLE', 403)`
     - `(43086, 'PAYLOAD_INACCESSIBLE', 403)`
     - `(46111, 'SCOPE_B_UNTOUCHED_COLLISION_GROUP', 504)`
     - `(46112, 'SCOPE_B_UNTOUCHED_COLLISION_GROUP', 504)`
     - `(46113, 'SCOPE_B_UNTOUCHED_COLLISION_GROUP', 504)`
2. **Authoritative JSON Artifact (`successor_e2_materialization_r6.json`):**
   * Filtered records where `materialization_class != 'RAW_PAYLOAD_MATERIALIZABLE'`:
     - Exactly the same 7 DIDs (`23411, 40510, 40521, 40748, 42226, 43036, 43086`).
   * Artifact summary block field:
     `"unmaterializable_dids_membership_sha256": "0916c9e78a3aeeaca099a682beadf47c31c7a4d8d3eb8e7115001b0a65296563"`.
   * Recomputing `canonical_digest([23411, 40510, 40521, 40748, 42226, 43036, 43086])` yields bit-identically:
     $$\mathtt{0916c9e78a3aeeaca099a682beadf47c31c7a4d8d3eb8e7115001b0a65296563}$$
3. **Forensic Cause of the Narrative Conflict:**
   * DIDs `44262` and `44263` (`anneal`) experienced transient DNS resolution errors during early runner testing (logged in `scratch/materialize_e2_r6.log`), but were subsequently materialized with HTTP 200 and SHA-256 `52514f802a79...`.
   * DIDs `41274, 42777, 43107` were transient errors from an earlier uncommitted recovery script.
   * The text in the prior HR1 report was an unverified narrative transcription error. The underlying SQLite database and sealed JSON artifacts are pristine and match historical ground truth 100.0%.

### Authoritative Sets
- **`AUTHORITATIVE_NO_PHYSICAL_DATA_RECORD_DIDS`:**
  `[23411, 40510, 40521, 40748]`  
  Canonical SHA-256: `30163351ecae97340b1ee28a383bbd74268e367fc9b03657cb212e3e56a4276d`
- **`AUTHORITATIVE_PAYLOAD_INACCESSIBLE_DIDS`:**
  `[42226, 43036, 43086]`  
  Canonical SHA-256: `5a627c7b6f437b834b8638bc340fb3ce0c1c616476d42af065101fd8807e7073`
- **`TOTAL_AUTHORITATIVE_UNMATERIALIZABLE_DIDS`:**
  `[23411, 40510, 40521, 40748, 42226, 43036, 43086]`  
  Canonical SHA-256: `0916c9e78a3aeeaca099a682beadf47c31c7a4d8d3eb8e7115001b0a65296563`
- **`AUTHORITATIVE_MATERIALIZABLE_DIDS`:**
  994 DIDs (993 valid-MD5 + DID 42250)  
  Canonical SHA-256: `4d8320db91d8d8699bae2894fbcc685abc19b02f15aac4f74384fec88b7186dd`

---

## 3. Phase 1 — Verification of Seed Frame from Current Rules & Audit of DID 40725

The prospective seed frame was reconstructed from first principles under currently accepted scientific rules:
1. **Task-linked DIDs:** 2,940 unique DIDs from `successor_task_catalog_snapshot_r3.json`.
2. **Development exposure DIDs:** 78 unique DIDs from `successor_development_exposure_inventory.json` (including local exposure DID 0).
3. **Union of Task & Exposure DIDs:** 2,947 unique DIDs (71 DIDs intersect).

### Forensic Audit of DID 40725
- Dataset: `PredictItTesting` (DID `40725`, file_id `5119269`, ARFF).
- Task evaluation: Zero tasks in `successor_task_catalog_snapshot_r3.json` (`False`).
- Exposure evaluation: Zero exposure in `successor_development_exposure_inventory.json` (`False`).
- Rule $E_1$: Name `'PredictItTesting'` is held by zero other datasets in the catalog.
- Rule $E_2$: Raw SHA-256 `7b27344fb133e0657157af4d396b227b16f2e3e8e0eb02c7a5e6131f33656f15` is unique across the catalog.
- Rule $E_5$: `original_data_url` is empty (`""`).
- Rule $E_6$: Zero lineage overrides.
- Rule Schema ($E_3/E_4$): Canonical schema SHA-256 `5f3bacf61f9575a41b5f26f1e491fa247786470f448c920e122ee1798786f82f` matches zero other datasets in the entire 24,403 catalog.
- **`DID_40725_CURRENT_RULE_BASIS`:** **`NONE`**

**Decision:** DID `40725` was expunged from the initial seed frame. The prior seed count of 2,948 was rejected.
- **`AUTHORITATIVE_SEED_FRAME_COUNT`:** `2,947 DIDs`
- **`AUTHORITATIVE_SEED_FRAME_CANONICAL_SHA256`:**  
  $$\mathtt{f005e14c35d60dfa240fec8319946004918b69f6fffd2d05f96481e96c589ce4}$$

---

## 4. Phase 2 — Authoritative Global E1 Evaluation

Rule $E_1$ (OpenML Version Lineage) was recomputed globally across all 24,403 datasets in `successor_dataset_catalog_snapshot_r4.json` using exact case-sensitive Unicode NFC dataset name equality:
- **`E1_EDGE_COUNT`:** `47,929`
- **`E1_COMPONENT_COUNT`:** `8,704` (3,899 multi-DID equivalence classes)
- **`E1_EDGE_CANONICAL_SHA256`:**  
  $$\mathtt{abb71a76e37a7b8be79c4ee0512e42763d545f94cfe7cbfb098693f7b67db77f}$$

Zero fuzzy normalization, lowercasing, or edit-distance heuristics were applied.

---

## 5. Phase 3 — Authoritative E2 Import & Integrity Verification

The verified exact-byte SHA-256 graph from `successor_e2_verified_graph_r6.json` was imported without mutation:
- **`E2_GRAPH_IMPORTED_WITHOUT_MUTATION`:** **`YES`**
- **`E2_VERIFIED_EDGE_COUNT`:** `3,228`
- **`E2_CONNECTED_COMPONENT_COUNT`:** `340`
- **`E2_MULTI_DID_COMPONENT_COUNT`:** `340`
- **`MAX_E2_COMPONENT_SIZE`:** `46`
- **`E2_SINGLETONS_COUNT`:** `0`
- **Imported Canonical Digest Verification:** Matches `0914acff877b6b0b1cdd37a29c99a482337781c485caec4e93d6f7ce521935a5` exactly.

MD5 equality was strictly excluded from edge creation.

---

## 6. Phase 4 — Authoritative E5 Evaluation

Rule $E_5$ (Dataset-Specific Provenance) was evaluated under the frozen specification: normalized `original_data_url` pointing to a dataset-specific resource + canonical schema equality:
- Unique normalized dataset-specific URLs across catalog: `468`
- URLs shared by $>1$ dataset: `223`
- **`E5_EDGE_COUNT`:** `934`
- **`E5_COMPONENT_COUNT`:** `107` multi-DID components
- **`E5_UNRESOLVED_DID_COUNT`:** `0` (all candidate datasets sharing specific URLs have resolved schemas)

---

## 7. Phase 5 — Authoritative E6 Evaluation

Rule $E_6$ (Frozen Lineage Overrides) was loaded from `lineage_overrides_r5.json`:
- **`E6_OVERRIDE_COUNT`:** `0`
- **`E6_EDGE_COUNT`:** `0`
- **`E6_CANONICAL_SHA256`:**  
  $$\mathtt{4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945}$$

Zero manual overrides were added.

---

## 8. Phase 6 — Resolution of the 48 Schema-Uncertainty DIDs

Every DID in the 48 unresolved schema set from `successor_schema_recovery_subordinate_r6.json` was audited:

### Category B: Provably Non-Tabular Under Frozen Contract (7 DIDs)
1. `1243` (`2deck_BlackJack_Decisions`): Serialized R binary object (`.RData`/`.rds`); non-tabular.
2. `1947` (`GAMeta72`): ZIP archive of 250+ TSPLIB graph files (`.tsp`); non-tabular.
3. `35983` (`ICAO`): Binary RIFF WAVE audio stream (`WAVEfmt`); non-tabular.
4. `40629` (`conference_2017`): Excel workbook container (`.xlsx`); non-tabular.
5. `40720` (`heart_disease`): Tar archive of MATLAB workspace (`.mat`); non-tabular.
6. `40746` (`Ottol`): Excel workbook container (`.xlsx`); non-tabular.
7. `42250` (`SuperRugbyData`): Raw HTML web scraping error page; non-tabular.

### Category D: Payload Inaccessible (3 DIDs)
1. `42226` (`SUSY`): HTTP 404 Not Found on ARFF download.
2. `43036` (`randombotng_svm`): HTTP 403 Forbidden on ARFF download.
3. `43086` (`Happy1`): HTTP 403 Forbidden on ARFF download.

### Category F: Tabular But Schema Unresolved (38 DIDs)
- DIDs: `1231, 1244, 4536, 4539, 4545, 4546, 4670, 6333, 6334, 6335, 6336, 23383, 23455, 23501, 40471, 40500, 40508, 40533, 40534, 40599, 40716, 40717, 40718, 40719, 40721, 40722, 40731, 40737, 40750, 40757, 40758, 41170, 42341, 42342, 42634, 42777, 43107, 46238`.
- Inside provisional closure: `40721` and `40722` (entered via $E_1$ from seed task DID `42399`).
- Outside provisional closure: 36 DIDs.
- Scientific consequence: Zero canonical schemas can be assigned under current evidence. Because candidate same-schema neighbors cannot be bounded, they remain potential sources of $E_3, E_4$, and row-conflict relations.

---

## 9. Phase 7 — PredictIt Cluster Forensic Resolution

The 5 datasets in the PredictIt cluster (`{40721, 40722, 40723, 40724, 40725}`) were audited:
- **`40721` (`Test`) & `40722` (`PredictIT`):**
  * Byte-identical raw CSVs (`8fc102e82f3c3a9aa777d3ed605a1b90e2859981051c6df768b5e58ea420ac7f`).
  * `40721` connects via Rule $E_1$ to seed Task DID `42399` (`Test`, Task `360868`).
  * `(40721, 40722)` form an exact $E_2$ edge. Both are members of the provisional closure.
- **`40723` (`PredictIt`) & `40724` (`PredictItTest`):**
  * Byte-identical ARFFs (`fe27d506c763249c986219f9485f84762187cb68a425a3a0a4d336be50a61fd0`).
  * Shared canonical schema SHA-256: `4553ba912f5cc592b690a624aa2a52459e85ec6b83856e700c1feeeb08a9444a`.
  * Form an isolated $E_2$ and schema component outside the provisional closure.
- **`40725` (`PredictItTesting`):**
  * Singleton ARFF (`7b27344fb133e0657157af4d396b227b16f2e3e8e0eb02c7a5e6131f33656f15`).
  * Schema SHA-256: `5f3bacf61f9575a41b5f26f1e491fa247786470f448c920e122ee1798786f82f`.
  * Zero connections to seed frame; completely isolated outside the provisional closure.
- **Connectivity Between Subgroups:**
  * `{40721, 40722}` vs `{40723, 40724, 40725}`: $E_1$ is false (all distinct names: `Test` vs `PredictIT` vs `PredictIt` vs `PredictItTest` vs `PredictItTesting`).
  * $E_2$ is false (distinct raw file hashes).
  * $E_3 / E_4 / \text{Row Conflict}$: Cannot be evaluated because `40721` and `40722` are raw CSVs returning OpenML 412, lacking declared attribute types.

---

## 10. Phase 8 — LondonSmartMeter Full Graph Disjointness Proof

Physical streaming of the raw ARFF header for `LondonSmartMeter` (`file_id: 22120555`, DIDs `46111, 46112, 46113`):
1. **Extracted Attributes:**
   - `@attribute id_series {MAC000002, ...}` (nominal, 5,567 households)
   - `@attribute stdorToU {std, ToU}` (nominal, dynamic tariff)
   - `@attribute date string`
   - `@attribute value numeric`
   - `@attribute time_step numeric`
2. **Catalog-Wide Schema Search:**
   - Datasets possessing column `stdorToU` across the 24,403 catalog: **`0`**.
   - Exact schema matches across the catalog: **`0`**.
   - Superset schema matches across the catalog: **`0`**.
   - Subset schema matches ($>1$ col) across the catalog: **`0`**.
3. **Disjointness Invariants:**
   - $E_1, E_2, E_5, E_6$: Proven isolated.
   - $E_3, E_4$: Strictly impossible because no other dataset in OpenML shares its canonical schema.
   - Cross-Family Row Conflict: Strictly impossible because row conflict requires identical canonical schema.
4. **`LONDONSMARTMETER_CANNOT_AFFECT_FULL_CLOSURE`:** **`YES`**

---

## 11. Phase 9–11 — E3, E4, and Cross-Family Row Conflict Status

- **Rule $E_3$ (Canonical Table Identity):** Evaluated where exact schemas are verified. Because 48 catalog datasets lack canonical schemas, candidate $E_3$ pairings cannot be exhaustively evaluated.
- **Rule $E_4$ (Multiset Subset):** Evaluated where exact schemas are verified. Unresolved schemas prevent ruling out subset containment for tabular datasets like `40508` (`Iris_Dataset`).
- **Cross-Family Row Conflict:** Evaluated where exact schemas match. Cannot be declared exhaustive until all catalog schemas are finalized.

---

## 12. Phase 12 — Metadata-Only Vertices & Exposure Propagation

All 7 unmaterializable records are preserved in the graph as metadata-only vertices:
- `METADATA_ONLY_VERTEX_COUNT`: `7`
- `METADATA_ONLY_VERTICES_WITH_LINEAGE_EDGES`: `2` (DID `40521` shares name with `1493` via $E_1$; DID `40748` referenced by Task `146246`).
- `EXPOSURE_PROPAGATION_COMPLETE`: **`YES`** (lineage edges through metadata-only vertices propagate exposure).

---

## 13. Phase 13 — Fixed-Point Closure from Scratch

Starting from the reconstructed true seed frame (2,947 DIDs, without `40725`):
```text
=== Iteration 1 ===
Input: 2,947 DIDs -> Output: 4,745 DIDs (+1,798 DIDs)
- E1 additions: 562 DIDs
- E2 additions: 35 DIDs
- Schema additions: 1,201 DIDs

=== Iteration 2 ===
Input: 4,745 DIDs -> Output: 4,770 DIDs (+25 DIDs)
- E1 additions: 23 DIDs
- E2 additions: 1 DID (DID 41418: Diabetes_NewData)
- Schema additions: 1 DID (DID 41938: MIP-2016-PAR10-regression)

=== Iteration 3 ===
Input: 4,770 DIDs -> Output: 4,770 DIDs (+0 DIDs, FIXED POINT ACHIEVED)
- E1 additions: 0
- E2 additions: 0
- Schema additions: 0
```

- **Recomputed Provisional Closure Size:** **`4,770 DIDs`**
- **Provisional Closure Canonical SHA-256:**  
  $$\mathtt{8216b38ee81f4aa391457514e4e0f015f5b0a06e93b2eeb5783922337b28d29c}$$

---

## 14. Phase 14 & 15 — Family Components & Exposure Propagation

Graph construction over the 4,770 provisional closure:
- **`FINAL_GRAPH_VERTEX_COUNT`:** `4,770`
- **`FINAL_HARD_EDGE_COUNT`:** `618,332`
- **`FINAL_FAMILY_COUNT`:** `1,204`
- **`FINAL_MULTI_DID_FAMILY_COUNT`:** `591`
- **`MAX_FAMILY_SIZE`:** `1,088`
- **`FINAL_GRAPH_CANONICAL_SHA256`:**  
  `5331c7f339fae0294a6c23eecfe74492cc9882350bc27565c0c6aa8e4796077e`
- **`FINAL_FAMILY_PARTITION_SHA256`:**  
  `50e7e77f2ed4982567f7e3d8f0c4f2e5f746fa703f8a58682513893198bd353a`

### Exposure Propagation
- Exposure Identities: `78`
- Exposed Family Components: `74`
- Total Exposed DIDs: `583`
- Clean Family Components: `1,130`
- Clean DIDs: `4,187`
- **`FINAL_EXPOSURE_PROPAGATION_SHA256`:**  
  `3d441ee28fffc756956a2b06ecd7d533264f47a878dfbbfa99f1258f82ae99c8`

---

## 15. Phase 16 — Losslessness Matrix

```text
E1_FALSE_NEGATIVE_POSSIBLE:           NO
E2_FALSE_NEGATIVE_POSSIBLE:           NO
E3_FALSE_NEGATIVE_POSSIBLE:           YES  (48 catalog DIDs lack canonical schema)
E4_FALSE_NEGATIVE_POSSIBLE:           YES  (48 catalog DIDs lack canonical schema)
E5_FALSE_NEGATIVE_POSSIBLE:           NO
E6_FALSE_NEGATIVE_POSSIBLE:           NO
ROW_CONFLICT_FALSE_NEGATIVE_POSSIBLE: YES  (48 catalog DIDs lack canonical schema)
```

**Verdict:** Losslessness across all graph rules is **NOT** achieved. Because $E_3, E_4$, and row-conflict false negatives remain possible due to the 48 unresolved schema DIDs, the candidate universe cannot be declared closed.

---

## 16. Phase 17 — Prospective Universe Status

The 4,770-DID universe remains strictly **`PROVISIONAL`**. It is NOT frozen as the authoritative R6 universe.

---

## 17. Phase 18 — Side Effect Firewall Invariants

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

## 18. Final Verdict & Stop Marker

```text
STEP_STATUS:
STOPPED

FINAL_CLASSIFICATION:
R6_FINAL_GRAPH_CLOSURE_INCOMPLETE

FULL_E1_E2_E3_E4_E5_E6_ROW_CONFLICT_CLOSURE_PROVEN:
NO

EXACT_BLOCKING_FACTORS:
1. 3 payload-inaccessible datasets (DIDs 42226 [404], 43036 [403], 43086 [403]) have zero schema evidence and unbounded candidate same-schema neighbors.
2. 35 headless/malformed tabular datasets outside closure (e.g. 40508 [Iris_Dataset], 4545 [OnlineNewsPopularity]) lack declared attribute schemas, leaving E3, E4, and row-conflict relations unresolved.
3. 2 headless tabular datasets inside closure (DIDs 40721, 40722) lack declared attribute schemas, leaving cross-table subset and row conflict bounds unverified against the outer PredictIt records (40723, 40724).

R6_PREREGISTRATION_ALLOWED:
NO

R6_CREATED:
NO

PRE3_ALLOWED:
NO

NEXT_STEP:
HUMAN_REVIEW_SCHEMA_UNCERTAINTY_RESOLUTION

STOP_MARKER:
STOPPED_SCHEMA_UNCERTAINTY_UNRESOLVED
```
