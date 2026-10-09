# V6 Modeling Foundation 5.4 Implementation Report
**Step Identifier**: `STEP_ID: V6-MODELING-FOUNDATION-5.4`  
**Title**: Qwen Modeling Proposal Provider, Bounded Correction Orchestration, Proposal Custody, and Deterministic Fallback  
**Branch**: `v6/automl-next`  
**Status**: COMPLETE — ALL 55 GATES PASSING  
**Verified Regression Baseline**: **407 / 407 PASS (100% Green)** (+ 3 opt-in live tests PASS)  

---

## 1. Executive Summary & Core Architectural Deliverables

`V6-MODELING-FOUNDATION-5.4` connects the real local Modeling Qwen (`qwen2.5-coder:3b-instruct-q4_K_M`) as an active modeling proposal provider behind the authoritative Foundation-4 agent boundary.

### Absolute Architectural Law Enforced:
```text
QWEN PROPOSES
      ↓
DETERMINISTIC VALIDATOR ACCEPTS/REJECTS
      ↓
DETERMINISTIC EXECUTOR EXECUTES
      ↓
EMPIRICAL COMPLETE-OOF EVIDENCE DECIDES
```
**Qwen remains completely NON-AUTHORITATIVE.**
- `MODELING_LLM_PROVIDER_INTEGRATED = YES`
- `AUTOML_SEARCH_USING_QWEN = NO`
- Qwen proposals do NOT determine production AutoML winners.
- Foundation-3 deterministic candidate generation remains in place.
- Zero execution authority, zero ranking authority, zero holdout access.
- Bounded correction (max 3 rounds) with structured feedback and zero silent clipping.

---

## 2. Files Added & Modified

1. **[`backend/automl/v6/qwen_modeling_proposal_provider.py`](file:///home/shady/Vixana-V6-automl/backend/automl/v6/qwen_modeling_proposal_provider.py)** *(NEW)*:
   - Implements [`QwenModelingProposalProvider`](file:///home/shady/Vixana-V6-automl/backend/automl/v6/qwen_modeling_proposal_provider.py#L130-L400) conforming to `ModelingProposalProvider`.
   - Implements `run_proposal_cycle(...)` and immutable `ModelingProposalProviderResult`.
   - Implements semantic duplicate detection via `compute_semantic_proposal_digest(...)`.
2. **[`tests/v6/test_v6_qwen_modeling_proposal_provider.py`](file:///home/shady/Vixana-V6-automl/tests/v6/test_v6_qwen_modeling_proposal_provider.py)** *(NEW)*:
   - Dedicated 55-gate hermetic test suite covering Gates A through BC using `ScriptedMockHttpTransport`.
3. **[`tests/v6/test_v6_qwen_modeling_proposal_provider_live.py`](file:///home/shady/Vixana-V6-automl/tests/v6/test_v6_qwen_modeling_proposal_provider_live.py)** *(NEW)*:
   - Opt-in live end-to-end integration test executing real Qwen inference via localhost Ollama through the Foundation-4 validator.
4. **[`backend/automl/v6/modeling_agent_boundary.py`](file:///home/shady/Vixana-V6-automl/backend/automl/v6/modeling_agent_boundary.py)** *(MODIFIED)*:
   - In `ModelingAgentBoundaryOrchestrator.collect_candidates`, explicitly re-raise `HardScientificStopError` and `SplitCustodyViolationError` so hard stops can NEVER be swallowed into recoverable fallback.

---

## 3. Provider Contract & Qwen → Validator Path

The provider implements the abstract `ModelingProposalProvider` contract:
```python
def generate_proposals(
    self,
    context: ModelingAgentContext,
    round_number: int,
    feedback: AgentProposalFeedback | None = None,
) -> Sequence[str | dict[str, Any] | ModelingAgentProposal]:
```

### Exact Pipeline:
1. **Context Ingestion**: Sanitized `ModelingAgentContext` is received and verified for holdout quarantine.
2. **Deterministic Prompt Compilation**: Invokes Foundation-5.2 `compile_modeling_agent_prompt(...)` producing immutable `ModelingAgentPromptEnvelope`.
3. **Inference Execution**: Passes envelope to Foundation-5.3 `OllamaQwenClient.generate(envelope)` with strict budget limits (`temperature=0.0`, `seed=42`, `stream=False`, bounded tokens).
4. **Raw Response Custody**: Receives immutable `ModelingAgentRawGenerationArtifact`.
5. **Transport Parsing**: Strict JSON parsing extracts raw payload dictionary.
6. **Sole Semantic Authority**: Payload is passed directly to Foundation-4 `ProposalValidator.validate(...)`—the single semantic judge.
7. **Disposition**:
   - If **ACCEPTED**: translated via `ProposalTranslator.translate_to_candidate(...)` with server-computed `declared_complexity`.
   - If **RECOVERABLE REJECTION**: structured `AgentProposalFeedback` is generated and recorded.

---

## 4. Bounded Correction State Machine

Correction rounds are strictly bounded:
```text
ROUND 1 (Initial Proposal)
     ↓
Rejected (Recoverable)
     ↓ Structured AgentProposalFeedback
ROUND 2 (Feedback in Section 5)
     ↓
Rejected (Recoverable)
     ↓ Structured AgentProposalFeedback
ROUND 3 (Final Correction Round)
     ↓
Rejected → TERMINAL DISPOSITION: CORRECTION_EXHAUSTED → DETERMINISTIC FALLBACK
```
- **Ceiling Invariant**: `MAX_AGENT_CORRECTION_ROUNDS = 3`. Round 4 is strictly forbidden (`ValueError`).
- **Zero Silent Clipping**: Values outside legal hyperparameter bounds are rejected with `PARAMETER_ABOVE_MAX` or `PARAMETER_BELOW_MIN`. Values are NEVER silently clipped or coerced.
- **Qwen Must Self-Correct**: The model receives structured feedback detailing `offending_value` and `expected_contract` and must explicitly generate the corrected values.

---

## 5. Hard Scientific Stop Invariant

If a failure is classified as a `HARD_SCIENTIFIC_STOP`:
- The entire search halts immediately via `HardScientificStopError`.
- **Zero Correction Requests**: `QwenModelingProposalProvider` will NEVER send an inference request containing hard stop feedback.
- **Zero Retries / Zero Fallback**: No deterministic fallback candidates are generated; the search cannot continue.
- **Applies To**: Split custody violations, OOF incompleteness, digest corruptions, recipe mutations, protocol mismatches.

---

## 6. Verification Recovery & Deterministic Fallback

| Failure Condition | Classification | Provider Action |
|---|---|---|
| `OllamaUnavailableError` | `RECOVERABLE_MODEL_FAILURE` | Logged to ledger -> Deterministic Fallback |
| `OllamaTimeoutError` | `RECOVERABLE_MODEL_FAILURE` | Logged to ledger -> Deterministic Fallback |
| `ModelMismatchError` | `RECOVERABLE_MODEL_FAILURE` | Fails closed (no LLM substitution) -> Fallback |
| `MalformedModelResponseError` | `RECOVERABLE_AGENT_PROPOSAL_FAILURE` | Bounded correction round (if rounds remain) |
| `ProposalValidationError` | `RECOVERABLE_AGENT_PROPOSAL_FAILURE` | Structured feedback -> Next correction round |
| `DUPLICATE_SEMANTIC_PROPOSAL` | `RECOVERABLE_AGENT_PROPOSAL_FAILURE` | Structured feedback -> Next correction round |
| `CORRECTION_EXHAUSTED` (3 rounds) | `RECOVERABLE_AGENT_PROPOSAL_FAILURE` | Logged to ledger -> Deterministic Fallback |
| `HARD_SCIENTIFIC_STOP` | `HARD_SCIENTIFIC_STOP` | Immediate Halt (0 calls, 0 fallback) |

### Deterministic Fallback Guarantee:
When fallback occurs, proposals are supplied exclusively by `DeterministicModelingCandidateGenerator` from Foundation-3. No emergency LLM, no model switching, and no prompt relaxation.

---

## 7. Proposal Custody, Ledger Lineage, and Duplicate Detection

### Complete Training Lineage in `AgentProposalLedger`:
Every interaction is recorded in append-only `AgentProposalLedger`:
- `status`: `ACCEPTED`, `PARSE_REJECTED`, `SCHEMA_REJECTED`, `COMPILER_REJECTED`, `EXECUTION_FAILED`, `DUPLICATE_REUSED`.
- `prompt_digest`, `runtime_identity_digest`, `raw_response_sha256`, `rejection_code`, `feedback`.
- Preserves negative examples and correction trajectories for future Qwen fine-tuning.

### Semantic Duplicate Detection:
`compute_semantic_proposal_digest(...)` binds `(learner_id, preprocessing_program_id, hyperparameters, seed)` into a canonical SHA-256 digest.
- Changing `rationale`, `proposal_id`, or JSON key ordering CANNOT bypass duplicate detection.
- Duplicates are rejected with `DUPLICATE_SEMANTIC_PROPOSAL` structured feedback and cannot consume candidate diversity slots.

---

## 8. Separation of Identities & Non-Authoritative Metadata

The following identities are strictly separated and cannot be conflated:
1. `prompt_digest`: SHA-256 of compiled UTF-8 prompt envelope text.
2. `runtime_identity_digest`: RFC-8785 digest of physical Ollama runtime + generation settings.
3. `raw_response_sha256`: SHA-256 of unmodified response text from Ollama.
4. `semantic_proposal_digest`: Canonical digest of learner, preproc program, hyperparameters, and seed.
5. `candidate_digest`: Server-owned SHA-256 binding recipe digest, learner, hyperparameters, and server complexity.
6. `evaluation_digest`: Server-owned digest binding candidate, dataset fingerprint, and inner-CV fold manifest.

**Agent Rationale**: Rationale metadata is preserved for observability but has ZERO effect on compiler acceptance, complexity, candidate identity, evaluation identity, or ranking.

---

## 9. Dedicated Test Suite Verification (55 / 55 PASS)

Located in [`tests/v6/test_v6_qwen_modeling_proposal_provider.py`](file:///home/shady/Vixana-V6-automl/tests/v6/test_v6_qwen_modeling_proposal_provider.py):

| Gate Identifier | Description | Status |
|---|---|---|
| `test_gate_a` | Provider implements `ModelingProposalProvider` contract | **PASS** |
| `test_gate_b` | Accepts only sanitized `ModelingAgentContext` | **PASS** |
| `test_gate_c` | Uses Foundation-5.2 `ModelingAgentPromptCompiler` | **PASS** |
| `test_gate_d` | Uses Foundation-5.3 `OllamaQwenClient` | **PASS** |
| `test_gate_e` | Prompt digest preserved through lineage | **PASS** |
| `test_gate_f` | Runtime identity digest preserved | **PASS** |
| `test_gate_g` | Raw response digest preserved | **PASS** |
| `test_gate_h` | Valid Qwen response reaches `ProposalValidator` | **PASS** |
| `test_gate_i` | Foundation-4 is sole semantic authority | **PASS** |
| `test_gate_j` | Valid proposal accepted | **PASS** |
| `test_gate_k` | Invalid learner rejected with structured feedback | **PASS** |
| `test_gate_l` | STUB learner rejected with structured feedback | **PASS** |
| `test_gate_m` | Illegal hyperparameter rejected | **PASS** |
| `test_gate_n` | Out-of-range hyperparameter NOT silently clipped | **PASS** |
| `test_gate_o` | Agent cannot declare complexity | **PASS** |
| `test_gate_p` | Agent cannot declare candidate_digest | **PASS** |
| `test_gate_q` | Agent cannot declare evaluation_digest | **PASS** |
| `test_gate_r` | Rationale cannot affect validation or complexity | **PASS** |
| `test_gate_s` | Recoverable rejection creates structured feedback | **PASS** |
| `test_gate_t` | Round-2 correction prompt uses Foundation-5.2 protocol | **PASS** |
| `test_gate_u` | Round-3 correction allowed when policy permits | **PASS** |
| `test_gate_v` | Round-4 impossible (`ValueError`) | **PASS** |
| `test_gate_w` | Correction loop cannot become infinite (halts at 3) | **PASS** |
| `test_gate_x` | Successful correction returns accepted proposal | **PASS** |
| `test_gate_y` | Correction exhaustion produces terminal disposition | **PASS** |
| `test_gate_z` | Provider unavailable follows recovery policy | **PASS** |
| `test_gate_aa` | Timeout follows recovery policy | **PASS** |
| `test_gate_ab` | Malformed response follows recovery policy | **PASS** |
| `test_gate_ac` | Model mismatch never substitutes another model | **PASS** |
| `test_gate_ad` | No model auto-download or `/api/pull` | **PASS** |
| `test_gate_ae` | Fallback used only when policy permits | **PASS** |
| `test_gate_af` | Fallback uses existing deterministic generator | **PASS** |
| `test_gate_ag` | `HARD_SCIENTIFIC_STOP` causes immediate halt | **PASS** |
| `test_gate_ah` | Hard stop sends zero correction requests | **PASS** |
| `test_gate_ai` | Hard stop performs zero fallback | **PASS** |
| `test_gate_aj` | Rejected attempts written to `AgentProposalLedger` | **PASS** |
| `test_gate_ak` | Accepted attempts written to `AgentProposalLedger` | **PASS** |
| `test_gate_al` | Correction attempts preserve complete lineage | **PASS** |
| `test_gate_am` | Duplicate semantic proposals detected | **PASS** |
| `test_gate_an` | Different rationale cannot bypass duplicate detection | **PASS** |
| `test_gate_ao` | Different proposal_id cannot bypass duplicate detection | **PASS** |
| `test_gate_ap` | `outer_eval` never reaches Qwen | **PASS** |
| `test_gate_aq` | Holdout labels never reach Qwen | **PASS** |
| `test_gate_ar` | Raw row IDs never reach Qwen | **PASS** |
| `test_gate_as` | Telemetry does not affect scientific proposal identity | **PASS** |
| `test_gate_at` | Qwen cannot execute code | **PASS** |
| `test_gate_au` | Qwen cannot execute learner fits | **PASS** |
| `test_gate_av` | Qwen cannot call preprocessing executor | **PASS** |
| `test_gate_aw` | Qwen cannot invoke modeling search | **PASS** |
| `test_gate_ax` | Qwen cannot rank candidates | **PASS** |
| `test_gate_ay` | Qwen cannot select winner | **PASS** |
| `test_gate_az` | Normal regression tests make zero real network calls | **PASS** |
| `test_gate_ba` | Live provider test isolated | **PASS** |
| `test_gate_bb` | Headless deterministic path works with provider disabled | **PASS** |
| `test_gate_bc` | Provider disabled produces bit-for-bit identical behavior | **PASS** |

---

## 10. Live End-to-End Provider Test Verification (1 / 1 PASS)

Executed via:
```bash
VIXANA_RUN_LIVE_OLLAMA_TEST=1 pytest -v tests/v6/test_v6_qwen_modeling_proposal_provider_live.py
```

Result:
```text
tests/v6/test_v6_qwen_modeling_proposal_provider_live.py::test_live_qwen_modeling_proposal_provider_end_to_end PASSED [100%]
============================== 1 passed in 16.05s ==============================
```

- Connected to live local Ollama daemon at `http://127.0.0.1:11434`.
- Model: `qwen2.5-coder:3b-instruct-q4_K_M` (digest `f72c60cabf6237b07f6e632b2c48d533cef25eda2efbd34bed21c5e9c01e6225`).
- Submitted real prompt envelope compiled via Foundation-5.2.
- Received real structured proposal response from Qwen.
- Successfully passed through Foundation-4 `ProposalValidator.validate(...)`.
- Recorded complete lineage in `AgentProposalLedger`.
- Produced immutable `ModelingProposalProviderResult` with raw response custody and separated telemetry.

---

## 11. Full Authoritative V6 Regression Suite (407 / 407 PASS)

Ran all 15 test suites across Preprocessing, Modeling Foundations 1–3, Mainline, Gate 6, Boundary, Identity, Prompt, Client, and Provider:

```text
============================= test session starts ==============================
platform linux -- Python 3.14.7, pytest-9.1.1, pluggy-1.6.0
rootdir: /home/shady/Vixana-V6-automl
configfile: pytest.ini
plugins: dash-4.4.1, typeguard-4.6.0, anyio-4.13.0
collected 410 items

tests/v6/test_v6_modeling_search.py ..........................           [  6%]
tests/v6/test_v6_modeling_execution.py ...............................   [ 13%]
tests/v6/test_v6_modeling_foundation.py ............................     [ 20%]
tests/v6/test_v6_preprocessing_search.py ............................... [ 28%]
..........                                                               [ 30%]
tests/v6/test_v6_preprocessing_foundation.py ..................          [ 35%]
tests/v6/test_v6_preprocessing_execution.py ......................       [ 40%]
tests/v6/test_v6_mainline_core.py ...........                            [ 43%]
tests/v6/test_gate6_s20c_operational.py ................                 [ 47%]
tests/v6/test_v6_modeling_agent_boundary.py ............................ [ 53%]
..                                                                       [ 54%]
tests/v6/test_v6_modeling_agent_identity.py ............................ [ 61%]
...........................                                              [ 67%]
tests/v6/test_v6_modeling_agent_prompt.py .............................. [ 75%]
...                                                                      [ 75%]
tests/v6/test_v6_ollama_qwen_client.py ................................. [ 83%]
........                                                                 [ 85%]
tests/v6/test_v6_ollama_qwen_client_live.py ss                           [ 86%]
tests/v6/test_v6_qwen_modeling_proposal_provider.py .................... [ 91%]
...................................                                      [ 99%]
tests/v6/test_v6_qwen_modeling_proposal_provider_live.py s               [100%]

============ 407 passed, 3 skipped, 8 warnings in 488.11s (0:08:08) ============
```

---

## 12. Official Success Markers

```text
STEP_ID:
V6-MODELING-FOUNDATION-5.4

STEP_STATUS:
PASS

QWEN_MODELING_PROPOSAL_PROVIDER:
COMPLETE

REAL_QWEN_PROPOSALS:
VERIFIED

FOUNDATION_4_VALIDATOR_AUTHORITY:
PRESERVED

BOUNDED_CORRECTION_LOOP:
PASS

MAX_CORRECTION_ROUNDS:
3

HARD_SCIENTIFIC_STOP:
PRESERVED

DETERMINISTIC_FALLBACK:
PRESERVED

AGENT_PROPOSAL_LEDGER:
COMPLETE

OUTER_EVAL_VISIBLE_TO_QWEN:
NO

QWEN_EXECUTION_AUTHORITY:
NONE

QWEN_RANKING_AUTHORITY:
NONE

MODELING_LLM_PROVIDER_INTEGRATED:
YES

AUTOML_SEARCH_USING_QWEN:
NO

SHADOW_EVALUATION_STARTED:
NO

FINE_TUNING_STARTED:
NO

REGRESSION_BASELINE:
407 passed, 3 skipped in 488.11s

LIVE_QWEN_PROVIDER_TEST:
PASS (1 / 1 PASS in 16.05s)

READY_FOR_MODELING_FOUNDATION_5.5:
YES

NEXT_STEP_STARTED:
NO

STOP_MARKER:
READY_FOR_HUMAN_REVIEW
```
