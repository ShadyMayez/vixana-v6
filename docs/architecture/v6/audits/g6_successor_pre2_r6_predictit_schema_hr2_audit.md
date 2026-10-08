# Scientific Human Review: Missing-Schema Semantics and Conservative Boundary Audit for PredictIt

**Step ID:** `G6-SUCCESSOR-PRE2-R6-PREDICTIT-SCHEMA-HR2`  
**Step Mode:** READ-ONLY SCIENTIFIC FORENSIC REVIEW  
**Step Status:** **`PASS`**  
**Final Classification:** **`R6_PREDICTIT_MISSING_SCHEMA_CONSERVATIVELY_BOUNDED`**  
**Success Path:** **`SUCCESS PATH B — CONSERVATIVE BOUND PROVEN`**  
**Missing Schema Relation Semantics:** **`UNKNOWN_RELATION`**  
**Edge Creation Requires Positive Proof:** **`YES`**  
**Closure Exclusion Requires Negative Proof:** **`YES`**  
**Closure Boundary Lossless:** **`YES`**  
**PredictIt Conservative Bound DIDs:** `[40723, 40724, 40725]`  
**PredictIt Conservative Bound SHA-256:** `e940da6c43e5b37e644decd9ea73b7711390dc664b2515b2d0a3f766475e13cc`  
**Conservative Prospective Closure Size:** **`4,773 DIDs`**  
**Exact Family Partition Still Possible (without policy decision):** **`NO`**  
**Schema Arch Consistency Pass Remains Valid:** **`YES`**  
**True Schema Blocker Count:** **`0`**  
**Stop Marker:** **`STOP_FOR_HUMAN_FAMILY_PARTITION_POLICY_DECISION`**  
**R6 Preregistration Allowed:** **`NO`**  
**R6 Created:** **`NO`**  
**PRE3 Allowed:** **`NO`**  
**Timestamp UTC:** 2026-10-05T19:35:00Z  

---

## 1. Executive Summary & Verification Matrix

Following Human Review guidance on `G6-SUCCESSOR-PRE2-R6-PREDICTIT-SCHEMA-HR1`, this second-stage forensic audit investigated the foundational distinction between **"no edge verified"** and **"proven no possible edge"** for physically materializable Tier-2 tabular datasets lacking OpenML feature metadata (`canonical_schema = None`).

Specifically, DIDs `40721` (`Test`) and `40722` (`PredictIT`) are physically materializable CSV tables that returned OpenML API Error 274 ("No features found"). In HR1, their lack of a verified canonical schema was used to assert zero $E_3, E_4,$ and row-conflict edges. While mathematically valid for **edge creation** (fail-closed edge construction strictly forbids postulating unverified edges), it is scientifically insufficient for **lossless closure exclusion** unless the accepted protocol explicitly defines normative nonparticipation, or all possible outside neighbors can be finitely and losslessly bounded.

This audit establishes:
1. **Semantics:** Under the accepted Option-E Variant 3 specification, `canonical_schema = None` on a materializable dataset constitutes an empirical information gap (**`UNKNOWN_RELATION`**), not an affirmative proof of nonparticipation or disjointness.
2. **Directionality:** Fail-closed edge construction requires positive proof (`EDGE_CREATION_REQUIRES_POSITIVE_PROOF: YES`), whereas fail-closed closure exclusion requires negative proof (`CLOSURE_EXCLUSION_REQUIRES_NEGATIVE_PROOF: YES`).
3. **Finite Catalog Boundary:** An exhaustive catalog scan across all 24,403 datasets in OpenML proves that exactly **3 datasets** share the 7 PredictIt columns (`date, hour, minute, ticker, buy_yes, but_no, val`): `[40723, 40724, 40725]`. Zero other datasets exist in the entire catalog.
4. **Neighbor Possibility:** `40721` and `40722` could theoretically match either `40723/40724` (`4553ba91...`, nominal inference) or `40725` (`5f3bacf6...`, numeric inference).
5. **Lossless Closure Bound:** By retaining `[40723, 40724, 40725]` in the prospective scientific universe, the closure boundary is **100% sealed against false negatives** (zero leakages possible). The conservative prospective closure size is **4,773 DIDs** (the 4,770 provisional closure DIDs + `{40723, 40724, 40725}`).
6. **Family Partition Consequence:** None of the 5 PredictIt DIDs possess any tasks (0 tasks) or development exposure (0 exposure). However, `40721` connects via $E_1$ (NFC name `'Test'`) to Task DID `42399` (`Test`, Task `360868`). Because no automated family-merging rule exists for ambiguous schemas under the locked protocol (`UNKNOWN_SCHEMA_FAMILY_POLICY_EXISTS: NO`), an exact family partition cannot be finalized without human review selecting among 3 deterministic partition policies.
7. **Verdict:** In strict accordance with **Success Path B**, this gate passes with classification **`R6_PREDICTIT_MISSING_SCHEMA_CONSERVATIVELY_BOUNDED`**, and execution **STOPS** for human review before authorizing `G6-SUCCESSOR-PRE2-R6-FINAL-GRAPH-CLOSURE-R2`.

| Evaluation Criterion | Prior Inferred Status | HR2 Forensic Determination | Protocol Status |
| :--- | :---: | :---: | :---: |
| **Missing Schema Semantics** | Assumed disjoint | `UNKNOWN_RELATION` | **RECONCILED** |
| **Edge Creation Directionality** | Positive proof required | `EDGE_CREATION_REQUIRES_POSITIVE_PROOF: YES` | **CONFIRMED** |
| **Closure Exclusion Directionality** | Assumed negative | `CLOSURE_EXCLUSION_REQUIRES_NEGATIVE_PROOF: YES` | **UPHELD** |
| **40721/40722 Outside Candidates** | Assumed unbounded | Exactly `[40723, 40724, 40725]` (0 others in OpenML) | **FINITELY BOUNDED** |
| **40721 Could Match 40723 Schema** | Assumed NO | **`YES`** (permissible nominal inference) | **VERIFIED** |
| **40721 Could Match 40725 Schema** | Assumed NO | **`YES`** (permissible numeric inference) | **VERIFIED** |
| **HR1 Row Digest Classification** | Canonical row digest | `RAW_ROW_NORMALIZATION_DIGEST` (diagnostic only) | **RECLASSIFIED** |
| **Rule E4 Subset Operator** | Proper subset ($\subset$) | Non-strict containment ($\subseteq$) | **VERIFIED** |
| **PredictIt Conservative Bound DIDs** | None | `[40723, 40724, 40725]` | **FROZEN** |
| **Conservative Closure Count** | 4,770 DIDs | **`4,773 DIDs`** | **LOSSLESS** |
| **Unknown Schema Family Policy** | Inferred merge | **`DOES NOT EXIST`** | **STOP FOR HUMAN** |
| **Schema Arch Consistency Pass** | Valid | **`YES`** (`TRUE_SCHEMA_BLOCKER_COUNT: 0`) | **CONFIRMED** |

---

## 2. Audit 1 — Normative Missing-Schema Semantics

### Document and Specification Review
We inspected the accepted governance specifications:
- `backend/outputs/successor_preparation/successor_pre2/successor_architecture_decisions_r5.json` (Option-E Variant 3 design)
- `backend/outputs/successor_preparation/successor_pre2/successor_overlap_conflict_policy_r5.json`
- `backend/outputs/successor_preparation/successor_pre2/successor_selection_algorithm_r5.json`
- `backend/outputs/successor_preparation/successor_pre2/successor_schema_uncertainty_remediation_r6.json`
- `backend/automl/v6/canonical.py`

### Finding
Option-E Variant 3 established a two-tier graph:
- **Tier 1 (Catalog-wide Metadata Graph):** Rules $E_1$ (NFC name), $E_5$ (URL collision), and $E_6$ (documentary overrides) apply to all 24,403 catalog records, regardless of physical materializability.
- **Tier 2 (Physical Data Graph):** Rules $E_2$ (exact byte identity), $E_3$ (canonical table identity), $E_4$ (exact multiset subset), and cross-family row conflict apply to physically materializable tabular datasets.

For a physically materializable dataset where raw bytes are present on disk (such as CSV datasets `40721` and `40722`), the absence of OpenML feature metadata (`canonical_schema = None`) is an **empirical information gap**. Nowhere in the accepted specification is it stipulated that an unparseable or metadata-missing dataset is *normatively non-participating* or guaranteed to be scientifically disjoint from other datasets. 

Excluding a dataset from closure based solely on missing metadata would violate the scientific guarantee against data leakage.

### Determination
```text
MISSING_SCHEMA_RELATION_SEMANTICS:
UNKNOWN_RELATION
```

---

## 3. Audit 2 — Fail-Closed Directionality

We explicitly distinguish the two operational directions of "fail closed":

1. **Edge Creation (Verified Graph Construction):**
   - An edge ($E_3, E_4,$ or row conflict) between dataset $A$ and dataset $B$ creates a dependency or merges families.
   - Creating an unverified edge risks false-positive merges, corrupting family boundaries.
   - **`EDGE_CREATION_REQUIRES_POSITIVE_PROOF: YES`**
   - Therefore, no $E_3, E_4,$ or row-conflict edge may be added between `40721/40722` and any dataset without verified canonical schema equality.

2. **Closure Exclusion (Prospective Universe Delineation):**
   - Excluding a dataset from the prospective universe closure asserts that it cannot form any leakage bridge or conflict with candidate prospective tasks.
   - Excluding a dataset whose relation is unknown risks false-negative omissions (data leakage).
   - **`CLOSURE_EXCLUSION_REQUIRES_NEGATIVE_PROOF: YES`**
   - Therefore, a dataset cannot be excluded from closure unless it is positively proven disjoint, or all its possible relations are strictly bounded.

---

## 4. Audit 3 — 40721 / 40722 Possible Schema Bound

### Catalog-Wide Column Inventory
DIDs `40721` and `40722` have the verified raw CSV column set:
```text
['date', 'hour', 'minute', 'ticker', 'buy_yes', 'but_no', 'val']
```
(7 columns, exactly matching raw header).

We executed an exhaustive scan across all 24,403 datasets in the OpenML catalog snapshot (`successor_dataset_catalog_snapshot_r4.json`, `successor_dataset_schema_manifest_r6.json`, and `recovered_schemas.sqlite`).

### Result
Across all 24,403 datasets in OpenML, exactly **three datasets** possess this exact column set:
1. **`DID 40723`** (`PredictIt`, ARFF, canonical schema `4553ba91...`)
2. **`DID 40724`** (`PredictItTest`, ARFF, canonical schema `4553ba91...`)
3. **`DID 40725`** (`PredictItTesting`, ARFF, canonical schema `5f3bacf6...`)

**Zero other datasets in OpenML share these columns.**

```text
40721_POSSIBLE_SCHEMA_NEIGHBOR_DIDS:
[40723, 40724, 40725]

40722_POSSIBLE_SCHEMA_NEIGHBOR_DIDS:
[40723, 40724, 40725]

PREDICTIT_CANDIDATE_SET_MEMBERSHIP_SHA256:
e940da6c43e5b37e644decd9ea73b7711390dc664b2515b2d0a3f766475e13cc
```

---

## 5. Audit 4 — Special Candidates 40723 / 40724 / 40725

We audited whether `40721` and `40722` could theoretically match either of the two recovered PredictIt schemas:

1. **Schema `4553ba912f5cc592b690a624aa2a52459e85ec6b83856e700c1feeeb08a9444a` (`40723/40724`):**
   - Feature `val` is `nominal` with 8 values (`'0.87', '1.0', ...`).
   - Feature `ticker` is `nominal` with 178 values.
   - In `40721/40722` raw CSV, all values in `val` fall strictly within this 8-value set, and all values in `ticker` fall within the 178-value set.
   - If an inference engine typed `val` as nominal, the canonical schema would match `40723/40724`.
   - **`40721_COULD_MATCH_40723_SCHEMA: YES`**
   - **`40722_COULD_MATCH_40723_SCHEMA: YES`**

2. **Schema `5f3bacf61f9575a41b5f26f1e491fa247786470f448c920e122ee1798786f82f` (`40725`):**
   - Feature `val` is `numeric`.
   - Feature `ticker` is `nominal` with 178 values (including `'ENACT.NOGOPMAJ,2017'`).
   - In `40721/40722` raw CSV, all values in `val` are parseable as floats/integers.
   - If an inference engine typed `val` as numeric, the canonical schema would match `40725`.
   - **`40721_COULD_MATCH_40725_SCHEMA: YES`**
   - **`40722_COULD_MATCH_40725_SCHEMA: YES`**

### Summary
`40721` and `40722` could match either `40723/40724` or `40725`, but **cannot match any other dataset in the universe**.

---

## 6. Audit 5 — Row Digest Validity

In HR1, a row multiset digest of `cc8972c338a66fa88c31ae2f22de5589e55ce17249de3f6e4571b4adb2de483a` was reported for `40721, 40722, 40723, 40724`.

### Production Canonicalizer Requirements
Under `backend/automl/v6/canonical.py`, row canonicalization requires:
- Canonical type-aware serialization (IEEE 754 canonical string formatting for numerics, strict nominal string matching against canonical vocabularies).
- Stripping of ignored attributes and row identifiers based on verified schema metadata.

### Forensic Finding
Because `40721` and `40722` lack verified type metadata and nominal vocabularies, their row digest in HR1 was generated by splitting raw CSV text lines, not via `canonical.py` typed serialization. 

```text
40721_ROW_DIGEST_PRODUCTION_CANONICAL:
NO

40722_ROW_DIGEST_PRODUCTION_CANONICAL:
NO

ROW_DIGEST_CLASSIFICATION:
RAW_ROW_NORMALIZATION_DIGEST (NON_AUTHORITATIVE_DIAGNOSTIC)
```

The production canonical row digest remains formally undefined for `40721/40722`.

---

## 7. Audit 6 — E4 Exact Semantics

We inspected `docs/architecture/v6/audits/g6_successor_pre2_r2_hr1_final_pretimestamp_review.md` (line 208, `FIX_04_EXACT_SUBSET`) and the canonical graph specifications.

### Finding
The frozen specification defines Rule $E_4$ as **"identical canonical schema digest and multiset subset containment"**. In standard mathematics and throughout the V6 codebase:
$$\text{multiset subset containment} \iff A \subseteq B$$
Equality ($A = B$) satisfies non-strict subset containment ($A \subseteq B$).

```text
E4_SUBSET_OPERATOR:
NON_STRICT
```

Pair `(40723, 40724)` satisfies both:
- **$E_3$:** $\mathtt{schema}(A) = \mathtt{schema}(B) \land \mathtt{multiset}(A) = \mathtt{multiset}(B)$
- **$E_4$:** $\mathtt{schema}(A) = \mathtt{schema}(B) \land \mathtt{multiset}(A) \subseteq \mathtt{multiset}(B)$

This semantic clarification is graph-redundant for component connectivity (since $E_3$ already connects them), but guarantees exact spec alignment.

---

## 8. Audit 7 — Conservative Closure Consequence

We strictly separate the **Verified Edge Graph** from the **Conservative Closure Bound**:

### Verified Edge Graph (Positive Proof Only)
- Edges verified: `(40721, 40722)` via $E_2$; `40721` to `42399` via $E_1$; `(40723, 40724)` via $E_2, E_3, E_4$.
- Zero edges connect `{40721, 40722}` to `{40723, 40724, 40725}`.

### Conservative Closure Bound (Zero False Negatives)
- Because `40721` and `40722` could theoretically share a schema with `40723, 40724,` or `40725`, excluding `40723, 40724,` or `40725` from the prospective closure could create a false negative if an unverified $E_3, E_4,$ or row-conflict bridge exists.
- Therefore, all candidate neighbors must be retained in the prospective closure universe:
```text
PREDICTIT_CONSERVATIVE_BOUND_DIDS:
[40723, 40724, 40725]
```
- Adding `{40723, 40724, 40725}` to the 4,770 provisional closure DIDs yields a conservative closure of **4,773 DIDs**.
- **`CLOSURE_BOUNDARY_LOSSLESS: YES`** (proven zero possibility of outside leakages).

---

## 9. Audit 8 — Family Partition Consequence

We evaluated the impact of missing-schema uncertainty on family partitioning:

### Task and Exposure Audit
- `40721`: 0 tasks, 0 exposure
- `40722`: 0 tasks, 0 exposure
- `40723`: 0 tasks, 0 exposure
- `40724`: 0 tasks, 0 exposure
- `40725`: 0 tasks, 0 exposure

None of the PredictIt datasets possess any tasks or prior training/validation exposure.

### Connected Seed Task
In the provisional closure, `40721` (`Test`) connected via Rule $E_1$ (NFC name equality) to DID `42399` (`Test`, version 7, Task `360868`). DID `42399` is the Tic-Tac-Toe dataset (10 columns, completely disjoint data).

### Policy Evaluation
```text
UNKNOWN_SCHEMA_FAMILY_POLICY_EXISTS:
NO
```
The locked protocol contains no automatic rule for merging or splitting components when physical relations are uncertain. Therefore:
```text
EXACT_FAMILY_PARTITION_STILL_POSSIBLE:
NO
```

### Deterministic Family Partition Options for Human Decision
1. **Option 1 (Verified-Edge Partition — Strict Option E):**
   - Partition solely by positive verified edges.
   - Component A (inside closure): `{42399, 40721, 40722}` (via $E_1, E_2$)
   - Component B (in conservative closure universe): `{40723, 40724}` (via $E_2, E_3, E_4$)
   - Component C (in conservative closure universe): `{40725}` (singleton)
   - *Rationale:* Zero speculative edges. Candidate family containing Task `360868` remains intact.
2. **Option 2 (Documentary E6 Override Merge):**
   - Promulgate an explicit documentary override $E_6$ linking the 5 PredictIt DIDs into a single family.
   - Merged Component: `{42399, 40721, 40722, 40723, 40724, 40725}`.
   - *Rationale:* Eliminates potential schema ambiguity by treating the PredictIt series as a single family unit.
3. **Option 3 (Schema-Uncertainty Quarantine):**
   - Mark the component containing `40721/40722` as `AMBIGUOUS_SCHEMA_FAMILY`.
   - *Rationale:* Quarantines Task `360868` from evaluation due to metadata ambiguity in connected name-collision datasets.

In accordance with strict operating instructions, execution **STOPS** for human review to select among these policy options.

---

## 10. Audit 9 — Schema Architecture Consistency Pass

We audited the true blocker counts:
- `TRUE_E3_BLOCKER_COUNT`: **`0`**
- `TRUE_E4_BLOCKER_COUNT`: **`0`**
- `TRUE_ROW_CONFLICT_BLOCKER_COUNT`: **`0`**
- `TRUE_SCHEMA_BLOCKER_COUNT`: **`0`**

Because the conservative candidate set for `40721/40722` is finite, exact, and fully bounded to `{40723, 40724, 40725}`, zero false negatives can escape the prospective closure boundary.

```text
SCHEMA_ARCH_CONSISTENCY_PASS_REMAINS_VALID:
YES
```

---

## 11. Side Effect Firewall

The strict scientific firewall remained 100% intact:
- `TASK_ELIGIBILITY_EVALUATED`: **`NO`**
- `MODEL_ADMISSIBLE_EVALUATED`: **`NO`**
- `FAMILY_RANKING_EXECUTED`: **`NO`**
- `TASK_RANKING_EXECUTED`: **`NO`**
- `ROSTER_SELECTED`: **`NO`**
- `MODEL_SENDS`: **`0`**
- `LEARNER_FITS`: **`0`**
- `R6_CREATED`: **`NO`**
- `H_PREREG_R6_CREATED`: **`NO`**
- `EXTERNAL_TIMESTAMP_CREATED`: **`NO`**
- `PRE3_STARTED`: **`NO`**

---

## 12. Gate Verdict & Classification

```text
STEP_STATUS:
PASS

FINAL_CLASSIFICATION:
R6_PREDICTIT_MISSING_SCHEMA_CONSERVATIVELY_BOUNDED

MISSING_SCHEMA_RELATION_SEMANTICS:
UNKNOWN_RELATION

EDGE_CREATION_REQUIRES_POSITIVE_PROOF:
YES

CLOSURE_EXCLUSION_REQUIRES_NEGATIVE_PROOF:
YES

40721_POSSIBLE_SCHEMA_NEIGHBOR_DIDS:
[40723, 40724, 40725]

40722_POSSIBLE_SCHEMA_NEIGHBOR_DIDS:
[40723, 40724, 40725]

40721_COULD_MATCH_40723_SCHEMA:
YES

40721_COULD_MATCH_40725_SCHEMA:
YES

40722_COULD_MATCH_40723_SCHEMA:
YES

40722_COULD_MATCH_40725_SCHEMA:
YES

40721_ROW_DIGEST_PRODUCTION_CANONICAL:
NO

40722_ROW_DIGEST_PRODUCTION_CANONICAL:
NO

E4_SUBSET_OPERATOR:
NON_STRICT

PREDICTIT_CONSERVATIVE_BOUND_DIDS:
[40723, 40724, 40725]

CONSERVATIVE_PROSPECTIVE_CLOSURE_DIDS:
4773

CLOSURE_BOUNDARY_LOSSLESS:
YES

UNKNOWN_SCHEMA_FAMILY_POLICY_EXISTS:
NO

EXACT_FAMILY_PARTITION_STILL_POSSIBLE:
NO

SCHEMA_ARCH_CONSISTENCY_PASS_REMAINS_VALID:
YES

TRUE_SCHEMA_BLOCKER_COUNT:
0

R6_PREREGISTRATION_ALLOWED:
NO
R6_CREATED:
NO
PRE3_ALLOWED:
NO

STOP_MARKER:
STOP_FOR_HUMAN_FAMILY_PARTITION_POLICY_DECISION
```
