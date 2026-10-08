# Scientific Human Review: Forensic Audit of E3, E4, and Row-Conflict Completeness

**Step ID:** `G6-SUCCESSOR-PRE2-R6-FINAL-GRAPH-CLOSURE-R2-HR1`  
**Step Mode:** READ-ONLY SCIENTIFIC HUMAN REVIEW  
**Step Status:** **`STOPPED`**  
**Final Classification:** **`R6_FINAL_GRAPH_CLOSURE_R2_HR1_FAILED`**  
**E3 Verified Edge Graph Complete:** **`NO`**  
**E4 Verified Edge Graph Complete:** **`NO`**  
**Row-Conflict Verified Graph Complete:** **`NO`**  
**Internal Verified Family Partition Complete:** **`NO`**  
**Conservative Universe Boundary Lossless:** **`YES`**  
**Unknown-Schema Relations Losslessly Contained:** **`YES`**  
**Prospective Selection Independence Safe:** **`NO`**  
**Unresolved E3 Same-Schema Pairs:** **`613,330`**  
**Unresolved E4 Same-Schema Pairs:** **`613,330`**  
**Unresolved Cross-Family Row-Conflict Pairs:** **`609,417`**  
**R6 Preregistration Allowed:** **`NO`**  
**R6 Created:** **`NO`**  
**PRE3 Allowed:** **`NO`**  
**Next Step:** `G6-SUCCESSOR-PRE2-R6-PHYSICAL-ROW-RELATIONS1`  
**Stop Marker:** **`STOPPED_PHYSICAL_ROW_RELATIONS_UNRESOLVED`**  
**Timestamp UTC:** 2026-10-05T23:20:00Z  

---

## 1. Executive Summary & Verification Matrix

Following the Human Review mandate for `G6-SUCCESSOR-PRE2-R6-FINAL-GRAPH-CLOSURE-R2-HR1`, this forensic audit evaluated the scientific completeness of the physical relations—Rule $E_3$ (Canonical Table Identity), Rule $E_4$ (Exact Canonical Multiset Subset), and Cross-Family Exact-Row Conflict—within the 4,773-DID conservative universe.

### Core Forensic Determinations:
1. **Normative Decoupling from Raw-Byte Identity ($E_2$):**  
   Under the frozen normative specifications ([`successor_family_definition_r5.json`](file:///home/shady/Vixana-V6-science/backend/outputs/successor_preparation/successor_pre2/successor_family_definition_r5.json) and [`successor_overlap_conflict_policy_r5.json`](file:///home/shady/Vixana-V6-science/backend/outputs/successor_preparation/successor_pre2/successor_overlap_conflict_policy_r5.json)):
   - Rule $E_3$ requires identical canonical schema digest AND identical canonical row-multiset digest.
   - Rule $E_4$ requires identical canonical schema digest AND multiset subset containment ($A \subseteq B$).
   - Cross-Family Row Conflict requires distinct verified hard families, identical canonical schema digest, AND at least one exact shared canonical row.
   - **None of these three rules requires raw-byte identity ($E_2$).** Two datasets with distinct raw byte streams (e.g. differing in row ordering, comments, column serialization order, or formatting) can canonicalize to the exact same table ($E_3$), can satisfy subset containment ($E_4$), or can share overlapping rows (Row Conflict).
2. **Identification of Untested Same-Schema Pair Population:**  
   Across the 4,773-DID universe, exactly **4,768 datasets** have positively verified canonical schemas, partitioning into **1,920 distinct schema groups** (422 multi-DID groups). The total same-schema candidate pair space is strictly **615,417 pairs**.
   - Exactly **2,087 pairs** share verified raw byte identity ($E_2$).
   - Exactly **613,330 pairs** possess **distinct raw byte streams** ($E_2$ distinct).
3. **Absence of Canonical Row-Multiset Materialization:**  
   In `FINAL-GRAPH-CLOSURE-R2`, physical row materialization was deferred. Zero canonical row multisets exist on disk for the 4,768 verified-schema datasets. As a result:
   - For all 613,330 distinct-byte same-schema pairs, **zero canonical row-multiset comparisons were executed**.
   - For all 609,417 cross-family same-schema candidate pairs, **zero row intersection tests were executed**.
4. **Correction of Premature Completeness Claims:**  
   Reporting `E3_VERIFIED_EDGE_GRAPH_COMPLETE: YES`, `E4_VERIFIED_EDGE_GRAPH_COMPLETE: YES`, and `ROW_CONFLICT_VERIFIED_GRAPH_COMPLETE: YES` in R2 conflated "zero verified relations under currently downloaded raw byte streams" with "zero possible relations across the catalog."
5. **Lossless Outer Boundary vs. Incomplete Internal Graph:**  
   A critical distinction is established:
   - The **outer candidate universe boundary (4,773 DIDs)** is **100% lossless** because all candidate same-schema neighbors are already contained within the universe.
   - The **internal graph topology** (family partition and row-conflict quarantine) is **incomplete** because unmaterialized same-schema datasets could merge families under $E_3/E_4$ or quarantine families under Row Conflict.
6. **Execution Halts with STOP:**  
   In strict conformance with the failure/remediation path, execution is formally **`STOPPED`**. R6 preregistration cannot proceed until deterministic physical row relations are resolved.

| Audit Metric / Invariant | Prior R2 Report Status | Recomputed HR1 Forensic Finding | Verdict |
| :--- | :---: | :---: | :---: |
| **$E_3$ Requires $E_2$ Byte Equality** | Implicit in code | **`NO`** (Normative rule is byte-independent) | **RULE CLARIFIED** |
| **Distinct Raw Bytes Can Satisfy $E_3$** | Not evaluated | **`YES`** (Row reordering, formatting differences) | **CONFIRMED** |
| **$E_4$ Requires $E_2$ Byte Equality** | Implicit in code | **`NO`** (Proper subset $A \subset B \implies$ distinct bytes) | **RULE CLARIFIED** |
| **Distinct Raw Bytes Can Satisfy $E_4$** | Not evaluated | **`YES`** (Exact multiset containment) | **CONFIRMED** |
| **Row Conflict Requires $E_2$** | Implicit in code | **`NO`** (Partial row overlap across families) | **RULE CLARIFIED** |
| **Conservative Universe Count** | 4,773 DIDs | Strictly **4,773 DIDs** | **INVARIANT MATCH** |
| **Conservative Universe Digest** | `df977cab...` | `df977cab39687c1ec77ed94f5c8b9d392fdaad2a884586e79854e04489bc239e` | **BIT-EXACT** |
| **Unique Schema Groups in $U$** | Not reported | **`1,920 groups`** (422 multi-DID) | **COMPUTED** |
| **Total Same-Schema Pairs in $U$** | Not reported | Strictly **`615,417 pairs`** | **COMPUTED** |
| **Same-Schema Pairs with $E_2$ Equal** | 2,087 | Strictly **`2,087 pairs`** | **VERIFIED** |
| **Same-Schema Pairs with $E_2$ Distinct** | Unreported | Strictly **`613,330 pairs`** | **EXPOSED GAP** |
| **Candidate Cross-Family Conflict Pairs** | Not reported | Strictly **`609,417 pairs`** | **EXPOSED GAP** |
| **Materialized Row Multisets on Disk** | Assumed deferred | Strictly **`0 / 4,768`** | **UNMATERIALIZED** |
| **$E_3$ Row Comparisons Executed** | 2,087 (via $E_2$) | 2,087 evaluated / **613,330 unexecuted** | **INCOMPLETE** |
| **$E_4$ Subset Tests Executed** | 2,087 (via equality) | 2,087 evaluated / **613,330 unexecuted** | **INCOMPLETE** |
| **Row Intersection Tests Executed** | 0 executed | 0 evaluated / **609,417 unexecuted** | **INCOMPLETE** |
| **Conservative Boundary Lossless** | YES | **`YES`** (All possible neighbors inside 4,773) | **UPHELD** |
| **Internal Family Partition Complete** | Claimed YES | **`NO`** (Pending physical row relations) | **CORRECTED** |
| **Prospective Independence Safe** | Claimed YES | **`NO`** (Risk of unquarantined row conflict) | **FAIL CLOSED** |
| **Test Suite Coverage for Non-$E_2$ Rows**| 13 passed | **`NO`** (Passing tests only check emitted JSONs) | **INSUFFICIENT** |
| **Step Verdict** | PASS | **`STOPPED`** | **HARD STOP** |

---

## 2. Audit 1 — Normative E3 Independence from E2

We reviewed the normative definition of Rule $E_3$ in [`successor_family_definition_r5.json`](file:///home/shady/Vixana-V6-science/backend/outputs/successor_preparation/successor_pre2/successor_family_definition_r5.json) lines 17–20:
```json
"E3_CANONICAL_TABLE_IDENTITY": {
  "description": "Canonical schema digest is equal AND canonical row-multiset digest is equal.",
  "tolerance": "Zero tolerance. Catches row reordering, pure formatting changes, and exact duplicate tables."
}
```

### Forensic Analysis:
1. **Mathematical Structure:**
   $$\text{Rule } E_3(A, B) \iff \text{CanonicalSchemaDigest}(A) = \text{CanonicalSchemaDigest}(B) \land \text{RowMultiset}(A) = \text{RowMultiset}(B)$$
2. **Byte Divergence Under Table Identity:**  
   Two physical files $A$ and $B$ can have completely different raw SHA-256 byte hashes ($\text{SHA256}(A) \ne \text{SHA256}(B)$) while representing identical canonical tables:
   - **Row Permutation:** OpenML datasets uploaded in different orders (e.g., sorted vs. unsorted) have different raw bytes but identical row multisets.
   - **Header & Whitespace Variance:** Differences in `@RELATION` names, comments (`%`), trailing whitespace, line endings (`\r\n` vs `\n`), or quote styles (`'class'` vs `"class"` vs `class`).
   - **Format Transcoding:** An ARFF file and an unquoted CSV file containing the exact same numerical/categorical observations.
3. **Verdict:**
   ```text
   E3_REQUIRES_E2: NO
   DISTINCT_RAW_BYTES_CAN_SATISFY_E3: YES
   ```
   Restricting $E_3$ exclusively to $E_2$-linked pairs is scientifically incomplete.

---

## 3. Audit 2 — Normative E4 Independence from E2

We reviewed Rule $E_4$ in [`successor_family_definition_r5.json`](file:///home/shady/Vixana-V6-science/backend/outputs/successor_preparation/successor_pre2/successor_family_definition_r5.json) lines 21–24:
```json
"E4_EXACT_CANONICAL_SUBSET": {
  "description": "Canonical schema digest is equal AND one complete canonical row multiset is a multiset subset of the other.",
  "tolerance": "Zero tolerance. Exact subset relation without arbitrary percentage cutoffs."
}
```

### Forensic Analysis:
1. **Mathematical Structure:**
   $$\text{Rule } E_4(A, B) \iff \text{CanonicalSchemaDigest}(A) = \text{CanonicalSchemaDigest}(B) \land \text{RowMultiset}(A) \subseteq \text{RowMultiset}(B)$$
2. **Proper Subset Impossibility under $E_2$:**  
   If $A$ is a proper subset of $B$ ($A \subset B$), then $|A| < |B|$. Under any deterministic serialization, $A$ and $B$ must have different payload sizes and different raw hashes. Thus:
   $$A \subset B \implies \text{SHA256}(A) \ne \text{SHA256}(B)$$
   Evaluating $E_4$ only on $E_2$ pairs inherently eliminates 100% of proper subset relations, testing only the trivial equality case $A = B$.
3. **Verdict:**
   ```text
   E4_REQUIRES_E2: NO
   DISTINCT_RAW_BYTES_CAN_SATISFY_E4: YES
   ```
   R2 completely omitted non-equality $E_4$ evaluation across distinct raw files.

---

## 4. Audit 3 — Row-Conflict Independence from E2

We reviewed the normative definition of Cross-Family Exact-Row Conflict in [`successor_overlap_conflict_policy_r5.json`](file:///home/shady/Vixana-V6-science/backend/outputs/successor_preparation/successor_pre2/successor_overlap_conflict_policy_r5.json) lines 7–13:
```json
"conflict_definition": {
  "evaluation_scope": "Pairs of distinct hard family components having the exact same canonical schema digest.",
  "exact_row_overlap_condition": "|ROW_UNIQUE_SET(Family_A) intersection ROW_UNIQUE_SET(Family_B)| > 0",
  "threshold": "Zero tolerance: Any single exact shared full canonical row creates an OVERLAP_CONFLICT edge between the two hard families."
}
```

### Forensic Analysis:
1. **Scope:** Row conflict is defined specifically across **distinct hard families**.
2. **Overlap Condition:** Requires that two distinct families share at least one exact canonical row. If two datasets from different families share a row, they are almost never byte-identical ($E_2$), because they represent distinct data releases, subsets, or train/test splits.
3. **Verdict:**
   ```text
   ROW_CONFLICT_REQUIRES_E2: NO
   DISTINCT_RAW_BYTES_CAN_HAVE_ROW_CONFLICT: YES
   ```
   Reporting zero row-conflict edges without testing distinct-byte same-schema pairs was an unproven assumption of disjointness.

---

## 5. Audit 4 — Exact Same-Schema Partition

Within the final 4,773-DID conservative universe:
- **Total Universe DIDs:** 4,773
- **DIDs with Verified Canonical Schema:** 4,768
- **DIDs Lacking Canonical Schema:** 5 (`0, 40521, 40721, 40722, 40748`)
- **Total Unique Schema Groups:** Strictly **`1,920 groups`**
- **Multi-DID Schema Groups:** Strictly **`422 groups`**
- **Singleton Schema Groups:** Strictly **`1,498 groups`**
- **Maximum Schema Group Size:** Strictly **`1,088 DIDs`**
- **Total Same-Schema Pairs:** Strictly **`615,417 pairs`**
- **Canonical Digest of Schema-Group Partition:**
  $$\mathtt{886e3763a54598a60194fceb08b1509ae0ae44985268c32a804e48069c42e5dc}$$

### Top 5 Multi-DID Schema Groups:
1. **`2b09c6db69913a71...`** (1,088 DIDs, e.g. `QSAR-TID-12276`, `QSAR-TID-12475`): 1,025 attributes, 591,316 internal pairs.
2. **`bb8df3740c73d05b...`** (116 DIDs, e.g. `FOREX_nzdusd-minute-High`, `FOREX_usdcad-day-Close`): 5 attributes, 6,670 internal pairs.
3. **`c24495a784477ba5...`** (88 DIDs, e.g. `timing-attack-dataset-1-micro-seconds-delay-*`): 3,828 internal pairs.
4. **`a16fee2019886acf...`** (77 DIDs, e.g. `FOREX_usdjpy-minute-Close`, `FOREX_usddkk-day-High`): 2,926 internal pairs.
5. **`ddfb980f3932df8d...`** (69 DIDs, e.g. `Meta_Album_*`): 2,346 internal pairs.

---

## 6. Audit 5 — Identify Untested Same-Schema Pairs

Across the 615,417 same-schema candidate pairs in the conservative universe:

```text
SAME_SCHEMA_PAIRS_TOTAL:                      615,417
SAME_SCHEMA_PAIRS_E2_EQUAL:                     2,087
SAME_SCHEMA_PAIRS_E2_DISTINCT:                613,330
SAME_SCHEMA_PAIRS_WITH_E3_EVIDENCE:             2,087  (via E2 byte equality)
SAME_SCHEMA_PAIRS_WITH_E4_EVIDENCE:             2,087  (via E2/E3 equality)
SAME_SCHEMA_PAIRS_WITH_ROW_CONFLICT_EVIDENCE:       0  (across distinct families)
```

### Unresolved Pair Summary:
- **`UNRESOLVED_E3_PAIR_COUNT`:** Strictly **`613,330 pairs`**
- **`UNRESOLVED_E4_PAIR_COUNT`:** Strictly **`613,330 pairs`**
- **`UNRESOLVED_ROW_CONFLICT_PAIR_COUNT`:** Strictly **`609,417 candidate family pairs`**
- **Affected Population:** All 422 multi-DID schema groups containing 4,768 DIDs.

---

## 7. Audit 6 — Row Materialization Requirement & Streaming Feasibility

### Physical Evidence Status:
- `CANONICAL_ROW_MULTISET_AVAILABLE_COUNT`: **`0`**
- `CANONICAL_ROW_MULTISET_MISSING_COUNT`: **`4,768`**
- `MISSING_CANONICAL_ROW_MULTISET_DIDS`: All 4,768 verified-schema datasets in $U$.

### Streaming Materialization Protocol Feasibility:
Because storing full raw payloads for 4,768 datasets would require hundreds of gigabytes of disk space, the following deterministic streaming pipeline is fully feasible:
1. **Streaming Download:** Stream raw ARFF/CSV payloads chunk-by-chunk via HTTP.
2. **Deterministic Parse & Normalization:** Parse data section using frozen canonical schema; normalize numbers (no float rounding, `-0.0` to `0`, canonical decimal string) and strings.
3. **Row Fingerprinting:** Compute 64-bit or 256-bit hash for each canonical row.
4. **Counted Hash Multiset:** Maintain a deterministic frequency index (`Dict[row_hash, count]`) or multiset Merkle digest.
5. **Transient Payload Purge:** Discard raw bytes immediately upon row index commitment.
6. **Zero Performance Inspection:** Pipeline operates 100% blind to task targets, labels, or model predictions.

---

## 8. Audit 7 & 8 — Exact E3 and E4 Recomputation Status

- In `FINAL-GRAPH-CLOSURE-R2`, the reported $E_3$ and $E_4$ edge counts (`2,087`) represented solely the trivial intersection:
  $$E_3 \cap E_2 \quad \text{and} \quad E_4 \cap E_2$$
- Because 613,330 same-schema pairs have distinct raw bytes and unmaterialized rows:
  * `E3_EDGES_NOT_ALREADY_IN_E2`: **`UNKNOWN`** (could be $> 0$).
  * `E4_RELATIONS_NOT_ALREADY_E3`: **`UNKNOWN`** (could be $> 0$).
  * `E4_RELATIONS_NOT_ALREADY_E2`: **`UNKNOWN`** (could be $> 0$).
- If any distinct-byte pair satisfies $E_3$ or $E_4$, those datasets must merge into the same hard family, altering the 3,208-family partition.

---

## 9. Audit 9 — Cross-Family Row-Conflict Recomputation Status

- `ROW_CONFLICT_CANDIDATE_FAMILY_PAIR_COUNT`: **`609,417 family pairs`**
- `ROW_CONFLICT_PAIR_COMPARISON_COUNT`: **`0 comparisons executed`**
- `ROW_CONFLICT_EDGE_COUNT_RECOMPUTED`: **`UNRESOLVED`**
- `ROW_CONFLICT_QUARANTINED_HARD_FAMILY_COUNT_RECOMPUTED`: **`UNRESOLVED`**

The report's statement that `ROW_CONFLICT_EDGE_COUNT = 0` was derived solely from the absence of positive evidence, which violates the scientific standard of proof.

---

## 10. Audit 10 — Unknown-Schema Policy Separation

We confirmed that the accepted `AMBIGUOUS_SCHEMA_FAMILY_QUARANTINE` policy applies strictly to datasets with unknown schemas (`40721, 40722`).
- The ambiguity quarantine does **NOT** apply to, nor does it excuse, known-schema datasets from row multiset comparisons.
- `UNKNOWN_SCHEMA_POLICY_USED_TO_SKIP_KNOWN_SCHEMA_ROW_CHECKS`: **`NO`**.

---

## 11. Audit 11 & 12 — Family Partition & Exposure Status

- `VERIFIED_HARD_FAMILY_COUNT = 3,208`
- `EXPOSED_HARD_FAMILY_COUNT = 77`
- `QUARANTINED_TASK_COUNT = 12`

These metrics remain **`PROVISIONAL`**. If streaming row materialization discovers new $E_3$ or $E_4$ edges between distinct-byte datasets, families will merge, decreasing family count and potentially propagating exposure to previously clean families.

---

## 12. Audit 13 — Conservative Universe Boundary Invariance

We confirmed that the 4,773-DID conservative universe remains completely solid and invariant:
- `FINAL_CONSERVATIVE_UNIVERSE_DID_COUNT`: Strictly **`4,773 DIDs`**
- `FINAL_CONSERVATIVE_UNIVERSE_MEMBERSHIP_SHA256`:  
  $$\mathtt{df977cab39687c1ec77ed94f5c8b9d392fdaad2a884586e79854e04489bc239e}$$
- **Boundary Losslessness:** **`YES`**. Because the 4,773 universe already includes all same-schema datasets across the catalog for every seed and closure dataset, no unknown internal $E_3, E_4,$ or row-conflict edge can ever reach *outside* the 4,773 boundary. The universe boundary is 100% sealed against false-negative bridges.

---

## 13. Audit 14 — Claim Correction Matrix

```text
E1_GLOBAL_RELATIONS_COMPLETE:                          YES
E2_VERIFIED_RELATIONS_COMPLETE_UNDER_ACCEPTED_PROTOCOL: YES
E3_VERIFIED_EDGE_GRAPH_COMPLETE:                       NO   (613,330 distinct-byte pairs unmaterialized)
E4_VERIFIED_EDGE_GRAPH_COMPLETE:                       NO   (613,330 distinct-byte pairs unmaterialized)
ROW_CONFLICT_VERIFIED_GRAPH_COMPLETE:                  NO   (609,417 candidate family pairs unmaterialized)
INTERNAL_VERIFIED_FAMILY_PARTITION_COMPLETE:           NO   (Subject to potential E3/E4 merges)
CONSERVATIVE_UNIVERSE_BOUNDARY_LOSSLESS:               YES  (4,773-DID boundary is fully closed)
UNKNOWN_SCHEMA_RELATIONS_LOSSLESSLY_CONTAINED:          YES  (PredictIt cluster safely quarantined)
PROSPECTIVE_SELECTION_INDEPENDENCE_SAFE:               NO   (Cannot guarantee statistical independence without row checks)
```

---

## 14. Audit 15 — Artifact and Test Review

We reviewed the 13 automated tests in [`tests/v6/test_gate6_successor_pre2_r6_final_graph_closure.py`](file:///home/shady/Vixana-V6-science/tests/v6/test_gate6_successor_pre2_r6_final_graph_closure.py):
- The test suite verified that the emitted JSON artifacts match their recorded fields and digests.
- However, the tests did **not** exercise or verify:
  * `TEST_NON_E2_E3_COVERAGE`: **`NO`**
  * `TEST_NON_E2_E4_COVERAGE`: **`NO`**
  * `TEST_CROSS_FAMILY_ROW_CONFLICT_COVERAGE`: **`NO`**
- Passing unit tests on artifact formatting do not constitute empirical evidence of physical relation completeness.

---

## 15. Side Effect Firewall

The strict scientific execution firewall remained 100% intact:
```text
TASK_PERFORMANCE_EVALUATED = NO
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

## 16. Gate Verdict & Step Classification

```text
STEP_STATUS:
STOPPED

FINAL_CLASSIFICATION:
R6_FINAL_GRAPH_CLOSURE_R2_HR1_FAILED

UNRESOLVED_E3_PAIR_COUNT:
613330

UNRESOLVED_E4_PAIR_COUNT:
613330

UNRESOLVED_ROW_CONFLICT_PAIR_COUNT:
609417

AFFECTED_SCHEMA_GROUPS_COUNT:
422

AFFECTED_DIDS_COUNT:
4768

CONSERVATIVE_UNIVERSE_COUNT:
4773

CONSERVATIVE_UNIVERSE_MEMBERSHIP_SHA256:
df977cab39687c1ec77ed94f5c8b9d392fdaad2a884586e79854e04489bc239e

CONSERVATIVE_UNIVERSE_BOUNDARY_LOSSLESS:
YES

INTERNAL_VERIFIED_FAMILY_PARTITION_COMPLETE:
NO

PROSPECTIVE_SELECTION_INDEPENDENCE_SAFE:
NO

R6_PREREGISTRATION_ALLOWED:
NO

R6_CREATED:
NO

PRE3_ALLOWED:
NO

NEXT_STEP:
G6-SUCCESSOR-PRE2-R6-PHYSICAL-ROW-RELATIONS1

STOP_MARKER:
STOPPED_PHYSICAL_ROW_RELATIONS_UNRESOLVED
```
