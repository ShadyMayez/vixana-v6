# G6-SUCCESSOR-PRE2-R2-HR1: Final Byte-Level R2 Pre-Timestamp Audit

**Step Identifier**: `G6-SUCCESSOR-PRE2-R2-HR1`  
**Step Title**: Final Byte-Level R2 Pre-Timestamp Audit — Task-Frame Cutoff Closure, Exposure-to-Candidate Row-Conflict Propagation, Canonical Fingerprint Executability, E2 Identity Semantics, and H_PREREG_R2 Integrity  
**Audit Mode**: `STRICTLY READ-ONLY FORENSIC REVIEW`  
**Candidate Hash Evaluated**: `H_PREREG_R2 = 444723b73ad3a8966f7a672eaef0aea9f779e660339847f357317464f4f074fc`  
**Subordinate Manifest Merkle Root**: `6e7896b2c6dc16886ec8f9e654384e66ca27465fb471f5b4a7f90f2855cc31cd`  
**Execution Timestamp**: `2026-09-28T14:15:00Z`  
**Status**: `STEP_STATUS: PASS`  
**Disposition**: `REJECTED_PRE_TIMESTAMP_DRAFT`  
**Final Classification**: `FINAL_CLASSIFICATION: PRE2_R2_PRETIMESTAMP_PROTOCOL_DEVIATION`  
**Timestamp Authorization**: `H_PREREG_R2_VALID_FOR_TIMESTAMP: NO`  
**Successor Required**: `PRE2_R3_REQUIRED: YES`  
**Stop Marker**: `STOP_MARKER: READY_FOR_HUMAN_REVIEW`  

---

## 1. Executive Summary

This forensic audit was conducted under strict read-only constraints prior to any external timestamping of candidate pre-registration hash `H_PREREG_R2` (`444723b73ad3a8966f7a672eaef0aea9f779e660339847f357317464f4f074fc`).

The review confirms that PRE2-R2 achieved decisive improvements over prior drafts:
1. **Primary Scientific Estimand Intact**: Preserves native Binary Log Loss, the mathematically authoritative `SYMMETRIC_RELATIVE_EFFECT/v1` formula ($2(i-c)/(i+c)$), effect-scale digest `a7ca4fdf...`, TaskEffectBuilder identity `07221005...`, $N=101$ target power plan, hard stop on $N < 101$, paired t-test primary inference, exact token boundary ($\le 6144$), and S24C-R3 mechanism projection parity (`e8193591...`).
2. **Exact Decimal Semantics**: Strictly avoids IEEE-754 float64 rounding, maintaining exact distinction across all precision vectors ($2^{53}$ vs $2^{53}+1$, subnormals, huge exponents).
3. **Cryptographic Merkle Tree Reproducible**: Recomputed subordinate manifest root (`6e7896b2...`) and commit hash (`444723b7...`) match bit-for-bit from disk across all 18 substantive specification files.

However, two substantive defects and one critical conformance gap were identified in the bound R2 JSON specifications:
1. **Defect 1 — Task-Frame Cutoff Unenforced at Task Level (`OPENML_TASK_TIMESTAMP_UNAVAILABLE_REQUIRES_PROTOCOL_DECISION`)**:
   Empirical investigation of OpenML REST API v1 (`/task/{id}` and `/task/list`) reveals that OpenML task entities **have no creation, upload, or publication timestamp**. While R2 freezes the dataset universe $U$ at `upload_date <= 2026-09-28T00:00:00Z`, Step 12 of `successor_selection_algorithm_r2.json` dynamically evaluates tasks on eligible datasets without a task timestamp or task ID ceiling. As a result, a supervised-classification task created *after* the cutoff on an existing dataset could legally enter the confirmatory roster, leaving the sampling frame open after pre-registration.
2. **Defect 2 — Exposure-to-Candidate Row-Conflict Severance (`EXPOSURE_ROW_CONFLICT_PROPAGATION_DEFECT`)**:
   In `successor_selection_algorithm_r2.json`, Step 6 blacklists components containing development-exposed datasets. Step 7 then states: *"Construct cross-family exact-row conflict graph across surviving components sharing canonical schema digests."* Because Step 7 filters out exposed components *before* conflict graph construction, conflict edges between exposed families and clean candidates are never formed. A clean candidate sharing exact canonical rows with development data will have degree 0 in the conflict graph, surviving unquarantined into the confirmatory roster.
3. **Defect 3 — Conformance Fixture Omission (`CRITICAL_CONFORMANCE_COVERAGE_GAP`)**:
   `successor_development_conformance_r2.json` contains 14 passing fixtures, but **lacks a fixture testing cross-family row overlap between a development-exposed family and a clean candidate family**.

Consequently, **`H_PREREG_R2` MUST NOT BE EXTERNALLY TIMESTAMPED**. A targeted revision (`PRE2-R3`) is required to fix the task frame ceiling, include exposed families as vertices in the conflict graph, and add the missing conformance fixture before any external timestamping occurs.

---

## 2. Issue 1: Task-Frame Cutoff Closure Audit

### 2.1 Contract Readback
The following substantive specifications were audited:
- [`successor_graph_universe_r2.json`](file:///home/shady/Vixana%20V6/backend/outputs/successor_preparation/successor_pre2/successor_graph_universe_r2.json)
- [`successor_selection_algorithm_r2.json`](file:///home/shady/Vixana%20V6/backend/outputs/successor_preparation/successor_pre2/successor_selection_algorithm_r2.json)
- [`successor_scientific_decisions_r2.json`](file:///home/shady/Vixana%20V6/backend/outputs/successor_preparation/successor_pre2/successor_scientific_decisions_r2.json)
- [`successor_primary_estimand_r2.json`](file:///home/shady/Vixana%20V6/backend/outputs/successor_preparation/successor_pre2/successor_primary_estimand_r2.json)
- [`successor_preregistration_commit_r2.json`](file:///home/shady/Vixana%20V6/backend/outputs/successor_preparation/successor_pre2/successor_preregistration_commit_r2.json)

In `successor_graph_universe_r2.json`, universe $U$ is defined as:
> *"U = all OpenML datasets with status active and upload_date <= FRAME_CUTOFF_UTC (2026-09-28T00:00:00Z) PLUS all datasets present in the development exposure inventory..."*

### 2.2 OpenML Task API Empirical Audit
Live queries against OpenML REST API v1 (`https://www.openml.org/api/v1/json/task/1` and `/task/list/limit/5`) confirm the exact field catalog for task entities:
- `task_id` (integer)
- `task_type_id` / `task_type` (e.g. `1` / `Supervised Classification`)
- `did` (source dataset ID)
- `name` (dataset name)
- `status` (`active`, `in_preparation`, `deactivated`)
- `format` (`ARFF`)
- `input` (estimation procedure, target feature, evaluation measures)
- `quality` (dataset qualities)
- `tag` (community tags)

**Critical Empirical Finding**: The OpenML task entity has **NO `creation_date`, `upload_date`, `timestamp`, or temporal publication field**.

### 2.3 Selection Algorithm Audit
In `successor_selection_algorithm_r2.json`, Step 12 states:
> *"12. In family-rank order, evaluate tasks belonging to family datasets: filter 14 frozen metadata eligibility rules -> evaluate exact MODEL_ADMISSIBLE (tokens <= 6144) -> check resource feasibility."*

Step 12 contains no predicate restricting `task_id` or task creation time.

### 2.4 Forensic Answer to Core Question
> **Can a task created AFTER `2026-09-28T00:00:00Z` ever enter the confirmatory roster if its underlying dataset existed before the cutoff?**
> **Answer in R2**: **YES**. Under R2 as currently bound, an experimenter could create a new task tomorrow on an active dataset from 2020, and Step 12 would evaluate it without filtering, violating prospective pre-registration closure.

**Classification**: `OPENML_TASK_TIMESTAMP_UNAVAILABLE_REQUIRES_PROTOCOL_DECISION` and `TASK_FRAME_CUTOFF_NOT_BOUND`.

**Recommended Resolution for PRE2-R3**:
Because OpenML lacks task timestamps, R3 must bind either:
1. `MAX_TASK_ID_CUTOFF`: A frozen integer ceiling representing the highest active task ID in OpenML as of `2026-09-28T00:00:00Z` (all tasks with `task_id > MAX_TASK_ID` strictly ineligible); OR
2. `FROZEN_TASK_CATALOG_DIGEST`: A cryptographic SHA-256 digest of the complete enumerated list of eligible task IDs existing at the cutoff.

---

## 3. Issue 2: Exposure-to-Candidate Row-Conflict Propagation

### 3.1 Policy vs Selection Algorithm Conflict
In [`successor_overlap_conflict_policy_r2.json`](file:///home/shady/Vixana%20V6/backend/outputs/successor_preparation/successor_pre2/successor_overlap_conflict_policy_r2.json), the graph construction rule states:
> *"Construct an undirected graph where vertices are finalized Hard Family Components, and edges are OVERLAP_CONFLICT relationships."*

This policy implies that **all** hard families (both clean and development-exposed) are vertices in the conflict graph.

However, in [`successor_selection_algorithm_r2.json`](file:///home/shady/Vixana%20V6/backend/outputs/successor_preparation/successor_pre2/successor_selection_algorithm_r2.json), the executable steps specify:
> *"6. Blacklist any component containing an exposed dataset from the exposure ledger (DEVELOPMENT_LINEAGE_EXPOSED).*  
> *7. Construct cross-family exact-row conflict graph across surviving components sharing canonical schema digests.*  
> *8. Compute global connected components of conflict graph; quarantine all families in components of size >= 2 (ROW_OVERLAP_AMBIGUOUS)."*

### 3.2 Proof of Data Leakage (Phase 5 Synthetic Test)
Consider two hard families under R2:
- **Family A**: Classified as `DEVELOPMENT_LINEAGE_EXPOSED` (contains dataset 15).
- **Family B**: Clean candidate family (contains dataset 9999).
- **Hard Lineage**: No E1–E6 edge exists between A and B.
- **Schema Match**: Exactly identical canonical schema digest.
- **Row Overlap**: Family A and Family B share exactly 1 canonical row ($|ROW\_UNIQUE\_SET(A) \cap ROW\_UNIQUE\_SET(B)| = 1$).

**Execution under R2 Step 7**:
1. In Step 6, Family A is blacklisted (`DEVELOPMENT_LINEAGE_EXPOSED`).
2. The surviving component set passed to Step 7 is $\{B\}$. Family A is **excluded**.
3. In Step 7, the conflict graph is constructed *only across surviving components* ($\{B\}$).
4. No conflict edge $(A, B)$ is created because A is not present.
5. In Step 8, Family B has degree 0 in the conflict graph (component size 1).
6. Family B is **NOT quarantined**. It survives to Step 9–14 and is selected into the confirmatory roster!

**Conclusion**: Step 7 permits development data to leak directly into the confirmatory roster via shared rows.

### 3.3 Phase 6 Transitive Severance Test
In a transitive bridge $A \text{ (exposed)} \xrightarrow{r_1} B \text{ (clean)} \xrightarrow{r_2} C \text{ (clean)}$:
Because A is dropped in Step 6, the conflict path $A \leftrightarrow B$ is severed. While $B$ and $C$ happen to quarantine each other if $r_2$ exists, if $B$ does not share a row with another surviving candidate, $B$ escapes entirely.

**Classification**: `EXPOSURE_ROW_CONFLICT_PROPAGATION_DEFECT`.

**Recommended Resolution for PRE2-R3**:
The vertex set of the cross-family conflict graph must explicitly include **all finalized hard family components** (both clean and development-exposed). The rule must state:
> *"Construct cross-family exact-row conflict graph across ALL finalized hard family components. Compute connected components. If any clean family belongs to a conflict component containing an exposed family OR containing $\ge 2$ families, that clean family is permanently quarantined as ROW_OVERLAP_AMBIGUOUS."*

---

## 4. Issue 3: E2 Raw Identity Semantics Review

In [`successor_family_definition_r2.json`](file:///home/shady/Vixana%20V6/backend/outputs/successor_preparation/successor_pre2/successor_family_definition_r2.json), rule E2 states:
> *"Verified source file bytes have identical SHA-256 digest, or OpenML MD5 checksums are equal AND verified independently upon download."*

### Analysis:
- MD5 is cryptographically weak and prone to collisions.
- Under Step 3 of the selection algorithm, all datasets in universe $U$ must be downloaded and materialized to compute canonical schemas and row hashes.
- Therefore, `SHA256(downloaded_raw_bytes)` is always available at zero extra network cost.
- Relying on OpenML MD5 equality alone as an alternative equality predicate creates an unnecessary collision hazard.

**Classification**: `E2_MD5_COLLISION_POTENTIAL_NOTED`. R3 should require pure SHA-256 byte equality for E2.

---

## 5. Issue 4: Exact Decimal Canonicalization Verification

R2 specifies exact normalized decimal semantics without float conversion. The 9 required test vectors were evaluated against Python `float64` and arbitrary-precision `Decimal`:

| Input Literal | float64 Parsed | Decimal Canonical Normalized | Mathematical Distinction Preserved? |
|---|---|---|---|
| `0` | `0.0` | `0` | Normalized to 0 |
| `-0` | `-0.0` | `0` | Normalized to 0 |
| `1e0` | `1.0` | `1` | Normalized to 1 |
| `0.10000000000000001` | `0.1` (Precision loss) | `0.10000000000000001` | **DISTINCT** in Decimal |
| `0.10000000000000002` | `0.10000000000000002` | `0.10000000000000002` | **DISTINCT** in Decimal |
| `9007199254740992` ($2^{53}$) | `9007199254740992.0` | `9007199254740992` | **DISTINCT** in Decimal |
| `9007199254740993` ($2^{53}+1$) | `9007199254740992.0` (**COLLISION**) | `9007199254740993` | **DISTINCT** in Decimal |
| `1e-400` | `0.0` (**UNDERFLOW**) | `1E-400` | **NON-ZERO** in Decimal |
| `1e400` | `inf` (**OVERFLOW**) | `1E+400` | **FINITE** in Decimal |

**Audit Finding**: Float64 fails with collisions at $2^{53}$, underflow at $10^{-400}$, and overflow at $10^{400}$. Arbitrary-precision Decimal preserves all mathematical distinctions. R2's specification strictly mandates arbitrary-precision decimal normalization and prohibits float conversion.

**Classification**: `CANONICAL_NUMERIC_EXACT: YES`.

---

## 6. Issue 5: Schema Identity Matching Review

In [`successor_canonical_row_identity_r2.json`](file:///home/shady/Vixana%20V6/backend/outputs/successor_preparation/successor_pre2/successor_canonical_row_identity_r2.json):
- **Column Name**: Normalized via Unicode NFC, case-preserved, length-prefixed UTF-8.
- **Column Type**: Explicit data type string (`numeric`, `nominal`, `string`, `date`) length-prefixed.
- **Multiplicity**: Duplicate column names sorted by NFC bytes, ties broken deterministically by source occurrence index.
- **Deterministic Sort Order**: Lexicographical order by UTF-8 bytes of NFC column name and occurrence index.
- **Preimage Collision Safety**: Row hashes concatenate length-prefixed column names, types, cell tags, and cell values, preventing cross-schema collisions.

**Classification**: `SCHEMA_IDENTITY_SPECIFICATION_SOUND`.

---

## 7. Issue 6: Fingerprint Requirement Audit

Across R2 artifacts:
- [`successor_graph_universe_r2.json`](file:///home/shady/Vixana%20V6/backend/outputs/successor_preparation/successor_pre2/successor_graph_universe_r2.json): `target_coverage = 100.0%`, `unfingerprinted_allowance = 0.0%`.
- [`successor_selection_algorithm_r2.json`](file:///home/shady/Vixana%20V6/backend/outputs/successor_preparation/successor_pre2/successor_selection_algorithm_r2.json): Step 3: *"Require 100% fingerprint coverage (HARD STOP with FAMILY_GRAPH_INCOMPLETE if any fails)."*
- [`successor_preregistration_commit_r2.json`](file:///home/shady/Vixana%20V6/backend/outputs/successor_preparation/successor_pre2/successor_preregistration_commit_r2.json): `fingerprint_coverage_target = 100.0%`.

**Audit Finding**: R2 states `FINGERPRINT_COVERAGE_REQUIRED = 100_PERCENT` as a future execution precondition and gate, not a false claim of current completion before universe enumeration.

**Classification**: `FINGERPRINT_REQUIREMENT_CORRECTLY_STATED_AS_FUTURE_GATE`.

---

## 8. Issue 7: OpenML Semantics Readback Review

In [`successor_openml_semantics_readback_r2.json`](file:///home/shady/Vixana%20V6/backend/outputs/successor_preparation/successor_pre2/successor_openml_semantics_readback_r2.json):
- Accurately cites OpenML API v1 documentation and Bischl et al. (2021).
- Correctly distinguishes immutable unique dataset IDs (`openml_dataset_id`) from incremental version numbers assigned to uploads sharing an identical dataset `name`.
- E1 strictly restricts name equality to exact Unicode NFC comparison, explicitly prohibiting fuzzy matching and case-folding.

**Classification**: `OPENML_SEMANTICS_VERIFIED`.

---

## 9. Issue 8: Conformance Fixture Coverage Audit

[`successor_development_conformance_r2.json`](file:///home/shady/Vixana%20V6/backend/outputs/successor_preparation/successor_pre2/successor_development_conformance_r2.json) defines and passes 14 fixtures:
1. `FIX_01_OPENML_VERSION_LINEAGE`: Exact OpenML version lineage (E1) — PASS
2. `FIX_02_RAW_FILE_DUPLICATE`: Exact raw-file duplicate (E2) — PASS
3. `FIX_03_ROW_REORDERED_IDENTICAL_TABLE`: Row-reordered identical table (E3) — PASS
4. `FIX_04_EXACT_SUBSET`: Exact multiset subset (E4) — PASS
5. `FIX_05_SAME_GEOMETRY_DIFFERENT_DATA`: Same geometry, different data (AUDIT_ONLY) — PASS
6. `FIX_06_SIMILAR_SCHEMA_JACCARD`: Similar schemas (AUDIT_ONLY) — PASS
7. `FIX_07_SINGLE_EXACT_SHARED_ROW`: Single shared row between clean families — PASS
8. `FIX_08_ROW_OVERLAP_BRIDGE_TRANSITIVITY`: Transitive bridge between clean families — PASS
9. `FIX_09_ROW_ID_EXCLUSION`: Row-ID attribute exclusion — PASS
10. `FIX_10_NUMERIC_LEXICAL_NORMALIZATION`: Numeric lexical equivalence — PASS
11. `FIX_11_NUMERIC_NEAR_VALUES_DISTINCT`: Near-values separation — PASS
12. `FIX_12_COLUMN_REORDERING`: Column reordering invariance — PASS
13. `FIX_13_ALTERNATIVE_TARGETS_OVER_SAME_SOURCE`: Alternative targets over same source — PASS
14. `FIX_14_EXPOSED_FAMILY_PROPAGATION`: Hard-lineage component exposure propagation — PASS

**Critical Conformance Gap**:
`FIX_14` only tests exposure propagation within a single connected component of the hard lineage graph ($E1 \dots E6$). `FIX_07` and `FIX_08` only test row conflict between clean candidates.
**No fixture tests cross-family exact-row overlap between a development-exposed family and an otherwise clean candidate family.**

**Classification**: `CRITICAL_CONFORMANCE_COVERAGE_GAP`.

---

## 10. Issue 9: Cryptographic Preimage DAG Readback

The full cryptographic DAG was independently recomputed from disk:

### 10.1 Substantive Specification Artifacts (18 Files)
All 18 substantive files listed in [`successor_prereg_subordinate_manifest_r2.json`](file:///home/shady/Vixana%20V6/backend/outputs/successor_preparation/successor_pre2/successor_prereg_subordinate_manifest_r2.json) were verified:

| File Name | Raw SHA-256 | Canonical RFC8785 SHA-256 |
|---|---|---|
| `successor_primary_estimand_r2.json` | `cfba1c3f...` | `e9714aa44ee86fc7f70b7405e3a89e900508544ddfae40915f01340a6b579ae7` |
| `successor_power_plan_r2.json` | `295a3ee2...` | `335ef8d08cb524f2b960c9103c8008851ccbfb24f4e7ee87747e909a32cfa030` |
| `successor_graph_universe_r2.json` | `e463a5aa...` | `c2a5592ec69335efba7fb651cc04cff4ee6d9c82167d4fbe1b8c2c8f8b809d84` |
| `successor_family_definition_r2.json` | `f312ee29...` | `0a80e1a141b635205562eaec2d5e2d8e4112e52c80c2f6f5fe54ba1d48ba8dfc` |
| `successor_canonical_row_identity_r2.json` | `fa7192ba...` | `6067b5eb786fa0d1eb960f22f5c71d6aa0d5f8a00ec034f828a2a065bb49cfba` |
| `successor_overlap_conflict_policy_r2.json` | `5c425026...` | `3f234bf9951cb59fb8d022b7942859e21115b89ebc7d6df99385078513b69e38` |
| `successor_selection_algorithm_r2.json` | `0e3860bb...` | `51c518fb5f0a7194fbe90b638ae62d7c0bb75373a62d0831622ec96fb350e051` |
| `successor_statistical_protocol_r2.json` | `9b380f2e...` | `38cfb274c3eb7ce8590ca15112fa5ee2ec8198dd9c8fb6a56b69666cf2be3eb0` |
| `successor_information_barrier_r2.json` | `c351f50a...` | `55c1bdf7fdb1db332be3cfd42531e2850937b4fa4cb118a803f2ff11a91e5e01` |
| `successor_operational_canary_protocol_r2.json` | `295a3633...` | `b188c0379c368d4d7ba91811e58eeb2d69e469c4f4fe2ca2fb7b43825700f531` |
| `successor_runtime_enforcement_requirements_r2.json` | `0b4f0012...` | `bb17173db7e0166c3a81f33f67849d4791552a421b822d1a37c35e8082dd6b59` |
| `successor_scientific_decisions_r2.json` | `1e95e865...` | `61158d60c4974f0775a287ce90c4dff484c2a4f4940f900a894676be3d001235` |
| `successor_mechanism_identity_schema_r2.json` | `f5997b8c...` | `753e144a1e95b11a9ff65cf45a16cb021a8c4f1c93a903264fa5ee292040b0bb` |
| `s24c_r3_mechanism_projection_r2_readback.json` | `00ea49ad...` | `bf404ec9ee120d82998a44973348126b8400a424263db1ba2467d01306b3a010` |
| `successor_openml_semantics_readback_r2.json` | `ca7b5650...` | `c9735d4fa552485549079a40590c2fb7dff124d45d35a589574fc5c2c7ae9520` |
| `lineage_overrides_r2.json` | `5c9f53e3...` | `f409587a87ea741ba0db7214e2d31215b4f62024db8e05cb39a1752b0fdfc9f1` |
| `successor_pre2_r2_lineage.json` | `f779185e...` | `26ff0ec3f39a73752e25cfc9b6ae6165e3170a41dd89528f8f2e24ec1ce17112` |
| `successor_development_conformance_r2.json` | `d72074e0...` | `df0ce194cf21d6046e7fba4db687268d0bb1ea0808cf7737ff03612f00a58fa4` |

### 10.2 Subordinate Manifest Root
- Canonical RFC8785 digest of [`successor_prereg_subordinate_manifest_r2.json`](file:///home/shady/Vixana%20V6/backend/outputs/successor_preparation/successor_pre2/successor_prereg_subordinate_manifest_r2.json):
  `6e7896b2c6dc16886ec8f9e654384e66ca27465fb471f5b4a7f90f2855cc31cd`
- **Recomputation Status**: **EXACT MATCH**.

### 10.3 Pre-Registration Commit Hash
- RFC8785 canonical hash of `preregistration_commit_payload_r2`:
  `444723b73ad3a8966f7a672eaef0aea9f779e660339847f357317464f4f074fc`
- Stored value in [`successor_preregistration_commit_r2.json`](file:///home/shady/Vixana%20V6/backend/outputs/successor_preparation/successor_pre2/successor_preregistration_commit_r2.json):
  `444723b73ad3a8966f7a672eaef0aea9f779e660339847f357317464f4f074fc`
- **Recomputation Status**: **EXACT MATCH**.

---

## 11. Issue 10: Scientific Protocol Core Preservation

The audit confirmed that all core scientific parameters established in prior reconciliations remain strictly unchanged:
- **Primary Metric**: Native Binary Log Loss ($-\frac{1}{N}\sum [y\ln p + (1-y)\ln(1-p)]$).
- **Effect Formula**: `SYMMETRIC_RELATIVE_EFFECT/v1`:
  $$\text{if } i=0 \text{ and } c=0 \implies E=0; \quad \text{else } E = 2\frac{i-c}{i+c}$$
- **Effect Scale Canonical Digest**: `a7ca4fdfe5b6d8650853b01930dc6f4aa297d1c48f6e05c31eb605b8e8ddd7d4`
- **TaskEffectBuilder Identity**: `072210057cc76a0a617b9b2d26da3d4e829c4c8084014f6cd93dbb901c521076`
- **Statistical Test**: Paired Student's t-test over unweighted task effects ($\alpha = 0.05$, two-sided).
- **Power Target & Sample Size**: $\delta = 0.05$, planning $\text{SD} = 0.20$, target power $0.80$, requiring exactly $N = 101$ independent families. If $N < 101$: HARD STOP.
- **Context Window Boundary**: $6143 \to \text{ADMISSIBLE}$, $6144 \to \text{ADMISSIBLE}$, $6145 \to \text{FALLBACK}$.
- **Mechanism Parity**: S24C-R3 mechanism projection identity `e81935912001f0916cb2f0e53ad808f8fcba3239eae1118adde382b95b4bd878` preserved.
- **Canary Role**: Pure operational gating; non-inferential.

---

## 12. Side Effect Audit

1. **R2 Artifact State**: Unmodified (verified read-only).
2. **Prior Version Artifacts**: PRE2 v1 and PRE2-R1 files strictly unchanged.
3. **Production Source Code**: 0 files modified (`git status --porcelain` shows 0 tracked modifications; runtime qualified commit `89ecc1b1cd5fdd05c96e375c9694c7daf600286faee1891cb5af5b383c5743ae`).
4. **Final Task Frame Enumeration**: Not executed ($0$).
5. **Final Roster**: None.
6. **Custody Manifests**: $0$.
7. **Successor Experiment ID**: Strictly `UNASSIGNED`.
8. **Learner Fits & Model Sends**: Strictly $0$.
9. **Root Attestation**: Strictly $0$ (`sudo` attestation NOT executed).
10. **External Timestamp**: Strictly NOT executed.

---

## 13. Final Classification and Disposition

Because two substantive defects (unclosed task frame cutoff and exposure-to-candidate row-conflict omission) and one critical conformance gap are present in the bound R2 JSON specifications:

```text
STEP_STATUS:
PASS

FINAL_CLASSIFICATION:
PRE2_R2_PRETIMESTAMP_PROTOCOL_DEVIATION

H_PREREG_R2_VALID_FOR_TIMESTAMP:
NO

PRE2_R2_DISPOSITION:
REJECTED_PRE_TIMESTAMP_DRAFT

PRE2_R3_REQUIRED:
YES

READY_FOR_EXTERNAL_TIMESTAMP:
NO

STOP_MARKER:
READY_FOR_HUMAN_REVIEW
```

---

## 14. Roadmap to PRE2-R3 (Pending Human Authorization)

When authorized, the follow-up step `G6-SUCCESSOR-PRE2-R3` should implement the following targeted corrections:
1. **Task Frame Cutoff Closure**: Bind a frozen `MAX_TASK_ID_CUTOFF` integer ceiling (or cryptographic digest of the complete task snapshot active at `2026-09-28T00:00:00Z`), ensuring tasks created after the cutoff on existing datasets are ineligible.
2. **Conflict Graph Exposure Retention**: Amend Step 7 of the selection algorithm so that the cross-family exact-row conflict graph is constructed across **all finalized hard family components** (including exposed families). Any clean candidate family in a conflict component containing an exposed family is quarantined as `ROW_OVERLAP_AMBIGUOUS`.
3. **Strict E2 SHA-256 Rule**: Update E2 to require `SHA256(downloaded_raw_bytes)` equality without relying on OpenML MD5 checksum equality.
4. **Add Missing Conformance Fixture**: Add `FIX_15_EXPOSED_FAMILY_ROW_CONFLICT_PROPAGATION` to verify that an exposed family sharing a canonical row with a clean candidate family quarantines that clean family.
5. **Re-derive and Commit Pre-Registration**: Recompute subordinate manifest root and mint `H_PREREG_R3`.

---

## 15. Absolute Stop

**DO NOT TIMESTAMP `444723b73ad3a8966f7a672eaef0aea9f779e660339847f357317464f4f074fc`.**  
**DO NOT CREATE PRE2-R3 ARTIFACTS DURING THIS STEP.**  
**HALTED FOR HUMAN REVIEW.**
