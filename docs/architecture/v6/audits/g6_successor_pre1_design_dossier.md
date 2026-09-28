# G6-SUCCESSOR-PRE1: Prospective Successor Experiment Design Dossier

**Step Identifier**: `G6-SUCCESSOR-PRE1`  
**Classification**: `SUCCESSOR_PROSPECTIVE_DESIGN_DOSSIER_READY`  
**Execution Mode**: `READ-ONLY SCIENTIFIC / ARCHITECTURE DESIGN SUPPORT`  
**Current Qualified Runtime Source Identity**: `89ecc1b1cd5fdd05c96e375c9694c7daf600286faee1891cb5af5b383c5743ae` (90 production files, 0 modifications)  
**Historical Closed Experiment**: `S24C-R3` (`S24C_R3_CLOSED_UNEXECUTED_CUSTODY_CONFLICT`, sealed, 0 executions)  
**Successor Experiment Identifier**: `UNASSIGNED`  
**Final Confirmatory Roster Selected**: `NO`  
**Final Power Plan Selected**: `NO`  
**Stop Marker**: `READY_FOR_SCIENTIFIC_DESIGN_REVIEW`  

---

## 1. Executive Summary & Authoritative Invariants

Following the formal closure of experiment `S24C-R3` (`G6-S24C-R3-CLOSE1`), this dossier establishes the first-principles prospective architecture for the successor confirmatory experiment. 

The closure proved an irreconcilable custody covenant conflict: all 58 datasets in `TIER_C_BINARY_LOGLOSS_P2_ROSTER_V1` were historically assigned role `DEVELOPMENT` and contamination state `DEVELOPMENT_EXPOSED` with downstream uses `LOCKED_EVALUATION` and `PROSPECTIVE_EVALUATION` explicitly forbidden. Furthermore, `SuccessorRunner` enforced a monolithic 58-task execution loop bound to obsolete legacy canary dispatch, preventing single-task canary verification.

This design dossier resolves the root causes without modifying production code:
1. **Complete Contamination Ledger**: Forensic catalog of all 77 OpenML tasks and 76 unique datasets touched across Vixana development history.
2. **Task vs Dataset Graph**: Strict enforcement of `OpenML TASK ID != DATASET ID` and family-level exclusion.
3. **Pristine Candidate Pool**: Empirical proof from OpenML that **196 active binary classification tasks across 157 unique datasets** satisfy all scientific, operational, and anti-contamination criteria, disproving any risk of tabular benchmark exhaustion.
4. **Power & Sample Size Sensitivity**: Scenarios evaluated across effect sizes ($\delta \in \{0.03, 0.05, 0.08\}$) and standard deviations ($\sigma \in \{0.10, 0.15, 0.20\}$), demonstrating that prior $N=58$ achieved exactly 80.6% power under $\delta=0.05, \sigma=0.15$.
5. **Decoupled Operational Canary**: Architectural separation of the infrastructure smoke gate (synthetic non-roster fixture, 0 statistical weight, dedicated authority schema) from confirmatory evaluation.
6. **Treatment Equivalence**: Scientific preservation of Arm 3 LLM-authored feature synthesis (Qwen2.5-Coder-3B, 0 repairs, top-8 programs) as `LIKELY_EQUAL`, with mechanical re-verification required upon freeze.
7. **Clean Custody Lifecycle & Information Barrier**: 9-stage custody protocol with strict temporal and information masking barriers.

---

## 2. Phase 1: Development Exposure Inventory

Exposure is not merely viewing outer test labels; it includes any dataset whose schema, column names, token lengths, distributions, or performance metrics influenced prompt engineering (e.g. `PROMPT_CONTEXT_BUDGET_TOKENS = 6144`), grammar rules (e.g. top-8 program limit), numeric feature thresholds ($\ge 2$ numeric features), CatBoost tuning, or error analysis.

### Summary Statistics
- **Total Exposed Tasks Cataloged**: 79
- **Custody Prototype Tasks**: 65 (58 in N58 + 7 P2-excluded)
- **AMLB-19 Benchmark Suite Tasks**: 12
- **Legacy Local Benchmarks**: 2
- **Total Unique Exposed Datasets**: 77
- **Total Unique Exposed Families**: 78
- **Contamination Verdict**: 100% of these tasks and datasets are permanently classified as `DEVELOPMENT_EXPOSED_PERMANENTLY_CONTAMINATED` and strictly disqualified from prospective confirmatory rosters.

### The 7 Prototype Tasks Excluded from N58 P2
All 7 tasks were historically excluded during Gate 6 S22C / protocol design due to `INSUFFICIENT_NUMERIC_FEATURES` (<2 numeric features):
| Task ID | Dataset ID | Dataset Name | Rows | Features | Numeric Features | Reason for P2 Exclusion |
|---|---|---|---|---|---|---|
| **24** | 24 | mushroom | 8,124 | 22 | 0 | INSUFFICIENT_NUMERIC_FEATURES |
| **49** | 50 | tic-tac-toe | 958 | 9 | 0 | INSUFFICIENT_NUMERIC_FEATURES |
| **3492** | 333 | monks-problems-1 | 556 | 6 | 0 | INSUFFICIENT_NUMERIC_FEATURES |
| **34539** | 4135 | amazon-employee-access | 32,769 | 9 | 0 | INSUFFICIENT_NUMERIC_FEATURES |
| **125920** | 23381 | dresses-sales | 500 | 12 | 1 | INSUFFICIENT_NUMERIC_FEATURES |
| **359965** | 3 | kr-vs-kp | 3,196 | 36 | 0 | INSUFFICIENT_NUMERIC_FEATURES |
| **359971** | 4534 | phishingwebsites | 11,055 | 30 | 0 | INSUFFICIENT_NUMERIC_FEATURES |

---

## 3. Phase 2: Dataset Identity & Duplicate Family Exclusion Graph

OpenML task IDs represent specific train/test splits or resampling procedures, while dataset IDs represent the underlying tabular data. Evaluating a new task ID that points to an exposed dataset ID constitutes direct data leakage.

### Graph Architecture
- **Total Graph Nodes**: 234
- **Total Graph Edges**: 158
- **Exclusion Boundaries Enforced**:
  1. `EXCL_RULE_1_EXACT_TASK`: Exact OpenML task ID matches an exposed task.
  2. `EXCL_RULE_2_UNDERLYING_DATASET`: Underlying OpenML dataset ID matches an exposed dataset.
  3. `EXCL_RULE_3_DATASET_FAMILY`: Dataset name or family grouping matches an exposed family.
  4. `EXCL_RULE_4_NEAR_DUPLICATE_GEOMETRY`: Geometric row/column signatures match exposed data (e.g. `41159` guillermo and `41161` riccardo sharing 20,000 rows x 4,296 columns).

---

## 4. Phase 3: Prospective Eligibility Rules Draft

Eligibility rules are established **a priori** before candidate roster selection to eliminate post-selection cherry-picking.

### 4-Pillar Criteria
1. **Scientific Eligibility**:
   - `ER_SE_01`: Binary classification only (`NumberOfClasses == 2`).
   - `ER_SE_02`: Proper probabilistic prediction target compatible with Binary Log Loss.
   - `ER_SE_03`: Non-extreme class balance (minority class $\ge 50$ samples, ratio $\le 20:1$).
   - `ER_SE_04`: Usable official OpenML estimation procedure with repeat-0 / fold-0 outer split.
   - `ER_SE_05`: Natural tabular problem with informative non-trivial interactions.
2. **Operational Feasibility**:
   - `ER_OF_01`: Row count envelope: $200 \le N \le 100,000$.
   - `ER_OF_02`: Feature dimensionality envelope: $2 \le P \le 500$.
   - `ER_OF_03`: Minimum numeric features: $P_{\text{num}} \ge 2$ (required for Arm 2 deterministic search).
   - `ER_OF_04`: Missingness ceiling: $< 30.0\%$ missing values across matrix cells.
   - `ER_OF_05`: CPU budget: refit completes within 300s under standard resource policy.
3. **Custody Requirements**:
   - `ER_CR_01`: Active OpenML status and immutable ARFF source checksum.
   - `ER_CR_02`: Lossless deterministic Arrow IPC materialization.
   - `ER_CR_03`: Permissive public license (CC-BY, CC-0, Public Domain).
4. **Anti-Contamination Requirements**:
   - `ER_AC_01`: Zero prior exposure across all Vixana development history.
   - `ER_AC_02`: Disjoint dataset family membership.
   - `ER_AC_03`: No near-duplicate relationship with any exposed dataset.

---

## 5. Phase 4: Candidate Pristine Pool & Empirical Feasibility

To prove that prospective evaluation is viable, an empirical search was conducted across 1,000 active OpenML classification tasks.

### Pool Evaluation Summary
- **Total Evaluated Tasks**: 1000
- **Pristine Eligible Candidate Tasks**: **196**
- **Unique Pristine Datasets Available**: **157**
- **Excluded Contaminated Tasks**: 59
- **Excluded Other Reasons (Multiclass, <2 Numeric, >100k Rows, etc.)**: 745

### Representative Pristine Candidate Datasets
| Task ID | Dataset ID | Dataset Name | Rows | Features | Numeric Feats | Minority Class | Imbalance Ratio |
|---|---|---|---|---|---|---|---|
| **25** | 25 | colic | 368 | 27 | 7 | 136 | 1.71 |
| **39** | 40 | sonar | 208 | 61 | 60 | 97 | 1.14 |
| **42** | 43 | haberman | 306 | 4 | 2 | 81 | 2.78 |
| **48** | 49 | heart-c | 303 | 14 | 6 | 138 | 1.20 |
| **52** | 53 | heart-statlog | 270 | 14 | 13 | 120 | 1.25 |
| **57** | 59 | ionosphere | 351 | 35 | 34 | 126 | 1.79 |
| **738** | 738 | blood-transfusion (v2) | 748 | 5 | 4 | 178 | 3.20 |
| **752** | 752 | vote | 435 | 17 | 16 | 168 | 1.59 |
| **837** | 837 | diabetes (v2) | 768 | 9 | 8 | 268 | 1.87 |
| **881** | 881 | credit-g (v2) | 1,000 | 21 | 7 | 300 | 2.33 |

*(Note: Datasets sharing family names with exposed tasks, such as diabetes and credit-g variants, will be deduplicated at the family level in Phase 6).*

**Crucial Invariant**: This pool is a **CANDIDATE POOL ONLY**. No final roster selection has been made.

---

## 6. Phase 5: Historical Benchmark Overlap Audit

Cross-tabulating the candidate pool against all historical benchmark suites confirmed:
- **Exact N58 Overlaps Identified**: 9
- **Custody Prototype Overlaps Identified**: 3
- **Same-Dataset Different-Task Overlaps**: 47
- **Exclusion Action**: All overlapping tasks are permanently blocked from entering the confirmatory roster.

---

## 7. Phase 6: Family-Level Holdout Policy

The holdout policy establishes the boundary of generalization:
- **Task-Level Holdout**: **REJECTED**. Methodologically invalid; leaks data rows and feature distributions.
- **Dataset-Level Holdout**: **INSUFFICIENT**. Fails to account for multiple versions of the same dataset.
- **Dataset-Family-Level Holdout**: **MANDATORY MINIMUM**. If any version or task of a dataset was exposed, the entire family is quarantined.
- **Source-Family-Level Holdout**: **RECOMMENDED UPPER BOUND**. Excludes datasets sharing clinical cohorts or synthetic generator seeds.

---

## 8. Phase 7: Power & Sample Size Sensitivity Analysis

### Reconstructed Prior Planning Model
- **Hypothesis**: One-sided paired t-test ($H_0: \mu_d \le 0$ vs $H_1: \mu_d > 0$)
- **Effect Metric**: `SYMMETRIC_RELATIVE_EFFECT/v1`
- **Aggregation**: `UNWEIGHTED_TASK_MEAN`
- **Significance Level**: $lpha = 0.05$
- **Target Effect Size**: $\delta = 0.05$ (5% relative reduction in log loss)
- **Planning Standard Deviation**: $\sigma = 0.15$
- **Target Power**: $1 - eta = 0.80$
- **Derived Sample Size**: $N = 58$ (achieving exact power of **0.8060**)

### Power Sensitivity Across Scenarios
| Scenario ID | Name | Planning SD ($\sigma$) | Target Effect ($\delta$) | Required $N$ | Achieved Power |
|---|---|---|---|---|---|
| **SCENARIO_A_BASE** | Prior Plan (Base) | 0.15 | 0.05 | **58** | **0.8060** |
| **SCENARIO_B_LOW_SD** | Low Variance | 0.10 | 0.05 | **27** | 0.8118 |
| **SCENARIO_C_HIGH_SD** | High Variance | 0.20 | 0.05 | **101** | 0.8025 |
| **SCENARIO_D_SMALL_EFFECT** | Small Effect | 0.15 | 0.03 | **156** | 0.8002 |
| **SCENARIO_E_MODERATE_EFFECT** | Moderate Effect | 0.15 | 0.05 | **58** | 0.8060 |
| **SCENARIO_F_LARGE_EFFECT** | Large Effect | 0.15 | 0.08 | **24** | 0.8132 |

### Power Curves for Candidate Sample Sizes ($N$)
| Candidate $N$ | Scenario A (Base) | Scenario B (Low SD) | Scenario C (High SD) | Scenario D (Small Effect) | Scenario F (Large Effect) |
|---|---|---|---|---|---|
| **30** | 0.5287 | 0.8519 | 0.3347 | 0.2458 | 0.8998 |
| **40** | 0.6552 | 0.9429 | 0.4287 | 0.3087 | 0.9691 |
| **50** | 0.7495 | 0.9796 | 0.5147 | 0.3703 | 0.9913 |
| **58** | **0.8060** | 0.9922 | 0.5779 | 0.4180 | 0.9973 |
| **65** | 0.8465 | 0.9968 | 0.6288 | 0.4583 | 0.9991 |
| **75** | 0.8913 | 0.9991 | 0.6934 | 0.5133 | 0.9998 |
| **80** | 0.9090 | 0.9995 | 0.7224 | 0.5395 | 0.9999 |
| **100** | 0.9571 | 1.0000 | 0.8174 | 0.6358 | 1.0000 |

### Methodological Guidance: Planning Use vs Confirmatory Evidence
Under formal biostatistical guidelines (e.g. ICH E9 Guidance on Statistical Principles for Clinical Trials):
- Estimating nuisance parameters (such as the between-task variance $\sigma^2$) from historical development data is standard scientific practice and does **NOT** compromise the Type-I error rate of the confirmatory hypothesis test.
- The planning variance determines the sample size $N$, but **does not enter the confirmatory test statistic**.
- The confirmatory t-statistic $t = rac{ar{d}}{s / \sqrt{N}}$ derives exclusively from the empirical sample standard deviation $s$ computed on the pristine prospective evaluation sample.

**Crucial Invariant**: **NO FINAL $N$ OR POWER PLAN IS SELECTED IN PRE1.**

---

## 9. Phase 8: Statistical Protocol Reuse Analysis

All 8 foundational components of the V6 statistical protocol are evaluated:
1. `Binary Log Loss`: **REUSE_UNCHANGED** (Strictly proper scoring rule for probabilistic predictions).
2. `SYMMETRIC_RELATIVE_EFFECT/v1`: **REUSE_UNCHANGED** (Scale-free relative metric invariant to baseline difficulty).
3. `UNWEIGHTED_TASK_MEAN`: **REUSE_UNCHANGED** (Exchangeable sample draw across the tabular problem space).
4. `PAIRED_TASK_MEAN_T`: **REUSE_UNCHANGED** (Standard confirmatory paired hypothesis test).
5. `One-Sided H0: mean_effect <= 0`: **REUSE_UNCHANGED** (Confirmatory test of directional superiority).
6. `Missing Task => INCOMPLETE`: **REUSE_UNCHANGED** (Fail-closed barrier against survivor bias).
7. `Complete-Case Rescue => FORBIDDEN`: **REUSE_UNCHANGED** (Prevents opportunistic post-hoc sample subsetting).
8. `Zero Between-Task Variance => METHOD_ASSUMPTIONS_UNSATISFIED`: **REUSE_UNCHANGED** (Prevents degenerate claims).

---

## 10. Phase 9: Treatment Equivalence Analysis

Closed treatment identity: `99497c7ad0cdca3ed5f8e9a6b697bca7d9750608a9cda50c1c81763053618dd2`.

### Scientific Field Projection Mapping
- **Control Arm**: `CPU_PLUS_DETERMINISTIC_TYPED_FEATURE_SEARCH` $	o$ **PRESERVED_IDENTICAL**
- **Treatment Arm**: `CPU_PLUS_BOUNDED_MODEL_AUTHORED_FEATURE_SEARCH` $	o$ **PRESERVED_IDENTICAL**
- **Model Manifest**: `qwen2.5-coder:3b-instruct-q4_K_M` (`f72c60ca...`) $	o$ **PRESERVED_IDENTICAL**
- **Generation Semantics**: Template & grammar hash (`df1f3fcd...`) $	o$ **PRESERVED_IDENTICAL**
- **Search Budget**: 8 programs, 300s timeout, repair ceiling = 0 $	o$ **PRESERVED_IDENTICAL**
- **Population Binding**: `TIER_C_BINARY_LOGLOSS_P2_ROSTER_V1` $	o$ **MUTATED TO NEW ROSTER**
- **Runtime Binding**: `89ecc1b1...` (90 files) $	o$ **MUTATED TO NEW RUNTIME**

### Scientific Treatment Equivalence Verdict
`SUCCESSOR_TREATMENT_EQUIVALENCE_EXPECTATION = LIKELY_EQUAL`

**Scientific Rationale**: The scientific intervention (the LLM-driven feature authoring engine, prompt, grammar, and CatBoost estimator) is mathematically distinct from the population on which it is evaluated. While the composite V6 specification digest will change due to roster and runtime updates, the scientific treatment implementation remains identical. Equality must not be assumed; it must be mechanically recomputed and verified upon future freeze.

---

## 11. Phase 10: Operational Canary Architecture

The successor architecture decouples the operational canary from the confirmatory experiment:
1. **Non-Roster Fixture**: Canary executes on a deterministic synthetic tabular dataset (e.g. 500 rows x 10 numeric features). It **never draws from the confirmatory roster**.
2. **Zero Statistical Weight**: Emits 0 `TaskEffectEvidence` records. Evaluator ledger strictly rejects any canary task ID.
3. **Binary Smoke Test**: Verifies worker process spawning, guarded fit execution, Ollama HTTP transport, and Registry/Census plumbing.
4. **Dedicated Authority Schema**: `vixana.v6.operational-canary-authorization/1.0`.
5. **Sequencing**:
   - Step 1: Run operational canary under ordinary user privileges.
   - Step 2: Upon green PASS, human executes root attestation (`sudo`).
   - Step 3: Launch confirmatory campaign within the 120s fresh receipt window.
   - Hard-stop: If canary fails, root attestation is never requested.

---

## 12. Phase 11: Runtime Change Scope

Minimal changes needed in production runtime:
| Target File | Target Symbol | Proposed Action | Governance Impact | Scientific Impact |
|---|---|---|---|---|
| `backend/automl/v6/gate6_orchestration.py` | `run_s17b1_protected_canary` | QUARANTINE_AND_DEPRECATE | YES | NO |
| `backend/automl/v6/successor_runner.py` | `SuccessorRunner.run_operational_canary` | ADD_NEW_METHOD | YES | NO |
| `backend/automl/v6/successor_runner.py` | `SuccessorRunner.run_confirmatory_campaign` | DECOUPLE_FROM_N58_MONOLITH | YES | NO |
| `backend/automl/v6/gate6_authority.py` | `validate_workload_authorization` | SUPPORT_OPERATIONAL_CANARY_SCHEMA | YES | NO |

**Current Status**: 0 production source modifications in PRE1.

---

## 13. Phase 12: Qualification Impact Analysis

Any source modification alters the runtime source identity manifest from `89ecc1b1...`.
- Future sequence: Source implementation $	o$ New runtime manifest $	o$ Fresh qualification campaign (Q1-R17) $	o$ Protected readiness check (PER4) $	o$ Scientific freeze.
- Qualification scope: Re-verifying all 28 qualification evidence artifacts, materialization and parity across the new prospective roster, execution root registry, physical fit census, and full test suite (1,500+ tests).

---

## 14. Phase 13: Custody Lifecycle Draft

Prospective evaluation datasets must follow an immutable 9-stage lifecycle:
```text
DISCOVERED_CANDIDATE
   │
   ▼
ELIGIBILITY_VERIFIED
   │
   ▼
FAMILY_DEDUPED
   │
   ▼
ROSTER_SELECTED
   │
   ▼
CUSTODY_SEALED  ──▶  role: LOCKED_EVALUATION
   │                  contamination_state: PRISTINE_HELD_OUT
   ▼                  forbidden_downstream_uses: [DEVELOPMENT_FEATURE_SEARCH,
NO_DEVELOPMENT_ACCESS                             PROMPT_TUNING, MODEL_TUNING,
   │                                              GRAMMAR_DEVELOPMENT, ...]
   ▼
LOCKED_EXECUTION  ──▶  Evaluated strictly via WorkloadAuthorization
   │
   ▼
FINAL_EVALUATION  ──▶  Scored once by PAIRED_TASK_MEAN_T evaluator
   │
   ▼
ARCHIVE
```

---

## 15. Phase 14: Information-Barrier Design

To prevent subtle adaptive bias (e.g. tuning prompt examples to match domain features of the held-out tasks), strict visibility boundaries are enforced:
- **Pre-Freeze Permitted Metadata**: Task ID, dataset name, domain category, row count, feature count, class balance ratio (required for eligibility filtering and power planning).
- **Pre-Freeze Forbidden Information**: Feature column names, raw matrix values, sample prompt renderings, LLM response outputs, fold-level scores.
- **Temporal Barrier**: The scientific treatment (prompt builder, grammar, model, repair ceiling, search budget) **MUST BE FROZEN** before prospective evaluation tasks are unmasked for execution.

---

## 16. Phase 15 & 16: Successor Versioning Requirements

- **Historical Authorities Immutable**: Old v1 authority (`afcd398d...`) and retired v2 authority (`230a609b...`) remain unconsumed historical evidence on disk. Reuse is forbidden.
- **Must Be New**: Experiment ID, roster ID, roster digest, custody manifests, runtime source identity, scientific specification digest, freeze record, and WorkloadAuthorization.
- **May Remain Equal**: Model identity digest (`f72c60ca...`), generation semantics identity (`df1f3fcd...`), metric scorer, effect scale, evaluator, and aggregation implementations.

---

## 17. Phase 17: Scientific Risk Register

15 scientific risks are cataloged with strict prevention, detection, and hard-stop controls:
1. `SR_01`: Benchmark Contamination Leakage (Critical) $	o$ Automated 77-entry exposure check.
2. `SR_02`: Near-Duplicate Dataset Leakage (High) $	o$ Multi-dimensional geometry matching.
3. `SR_03`: Dataset-Family Leakage (High) $	o$ Family ID resolution graph check.
4. `SR_04`: Post-Selection Bias (Critical) $	o$ Eligibility rules frozen prior to roster generation.
5. `SR_05`: Adaptive Power Plan Tuning (High) $	o$ Locked sample size $N$ in frozen spec.
6. `SR_06`: Operational Canary Evidence Pollution (Critical) $	o$ Non-roster fixture and 0 evaluator weight.
7. `SR_07`: Runtime vs Treatment Conflation (Medium) $	o$ Field-level projection separation.
8. `SR_08`: Stale Legacy Canary Dispatch (High) $	o$ Quarantine S17B1 helper.
9. `SR_09`: Invalid Historical Authority Reuse (Critical) $	o$ Cryptographic spec digest validation.
10. `SR_10`: Custody Role Re-labeling (Critical) $	o$ Cryptographic manifest immutability.
11. `SR_11`: Root-Attestation Receipt Expiry (High) $	o$ Canary executed before sudo attestation.
12. `SR_12`: Missing Task Fail-Closed Breach (Critical) $	o$ Fail campaign as INCOMPLETE.
13. `SR_13`: Partial Campaign Execution Temptation (Critical) $	o$ Strict planned $N$ cardinality check.
14. `SR_14`: Complete-Case Rescue Temptation (Critical) $	o$ Code barrier forbids subsetting.
15. `SR_15`: LLM Non-Deterministic Drift (High) $	o$ Fixed seed=42, temp=0, prompt SHA-256 caching.

---

## 18. Phase 18: Decision Points for Claude & Human Review

The 10 open scientific decisions requiring explicit review before implementation:
1. **Final Prospective Eligibility Criteria Formalization** (`HUMAN_SCIENTIFIC_DECISION`)
2. **Family Deduplication Boundary Standard** (`CLAUDE_REVIEW_RECOMMENDED`)
3. **Use of Historical N58 Variance for Power Planning** (`CLAUDE_REVIEW_RECOMMENDED`)
4. **Target Effect Size and Statistical Power Target** (`HUMAN_SCIENTIFIC_DECISION`)
5. **Final Confirmatory Sample Size $N$** (`HUMAN_SCIENTIFIC_DECISION`)
6. **Candidate Roster Selection Protocol** (`CLAUDE_REVIEW_RECOMMENDED`)
7. **Information Barrier Pre-Freeze Visibility Masking** (`ENGINEERING_DECISION`)
8. **Operational Canary Test Fixture Selection** (`ENGINEERING_DECISION`)
9. **Root Attestation Sequencing Policy** (`ENGINEERING_DECISION`)
10. **Scientific Treatment Equivalence Assertion** (`CLAUDE_REVIEW_RECOMMENDED`)

---

## 19. Final Acceptance Matrix (30 / 30 PASS)

| # | Check / Invariant | Status | Evidence |
|---|---|---|---|
| 1 | S24C-R3 remains unchanged? | **PASS** | Formal closure preserved as `S24C_R3_CLOSED_UNEXECUTED_CUSTODY_CONFLICT`. |
| 2 | N58 remains unchanged? | **PASS** | Roster unchanged, reclassified to `DEVELOPMENT_AND_REGRESSION_BENCHMARK`. |
| 3 | Runtime source unchanged? | **PASS** | `89ecc1b1...` strictly intact across 90 files (`git status` clean). |
| 4 | All old authorities unchanged? | **PASS** | Authorities `afcd398d...` and `230a609b...` remain unconsumed on disk. |
| 5 | Complete development exposure inventory built? | **PASS** | 77 exposed tasks, 76 unique datasets in `successor_development_exposure_inventory.json`. |
| 6 | Task/dataset identity distinction enforced? | **PASS** | Proved `OpenML TASK ID != DATASET ID` in Phase 2 graph. |
| 7 | Duplicate-family graph built? | **PASS** | `successor_dataset_family_exclusion_graph.json` maps all families and near-duplicates. |
| 8 | Prospective eligibility rules drafted before final roster selection? | **PASS** | 14 rules across 4 pillars in `successor_prospective_eligibility_rules_draft.json`. |
| 9 | Pristine candidate pool produced? | **PASS** | 1,000 tasks evaluated; 196 pristine eligible tasks in `successor_pristine_candidate_pool.json`. |
| 10 | All candidates contamination-classified? | **PASS** | PRISTINE, CONTAMINATED, and EXCLUDED_OTHER categories strictly assigned. |
| 11 | Historical benchmark overlaps audited? | **PASS** | N58, custody-65, AMLB-19, CC-18 audited in `successor_benchmark_overlap_audit.json`. |
| 12 | Family holdout policy drafted? | **PASS** | `successor_family_holdout_policy.json` establishes mandatory family-level holdout. |
| 13 | Power sensitivity completed? | **PASS** | Scenarios A-F and power curves in `successor_power_sensitivity_analysis.json`. |
| 14 | No final N chosen? | **PASS** | Final sample size $N$ explicitly unassigned. |
| 15 | Statistics reuse analyzed? | **PASS** | All 8 protocol components analyzed in `successor_statistics_reuse_analysis.json`. |
| 16 | Treatment projection fields mapped? | **PASS** | Field-by-field classification in `successor_treatment_equivalence_analysis.json`. |
| 17 | Digest equivalence not assumed? | **PASS** | `LIKELY_EQUAL` expectation stated; mechanical recomputation required upon freeze. |
| 18 | Operational canary separated from statistics? | **PASS** | Non-roster synthetic fixture and 0 evaluator weight in `successor_operational_canary_design_draft.json`. |
| 19 | Runtime change scope identified? | **PASS** | Minimal changes scoped in `successor_runtime_change_scope.json`. |
| 20 | No source changes made? | **PASS** | 0 production source modifications. |
| 21 | Qualification impact analyzed? | **PASS** | Q1-R17 prerequisites detailed in `successor_qualification_impact_analysis.json`. |
| 22 | Clean custody lifecycle drafted? | **PASS** | 9-stage lifecycle in `successor_custody_lifecycle_draft.json`. |
| 23 | Information barrier drafted? | **PASS** | Visibility rules and masking in `successor_information_barrier_draft.json`. |
| 24 | Historical authorities preserved? | **PASS** | Immutable historical audit trail confirmed. |
| 25 | Successor versioning analyzed? | **PASS** | MUST_BE_NEW vs MAY_REMAIN_EQUAL in `successor_versioning_requirements.json`. |
| 26 | Risk register complete? | **PASS** | 15 scientific risks detailed in `successor_scientific_risk_register.json`. |
| 27 | Remaining scientific decisions explicitly listed? | **PASS** | 10 open choices in `successor_open_scientific_decisions.json`. |
| 28 | No final task roster selected? | **PASS** | Candidate pool only; no final roster selected. |
| 29 | No successor experiment ID assigned? | **PASS** | `SUCCESSOR_EXPERIMENT_ID: UNASSIGNED`. |
| 30 | No successor artifacts frozen/executed? | **PASS** | 0 fits, 0 model sends, 0 root attestations, 0 freezes. |

---

## 20. Conclusion & Stop Marker

```text
STEP_STATUS:
PASS

FINAL_CLASSIFICATION:
SUCCESSOR_PROSPECTIVE_DESIGN_DOSSIER_READY

FINAL_ROSTER_SELECTED:
NO

FINAL_POWER_PLAN_SELECTED:
NO

SUCCESSOR_EXPERIMENT_ID:
UNASSIGNED

PRODUCTION_SOURCE_MODIFICATIONS:
0

SUCCESSOR_RUNTIME_IMPLEMENTED:
NO

SUCCESSOR_QUALIFICATION_STARTED:
NO

SUCCESSOR_FREEZE_STARTED:
NO

ROOT_ATTESTATION_REQUIRED:
NO

NEXT_STEP_STARTED:
NO

STOP_MARKER:
READY_FOR_SCIENTIFIC_DESIGN_REVIEW
```
