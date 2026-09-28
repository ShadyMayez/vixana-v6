# G6-SUCCESSOR-PRE2-R1: Versioned Successor Prospective Scientific Design Correction

**Step Identifier**: `G6-SUCCESSOR-PRE2-R1`  
**Classification**: `SUCCESSOR_PROSPECTIVE_SCIENTIFIC_DESIGN_R1_LOCKED`  
**Execution Mode**: `VERSIONED PRE-TIMESTAMP SCIENTIFIC CORRECTION`  
**Canonical Pre-Registration Hash ($H_{prereg, R1}$)**: `60079b3df80f196359796f3e2e2bd2ccbfab9866c554d5386846090afd1bb651`  
**Hash Preimage Specification**: `SHA256(RFC8785(preregistration_commit_payload))` (Explicit & Unambiguous)  
**Subordinate Manifest Digest (Merkle Root)**: `e8e5f17a63e68f71120b9b82495763da29b2065cbf3abde6a3a1657a2b9afb87`  
**Parent Draft**: `G6-SUCCESSOR-PRE2 (v1)` (`1e98486951394f4393727d8ce8fcd181ab84e2739ab1570316216a35260f51e2` — `REJECTED_PRE_TIMESTAMP_DRAFT`)  
**Current Qualified Runtime Source Identity**: `89ecc1b1cd5fdd05c96e375c9694c7daf600286faee1891cb5af5b383c5743ae` (90 production files, 0 modifications)  
**Historical Closed Experiment**: `S24C-R3` (`S24C_R3_CLOSED_UNEXECUTED_CUSTODY_CONFLICT`, sealed, 0 executions)  
**Successor Experiment Identifier**: `UNASSIGNED`  
**Primary Estimand**: `MODEL_ADMISSIBLE_ARM3_MINUS_ARM2` (token context ceiling $\le 6,144$ inclusive)  
**Authoritative Effect Scale**: `SYMMETRIC_RELATIVE_EFFECT/v1` (Restored to $2(i - c) / (i + c)$, range $[-2.0, +2.0]$, zero-safe, no epsilon)  
**Planning Parameters**: $\delta = 0.05$ (on V1 scale), $\sigma = 0.20$, $\alpha = 0.05$, Target Power $= 0.80$  
**Minimum Confirmatory Sample Size**: $N = 101$ independent admissible dataset families  
**Floor Rescue Policy**: Strictly Forbidden (No $N=58$ floor rescue; $<101$ families $\implies$ `HARD_STOP`)  
**Selection Algorithm**: Seedless Deterministic Domain-Separated Hash Ranking  
**Sampling Frame Cutoff**: `2026-09-28T00:00:00Z`  
**Mechanism Projection Parity**: `e81935912001f0916cb2f0e53ad808f8fcba3239eae1118adde382b95b4bd878` (Exact Match with S24C-R3)  
**External Timestamp Status**: `PENDING_EXTERNAL_TIMESTAMP` (Not executed)  
**Stop Marker**: `WAITING_FOR_EXTERNAL_PREREG_TIMESTAMP`  

---

## 1. Executive Summary & Lineage of Rejected PRE2 v1 Draft

Following the forensic findings of `G6-SUCCESSOR-PRE2-HR2`, this step formally creates the **corrected, versioned prospective pre-registration design lock (`PRE2-R1`)** prior to any public external timestamping.

### Formal Lineage Disposition
- **Rejected Parent Draft**: `G6-SUCCESSOR-PRE2 (v1)`
- **Parent Hash ($H_{\text{prereg, v1}}$)**: `1e98486951394f4393727d8ce8fcd181ab84e2739ab1570316216a35260f51e2`
- **Parent Status**: `REJECTED_PRE_TIMESTAMP_DRAFT`
- **External Timestamp Performed on v1**: **`NO`**
- **Rejection Reason**: `EFFECT_SCALE_PROTOCOL_DEVIATION`
- **Forensic Diagnosis**: PRE2 v1 bound an incorrect max-denominator formula with an artificial $10^{-15}$ epsilon while labeling it `SYMMETRIC_RELATIVE_EFFECT/v1`. The true frozen and executable contract is $2(i - c) / (i + c)$ with domain $[-2.0, +2.0]$, exact zero-zero handling, and no epsilon. Furthermore, substantive subordinate specifications lacked cryptographic Merkle binding.
- **Preservation Policy**: All PRE2 v1 artifacts (`*_v1.json`) and HR1/HR2 forensic reviews are preserved untouched on disk as historical audit evidence.

---

## 2. Restoration of Authoritative `SYMMETRIC_RELATIVE_EFFECT/v1`

The pre-registration protocol has been restored to the exact authoritative contract defined in [`backend/outputs/protocol/effect_scale_diagnostic_policy.json`](file:///home/shady/Vixana%20V6/backend/outputs/protocol/effect_scale_diagnostic_policy.json) and executed in [`backend/automl/v6/gate6_statistics.py:840-851`](file:///home/shady/Vixana%20V6/backend/automl/v6/gate6_statistics.py#L840).

### Mathematical Definition
For a loss metric such as Binary Log Loss where lower is better (`FAVOR_LOWER` / `MINIMIZE`), the paired task effect comparing incumbent $i$ (control, Arm 2) and challenger $c$ (treatment, Arm 3) is:

$$\text{Effect} = \begin{cases} 0.0 & \text{if } c = 0.0 \text{ and } i = 0.0 \\[6pt] 2.0 \times \dfrac{i - c}{i + c} & \text{otherwise} \end{cases}$$

- **Bounded Domain**: $[-2.0, +2.0]$
- **Epsilon Policy**: `NO_EPSILON_ADDED` (Invariance Rule 2; no arbitrary epsilon denominator)
- **Clipping Policy**: `NO_CLIPPING_APPLIED` to the effect scale (probability clipping remains inside the log-loss metric scorer only)
- **Zero Handling**: `EXACT_ZERO_ZERO_BRANCH`
- **Policy Canonical Digest**: `a7ca4fdfe5b6d8650853b01930dc6f4aa297d1c48f6e05c31eb605b8e8ddd7d4`
- **Policy Raw SHA-256**: `fe44c94e283c8465b9219fa2db6bcc527daccaa8966ed104ca4d43bd1aba872a`
- **TaskEffectBuilder Implementation Digest**: `072210057cc76a0a617b9b2d26da3d4e829c4c8084014f6cd93dbb901c521076`

### Deterministic Test Vectors Verified
- Case A ($i=0.20, c=0.10$): $2(0.10)/0.30 = +0.666667$ (**PASS**)
- Case B ($i=0.10, c=0.20$): $2(-0.10)/0.30 = -0.666667$ (**PASS**)
- Case C ($i=0.10, c=0.10$): $0.000000$ (**PASS**)
- Case D ($i=1.00, c=0.00$): $2(1.00)/1.00 = +2.000000$ (**PASS**)
- Case E ($i=0.00, c=1.00$): $2(-1.00)/1.00 = -2.000000$ (**PASS**)
- Case F ($i=0.00, c=0.00$): $0.000000$ (**PASS**)
- Case G ($i=10^{-20}, c=2\times 10^{-20}$): $2(-10^{-20})/(3\times 10^{-20}) = -0.666667$ (**PASS**)

---

## 3. Cryptographically Bound Pre-Registration Architecture ($H_{\text{prereg, R1}}$)

To eliminate any ambiguity between wrapper metadata and hash preimage, PRE2-R1 establishes a **first-class preimage contract**:

```text
H_PREREG_R1 = SHA256( RFC8785_CANONICAL_JSON( preregistration_commit_payload ) )
```

- **The Payload**: Contains all substantive scientific and governance commitments, inlined parameter dictionaries, the Merkle root digest of all substantive specification files, and zero runtime/timestamp/wrapper noise.
- **Minted Hash**: `60079b3df80f196359796f3e2e2bd2ccbfab9866c554d5386846090afd1bb651`
- **Subordinate Merkle Root**: `e8e5f17a63e68f71120b9b82495763da29b2065cbf3abde6a3a1657a2b9afb87`

### Subordinate Specification Manifest (Merkle Binding)

| Artifact Role | Filename | Canonical RFC 8785 Digest | Raw SHA-256 | Binding Status |
|---|---|---|---|---|
| `primary_estimand` | [`successor_primary_estimand_r1.json`](file:///home/shady/Vixana%20V6/backend/outputs/successor_preparation/successor_pre2/successor_primary_estimand_r1.json) | `6d0ea320afbae334...` | `70517e7a17bd5a6b...` | **FULLY_BOUND_BY_DIGEST** |
| `power_plan` | [`successor_power_plan_r1.json`](file:///home/shady/Vixana%20V6/backend/outputs/successor_preparation/successor_pre2/successor_power_plan_r1.json) | `6c4bd7c5870c05cd...` | `bb85a0543bc2ffa8...` | **FULLY_BOUND_BY_DIGEST** |
| `family_definition` | [`successor_family_definition_r1.json`](file:///home/shady/Vixana%20V6/backend/outputs/successor_preparation/successor_pre2/successor_family_definition_r1.json) | `9b7d6cf1a5cb5543...` | `c62b132fee14dee4...` | **FULLY_BOUND_BY_DIGEST** |
| `selection_algorithm` | [`successor_selection_algorithm_r1.json`](file:///home/shady/Vixana%20V6/backend/outputs/successor_preparation/successor_pre2/successor_selection_algorithm_r1.json) | `d68dcfe0c9d63388...` | `5a37bb9bf485f122...` | **FULLY_BOUND_BY_DIGEST** |
| `information_barrier` | [`successor_information_barrier_r1.json`](file:///home/shady/Vixana%20V6/backend/outputs/successor_preparation/successor_pre2/successor_information_barrier_r1.json) | `5f8cf8b40fe0f68c...` | `16ad649704ef9ac3...` | **FULLY_BOUND_BY_DIGEST** |
| `statistical_protocol` | [`successor_statistical_protocol_r1.json`](file:///home/shady/Vixana%20V6/backend/outputs/successor_preparation/successor_pre2/successor_statistical_protocol_r1.json) | `b66d1a8e537222d6...` | `4114351f2a3aa6f6...` | **FULLY_BOUND_BY_DIGEST** |
| `mechanism_identity_schema` | [`successor_mechanism_identity_schema_r1.json`](file:///home/shady/Vixana%20V6/backend/outputs/successor_preparation/successor_pre2/successor_mechanism_identity_schema_r1.json) | `0c635327b635177d...` | `84e4982f039033d3...` | **FULLY_BOUND_BY_DIGEST** |
| `mechanism_projection_readback` | [`s24c_r3_mechanism_projection_r1_readback.json`](file:///home/shady/Vixana%20V6/backend/outputs/successor_preparation/successor_pre2/s24c_r3_mechanism_projection_r1_readback.json) | `1f33fe06e2bc9492...` | `a8eae3fcf8251dd8...` | **FULLY_BOUND_BY_DIGEST** |
| `operational_canary_protocol` | [`successor_operational_canary_protocol_r1.json`](file:///home/shady/Vixana%20V6/backend/outputs/successor_preparation/successor_pre2/successor_operational_canary_protocol_r1.json) | `73bfdf26639d78e8...` | `7dde935ea74d559d...` | **FULLY_BOUND_BY_DIGEST** |
| `runtime_enforcement_requirements` | [`successor_runtime_enforcement_requirements_r1.json`](file:///home/shady/Vixana%20V6/backend/outputs/successor_preparation/successor_pre2/successor_runtime_enforcement_requirements_r1.json) | `7acf8cc9f9368e65...` | `286e55bc3d49983e...` | **FULLY_BOUND_BY_DIGEST** |
| `scientific_decisions_ledger` | [`successor_scientific_decisions_r1.json`](file:///home/shady/Vixana%20V6/backend/outputs/successor_preparation/successor_pre2/successor_scientific_decisions_r1.json) | `36fc7eba5d3a0eee...` | `59676ec473aa939b...` | **FULLY_BOUND_BY_DIGEST** |
| `lineage_record` | [`successor_pre2_r1_lineage.json`](file:///home/shady/Vixana%20V6/backend/outputs/successor_preparation/successor_pre2/successor_pre2_r1_lineage.json) | `d2a8df8ccdc5982b...` | `46b4a935994d0302...` | **FULLY_BOUND_BY_DIGEST** |

> [!NOTE] Complete Cryptographic Binding
> 100% of substantive scientific and governance specifications are now cryptographically committed via Merkle digest. Zero substantive specifications remain uncommitted.

---

## 4. Re-Bound Power Plan & Sample Size Guarantee

The confirmatory power plan has been explicitly re-bound to `SYMMETRIC_RELATIVE_EFFECT/v1`:
- **Planning Target Effect**: $\delta = 0.05$ (representing $2(i - c)/(i + c) = 0.05$, or $\sim 4.9\%$ relative loss reduction)
- **Planning Standard Deviation**: $\sigma = 0.20$
- **Significance Level**: $\alpha = 0.05$ (one-sided superiority paired $t$-test)
- **Sample Size**: $N = 101$ independent admissible dataset families
- **Power**: Noncentral-$t$ evaluation yields $\mathbf{0.802493} \ge 80.0\%$
- **$N=58$ Floor Rescue**: **STRICTLY FORBIDDEN**. Under $\sigma=0.20$, $N=58$ achieves only $59.3\%$ power. If fewer than 101 independent eligible admissible families survive preflight, execution **hard stops** immediately.

---

## 5. Frozen Supportive Analyses Specifications

To prevent post-hoc researcher degrees of freedom, the 4 authorized supportive analyses have been completely frozen with their exact mathematical and algorithmic procedures in [`successor_statistical_protocol_r1.json`](file:///home/shady/Vixana%20V6/backend/outputs/successor_preparation/successor_pre2/successor_statistical_protocol_r1.json):

1. **`SA_01_RAW_LOG_LOSS_DIFF` (Native Log Loss Difference)**:
   - Task contrast: $d_j = L_j(\text{incumbent}) - L_j(\text{challenger})$.
   - Estimator: Unweighted sample mean $\bar{d} = \frac{1}{N} \sum d_j$ with Student-$t$ 95% two-sided confidence interval.
   - Role: Supportive diagnostic only.
2. **`SA_02_WILCOXON_SIGNED_RANK` (Paired Signed-Rank Test)**:
   - Precondition: Standard zero elimination on $E_j = 0$ ($N_r = \sum \mathbf{1}_{\{E_j \ne 0\}}$).
   - Ranking: Ascending order on $|E_j|$ with average ranks for ties.
   - Test statistic: $W = \sum_{E_j > 0} \text{Rank}(|E_j|)$ with continuity-corrected normal approximation for $N_r \ge 20$.
   - Role: Robustness check against heavy-tailed outliers.
3. **`SA_03_BOOTSTRAP_CI` (Percentile Bootstrap Interval)**:
   - Resample count: Exactly 10,000 bootstrap replicates.
   - Sampling unit: The paired dataset family task effect $E_j$, sampled with replacement.
   - Deterministic seed: `SHA256('VIXANA_BOOTSTRAP_PRIMARY_EFFECT_V1') mod (2^31 - 1) = 1782631526`.
   - Interval: Exact empirical quantiles at indices 250 (2.5%) and 9750 (97.5%).
   - Role: Distributional shape diagnostic.
4. **`SA_04_MEMORIZATION_SENSITIVITY` (Pretraining Exposure Diagnostic)**:
   - Covariates: $\log_{10}(\text{run count} + 1)$ at cutoff and dataset upload year.
   - Statistical tests: Spearman rank correlation $\rho_s$ and median-split subgroup analysis.
   - Firewall: Strictly exploratory; cannot alter roster or primary claim.
5. **Extreme-Denominator Sensitivity**: Strictly **DEFERRED** (no ad-hoc formula frozen).
6. **Unapproved Statistics**: Brier score, ROC-AUC, and Holm-Bonferroni are strictly **EXCLUDED**.

---

## 6. Preserved Valid Engineering & Scientific Invariants

- **Primary Estimand**: Arm 3 vs Arm 2 conditioned on exact model prompt admissibility.
- **Routing Boundary**: Frozen code traces in [`tier_c_campaign.py:1142`](file:///home/shady/Vixana%20V6/backend/automl/v6/tier_c_campaign.py#L1142) and [`successor_context_projection.py:145`](file:///home/shady/Vixana%20V6/backend/automl/v6/successor_context_projection.py#L145) reconfirmed: $6143 \le 6144$ and $6144 \le 6144 \implies$ `MODEL_ADMISSIBLE`; $6145 > 6144 \implies$ `FALLBACK_MODEL_CONTEXT_BUDGET`.
- **Sampling Frame Cutoff**: `2026-09-28T00:00:00Z` snapshot boundary. Zero complete frame enumerations executed.
- **Seedless Selection**: Domain-separated SHA-256 for families and tasks. Test vectors verified.
- **Family Isolation**: E1–E6 connected component rules, whole-family quarantine, max 1 task/family.
- **Mechanism Projection Parity**: Recomputed to `e81935912001f0916cb2f0e53ad808f8fcba3239eae1118adde382b95b4bd878` (exact match with S24C-R3). Mechanism schema canonical digest bound in commit.
- **Operational Canary**: Non-inferential safety gate on synthetic non-roster fixture, separate registry namespace, verified fail-closed before confirmatory commitment, S17B1 legacy quarantined.
- **Working Tree**: 0 production files modified; runtime `89ecc1b1...` intact across 90 files.

---

## 7. Final Acceptance Matrix (56 / 56 YES)

| # | Check / Invariant | Status | Forensic Evidence |
|---|---|---|---|
| 1 | PRE2 v1 preserved byte-identical? | **YES** | All *_v1.json files intact on disk. |
| 2 | rejected v1 hash recorded? | **YES** | 1e984869... recorded as REJECTED_PRE_TIMESTAMP_DRAFT in lineage. |
| 3 | no external timestamp occurred for v1? | **YES** | v1 was never externally timestamped. |
| 4 | R1 versioned namespace used? | **YES** | All new files created with _r1.json suffix and /2.0 schemas. |
| 5 | authoritative effect-scale artifact re-read? | **YES** | backend/outputs/protocol/effect_scale_diagnostic_policy.json. |
| 6 | effect-scale canonical digest exact? | **YES** | a7ca4fdfe5b6d8650853b01930dc6f4aa297d1c48f6e05c31eb605b8e8ddd7d4. |
| 7 | effect-scale raw SHA exact? | **YES** | fe44c94e283c8465b9219fa2db6bcc527daccaa8966ed104ca4d43bd1aba872a. |
| 8 | TaskEffectBuilder identity exact? | **YES** | 072210057cc76a0a617b9b2d26da3d4e829c4c8084014f6cd93dbb901c521076. |
| 9 | V1 formula exact? | **YES** | 2 * (i - c) / (i + c) [FAVOR_LOWER]. |
| 10 | no effect epsilon? | **YES** | NO_EPSILON_ADDED enforced; no 1e-15 in denominator. |
| 11 | zero-zero branch exact? | **YES** | if challenger == 0 and incumbent == 0: 0.0. |
| 12 | range [-2,+2] preserved? | **YES** | Bounded domain [-2.0, +2.0] encoded. |
| 13 | test vectors A-G pass? | **YES** | All 7 deterministic test vectors verified. |
| 14 | effect_scale_id explicitly bound? | **YES** | SYMMETRIC_RELATIVE_EFFECT/v1 bound in protocol and commit. |
| 15 | effect-scale artifact digest bound? | **YES** | a7ca4fdf... bound in commit payload. |
| 16 | builder digest bound? | **YES** | 07221005... bound in commit payload. |
| 17 | planning effect explicitly on V1 scale? | **YES** | delta=0.05 bound to SYMMETRIC_RELATIVE_EFFECT/v1. |
| 18 | practical threshold explicitly on V1 scale? | **YES** | threshold=0.05 bound to SYMMETRIC_RELATIVE_EFFECT/v1. |
| 19 | N101 power recomputed? | **YES** | Achieved power = 0.802493 (>= 0.80). |
| 20 | no floor rescue? | **YES** | Strictly forbidden; hard stop if <101 families survive. |
| 21 | four supportive analyses exactly defined? | **YES** | SA_01 to SA_04 algorithms completely frozen. |
| 22 | supportive analyses non-primary? | **YES** | Classified strictly as SUPPORTIVE_ONLY. |
| 23 | no Brier? | **YES** | Brier score excluded from R1. |
| 24 | no ROC-AUC? | **YES** | ROC-AUC excluded from R1. |
| 25 | no Holm correction? | **YES** | Holm-Bonferroni excluded from R1. |
| 26 | denominator sensitivity deferred? | **YES** | Explicitly DEFERRED. |
| 27 | mechanism schema cryptographically bound? | **YES** | Mechanism schema digest bound in commit payload. |
| 28 | mechanism parity recomputed? | **YES** | Recomputed against sealed S24C-R3 specification. |
| 29 | mechanism digest exact? | **YES** | e81935912001f0916cb2f0e53ad808f8fcba3239eae1118adde382b95b4bd878. |
| 30 | all substantive subordinate artifacts bound? | **YES** | Merkle manifest binds all 12 substantive R1 specifications. |
| 31 | no unbound scientific semantics? | **YES** | 0 substantive specifications unbound. |
| 32 | audit-only artifacts clearly separated? | **YES** | Acceptance matrix classified as AUDIT_ONLY_NOT_PART_OF_PREREG. |
| 33 | runtime enforcement requirements bound? | **YES** | Runner separation and receipt checks bound in payload. |
| 34 | canary remains non-inferential? | **YES** | Weight = 0, synthetic fixture, no TaskEffectEvidence. |
| 35 | separate canary registry bound as requirement? | **YES** | OPERATIONAL_CANARY_ISOLATED_NAMESPACE bound. |
| 36 | fail-closed canary receipt gate bound? | **YES** | Fail-closed check before ExecutionCommitment bound. |
| 37 | legacy canary unreachability requirement bound? | **YES** | S17B1 legacy canary quarantined. |
| 38 | exact 6144 routing retained? | **YES** | tokens <= 6144 => MODEL_ADMISSIBLE bound. |
| 39 | N=101 retained? | **YES** | N=101 locked in power plan and commit payload. |
| 40 | delta=.05 retained? | **YES** | delta=0.05 locked on V1 scale. |
| 41 | SD=.20 retained? | **YES** | sigma=0.20 locked in power plan. |
| 42 | target power=.80 retained? | **YES** | Target power = 0.80 locked. |
| 43 | seedless ranking retained? | **YES** | Domain-separated SHA-256 for family and task retained. |
| 44 | H_PREREG_R1 excluded from ranking? | **YES** | Hash does not enter ranking formulas. |
| 45 | frame cutoff retained? | **YES** | 2026-09-28T00:00:00Z locked. |
| 46 | no full frame enumeration? | **YES** | 0 full frame enumerations executed. |
| 47 | no roster selected? | **YES** | Confirmatory roster remains unselected. |
| 48 | new hash preimage unambiguous? | **YES** | preregistration_commit_payload is explicit authoritative preimage. |
| 49 | H_PREREG_R1 recomputes exactly? | **YES** | Matches SHA256(RFC8785(payload)) exactly. |
| 50 | H_PREREG_R1 differs from rejected v1? | **YES** | New hash 60079b3df80f1963... != 1e984869... |
| 51 | production source unchanged? | **YES** | git status shows 0 production files modified; runtime 89ecc1b1... intact. |
| 52 | no model requests? | **YES** | 0 model sends. |
| 53 | no fits? | **YES** | 0 learner fits. |
| 54 | no sudo/root attestation? | **YES** | 0 root attestations. |
| 55 | external timestamp still pending? | **YES** | external_timestamp_status = PENDING_EXTERNAL_TIMESTAMP. |
| 56 | next step not started? | **YES** | Clean halt at STOP_MARKER: WAITING_FOR_EXTERNAL_PREREG_TIMESTAMP. |

---

## 8. Final Status & Stop Marker

```text
STEP_STATUS: PASS
FINAL_CLASSIFICATION: SUCCESSOR_PROSPECTIVE_SCIENTIFIC_DESIGN_R1_LOCKED
PRE2_V1_DISPOSITION: REJECTED_PRE_TIMESTAMP_DRAFT
AUTHORITATIVE_EFFECT_SCALE: SYMMETRIC_RELATIVE_EFFECT/v1
AUTHORITATIVE_EFFECT_SCALE_DIGEST: a7ca4fdfe5b6d8650853b01930dc6f4aa297d1c48f6e05c31eb605b8e8ddd7d4
PLANNING_DELTA: 0.05
PLANNING_SD: 0.20
TARGET_POWER: 0.80
TARGET_N: 101
MECHANISM_IDENTITY: e81935912001f0916cb2f0e53ad808f8fcba3239eae1118adde382b95b4bd878
H_PREREG_R1: 60079b3df80f196359796f3e2e2bd2ccbfab9866c554d5386846090afd1bb651
H_PREREG_R1_VALID: YES
H_PREREG_EXTERNAL_TIMESTAMP_REQUIRED: YES
EXTERNAL_TIMESTAMP_COMPLETED: NO
FINAL_ROSTER_SELECTED: NO
SUCCESSOR_EXPERIMENT_ID: UNASSIGNED
PRODUCTION_SOURCE_MODIFICATIONS: 0
SUCCESSOR_IMPLEMENTATION_STARTED: NO
ROOT_ATTESTATION_REQUIRED: NO
NEXT_STEP_STARTED: NO
STOP_MARKER: WAITING_FOR_EXTERNAL_PREREG_TIMESTAMP
```