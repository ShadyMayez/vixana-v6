# Forensic Audit Report: `G6-SUCCESSOR-PRE2-R1-HR1`

```text
STEP_ID: G6-SUCCESSOR-PRE2-R1-HR1
TITLE: Final Pre-Timestamp R1 Reconciliation — E5 Family-Graph Transitivity, Deterministic Selection Correctness, Supportive-Analysis Edge Semantics, and H_PREREG_R1 Binding Verification
MODE: STRICTLY READ-ONLY FORENSIC REVIEW
STEP_STATUS: PASS
FINAL_CLASSIFICATION: PRE2_R1_FAMILY_GRAPH_PROTOCOL_DEVIATION
H_PREREG_R1_VALID_FOR_TIMESTAMP: NO
PRE2_R1_DISPOSITION: REJECTED_PRE_TIMESTAMP_DRAFT
PRE2_R2_REQUIRED: YES
READY_FOR_EXTERNAL_TIMESTAMP: NO
EXTERNAL_TIMESTAMP_COMPLETED: NO
STOP_MARKER: READY_FOR_HUMAN_REVIEW
```

---

## 1. Executive Summary & Forensic Verdict

This forensic audit was conducted under mandatory pre-timestamp review protocols to inspect the newly locked pre-registration candidate hash:
```text
H_PREREG_R1 = 60079b3df80f196359796f3e2e2bd2ccbfab9866c554d5386846090afd1bb651
```
before any irreversible external timestamping occurs.

### Authoritative Forensic Verdict
1. **DO NOT TIMESTAMP `H_PREREG_R1`**: The candidate pre-registration commit `60079b3d...` **MUST NOT** be submitted to an external public timestamp authority (e.g. Bitcoin / OpenTimestamps / RFC 3161).
2. **Defect Classification — Case B (`PRE2_R1_FAMILY_GRAPH_PROTOCOL_DEVIATION`)**:
   - The substantive family definition [`successor_family_definition_r1.json`](file:///home/shady/Vixana%20V6/backend/outputs/successor_preparation/successor_pre2/successor_family_definition_r1.json) formally mandates a **`CONNECTED_COMPONENT_SUBGRAPH_PARTITION`** over edge rules E1 through E6, with a strict constraint of **`MAX_ONE_TASK_PER_FAMILY`**.
   - However, the procedural selection algorithm inherited from the PRE1/PRE2 lineage evaluates E5 (row-hash overlap $\ge 20\%$) **incrementally during sequential candidate preflight** only against *already selected* families, discarding rejected intermediaries.
   - As mathematically demonstrated in synthetic test cases A, B, and C, this incremental evaluation **violates connected-component transitivity** ($A \sim B \land B \sim C \centernot\implies A \sim C$). It permits multiple datasets belonging to the same underlying connected component to enter the confirmatory evaluation roster, directly violating the scientific requirement of independent observations.
   - Furthermore, in [`successor_selection_algorithm_r1.json`](file:///home/shady/Vixana%20V6/backend/outputs/successor_preparation/successor_pre2/successor_selection_algorithm_r1.json), the procedural selection steps were entirely omitted from the JSON payload, leaving the exact evaluation ordering, E5 computation timing, and `canonical_family_key` derivation formally unbound.
3. **Reproducibility Gaps in Supportive Analyses**:
   - The supportive analyses (Wilcoxon signed-rank test `SA_02`, bootstrap confidence interval `SA_03`, and memorization diagnostic `SA_04`) contain several unbound edge-case conventions (e.g. PRNG engine not bound for bootstrap, 0-indexed vs 1-indexed order statistic offset ambiguous, exact permutation tie handling under $N_r < 20$ undefined, and median tie assignment undefined).
4. **Primary Protocol and Cryptographic Binding Soundness**:
   - The primary confirmatory protocol is **100% verified and mathematically sound**: Binary Log Loss, restored `SYMMETRIC_RELATIVE_EFFECT/v1` ($2(i-c)/(i+c)$, domain $[-2.0, +2.0]$, zero-zero branch, zero epsilon, policy digest [`a7ca4fdfe5b6d8650853b01930dc6f4aa297d1c48f6e05c31eb605b8e8ddd7d4`](file:///home/shady/Vixana%20V6/backend/outputs/successor_preparation/successor_pre2/successor_primary_estimand_r1.json), and [`TaskEffectBuilder`](file:///home/shady/Vixana%20V6/backend/outputs/successor_preparation/successor_pre2/successor_statistical_protocol_r1.json) identity `072210057cc76a0a617b9b2d26da3d4e829c4c8084014f6cd93dbb901c521076`).
   - The power plan ($N=101$, $\delta=0.05$, $\sigma=0.20$, power $0.8025$, no floor rescue) is mathematically exact.
   - The mechanism projection identity [`e8193591...`](file:///home/shady/Vixana%20V6/backend/outputs/successor_preparation/successor_pre2/s24c_r3_mechanism_projection_r1_readback.json) is proven strictly identical to S24C-R3.
   - The Merkle binding DAG is strictly directed and acyclic: $H_{\text{PREREG\_R1}} \to$ commit payload $\to$ subordinate manifest root `e8e5f17a63e68f71120b9b82495763da29b2065cbf3abde6a3a1657a2b9afb87` $\to$ 12 substantive artifacts. Zero cycles exist.
5. **Disposition**:
   - `PRE2-R1` is classified as `REJECTED_PRE_TIMESTAMP_DRAFT`.
   - `PRE2-R2` is required to fix the E5 global connected-component closure and supportive algorithm edge semantics before external timestamping.
   - Execution halts immediately at `STOP_MARKER: READY_FOR_HUMAN_REVIEW`.

---

## 2. Phase 1 — Readback of R1 Family & Selection Bytes

Direct inspection of the substantive JSON specification files yields:

### [`successor_family_definition_r1.json`](file:///home/shady/Vixana%20V6/backend/outputs/successor_preparation/successor_pre2/successor_family_definition_r1.json)
- **Partition Concept**: `CONNECTED_COMPONENT_SUBGRAPH_PARTITION`
- **Edge Rules Bound**:
  - `E1`: Shared `openml_dataset_id`
  - `E2`: Identical normalized canonical dataset name
  - `E3`: Identical SHA-256 fingerprint of sorted schema (column names and data types)
  - `E4`: Identical `(row_count, column_count)` tuple when `row_count >= 1,000`
  - `E5`: Pairwise materialization row-hash overlap exceeding 20%
  - `E6`: Explicit lineage link or multi-target task split
- **Contamination Propagation**: `WHOLE_FAMILY_EXCLUSION: If any single task or dataset in a connected component family is exposed to development, the entire family is permanently quarantined.`
- **Selection Constraint**: `MAX_ONE_TASK_PER_FAMILY: The confirmatory evaluation admits at most 1 task per independent family to satisfy independent observation requirements.`

### [`successor_selection_algorithm_r1.json`](file:///home/shady/Vixana%20V6/backend/outputs/successor_preparation/successor_pre2/successor_selection_algorithm_r1.json)
- **Domains Bound**:
  - `family_rank_domain`: `VIXANA_PROSPECTIVE_FAMILY_RANK_V1`
  - `family_rank_formula`: `SHA256(UTF8('VIXANA_PROSPECTIVE_FAMILY_RANK_V1') || UTF8(canonical_family_key))`
  - `task_rank_domain`: `VIXANA_PROSPECTIVE_TASK_RANK_V1`
  - `task_rank_formula`: `SHA256(UTF8('VIXANA_PROSPECTIVE_TASK_RANK_V1') || UTF8(canonical_task_id))`
  - `ordering`: `ASCENDING_LEXICAL_DIGEST_ORDER`
  - `no_stratification_policy`: Uniform sampling over eligible frame.
- **Omission in R1 JSON**: The 12-step procedural algorithm present in `successor_selection_algorithm_v1.json` (`future_selection_algorithm_steps`) was omitted from R1. In v1, Step 5 constructed the family graph using *only* E1-E4 and E6, while Step 9 evaluated E5 during preflight against selected families.

---

## 3. Phase 2 & 3 — E5 Transitivity Breakdown & Classification

### Synthetic Graph Proofs
To evaluate the mathematical validity of incremental selected-only E5 checking versus connected-component semantics, three synthetic in-memory graph scenarios were analyzed in [`pre2_r1_hr1_e5_transitivity_tests.json`](file:///home/shady/Vixana%20V6/backend/outputs/successor_preparation/successor_pre2/pre2_r1_hr1_e5_transitivity_tests.json):

#### Case A: E5 Transitivity Chain ($A \sim B \land B \sim C$)
- **Setup**: Datasets $A, B, C$.
  - Pair $(A, B)$ has row overlap $25\%$ ($\ge 20\% \implies$ direct E5 edge).
  - Pair $(B, C)$ has row overlap $25\%$ ($\ge 20\% \implies$ direct E5 edge).
  - Pair $(A, C)$ has row overlap $5\%$ ($< 20\% \implies$ no direct edge).
- **Connected Component Semantics**: $A, B, C$ form a single connected component $\{A, B, C\}$. Max selectable tasks: **1**.
- **Incremental Selection Walk (Rank order: $A, B, C$)**:
  1. $A$ is examined. Admitted set: $\{A\}$.
  2. $B$ is examined. Compared to admitted $A$: overlap $25\% \ge 20\% \implies B$ is **rejected**. Admitted set remains $\{A\}$.
  3. $C$ is examined. In an incremental walk against admitted families, $C$ is compared **only against $A$**. Overlap with $A$ is $5\% < 20\% \implies C$ is **accepted**!
- **Outcome**: Both $A$ and $C$ enter the confirmatory roster (Count: **2**).
- **Transitivity Failure**: Two tasks belonging to the same connected component family enter the confirmatory evaluation.

#### Case B: Multi-Rule Edge Chain ($A \xrightarrow{E4} B \xrightarrow{E5} C \xrightarrow{E3} D$)
- **Setup**: Datasets $A, B, C, D$.
  - $(A, B)$ connected by E4 (identical geometry).
  - $(B, C)$ connected by E5 (row overlap $30\%$).
  - $(C, D)$ connected by E3 (identical schema fingerprint).
- **Connected Component Semantics**: Single component $\{A, B, C, D\}$. Max selectable tasks: **1**.
- **Lineage Step 5 & 9 Walk**:
  1. Step 5 builds connected components using *only* metadata edges E1-E4 and E6.
  2. Step 5 creates two disjoint provisional components: $\text{Family}_1 = \{A, B\}$ and $\text{Family}_2 = \{C, D\}$.
  3. Representatives are chosen (e.g. $A$ for $\text{Family}_1$ and $D$ for $\text{Family}_2$).
  4. Step 9 tests representative $A$: admitted.
  5. Step 9 tests representative $D$ against admitted $A$: $D$ and $A$ have $0\%$ row overlap. $D$ is admitted!
- **Outcome**: Both $A$ and $D$ enter the confirmatory roster. The bridging E5 edge between $B$ and $C$ was never evaluated because neither $B$ nor $C$ was the representative.

#### Case C: Propagation Through Rejected Intermediary
- **Setup**: $A$ selected earlier; $B$ overlaps $A$ ($40\%$); $C$ overlaps only $B$ ($40\%$) and does not overlap $A$ ($0\%$).
- **Connected Component Semantics**: $C$ belongs to $A$'s family transitively and **must not be selectable**.
- **Incremental Selection Walk**:
  - $B$ is rejected due to $A$, and $B$ is discarded without edge retention.
  - When $C$ is evaluated, $C$ is compared only against selected $A$.
  - $C$ passes preflight and is accepted.

### Classification Verdict
The procedural selection walk is classified as:
```text
B. INCREMENTAL_SELECTED_ONLY_E5
```
Because `INCREMENTAL_SELECTED_ONLY_E5` is mathematically incompatible with `CONNECTED_COMPONENT_SUBGRAPH_PARTITION`, this constitutes a **substantive preregistration defect**.

---

## 4. Phase 4 — Family Key Timing & Stability

In [`pre2_r1_hr1_family_key_stability.json`](file:///home/shady/Vixana%20V6/backend/outputs/successor_preparation/successor_pre2/pre2_r1_hr1_family_key_stability.json):
1. In the PRE1/PRE2 v1 lineage, `canonical_family_key` was derived at Step 5 from components formed exclusively by E1-E4 and E6.
2. `family_rank_hash` was computed from that key.
3. If an E5 edge connects two provisional components during Step 9, the two components merge.
4. Merging components requires assigning a new canonical key, which completely alters the `family_rank_hash` and the lexical queue position of the merged family.
5. In R1, `successor_selection_algorithm_r1.json` does not provide an explicit algorithm for deriving `canonical_family_key` from a component.

### Required Invariant
To ensure mathematical determinism and stability:
$$\text{All Edges Finalized (E1--E6)} \implies \text{Connected Components Closed} \implies \text{Canonical Family Keys Assigned} \implies \text{Families Ranked}$$
No family key or ranking hash may be computed until the complete connected-component graph is fully finalized.

---

## 5. Phase 5 — Feasible Global E5 Architecture for Future Correction

A mathematically sound, computationally feasible global closure algorithm for PRE2-R2:

```mermaid
flowchart TD
    A["Enumerate Sampling Frame at Cutoff (<= 2026-09-28T00:00:00Z)"] --> B["Filter 14 Metadata Eligibility Rules"]
    B --> C["Materialize Outcome-Blind Data & Compute SHA-256 Row Hashes"]
    C --> D["Build Inverted Row-Hash Index: row_hash -> set(dataset_ids)"]
    D --> E["Compute Exact Pairwise Overlap for Collision Pairs: Overlap >= 20% -> Add E5 Edge"]
    E --> F["Union All Graph Edges: E = E1 U E2 U E3 U E4 U E5 U E6"]
    F --> G["Compute Connected Components via BFS/Union-Find"]
    G --> H["Quarantine Connected Components Touching Exposure Ledger"]
    H --> I["Derive Deterministic canonical_family_key (min openml_dataset_id in component)"]
    I --> J["Select Representative Task per Family (min task_rank_hash)"]
    J --> K["Rank Surviving Families by Ascending family_rank_hash"]
    K --> L["Execute Feasibility Preflight (Token Budget <= 6144) in Rank Order until N=101"]
```

1. **Scalability**: By building an inverted row-hash index (`hash -> set(dataset_ids)`), pairwise comparisons are performed *only* for dataset pairs sharing at least one row hash, avoiding an $O(V^2)$ dense cross-product.
2. **Determinism**: Connected components are globally closed *before* any family keys are derived or ranked, completely eliminating family-key instability.

---

## 6. Phase 6 through 9 — Supportive Analyses Audit

| Analysis ID | Name | Role | Specification Status | Identified Gaps / Invariants |
|---|---|---|---|---|
| `SA_01_RAW_LOG_LOSS_DIFF` | Native Paired Log Loss Difference | Supportive | **FULLY_SPECIFIED** | $d_j = L_j(\text{Arm2}) - L_j(\text{Arm3})$, unweighted mean, Student-$t$ $df=100$, fail-closed missingness. Zero degrees of freedom. See [`pre2_r1_hr1_raw_logloss_semantics.json`](file:///home/shady/Vixana%20V6/backend/outputs/successor_preparation/successor_pre2/pre2_r1_hr1_raw_logloss_semantics.json). |
| `SA_02_WILCOXON_SIGNED_RANK` | Paired Wilcoxon Signed-Rank Test | Supportive | **GAP_IDENTIFIED** | Formula for $N_r \ge 20$ continuity-corrected normal approximation is exact. However, combinatorial permutation tie handling for $N_r < 20$ and boundary condition for $N_r = 0$ (all zeros) are undefined. Reference implementation library not bound. See [`pre2_r1_hr1_wilcoxon_semantics.json`](file:///home/shady/Vixana%20V6/backend/outputs/successor_preparation/successor_pre2/pre2_r1_hr1_wilcoxon_semantics.json). |
| `SA_03_BOOTSTRAP_CI` | 10,000-Sample Non-Parametric Bootstrap CI | Supportive | **GAP_IDENTIFIED** | Integer seed `1782631526` is bound, but underlying PRNG engine is **NOT** bound (NumPy PCG64 vs NumPy MT19937 vs stdlib produce completely different samples). 0-based vs 1-based order statistic index offset is ambiguous. See [`pre2_r1_hr1_bootstrap_semantics.json`](file:///home/shady/Vixana%20V6/backend/outputs/successor_preparation/successor_pre2/pre2_r1_hr1_bootstrap_semantics.json). |
| `SA_04_MEMORIZATION_SENSITIVITY` | Pretraining Memorization Diagnostic | Exploratory | **GAP_IDENTIFIED** | Firewall rule strictly isolates from primary inference. However, values exactly equal to the sample median have undefined subgroup assignment, and missing covariate policies are unbound. See [`pre2_r1_hr1_memorization_semantics.json`](file:///home/shady/Vixana%20V6/backend/outputs/successor_preparation/successor_pre2/pre2_r1_hr1_memorization_semantics.json). |

---

## 7. Phase 10 — Primary Protocol Preservation & Soundness

The primary confirmatory protocol was independently re-verified in [`pre2_r1_hr1_primary_protocol_readback.json`](file:///home/shady/Vixana%20V6/backend/outputs/successor_preparation/successor_pre2/pre2_r1_hr1_primary_protocol_readback.json) against all locked scientific criteria:
- **Metric**: Binary Log Loss (predicted probabilities clipped to $[10^{-15}, 1 - 10^{-15}]$ in loss scorer).
- **Authoritative Effect Scale**: `SYMMETRIC_RELATIVE_EFFECT/v1` restored:
  $$\text{Effect}(i, c) = \begin{cases} 0.0 & \text{if } i = 0 \land c = 0 \\ \frac{2(i - c)}{i + c} & \text{otherwise} \end{cases}$$
- **Effect Scale Canonical Policy Digest**: `a7ca4fdfe5b6d8650853b01930dc6f4aa297d1c48f6e05c31eb605b8e8ddd7d4`
- **TaskEffectBuilder Identity**: `072210057cc76a0a617b9b2d26da3d4e829c4c8084014f6cd93dbb901c521076`
- **Power Plan**: $N=101$, $\delta=0.05$, $\sigma=0.20$, $\alpha=0.05$, power $0.8025$. Floor rescue strictly forbidden. Complete-case rescue strictly forbidden.
- **Context Admissibility**: $\le 6144$ tokens evaluated deterministically.
- **Mechanism Identity Parity**: Recomputed to `e81935912001f0916cb2f0e53ad808f8fcba3239eae1118adde382b95b4bd878`, matching S24C-R3 exactly.

---

## 8. Phase 11 & 12 — Cryptographic Binding DAG Verification

The cryptographic preimage of $H_{\text{PREREG\_R1}}$ was independently recomputed from [`successor_preregistration_commit_r1.json`](file:///home/shady/Vixana%20V6/backend/outputs/successor_preparation/successor_pre2/successor_preregistration_commit_r1.json):
```text
H_PREREG_R1 = SHA256(RFC8785(preregistration_commit_payload))
            = 60079b3df80f196359796f3e2e2bd2ccbfab9866c554d5386846090afd1bb651
```
The commit payload binds the subordinate manifest Merkle root:
```text
subordinate_manifest_digest = e8e5f17a63e68f71120b9b82495763da29b2065cbf3abde6a3a1657a2b9afb87
```
which in turn binds both raw SHA-256 and canonical RFC 8785 digests of all 12 substantive artifacts:

```mermaid
graph TD
    H["H_PREREG_R1: 60079b3d..."] --> P["preregistration_commit_payload"]
    P --> M["subordinate_manifest_digest: e8e5f17a..."]
    M --> A1["successor_primary_estimand_r1.json"]
    M --> A2["successor_power_plan_r1.json"]
    M --> A3["successor_family_definition_r1.json"]
    M --> A4["successor_selection_algorithm_r1.json"]
    M --> A5["successor_information_barrier_r1.json"]
    M --> A6["successor_statistical_protocol_r1.json"]
    M --> A7["successor_mechanism_identity_schema_r1.json"]
    M --> A8["s24c_r3_mechanism_projection_r1_readback.json"]
    M --> A9["successor_operational_canary_protocol_r1.json"]
    M --> A10["successor_runtime_enforcement_requirements_r1.json"]
    M --> A11["successor_scientific_decisions_r1.json"]
    M --> A12["successor_pre2_r1_lineage.json"]
```

All 12 files match their bound digests with zero discrepancies. The binding DAG contains **0 cycles** and is strictly hierarchical (detailed in [`pre2_r1_hr1_binding_dag.json`](file:///home/shady/Vixana%20V6/backend/outputs/successor_preparation/successor_pre2/pre2_r1_hr1_binding_dag.json)).

---

## 9. Phase 13 — Side-Effect & Safety Audit

The runtime and workspace environment was forensically verified:
- **External Public Timestamp**: `NOT_PERFORMED` (0 calls to external timestamp authorities).
- **Production Source Code Modifications**: `0` modified tracked files (`git status` clean).
- **OpenML Sampling Frame Enumerations**: `0`.
- **Confirmatory Roster Invocations**: `NONE` (`UNASSIGNED`).
- **Learner Fits or Model Sends**: `0`.
- **Sudo Root Attestation**: `NOT_PERFORMED`.
- **Historical & R1 Artifacts**: Completely preserved and unaltered.

---

## 10. Comprehensive Forensic Evaluation Matrix

Detailed in [`pre2_r1_hr1_final_matrix.json`](file:///home/shady/Vixana%20V6/backend/outputs/successor_preparation/successor_pre2/pre2_r1_hr1_final_matrix.json):

| Check # | Audit Item | Target / Invariant | Observed / Verified | Status |
|---|---|---|---|---|
| 1 | R1 Family Definition Readback | E1-E6 and CC partition | Verified in JSON bytes | **PASS** |
| 2 | Selection Steps Bound in R1 | Complete step-by-step algorithm | Omitted from R1 JSON | **GAP** |
| 3 | Case A Synthetic Test | Max 1 task from A-B-C | Incremental walk admits 2 tasks | **FAIL** |
| 4 | Case B Synthetic Test | Max 1 task from A-B-C-D | Incremental walk admits 2 tasks | **FAIL** |
| 5 | Case C Synthetic Test | Rejected intermediary propagates | Intermediary discarded; C admitted | **FAIL** |
| 6 | E5 Graph Semantics | Global CC vs Incremental | Lineage uses `INCREMENTAL_SELECTED_ONLY_E5` | **DEVIATION** |
| 7 | Family Key Stability | Finalized before ranking | Assigned to provisional components | **FAIL** |
| 8 | Wilcoxon Exact Semantics | Unambiguous algorithm | Edge cases ($N_r < 20$ ties, $N_r = 0$) undefined | **GAP** |
| 9 | Bootstrap PRNG Binding | Deterministic sequence | PRNG engine unbound; index base ambiguous | **GAP** |
| 10 | Memorization Sensitivity | Deterministic diagnostics | Median ties and missing covariates undefined | **GAP** |
| 11 | Raw Log Loss CI | Unweighted Student-t $df=100$ | Mathematically closed-form | **PASS** |
| 12 | Primary Effect Scale V1 | $2(i-c)/(i+c)$, digest `a7ca4fdf...` | Exact match | **PASS** |
| 13 | Primary Power Plan | $N=101$, $\sigma=0.20$, no floor | Exact match | **PASS** |
| 14 | Mechanism Parity | Match S24C-R3 (`e8193591...`) | Exact match | **PASS** |
| 15 | $H_{\text{PREREG\_R1}}$ Binding DAG | Acyclic Merkle hierarchy | Recomputed and verified | **PASS** |
| 16 | Zero Production Modifications | 0 tracked file changes | 0 modifications | **PASS** |
| 17 | Final Classification | Accurate disposition | `PRE2_R1_FAMILY_GRAPH_PROTOCOL_DEVIATION` | **PASS** |

---

## 11. Final Classification & Human Review Halt

```text
STEP_STATUS: PASS
FINAL_CLASSIFICATION: PRE2_R1_FAMILY_GRAPH_PROTOCOL_DEVIATION
H_PREREG_R1_VALID_FOR_TIMESTAMP: NO
PRE2_R1_DISPOSITION: REJECTED_PRE_TIMESTAMP_DRAFT
PRE2_R2_REQUIRED: YES
READY_FOR_EXTERNAL_TIMESTAMP: NO
EXTERNAL_TIMESTAMP_COMPLETED: NO
STOP_MARKER: READY_FOR_HUMAN_REVIEW
```

### Action Required for PRE2-R2
1. **Global E5 Connected-Component Closure**: Formally bind the inverted row-hash index algorithm so that all E5 edges are discovered and the full connected-component graph is partitioned *before* canonical keys are assigned or families are ranked.
2. **Explicit `canonical_family_key` Rule**: Define the exact deterministic rule (e.g. `min(openml_dataset_id)` in component) in the JSON specification.
3. **Close Supportive Analyses Gaps**:
   - Explicitly bind the PRNG engine for bootstrap (e.g. `numpy.random.default_rng(1782631526)` with PCG64) and declare 0-based array index `[249]` and `[9749]`.
   - Explicitly bind the Python reference library and exact tie-permutation handling for Wilcoxon (e.g. `scipy.stats.wilcoxon(alternative="greater", zero_method="wilcox")`).
   - Declare exact median-tie boundary rules ($\ge \text{median}$) and missing covariate behavior for the exploratory memorization diagnostic.
4. **Mint `H_PREREG_R2`**: Recompute Merkle root and preregistration hash for public timestamping.

**ABSOLUTE STOP ENFORCED: HALTING FOR HUMAN REVIEW.**
