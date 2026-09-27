# G6-S24C-PRE20 TREATMENT IDENTITY BOUNDARY REMEDIATION REPORT

## A. Status

- **Step ID**: `G6-S24C-PRE20`
- **Title**: Pre-S24C Treatment Identity Boundary Correction — Scientific-Behavior Projection, Governance Separation, Mutation Completeness, and Fresh Runtime Seal
- **Mode**: `FORENSIC → CONTRACT REMEDIATION → TDD → SECURITY → VERIFICATION`
- **Scientific Status**: `PRE-FREEZE CONTRACT CORRECTION`
- **Step Status**: `PASS`
- **Final Classification**: `TREATMENT_IDENTITY_GOVERNANCE_BOUNDARY_REMEDIATED`
- **Ready for Fresh Runtime Qualification**: `YES`
- **Ready for S24C Freeze**: `NO`
- **S24C Frozen**: `NO`
- **Next Step Started**: `NO`

---

## B. PER1 Defect

During the Protected Execution Readiness Gate (`G6-S24C-PER1`), protected custody, plausible bypass rejection, SIGKILL during physical fit, mid-HTTP server termination, interrupted Census accounting, and detached reconstruction all passed with complete fidelity. However, an adversarial probe exposed a fundamental pre-freeze contract coupling defect in [`backend/automl/v6/final_scientific_specification.py`](file:///home/shady/Vixana%20V6/backend/automl/v6/final_scientific_specification.py):

```python
def scientific_treatment_digest_v6(value: object) -> str:
    return scientific_spec_digest_v6(value)
```

Because `scientific_treatment_digest_v6` aliased `scientific_spec_digest_v6`, any mutation to execution governance, runtime qualifications, execution-root custody, or external artifact file paths directly altered the **scientific treatment identity**, despite zero change in scientific methodology, data population, search parameters, model behavior, or evaluation rules.

This violated the architectural boundary established during the V6 design review:
- **Scientific Treatment Identity**: Identifies all and only parameters that affect the actual scientific treatment, population, search space, feature generation, model options, routing, and statistical evaluation.
- **Execution Governance & Evidence**: Mandatory cryptographic bindings ensuring runtime qualification, root custody, Census accounting, and auditability. These must be bound by the Scientific Specification and Freeze Record, but must not alter the treatment identity itself.

Because S24C has never been frozen, zero real scientific specifications exist, zero real treatment digests exist, and zero confirmatory executions have occurred, PRE20 safely corrected this boundary prior to freeze.

---

## C. Field Classification

An exhaustive semantic leaf-field classification of the entire V6 Scientific Specification schema (`SPEC_FIELDS`) was conducted and sealed in [`backend/outputs/successor_preparation/pre20/pre20_leaf_field_classification.json`](file:///home/shady/Vixana%20V6/backend/outputs/successor_preparation/pre20/pre20_leaf_field_classification.json).

Exactly 155 leaf fields were classified into four non-overlapping categories:

| Category | Description | Field Count |
|---|---|---|
| **A. SCIENTIFIC_BEHAVIOR** | Directly defines scientific treatment, population, custody splits, search parameters, model configuration, routing, fallback, or evaluation statistics | 91 |
| **B. EXECUTION_GOVERNANCE_OR_EVIDENCE** | Governs execution custody, runtime qualification, inventory/receipt refs, resource memory/watchdog bounds, or audit contracts | 58 |
| **C. DERIVED_IDENTITY** | Derived cryptographic identities of scientific inputs (`population.roster_digest`, `routing.routing_identity`, `routing.prompt_payload_graph_identity`, `model.generation_semantics_identity`, `statistics.statistical_plan_digest`) | 5 |
| **D. METADATA_WITH_NO_SEMANTIC_EFFECT** | Top-level operational tag (`artifact_classification`) | 1 |
| **Total** | | **155** |

### Section Classification Summary

1. `schema_version`: Category B (Governance binding)
2. `artifact_classification`: Category D (Top-level metadata)
3. `experiment` (5 fields): Category A (Scientific behavior)
4. `population` (5 fields):
   - `roster_id`, `ordered_task_ids[]`, `planned_task_count`: Category A
   - `roster_digest`: Category C (Derived identity of roster)
   - `roster_artifact` (4 fields: path, schema_version, raw_sha256, canonical_digest): Category B (Evidence ref)
5. `custody` (14 fields):
   - `source_kind`, `split_protocol_id`, `outer_repeat`, `outer_fold`, `inner_train_fraction`, `inner_test_fraction`, `inner_split_method`, `inner_seed`: Category A
   - `entries[]` (6 fields per entry: task_id, snapshot_manifest_digest, task_manifest_digest, role_assignment_digest, split_manifest_digest, source_arff_sha256): Category A
6. `arms` (3 fields): Category A (Scientific behavior)
7. `lifecycle` (2 fields): Category A (Scientific behavior)
8. `search` (7 fields): Category A (Scientific behavior)
9. `routing` (5 fields):
   - `model_admissible_task_ids[]`, `context_fallback_task_ids[]`: Category A
   - `routing_identity`, `prompt_payload_graph_identity`: Category C (Derived identities)
   - `context_projection` (4 fields): Category B (Evidence ref)
10. `feature_identity` (7 fields):
    - `tasks_checked`, `features_checked`, `collision_counts` (source, display, execution, storage, ambiguous_reference): Category A
    - `attestation` (4 fields): Category B (Evidence ref)
11. `model` (19 fields):
    - `name`, `digest`, `metadata_identity`, `runtime_bundle_identity`, `server_version`, `external_attestor_identity`, `readiness_policy_identity`, `generation_semantics_schema`, `generation_options` (seed, num_ctx, num_predict, temperature, top_p, top_k, stream, format_schema_digest), `identity_bound_omitted_behavior_count`, `unbound_behaviors[]`: Category A
    - `generation_semantics_identity`: Category C (Derived identity)
    - `generation_semantics_artifact` (4 fields): Category B (Evidence ref)
12. `fallback` (5 fields): Category A (Scientific behavior)
13. `materialization` (7 fields): Category B (Evidence & execution governance)
    - `inventory` (4 fields): Category B
    - `classification`, `parity_attestation_inventory_digest`, `parity_checker_identity`, `source_kind`, `execution_representation`, `materializer_identity`: Category B
14. `pre_registration` (9 fields): Category B (Evidence refs `request`, `result`, and status)
15. `runtime` (7 fields): Category B (Qualified runtime binding and `qualification` ref)
16. `contracts` (2 fields): Category B (Execution contract schemas)
17. `resource` (11 fields): Category B (Watchdogs, memory ceilings, worker policy digest, and `binding` ref)
18. `statistics` (21 fields):
    - 20 statistical evaluation parameters: Category A
    - `statistical_plan_digest`: Category C (Derived identity)
19. `missingness` (5 fields): Category A (Scientific evaluation fallback rules)

---

## D. Treatment Projection

In [`backend/automl/v6/final_scientific_specification.py`](file:///home/shady/Vixana%20V6/backend/automl/v6/final_scientific_specification.py), an explicit positive projection function was implemented:

```python
TREATMENT_PROJECTION_SCHEMA_V6 = "vixana.v6.scientific-treatment-projection/6.0"

def scientific_treatment_projection_v6(value: object) -> dict[str, Any]: ...
```

### Architectural Guarantees:
1. **Explicit Positive Allowlist**: Fields are positively selected section by section. Newly added governance fields cannot accidentally leak into treatment identity.
2. **Domain Separation**: Carries its own distinct domain schema version: `vixana.v6.scientific-treatment-projection/6.0` and `artifact_classification: "SCIENTIFIC_TREATMENT_PROJECTION"`.
3. **Exclusion of All 9 Evidence References (REFs)**: All 36 leaf fields associated with on-disk evidence paths and file hashes (`roster_artifact`, `context_projection`, `attestation`, `generation_semantics_artifact`, `inventory`, `request`, `result`, `qualification`, `binding`) are excluded from the projection.
4. **Exclusion of Governance Sections**: `materialization`, `pre_registration`, `runtime`, `contracts`, and `resource` are excluded from the projection.
5. **Preservation of All Scientific Semantics**: All 91 scientific behavior fields and 5 derived identities are projected in canonical sorting order.
6. **Decoupled Digest Computation**:
   ```python
   def scientific_treatment_digest_v6(value: object) -> str:
       return canonical_digest(scientific_treatment_projection_v6(value))
   ```

---

## E. Full Scientific Specification Identity

The full Scientific Specification digest function remains comprehensive:
```python
def scientific_spec_digest_v6(value: object) -> str:
    return canonical_digest(parse_scientific_spec_v6(value))
```
Every single field in the 155-field specification is validated and bound by `scientific_spec_digest_v6`.
- A change to ANY field in the specification (scientific, governance, evidence ref, or metadata) changes `scientific_spec_digest_v6`.
- A change to a governance field changes `scientific_spec_digest_v6` while preserving `scientific_treatment_digest_v6`.
- A change to a scientific field changes BOTH `scientific_treatment_digest_v6` and `scientific_spec_digest_v6`.

---

## F. Governance Binding

Decoupling treatment identity from governance does NOT weaken the freeze. The S24C Freeze Record cryptographically binds BOTH:

```python
FREEZE_FIELDS = {
    "schema_version": str,
    "artifact_classification": str,
    "experiment_id": str,
    "scientific_specification": REF,      # Binds full spec file, path, raw_sha256, canonical_digest
    "treatment_digest": str,              # Binds scientific treatment projection canonical digest
    "runtime_source_identity": str,       # Binds qualified runtime
    "runtime_qualification": REF,         # Binds full qualification artifact
    "pre_registration_request": REF,
    "pre_registration_result": REF,
    ...
}
```

Two verification functions enforce full cross-binding:
1. `verify_freeze_record_direct_bindings_v6(record, specification, specification_raw_sha256)`: Directly checks that `record["treatment_digest"] == scientific_treatment_digest_v6(specification)` AND `record["scientific_specification"]["canonical_digest"] == scientific_spec_digest_v6(specification)`.
2. `verify_freeze_record_bindings_v6(root, freeze_record)`: Confirms disk-level sealed artifact bindings, rejecting any substitution of qualification, specification, pre-registration, or treatment identities.

---

## G. Schema Versioning Decision

### Decision: Retain `scientific-specification/6.0` and `s24c-freeze-record/6.0`

**Evaluation of Facts**:
1. `REAL_SCIENTIFIC_SPEC_CREATED historically = 0`
2. `REAL_TREATMENT_DIGEST_CREATED historically = 0`
3. `REAL_S24C_FREEZE_RECORD_CREATED historically = 0`
4. `REAL_WORKLOAD_AUTHORIZATION_CREATED historically = 0`
5. `CONFIRMATORY_EXECUTION_STARTED historically = 0`

**Rationale**:
- No durable production artifacts of either `scientific-specification/6.0` or `s24c-freeze-record/6.0` exist.
- The schema structure (field names, types, structure) of both specifications is identical to the approved V6.0 brief.
- The correction fixes an internal calculation semantics bug in how `treatment_digest` is extracted from the specification.
- The projection introduces its own explicit schema (`vixana.v6.scientific-treatment-projection/6.0`), avoiding any domain collision.
- Retaining `/6.0` creates zero semantic ambiguity with historical artifacts while preserving clean alignment with V6 mainline architecture.

---

## H. Exhaustive Mutation Matrix

In [`tests/v6/test_s24c_pre20_treatment_identity.py`](file:///home/shady/Vixana%20V6/tests/v6/test_s24c_pre20_treatment_identity.py), `test_exhaustive_155_leaf_field_mutation_matrix` dynamically mutated every one of the 155 fields:

- **All 91 Category A (SCIENTIFIC_BEHAVIOR) fields**: Mutation changed `treatment_digest` (`t_changed == True`) and changed `spec_digest` (`s_changed == True`).
- **All 5 Category C (DERIVED_IDENTITY) fields**: Mutation changed `treatment_digest` (`t_changed == True`) and changed `spec_digest` (`s_changed == True`).
- **All 58 Category B (EXECUTION_GOVERNANCE_OR_EVIDENCE) fields**: Mutation preserved `treatment_digest` unchanged (`t_changed == False`) and changed `spec_digest` (`s_changed == True`).
- **The 1 Category D (METADATA) field**: Mutation preserved `treatment_digest` unchanged (`t_changed == False`) and changed `spec_digest` (`s_changed == True`).

Explicit targeted regressions verified:
1. `runtime.qualification.canonical_digest` mutation: Treatment digest SAME, Spec digest DIFFERENT.
2. `runtime.qualification.path` mutation: Treatment digest SAME, Spec digest DIFFERENT.
3. `resource.worker_memory_ceiling_bytes` mutation: Treatment digest SAME, Spec digest DIFFERENT.
4. `resource.worker_watchdog_seconds` mutation: Treatment digest SAME, Spec digest DIFFERENT.
5. `materialization.materializer_identity` mutation: Treatment digest SAME, Spec digest DIFFERENT.
6. `pre_registration.result_status` mutation: Treatment digest SAME, Spec digest DIFFERENT.
7. `contracts.execution_spec_schema` mutation: Treatment digest SAME, Spec digest DIFFERENT.
8. `model.name` mutation: Treatment digest DIFFERENT.
9. `model.generation_options.temperature` mutation: Treatment digest DIFFERENT.
10. `model.generation_semantics_schema` mutation: Treatment digest DIFFERENT.
11. `routing.routing_identity` mutation: Treatment digest DIFFERENT.
12. `population.roster_digest` mutation: Treatment digest DIFFERENT.
13. `custody.inner_seed` mutation: Treatment digest DIFFERENT.
14. `statistics.evaluator_identity` mutation: Treatment digest DIFFERENT.
15. `missingness.complete_case_rescue` mutation: Treatment digest DIFFERENT.

---

## I. Freeze Negative Tests

In [`tests/v6/test_s24c_pre20_treatment_identity.py`](file:///home/shady/Vixana%20V6/tests/v6/test_s24c_pre20_treatment_identity.py), `test_freeze_record_rejects_mutated_governance_with_correct_treatment` proved that an attacker cannot alter governance while maintaining a valid freeze:

1. **Mutated runtime qualification binding with correct treatment digest**: `verify_freeze_record_direct_bindings_v6` raises `ValueError("freeze record scientific specification canonical digest mismatch")`.
2. **Mutated resource ceiling with correct treatment digest**: Freeze verification fails.
3. **Mutated contracts schema with correct treatment digest**: Freeze verification fails.
4. **Mismatched treatment digest with valid spec**: Raises `ValueError("freeze record treatment digest mismatch")`.
5. **Mismatched spec canonical digest with valid treatment**: Raises `ValueError("freeze record scientific specification canonical digest mismatch")`.

**Conclusion**: Treatment stability does NOT imply governance optionality.

---

## J. Scientific Invariants

PRE20 made zero modifications to the scientific design:
- N58 roster and task count (58 tasks): UNCHANGED
- Roster digest: UNCHANGED
- Splits and custody semantics: UNCHANGED
- Arm 1 / Arm 2 / Arm 3 definitions: UNCHANGED
- Model identity and options: UNCHANGED
- 37/21 routing split: UNCHANGED
- Evaluation metric, effect scale, and alpha (0.05): UNCHANGED
- Missingness and zero-variance handling rules: UNCHANGED

---

## K. Protected-Custody Regression

Targeted regressions confirmed that PRE20 did not impact any protected custody mechanisms:
- `guarded_backend_fit` chokepoint: UNTOUCHED
- Registry V2 single-orchestrator architecture: UNTOUCHED
- Census V4 physical fit accounting: UNTOUCHED
- Bypass rejection and fault-terminal handling: UNTOUCHED
- Subprocess isolation: UNTOUCHED

---

## L. Tests

### Executed Suites & Results

1. **PRE20 Dedicated Suite**:
   `tests/v6/test_s24c_pre20_treatment_identity.py`
   - **7 passed in 1.09s** (covering projection schema, governance exclusion, scientific retention, targeted mutations, 155-field matrix, freeze rejection).

2. **Core Pre-Release Regressions**:
   `tests/v6/test_s24c_pre10_scientific_contract.py`
   `tests/v6/test_s24c_pre11_fit_provenance.py`
   `tests/v6/test_s24c_pre12_qualification_v2.py`
   `tests/v6/test_s24c_pre16_root_registry.py`
   `tests/v6/test_s24c_pre17_unified_registry.py`
   `tests/v6/test_s24c_pre18_fit_gate_runner.py`
   `tests/v6/test_s24c_pre19_campaign_and_security.py`
   `tests/v6/test_s24c_pre20_treatment_identity.py`
   - **164 passed, 0 failures** in 11.65s.

3. **Extended Pre-Release Suites**:
   `tests/v6/test_s24c_pre1_authority.py`
   `tests/v6/test_s24c_pre1_custody_security.py`
   `tests/v6/test_s24c_pre1_durability.py`
   `tests/v6/test_s24c_pre1_feature_identity.py`
   `tests/v6/test_s24c_pre1_identity.py`
   `tests/v6/test_s24c_pre1_outer_isolation.py`
   `tests/v6/test_s24c_pre2_isolation.py`
   `tests/v6/test_s24c_pre3_runner.py`
   `tests/v6/test_s24c_pre5_numeric_roundtrip.py`
   `tests/v6/test_s24c_pre6_resource_boundary.py`
   `tests/v6/test_s24c_pre7_split_manifest.py`
   `tests/v6/test_s24c_pre8_r1_identity_slots.py`
   `tests/v6/test_s24c_pre9_qualification.py`
   `tests/v6/test_s24c_pre13_managed_reconciliation.py`
   `tests/v6/test_s24c_pre14_snapshot.py`
   `tests/v6/test_s24c_pre15_lineage.py`
   - **253 passed, 0 failures** in 62.20s.

4. **Syntax and Code Quality**:
   `python3 -m compileall backend/automl/v6 tests/v6` -> Clean (0 errors)
   `git diff --check` -> Clean (0 whitespace/formatting issues)

---

## M. Security

- High / Blocker Security Findings: **0**
- Plausible bypass vulnerability: **0** (governance tampering detected by freeze verification)
- Uncontrolled path traversal: **0** (`read_scientific_reference` enforces confined root and no symlinks)
- Authority minting without gate: **0**

---

## N. Historical Preservation

Historical qualification and audit artifacts remain intact and unmodified:
- `backend/outputs/successor_preparation/q1_r14_r2/`: Preserved as the accepted qualification record for the historical 90-file runtime `3d91fb953905509ba249671d437dce048d098bbfd9955f46858fd57de492b3ed`.
- `docs/architecture/v6/audits/g6_s24c_q1_per1_protected_execution_readiness.md`: Preserved as the forensic report recording `STOP_REASON: S24C_FREEZE_GOVERNANCE_BINDING_INCOMPLETE`.

---

## O. Runtime Transition

Sealed in [`backend/outputs/successor_preparation/pre20/pre20_transition_record.json`](file:///home/shady/Vixana%20V6/backend/outputs/successor_preparation/pre20/pre20_transition_record.json):

```json
{
  "schema_version": "vixana.v6.pre20-transition-record/1.0",
  "step_id": "G6-S24C-PRE20",
  "previous_runtime": "3d91fb953905509ba249671d437dce048d098bbfd9955f46858fd57de492b3ed",
  "new_runtime": "df0c34c5e92012c4df46e6be704ebb45cd0f9cc4d66b4ccdb98fa0fe068a86d4",
  "trigger": "S24C_FREEZE_GOVERNANCE_BINDING_INCOMPLETE",
  "decision": "SCIENTIFIC_TREATMENT_IDENTITY_SEPARATED_FROM_EXECUTION_GOVERNANCE",
  "no_real_s24c_artifact_existed_at_correction": true,
  "q1_runtime_qualification_remains_valid_for_new_runtime": false
}
```

### Production Changes Enumeration
- **Total Runtime File Count**: 90
- **Unchanged Runtime Files**: 89
- **Modified Runtime Files**: Exactly 1:
  - [`backend/automl/v6/final_scientific_specification.py`](file:///home/shady/Vixana%20V6/backend/automl/v6/final_scientific_specification.py)
    - Old Raw SHA256: `9b62de7c390c5affff5d10c9e389310cd392ea39a15309cd500ad3dffe5e5a12`
    - New Raw SHA256: `951b7d6915068a9ddb8c33d2188f4cd9ea63eb656ead1c88871f56c270dba362`
    - Semantic Purpose: Decouple treatment identity projection from execution governance and evidence references while establishing freeze cryptographic verification bindings.

---

## P. Fresh Runtime Seal

Sealed in [`backend/outputs/successor_preparation/pre20/pre20_runtime_source_manifest.json`](file:///home/shady/Vixana%20V6/backend/outputs/successor_preparation/pre20/pre20_runtime_source_manifest.json):

- **Runtime Source File Count**: 90
- **New Canonical Runtime Source Identity**: `df0c34c5e92012c4df46e6be704ebb45cd0f9cc4d66b4ccdb98fa0fe068a86d4`
- **Manifest Raw SHA256**: `2697901c4051e5d8455d014f73fa8fdb0967a7f75b658f4d49601d204696b946`
- **Manifest Canonical Digest**: `c50e6ba0719427f2a486bdd4e3a1a74bf85fd7a28271730dfa84d87f0a096ac7`
- **Old Q1 Qualification Applies to New Runtime**: `NO` (fresh qualification required)

---

## Q. 30-Check Matrix

| # | Check | Result |
|---|---|---|
| 1 | Every spec field classified? | YES |
| 2 | No unclassified treatment-relevant field? | YES |
| 3 | Explicit positive treatment projection exists? | YES |
| 4 | Treatment digest domain separated? | YES |
| 5 | Scientific mutations change treatment digest? | YES |
| 6 | Governance-only mutations preserve treatment digest? | YES |
| 7 | Full spec digest changes on governance mutations? | YES |
| 8 | Freeze rejects mutated governance? | YES |
| 9 | Runtime qualification binding remains mandatory? | YES |
| 10 | Registry V2 remains mandatory? | YES |
| 11 | Census V4 remains mandatory? | YES |
| 12 | Protected custody remains mandatory? | YES |
| 13 | Physical provenance remains mandatory? | YES |
| 14 | Detached reconstruction remains mandatory? | YES |
| 15 | No scientific treatment behavior changed? | YES |
| 16 | No real scientific spec created? | YES |
| 17 | No real treatment digest created? | YES |
| 18 | S24C still unfrozen? | YES |
| 19 | No real protected authority? | YES |
| 20 | No canary? | YES |
| 21 | PER1 evidence preserved? | YES |
| 22 | Q1-R14-R2 evidence preserved? | YES |
| 23 | Versioning decision explicit? | YES |
| 24 | Tests pass? | YES |
| 25 | Security blockers = 0? | YES |
| 26 | Source change precisely enumerated? | YES |
| 27 | New runtime sealed? | YES |
| 28 | Old Q1 not claimed for new runtime? | YES |
| 29 | Next qualification not started? | YES |
| 30 | Next step not started? | YES |

---

## R. Readiness

```text
READY_FOR_FRESH_RUNTIME_QUALIFICATION:
YES

READY_FOR_S24C_FREEZE:
NO

S24C_FROZEN:
NO
```

---

## S. Stop

```text
NEXT_STEP_STARTED:
NO

STOP_MARKER:
READY_FOR_HUMAN_REVIEW
```

Stop.
Do not start Q1-R15.
Do not start PER2.
Do not freeze S24C.
