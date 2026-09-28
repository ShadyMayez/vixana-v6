# G6-SUCCESSOR-PRE2-HR2: Critical Effect-Scale Contract Reconciliation

**Step Identifier**: `G6-SUCCESSOR-PRE2-HR2`  
**Review Classification**: `PRE2_EFFECT_SCALE_PROTOCOL_DEVIATION` (Case B)  
**Execution Mode**: `STRICTLY READ-ONLY FORENSIC REVIEW`  
**Current H_PREREG**: `1e98486951394f4393727d8ce8fcd181ab84e2739ab1570316216a35260f51e2`  
**Current H_PREREG Valid for Timestamp**: **`NO`**  
**Current PRE2 v1 Disposition**: `REJECTED_PRE_TIMESTAMP_DRAFT`  
**Effect Scale Label Mismatch**: **`YES`**  
**PRE2-R1 Versioned Correction Required**: **`YES`**  
**Ready for External Timestamp**: **`NO`** (Strictly Blocked)  
**Current Qualified Runtime Source Identity**: `89ecc1b1cd5fdd05c96e375c9694c7daf600286faee1891cb5af5b383c5743ae` (90 production files, 0 modifications)  
**Production Source Code Modifications**: `0`  
**Successor Experiment Identifier**: `UNASSIGNED`  
**Final Roster Selection**: `NONE` (Deferred)  
**Stop Marker**: `READY_FOR_HUMAN_REVIEW`  

---

## 1. Executive Summary & Defect Discovery

During forensic human review of the pre-registration artifacts prior to public timestamping, a **substantive mathematical and contract defect** was identified inside the committed pre-registration protocol:

- In [`successor_statistical_protocol_v1.json`](file:///home/shady/Vixana%20V6/backend/outputs/successor_preparation/successor_pre2/successor_statistical_protocol_v1.json) and [`successor_preregistration_commit_v1.json`](file:///home/shady/Vixana%20V6/backend/outputs/successor_preparation/successor_pre2/successor_preregistration_commit_v1.json), the primary effect scale formula is encoded as:
  ```text
  SYMMETRIC_RELATIVE_EFFECT/v1: (control - treatment) / max(|control|, |treatment|, 1e-15)
  ```
- However, the authoritative, historically frozen and executable contract for `SYMMETRIC_RELATIVE_EFFECT/v1` (defined in [`backend/outputs/protocol/effect_scale_diagnostic_policy.json`](file:///home/shady/Vixana%20V6/backend/outputs/protocol/effect_scale_diagnostic_policy.json) and executed in [`backend/automl/v6/gate6_statistics.py:840-851`](file:///home/shady/Vixana%20V6/backend/automl/v6/gate6_statistics.py#L840)) is:
  ```text
  2 * (incumbent - challenger) / (incumbent + challenger) [for FAVOR_LOWER / MINIMIZE]
  ```
  with special case `0.0` when both are zero, bounded range `[-2.0, +2.0]`, and explicitly **no arbitrary epsilon denominator**.

Because `H_PREREG` directly content-binds the statistical protocol payload, the current hash `1e98486951394f4393727d8ce8fcd181ab84e2739ab1570316216a35260f51e2` **commits to the wrong mathematical formula**. This is not a report prose inaccuracy; it is an erroneous contract specification embedded inside the pre-registration payload itself.

> [!CAUTION] Timestamp Barrier Enforced
> External timestamping of `H_PREREG = 1e984869...` is **strictly prohibited**. The artifact draft `successor_preregistration_commit_v1.json` is classified as `REJECTED_PRE_TIMESTAMP_DRAFT`. A corrected versioned preregistration `PRE2-R1` must be minted before any external timestamp occurs.

---

## 2. Phase 1 — Authoritative Historical Effect-Scale Contract Readback

The authoritative historical effect-scale contract was located and read directly from durable repository artifacts:
- **Contract Artifact Path**: [`backend/outputs/protocol/effect_scale_diagnostic_policy.json`](file:///home/shady/Vixana%20V6/backend/outputs/protocol/effect_scale_diagnostic_policy.json)
- **Raw SHA-256**: `fe44c94e283c8465b9219fa2db6bcc527daccaa8966ed104ca4d43bd1aba872a`
- **Canonical RFC 8785 Digest**: `a7ca4fdfe5b6d8650853b01930dc6f4aa297d1c48f6e05c31eb605b8e8ddd7d4`
- **Effect Scale Identifier**: `SYMMETRIC_RELATIVE_EFFECT/v1`
- **Policy Version**: `if c == 0 and i == 0: 0.0 else: 2.0 * (i - c) / (i + c)`
- **Bounded Domain**: `[-2.0, +2.0]`
- **Zero/Zero Special Case**: `0.0`
- **Epsilon Policy**: `NO_EPSILON_ADDED`

### Executable Production Implementation
- **Class**: [`TaskEffectBuilder`](file:///home/shady/Vixana%20V6/backend/automl/v6/gate6_statistics.py#L624)
- **Builder Implementation Digest**: `072210057cc76a0a617b9b2d26da3d4e829c4c8084014f6cd93dbb901c521076`
- **Executable Source**: [`backend/automl/v6/gate6_statistics.py:840-851`](file:///home/shady/Vixana%20V6/backend/automl/v6/gate6_statistics.py#L840):
  ```python
  if direction is MetricDirection.MINIMIZE:
      if c == 0.0 and i == 0.0:
          e = 0.0
      else:
          e = 2.0 * (i - c) / (i + c)
  ```

---

## 3. Phase 2 — PRE2-Bound Formula Readback

Direct inspection of PRE2 committed artifacts reveals:
- **In [`successor_statistical_protocol_v1.json`](file:///home/shady/Vixana%20V6/backend/outputs/successor_preparation/successor_pre2/successor_statistical_protocol_v1.json)**:
  `effect_formula`: `SYMMETRIC_RELATIVE_EFFECT/v1: (control - treatment) / max(|control|, |treatment|, 1e-15)`
- **In [`successor_preregistration_commit_v1.json`](file:///home/shady/Vixana%20V6/backend/outputs/successor_preparation/successor_pre2/successor_preregistration_commit_v1.json)**:
  `primary_effect_scale`: `SYMMETRIC_RELATIVE_EFFECT/v1: (control - treatment) / max(|control|, |treatment|, 1e-15)`

### Key Structural Deviations in PRE2
1. **Missing Factor of 2**: Formula computes $(i - c) / \text{denom}$ instead of $2(i - c) / (i + c)$.
2. **Wrong Denominator**: Uses $\max(|i|, |c|, 10^{-15})$ instead of the sum $(i + c)$.
3. **Arbitrary Epsilon**: Injects $10^{-15}$ into the denominator in direct violation of Invariance Rule 2 (`NO_EPSILON_ADDED`).
4. **Range Compression**: Compresses the mathematical range from $[-2.0, +2.0]$ down to $[-1.0, +1.0]$.

---

## 4. Phase 3 — Mathematical Equivalence Test & Symbolic Proof

### Deterministic Test Vectors

| Case | Description | Incumbent ($i$) | Challenger ($c$) | Historical V1 ($E_{V1}$) | PRE2 Bound ($E_{PRE2}$) | Equal? | Discrepancy |
|---|---|---|---|---|---|---|---|
| **A** | incumbent=0.20, challenger=0.10 (50% loss reduction) | `0.2` | `0.1` | `0.666667` | `0.500000` | **NO** | `0.166667` (25.0%) |
| **B** | incumbent=0.10, challenger=0.20 (100% loss increase) | `0.1` | `0.2` | `-0.666667` | `-0.500000` | **NO** | `0.166667` (25.0%) |
| **C** | incumbent=0.10, challenger=0.10 (exact parity nonzero) | `0.1` | `0.1` | `0.000000` | `0.000000` | **YES** | `0.000000` (0.0%) |
| **D** | incumbent=1.0, challenger=0.0 (perfect challenger on loss) | `1.0` | `0.0` | `2.000000` | `1.000000` | **NO** | `1.000000` (50.0%) |
| **E** | incumbent=0.0, challenger=1.0 (complete loss collapse) | `0.0` | `1.0` | `-2.000000` | `-1.000000` | **NO** | `1.000000` (50.0%) |
| **F** | incumbent=0.0, challenger=0.0 (both zero) | `0.0` | `0.0` | `0.000000` | `0.000000` | **YES** | `0.000000` (0.0%) |
| **G** | incumbent=1e-20, challenger=2e-20 (sub-epsilon regime) | `1e-20` | `2e-20` | `-0.666667` | `-0.000010` | **NO** | `0.666657` (100.0%) |

### Symbolic Algebraic Proof
Let $i > 0$ and $c > 0$ with $i > c > 10^{-15}$:
$$E_{\text{V1}} = \frac{2(i - c)}{i + c}, \quad E_{\text{PRE2}} = \frac{i - c}{\max(i, c, 10^{-15})} = \frac{i - c}{i}$$
Taking the ratio:
$$\frac{E_{\text{V1}}}{E_{\text{PRE2}}} = \frac{2i}{i + c} = \frac{2}{1 + c/i}$$
- For any non-identical positive losses ($c < i$), the ratio $\frac{2}{1 + c/i} \in (1.0, 2.0]$.
- As $c \to 0$ (challenger approaches zero loss), $\frac{E_{\text{V1}}}{E_{\text{PRE2}}} \to 2.0$.
- As $c \to i$ (treatment effect diminishes), $\frac{E_{\text{V1}}}{E_{\text{PRE2}}} \to 1.0$.
- Near zero ($i, c < 10^{-15}$, Case G), the artificial epsilon severely suppresses the PRE2 effect ($0.6667 \to 0.00001$).

**Conclusion**: The two formulas are fundamentally distinct mathematical functions. They cannot be treated as equivalent.

---

## 5. Phase 4 — Metric Clipping vs Effect-Scale Epsilon

- **Metric Scorer Probability Clipping**: In Binary Log Loss computation, predicted probabilities $\hat{p}$ are clipped to $[10^{-15}, 1 - 10^{-15}]$ to prevent $\log(0)$. This is standard numerical loss scoring.
- **Effect-Scale Denominator**: The relative effect scale $(i + c)$ operates on the resulting non-negative loss scores. Because $i \ge 0$ and $c \ge 0$, the sum $(i + c)$ is strictly positive unless both models achieve exactly $0.00000000$, which is handled by the exact zero-zero branch (`if c == 0 and i == 0: 0.0`).
- **Error Diagnosis**: PRE2 erroneously transported the scorer's $10^{-15}$ clipping constant into the effect-scale denominator, violating the frozen policy's explicit rule `NO_EPSILON_ADDED`.

---

## 6. Phase 5 — Versioning & Governance Violation

Under V6 experimental governance:
- The token `SYMMETRIC_RELATIVE_EFFECT/v1` is permanently reserved for the formula $2(i - c) / (i + c)$.
- Any change to formula, bounds, or normalization constitutes an entirely new scale.
- Labeling the max-denominator formula `SYMMETRIC_RELATIVE_EFFECT/v1` is an authoritative contract violation.

---

## 7. Phase 6 — Power-Plan Consequence

- The prospective power plan locks $\delta = 0.05, \sigma = 0.20, \alpha = 0.05, N = 101$.
- While the mathematical noncentral-$t$ calculation ($N=101$ for power $=0.8025$) depends purely on the ratio $\delta/\sigma = 0.25$, the physical and scientific meaning of $\delta = 0.05$ differs across scales:
  - Under V1: $\delta = 0.05$ corresponds to $\frac{i - c}{i + c} = 0.025$, or approximately a $4.9\%$ relative loss reduction.
  - Under max-denominator: $\delta = 0.05$ corresponds to a $5.0\%$ relative loss reduction.
- In PRE2-R1, the sample size $N=101$ remains valid, but the power plan must be explicitly re-bound to the authoritative V1 scale.

---

## 8. Phase 7 — $H_{\text{prereg}}$ Disposition & PRE2-R1 Requirements

Because `H_PREREG` directly content-binds the statistical protocol, the current pre-registration draft cannot be rescued by prose corrections.

```text
CURRENT_H_PREREG: 1e98486951394f4393727d8ce8fcd181ab84e2739ab1570316216a35260f51e2
CURRENT_H_PREREG_VALID_FOR_TIMESTAMP: NO
CURRENT_PRE2_V1_DISPOSITION: REJECTED_PRE_TIMESTAMP_DRAFT
```

### PRE2-R1 Versioned Correction Requirements
1. **Correct Formula**: Update `successor_statistical_protocol` to:
   `2 * (incumbent - challenger) / (incumbent + challenger) [FAVOR_LOWER]` with special 0 case, range $[-2.0, +2.0]$, and no epsilon.
2. **Cryptographic Effect Scale Identity**: Bind `a7ca4fdfe5b6d8650853b01930dc6f4aa297d1c48f6e05c31eb605b8e8ddd7d4` (raw SHA `fe44c94e...`).
3. **Cryptographic Builder Identity**: Bind `TaskEffectBuilder` implementation digest `072210057cc76a0a617b9b2d26da3d4e829c4c8084014f6cd93dbb901c521076`.
4. **Power Plan Re-Binding**: Explicitly bind power plan to authoritative V1 scale.
5. **Subordinate File Digests**: Cryptographically bind all subordinate specification file digests into `successor_preregistration_commit_r1.json`.
6. **New Canonical Hash**: Mint `H_PREREG_R1`.
7. **Lineage Documentation**: Formally record reference to rejected PRE2 v1 draft.

---

## 9. Phase 8 & 9 — Identity & Subordinate Binding Audit

### Subordinate Artifact Cryptographic Classification

| Artifact Filename | Classification | Scope & Rationale |
|---|---|---|
| `successor_primary_estimand_v1.json` | **FULLY_BOUND_BY_VALUE** | Primary estimand and token ceiling inlined in commit body. |
| `successor_power_plan_v1.json` | **FULLY_BOUND_BY_VALUE** | Test, hypotheses, alpha, delta, sigma, power, N inlined in commit body. |
| `successor_family_definition_v1.json` | **FULLY_BOUND_BY_VALUE** | Graph edge rules E1-E6 inlined in commit body. |
| `successor_selection_algorithm_v1.json` | **FULLY_BOUND_BY_VALUE** | Ranking domain strings and ordering inlined in commit body. |
| `successor_information_barrier_v1.json` | **FULLY_BOUND_BY_VALUE** | Barriers B0-B3 inlined in commit body. |
| `successor_statistical_protocol_v1.json` | **SCIENTIFIC_SEMANTICS_NOT_CRYPTOGRAPHICALLY_BOUND** | Primary metric and effect inlined (with erroneous formula), but 4 secondary analyses are only summarized as count=4. |
| `successor_mechanism_identity_schema_v1.json` | **SCIENTIFIC_SEMANTICS_NOT_CRYPTOGRAPHICALLY_BOUND** | Included/excluded section definitions are not cryptographically bound in commit. |
| `s24c_r3_mechanism_projection_readback.json` | **NONSCIENTIFIC_AUDIT_ONLY** | Historical parity audit record. |
| `successor_operational_canary_protocol_v1.json` | **FULLY_BOUND_BY_VALUE** | Canary role, fixture, ordering inlined in commit body. |
| `successor_runtime_enforcement_requirements_v1.json` | **SCIENTIFIC_SEMANTICS_NOT_CRYPTOGRAPHICALLY_BOUND** | Decoupled runner and fail-closed receipt enforcement requirements not bound in commit. |
| `successor_scientific_decisions_v1.json` | **SCIENTIFIC_SEMANTICS_NOT_CRYPTOGRAPHICALLY_BOUND** | 12 locked decision summaries not bound by file digest. |
| `successor_pre2_acceptance_matrix.json` | **NONSCIENTIFIC_AUDIT_ONLY** | 50-check process acceptance matrix. |

To ensure publication-grade rigor, PRE2-R1 should bind the explicit SHA-256 digests of all scientific specification files, ensuring no subordinate specification can drift independently.

---

## 10. Phase 10 — Preserved Valid Findings

The discovery of the effect-scale defect does not invalidate the other sound engineering and scientific verifications established in PRE2 and PRE2-HR1:
1. **Routing Boundary**: Reconfirmed that $6143 \le 6144$ and $6144 \le 6144$ evaluate to `MODEL_ADMISSIBLE`, and $6145 > 6144$ evaluates to `FALLBACK_MODEL_CONTEXT_BUDGET`.
2. **Seedless Ranking**: Reconfirmed domain-separated SHA-256 ranking with zero free parameters.
3. **Sampling Frame Cutoff**: Reconfirmed `2026-09-28T00:00:00Z` snapshot boundary.
4. **Mechanism Projection Parity**: Reconfirmed `e81935912001f0916cb2f0e53ad808f8fcba3239eae1118adde382b95b4bd878` parity with closed S24C-R3. The mechanism projection explicitly excludes statistics, so its validity is unaffected by the effect-scale correction.
5. **Production Working Tree**: 0 modifications across 90 files; runtime identity `89ecc1b1...` intact.

---

## 11. Final Acceptance Matrix (16 / 16 Checks)

| # | Question | Status | Forensic Evidence |
|---|---|---|---|
| 1 | authoritative V1 effect scale located and read? | **YES** | backend/outputs/protocol/effect_scale_diagnostic_policy.json (canon: a7ca4fdf..., raw: fe44c94e...). |
| 2 | authoritative V1 formula confirmed? | **YES** | 2 * (i - c) / (i + c) [FAVOR_LOWER], range [-2.0, +2.0], 0-safe, no epsilon. |
| 3 | TaskEffectBuilder implementation verified? | **YES** | gate6_statistics.py:840-851 implements 2*(i-c)/(i+c), digest: 07221005... |
| 4 | PRE2 bound formula extracted? | **YES** | (control - treatment) / max(|control|, |treatment|, 1e-15) bound in protocol and commit. |
| 5 | formulas algebraically identical? | **NO** | Proven not identical; ratio is 2/(1 + c/i) in (1, 2]; ranges [-2,2] vs [-1,1]. |
| 6 | deterministic test cases evaluated? | **YES** | Cases A through G evaluated; e.g. Case A yields 0.6667 (V1) vs 0.50 (PRE2). |
| 7 | metric clipping vs effect scale epsilon separated? | **YES** | 1e-15 probability clipping in log-loss scorer erroneously transposed to effect denominator. |
| 8 | versioning violation confirmed? | **YES** | Alternative max-denominator formula cannot legally be labeled SYMMETRIC_RELATIVE_EFFECT/v1. |
| 9 | power plan scale dependency identified? | **YES** | delta=0.05 has different relative meaning; requires explicit re-binding to V1 scale. |
| 10 | current H_PREREG valid for timestamp? | **NO** | Content-binds wrong effect formula; external timestamp strictly blocked. |
| 11 | current PRE2 v1 classified as rejected draft? | **YES** | Classified as REJECTED_PRE_TIMESTAMP_DRAFT and preserved. |
| 12 | PRE2-R1 required? | **YES** | Must generate corrected versioned preregistration with true V1 scale and new hash. |
| 13 | valid findings preserved? | **YES** | Routing boundary (6143/6144/6145), seedless ranking, cutoff, and mechanism parity e8193591... reconfirmed. |
| 14 | production source modifications zero? | **YES** | git status shows 0 production files modified; runtime 89ecc1b1... intact across 90 files. |
| 15 | all execution side-effects zero? | **YES** | 0 model sends, 0 fits, 0 root attestations, 0 final frame enumerations, 0 roster selections. |
| 16 | halted before external timestamp? | **YES** | STOP_MARKER: READY_FOR_HUMAN_REVIEW. |

---

## 12. Final Classification & Next Step Marker

```text
STEP_STATUS: PASS
FINAL_CLASSIFICATION: PRE2_EFFECT_SCALE_PROTOCOL_DEVIATION
CURRENT_H_PREREG_VALID_FOR_TIMESTAMP: NO
CURRENT_PRE2_V1_DISPOSITION: REJECTED_PRE_TIMESTAMP_DRAFT
EFFECT_SCALE_ID_LABEL_MISMATCH: YES
PRE2_R1_REQUIRED: YES
READY_FOR_EXTERNAL_TIMESTAMP: NO
PRODUCTION_SOURCE_MODIFICATIONS: 0
NEXT_STEP_STARTED: NO
STOP_MARKER: READY_FOR_HUMAN_REVIEW
```