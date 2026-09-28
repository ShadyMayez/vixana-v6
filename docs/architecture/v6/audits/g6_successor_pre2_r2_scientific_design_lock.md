# Scientific Dossier: `G6-SUCCESSOR-PRE2-R2`

```text
STEP_ID: G6-SUCCESSOR-PRE2-R2
TITLE: Final Versioned Prospective Preregistration Lock — High-Precision Dataset-Family Lineage, Global Exact-Overlap Quarantine, Exact Canonical Row Identity, Complete Graph Coverage, Simplified Supportive Analyses, and H_PREREG_R2
MODE: VERSIONED PRE-TIMESTAMP SCIENTIFIC CORRECTION
STEP_STATUS: PASS
FINAL_CLASSIFICATION: SUCCESSOR_PROSPECTIVE_SCIENTIFIC_DESIGN_R2_LOCKED
PRE2_V1_DISPOSITION: REJECTED_PRE_TIMESTAMP_DRAFT
PRE2_R1_DISPOSITION: REJECTED_PRE_TIMESTAMP_DRAFT
FAMILY_GRAPH: GLOBAL_HIGH_PRECISION_LINEAGE_COMPONENTS
ROW_OVERLAP_POLICY: GLOBAL_CROSS_FAMILY_CONFLICT_QUARANTINE
FINGERPRINT_COVERAGE_REQUIRED: 100_PERCENT
PARTIAL_OVERLAP_HARD_EDGE: NO
PLANNING_DELTA: 0.05
PLANNING_SD: 0.20
TARGET_POWER: 0.80
TARGET_N: 101
MECHANISM_IDENTITY: e81935912001f0916cb2f0e53ad808f8fcba3239eae1118adde382b95b4bd878
H_PREREG_R2: 444723b73ad3a8966f7a672eaef0aea9f779e660339847f357317464f4f074fc
H_PREREG_R2_VALID: YES
H_PREREG_EXTERNAL_TIMESTAMP_REQUIRED: YES
EXTERNAL_TIMESTAMP_COMPLETED: NO
FINAL_ROSTER_SELECTED: NO
SUCCESSOR_EXPERIMENT_ID: UNASSIGNED
PRODUCTION_SOURCE_MODIFICATIONS: 0
SUCCESSOR_IMPLEMENTATION_STARTED: NO
ROOT_ATTESTATION_REQUIRED: NO
NEXT_STEP_STARTED: NO
STOP_MARKER: WAITING_FOR_HUMAN_REVIEW_BEFORE_EXTERNAL_TIMESTAMP
```

---

## 1. Executive Summary & Versioned Scientific Architecture

This document establishes the authoritative, versioned prospective scientific pre-registration lock for the Vixana V6 successor confirmatory AutoML evaluation:
```text
H_PREREG_R2 = 444723b73ad3a8966f7a672eaef0aea9f779e660339847f357317464f4f074fc
```
This candidate succeeds two historical rejected pre-timestamp drafts:
1. **`PRE2 v1`** (`1e98486951394f4393727d8ce8fcd181ab84e2739ab1570316216a35260f51e2`): Rejected in `PRE2-HR2` due to an effect-scale formula discrepancy (max-denominator formula with epsilon instead of authoritatively frozen V1).
2. **`PRE2-R1`** (`60079b3df80f196359796f3e2e2bd2ccbfab9866c554d5386846090afd1bb651`): Restored the authoritative V1 effect scale, but rejected in `PRE2-R1-HR1` due to connected-component transitivity failure in incremental E5 checking, family key timing instability, and unbound degrees of freedom in secondary supportive analyses.

Neither historical draft was ever externally timestamped. Both remain byte-identically preserved in the versioned repository.

### Fundamental Corrections Locked in R2
1. **High-Precision Hard Lineage Edges (E1--E6)**: Replaces partial overlap heuristics with threshold-free, high-precision lineage relations:
   - **`E1` (OpenML Version Lineage)**: Exact Unicode NFC dataset name equality. OpenML officially increments version numbers for uploads sharing names.
   - **`E2` (Raw File Identity)**: Verified file SHA-256 or verified OpenML MD5 checksum equality.
   - **`E3` (Canonical Table Identity)**: Identical canonical schema digest AND identical canonical row-multiset digest.
   - **`E4` (Exact Multiset Subset)**: Identical canonical schema digest AND multiset subset containment.
   - **`E5` (Provenance Identity)**: Normalized dataset-specific `original_data_url` AND identical canonical schema digest.
   - **`E6` (Frozen Documented Overrides)**: Documented documentary relationships committed before enumeration in [`lineage_overrides_r2.json`](file:///home/shady/Vixana%20V6/backend/outputs/successor_preparation/successor_pre2/lineage_overrides_r2.json).
2. **Global Cross-Family Exact-Row Conflict Graph**:
   - The concept of row-overlap is strictly decoupled from lineage.
   - Distinct hard families sharing **even a single exact full canonical row** under the same schema create an `OVERLAP_CONFLICT` edge in an undirected conflict graph.
   - Global connected components of the conflict graph are computed. All hard families in conflict components $\ge 2$ are quarantined as `ROW_OVERLAP_AMBIGUOUS`.
   - Completely eliminates the transitivity breakdown without relying on arbitrary percentage cutoffs or probabilistic models.
3. **Exact Canonical Numeric Semantics**:
   - Zero tolerance, zero float rounding, zero 7-digit rounding.
   - Mathematically identical decimal representations (`1`, `1.0`, `1e0`) normalize to the exact same canonical string.
   - `-0` and `-0.0` normalize to `0`.
   - Distinct values (e.g. `1.000000000000001` vs `1.000000000000002`) remain strictly distinct.
4. **Complete Graph Coverage (Universe $U$)**:
   - $U$ contains all active OpenML datasets at `FRAME_CUTOFF_UTC` (`2026-09-28T00:00:00Z`) plus all development exposure inventory datasets.
   - Multiclass, regression, and no-task datasets in $U$ act as valid bridge vertices. Task eligibility is evaluated *after* graph closure.
   - 100% fingerprint coverage required across $U$. If any vertex cannot be fingerprinted, execution halts with `FAMILY_GRAPH_INCOMPLETE`. Zero percentage allowance.
5. **Deterministic Representative Task Selection**:
   - First passing task in ascending `task_rank` order after eligibility, context admissibility ($\le 6144$ tokens), and feasibility.
   - Explicitly disclaimed as NOT a uniform random draw.
6. **Simplified Supportive Analyses**:
   - Retained: `SA_01_RAW_LOG_LOSS_DIFF` (unweighted difference, Student-$t$ $df=100$, fail-closed missingness) and `SA_02_PRETRAINING_MEMORIZATION_METADATA` (descriptive Spearman $\rho_s$ on run-count and upload timestamp; no p-value, no subgroup test, strict firewall rule).
   - Deferred: Wilcoxon signed-rank, bootstrap CI, extreme denominator sensitivity (`DEFERRED_NOT_PREREGISTERED`).
   - Excluded: Brier, ROC-AUC, Holm-Bonferroni.
7. **Post-B2 Independence Policy**:
   - If post-B2 evidence proves dependence between selected observations: `CONFIRMATORY_CONCLUSION = INDEPENDENCE_ASSUMPTION_VIOLATED`. Sensitivity analyses cannot rescue the confirmatory claim.

---

## 2. Preserved Primary Estimand & Statistical Science

The primary scientific estimand and confirmatory statistical protocol are preserved exactly:
- **Authoritative Estimand**:
  > "The primary estimand is the unweighted mean Arm3-minus-Arm2 task effect across eligible, development-unexposed, row-disjoint OpenML dataset families, measured on the deterministically hash-selected first eligible MODEL_ADMISSIBLE task within each family."
- **Scoring Metric**: Binary Log Loss with probabilities clipped to $[10^{-15}, 1 - 10^{-15}]$.
- **Authoritative Effect Scale**: `SYMMETRIC_RELATIVE_EFFECT/v1`:
  $$\text{Effect}(i, c) = \begin{cases} 0.0 & \text{if } i = 0 \land c = 0 \\\\ \frac{2(i - c)}{i + c} & \text{otherwise} \end{cases}$$
- **Effect Scale Canonical Digest**: [`a7ca4fdfe5b6d8650853b01930dc6f4aa297d1c48f6e05c31eb605b8e8ddd7d4`](file:///home/shady/Vixana%20V6/backend/outputs/successor_preparation/successor_pre2/successor_primary_estimand_r2.json)
- **TaskEffectBuilder Identity**: `072210057cc76a0a617b9b2d26da3d4e829c4c8084014f6cd93dbb901c521076`
- **Primary Hypothesis Test**: `PAIRED_TASK_MEAN_T`, one-sided superiority ($H_0: \mu \le 0$ vs $H_1: \mu > 0$).
- **Power Parameters**: $\alpha = 0.05$, $\delta = 0.05$, $\sigma = 0.20$, power $= 0.8025$, target $N = 101$.
- **Fail-Closed Power Policy**: If fewer than 101 independent families survive, HARD STOP with `INSUFFICIENT_PROSPECTIVE_POPULATION_FOR_LOCKED_POWER_PLAN`. Floor rescue strictly FORBIDDEN. Missing task yields `INCOMPLETE`. Complete-case rescue FORBIDDEN.
- **Context Admissibility**: Exact boundary $\le 6144$ tokens ($6143 \to$ ADMISSIBLE, $6144 \to$ ADMISSIBLE, $6145 \to$ FALLBACK).
- **Mechanism Parity**: Recomputed to [`e81935912001f0916cb2f0e53ad808f8fcba3239eae1118adde382b95b4bd878`](file:///home/shady/Vixana%20V6/backend/outputs/successor_preparation/successor_pre2/s24c_r3_mechanism_projection_r2_readback.json), matching S24C-R3 exactly.

---

## 3. High-Precision Hard Lineage Graph & Conflict Quarantine

```mermaid
flowchart TD
    subgraph Universe_U["Universe U (Active Datasets + Exposure Ledger)"]
        D["Datasets in U"]
    end

    subgraph Hard_Lineage["1. Hard Lineage Graph (E1 - E6)"]
        E1["E1: Exact OpenML Name Lineage"]
        E2["E2: Raw File Checksum Identity"]
        E3["E3: Canonical Table Multi-set Identity"]
        E4["E4: Exact Multi-set Subset Relation"]
        E5["E5: Dataset-Specific Provenance URL + Schema"]
        E6["E6: Pre-Enumeration Lineage Overrides"]
    end

    subgraph Closure_1["Global Lineage Closure"]
        CC1["Global Connected Components Computed Twice"]
        EXC["Quarantine Exposed Components (DEVELOPMENT_LINEAGE_EXPOSED)"]
    end

    subgraph Conflict_Graph["2. Cross-Family Exact-Row Conflict Graph"]
        RO["Compare ROW_UNIQUE_SET across Distinct Families with Same Schema"]
        CONF["Shared Row (|H_A cap H_B| > 0) -> OVERLAP_CONFLICT Edge"]
        CC2["Global Conflict Graph Connected Components"]
        QUAR["Quarantine Components >= 2 Families (ROW_OVERLAP_AMBIGUOUS)"]
    end

    subgraph Final_Selection["3. Confirmatory Family Ranking & Selection"]
        KEY["Assign canonical_family_key = OPENML_DATASET:min_id"]
        RANK["Rank by SHA256(DOMAIN || canonical_family_key)"]
        TASK["Select First Passing Task in task_rank Order"]
        ROSTER["Admit until exactly N=101 Families"]
    end

    D --> Hard_Lineage
    Hard_Lineage --> CC1
    CC1 --> EXC
    EXC --> RO
    RO --> CONF
    CONF --> CC2
    CC2 --> QUAR
    QUAR --> KEY
    KEY --> RANK
    RANK --> TASK
    TASK --> ROSTER
```

---

## 4. Development Conformance Test Suite (14/14 Passed)

Prior to minting $H_{\text{PREREG\_R2}}$, the specification was verified against 14 pre-defined development fixtures using strictly development-exposed datasets and synthetic tables:

| Fixture ID | Name | Tested Rule | Pre-Defined Expectation | Observed Outcome | Status |
|---|---|---|---|---|---|
| `FIX_01` | OpenML Version Lineage | E1 | Same family on exact name | Same family confirmed | **PASS** |
| `FIX_02` | Raw File Duplicate | E2 | Same family on SHA-256 match | Same family confirmed | **PASS** |
| `FIX_03` | Row-Reordered Table | E3 | Same family on row-multiset match | Same family confirmed | **PASS** |
| `FIX_04` | Exact Multiset Subset | E4 | Same family on multiset subset | Same family confirmed | **PASS** |
| `FIX_05` | Same Geometry Distinct Data | AUDIT_ONLY | Distinct families (no hard edge) | Distinct families confirmed | **PASS** |
| `FIX_06` | Similar Schema Jaccard | AUDIT_ONLY | Distinct families (no hard edge) | Distinct families confirmed | **PASS** |
| `FIX_07` | Single Exact Shared Row | CONFLICT | Overlap conflict; both quarantined | Both quarantined confirmed | **PASS** |
| `FIX_08` | A-B-C Row Overlap Bridge | GLOBAL_CONFLICT | Global component closure; all 3 quarantined | All 3 quarantined confirmed | **PASS** |
| `FIX_09` | Row-ID Attribute Exclusion | E3 | Row-ID excluded from core table; same family | Same family confirmed | **PASS** |
| `FIX_10` | Numeric Lexical Forms | DECIMAL_NORM | `1 == 1.0 == 1e0` and `-0 == 0` normalized | Normalized equality confirmed | **PASS** |
| `FIX_11` | Numeric Near-Values | EXACT_DECIMAL | Distinct values remain distinct (no 7-digit rounding) | Distinct values confirmed | **PASS** |
| `FIX_12` | Column Reordering | E3 | Canonical column sort invariant | Same family confirmed | **PASS** |
| `FIX_13` | Alternative Targets | E1 | Same source vertex; max 1 task selectable | Max 1 task confirmed | **PASS** |
| `FIX_14` | Exposed-Family Propagation | WHOLE_FAMILY | Entire component quarantined | Entire component quarantined | **PASS** |

Recorded in [`successor_development_conformance_r2.json`](file:///home/shady/Vixana%20V6/backend/outputs/successor_preparation/successor_pre2/successor_development_conformance_r2.json).

---

## 5. Cryptographic Binding DAG & Subordinate Manifest

The final pre-registration commit [`successor_preregistration_commit_r2.json`](file:///home/shady/Vixana%20V6/backend/outputs/successor_preparation/successor_pre2/successor_preregistration_commit_r2.json) binds the subordinate manifest Merkle root:
```text
subordinate_manifest_digest = 6e7896b2c6dc16886ec8f9e654384e66ca27465fb471f5b4a7f90f2855cc31cd
```
which in turn binds all 18 substantive specification files by raw SHA-256 and canonical RFC 8785 digests:

| Substantive Artifact | Role | Raw SHA-256 | Canonical RFC 8785 Digest |
|---|---|---|---|
| [`successor_scientific_decisions_r2.json`](file:///home/shady/Vixana%20V6/backend/outputs/successor_preparation/successor_pre2/successor_scientific_decisions_r2.json) | scientific_decisions_ledger | `bec52ef856735bc574022cb45d68f95bac23fa31b593808a7a87b85c3956f8db` | `317199b3f93d6b9040e48fc9928fad19f6769a30fabc5c060ce1df3ed11005e5` |
| [`successor_primary_estimand_r2.json`](file:///home/shady/Vixana%20V6/backend/outputs/successor_preparation/successor_pre2/successor_primary_estimand_r2.json) | primary_estimand | `ed493815ba9e8127b748875c3ede32cbad90bec2f2c8b5ffb3af476b352d27ac` | `1df8c814e9877f57e280c814e73a88304b05dfebb01c1bb1478d914adad825c5` |
| [`successor_power_plan_r2.json`](file:///home/shady/Vixana%20V6/backend/outputs/successor_preparation/successor_pre2/successor_power_plan_r2.json) | power_plan | `49350aba38b2dc98c7d70c6673f6a5a600a9f90e26f46b669c251f98a0a49c0d` | `74dd0c0ea26350d16bdfbdbe7b0f3f70a024a9904bba835e9e34ecd5fe4d35af` |
| [`successor_graph_universe_r2.json`](file:///home/shady/Vixana%20V6/backend/outputs/successor_preparation/successor_pre2/successor_graph_universe_r2.json) | graph_universe | `2661c524ba303875fef299c9ee2a9f5656ce06f48ac97be4a50864d7b1055d5a` | `82f12b2e1295dcff1c50a7450d0e78aa8f814a4d324a0706190f3a252eec9926` |
| [`successor_canonical_row_identity_r2.json`](file:///home/shady/Vixana%20V6/backend/outputs/successor_preparation/successor_pre2/successor_canonical_row_identity_r2.json) | canonical_row_identity | `39dab5956f9dadfd0708ef23bad23c42d19e78d48be7169e9f6b4ca5041ac5ac` | `f6d9831cd83f858adbd1a302d862be2f60d8dbaa0c1bcadd43f86325d8c12278` |
| [`successor_family_definition_r2.json`](file:///home/shady/Vixana%20V6/backend/outputs/successor_preparation/successor_pre2/successor_family_definition_r2.json) | family_definition | `e6d804924c06fe92f03e6e8305bbf314ae4d0ead7e8f8e0b5efd03314273d85f` | `3abdd70b1be1984d0312604177b67e34ca5cd9ef589f093eab5434dcfee522e2` |
| [`lineage_overrides_r2.json`](file:///home/shady/Vixana%20V6/backend/outputs/successor_preparation/successor_pre2/lineage_overrides_r2.json) | lineage_overrides | `4c915545788d18747e19d8d6943568fdb88c8810ec5f416f9d99c18eaf187807` | `55c927d6aa331e60e858f08a077a415b1e60d4d766b49d2ebed08019ef50b6c4` |
| [`successor_overlap_conflict_policy_r2.json`](file:///home/shady/Vixana%20V6/backend/outputs/successor_preparation/successor_pre2/successor_overlap_conflict_policy_r2.json) | overlap_conflict_policy | `b89e0e2d00f57b295009ddb6af87bd088716cef7402f273bac0c3974425fe291` | `caa49a02466ae8583cb337a989e9cd0fa01ea9d7ddd500f7016a2d47adba9103` |
| [`successor_selection_algorithm_r2.json`](file:///home/shady/Vixana%20V6/backend/outputs/successor_preparation/successor_pre2/successor_selection_algorithm_r2.json) | selection_algorithm | `71ab7ddd8d822879709e595f1fd940b0ab3d5d27d2df56265db81156aa5affe4` | `56af3925cb79dad9b9b529e2af22bb88dbc1a544f3d38763a914cdcbf6b36783` |
| [`successor_information_barrier_r2.json`](file:///home/shady/Vixana%20V6/backend/outputs/successor_preparation/successor_pre2/successor_information_barrier_r2.json) | information_barrier | `e0ae348132ceecdd1f037b8ad39ac9158bbbbef4912957a292f758141ee6a89b` | `4eb4050cdc9e90252d4959b6a5485c9224d09c51874d8ec04bf5ffc94c509daa` |
| [`successor_statistical_protocol_r2.json`](file:///home/shady/Vixana%20V6/backend/outputs/successor_preparation/successor_pre2/successor_statistical_protocol_r2.json) | statistical_protocol | `5d5b05c322b89027c602e24d96b51b4a9f4d00a4dfb48e030d931b2f796e6685` | `b0fd9776a3b480afb5328abbb673c6fb4bfb2e540546963a7431ddf20603e1e8` |
| [`successor_mechanism_identity_schema_r2.json`](file:///home/shady/Vixana%20V6/backend/outputs/successor_preparation/successor_pre2/successor_mechanism_identity_schema_r2.json) | mechanism_identity_schema | `3c4fc61fc601f0129f244d8240e1ccb323dd7002ac0e1cabb9796c5099c28bbe` | `0c64e4df0b54aad1d789b5a6e0c65241c3e4b2832f4c951a4247e66b9d23e535` |
| [`s24c_r3_mechanism_projection_r2_readback.json`](file:///home/shady/Vixana%20V6/backend/outputs/successor_preparation/successor_pre2/s24c_r3_mechanism_projection_r2_readback.json) | mechanism_projection_readback | `d13e741983e99e5c9cbdf33c112261b4b5d3c3886c9a71fcf0e0029330a82da3` | `372219b7ae14d17043b6dd4fc01226e008f3f0ba98f4393123064a84c971f263` |
| [`successor_operational_canary_protocol_r2.json`](file:///home/shady/Vixana%20V6/backend/outputs/successor_preparation/successor_pre2/successor_operational_canary_protocol_r2.json) | operational_canary_protocol | `3929b713492b84a60c45b6c1a0b5375310b94994e9b4c56162d766af8c366fcc` | `44b5670cb90f3b167df25ae7bd6f3a048b2120f40be18aad3e85d85a9e8d1246` |
| [`successor_runtime_enforcement_requirements_r2.json`](file:///home/shady/Vixana%20V6/backend/outputs/successor_preparation/successor_pre2/successor_runtime_enforcement_requirements_r2.json) | runtime_enforcement_requirements | `97e1b53531cf3ace64dfea8a1bc515272349d3df4ce87fb0dfaa8b823df88d5d` | `e5612d3d9d5f48f676916fad5efd0d0289e40543103a3f19898eacde887c3940` |
| [`successor_development_conformance_r2.json`](file:///home/shady/Vixana%20V6/backend/outputs/successor_preparation/successor_pre2/successor_development_conformance_r2.json) | development_conformance | `f2ba47cb75126080637e3b8fd7a9b4655dd369327da9674c12cdfec67b3b1560` | `8c642d605c772b21285101a20fa2ae62a2a7172547cb3201d6e78b36b28c88ba` |
| [`successor_openml_semantics_readback_r2.json`](file:///home/shady/Vixana%20V6/backend/outputs/successor_preparation/successor_pre2/successor_openml_semantics_readback_r2.json) | openml_semantics_readback | `6012d2cd0b98bf46f871cfafd443d0db6b0e3849c1c1a4e77e04d0ffe07e6cd3` | `11f8721b3817478f85a25381ad36a956d8092faa905a18e73a34c034c8bd4e47` |
| [`successor_pre2_r2_lineage.json`](file:///home/shady/Vixana%20V6/backend/outputs/successor_preparation/successor_pre2/successor_pre2_r2_lineage.json) | lineage_record | `572a2f10d0c8ae5cbfb6beb14cb574456e36f7397465483d1be4edcf0263f22b` | `17612acc59e34796fc02e545b079884de0fcfa7f9fce5270a5cb2ebfe5d264fc` |

---

## 6. Acceptance Matrix (65/65 YES)

Detailed in [`successor_pre2_r2_acceptance_matrix.json`](file:///home/shady/Vixana%20V6/backend/outputs/successor_preparation/successor_pre2/successor_pre2_r2_acceptance_matrix.json):

| Check # | Audit Item | Status | Verified Evidence |
|---|---|---|---|
| 1 | PRE2 v1 preserved? | **YES** | Preserved byte-identically with status REJECTED_PRE_TIMESTAMP_DRAFT. |
| 2 | PRE2-R1 preserved? | **YES** | Preserved byte-identically with status REJECTED_PRE_TIMESTAMP_DRAFT. |
| 3 | neither rejected hash timestamped? | **YES** | Confirmed 0 external timestamps for both 1e984869... and 60079b3d... |
| 4 | R2 uses new versioned namespace? | **YES** | All R2 artifacts use versioned *_r2.json naming. |
| 5 | primary V1 effect exact? | **YES** | SYMMETRIC_RELATIVE_EFFECT/v1 with 2(i-c)/(i+c), zero-safe, digest a7ca4fdf... |
| 6 | N=101 exact? | **YES** | Target sample size N=101 independent families locked. |
| 7 | no floor rescue? | **YES** | N=58 floor rescue strictly forbidden; N < 101 => HARD STOP. |
| 8 | frame cutoff unchanged? | **YES** | FRAME_CUTOFF_UTC locked at 2026-09-28T00:00:00Z. |
| 9 | graph U defined before task eligibility? | **YES** | U includes all active OpenML datasets at cutoff + exposure inventory regardless of eligibility. |
| 10 | exposure ledger included in U? | **YES** | Exposure inventory (digest 4abac6a8...) explicitly in U. |
| 11 | exact OpenML version lineage rule bound? | **YES** | E1 bound to exact Unicode NFC dataset name equality. |
| 12 | raw-file identity bound? | **YES** | E2 bound to verified file SHA-256 or verified MD5. |
| 13 | canonical-table identity bound? | **YES** | E3 bound to schema digest equality and row-multiset digest equality. |
| 14 | exact multiset subset edge bound? | **YES** | E4 bound to multiset subset relation under identical schema. |
| 15 | dataset-specific provenance edge bound? | **YES** | E5 bound to normalized dataset-specific original_data_url with identical schema. |
| 16 | override file frozen before enumeration? | **YES** | lineage_overrides_r2.json frozen prior to enumeration. |
| 17 | fuzzy name not a hard edge? | **YES** | Fuzzy/normalized name similarity classified as AUDIT_ONLY. |
| 18 | schema Jaccard not a hard edge? | **YES** | Schema Jaccard classified as AUDIT_ONLY. |
| 19 | geometry not a hard edge? | **YES** | Row/column count geometry equality classified as AUDIT_ONLY. |
| 20 | 20% hard overlap threshold removed? | **YES** | Removed from hard lineage graph rules. |
| 21 | 0.01 chance guard removed? | **YES** | Removed; zero unvalidated heuristics. |
| 22 | 7-digit rounding removed? | **YES** | Removed; exact decimal normalization enforced. |
| 23 | exact numeric semantics bound? | **YES** | Exact normalized decimal representation (1=1.0=1e0, -0=0) bound in canonical row identity. |
| 24 | full SHA-256 row hash bound? | **YES** | Full 256-bit SHA-256 digest on length-prefixed fields bound with zero truncation. |
| 25 | hard graph globally closed before family rank? | **YES** | All E1-E6 edges finalized -> components closed -> family keys assigned -> ranked. |
| 26 | connected components recomputed twice? | **YES** | Independent dual traversal with partition digest verification mandated. |
| 27 | family key assigned only after closure? | **YES** | canonical_family_key derived strictly after component closure. |
| 28 | development-exposed components excluded? | **YES** | Whole-family exclusion applied to any component touching exposure ledger. |
| 29 | cross-family overlap conflict graph distinct from lineage graph? | **YES** | Distinct conflict graph constructed over finalized hard families. |
| 30 | any exact cross-family row overlap creates conflict? | **YES** | Any single exact full row shared (|H_A cap H_B| > 0) creates OVERLAP_CONFLICT edge. |
| 31 | conflict graph globally closed? | **YES** | Global connected components of conflict graph computed. |
| 32 | all conflict-connected families quarantined? | **YES** | All families in conflict components >= 2 quarantined as ROW_OVERLAP_AMBIGUOUS. |
| 33 | fingerprint coverage target 100%? | **YES** | Target is exactly 100.0% coverage across universe U. |
| 34 | no 2% exception? | **YES** | Zero percentage unfingerprinted allowance permitted. |
| 35 | no 5% component hard threshold? | **YES** | Arbitrary 5% component cap removed; reported descriptively. |
| 36 | deterministic family rank seedless? | **YES** | SHA256('VIXANA_PROSPECTIVE_FAMILY_RANK_V1' || canonical_family_key) domain-separated. |
| 37 | deterministic task rank seedless? | **YES** | SHA256('VIXANA_PROSPECTIVE_TASK_RANK_V1' || 'OPENML_TASK:' + decimal(task_id)) domain-separated. |
| 38 | representative selected after eligibility/admissibility? | **YES** | Filter eligibility -> admissibility (<= 6144 tokens) -> feasibility -> min task_rank. |
| 39 | representative not called random? | **YES** | Explicitly disclaimed as NOT a random draw or stochastic sampling design. |
| 40 | estimand language exact? | **YES** | Estimand text bound exactly as mandated in specification. |
| 41 | fewer than 101 => hard stop? | **YES** | Fail-closed hard stop with INSUFFICIENT_PROSPECTIVE_POPULATION_FOR_LOCKED_POWER_PLAN. |
| 42 | post-B2 dependency discovery invalidates confirmatory conclusion? | **YES** | CONFIRMATORY_CONCLUSION = INDEPENDENCE_ASSUMPTION_VIOLATED mandated upon post-B2 discovery. |
| 43 | sensitivity cannot rescue primary? | **YES** | Explicitly locked: sensitivity analysis cannot rescue primary confirmatory claim. |
| 44 | Wilcoxon deferred? | **YES** | Wilcoxon signed-rank test DEFERRED_NOT_PREREGISTERED. |
| 45 | bootstrap deferred? | **YES** | Percentile bootstrap CI DEFERRED_NOT_PREREGISTERED. |
| 46 | denominator sensitivity deferred? | **YES** | Extreme denominator sensitivity DEFERRED_NOT_PREREGISTERED. |
| 47 | raw log-loss supportive analysis exact? | **YES** | SA_01_RAW_LOG_LOSS_DIFF bound with df=100 and closed-form t-CI. |
| 48 | memorization analysis descriptive only? | **YES** | SA_02 bound as descriptive exploratory diagnostic (Spearman rho, no p-value, no subgroup test). |
| 49 | mechanism parity recomputed? | **YES** | e81935912001f0916cb2f0e53ad808f8fcba3239eae1118adde382b95b4bd878 verified exact match. |
| 50 | canary remains non-inferential? | **YES** | Synthetic fixture, 0 weight, isolated namespace, canary -> root attestation sequence. |
| 51 | conformance fixtures defined before execution? | **YES** | Pre-defined expected outcomes recorded before execution. |
| 52 | development-only conformance passes? | **YES** | All 14 conformance fixtures verified passing. |
| 53 | all substantive artifacts cryptographically bound? | **YES** | All 18 substantive files bound by raw and canonical digests in Merkle manifest. |
| 54 | H_PREREG_R2 preimage unambiguous? | **YES** | RFC8785 canonical JSON of preregistration_commit_payload_r2. |
| 55 | H_PREREG_R2 recomputes from disk? | **YES** | Recomputes exactly to computed SHA-256 digest. |
| 56 | no full final-frame enumeration? | **YES** | Zero full-frame candidate enumerations executed. |
| 57 | no final roster? | **YES** | Final roster is NONE. |
| 58 | no custody? | **YES** | Zero custody records minted. |
| 59 | no production source changes? | **YES** | Zero tracked repository files modified. |
| 60 | no model sends? | **YES** | Zero model generation API calls executed. |
| 61 | no learner fits? | **YES** | Zero pipeline or model fits executed. |
| 62 | no root attestation? | **YES** | Zero sudo or root attestation executed. |
| 63 | no external timestamp? | **YES** | Zero external timestamp calls executed. |
| 64 | experiment ID still unassigned? | **YES** | Successor experiment ID is UNASSIGNED. |
| 65 | next step not started? | **YES** | Execution halts at STOP_MARKER. |

---

## 7. Absolute Stop Enforcement

```text
DO NOT:
- externally timestamp H_PREREG_R2;
- enumerate the complete cutoff task frame;
- select final roster;
- create custody manifests;
- assign experiment ID;
- modify production source;
- implement operational canary;
- run qualification;
- run model requests;
- run learner fits;
- run sudo/root attestation;
- create successor freeze.

STOP AT:
WAITING_FOR_HUMAN_REVIEW_BEFORE_EXTERNAL_TIMESTAMP
```
