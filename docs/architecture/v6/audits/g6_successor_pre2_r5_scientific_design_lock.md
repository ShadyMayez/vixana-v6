# G6-SUCCESSOR-PRE2-R5: Executable Graph Universe Frame Closure & Prospective Preregistration Lock

**Step Identifier**: `G6-SUCCESSOR-PRE2-R5`  
**Step Title**: Versioned Successor Preregistration Repair — Executable Frozen Graph Universe, Exact Materialization Eligibility, Exact MODEL_ADMISSIBLE Projection, Preserved Scientific Design, and New External Timestamp Requirement  
**Mode**: `SCIENTIFIC PREREGISTRATION VERSIONING ONLY`  
**Locked Hash**: `H_PREREG_R5 = 8e183d6dd69f186f8d13df82545561cb3e1327f3917ec7394eb258d8a851a482`  
**Subordinate Manifest Merkle Root**: `7d2a2231b179eb5346ea233b47a6e420bf58644fc60a69ab5b31805cb866a93e`  
**Task Catalog Membership Digest (R3 Frozen Reuse)**: `d282f97a18f835110b321c0e015ade67d26c49bfa224bf42364acb0485b9a6cd`  
**Task Catalog Raw SHA-256 (R3 Frozen Reuse)**: `8b2e23aab997aacf2a0a848f43ba7669dcfb83ac29972149632f85e00a83d71b`  
**Dataset Catalog Membership Digest (R4 Frozen Snapshot)**: `e50a5ac6e05d774df69607618e1955b0e92a841a987aff2446880d2b17fcf608`  
**Materialization Eligibility Snapshot RFC 8785 Digest**: `11b17b3a77709f4aed9bfc20ec67f5b76ebecbc6478c464105ff955c61d6c10f`  
**Dataset Graph Frame Membership Digest (R5 Frozen Frame)**: `bbf1dd31e890fe183235da48dbda8dc84c40c67a10b4f7e41b2cc9d5d77da482`  
**Mechanism Identity Digest**: `e81935912001f0916cb2f0e53ad808f8fcba3239eae1118adde382b95b4bd878`  
**Execution Timestamp**: `2026-09-28T20:00:00Z`  
**Status**: `STEP_STATUS: PASS`  
**Final Classification**: `FINAL_CLASSIFICATION: SUCCESSOR_PROSPECTIVE_SCIENTIFIC_DESIGN_R5_LOCKED`  
**R4 Status**: `HISTORICAL_EXTERNALLY_TIMESTAMPED_UNEXECUTABLE`  
**Preregistration Commitment Disposition**: `ACTIVE_CANDIDATE_FOR_EXTERNAL_TIMESTAMP`  
**Primary Test**: `PAIRED_TASK_MEAN_T_ONE_SIDED_GREATER`  
**Target Sample Size**: `TARGET_N = 101` (Computed Power = `0.802493`)  
**Task Frame**: `FROZEN_TASK_CATALOG_SNAPSHOT_R3` (5,925 tasks)  
**Dataset Graph Frame**: `FROZEN_DATASET_GRAPH_FRAME_R5` (24,400 vertices)  
**Materialization Classification**: 24,399 `MATERIALIZABLE_VERIFIED`, 4 `UNMATERIALIZABLE_NO_DATA_FILE`  
**Excluded DIDs**: `[23411, 40510, 40521, 40748]` (Canonical RFC 8785 Digest: `30163351ecae97340b1ee28a383bbd74268e367fc9b03657cb212e3e56a4276d`)  
**Hard-Edge Lineage Rules**: E1 through E6 evaluated over $U_{\text{R5}}$  
**Exposed Families in Conflict Graph**: `YES` (Retention Invariant)  
**E2 Raw Identity**: `SHA256_DOWNLOADED_BYTES_ONLY`  
**Exact Token Context Budget**: $\le 6,144$ tokens (6143 $\to$ Admissible, 6144 $\to$ Admissible, 6145 $\to$ Fallback)  
**Feature Count Shortcut (`feat <= 140`)**: `STRICTLY_PROHIBITED`  
**PRE3 Execution Ordering**: 16-Step Immutable Fail-Fast Sequence  
**Post-Failure Diagnostic Policy**: `PROVISIONAL_POST_FAILURE_DIAGNOSTIC_ONLY` (Zero Scientific Authority)  
**Failed PRE3 Numbers (715 / 920)**: `NON_AUTHORITATIVE_HISTORICAL_DIAGNOSTIC_ONLY`  
**Successor Experiment ID at B0**: `UNASSIGNED`  
**Successor Experiment ID Derivation**: Deterministic post-B0 rule `specification_hash(final_B1_execution_specification)`  
**Production Source Modifications**: `0`  
**Root Attestation Required**: `NO`  
**Next Step Started**: `NO`  
**Stop Marker**: `WAITING_FOR_R5_HUMAN_REVIEW_BEFORE_EXTERNAL_TIMESTAMP`  

---

## 1. Executive Summary & Forensic Lineage

Step `G6-SUCCESSOR-PRE2-R5` accomplishes the versioned prospective scientific preregistration repair for the Vixana V6 confirmatory study following forensic audit `G6-SUCCESSOR-PRE3-HR1`.

In `G6-SUCCESSOR-PRE3-HR1`, forensic reconciliation proved that timestamped candidate `PRE2-R4` was mathematically unexecutable as frozen because:
1. R4 defined the graph universe $U$ as all 24,404 datasets upload date $\le$ `2026-09-28T00:00:00Z` regardless of status.
2. R4 mandated **100.0% fingerprint coverage with 0.0% allowance and zero exceptions**.
3. Exactly four catalog records ([`23411`](file:///home/shady/Vixana-V6-science/backend/outputs/successor_preparation/successor_pre2/successor_dataset_catalog_snapshot_r4.json), [`40510`](file:///home/shady/Vixana-V6-science/backend/outputs/successor_preparation/successor_pre2/successor_dataset_catalog_snapshot_r4.json), [`40521`](file:///home/shady/Vixana-V6-science/backend/outputs/successor_preparation/successor_pre2/successor_dataset_catalog_snapshot_r4.json), [`40748`](file:///home/shady/Vixana-V6-science/backend/outputs/successor_preparation/successor_pre2/successor_dataset_catalog_snapshot_r4.json)) have `file_id: null` and return `HTTP 412 CODE 113: Could not find data file record` on OpenML, with no raw bytes existing locally or in historical archives.
4. The failed PRE3 execution improperly continued downstream, omitted global conflict closure, and applied an unapproved heuristic shortcut (`feat <= 140`) to report invalid provisional numbers (`715` families).

`PRE2-R5` repairs these issues with zero scientific drift:
- It freezes an immutable materialization eligibility snapshot ([`successor_materialization_snapshot_r5.json`](file:///home/shady/Vixana-V6-science/backend/outputs/successor_preparation/successor_pre2/successor_materialization_snapshot_r5.json)), defining $U_{\text{R5}}$ as exactly 24,400 vertices (24,399 materializable OpenML datasets + 1 exposure vertex `did: 0`), while mechanically excluding the 4 phantom catalog records.
- It strictly prohibits the `feat <= 140` shortcut and binds `MODEL_ADMISSIBLE` to the exact frozen Qwen tokenizer context projection.
- It locks a 16-step fail-fast execution order with post-failure diagnostic isolation.
- It binds post-B0 experiment ID derivation to `specification_hash(...)` via [`experiment_ledger.py`](file:///home/shady/Vixana-V6-science/backend/accuracy/experiment_ledger.py).
- It formally invalidates all numbers reported during failed R4 PRE3.

---

## 2. Complete Historical Rejection Lineage

All prior candidates remain byte-for-byte preserved as historical immutable records:

1. **`PRE2 v1`** (`1e98486951394f4393727d8ce8fcd181ab84e2739ab1570316216a35260f51e2`):
   - Disposition: `REJECTED_PRE_TIMESTAMP_DRAFT`
   - Rejection Step: `G6-SUCCESSOR-PRE2-HR1`
   - Reason: `EFFECT_SCALE_PROTOCOL_DEVIATION` (bound max-denominator formula rather than V1).
   - External Timestamp: `NEVER`.
2. **`PRE2-R1`** (`60079b3df80f196359796f3e2e2bd2ccbfab9866c554d5386846090afd1bb651`):
   - Disposition: `REJECTED_PRE_TIMESTAMP_DRAFT`
   - Rejection Step: `G6-SUCCESSOR-PRE2-R1-HR1`
   - Reason: `FAMILY_GRAPH_PROTOCOL_DEVIATION` (runtime-discovered non-transitive E5 overlap check).
   - External Timestamp: `NEVER`.
3. **`PRE2-R2`** (`444723b73ad3a8966f7a672eaef0aea9f779e660339847f357317464f4f074fc`):
   - Disposition: `REJECTED_PRE_TIMESTAMP_DRAFT`
   - Rejection Step: `G6-SUCCESSOR-PRE2-R2-HR1`
   - Reason: `TASK_FRAME_AND_EXPOSURE_CONFLICT_PROPAGATION_DEFECT` (unclosed task frame and omission of exposed families from conflict graph).
   - External Timestamp: `NEVER`.
4. **`PRE2-R3`** (`d6f8a91147d7633d141c0ec2f7c8eb59d330e8d13596334d273f16c83c79b0a4`):
   - Disposition: `REJECTED_PRE_TIMESTAMP_DRAFT`
   - Rejection Step: `G6-SUCCESSOR-PRE2-R3-HR1`
   - Reason: `PRE2_R3_DATASET_FRAME_PROTOCOL_DEVIATION` (unclosed dataset frame and live OpenML status drift vulnerability).
   - External Timestamp: `NEVER`.
5. **`PRE2-R4`** (`37aa76d9d61f8fa6efd18727df3ce3b5d2850ea68dedb571cec87dc3cee77720`):
   - Disposition: `TIMESTAMPED_R4_GRAPH_REALIZATION_IMPOSSIBLE`
   - Rejection Step: `G6-SUCCESSOR-PRE3-HR1`
   - Reason: Four OpenML catalog records (`23411, 40510, 40521, 40748`) lack physical data files on OpenML while R4 required 100% fingerprint coverage with zero exceptions. Byte-for-byte preserved as historical externally timestamped commitment.
   - External Timestamp: `BITCOIN_BLOCK_969030` (`2026-09-28T18:14:20Z` UTC).
6. **`PRE2-R5`** (`8e183d6dd69f186f8d13df82545561cb3e1327f3917ec7394eb258d8a851a482`):
   - Disposition: `ACTIVE_CANDIDATE_FOR_EXTERNAL_TIMESTAMP`
   - Status: `SUCCESSOR_PROSPECTIVE_SCIENTIFIC_DESIGN_R5_LOCKED`.

---

## 3. Four Core R5 Protocol Repairs

### Repair 1: Executable Graph Universe ($U_{\text{R5}} = 24,400$)
- In [`successor_materialization_snapshot_r5.json`](file:///home/shady/Vixana-V6-science/backend/outputs/successor_preparation/successor_pre2/successor_materialization_snapshot_r5.json), all 24,403 datasets in the frozen R4 catalog snapshot are mechanically classified without inspecting task counts, candidate counts, or predictive outcomes:
  - `24,399` datasets have declared OpenML file IDs $\implies$ `MATERIALIZABLE_VERIFIED`.
  - `4` datasets have `file_id: null` and return `HTTP 412 CODE 113` $\implies$ `UNMATERIALIZABLE_NO_DATA_FILE` (`NO_OPENML_DATA_FILE_RECORD`).
- The 4 excluded DIDs are explicitly committed: `[23411, 40510, 40521, 40748]`.
- $U_{\text{R5}}$ is defined as:
  $$U_{\text{R5}} = \text{OpenML Materializable Verified } (24,399) \cup \text{Exposure-Only Vertex } (did=0) = \mathbf{24,400 \text{ vertices}}$$
- 100.0% fingerprint coverage with 0.0% allowance is strictly enforced over $U_{\text{R5}}$.
- Future live OpenML changes (reappearance of files, status drift) cannot alter $U_{\text{R5}}$.

### Repair 2: Exact `MODEL_ADMISSIBLE` Binding & Shortcut Prohibition
- In [`successor_primary_estimand_r5.json`](file:///home/shady/Vixana-V6-science/backend/outputs/successor_preparation/successor_pre2/successor_primary_estimand_r5.json) and [`successor_selection_algorithm_r5.json`](file:///home/shady/Vixana-V6-science/backend/outputs/successor_preparation/successor_pre2/successor_selection_algorithm_r5.json):
  - Admissibility is strictly bound to the exact context projection: [`build_feature_identity_map`](file:///home/shady/Vixana-V6-science/backend/automl/v6/successor_context_projection.py), [`build_initial_arm3_prompt`](file:///home/shady/Vixana-V6-science/backend/automl/v6/successor_context_projection.py), and [`count_prompt_tokens`](file:///home/shady/Vixana-V6-science/backend/automl/v6/tier_c_campaign.py) using the frozen Qwen tokenizer.
  - Context boundaries: $6143 \le 6144 \implies \text{ADMISSIBLE}$; $6144 \le 6144 \implies \text{ADMISSIBLE}$; $6145 > 6144 \implies \text{FALLBACK}$.
  - Heuristic proxies (such as `feature_count <= 140`) and estimated token counts are **strictly prohibited as scientific admissibility tests**.

### Repair 3: Strict 16-Step Fail-Fast Ordering & Diagnostic Isolation
- In [`successor_selection_algorithm_r5.json`](file:///home/shady/Vixana-V6-science/backend/outputs/successor_preparation/successor_pre2/successor_selection_algorithm_r5.json), execution ordering is frozen into 16 linear phases:
  1. B0 Timestamp Readback
  2. Materialization Snapshot Readback
  3. Graph Universe $U_{\text{R5}}$ Enumeration
  4. 100% Fingerprint Coverage & Canonical Multi-Set Materialization
  5. E1–E6 Hard Lineage Graph Construction
  6. Global Hard Component Closure (Dual Traversal with Bit-Identical Partition Invariance)
  7. Whole-Family Development Exposure Propagation
  8. Cross-Family Exact-Row Conflict Graph Construction
  9. Conflict Component Closure & Quarantine
  10. Candidate Task 14-Rule Metadata Filtering
  11. Exact `MODEL_ADMISSIBLE` Context Projection (Tokens $\le 6,144$)
  12. Ascending Task Rank Selection (Max 1 Task per Family)
  13. Power Gate ($N \ge 101$)
  14. Ascending Family Rank Hash Sorting
  15. Top $N=101$ Roster Selection
  16. B1 Prospective Roster Seal & Specification Minting
- Fail-Closed Policy: If any phase halts, **no subsequent scientific computation may continue**. Any diagnostic generated post-failure must be designated `PROVISIONAL_POST_FAILURE_DIAGNOSTIC_ONLY` with zero scientific authority.

### Repair 4: Post-B0 Deterministic Experiment ID Governance
- In [`successor_experiment_identity_governance_r5.json`](file:///home/shady/Vixana-V6-science/backend/outputs/successor_preparation/successor_pre2/successor_experiment_identity_governance_r5.json):
  - `SUCCESSOR_EXPERIMENT_ID` remains `UNASSIGNED` at B0.
  - Assigned atomically upon B1 Roster Seal using the authoritative formula:
    $$\text{experiment\_id} = \text{specification\_hash}(\text{final\_B1\_execution\_specification})$$
    in accordance with [`backend/accuracy/experiment_ledger.py:157`](file:///home/shady/Vixana-V6-science/backend/accuracy/experiment_ledger.py#L157).
  - Experiment ID cannot alter sampling frame $U_{\text{R5}}$, graph edges, task eligibility, ranking, roster selection, or statistical hypotheses.

---

## 4. Preservation of Non-Negotiable Scientific Core

All core scientific parameters remain 100% identical to the original protocol:
- **Primary Estimand**: Unweighted mean Arm3 - Arm2 effect across eligible, unexposed, row-disjoint OpenML dataset families.
- **Scoring Metric**: Binary Log Loss (probabilities clipped to $[10^{-15}, 1 - 10^{-15}]$).
- **Effect Scale**: `SYMMETRIC_RELATIVE_EFFECT/v1` (canonical digest `a7ca4fdfe5b6d8650853b01930dc6f4aa297d1c48f6e05c31eb605b8e8ddd7d4`, builder identity `072210057cc76a0a617b9b2d26da3d4e829c4c8084014f6cd93dbb901c521076`).
- **Statistical Test**: Paired Student's t-test over unweighted task effects ($\alpha = 0.05$, tail = `ONE_SIDED`, alternative = `GREATER`, $H_0: \mu \le 0, H_1: \mu > 0$).
- **Planning Parameters**: Target $N=101$, planning $\delta = 0.05$, planning $\text{SD} = 0.20$, power $= 0.802493$.
- **No Floor Rescue & No Complete-Case Rescue**: Under-enrollment terminates execution unconditionally.
- **Mechanism Parity**: Projection digest `e81935912001f0916cb2f0e53ad808f8fcba3239eae1118adde382b95b4bd878` bit-identical to S24C-R3.
- **Ranking Domains**: `VIXANA_PROSPECTIVE_FAMILY_RANK_V1` and `VIXANA_PROSPECTIVE_TASK_RANK_V1`.
- **Runtime Enforcements**: Source tree hash `89ecc1b1cd5fdd05c96e375c9694c7daf600286faee1891cb5af5b383c5743ae` and atomic token consumption.

---

## 5. Subordinate Specification Manifest R5 & H_PREREG_R5

The subordinate manifest [`successor_prereg_subordinate_manifest_r5.json`](file:///home/shady/Vixana-V6-science/backend/outputs/successor_preparation/successor_pre2/successor_prereg_subordinate_manifest_r5.json) binds all 27 substantive specifications:

| File Name | Canonical RFC 8785 SHA-256 |
|---|---|
| `lineage_overrides_r5.json` | `f3fe5257ef518c7bc786659c0f99d94944d18fa2f59fa041bb6232599764fe09` |
| `s24c_r3_mechanism_projection_r5_readback.json` | `5b66d6d4ae015822384f938f36c5ffae9024c08408f6d7d7b0a70f5e7c050dfb` |
| `successor_canonical_row_identity_r5.json` | `f94eaeeafb642eb6634731ea150c90d565ae3c063cfba839cc19d55aa6b5fe66` |
| `successor_dataset_catalog_capture_plan_r5.json` | `417743d577ca226d9c792946beba0dff381c1c18e1efd630d95079a4a7536d4a` |
| `successor_dataset_catalog_membership_r5.json` | `5c8e030a84f50125da0bb8fe1cb348ae6677f52472b53589bfb563cb9ef73144` |
| `successor_dataset_catalog_snapshot_r4.json` | `a0ae9e94ea08a08629f008aa151004980b01af35bacf6574947b9767d6d607f3` |
| `successor_dataset_graph_frame_membership_r5.json` | `99ac35018be258b322f96588b5bd2987160dfe3d088d777dc5a387871dc88d71` |
| `successor_dataset_raw_response_manifest_r5.json` | `77e5d8ecf2b23bb2c49c7aa318ee46e6a12ebf49e4ae0a4242633cb27f8d55ff` |
| `successor_development_conformance_r5.json` | `5589e472251390ea0dfb8ef6c90fa140b080ba69680ee1110e53a2ebaaae2a67` |
| `successor_experiment_identity_governance_r5.json` | `be291ce30bc3e5ffb6c0efd6428fa6d2eec4c979bf3da4a2a11bdf253139ce6d` |
| `successor_family_definition_r5.json` | `f59992f0260461ae49282362b1a9ec4ae9c4701dd925a589aa81f21dbfc15a45` |
| `successor_graph_universe_r5.json` | `d7ea2d46e3e55127813a48e7f10e42d76508930b208eb6dc71aa5a3baaa5cf86` |
| `successor_information_barrier_r5.json` | `51c5b8e99990fb1b6faee679659b9736398f5a6b052174249a5538e12fceb7d3` |
| `successor_materialization_manifest_r5.json` | `df0031a0e5b721e06fa531481b7e63ef5084931a3fb1d0b30ef17cb831fbb0eb` |
| `successor_materialization_snapshot_r5.json` | `11b17b3a77709f4aed9bfc20ec67f5b76ebecbc6478c464105ff955c61d6c10f` |
| `successor_mechanism_identity_schema_r5.json` | `a1df8a9a8fefb0f7d54b4238714eb64019ba2263b6a22c4c816008b8b0e77d24` |
| `successor_openml_semantics_readback_r5.json` | `141b24d7778b40810776997d9fc89c9e83ec9c504daee69d273a216fcb3a8863` |
| `successor_operational_canary_protocol_r5.json` | `5c9b68a6142c13ecb34a1796be4b840eb1db7464d8583fb90f6b5921820ddfe6` |
| `successor_overlap_conflict_policy_r5.json` | `2e4fa71109000a6e30064d6eb2be1508a8f15d2a33f572cf900aa161eb3a71b8` |
| `successor_power_plan_r5.json` | `0299f1fa20f1ec37ea8a478142ce144b6ae59359e1fe3c647b0e50f5317be971` |
| `successor_pre2_r5_lineage.json` | `37803a6bc1e4dd95c02bfb2649a4059a4d2bca7e8c31f4784a9ee43bf7e57375` |
| `successor_primary_estimand_r5.json` | `c8742ca7140f7b0e1765fbfa884784ca3b562e847c23432b03657ff170949a62` |
| `successor_runtime_enforcement_requirements_r5.json` | `1ce2d8cb5d52e3e1ba32c3247d515a81ca2996c56855dd489fa59a930773d4ee` |
| `successor_scientific_decisions_r5.json` | `b999db495c6c0395cb2e1e405f66a815a51da034fc487eb23eb64f52631a0e1c` |
| `successor_selection_algorithm_r5.json` | `4859ca0821217e5a88c7f21e7fc40fef19fb9d0fe8e734bc14995c69cc8fae92` |
| `successor_statistical_protocol_r5.json` | `432b9bca935e40733d3e6955a5b172a6b22c070c793ba3ea2197607a974bceba` |
| `successor_task_catalog_binding_r5.json` | `4c0ae3d12d4a5293237147b0a7ddf3fbebb4e2d37c353d7f0fa9e7bdf512b9a7` |

- **Subordinate Manifest Merkle Root (RFC 8785)**:
  $$\mathbf{7d2a2231b179eb5346ea233b47a6e420bf58644fc60a69ab5b31805cb866a93e}$$

- **Preregistration Commitment Hash ($H_{\text{PREREG\_R5}}$)**:
  $$\mathbf{H\_PREREG\_R5 = 8e183d6dd69f186f8d13df82545561cb3e1327f3917ec7394eb258d8a851a482}$$

- **Preimage File**:
  [`backend/outputs/successor_preparation/successor_pre2_r5_timestamp/h_prereg_r5_preimage.json`](file:///home/shady/Vixana-V6-science/backend/outputs/successor_preparation/successor_pre2_r5_timestamp/h_prereg_r5_preimage.json)  
  Preimage raw SHA-256 = `8e183d6dd69f186f8d13df82545561cb3e1327f3917ec7394eb258d8a851a482` (100% bit-exact match).

---

## 6. Conformance & Acceptance Matrix Verification

- **Development Conformance Suite** ([`successor_development_conformance_r5.json`](file:///home/shady/Vixana-V6-science/backend/outputs/successor_preparation/successor_pre2/successor_development_conformance_r5.json)):
  - Total Fixtures: 36
  - Passed Fixtures: 36
  - Failed Fixtures: 0
  - Conformance Status: `ALL_FIXTURES_PASSED`
  - Automated Suite: [`tests/v6/test_gate6_successor_pre2_r5_conformance.py`](file:///home/shady/Vixana-V6-science/tests/v6/test_gate6_successor_pre2_r5_conformance.py) (9/9 tests passed in 1.28s).
- **Acceptance Matrix** ([`successor_pre2_r5_acceptance_matrix.json`](file:///home/shady/Vixana-V6-science/backend/outputs/successor_preparation/successor_pre2/successor_pre2_r5_acceptance_matrix.json)):
  - Total Criteria: 80
  - Passed Criteria: 80
  - Failed Criteria: 0
  - Verdict: `ALL_80_CRITERIA_PASSED`

---

## 7. Required Invariant & Side-Effect Confirmation

```text
PREDICTIVE_OUTCOMES_INSPECTED:        0
MODEL_SENDS:                          0
LEARNER_FITS:                         0
TASK_EFFECT_EVIDENCE_EVALUATED:       0
CONFIRMATORY_EVALUATOR_INVOCATIONS:   0
OPERATIONAL_CANARY_RUNS:              0
ROOT_ATTESTATIONS:                    0
EXECUTION_COMMITMENTS_MINTED:         0
CONFIRMATORY_AUTHORITY_TOKENS:        0
CUSTODY_MANIFESTS_CREATED:            0
PRODUCTION_SOURCE_MODIFICATIONS:      0
ROSTER_SELECTED:                      NO
PRE3_STARTED:                         NO
R4_HISTORICAL_ARTIFACTS_UNCHANGED:    YES (100% bit-exact, Merkle root & OTS proof intact)
```
