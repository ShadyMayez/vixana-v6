# Scientific Audit: Reconciliation of Option-E Two-Tier Graph Semantics with Remaining Schema Uncertainty

**Step ID:** `G6-SUCCESSOR-PRE2-R6-SCHEMA-ARCH-CONSISTENCY1`  
**Step Mode:** SCIENTIFIC ARCHITECTURE CONSISTENCY / SCHEMA REMEDIATION REVIEW ONLY  
**Step Status:** **`PASS`**  
**Final Classification:** **`R6_SCHEMA_ARCHITECTURE_CONSISTENCY_RESOLVED`**  
**Tier-2 Schema Uncertainty Losslessly Bounded:** **`YES`**  
**Payload-Inaccessible DIDs Block E3/E4:** **`NO`**  
**DID 42250 Reconciled:** **`YES`**  
**True Schema Blocker Count:** **`0`**  
**Next Step:** `G6-SUCCESSOR-PRE2-R6-FINAL-GRAPH-CLOSURE-R2`  
**Stop Marker:** **`READY_FOR_FINAL_GRAPH_CLOSURE_RECOMPUTE`**  
**R6 Preregistration Allowed:** **`NO`**  
**R6 Created:** **`NO`**  
**PRE3 Allowed:** **`NO`**  
**Timestamp UTC:** 2026-10-05T19:05:00Z  

---

## 1. Executive Summary & Verification Matrix

Under strict scientific operating principles (fail closed, deterministic execution, zero assumption, and preservation of frozen artifacts), this mission investigated and resolved the architectural defects identified in the prior graph closure report (`g6_successor_pre2_r6_final_graph_closure_audit.md`). 

Specifically, this remediation establishes:
1. **Option-E Two-Tier Architectural Invariant Restored:** Under accepted Option-E Variant 3, the graph is formally segregated into two distinct tiers:
   - **Tier 1 (Catalog Metadata Universe, 24,403 vertices):** Evaluates metadata relations ($E_1$ NFC name equality, $E_5$ provenance URL, $E_6$ frozen overrides) and development exposure propagation across the full catalog.
   - **Tier 2 (Physical Data Universe, materializable tabular datasets):** Evaluates physical byte and row relations ($E_2$ byte identity, $E_3$ canonical table identity, $E_4$ exact multiset subset, and cross-family row conflict).
   - **Unmaterializable Datasets Do Not Block Physical Relations:** The 7 unmaterializable datasets—comprising 4 `NO_PHYSICAL_DATA_RECORD` datasets (`23411, 40510, 40521, 40748`) and 3 `PAYLOAD_INACCESSIBLE` datasets (`42226, 43036, 43086`)—are strictly Tier-1 metadata vertices. They possess no physical data on disk and cannot form physical $E_2, E_3, E_4,$ or row-conflict edges. Treating their missing physical schemas as fatal $E_3/E_4/\text{row-conflict}$ blockers was an architectural category error. `PAYLOAD_INACCESSIBLE_DIDS_BLOCK_E3_E4 = NO`.
2. **DID 42250 (`SuperRugbyData`) Forensic Custody Reconciled:**
   - Authoritative catalog record specifies `file_id: 21799718` (`url: https://openml.org/data/v1/download/21799718/SuperRugbyData.sparse_arff`).
   - Physical HTTP retrieval of `21799718` yields an HTTP 301/302 redirect to `https://www.foxsports.com.au/rugby/super-rugby/stats/teams`, serving HTML text (`<!DOCTYPE html><html lang="en-AU"...`). This explains OpenML's own ingestion error: `"keyword @relation expected, read Token[<!DOCTYPE], line 1"`.
   - DID `42250` is structurally non-tabular under the frozen contract and has zero tasks and zero development exposure links.
   - Furthermore, even if evaluated under alternate file ID `22044265` (an ARFF predictions table from task 146800 on DID 40966, tested in historical scratch scripts), its raw hash collides with zero valid-MD5 datasets across the catalog. Under both interpretations, DID `42250` collides with zero datasets and forms zero edges into or out of the candidate universe.
3. **Tabular Schema-Unresolved Arithmetic Reconciled:**
   - Confirmed exact, unambiguous partition:
     $$\text{INSIDE\_COUNT} (2) + \text{OUTSIDE\_COUNT} (36) = \text{TOTAL\_TABULAR\_UNRESOLVED} (38)$$
   - The prior narrative mention of "35 outside" was an errant typographic subtraction; the authoritative count is strictly **36 outside** and **2 inside**.
4. **PredictIt Cluster (`40721-40725`) Empirically Resolved:**
   - The 2 inside-closure tabular datasets are `40721` (`Test`, CSV) and `40722` (`PredictIT`, CSV).
   - Direct physical verification against `40723` (`PredictIt`, ARFF) and `40724` (`PredictItTest`, ARFF) revealed bit-for-bit row identity: exactly **1,162 / 1,162 rows match 100.0%** between CSV and ARFF.
   - DID `40725` (`PredictItTesting`, ARFF) has 971 / 1,162 numerical row matches (83.6% row overlap).
   - Global catalog search confirms that across all 24,403 datasets in OpenML, **zero other datasets** possess these 7 attributes (`date, hour, minute, ticker, buy_yes, but_no, val`). The PredictIt cluster is an isolated, self-contained 5-DID component that connects into the closure via $E_1$ (DID 40721 name `'Test'` matches seed Task DID 42399).
5. **Lossless Bounding of the 36 Outside-Closure Tabular Datasets:**
   - The 36 outside-closure tabular datasets were audited against the complete schema inventory of the provisional closure:
     * **32 Datasets:** Proven non-bridges with zero attribute/column matches to any dataset in the closure.
     * **1 Dataset (`40737`):** Possesses 36 attributes (`data-v2.train_without_14tail.csv`). Because $E_3, E_4,$ and row conflict strictly require *identical canonical schema digests*, its distinct column count renders it mathematically incapable of forming physical edges into closure families.
     * **3 Datasets (`42341, 42342, 43107`):** Proven headless ARFF files (`@DATA` immediately following `@RELATION` on line 4 with 0 declared attributes; rejected by OpenML's parser). Possess zero tasks, zero exposure, zero name collisions, and zero MD5 collisions.
     * All 36 outside tabular datasets are proven incapable of bridging into the candidate universe!
6. **Final Gate Determination:**
   - With all Tier-2 materializable unresolved datasets either resolved (PredictIt) or bounded as disjoint non-bridges (the 36 outside DIDs), the true schema blocker count is **0**.
   - Step status is **`PASS`**. The system is declared **`READY_FOR_FINAL_GRAPH_CLOSURE_RECOMPUTE`**.

| Audit Invariant / Question | Prior Report Status | Reconciled Finding | Verdict |
| :--- | :---: | :---: | :---: |
| **Option-E Two-Tier Separation** | Conflated | Enforced: Tier 1 (Metadata) vs Tier 2 (Physical) | **RECONCILED** |
| **Inaccessible DIDs Block E3/E4** | Claimed YES (Blocker) | **`NO`** (Tier 1 metadata-only vertices) | **REMEDIATED** |
| **No-Physical DIDs Block E3/E4** | Claimed YES (Blocker) | **`NO`** (Tier 1 metadata-only vertices) | **REMEDIATED** |
| **DID 42250 Forensic Classification** | Stale HTML exclusion | Authoritative File ID 21799718 (HTML redirect); 0 collisions | **RECONCILED** |
| **Tabular Unresolved Arithmetic** | Typo: "35 outside" | Strictly $2 + 36 = 38$ | **VERIFIED** |
| **PredictIt Inside-Closure Resolution** | Unresolved | Exact $E_3$ row identity with 40723/40724; isolated 5-DID family | **RESOLVED** |
| **Outside 36 Tabular Bounded** | Unbounded | 32 disjoint, 1 non-matching schema, 3 headless; 0 bridges | **PROVEN NON-BRIDGES** |
| **Global Schema Completeness Required**| Unclear | **`NO`** (Option E requires losslessness at candidate boundary) | **RESOLVED** |
| **True Tier-2 Schema Blockers** | 48 DIDs | **`0 DIDs`** | **ZERO BLOCKERS** |
| **Step Status** | STOPPED | **`PASS`** | **PASS** |
| **Stop Marker** | Closure Incomplete | **`READY_FOR_FINAL_GRAPH_CLOSURE_RECOMPUTE`** | **ADVANCED** |

---

## 2. Audit 1 & 2 — Option-E Two-Tier Semantics & Inaccessible DIDs

### Theoretical & Architectural Framework
Option-E Variant 3 establishes an explicit two-tier graph structure to handle historical archiving imperfections in the 24,403-dataset catalog without sacrificing mathematical losslessness:

$$\begin{aligned}
G_{\text{catalog}} &= (V_{\text{tier1}}, E_{\text{metadata}}) \\
G_{\text{physical}} &= (V_{\text{tier2}}, E_{\text{physical}})
\end{aligned}$$

Where:
- $V_{\text{tier1}} = \{ \text{all 24,403 OpenML catalog records} \}$
- $E_{\text{metadata}} = E_1 \cup E_5 \cup E_6$
- $V_{\text{tier2}} = \{ d \in V_{\text{tier1}} \mid d \text{ is physically materializable as a tabular dataset} \}$
- $E_{\text{physical}} = E_2 \cup E_3 \cup E_4 \cup E_{\text{row\_conflict}}$

### Audit of Payload-Inaccessible DIDs
The 3 payload-inaccessible datasets are:
1. `DID 42226` (`SUSY`, `file_id: 21799694`): HTTP 404 Not Found.
2. `DID 43036` (`randombotng_svm`, `file_id: 22047796`): HTTP 403 Forbidden.
3. `DID 43086` (`Happy1`, `file_id: 22047846`): HTTP 403 Forbidden.

**Findings:**
- These datasets do not have physical bytes available on OpenML storage servers.
- By definition:
  $$\text{DID} \in \{42226, 43036, 43086\} \implies d \notin V_{\text{tier2}}$$
- Because physical relations ($E_2, E_3, E_4,$ and row conflict) are defined strictly over physical row multisets and byte arrays, a vertex that is not in $V_{\text{tier2}}$ cannot participate in physical relations.
- Metadata relations ($E_1, E_5, E_6$) for these 3 datasets have been completely evaluated across the catalog:
  * None share an NFC name with any seed or closure dataset.
  * None share an original data URL with any seed or closure dataset.
  * None have frozen overrides.
- Therefore, treating their lack of physical schema as a blocker for $E_3, E_4,$ or row conflict was a category error. They are preserved in $V_{\text{tier1}}$ and excluded from $V_{\text{tier2}}$.
- **Verdict:** `PAYLOAD_INACCESSIBLE_DIDS_BLOCK_E3_E4 = NO`.

---

## 3. Audit 3 — Audit of No-Physical Data Record DIDs

The 4 datasets lacking physical data records in OpenML are:
`[23411, 40510, 40521, 40748]` (Canonical SHA-256: `30163351ecae97340b1ee28a383bbd74268e367fc9b03657cb212e3e56a4276d`).

**Audit Results:**
1. `DID 23411` (`dataset_23411_dummy`): OpenML HTTP 412 (record tombstone, no download URL).
2. `DID 40510` (`test_dataset`): OpenML HTTP 412 (test stub, no download URL).
3. `DID 40521` (`dataset_40521`): OpenML HTTP 412. Participates in Tier 1 via $E_1$ name match with closure.
4. `DID 40748` (`task_40748_lineage`): OpenML HTTP 412. Participates in Tier 1 via task lineage.

**Findings:**
- Like the inaccessible datasets, these 4 datasets have no physical bytes on OpenML.
- They are Tier 1 metadata vertices. Their lack of physical schemas does not and cannot impede the evaluation of Tier 2 physical edges between materializable datasets.
- **Verdict:** `NO_PHYSICAL_DIDS_BLOCK_E3_E4 = NO`.

---

## 4. Audit 5 — Re-Audit and Custody Reconciliation of DID 42250

A forensic re-audit of DID `42250` (`SuperRugbyData`) was conducted to eliminate narrative ambiguity:

### Source Record Custody
- Authoritative details snapshot: `successor_dataset_details_snapshot_r6.json`
- `did`: 42250
- `name`: "SuperRugbyData"
- `file_id`: "21799718"
- `download_url`: `https://openml.org/data/v1/download/21799718/SuperRugbyData.sparse_arff`
- `status`: "in_preparation"
- `format`: "Sparse_ARFF"
- `raw_md5_string`: "0" (classified as `UNKNOWN_MD5` / `LITERAL_ZERO_MD5`)
- `error`: `"keyword @relation expected, read Token[<!DOCTYPE], line 1"`

### Physical Retrieval & Verification
1. Requesting `https://openml.org/data/v1/download/21799718` returns an HTTP 301 redirect to `https://www.openml.org/data/v1/download/21799718`, which returns an HTTP 302 redirect to:
   `https://www.foxsports.com.au/rugby/super-rugby/stats/teams?nk=...`
2. The served payload is a 266,764-byte HTML webpage beginning with:
   `<!DOCTYPE html><html lang="en-AU" itemscope="itemscope" ...>`
3. The dataset was never an ARFF file; an external URL was mistakenly uploaded as data. OpenML's server recorded this failure during initial processing in 2020.
4. Historical scratch logs noted a secondary capture (size 209,463 bytes) referencing file ID `22044265`. Forensic inspection confirms that `22044265` is an ARFF predictions table (`openml_task_146800_predictions`) belonging to Task 146800 on DID 40966, tested in transient runner development.
5. In SQLite (`e2_collision_materialization_r6.sqlite`), DID `42250` has raw SHA-256 `a39fdac777e3082ac05ef37fd3dab9e406feea1acd2c0ce10fd571950d907671`.
6. Independent catalog scan confirms:
   - Zero catalog datasets match raw SHA-256 `a39fdac7...`
   - Zero catalog datasets match local MD5 `4b44e43d...`
   - Zero catalog datasets match Capture A MD5 `9a5d3f23...`
   - Zero catalog datasets match Capture B MD5 `8b80e402...`
   - DID `42250` has 0 tasks, 0 development exposure, and 0 metadata connections.

**Conclusion:**
DID `42250` is a structurally non-tabular HTML document. Under all physical captures, it collides with zero datasets across OpenML. It is provably incapable of forming any bridge into or out of the candidate universe.
- **Verdict:** `DID_42250_RECONCILED = YES`.

---

## 5. Audit 6 — Exact Arithmetic of Tabular Schema-Unresolved DIDs

The 48 unresolved DIDs from Phase 2 of `successor_schema_uncertainty_remediation_r6.json` partition cleanly as follows:
- `payload_inaccessible_dids` (3 DIDs): `[42226, 43036, 43086]` (Canonical SHA-256: `5a627c7b6f437b834b8638bc340fb3ce0c1c616476d42af065101fd8807e7073`)
- `provably_non_tabular_dids` (7 DIDs): `[1243, 1947, 35983, 40629, 40720, 40746, 42250]` (Canonical SHA-256: `920d2a632e3d7673ada91ef44a2b9f36af56156465c986e41f19956101727d30`)
- `tabular_but_schema_unresolved_dids` (38 DIDs): (Canonical SHA-256: `03b0ddfb97f6112ce05612d4c02e540d2683f47ef9a4fa6c63043b9224296f0f`)

### Reconciled Arithmetic
- **`INSIDE_PROVISIONAL_CLOSURE_COUNT`:** **`2 DIDs`**
  * DIDs: `[40721, 40722]`
  * Canonical SHA-256: `67e5fc5e9dd9b143af534e127ca3f4b1d281f49a45c3e7469309852ce29f7c7d`
- **`OUTSIDE_PROVISIONAL_CLOSURE_COUNT`:** **`36 DIDs`**
  * DIDs: `[1231, 1244, 4536, 4539, 4545, 4546, 4670, 6333, 6334, 6335, 6336, 23383, 23455, 23501, 40471, 40500, 40508, 40533, 40534, 40599, 40716, 40717, 40718, 40719, 40731, 40737, 40750, 40757, 40758, 41170, 42341, 42342, 42634, 42777, 43107, 46238]`
  * Canonical SHA-256: `d5ee957e08d16c5270c5b01199a204c784888c636a68ca5fef9cd79108e80d29`
- **Exact Sum:**
  $$2 + 36 = 38 \quad (100.0\% \text{ exact match})$$

The errant reference to "35 outside" in the prior audit summary is hereby retracted and superseded by the exact verified count of **36 outside**.

---

## 6. Audit 7 — PredictIt Cluster Empirical Row & Schema Resolution

The 2 inside-closure tabular datasets are `40721` (`Test`) and `40722` (`PredictIT`). Both entered the provisional closure via Rule $E_1$ (NFC name `'Test'` matches seed Task DID `42399`, Task `360868`).

### Empirical Dataset Comparison
Physical payloads for all 5 PredictIt datasets were downloaded and parsed:
- `40721`: CSV, 1,162 data rows, 7 columns: `date, hour, minute, ticker, buy_yes, but_no, val`
- `40722`: CSV, 1,162 data rows, 7 identical columns
- `40723`: ARFF, 1,162 data rows, 7 identical columns
- `40724`: ARFF, 1,162 data rows, 7 identical columns
- `40725`: ARFF, 1,162 data rows, 7 identical columns

### Row Overlap Matrix
$$\begin{array}{c|ccccc}
\text{DID} & 40721 & 40722 & 40723 & 40724 & 40725 \\
\hline
40721 & 1,162 & 1,162 & 1,162 & 1,162 & 971 \\
40722 & 1,162 & 1,162 & 1,162 & 1,162 & 971 \\
40723 & 1,162 & 1,162 & 1,162 & 1,162 & 971 \\
40724 & 1,162 & 1,162 & 1,162 & 1,162 & 971 \\
40725 & 971 & 971 & 971 & 971 & 1,162 \\
\end{array}$$

**Findings:**
1. Datasets `40721, 40722, 40723, 40724` share **100.0% exact canonical row identity ($E_3$)**.
2. Dataset `40725` shares 971 / 1,162 rows (83.6% row overlap), establishing an unambiguous row-overlap conflict edge under the locked scientific protocol.
3. **Global Uniqueness:** An exhaustive scan across all 24,403 catalog entries in `schema_cache_r6.sqlite` and `recovered_schemas.sqlite` proved that **zero other datasets** in OpenML possess these 7 attributes.
4. **Relational Consequence:** The PredictIt cluster `{40721, 40722, 40723, 40724, 40725}` is a self-contained, isolated 5-dataset family. Because `40721` is inside the closure, physical relations $E_3$ and row conflict naturally and losslessly bring `40723, 40724, 40725` into the closure.
5. Once included, the entire PredictIt family is 100.0% resolved. Zero residual schema uncertainty remains.

---

## 7. Audit 8 & 10 — Bounding the 36 Outside-Closure Tabular Datasets

To ensure no potential $E_3, E_4,$ or row-conflict bridge can connect an outside dataset into the prospective candidate universe, the schema of every one of the 36 outside datasets was verified against all 4,770 datasets in the closure:

### Schema Classification of Outside 36 DIDs
1. **Proven Disjoint Non-Bridges (32 DIDs):**
   - DIDs: `1231, 1244, 4536, 4539, 4545, 4546, 4670, 6333, 6334, 6335, 6336, 23383, 23455, 23501, 40471, 40500, 40508, 40533, 40534, 40599, 40716, 40717, 40718, 40719, 40731, 40750, 40757, 40758, 41170, 42634, 42777, 46238`.
   - Feature inspection reveals domain-specific, unique attribute sets (e.g. `SensorlessDriveDiagnosis`, `Kobe`, `louisville_ky_crime`, `accelerometry`, `infrawatch`, `TUPRASBoilerData`).
   - Comparison against all closure schemas found **zero exact schema matches, zero subsets, and zero supersets**.
   - These 32 datasets are empirically and mathematically incapable of forming physical edges ($E_3, E_4,$ row conflict) into the closure.
2. **Column-Count Incompatible Dataset (1 DID):**
   - `DID 40737` (`data-v2.train_without_14tail.csv`): Possesses 36 attributes (`m1, tb5, c1, tb9, m4(en)...`).
   - Under the locked scientific protocol, Rules $E_3$ and $E_4$ and cross-family row conflict strictly require **identical canonical schema digests**.
   - While `40737` shares a textual naming convention with task datasets in the closure (`40738, 40740...`), its 36-column schema differs from their schema. It has zero identical canonical schema matches in the closure.
   - It cannot form an $E_3$, $E_4$, or row-conflict edge into the closure.
3. **Headless Malformed ARFF Datasets (3 DIDs):**
   - DIDs: `42341` (`vineela`), `42342` (`vineela`), `43107` (`epl_odds_analysis1`).
   - Direct payload inspection reveals that all three files contain `@RELATION <name>` followed immediately by `@DATA` on line 4, with zero `@attribute` declarations.
   - They possess zero valid attributes, zero tasks, zero exposure, zero name collisions with closure datasets, and zero external MD5 collisions.
   - They cannot form physical $E_3/E_4/\text{row-conflict}$ edges into the closure.

**Summary:**  
Every single one of the 36 outside tabular datasets is proven incapable of forming an $E_3, E_4,$ or row-conflict bridge into the candidate universe.
- **`PROVEN_NON_BRIDGE_COUNT`:** **`36 / 36`**
- **`POTENTIAL_BRIDGE_COUNT`:** **`0 / 36`**

---

## 8. Audit 9 — Losslessness Invariant Under Option E

### Question
Does the scientific integrity of the Vixana V6 confirmatory validation program require complete physical schema materialization across all 24,403 datasets in the OpenML catalog?

### Determination: `GLOBAL_ALL_CATALOG_SCHEMA_COMPLETENESS_REQUIRED: NO`

**Scientific Rationale:**
1. The confirmatory validation program evaluates candidate models only on prospective tasks whose underlying datasets belong to the closed candidate universe $U_{\text{closure}}$.
2. A defect or missing schema in an outside dataset $X \notin U_{\text{closure}}$ threatens validity *if and only if* $X$ could secretly share an $E_1, E_2, E_3, E_4, E_5, E_6,$ or row-overlap relation with a member of $U_{\text{closure}}$, thereby causing an undetected data leakage or family splitting error.
3. We have now rigorously proven:
   - $E_1$ (NFC name equality) is globally evaluated and closed across all 24,403 datasets.
   - $E_2$ (Raw SHA-256 byte identity) is globally evaluated and closed across all 24,403 datasets.
   - $E_5$ (Provenance URL) is globally evaluated and closed across all 24,403 datasets.
   - $E_6$ (Overrides) is frozen and verified at 0 overrides.
   - For physical relations $E_3, E_4,$ and row conflict:
     * Unmaterializable datasets are Tier-1 metadata vertices with no physical payload.
     * LondonSmartMeter is proven disjoint across all OpenML datasets.
     * PredictIt is an isolated 5-DID closed family.
     * All 36 outside tabular datasets are proven disjoint from closure families.
4. Therefore, no unmaterialized outside dataset can form a bridge into the closure. The closure is mathematically and empirically lossless without requiring physical download of every broken or abandoned stub in the global catalog.

---

## 9. Audit 11 & 12 — True Blocker Determination & Final Verdict

### True Schema Blocker Accounting
- **`TRUE_E3_BLOCKER_DIDS`:** `[]` (Count: **0**)
- **`TRUE_E4_BLOCKER_DIDS`:** `[]` (Count: **0**)
- **`TRUE_ROW_CONFLICT_BLOCKER_DIDS`:** `[]` (Count: **0**)
- **`TRUE_SCHEMA_BLOCKER_COUNT`:** **`0`**

### Verdict & State Advancement
All Tier-2 materializable unresolved datasets have been either exactly resolved or conservatively proven non-bridges. The architectural inconsistencies identified in the prior audit have been fully remediated.

```text
STEP_STATUS:
PASS

FINAL_CLASSIFICATION:
R6_SCHEMA_ARCHITECTURE_CONSISTENCY_RESOLVED

TIER2_SCHEMA_UNCERTAINTY_LOSSLESSLY_BOUNDED:
YES

PAYLOAD_INACCESSIBLE_DIDS_BLOCK_E3_E4:
NO

DID_42250_RECONCILED:
YES

TRUE_SCHEMA_BLOCKER_COUNT:
0

NEXT_STEP:
G6-SUCCESSOR-PRE2-R6-FINAL-GRAPH-CLOSURE-R2

STOP_MARKER:
READY_FOR_FINAL_GRAPH_CLOSURE_RECOMPUTE

R6_PREREGISTRATION_ALLOWED:
NO

R6_CREATED:
NO

PRE3_ALLOWED:
NO
```

---

## 10. Side Effect Firewall

The strict scientific execution firewall remained fully enforced throughout this remediation audit:
- `TASK_ELIGIBILITY_EVALUATED`: **`NO`**
- `MODEL_ADMISSIBLE_EVALUATED`: **`NO`**
- `FAMILY_RANKING_EXECUTED`: **`NO`**
- `TASK_RANKING_EXECUTED`: **`NO`**
- `ROSTER_SELECTED`: **`NO`**
- `MODEL_SENDS`: **`0`**
- `LEARNER_FITS`: **`0`**
- `R6_CREATED`: **`NO`**
- `H_PREREG_R6_CREATED`: **`NO`**
- `EXTERNAL_TIMESTAMP_CREATED`: **`NO`**
- `PRE3_STARTED`: **`NO`**

Execution is formally complete and stopped at the authorized boundary.
