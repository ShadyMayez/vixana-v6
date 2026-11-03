# V6 Modeling Foundation 4 Implementation Report
**Step Identifier**: `STEP_ID: V6-MODELING-FOUNDATION-4`  
**Title**: Agent Proposal Boundary, Verification & Recovery Policy, Server-Side Complexity Authority, and Modeling-Qwen Integration Contract  
**Branch**: `v6/automl-next`  
**Status**: COMPLETE — ALL 30 GATES PASSING  
**Verified Regression Baseline**: **223 / 223 PASS (100% Green)**  

---

## 1. Executive Summary & Core Architectural Deliverables

Following the acceptance of `V6-MODELING-FOUNDATION-3` and the clean completion of read-only review `V6-MODELING-FOUNDATION-3-HR1`, `V6-MODELING-FOUNDATION-4` establishes the formal agent proposal boundary, verification & recovery policy, server-side complexity authority, and proposal ledger through which future Modeling LLMs (specifically Modeling Qwen) will interact with Vixana.

### Absolute Architectural Mandate Enforced:
```
AGENT PROPOSES
      ↓
DETERMINISTIC SYSTEM VALIDATES
      ↓
DETERMINISTIC SYSTEM EXECUTES
      ↓
EMPIRICAL OOF EVIDENCE DECIDES
```
**The agent is NEVER authoritative.**

### Critical Deliverables Delivered:
1. **Zero LLM / Zero Qwen Execution**:
   - `MODELING_LLM_INTEGRATED = NO`
   - `QWEN_MODEL_LOADED = NO`
   - `QWEN_REQUESTS = 0`
   - `FOUNDATION_MODEL_CALLS = 0`
   No weights were downloaded, loaded, or invoked. Foundation-4 builds the strict deterministic boundary and protocol before connection.
2. **Modeling Agent Proposal Contract (`ModelingAgentProposal`)**:
   - Strict closed schema: `proposal_id`, `learner_id`, `preprocessing_program_id`, `hyperparameters`, optional `deterministic_seed`, optional `rationale`, optional `round_number`.
   - Rejects unknown fields (`Extra fields not permitted in ModelingAgentProposal`).
   - Rejects unauthorized control keys (`declared_complexity`, `evaluation_digest`, `cv_score`, `code`, etc.).
   - Rejects code injection (scans string values for AST syntax and Python execution tokens like `__import__`, `eval`, `exec`, `os.system`).
   - Rejects unregistered learners and STUB learners (`lightgbm`, `xgboost`, `random_forest`).
3. **Server-Side Complexity Authority (`ModelComplexityPolicy`)**:
   - Agents are strictly forbidden from declaring, supplying, or influencing complexity scores.
   - `ModelComplexityPolicy` computes static complexity mechanically from the validated `ModelingProgram`, learner intrinsic base complexity, preprocessing program complexity, and active hyperparameter scales.
   - Pure, deterministic, versioned (`vixana.v6.model-complexity-policy/1.0`).
   - Version is bound into `compute_evaluation_digest(...)` so modifying complexity rules alters evaluation identity.
4. **Structured Proposal Feedback & NO Silent Clipping**:
   - Hyperparameters outside declared legal bounds or of incorrect type produce structured `AgentProposalFeedback`.
   - Zero silent clipping or coercion: the system never mutates agent values behind its back.
   - Correction rounds are strictly bounded (`MAX_AGENT_CORRECTION_ROUNDS = 3`).
5. **Verification & Recovery Policy (`VerificationRecoveryPolicy`)**:
   - Formal classification into 3 distinct failure categories:
     - `RECOVERABLE_AGENT_PROPOSAL_FAILURE`: Bad JSON, schema violation, out-of-bounds parameter, compiler rejection. Permits agent correction loop up to 3 rounds.
     - `RECOVERABLE_MODEL_FAILURE`: Physical runtime failure (OOM, timeout, driver crash, numerical instability). Handled by deterministic fallback or alternate candidate evaluation.
     - `HARD_SCIENTIFIC_STOP`: Integrity violation (split custody breach, OOF incomplete coverage, digest corruption, evidence tampering). HALTS search immediately with zero retry, zero agent repair, and zero fallback.
6. **Agent Proposal Ledger (`AgentProposalLedger`)**:
   - Append-only, immutable record of all lifecycle proposals.
   - Records accepted proposals, schema rejections, compiler rejections, and execution failures.
   - Preserves all proposals with failure reasons, feedback, and rationale to serve as an authoritative, unskewed dataset for future agent fine-tuning.
7. **Strict Information Boundary (`ModelingAgentContext`)**:
   - Audited boundary passing only safe dataset summaries, active Preprocessing Survivors, task specifications, and available learner spaces.
   - Zero exposure of `outer_eval`, test partitions, unmasked row identifiers, or raw split arrays.

---

## 2. Subsystem Architecture

### 2.1 Module: `backend/automl/v6/modeling_agent_boundary.py`
Located in [`backend/automl/v6/modeling_agent_boundary.py`](file:///home/shady/Vixana-V6-automl/backend/automl/v6/modeling_agent_boundary.py):

- **`ModelingAgentProposal`**: Closed dataclass capturing agent proposals. Enforces canonical field validation and code injection scanning.
- **`ModelComplexityPolicy`**: Pure server-side authority calculating static candidate complexity.
- **`ProposalValidator`**: Validates proposals against registry capabilities, task compatibility, and hyperparameter spaces without clipping. Generates `AgentProposalFeedback`.
- **`ProposalTranslator`**: Translates validated proposals to `ModelCandidate`, calculating server-side complexity and default seeds.
- **`VerificationRecoveryPolicy`**: Classifies failures into recoverable proposal failure, recoverable model failure, or hard scientific stop.
- **`AgentProposalRecord` & `AgentProposalLedger`**: Append-only ledger recording every proposal lifecycle status: `SUBMITTED`, `ACCEPTED`, `PARSE_REJECTED`, `SCHEMA_REJECTED`, `COMPILER_REJECTED`, `EXECUTION_FAILED`.
- **`ModelingAgentContext`**: Data container defining the information boundary presented to agents; verifies absence of `outer_eval`.
- **`ModelingProposalProvider`**: Abstract interface for candidate providers.
  - `StaticModelingProposalProvider`: Fixed candidate sequence for testing.
  - `ScriptedModelingProposalProvider`: Round-indexed mock provider for multi-round correction testing.
- **`ModelingAgentBoundaryOrchestrator`**: Orchestrates bounded correction rounds (max 3), schema validation, compiler validation, candidate translation, and deterministic fallback when the agent is unavailable, exhausts rounds, or generates zero valid proposals.

### 2.2 Integration in `backend/automl/v6/modeling_search.py`
Located in [`backend/automl/v6/modeling_search.py`](file:///home/shady/Vixana-V6-automl/backend/automl/v6/modeling_search.py):
- **`compute_evaluation_digest`**: Now incorporates `MODEL_COMPLEXITY_POLICY_VERSION`.
- **Split Custody Safeguard**: Search engine audits that all fold row IDs belong strictly to `outer_train`, raising `SplitCustodyViolationError` (a Hard Scientific Stop) if custody is violated.
- **Agent Boundary Integration**: `ModelingSearchEngine.search(...)` accepts optional `proposal_provider`, `agent_context`, and `agent_ledger`, routing candidate generation through `ModelingAgentBoundaryOrchestrator` while falling back to deterministic generation if no provider is supplied.

### 2.3 Integration in `backend/automl/v6/modeling_compiler.py`
Located in [`backend/automl/v6/modeling_compiler.py`](file:///home/shady/Vixana-V6-automl/backend/automl/v6/modeling_compiler.py):
- `compile_and_validate(...)` safely supports static pre-execution candidate validation when `feature_view is None`, validating all static constraints (learner availability, task compatibility, probability requirements, parameter bounds, deterministic seed) while deferring materialized representation checks until fold execution.

---

## 3. Dedicated Test Suite Execution & Evidence (30 / 30 PASS)

Located in [`tests/v6/test_v6_modeling_agent_boundary.py`](file:///home/shady/Vixana-V6-automl/tests/v6/test_v6_modeling_agent_boundary.py):

| Test Identifier | Category / Gate | Description | Status |
|---|---|---|---|
| `test_gate_a_valid_agent_proposal_parses_successfully` | Gate A: Proposal Parsing | Valid JSON parses into typed `ModelingAgentProposal` | **PASS** |
| `test_gate_b_arbitrary_python_code_proposal_rejected` | Gate B: Code Injection | Injected Python code (`__import__('os')`) rejected | **PASS** |
| `test_gate_c_unknown_fields_rejected` | Gate C: Unknown Fields | Undeclared fields rejected by closed schema | **PASS** |
| `test_gate_d_unknown_learner_rejected` | Gate D: Unknown Learner | Unknown learner rejected with structured feedback | **PASS** |
| `test_gate_e_stub_learner_rejected` | Gate E: STUB Learner | STUB learners (`lightgbm`, `xgboost`) rejected closed | **PASS** |
| `test_gate_f_illegal_hyperparameter_rejected` | Gate F: Illegal Hyperparameter | Undeclared hyperparameter rejected with allowed list | **PASS** |
| `test_gate_g_out_of_bound_parameter_is_not_silently_clipped` | Gate G: No Silent Clipping | Out-of-bounds parameter rejected; never clipped | **PASS** |
| `test_gate_h_agent_cannot_provide_declared_complexity` | Gate H: Complexity Authority | Proposal rejecting agent-provided `declared_complexity` | **PASS** |
| `test_gate_i_agent_cannot_spoof_server_side_complexity` | Gate I: Complexity Anti-Spoof | Server complexity overwrites any spoofed values | **PASS** |
| `test_gate_j_complexity_computation_deterministic` | Gate J: Complexity Determinism | `ModelComplexityPolicy` is bit-for-bit deterministic | **PASS** |
| `test_gate_k_complexity_policy_version_bound_correctly` | Gate K: Complexity Versioning | Changing complexity policy version alters evaluation digest | **PASS** |
| `test_gate_l_recoverable_proposal_failure_permits_bounded_correction` | Gate L: Bounded Correction | Out-of-bounds round 1 receives feedback and succeeds in round 2 | **PASS** |
| `test_gate_m_correction_count_never_exceeds_configured_maximum` | Gate M: Correction Ceiling | Correction halts after 3 rounds | **PASS** |
| `test_gate_n_no_infinite_proposal_loop_possible` | Gate N: Infinite Loop Prevention | Persistent errors terminate gracefully at round limit | **PASS** |
| `test_gate_o_custody_violation_causes_hard_stop` | Gate O: Custody Hard Stop | Outer eval leakage raises `HardScientificStopError` | **PASS** |
| `test_gate_p_oof_identity_violation_causes_hard_stop` | Gate P: OOF Coverage Hard Stop | Incomplete OOF coverage raises `HardScientificStopError` | **PASS** |
| `test_gate_q_digest_corruption_causes_hard_stop` | Gate Q: Digest Corruption Hard Stop | Mismatched evaluation digest raises `HardScientificStopError` | **PASS** |
| `test_gate_r_hard_stop_cannot_invoke_agent_repair` | Gate R: Zero Repair on Hard Stop | Policy classifies hard stops as non-recoverable (0 rounds) | **PASS** |
| `test_gate_s_hard_stop_cannot_invoke_deterministic_fallback` | Gate S: Zero Fallback on Hard Stop | Custody breach raises exception immediately with 0 fallback | **PASS** |
| `test_gate_t_agent_unavailable_deterministic_fallback` | Gate T: Provider Unavailable | Exception in agent provider triggers deterministic fallback | **PASS** |
| `test_gate_u_agent_malformed_output_bounded_recovery_fallback` | Gate U: Malformed Output Fallback | Malformed JSON across all 3 rounds triggers clean fallback | **PASS** |
| `test_gate_v_zero_valid_proposals_deterministic_fallback` | Gate V: Zero Proposals Fallback | Empty proposals trigger deterministic generator | **PASS** |
| `test_gate_w_agent_rationale_cannot_affect_ranking` | Gate W: Rationale Neutrality | Rationale text has zero weight in candidate ranking | **PASS** |
| `test_gate_x_agent_proposal_ordering_cannot_affect_deterministic_winner` | Gate X: Order Neutrality | Proposal order permutation does not alter selected winner | **PASS** |
| `test_gate_y_agent_cannot_see_outer_eval` | Gate Y: Information Quarantine | Context audit verifies absence of outer eval references | **PASS** |
| `test_gate_z_proposal_ledger_records_rejected_candidates` | Gate Z: Ledger Rejection Tracking | Rejected proposals logged with feedback and failure reasons | **PASS** |
| `test_gate_aa_proposal_ledger_records_accepted_candidates` | Gate AA: Ledger Acceptance Tracking | Accepted proposals logged with candidate digest | **PASS** |
| `test_gate_ab_future_training_evidence_preserves_failures` | Gate AB: Training Dataset Export | Ledger exports complete unskewed proposal history | **PASS** |
| `test_gate_ac_existing_deterministic_search_remains_functional_without_agent` | Gate AC: Headless / Agentless Search | Engine runs identically when `proposal_provider=None` | **PASS** |
| `test_gate_ad_zero_real_modeling_qwen_calls_executed` | Gate AD: Zero Qwen Sentinels | `MODELING_LLM_INTEGRATED=NO`, 0 Qwen model calls | **PASS** |

---

## 4. Full Regression Baseline Results (223 / 223 PASS)

All 9 test suites across Preprocessing Foundations 1–3, Modeling Foundations 1–3, Mainline Core, Operational Gate, and Modeling Foundation 4 executed together in a single test run:

```text
============================= test session starts ==============================
platform linux -- Python 3.14.7, pytest-9.1.1, pluggy-1.6.0
rootdir: /home/shady/Vixana-V6-automl
configfile: pytest.ini
plugins: dash-4.4.1, typeguard-4.6.0, anyio-4.13.0
collected 223 items

tests/v6/test_v6_modeling_search.py ..........................           [ 11%]
tests/v6/test_v6_modeling_execution.py ...............................   [ 25%]
tests/v6/test_v6_modeling_foundation.py ............................     [ 38%]
tests/v6/test_v6_preprocessing_search.py ............................... [ 52%]
..........                                                               [ 56%]
tests/v6/test_v6_preprocessing_foundation.py ..................          [ 64%]
tests/v6/test_v6_preprocessing_execution.py ......................       [ 74%]
tests/v6/test_v6_mainline_core.py ...........                            [ 79%]
tests/v6/test_gate6_s20c_operational.py ................                 [ 86%]
tests/v6/test_v6_modeling_agent_boundary.py ..........................   [ 98%]
....                                                                     [100%]

================= 223 passed, 8 warnings in 470.81s (0:07:50) ==================
```

---

## 5. Architectural Guardrail Verification Checklist

- [x] **Agent Proposes Only**: Proposes closed declarative dicts; zero filesystem access, zero direct execution authority.
- [x] **Server-Side Complexity Authority**: Calculated mechanically via `ModelComplexityPolicy`; agent cannot declare or spoof complexity.
- [x] **Deterministic Tie-Breaking Intact**: Ranking uses 1) complete OOF metric, 2) fold metric std, 3) server-side static complexity, 4) candidate digest ascending lexical order.
- [x] **Zero Silent Clipping**: Illegal hyperparameter bounds reject proposals and emit structured feedback.
- [x] **Strict Failure Classification**: Distinguishes recoverable proposal failures, recoverable runtime model failures, and hard scientific stops.
- [x] **Zero Retry / Zero Fallback on Hard Scientific Stops**: Split custody breaches, OOF coverage gaps, and digest corruptions halt search immediately.
- [x] **Deterministic Fallback on Agent Exhaustion**: If agent is unreachable or exceeds 3 correction rounds, search cleanly defaults to deterministic generation.
- [x] **Agent Proposal Ledger**: Complete record of all accepted and rejected proposals preserved with rationale and rejection reasons.
- [x] **Information Boundary**: `outer_eval` and test partitions strictly excluded from `ModelingAgentContext`.
- [x] **Zero LLM / Zero Qwen**: `MODELING_LLM_INTEGRATED=NO`, `QWEN_MODEL_LOADED=NO`, `QWEN_REQUESTS=0`.

---

## 6. Official Success Markers

```text
STEP_ID:
V6-MODELING-FOUNDATION-4

STEP_STATUS:
PASS

PROPOSAL_SCHEMA_ENFORCEMENT:
PASS

SERVER_SIDE_COMPLEXITY_AUTHORITY:
PASS

VERIFICATION_RECOVERY_POLICY:
PASS

AGENT_PROPOSAL_LEDGER:
PASS

MODELING_LLM_INTEGRATED:
NO

QWEN_MODEL_LOADED:
NO

QWEN_REQUESTS:
0

FOUNDATION_MODEL_CALLS:
0

REGRESSION_BASELINE:
223 / 223 PASS

READY_FOR_MODELING_FOUNDATION_5:
YES

STOP_MARKER:
READY_FOR_HUMAN_REVIEW
```
