# V6 Modeling Foundation 5.2 Implementation Report
**Step Identifier**: `STEP_ID: V6-MODELING-FOUNDATION-5.2`  
**Title**: Deterministic Modeling-Agent Prompt Protocol  
**Protocol Version**: `vixana.v6.modeling-agent-prompt/1.0`  
**Branch**: `v6/automl-next`  
**Status**: COMPLETE — ALL 33 GATES PASSING  
**Verified Regression Baseline**: **311 / 311 PASS (100% Green)**  

---

## 1. Executive Summary & Core Architectural Deliverables

Following the acceptance of `V6-MODELING-FOUNDATION-5.1` (which established runtime identity, generation budget, and anti-substitution contracts), `V6-MODELING-FOUNDATION-5.2` implements the pure, deterministic, versioned prompt-construction layer: `vixana.v6.modeling-agent-prompt/1.0`.

This layer compiles an already-sanitized `ModelingAgentContext` and optional `AgentProposalFeedback` into an exact, immutable prompt envelope (`ModelingAgentPromptEnvelope`) presented to the future Modeling-Qwen provider.

### Absolute Architectural Law Enforced:
```
MODELING AGENT PROPOSES
          ↓
DETERMINISTIC SYSTEM VALIDATES
          ↓
DETERMINISTIC SYSTEM EXECUTES
          ↓
EMPIRICAL COMPLETE-OOF EVIDENCE DECIDES
```
**The agent is NEVER authoritative.**

### Critical Deliverables & Boundaries Enforced:
1. **Zero LLM / Zero Qwen / Zero Network**:
   - `MODELING_LLM_INTEGRATED = NO`
   - `QWEN_MODEL_LOADED = NO`
   - `QWEN_REQUESTS = 0`
   - `FOUNDATION_MODEL_CALLS = 0`
   - Zero urllib/HTTP calls, zero subprocesses, zero Ollama calls, zero tokenizers downloaded.
2. **Pure, Side-Effect-Free Prompt Compiler (`ModelingAgentPromptCompiler`)**:
   - Pure function of authorized inputs (`context`, `round_number`, `feedback`, `registry`).
   - Zero timestamps, UUIDs, process IDs, or environment-dependent values.
   - Total canonical ordering across every collection (survivors, learners, hyperparameters, categoricals, feedback).
   - Semantically identical context produces bit-for-bit identical UTF-8 prompt bytes and SHA-256 prompt digest.
3. **Strict Information Quarantine**:
   - `outer_eval`, holdout rows, holdout labels, holdout metrics, raw split row arrays, unmasked row IDs, filesystem paths, worker PIDs, runtime memory telemetry, measured peak RSS, and candidate wall-clock durations are strictly excluded and audited.
   - Any attempt to introduce quarantined terms triggers immediate fail-closed `SplitCustodyViolationError`.
4. **STUB Learner Elimination**:
   - STUB learners (`lightgbm`, `xgboost`, `random_forest`) are explicitly filtered out and never exposed as executable options.
5. **Exact Hyperparameter Bounds (No Silent Clipping)**:
   - All parameter bounds, defaults, and allowed values are rendered exactly from the `LearnerCapabilityRegistry`.
   - The prompt explicitly warns that bounds are enforced strictly and values are never silently clipped or coerced.
6. **Hard Scientific Stop Preservation**:
   - `HARD_SCIENTIFIC_STOP` events (custody breach, OOF coverage gaps, digest corruptions) can NEVER be transformed into correction prompts.
   - Passing a hard stop feedback raises `HardScientificStopError`, immediately halting the pipeline with zero retry and zero fallback.
7. **Strict Proposal Schema & Prohibited Fields**:
   - Demands ONLY structured proposals matching Foundation-4 `ModelingAgentProposal`.
   - Prohibits authority/control fields: `declared_complexity`, `candidate_digest`, `evaluation_digest`, `cv_score`, `oof_score`, `ranking`, `winner`, `code`, `command`, `executable`, `filesystem_path`.
8. **Truthful Size Accounting (No Fake Tokens)**:
   - Exposes exact `utf8_byte_length` and `char_count`.
   - Does NOT fabricate or approximate fake tokenizer token counts.

---

## 2. Files Added & Modified

1. **[`backend/automl/v6/modeling_agent_prompt.py`](file:///home/shady/Vixana-V6-automl/backend/automl/v6/modeling_agent_prompt.py)** *(NEW)*:
   - Core prompt protocol module defining `ModelingAgentPromptEnvelope`, `ModelingAgentPromptCompiler`, and `compile_modeling_agent_prompt(...)`.
2. **[`tests/v6/test_v6_modeling_agent_prompt.py`](file:///home/shady/Vixana-V6-automl/tests/v6/test_v6_modeling_agent_prompt.py)** *(NEW)*:
   - Dedicated 33-gate test suite covering Gates A through AJ.
3. **[`backend/automl/v6/modeling_agent_boundary.py`](file:///home/shady/Vixana-V6-automl/backend/automl/v6/modeling_agent_boundary.py)** *(MODIFIED)*:
   - Removed circular dependency to keep module dependencies clean and unidirectional.

---

## 3. Exact Prompt Protocol Contract & Sections

Protocol Version: `vixana.v6.modeling-agent-prompt/1.0`

The prompt envelope consists of a `system_prompt` and a `user_prompt` concatenated into `full_prompt_text`:

### System Prompt Sections:
- **Section A — Protocol Identity**: Declares `PROTOCOL_VERSION: vixana.v6.modeling-agent-prompt/1.0`.
- **Section B — Role & Authority Limitations**:
  - Explicitly states: *"You are an UNTRUSTED MODELING PROPOSAL GENERATOR for Vixana V6 AutoML."*
  - Informs the agent: *"You have ZERO execution authority, ZERO access to the filesystem or execution workers, and ZERO control over model evaluation, candidate validation, ranking, or selection."*
  - Prohibits Python code, shell scripts, and authority control fields.

### User Prompt Sections:
- **Section 1 — Task Specification**: Task type, target column name, evaluation metric name, and optimization direction.
- **Section 2 — Sanitized Dataset Profile**: Row count, feature count, numeric/categorical column counts, missing value fractions.
- **Section 3 — Available Preprocessing Survivors**: Preprocessing Program IDs, program digests, probe champion families, probe scores, and selection rationale.
- **Section 4 — Executable Learners & Hyperparameter Contracts**: Only available, non-STUB learners with supported tasks. Full parameter lists with types, bounds, defaults, and allowed categorical values.
- **Section 5 — Correction Feedback**: Rendered only when previous-round feedback exists. Details rejected proposal ID, rejection code, offending field/value, expected contract, and remaining correction rounds.
- **Section 6 — Required Output Schema**: Canonical sample JSON demonstrating the closed Foundation-4 proposal schema.
- **Section 7 — Prohibited Fields & Final Instruction**: Explicitly lists all prohibited fields and instructs the model to return ONLY valid JSON with zero conversational commentary or markdown codeblocks.

---

## 4. Exact Canonical Ordering Rules

To ensure bit-for-bit reproducibility regardless of dictionary insertion or collection order:
- **Preprocessing Survivors**: Sorted by `s.candidate_id` ascending.
- **Learners**: Sorted by `desc.learner_id` ascending.
- **Hyperparameter Names**: Sorted by `p_name` ascending.
- **Categorical Choices**: Sorted by `str(c)` ascending.
- **Dataset Profile Keys**: Sorted by `k` ascending.
- **Prohibited Fields**: Sorted alphabetically in prompt text.
- **Sample JSON**: Formatted with `json.dumps(..., indent=2, sort_keys=True)`.

---

## 5. Prompt Digest & Size Accounting

- **Prompt Digest**:
  ```python
  prompt_digest = hashlib.sha256(full_prompt_text.encode("utf-8")).hexdigest()
  ```
  Since `protocol_version` is embedded in the prompt header, changing `protocol_version` strictly alters `prompt_digest`.
- **Size Accounting**:
  - `utf8_byte_length = len(full_prompt_text.encode("utf-8"))`
  - `char_count = len(full_prompt_text)`
  - Units are strictly bytes and characters; no fake or approximate tokenizer token counts are fabricated.

---

## 6. Information Quarantine Verification

| Quarantined Category | Safeguard Mechanism | Verification Evidence |
|---|---|---|
| `outer_eval` data / labels | Context scan + Output text regex scan | `test_gate_o_and_p_outer_eval_data_and_labels_strictly_absent` |
| Holdout sets / test partitions | Context scan + Output text regex scan | `test_quarantined_outer_eval_in_context_fails_closed` |
| Raw inner-CV split row IDs | Allowlist serialization (only summary counts) | `test_gate_q_raw_split_row_ids_absent` |
| Filesystem paths (`/home/`, etc.) | Allowlist serialization | `test_gate_r_filesystem_paths_absent` |
| Worker PIDs / execution handles | Allowlist serialization | `test_gate_s_and_t_runtime_telemetry_and_peak_rss_absent` |
| Measured peak RSS / durations | Allowlist serialization | `test_gate_s_and_t_runtime_telemetry_and_peak_rss_absent` |
| `candidate_digest` / `evaluation_digest` | Explicit prohibition + Context scan | `test_gate_m`, `test_gate_n` |
| STUB learners (`lightgbm`, etc.) | `FORBIDDEN_STUB_LEARNER_IDS` filter | `test_gate_j_stub_learners_absent_and_forbidden` |

---

## 7. Dedicated Test Suite Results (33 / 33 PASS)

Located in [`tests/v6/test_v6_modeling_agent_prompt.py`](file:///home/shady/Vixana-V6-automl/tests/v6/test_v6_modeling_agent_prompt.py):

| Gate Identifier | Category | Verification Description | Status |
|---|---|---|---|
| `test_gate_a_protocol_version_exact` | Protocol Identity | Protocol version is exactly `vixana.v6.modeling-agent-prompt/1.0` | **PASS** |
| `test_gate_b_identical_context_produces_identical_bytes` | Determinism | Identical context produces bit-for-bit identical UTF-8 prompt bytes | **PASS** |
| `test_gate_c_identical_context_produces_identical_sha256_digest` | Digest Stability | Identical context produces identical SHA-256 prompt digest | **PASS** |
| `test_gate_d_survivor_order_permutation_invariance` | Canonical Ordering | Survivor input permutation produces identical prompt and digest | **PASS** |
| `test_gate_e_learner_order_permutation_invariance` | Canonical Ordering | Learner input permutation produces identical prompt and digest | **PASS** |
| `test_gate_f_hyperparameter_dict_insertion_order_invariance` | Canonical Ordering | Dict key insertion order permutation produces identical prompt | **PASS** |
| `test_gate_g_authorized_task_information_appears_correctly` | Context Content | Task type, target column, metric name, and direction appear cleanly | **PASS** |
| `test_gate_h_all_preprocessing_survivors_represented` | Preprocessing | All active preprocessing survivor IDs and digests are present | **PASS** |
| `test_gate_i_executable_learners_represented` | Learner Contracts | Active learners (catboost, hist_gradient_boosting, etc.) are present | **PASS** |
| `test_gate_j_stub_learners_absent_and_forbidden` | STUB Exclusion | STUB learners (`lightgbm`, `xgboost`, `random_forest`) are absent | **PASS** |
| `test_gate_k_hyperparameter_bounds_represented_exactly` | Hyperparameters | Bounds and defaults are exact; no silent clipping | **PASS** |
| `test_gate_l_agent_cannot_declare_complexity` | Authority Control | `declared_complexity` is prohibited and server authority is declared | **PASS** |
| `test_gate_m_candidate_digest_absent_from_agent_context` | Identity Quarantine | `candidate_digest` is absent and prohibited | **PASS** |
| `test_gate_n_evaluation_digest_absent_from_agent_context` | Identity Quarantine | `evaluation_digest` is absent and prohibited | **PASS** |
| `test_gate_o_and_p_outer_eval_data_and_labels_strictly_absent` | Quarantine | `outer_eval`, holdout rows, and labels are strictly absent | **PASS** |
| `test_gate_q_raw_split_row_ids_absent` | Quarantine | Raw row IDs (`row_001`, etc.) do not appear in prompt | **PASS** |
| `test_gate_r_filesystem_paths_absent` | Quarantine | Filesystem paths are absent from the prompt | **PASS** |
| `test_gate_s_and_t_runtime_telemetry_and_peak_rss_absent` | Quarantine | Telemetry, PIDs, elapsed time, and peak RSS are absent | **PASS** |
| `test_quarantined_outer_eval_in_context_fails_closed` | Custody Violation | Sneaking outer_eval into context raises `SplitCustodyViolationError` | **PASS** |
| `test_gate_u_required_foundation_4_schema_communicated` | Schema Contract | Foundation-4 proposal schema is clearly communicated | **PASS** |
| `test_gate_v_unauthorized_control_fields_explicitly_prohibited` | Prohibited Fields | All prohibited control fields are listed in Section 7 | **PASS** |
| `test_gate_w_recoverable_feedback_deterministically_encoded` | Feedback | Recoverable feedback in round 2 is rendered deterministically | **PASS** |
| `test_gate_x_feedback_determinism_identical` | Feedback Determinism | Identical feedback produces identical prompt and digest | **PASS** |
| `test_gate_y_correction_round_changes_prompt_identity` | Round Sensitivity | Round 1 and Round 2 prompts have distinct text and digests | **PASS** |
| `test_gate_z_correction_round_cannot_exceed_ceiling` | Budget Enforcement | Round > 3 or < 1 raises `ValueError` | **PASS** |
| `test_gate_aa_hard_stop_cannot_be_converted_to_correction_prompt` | Hard Stop Containment | Hard stop feedback raises `HardScientificStopError` | **PASS** |
| `test_gate_ab_protocol_version_changes_prompt_digest` | Version Sensitivity | Changing protocol version alters prompt digest | **PASS** |
| `test_gate_ac_semantic_task_change_changes_prompt_digest` | Task Sensitivity | Changing task type alters prompt digest | **PASS** |
| `test_gate_ad_prompt_byte_length_accounting_exact` | Size Accounting | `utf8_byte_length` matches exact UTF-8 byte count | **PASS** |
| `test_gate_ae_no_fake_token_count_fabricated` | Token Realism | No fake/approximate token count fields are attached | **PASS** |
| `test_gate_af_and_ag_zero_network_and_zero_subprocess` | Hermetic Execution | Compiler executes synchronously in memory without network or subshell | **PASS** |
| `test_gate_ah_and_ai_zero_ollama_and_zero_qwen_calls` | Zero LLM Sentinels | `MODELING_LLM_INTEGRATED=NO`, 0 Qwen model calls | **PASS** |
| `test_gate_aj_foundation_4_validation_remains_authoritative` | Integration | Foundation-4 `ProposalValidator` remains authoritative | **PASS** |

---

## 8. Full Regression Baseline Results (311 / 311 PASS)

All 11 test suites across Preprocessing Foundations 1–3, Modeling Foundations 1–3, Mainline Core, Operational Gate, Modeling Foundation 4, Modeling Foundation 5.1, and Modeling Foundation 5.2 executed together in a single test run:

```text
============================= test session starts ==============================
platform linux -- Python 3.14.7, pytest-9.1.1, pluggy-1.6.0
rootdir: /home/shady/Vixana-V6-automl
configfile: pytest.ini
plugins: dash-4.4.1, typeguard-4.6.0, anyio-4.13.0
collected 311 items

tests/v6/test_v6_modeling_search.py ..........................           [  8%]
tests/v6/test_v6_modeling_execution.py ...............................   [ 18%]
tests/v6/test_v6_modeling_foundation.py ............................     [ 27%]
tests/v6/test_v6_preprocessing_search.py ............................... [ 37%]
..........                                                               [ 40%]
tests/v6/test_v6_preprocessing_foundation.py ..................          [ 46%]
tests/v6/test_v6_preprocessing_execution.py ......................       [ 53%]
tests/v6/test_v6_mainline_core.py ...........                            [ 57%]
tests/v6/test_gate6_s20c_operational.py ................                 [ 62%]
tests/v6/test_v6_modeling_agent_boundary.py ..........................   [ 70%]
....                                                                     [ 72%]
tests/v6/test_v6_modeling_agent_identity.py ............................ [ 81%]
...........................                                              [ 89%]
tests/v6/test_v6_modeling_agent_prompt.py .............................. [ 99%]
...                                                                      [100%]

================= 311 passed, 8 warnings in 468.11s (0:07:48) ==================
```

---

## 9. Architectural Invariant Confirmation

- [x] **Pure Deterministic Function**: Compiler has zero state mutation, zero network, zero filesystem, zero subprocesses.
- [x] **Canonical Ordering**: Permutations of survivor lists, learner lists, or dictionary keys produce bitwise identical output.
- [x] **Exact Size Accounting**: Exposes UTF-8 byte length and character count without fabricating fake tokenizer tokens.
- [x] **Information Quarantine**: `outer_eval`, holdout labels, row IDs, peak RSS, and execution timings are strictly absent.
- [x] **Hard Scientific Stops Preserved**: `HARD_SCIENTIFIC_STOP` cannot be turned into a correction prompt; pipeline halts immediately with zero retry and zero fallback.
- [x] **Zero LLM / Zero Qwen**: `MODELING_LLM_INTEGRATED=NO`, `QWEN_MODEL_LOADED=NO`, `QWEN_REQUESTS=0`.

---

## 10. Official Success Markers

```text
STEP_ID:
V6-MODELING-FOUNDATION-5.2

STEP_STATUS:
PASS

PROMPT_PROTOCOL:
vixana.v6.modeling-agent-prompt/1.0

PROMPT_DETERMINISM:
VALID

PROMPT_DIGEST:
VALID

INFORMATION_QUARANTINE:
PASS

OUTER_EVAL_VISIBLE_TO_AGENT:
NO

SERVER_SIDE_COMPLEXITY_AUTHORITY:
PRESERVED

HARD_SCIENTIFIC_STOP:
PRESERVED

MODELING_LLM_INTEGRATED:
NO

QWEN_MODEL_LOADED:
NO

QWEN_REQUESTS:
0

FOUNDATION_MODEL_CALLS:
0

REGRESSION_BASELINE:
311 / 311 PASS

READY_FOR_MODELING_FOUNDATION_5.3:
YES

NEXT_STEP_STARTED:
NO

STOP_MARKER:
READY_FOR_HUMAN_REVIEW
```
