# G6-SUCCESSOR-PRE2: Prospective Successor Scientific Decision Lock

**Step Identifier**: `G6-SUCCESSOR-PRE2`  
**Classification**: `SUCCESSOR_PROSPECTIVE_SCIENTIFIC_DESIGN_LOCKED`  
**Execution Mode**: `SCIENTIFIC DESIGN LOCK (READ-ONLY / ARTIFACT-ONLY)`  
**Current Qualified Runtime Source Identity**: `89ecc1b1cd5fdd05c96e375c9694c7daf600286faee1891cb5af5b383c5743ae` (90 production files, 0 modifications)  
**Historical Closed Experiment**: `S24C-R3` (`S24C_R3_CLOSED_UNEXECUTED_CUSTODY_CONFLICT`, sealed, 0 executions)  
**Successor Experiment Identifier**: `UNASSIGNED`  
**Primary Estimand**: `MODEL_ADMISSIBLE_ARM3_MINUS_ARM2`  
**Planning Parameters**: $\delta = 0.05$, $\sigma = 0.20$, $\alpha = 0.05$, Target Power $= 0.80$  
**Minimum Confirmatory Sample Size**: $N = 101$ independent admissible dataset families  
**Floor Rescue Policy**: Strictly Forbidden (No $N=58$ floor rescue)  
**Selection Algorithm**: Seedless Deterministic Domain-Separated Hash Ranking  
**Canonical Pre-Registration Hash ($H_{\text{prereg}}$)**: `1e98486951394f4393727d8ce8fcd181ab84e2739ab1570316216a35260f51e2`  
**External Timestamp Barrier**: `H_PREREG_EXTERNAL_TIMESTAMP_REQUIRED = YES`  
**Stop Marker**: `WAITING_FOR_EXTERNAL_PREREG_TIMESTAMP`  

---

## 1. Executive Summary & Authoritative Context

Following the design space discovery in `G6-SUCCESSOR-PRE1` and independent scientific review, this step formally locks the prospective scientific decisions for the successor experiment into a single, canonical, hash-committable protocol prior to final frame enumeration, roster selection, or production implementation.

Production source code remains completely unmodified at runtime digest `89ecc1b1cd5fdd05c96e375c9694c7daf600286faee1891cb5af5b383c5743ae` across 90 files.

### Core Protocol Locks:
1. **Admissible-Only Estimand**: Confirmatory population is strictly limited to tasks where Arm 3 is exactly `MODEL_ADMISSIBLE` under the frozen 6,144-token budget. Structural fallbacks contain zero information regarding LLM-authored feature search and are ineligible for the primary roster.
2. **Conservative Power Plan ($N=101$)**: Under $\sigma=0.20$, $\delta=0.05$, and one-sided $\alpha=0.05$, exactly $N=101$ independent admissible families are required to achieve 80.25% power.
3. **Rejection of $N=58$ Floor Rescue**: Under the locked $\sigma=0.20$ design, $N=58$ provides only 59.34% power. The protocol forbids running with fewer than 101 families; if fewer survive, execution halts fail-closed.
4. **Seedless Deterministic Selection**: Roster ranking uses fixed domain-separated SHA-256 digests (`VIXANA_PROSPECTIVE_FAMILY_RANK_V1`), completely eliminating human seeds, timestamp dependencies, and seed-grinding vulnerabilities.
5. **Decoupled Operational Canary**: Synthetic non-roster smoke fixture carrying 0 statistical weight, executing before human root attestation (`sudo`).
6. **Mechanism Identity Preservation**: Supplementary projection confirms that the successor scientific intervention is identical to closed S24C-R3 (`e81935912001f0916cb2f0e53ad808f8fcba3239eae1118adde382b95b4bd878`).
7. **Canonical Hash Commit**: The protocol is sealed into `successor_preregistration_commit_v1.json` with canonical digest `$H_{\text{prereg}} = 1e98486951394f4393727d8ce8fcd181ab84e2739ab1570316216a35260f51e2$`.

---

## 2. Scientific Decision 1 — Primary Estimand (Admissible-Only)

```text
PRIMARY_ESTIMAND =
ARM3_MINUS_ARM2_ON_MODEL_ADMISSIBLE_PROSPECTIVE_DATASET_FAMILIES
```

- **Problem Identified**: In historical N58, 21 out of 58 tasks exceeded the token budget, causing Arm 3 to route to `FALLBACK_MODEL_CONTEXT_BUDGET`. In fallback mode, Arm 3 evaluates the identical baseline program as Arm 2, generating a treatment difference of exactly zero by construction.
- **Scientific Resolution**: Including structural zeros dilutes the treatment effect and changes the estimand. A fallback task provides zero empirical evidence on whether model-authored feature search outperforms deterministic search.
- **Lock**: The primary confirmatory population consists exclusively of tasks for which Arm 3 is exactly `MODEL_ADMISSIBLE`. Tasks routing to `FALLBACK_MODEL_CONTEXT_BUDGET` are strictly **ineligible** for the primary confirmatory roster.
- **Claim Conditionality**: Any future scientific claim is explicitly conditional on schemas satisfying prompt admissibility under the frozen budget.

---

## 3. Scientific Decision 2 — Exact Prompt Admissibility

- Prompt admissibility must **NOT** use heuristic estimates or approximations.
- **Deterministic Evaluation**: Each candidate task must be evaluated using the frozen production context renderer (`vixana.v6.agent_context.AgentPromptRenderer`), tokenizer, and context budget semantics.
- **Budget Ceiling**: Exactly 6,144 tokens (`PROMPT_CONTEXT_BUDGET_TOKENS == 6144`).
- **Outcome-Blind Invariant**: Admissibility checking evaluates schema metadata only. Zero model generations are permitted during admissibility screening.

---

## 4. Scientific Decision 3 — Primary Power Plan ($N=101$) & Rejection of Floor Rescue

### Mathematical Formulation
Under the one-sided paired t-test ($H_0: \mu_d \le 0$ vs $H_1: \mu_d > 0$):
$$\text{NCP} = \frac{\delta}{\sigma} \sqrt{N} = \frac{0.05}{0.20} \sqrt{N} = 0.25 \sqrt{N}$$
$$\text{Power} = 1 - F_{t, N-1, \text{NCP}}(t_{\text{crit}}), \quad t_{\text{crit}} = t_{0.95, N-1}$$

### Exact Non-Central t Power Calculations
- **$N = 101$**: $\text{NCP} = 2.51247$, $t_{\text{crit}} = 1.66023$, **$\text{Power} = 0.802493$** ($\ge 80.0\%$)
- **$N = 100$**: $\text{NCP} = 2.50000$, $t_{\text{crit}} = 1.66039$, **$\text{Power} = 0.798985$** ($< 80.0\%$)
- **$N = 58$**: $\text{NCP} = 1.90394$, $t_{\text{crit}} = 1.67203$, **$\text{Power} = 0.593446$** ($\approx 59.3\%$)

### Critical Correction: No $N=58$ Floor Rescue
The previously suggested fallback ("floor of 58 and run anyway") is **strictly rejected**:
- Running with 58–100 families under the locked conservative assumption $\sigma=0.20$ would provide less than 60% power, directly violating the preregistered 80% power covenant.
- **Locked Invariant**: `MINIMUM_CONFIRMATORY_N = 101`.
- **Hard Stop Condition**: If fewer than 101 independent eligible admissible families survive the frozen selection rules and outcome-blind preflight, execution must halt fail-closed with:
  `INSUFFICIENT_PROSPECTIVE_POPULATION_FOR_LOCKED_POWER_PLAN`
- No rule relaxation, no lower SD substitution, and no fallback task reintroduction is permitted.

### Power Input Provenance
- Target effect $\delta = 0.05$ is independently justified as the minimum meaningful improvement worth maintaining LLM-guided search infrastructure; it does **not** derive from historical N58 estimates.
- Planning dispersion $\sigma = 0.20$ is the conservative prospective planning assumption. In accordance with ICH E9 principles, historical dispersion informs sample size planning, but historical data does not enter the confirmatory test statistic.

---

## 5. Scientific Decision 4 & 5 — Sampling Frame & Eligibility Rules

### Sampling Frame Cutoff
The PRE1 provisional pool (first 1,000 tasks) is discarded. The confirmatory sampling frame is defined prospectively:
- **Platform**: OpenML
- **Task Type**: Supervised Classification (`task_type_id == 1`)
- **Task Status**: Active (`status == "active"`)
- **Temporal Cutoff**: `created_at <= 2026-09-28T00:00:00Z` (`FRAME_CUTOFF_UTC`)
- **Rationale**: Cleanly precedes PRE2 decision locking, preventing retroactive inclusion of newly uploaded tasks.

### The 14 Frozen Eligibility Rules
1. Binary classification only (`NumberOfClasses == 2`).
2. Valid binary log-loss probability target (well-calibrated probabilities).
3. Official active OpenML task with repeat-0 / fold-0 outer split.
4. Usable outer repeat-0 / fold-0 split indices.
5. Sufficient class support (minority class $\ge 50$ samples, imbalance ratio $\le 20:1$).
6. Deterministic ARFF custody possible with stable download checksum.
7. Deterministic Arrow IPC table reconstruction with 100% column parity.
8. Resource ceilings satisfied (refit completes within 300s under standard CPU policy).
9. Exact prompt routing returns `MODEL_ADMISSIBLE` under the 6,144-token budget.
10. No known target leakage under metadata audit.
11. No development exposure (zero matches in the 77-task exposure ledger).
12. No duplicate/derived family contamination.
13. No corrupted or inaccessible dataset.
14. Compatible deterministic execution representation.

---

## 6. Scientific Decision 6 & 7 — Family Isolation & Exposure Ledger

### Connected Component Family Graph
A family edge connects two tasks/datasets if **ANY** of the following edge rules apply:
- **E1**: Same OpenML dataset ID across tasks, splits, or versions.
- **E2**: Same normalized dataset name after canonical string normalization.
- **E3**: Same declared original source citation, author publication, or repository URL.
- **E4**: Column-name multiset Jaccard similarity $\ge 0.80$ AND row count difference $\le 10.0\%$.
- **E5**: Exact canonical row-hash overlap $\ge 20.0\%$ of the smaller dataset.
- **E6**: Explicitly preregistered manual override edges existing prior to enumeration.

### Whole-Family Quarantine & Single Representation
- If **ANY** member of a connected component appears in the development exposure inventory, the **ENTIRE** connected component is permanently excluded.
- Maximum of **one** confirmatory task selected per family.

### Bound Exposure Ledger
The frozen exposure ledger from PRE1 is cryptographically bound into the preregistration commit:
- **Artifact**: `successor_development_exposure_inventory.json`
- **Canonical Digest**: `4abac6a894e0306d0bcec80b26772c3a293300cece3cc121c711548ae5a35302`
- **Scope**: 77 OpenML tasks, 76 unique datasets.

---

## 7. Scientific Decision 8 & 9 — Seedless Selection & No Stratification

### Domain-Separated Deterministic Ranking
To eliminate seed grinding, selection uses fixed domain-separated SHA-256 hashes:
- **Family Rank Formula**:
  $$\text{FamilyHash} = \text{SHA256}(\text{UTF8}(\text{"VIXANA_PROSPECTIVE_FAMILY_RANK_V1"}) \parallel \text{UTF8}(\text{canonical_family_key}))$$
- **Task Rank Formula**:
  $$\text{TaskHash} = \text{SHA256}(\text{UTF8}(\text{"VIXANA_PROSPECTIVE_TASK_RANK_V1"}) \parallel \text{UTF8}(\text{canonical_task_id}))$$
- Ordering is strictly ascending lexical digest order.
- **Anti-Grinding Proof**: No human seed, timestamp, or $H_{\text{prereg}}$ enters the ranking hash. The rank order of families is invariant to protocol iterations.

### Verified Test Vectors
| Entity | Canonical Key | Domain-Separated SHA-256 Digest |
|---|---|---|
| Family | `family_heart_c_49` | `0f7e455a56acdbf1d66950a8f4fd5575f6f59cb0af5db5e4bd61f6c11e6f1002` |
| Family | `family_colic_25` | `815baeaf947bfb1e26520d11ae59b628eb121a432c065c61205b43ebdf8807f5` |
| Family | `family_ionosphere_59` | `d04746357b9dcab51cb94023d94b5c6e057cdd94c827d85a4295ebf39d7180a6` |
| Family | `family_sonar_40` | `e934abdd70186d69a651675fb06face00ec4845db7568f29a610f0d447d9f7b3` |
| Task | `52` | `33698b4cf11d682d965eb9512b32420b4a11438c3ddc1e8f755e87784b61003e` |
| Task | `25` | `56a2f6d43cfde74bc4ab68e928ac7f5f519980770606be6ef95b26a64e54f1ce` |
| Task | `57` | `6be1b59566ec4cd2a1f2bcdbcfb4914eb75006708f93c5d770b024d475b256f4` |
| Task | `42` | `b83d225e2eff1bffefdb905d87bd8b1d863e681b271f85d350993f5e358dcdb0` |
| Task | `39` | `c36f09f7c5cd6e5301756e6de60876dab330ffa8c3e9b77890e9aa455db2dc81` |
| Task | `48` | `cc498f045cc1078bafea8a87422d09cfc5b035c493385dbd6e55bacce8393937` |

### No Stratification
The estimand is uniform over independent eligible dataset families in the frozen sampling frame. No size, feature, class-balance, or domain stratification is permitted.

---

## 8. Information Barrier (B0 through B3)

1. **B0 — Scientific Preregistration Commit (LOCKED NOW)**: Rules, frame cutoff, power plan, eligibility, canary, statistics, and mechanism locked.
2. **B1 — Roster Sealed (PRE3)**: Humans must not inspect raw row contents, dataset descriptions, feature column names, candidate model responses, or search scores. Automated deterministic machinery executes preflight. Human-facing logs are redacted.
3. **B2 — First Confirmatory Launch**: Zero roster replacements permitted. Missing tasks emit `INCOMPLETE`. No complete-case rescue.
4. **B3 — Final Evaluation Archive**: All selected confirmatory tasks permanently development-exposed for all future lineages.

---

## 9. Statistical Protocol & Supportive Analyses

### Primary Protocol
- **Scoring Metric**: Binary Log Loss (clipped to $[10^{-15}, 1 - 10^{-15}]$)
- **Effect Metric**: `SYMMETRIC_RELATIVE_EFFECT/v1`: $\frac{\text{control} - \text{treatment}}{\max(|\text{control}|, |\text{treatment}|, 10^{-15})}$
- **Aggregation**: `UNWEIGHTED_TASK_MEAN` across $N=101$ independent families
- **Confirmatory Test**: `PAIRED_TASK_MEAN_T`, one-sided $H_0: \mu_d \le 0$ vs $H_1: \mu_d > 0$
- **Significance Level**: $\alpha = 0.05$
- **Practical Threshold**: $0.05$
- **Missingness**: Missing task $\to$ `INCOMPLETE`; complete-case rescue $\to$ `FORBIDDEN`.

### Supportive / Secondary Analyses
Supportive analyses may **never** replace the primary test:
1. `SA_01`: Native paired Binary Log Loss difference (mean + 95% CI).
2. `SA_02`: Paired Wilcoxon signed-rank test.
3. `SA_03`: 10,000-sample non-parametric bootstrap CI for mean task effect.
4. `SA_04`: Pretraining-memorization sensitivity using outcome-blind historical metadata (log OpenML run count at cutoff, upload date).

---

## 10. Mechanism Identity vs Experiment Identity

The historical treatment digest `99497c7ad0cdca3ed5f8e9a6b697bca7d9750608a9cda50c1c81763053618dd2` bound population, custody, and runtime qualification. It must not be reinterpreted as roster-independent.

For the successor, a new supplementary concept is established:
```text
vixana.v6.scientific-mechanism-projection/1.0
```
Isolating the scientific intervention (arms, search budget, model weights, prompt templates, grammar, repair ceiling, fallback semantics) from population and governance:
- **Old S24C-R3 Mechanism Projection Digest**: `e81935912001f0916cb2f0e53ad808f8fcba3239eae1118adde382b95b4bd878`
- **Successor Candidate Mechanism Projection Digest**: `e81935912001f0916cb2f0e53ad808f8fcba3239eae1118adde382b95b4bd878`
- **Result**: **EXACT MATCH**.
- **Allowed Continuity Language**: "The successor uses the same scientific mechanism as the closed S24C-R3 experiment."

---

## 11. Operational Canary Contract & Sequencing

- **Role**: `NON_INFERENTIAL_OPERATIONAL_SAFETY_GATE`
- **Statistical Weight**: `0` (Emits zero `TaskEffectEvidence` records)
- **Dataset Role**: `OPERATIONAL_FIXTURE` (Synthetic non-roster tabular fixture)
- **Model Quality Judgment**: Strictly Forbidden (automated schema validity check only)
- **Registry Separation**: Canary fits/sends execute in an isolated canary namespace, never entering confirmatory Registry or Census.
- **Root-Attestation Sequencing**:
  ```text
  1. Operational Canary (Ordinary User)
     │
     ▼ Green PASS
  2. Seal Canary Receipt
     │
     ▼
  3. Human Root Attestation (sudo)
     │
     ▼ Within 120s window (Zero human steps)
  4. Ordinary-User Runtime Readiness Verification
     │
     ▼
  5. Protected Confirmatory Preflight
     │
     ▼
  6. Mint ExecutionCommitment
     │
     ▼
  7. Confirmatory Campaign Launch
  ```
- **Max Age**: `CANARY_MAX_AGE = OPEN_GOVERNANCE_DECISION`.

---

## 12. Runtime Architecture & Fail-Closed Enforcement

- **Preferred Architecture**: `OperationalCanaryRunner` separate from `SuccessorRunner`. `SuccessorRunner` remains the full-roster confirmatory runner.
- **Fail-Closed Priority**: Fail-closed enforcement takes priority over "additive only". Confirmatory execution must mechanically verify the sealed canary receipt before `ExecutionCommitment` minting.
- **Legacy Canary**: S17B1 canary helper in `gate6_orchestration.py` quarantined; static and dynamic tests must prove it unreachable.
- **Requalification**: Any future production source modification alters runtime identity from `89ecc1b1...` and requires a fresh Qualification Campaign (Q1-R17).

---

## 13. Canonical Pre-Registration Hash ($H_{\text{prereg}}$)

The canonical decision artifact has been compiled, canonicalized, and hashed:
- **Canonical Master Artifact**: [`successor_preregistration_commit_v1.json`](file:///home/shady/Vixana%20V6/backend/outputs/successor_preparation/successor_pre2/successor_preregistration_commit_v1.json)
- **Pre-Registration Hash**:
  ```text
  H_PREREG = 1e98486951394f4393727d8ce8fcd181ab84e2739ab1570316216a35260f51e2
  ```
- **External Timestamp Status**: `PENDING_EXTERNAL_TIMESTAMP`
- **External Timestamp Required**: `YES`

---

## 14. Final Acceptance Matrix (50 / 50 YES)

| # | Check / Invariant | Status | Evidence |
|---|---|---|---|
| 1 | S24C-R3 unchanged? | **YES** | S24C-R3 formal closure intact on disk. |
| 2 | N58 unchanged? | **YES** | N58 classified as development/regression only. |
| 3 | production source unchanged? | **YES** | git status clean; runtime `89ecc1b1...` 90 files. |
| 4 | old authorities unchanged? | **YES** | Authorities `afcd398d...` and `230a609b...` unconsumed. |
| 5 | admissible-only estimand locked? | **YES** | `successor_primary_estimand_v1.json`. |
| 6 | fallback tasks excluded from primary population? | **YES** | `FALLBACK_MODEL_CONTEXT_BUDGET` excluded. |
| 7 | exact 6144-token routing eligibility defined? | **YES** | Exact tokenizer/builder evaluation required. |
| 8 | delta=.05 locked? | **YES** | `planning_target_effect_delta = 0.05`. |
| 9 | SD=.20 locked? | **YES** | `planning_standard_deviation_sigma = 0.20`. |
| 10 | target power=.80 locked? | **YES** | `target_power = 0.80`. |
| 11 | N_target=101 independently recomputed? | **YES** | Exact noncentral-t power = 0.802493 at $N=101$. |
| 12 | no N58 floor rescue? | **YES** | Floor rescue explicitly forbidden; $N=58$ power is only 0.593. |
| 13 | fewer than 101 => hard stop? | **YES** | `INSUFFICIENT_PROSPECTIVE_POPULATION` hard stop rule locked. |
| 14 | full-frame rule frozen? | **YES** | All active OpenML classification tasks at cutoff T. |
| 15 | frame cutoff frozen? | **YES** | `FRAME_CUTOFF_UTC = 2026-09-28T00:00:00Z`. |
| 16 | eligibility rules frozen? | **YES** | 14 rules locked in preregistration commit. |
| 17 | family graph E1-E6 frozen? | **YES** | `successor_family_definition_v1.json`. |
| 18 | exposure ledger bound? | **YES** | Bound canonical digest `4abac6a894e0306d0bcec80b26772c3a293300cece3cc121c711548ae5a35302`. |
| 19 | one task per family? | **YES** | Max 1 confirmatory task per connected component. |
| 20 | seedless hash ranking locked? | **YES** | Domain-separated SHA-256 with verified test vectors. |
| 21 | no stratification? | **YES** | Uniform sampling across eligible frame. |
| 22 | B0-B3 information barriers locked? | **YES** | `successor_information_barrier_v1.json`. |
| 23 | primary statistics locked? | **YES** | Binary Log Loss, Symmetric Relative Effect, Paired t-test. |
| 24 | supportive statistics clearly secondary? | **YES** | 4 secondary analyses explicitly marked supportive only. |
| 25 | historical effect not used for delta? | **YES** | $\delta=0.05$ independently justified. |
| 26 | mechanism identity separated from historical treatment digest? | **YES** | New `MECHANISM_IDENTITY` concept defined. |
| 27 | old mechanism projection can be recomputed read-only? | **YES** | Readback matches digest `e8193591...` exactly. |
| 28 | canary explicitly non-inferential? | **YES** | Role `NON_INFERENTIAL_OPERATIONAL_SAFETY_GATE`. |
| 29 | canary dataset permanently non-roster? | **YES** | Synthetic non-roster fixture locked. |
| 30 | canary evaluator weight zero? | **YES** | 0 weight; 0 `TaskEffectEvidence` emitted. |
| 31 | separate canary registry required? | **YES** | Distinct isolated canary namespace required. |
| 32 | root-attestation ordering locked? | **YES** | Canary first under ordinary user, then root attestation. |
| 33 | post-attestation automation requirement locked? | **YES** | Zero human steps between attestation and launch. |
| 34 | canary max-age left explicit/open if not already justified? | **YES** | `CANARY_MAX_AGE = OPEN_GOVERNANCE_DECISION`. |
| 35 | SuccessorRunner kept full-roster conceptually? | **YES** | `SuccessorRunner` remains full-roster runner. |
| 36 | fail-closed canary enforcement requirement recorded? | **YES** | Fail-closed check prioritized over additive-only. |
| 37 | legacy canary must be unreachable? | **YES** | S17B1 quarantined; reachability tests required. |
| 38 | runtime requalification requirement recorded? | **YES** | Fresh Q1-R17 campaign required upon future source edit. |
| 39 | H_prereg canonical artifact produced? | **YES** | `successor_preregistration_commit_v1.json` produced with digest `1e98486951394f4393727d8ce8fcd181ab84e2739ab1570316216a35260f51e2`. |
| 40 | H_prereg computed exactly once? | **YES** | Single deterministic canonicalization. |
| 41 | no final frame enumeration after H_prereg? | **YES** | Halted before full-frame enumeration. |
| 42 | no final roster selected? | **YES** | `FINAL_ROSTER_SELECTED: NO`. |
| 43 | no source modification? | **YES** | `PRODUCTION_SOURCE_MODIFICATIONS: 0`. |
| 44 | no new custody manifests? | **YES** | 0 custody manifests created. |
| 45 | no experiment ID assigned? | **YES** | `SUCCESSOR_EXPERIMENT_ID: UNASSIGNED`. |
| 46 | no model sends? | **YES** | 0 model sends executed. |
| 47 | no fits? | **YES** | 0 fits executed. |
| 48 | no root attestation? | **YES** | 0 sudo calls executed. |
| 49 | external timestamp still pending? | **YES** | `H_PREREG_EXTERNAL_TIMESTAMP_REQUIRED: YES`. |
| 50 | next step not started? | **YES** | `NEXT_STEP_STARTED: NO`; stopped at `WAITING_FOR_EXTERNAL_PREREG_TIMESTAMP`. |

---

## 15. Absolute Stop & Conclusion

```text
STEP_STATUS:
PASS

FINAL_CLASSIFICATION:
SUCCESSOR_PROSPECTIVE_SCIENTIFIC_DESIGN_LOCKED

PRIMARY_ESTIMAND:
MODEL_ADMISSIBLE_ARM3_MINUS_ARM2

PLANNING_DELTA:
0.05

PLANNING_SD:
0.20

TARGET_POWER:
0.80

TARGET_N:
101

SELECTION:
SEEDLESS_DETERMINISTIC_FAMILY_HASH

FINAL_ROSTER_SELECTED:
NO

SUCCESSOR_EXPERIMENT_ID:
UNASSIGNED

PRODUCTION_SOURCE_MODIFICATIONS:
0

H_PREREG:
1e98486951394f4393727d8ce8fcd181ab84e2739ab1570316216a35260f51e2

H_PREREG_EXTERNAL_TIMESTAMP_REQUIRED:
YES

SUCCESSOR_IMPLEMENTATION_STARTED:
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
WAITING_FOR_EXTERNAL_PREREG_TIMESTAMP
```
