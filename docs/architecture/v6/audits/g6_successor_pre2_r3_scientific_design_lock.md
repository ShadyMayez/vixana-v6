# G6-SUCCESSOR-PRE2-R3: Final Versioned Prospective Preregistration Repair

**Step Identifier**: `G6-SUCCESSOR-PRE2-R3`  
**Step Title**: Final Versioned Prospective Preregistration Repair — Frozen Task-Catalog Membership, Exposure-Preserving Conflict Graph, Strict SHA-256 Raw Identity, One-Sided Primary Inference, Expanded Conformance, and H_PREREG_R3  
**Mode**: `VERSIONED PRE-TIMESTAMP PROTOCOL CORRECTION`  
**Locked Hash**: `H_PREREG_R3 = d6f8a91147d7633d141c0ec2f7c8eb59d330e8d13596334d273f16c83c79b0a4`  
**Subordinate Manifest Merkle Root**: `a53df6ccee476246ca85ffdb1e06a58eee82da3f18e7700b03a5f602e57aaf74`  
**Task Catalog Membership Digest**: `d282f97a18f835110b321c0e015ade67d26c49bfa224bf42364acb0485b9a6cd`  
**Task Catalog Raw SHA-256**: `8b2e23aab997aacf2a0a848f43ba7669dcfb83ac29972149632f85e00a83d71b`  
**Execution Timestamp**: `2026-09-28T14:30:00Z`  
**Status**: `STEP_STATUS: PASS`  
**Final Classification**: `FINAL_CLASSIFICATION: SUCCESSOR_PROSPECTIVE_SCIENTIFIC_DESIGN_R3_LOCKED`  
**Preregistration Commitment Disposition**: `ACTIVE_CANDIDATE_FOR_EXTERNAL_TIMESTAMP`  
**Primary Test**: `PAIRED_TASK_MEAN_T_ONE_SIDED_GREATER`  
**Target Sample Size**: `TARGET_N = 101` (Computed Power = `0.802493`)  
**Task Frame**: `FROZEN_TASK_CATALOG_SNAPSHOT_R3` (5,925 tasks)  
**Exposed Families in Conflict Graph**: `YES`  
**E2 Raw Identity**: `SHA256_DOWNLOADED_BYTES_ONLY`  
**Mechanism Identity**: `e81935912001f0916cb2f0e53ad808f8fcba3239eae1118adde382b95b4bd878`  
**H_PREREG_R3 Valid**: `YES`  
**External Timestamp Required**: `YES`  
**External Timestamp Completed**: `NO`  
**Final Roster Selected**: `NO`  
**Successor Experiment ID**: `UNASSIGNED`  
**Production Source Modifications**: `0`  
**Root Attestation Required**: `NO`  
**Next Step Started**: `NO`  
**Stop Marker**: `WAITING_FOR_HUMAN_REVIEW_BEFORE_EXTERNAL_TIMESTAMP`  

---

## 1. Executive Summary

Step `G6-SUCCESSOR-PRE2-R3` successfully resolves all empirical and architectural defects identified during the forensic audit of candidate PRE2-R2, providing a complete, mathematically closed, and cryptographically sealed prospective scientific design for the Vixana V6 confirmatory study.

All previous draft candidates remain strictly preserved in the repository history as rejected drafts:
- **`PRE2 v1`** (`1e984869...`): `REJECTED_PRE_TIMESTAMP_DRAFT` due to `EFFECT_SCALE_PROTOCOL_DEVIATION` (bound max-denominator formula rather than frozen V1).
- **`PRE2-R1`** (`60079b3d...`): `REJECTED_PRE_TIMESTAMP_DRAFT` due to `FAMILY_GRAPH_PROTOCOL_DEVIATION` (runtime-discovered non-transitive E5 overlap check).
- **`PRE2-R2`** (`444723b7...`): `REJECTED_PRE_TIMESTAMP_DRAFT` due to `TASK_FRAME_AND_EXPOSURE_CONFLICT_PROPAGATION_DEFECT` (unclosed task frame and omission of exposed families from conflict graph).

### Key Architectural Repairs in PRE2-R3:
1. **Task-Frame Closure via Frozen Task-Catalog Snapshot**:
   Empirical analysis proved that OpenML REST API v1 task entities have no creation or publication timestamps. Rather than relying on temporal ordering heuristics (`MAX_TASK_ID`), R3 establishes an explicit cryptographic membership snapshot: [`successor_task_catalog_snapshot_r3.json`](file:///home/shady/Vixana%20V6/backend/outputs/successor_preparation/successor_pre2/successor_task_catalog_snapshot_r3.json) capturing all 5,925 Supervised Classification tasks (`type/1/status/all`) live from OpenML, with exact integer membership digest `d282f97a18f83511...` bound in [`successor_task_catalog_membership_r3.json`](file:///home/shady/Vixana%20V6/backend/outputs/successor_preparation/successor_pre2/successor_task_catalog_membership_r3.json). Any task created after snapshot capture is permanently ineligible (`INELIGIBLE_POST_SNAPSHOT_TASK`).
2. **Exposure-Preserving Cross-Family Conflict Graph**:
   Step 7 of the selection algorithm has been repaired: `ALL_FINALIZED_HARD_FAMILY_COMPONENTS` (both candidate-clean components and `DEVELOPMENT_LINEAGE_EXPOSED` components) are strictly retained as vertices in the conflict graph. Any clean candidate family that shares a single canonical row with an exposed family is quarantined as `ROW_OVERLAP_AMBIGUOUS`.
3. **Strict E2 SHA-256 Raw File Identity**:
   Rule E2 now strictly requires `SHA256(downloaded_raw_bytes_A) == SHA256(downloaded_raw_bytes_B)`. OpenML MD5 checksum equality is recorded as metadata only and cannot create a hard edge.
4. **One-Sided Superiority Primary Inference**:
   The primary inferential hypothesis test is locked as `PAIRED_TASK_MEAN_T` with alternative `GREATER`, tail `ONE_SIDED`, $H_0: \mu \le 0$, $H_1: \mu > 0$, $\alpha = 0.05$. Recomputed power for $N=101$ under $\delta=0.05$, $\text{SD}=0.20$ is exactly `0.802493`.
5. **Expanded Conformance Suite (18/18 Passed)**:
   Added `FIX_15` (exposed-to-candidate row conflict), `FIX_16` (transitive exposure row-conflict bridge), `FIX_17` (task catalog snapshot membership), and `FIX_18` (one-sided test direction contract). All 18 fixtures pass.
6. **Cryptographic Integrity & Merkle DAG**:
   All 20 substantive specification files are bound in [`successor_prereg_subordinate_manifest_r3.json`](file:///home/shady/Vixana%20V6/backend/outputs/successor_preparation/successor_pre2/successor_prereg_subordinate_manifest_r3.json) (root: `a53df6ccee47...`), and the final commitment hash `H_PREREG_R3 = d6f8a91147d7633d141c0ec2f7c8eb59d330e8d13596334d273f16c83c79b0a4` is minted in [`successor_preregistration_commit_r3.json`](file:///home/shady/Vixana%20V6/backend/outputs/successor_preparation/successor_pre2/successor_preregistration_commit_r3.json).

---

## 2. Phase 1: Reconcile Primary Test Direction

### Audit of R2 JSON vs HR1 Prose
- In [`successor_statistical_protocol_r2.json`](file:///home/shady/Vixana%20V6/backend/outputs/successor_preparation/successor_pre2/successor_statistical_protocol_r2.json), the bound protocol specified:
  - `null_direction`: `MEAN_TASK_EFFECT_LE_ZERO` ($H_0: \mu \le 0$)
  - `alternative_direction`: `ONE_SIDED_SUPERIORITY` ($H_1: \mu > 0$)
  - `alpha`: `0.05`
- In the HR1 report text, Section 11 wrote: *"Statistical Test: Paired Student's t-test over unweighted task effects (alpha = 0.05, two-sided)."*
- **Classification**: This discrepancy was a `REPORT_RENDERING_DEFECT` in the HR1 report prose, as the underlying R2 JSON already encoded one-sided superiority.

### Authoritative Binding in R3
In [`successor_statistical_protocol_r3.json`](file:///home/shady/Vixana%20V6/backend/outputs/successor_preparation/successor_pre2/successor_statistical_protocol_r3.json) and [`successor_primary_estimand_r3.json`](file:///home/shady/Vixana%20V6/backend/outputs/successor_preparation/successor_pre2/successor_primary_estimand_r3.json), the primary statistical contract is explicitly and unambiguously locked:
- **Test Statistic**: `PAIRED_TASK_MEAN_T`
- **Alternative**: `GREATER`
- **Tail**: `ONE_SIDED`
- **Null Hypothesis**: $H_0: \mu \le 0.0$
- **Alternative Hypothesis**: $H_1: \mu > 0.0$
- **Alpha**: $\alpha = 0.05$
- **Planning Parameters**: Practical threshold $\delta = 0.05$, planning standard deviation $\text{SD}_{\text{plan}} = 0.20$.
- **Effect Size**: Cohen's $d = \delta / \text{SD}_{\text{plan}} = 0.05 / 0.20 = 0.25$.
- **Degrees of Freedom**: $df = N - 1 = 101 - 1 = 100$.
- **Noncentrality Parameter**: $\lambda = d \times \sqrt{N} = 0.25 \times \sqrt{101} = 2.5124689$.
- **Critical t-Value**: $t_{\text{crit}} = t_{0.95, df=100} = 1.6602343$.
- **Achieved Power at N=101**:
  $$\text{Power} = 1 - F_{\text{nct}}(t_{\text{crit}}=1.6602343; df=100, \lambda=2.5124689) = 0.8024927 \approx 0.802493$$
- **Sample Size Floor**: Exactly $N=101$ independent families required. If fewer than 101 families survive, execution halts immediately with `INSUFFICIENT_PROSPECTIVE_POPULATION_FOR_LOCKED_POWER_PLAN`. Running with $N < 101$ is strictly forbidden.

---

## 3. Phases 2–11: Task-Frame Closure via Frozen Task-Catalog Snapshot

### Empirical Rationale
Empirical queries to OpenML REST API v1 (`/task/{id}` and `/task/list`) confirmed that OpenML task objects do not contain a creation date, upload date, or temporal publication timestamp. Consequently, bounding datasets by `upload_date <= 2026-09-28T00:00:00Z` while dynamically retrieving tasks left open the possibility that a newly uploaded task on an old dataset could enter the confirmatory roster. Furthermore, using a `MAX_TASK_ID` cutoff relies on unverified temporal ordering assumptions across distributed platforms.

### The Cryptographic Snapshot Solution
R3 implements an explicit cryptographic task snapshot:
1. **Live Capture**: Executed against OpenML endpoint `https://www.openml.org/api/v1/json/task/list/type/1/status/all`.
2. **Capture Window**: `2026-09-28T14:20:57.273932+00:00` to `2026-09-28T14:21:04.079299+00:00` (HTTP status 200).
3. **Total Tasks Captured**: 5,925 Supervised Classification tasks.
4. **Raw Response Archived**: 7,423,482 bytes written to [`openml_task_catalog_raw_type1_status_all_r3.json`](file:///home/shady/Vixana%20V6/backend/outputs/successor_preparation/successor_pre2/openml_task_catalog_raw_type1_status_all_r3.json) (`TASK_CATALOG_RAW_SHA256 = 8b2e23aab997aacf2a0a848f43ba7669dcfb83ac29972149632f85e00a83d71b`).
5. **Canonical Task Catalog**: Formatted as sorted array of tuples `(task_id, did, task_type_id, task_type, status, target_feature, estimation_procedure_id)` strictly ordered by numeric `task_id` ascending, bound in [`successor_task_catalog_snapshot_r3.json`](file:///home/shady/Vixana%20V6/backend/outputs/successor_preparation/successor_pre2/successor_task_catalog_snapshot_r3.json).
6. **Task Catalog Membership Digest**: Computed over the exact canonical JSON serialization of the 5,925 sorted integer task IDs in [`successor_task_catalog_membership_r3.json`](file:///home/shady/Vixana%20V6/backend/outputs/successor_preparation/successor_pre2/successor_task_catalog_membership_r3.json):
   $$\text{TASK\_CATALOG\_MEMBERSHIP\_SHA256} = \text{d282f97a18f835110b321c0e015ade67d26c49bfa224bf42364acb0485b9a6cd}$$
7. **Dual-Gate Eligibility Rule**:
   A task is eligible for confirmatory selection if and only if:
   - Its underlying dataset belongs to dataset universe $U$ (`upload_date <= 2026-09-28T00:00:00Z` or in exposure ledger); **AND**
   - Its `task_id` is a member of `FROZEN_TASK_CATALOG_SNAPSHOT_R3` (`d282f97a18f83511...`).
   Any task absent from this snapshot is permanently excluded as `INELIGIBLE_POST_SNAPSHOT_TASK`.
8. **Task Definition Drift Verification**:
   When evaluating a task from the frozen snapshot, immutable scientific identity fields (`task_id`, `did`, `task_type`, `target_feature`, `estimation_procedure_id`) must match the snapshot. Any material discrepancy triggers `TASK_DEFINITION_DRIFT` and excludes the task.
9. **No Adaptation to Content**:
   All selection rules, eligibility gates, power plans, and rankings were frozen prior to snapshot capture and were not altered based on snapshot task composition.

---

## 4. Phases 12–14: Exposure Retention in Cross-Family Conflict Graph

### Algorithmic Correction
In R2, Step 6 blacklisted development-exposed families, and Step 7 constructed the conflict graph *"across surviving components"*. This severed conflict edges between exposed families and clean candidates.

In [`successor_selection_algorithm_r3.json`](file:///home/shady/Vixana%20V6/backend/outputs/successor_preparation/successor_pre2/successor_selection_algorithm_r3.json) and [`successor_overlap_conflict_policy_r3.json`](file:///home/shady/Vixana%20V6/backend/outputs/successor_preparation/successor_pre2/successor_overlap_conflict_policy_r3.json), the graph construction ordering is corrected:
1. Build complete hard lineage graph over $U$ via rules E1–E6.
2. Compute global connected components.
3. Label components touching the exposure ledger as `DEVELOPMENT_LINEAGE_EXPOSED`.
4. **Retention Invariant**: `EXPOSED != REMOVED_FROM_CONFLICT_GRAPH`. Every finalized hard component (both clean and development-exposed) is strictly retained as a vertex.
5. Construct the cross-family exact-row conflict graph across **ALL finalized hard family components** sharing canonical schema digests.
6. Compute global connected components of the conflict graph.
7. **Quarantine Enforcement**:
   - Any conflict component containing $\ge 2$ hard families causes all candidate-clean families in that component to be permanently quarantined as `ROW_OVERLAP_AMBIGUOUS`.
   - If a conflict component contains a `DEVELOPMENT_LINEAGE_EXPOSED` family, every otherwise-clean family in that conflict component is quarantined as `ROW_OVERLAP_AMBIGUOUS`. The exposed family retains `DEVELOPMENT_LINEAGE_EXPOSED` as its primary exclusion reason.
   - Clean families connected through transitive row-overlap paths to exposed data ($A_{\text{exposed}} \leftrightarrow B_{\text{clean}} \leftrightarrow C_{\text{clean}}$) are all quarantined.

---

## 5. Phase 15: Strict Rule E2 SHA-256 Raw File Identity

In [`successor_family_definition_r3.json`](file:///home/shady/Vixana%20V6/backend/outputs/successor_preparation/successor_pre2/successor_family_definition_r3.json):
- Rule E2 is updated to:
  $$\text{SHA256}(\text{downloaded\_raw\_bytes\_A}) == \text{SHA256}(\text{downloaded\_raw\_bytes\_B})$$
- OpenML MD5 checksum equality is recorded as metadata only and **MUST NOT** independently create a hard edge.
- No cryptographic identity decision may rely on MD5.

---

## 6. Phase 16: Exact Canonical Numeric Semantics

In [`successor_canonical_row_identity_r3.json`](file:///home/shady/Vixana%20V6/backend/outputs/successor_preparation/successor_pre2/successor_canonical_row_identity_r3.json), exact normalized arbitrary-precision decimal semantics are strictly preserved:
- No IEEE-754 `float()` conversion, `numpy.float64`, or pandas float conversion prior to canonical cell hashing.
- Mathematically identical representations normalize identically: `1 == 1.0 == 1e0`, `-0 == 0`.
- Distinct values remain strictly separated:
  - `0.10000000000000001 != 0.10000000000000002`
  - `9007199254740992 != 9007199254740993` ($2^{53} \ne 2^{53}+1$)
  - `1e-400` remains non-zero finite
  - `1e400` remains finite exact decimal

---

## 7. Phases 17–20: Expanded Conformance Suite (18/18 Passed)

[`successor_development_conformance_r3.json`](file:///home/shady/Vixana%20V6/backend/outputs/successor_preparation/successor_pre2/successor_development_conformance_r3.json) defines and verifies 18 test fixtures:

| Fixture ID | Fixture Name | Category | Status |
|---|---|---|---|
| `FIX_01_OPENML_VERSION_LINEAGE` | Exact OpenML version lineage (case-sensitive NFC) | Rule E1 | PASS |
| `FIX_02_RAW_FILE_DUPLICATE` | Exact raw-file duplicate (strict SHA-256) | Rule E2 | PASS |
| `FIX_03_ROW_REORDERED_IDENTICAL_TABLE` | Row-reordered identical table multiset equality | Rule E3 | PASS |
| `FIX_04_EXACT_SUBSET` | Exact multiset subset | Rule E4 | PASS |
| `FIX_05_SAME_GEOMETRY_DIFFERENT_DATA` | Same geometry, different data (audit only) | False-Positive Guard | PASS |
| `FIX_06_SIMILAR_SCHEMA_JACCARD` | Similar schemas without exact match (audit only) | False-Positive Guard | PASS |
| `FIX_07_SINGLE_EXACT_SHARED_ROW` | Single exact shared row between clean families | Conflict Quarantine | PASS |
| `FIX_08_ROW_OVERLAP_BRIDGE_TRANSITIVITY` | A-B-C row-overlap bridge transitivity | Conflict Component Closure | PASS |
| `FIX_09_ROW_ID_EXCLUSION` | Row-ID attribute exclusion from core table | Rule E3 | PASS |
| `FIX_10_NUMERIC_LEXICAL_NORMALIZATION` | Numeric lexical normalization (1, 1.0, 1e0, -0.0) | Exact Decimal Semantics | PASS |
| `FIX_11_NUMERIC_NEAR_VALUES_DISTINCT` | Near-values separation ($2^{53}$, subnormals) | Exact Decimal Semantics | PASS |
| `FIX_12_COLUMN_REORDERING` | Column reordering invariance under canonical sorting | Canonical Table Identity | PASS |
| `FIX_13_ALTERNATIVE_TARGETS_OVER_SAME_SOURCE` | Alternative targets over same source dataset | Rule E1 | PASS |
| `FIX_14_EXPOSED_FAMILY_PROPAGATION` | Hard-lineage whole-component exposure propagation | Exposure Integrity | PASS |
| `FIX_15_EXPOSED_FAMILY_ROW_CONFLICT_PROPAGATION` | Exposed family to clean candidate row-conflict quarantine | Exposure-Preserving Conflict Graph | PASS |
| `FIX_16_EXPOSED_ROW_CONFLICT_TRANSITIVE_BRIDGE` | Transitive exposure bridge ($A_{\text{exposed}} \leftrightarrow B \leftrightarrow C$) | Exposure-Preserving Conflict Graph | PASS |
| `FIX_17_FROZEN_TASK_CATALOG_MEMBERSHIP` | Rejection of post-snapshot tasks not in catalog | Task Frame Closure | PASS |
| `FIX_18_PRIMARY_TEST_DIRECTION` | Verification of one-sided GREATER primary test contract | Primary Inference Contract | PASS |

---

## 8. Phases 21–29: Preserved Estimand, Effect Scale, Mechanism Parity, Canary

- **Primary Estimand Text**:
  > *"The primary estimand is the unweighted mean Arm3-minus-Arm2 task effect across eligible, development-unexposed, row-disjoint OpenML dataset families, measured on the deterministically hash-selected first eligible MODEL_ADMISSIBLE task within each family, where the task must be a member of the frozen R3 task catalog."*
- **Effect Scale**: Authoritative `SYMMETRIC_RELATIVE_EFFECT/v1` formula ($2(i-c)/(i+c)$ with $(0,0) \to 0$), canonical digest `a7ca4fdfe5b6d8650853b01930dc6f4aa297d1c48f6e05c31eb605b8e8ddd7d4`, TaskEffectBuilder identity `072210057cc76a0a617b9b2d26da3d4e829c4c8084014f6cd93dbb901c521076`.
- **Ranking**: Seedless, deterministically hash-ranked:
  - Family: `SHA256("VIXANA_PROSPECTIVE_FAMILY_RANK_V1" || canonical_family_key)`
  - Task: `SHA256("VIXANA_PROSPECTIVE_TASK_RANK_V1" || "OPENML_TASK:" + decimal(task_id))`
- **Representative Selection**: First passing task in task rank order (deterministic, not random).
- **Context Boundary**: $6143 \to \text{ADMISSIBLE}$, $6144 \to \text{ADMISSIBLE}$, $6145 \to \text{FALLBACK}$.
- **Mechanism Parity**: S24C-R3 projection identity `e81935912001f0916cb2f0e53ad808f8fcba3239eae1118adde382b95b4bd878` preserved.
- **Canary Protocol**: Pure non-inferential operational safety gate; zero statistical weight.
- **Supportive Analyses**: SA_01 (raw log loss diff), SA_02 (pretraining memorization descriptive correlation). Brier, ROC-AUC, Holm-Bonferroni strictly excluded.
- **Post-B2 Independence**: Fail-closed `INDEPENDENCE_ASSUMPTION_VIOLATED` without roster rescue.

---

## 9. Phases 30–33: Cryptographic Merkle DAG Readback

The complete cryptographic DAG was constructed and independently recomputed from disk:

### 9.1 Substantive Specification Artifacts (20 Files)
All 20 substantive files bound in [`successor_prereg_subordinate_manifest_r3.json`](file:///home/shady/Vixana%20V6/backend/outputs/successor_preparation/successor_pre2/successor_prereg_subordinate_manifest_r3.json) were verified:

| File Name | Raw SHA-256 | Canonical RFC8785 SHA-256 |
|---|---|---|
| `lineage_overrides_r3.json` | `d121d965...` | `a3f5a89849c063cf461e71239c445657b98a002235905d6cbdf5dbf97ae89d1b` |
| `s24c_r3_mechanism_projection_r3_readback.json` | `5c735d44...` | `1bc1fce72ec93e7d56637b5212c77d4c88dfebc366e60b2eb3df16cb62ee27be` |
| `successor_canonical_row_identity_r3.json` | `aa8d655f...` | `e9714856a9a7a972685718a3ea235e1657c6b9eb47b0bbcc99388df656a8435d` |
| `successor_development_conformance_r3.json` | `5591e57c...` | `d55ea7df8c8e31fc577317781b0a8ca52e9fcefc8433299c9c8646b96b4e7fe7` |
| `successor_family_definition_r3.json` | `901eaebf...` | `a108b6daafbc8df5fe83713f06cb75b1c5a9fc27027d11124efb4816cba0e75a` |
| `successor_graph_universe_r3.json` | `7be33c5e...` | `295a09b3fa47d488e3fe72cf93eb77b960b73c9c99ec4254425a81ca823485ba` |
| `successor_information_barrier_r3.json` | `a65a3962...` | `4359873d6bb98ec28825dbad7208f2f2e51928037b567d26fb0368b6b19a164b` |
| `successor_mechanism_identity_schema_r3.json` | `a657e231...` | `611ea8ebc51726a84c98897fa1fa53ce0bfa09934246feef8c130327f3531b46` |
| `successor_openml_semantics_readback_r3.json` | `dffec164...` | `21b369528f8049fce8f413fe1eb3e9d8926019a2e6f47706cb87b1c313cb8779` |
| `successor_operational_canary_protocol_r3.json` | `0baecaa0...` | `201f11c750b2aa92db98ff6c5b7fb589fe943ef0823528b34f410b06b23e803c` |
| `successor_overlap_conflict_policy_r3.json` | `10bc9316...` | `739a2b535824c885fa221c0e3eb4c60ec5a539eb87fa1591f8c148bbfa3a4d6f` |
| `successor_power_plan_r3.json` | `1ce2e551...` | `c8742ca8228308d7e00e84ec6efc237c569f143719cb40a454ae701bbabefd3b` |
| `successor_pre2_r3_lineage.json` | `73ca76e4...` | `6df5c68b7530e3860bb4a414992938cf38b1f506fa3db7e0128ba7f967ba9ff8` |
| `successor_primary_estimand_r3.json` | `b6807f66...` | `77d337f7690623d38b4bf9e14441584c3f71cff8e19c9e6ca3a07b7dd10842db` |
| `successor_runtime_enforcement_requirements_r3.json` | `b214f4e2...` | `0f0bf3358dfa7aa1531e2172776c5b9ceee049fae6a6da4385be870932a3fcbb` |
| `successor_scientific_decisions_r3.json` | `fa71b1e9...` | `43db54cebf84fb003310cb233b8a34dbe22588f63fa95e4e7e60b8612140bb0f` |
| `successor_selection_algorithm_r3.json` | `565551c6...` | `173bc5b4fa7bfdbf18476a0362da579df64005d52e50529d4791fe97c3666b6c` |
| `successor_statistical_protocol_r3.json` | `28fb87a9...` | `f31ae56b9c9db92e21b8c6f3a3f55cf55d5ba4b9e4ec30538a7194f479a4ec41` |
| `successor_task_catalog_membership_r3.json` | `2eaee46c...` | `8c67990499a0d8c22765870b28488e404b901a5da2c8b74f3747ebbb84931a0e` |
| `successor_task_catalog_snapshot_r3.json` | `d6945892...` | `fece9c72e2cf57375ce3b4dd6b8565b9df09c855a9b708d721bf90b9b3a32f6d` |

### 9.2 Subordinate Manifest Root
- Canonical RFC8785 digest of [`successor_prereg_subordinate_manifest_r3.json`](file:///home/shady/Vixana%20V6/backend/outputs/successor_preparation/successor_pre2/successor_prereg_subordinate_manifest_r3.json):
  $$\text{manifest\_canonical\_digest} = \text{a53df6ccee476246ca85ffdb1e06a58eee82da3f18e7700b03a5f602e57aaf74}$$

### 9.3 Locked Preregistration Commit Hash
- RFC8785 canonical digest of `preregistration_commit_payload_r3`:
  $$\mathbf{H\_PREREG\_R3} = \mathbf{d6f8a91147d7633d141c0ec2f7c8eb59d330e8d13596334d273f16c83c79b0a4}$$
- Stored value in [`successor_preregistration_commit_r3.json`](file:///home/shady/Vixana%20V6/backend/outputs/successor_preparation/successor_pre2/successor_preregistration_commit_r3.json):
  `d6f8a91147d7633d141c0ec2f7c8eb59d330e8d13596334d273f16c83c79b0a4`
- **Recomputation Status**: **EXACT MATCH (100% Bit-Exact Verification)**.

---

## 10. Acceptance Matrix Summary (70/70 Passed)

The comprehensive acceptance matrix [`successor_pre2_r3_acceptance_matrix.json`](file:///home/shady/Vixana%20V6/backend/outputs/successor_preparation/successor_pre2/successor_pre2_r3_acceptance_matrix.json) evaluates all 70 criteria:
- **Criteria 1–5**: Historical drafts preserved; no rejected hash timestamped; clean `_r3` namespace. (5/5 PASS)
- **Criteria 6–14**: Primary Binary Log Loss, V1 effect formula ($2(i-c)/(i+c)$), alternative `GREATER`, tail `ONE_SIDED`, $H_0 \le 0, H_1 > 0$, $\alpha = 0.05$, power $N=101$ recomputed to `0.802493`, hard stop floor $N=101$. (9/9 PASS)
- **Criteria 15–24**: Dataset cutoff `2026-09-28T00:00:00Z` preserved; task snapshot captured once (5,925 tasks); raw response archived; membership digest `d282f97a18f8...`; post-snapshot task entry impossible; task drift check bound; zero adaptation to snapshot content. (10/10 PASS)
- **Criteria 25–29**: Hard graph closed globally; exposed families retained as conflict-graph vertices; cross-family row conflict propagates from exposed to clean; transitive bridges quarantine members. (5/5 PASS)
- **Criteria 30–34**: Strict E2 SHA-256; MD5 metadata only; exact Decimal semantics; exact schema sorting; 100% fingerprint coverage gate. (5/5 PASS)
- **Criteria 35–38**: Conformance fixtures `FIX_15`, `FIX_16`, `FIX_17`, `FIX_18` pass. (4/4 PASS)
- **Criteria 39–42**: Rules E1–E6 preserved; no 20% partial-overlap threshold; no heuristics; zero-tolerance cross-family overlap quarantine. (4/4 PASS)
- **Criteria 43–48**: Seedless family rank; seedless task rank; snapshot digest absent from ranking; deterministic representative selection; target $N=101$; hard stop if $< 101$. (6/6 PASS)
- **Criteria 49–53**: Supportive analyses unchanged; post-B2 independence failure semantics; mechanism parity verified (`e8193591...`); canary remains non-inferential. (5/5 PASS)
- **Criteria 54–58**: Task catalog artifacts cryptographically bound; all substantive artifacts bound; acyclic Merkle DAG; explicit preimage; `H_PREREG_R3` recomputes exactly. (5/5 PASS)
- **Criteria 59–70**: Zero candidate eligibility enumeration; zero family counts; zero token counts; zero rosters; zero custody; zero experiment IDs; zero production source changes; zero model sends; zero learner fits; zero root attestations; zero external timestamps; next step not started. (12/12 PASS)

**Total Verdict**: **70 / 70 CRITERIA PASSED (100%)**.

---

## 11. Side Effect Audit

| Invariant | Status | Verification Detail |
|---|---|---|
| Historical Artifacts Preserved | PASS | PRE2 v1, PRE2-R1, and PRE2-R2 files strictly untouched. |
| Production Source Modifications | PASS | `git status --porcelain` shows 0 tracked modifications (`89ecc1b1cd5fdd05c96e375c9694c7daf600286faee1891cb5af5b383c5743ae`). |
| Candidate Enumeration Executed | PASS | Strictly `0` (only raw task snapshot captured). |
| Final Roster Selected | PASS | Strictly `NONE`. |
| Custody Manifests Created | PASS | Strictly `0`. |
| Successor Experiment ID | PASS | Strictly `UNASSIGNED`. |
| Learner Fits & Model Sends | PASS | Strictly `0`. |
| Root Attestation Executed | PASS | Strictly `0` (`sudo` attestation not run). |
| External Timestamp Completed | PASS | Strictly `NO` (`PENDING_HUMAN_REVIEW_BEFORE_EXTERNAL_TIMESTAMP`). |

---

## 12. Artifact Catalog

All 23 versioned R3 artifacts, the raw response archive, and the comprehensive dossier have been generated:
1. [`successor_primary_estimand_r3.json`](file:///home/shady/Vixana%20V6/backend/outputs/successor_preparation/successor_pre2/successor_primary_estimand_r3.json)
2. [`successor_power_plan_r3.json`](file:///home/shady/Vixana%20V6/backend/outputs/successor_preparation/successor_pre2/successor_power_plan_r3.json)
3. [`successor_graph_universe_r3.json`](file:///home/shady/Vixana%20V6/backend/outputs/successor_preparation/successor_pre2/successor_graph_universe_r3.json)
4. [`successor_task_catalog_snapshot_r3.json`](file:///home/shady/Vixana%20V6/backend/outputs/successor_preparation/successor_pre2/successor_task_catalog_snapshot_r3.json)
5. [`successor_task_catalog_membership_r3.json`](file:///home/shady/Vixana%20V6/backend/outputs/successor_preparation/successor_pre2/successor_task_catalog_membership_r3.json)
6. [`openml_task_catalog_raw_type1_status_all_r3.json`](file:///home/shady/Vixana%20V6/backend/outputs/successor_preparation/successor_pre2/openml_task_catalog_raw_type1_status_all_r3.json) (7.08 MB raw archive)
7. [`successor_canonical_row_identity_r3.json`](file:///home/shady/Vixana%20V6/backend/outputs/successor_preparation/successor_pre2/successor_canonical_row_identity_r3.json)
8. [`successor_family_definition_r3.json`](file:///home/shady/Vixana%20V6/backend/outputs/successor_preparation/successor_pre2/successor_family_definition_r3.json)
9. [`lineage_overrides_r3.json`](file:///home/shady/Vixana%20V6/backend/outputs/successor_preparation/successor_pre2/lineage_overrides_r3.json)
10. [`successor_overlap_conflict_policy_r3.json`](file:///home/shady/Vixana%20V6/backend/outputs/successor_preparation/successor_pre2/successor_overlap_conflict_policy_r3.json)
11. [`successor_selection_algorithm_r3.json`](file:///home/shady/Vixana%20V6/backend/outputs/successor_preparation/successor_pre2/successor_selection_algorithm_r3.json)
12. [`successor_information_barrier_r3.json`](file:///home/shady/Vixana%20V6/backend/outputs/successor_preparation/successor_pre2/successor_information_barrier_r3.json)
13. [`successor_statistical_protocol_r3.json`](file:///home/shady/Vixana%20V6/backend/outputs/successor_preparation/successor_pre2/successor_statistical_protocol_r3.json)
14. [`successor_mechanism_identity_schema_r3.json`](file:///home/shady/Vixana%20V6/backend/outputs/successor_preparation/successor_pre2/successor_mechanism_identity_schema_r3.json)
15. [`s24c_r3_mechanism_projection_r3_readback.json`](file:///home/shady/Vixana%20V6/backend/outputs/successor_preparation/successor_pre2/s24c_r3_mechanism_projection_r3_readback.json)
16. [`successor_operational_canary_protocol_r3.json`](file:///home/shady/Vixana%20V6/backend/outputs/successor_preparation/successor_pre2/successor_operational_canary_protocol_r3.json)
17. [`successor_runtime_enforcement_requirements_r3.json`](file:///home/shady/Vixana%20V6/backend/outputs/successor_preparation/successor_pre2/successor_runtime_enforcement_requirements_r3.json)
18. [`successor_scientific_decisions_r3.json`](file:///home/shady/Vixana%20V6/backend/outputs/successor_preparation/successor_pre2/successor_scientific_decisions_r3.json)
19. [`successor_development_conformance_r3.json`](file:///home/shady/Vixana%20V6/backend/outputs/successor_preparation/successor_pre2/successor_development_conformance_r3.json)
20. [`successor_openml_semantics_readback_r3.json`](file:///home/shady/Vixana%20V6/backend/outputs/successor_preparation/successor_pre2/successor_openml_semantics_readback_r3.json)
21. [`successor_pre2_r3_lineage.json`](file:///home/shady/Vixana%20V6/backend/outputs/successor_preparation/successor_pre2/successor_pre2_r3_lineage.json)
22. [`successor_prereg_subordinate_manifest_r3.json`](file:///home/shady/Vixana%20V6/backend/outputs/successor_preparation/successor_pre2/successor_prereg_subordinate_manifest_r3.json)
23. [`successor_preregistration_commit_r3.json`](file:///home/shady/Vixana%20V6/backend/outputs/successor_preparation/successor_pre2/successor_preregistration_commit_r3.json)
24. [`successor_pre2_r3_acceptance_matrix.json`](file:///home/shady/Vixana%20V6/backend/outputs/successor_preparation/successor_pre2/successor_pre2_r3_acceptance_matrix.json)
25. Comprehensive Scientific Design Lock Dossier:
    - [`backend/outputs/successor_preparation/successor_pre2/g6_successor_pre2_r3_scientific_design_lock.md`](file:///home/shady/Vixana%20V6/backend/outputs/successor_preparation/successor_pre2/g6_successor_pre2_r3_scientific_design_lock.md)
    - Mirrored to [`docs/architecture/v6/audits/g6_successor_pre2_r3_scientific_design_lock.md`](file:///home/shady/Vixana%20V6/docs/architecture/v6/audits/g6_successor_pre2_r3_scientific_design_lock.md)

---

## 13. Absolute Stop

```text
DO NOT TIMESTAMP H_PREREG_R3.

DO NOT PERFORM FINAL CANDIDATE ENUMERATION.

DO NOT BUILD FINAL REAL FAMILY GRAPH.

DO NOT SELECT FINAL ROSTER.

DO NOT CREATE CUSTODY.

DO NOT ASSIGN SUCCESSOR EXPERIMENT ID.

DO NOT MODIFY PRODUCTION SOURCE.

DO NOT IMPLEMENT CANARY.

DO NOT RUN QUALIFICATION.

DO NOT RUN MODEL REQUESTS.

DO NOT RUN LEARNER FITS.

DO NOT RUN SUDO/ROOT ATTESTATION.

DO NOT FREEZE SUCCESSOR EXPERIMENT.

STOP AT:
WAITING_FOR_HUMAN_REVIEW_BEFORE_EXTERNAL_TIMESTAMP
```
