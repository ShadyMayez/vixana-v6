# V6 independent pipeline audit and safe fixes — 2026-09-30

Status: **bounded software fixes implemented; production release blocked by integration and evidence gaps below.** This is a source/code audit, not a certification of model quality or the active fine-tuning run.

## Scope and preservation

The supplied handoff identifies Antigravity as the implementation agent and Foundation 5.9 QLoRA as the ongoing task. There is no separate Antigravity runtime module to wire into Vixana. The inspected implementation is `backend/automl/v6/`, including its mainline, preprocessing, modeling, agent proposal, worker, identity, and ledger boundaries.

At audit start the worktree already contained changes to `v6_mainline.py` / `v6_mainline_contracts.py` and numerous untracked Foundation modules, tests, and reports. Those changes were preserved and updated in place only within this audit's scope. No commit, push, reset, rebase, branch change, environment installation, or historical-report rewrite occurred.

Foundation 5.9 training PID 472354 was observed running before and during this audit. No GPU query/use, live model request, Ollama restart, training/configuration/checkpoint edit, corpus regeneration, adapter deployment, or held-out file access was performed. The trainer source was read statically; its protected data was not loaded. Test processes used `CUDA_VISIBLE_DEVICES=''`, bounded BLAS/OpenMP threads, and CPU fixtures. Training metrics were read only to confirm continued progress.

The attachment ends partway through “AUDIT AREA 7”; this audit uses its supplied constraints and the complete request, without inventing missing sections.

## Actual execution paths

1. **Production HTTP/Electron path:** `backend/main.py` registers `_UnavailableV6ProductionAdapter` with `runtime_capable=False` and no authorized workloads. Gate 5 dispatch checks capability/custody and refuses unavailable V6 execution. The new modeling stack is not a production-reachable finished application.
2. **Core mainline:** `V6MainlineOrchestrator.run_pipeline` validates development input, profiles development rows, checks leakage, prepares preprocessing, evaluates a CPU portfolio and deterministic feature candidates, ranks a finalist, performs an outer-train refit, scores outer evaluation, and returns decision provenance. It retains the older single-development-holdout architecture, rather than calling the new complete-OOF modeling search.
3. **Preprocessing foundation:** canonical data/type inference → `DatasetProcessingProfile` → deterministic planner/registry/compiler → candidate × probe × fold execution → fold-local fitted transformations → complete OOF evidence → survivor descriptors. Mainline optionally calls this search but takes its first survivor.
4. **Modeling foundation:** `ModelingSearchEngine.search` receives survivors and deterministic/custom/agent candidates → compiler → cached fold-local preprocessing views → `ModelingExecutor` → isolated `modeling_worker_child` → prediction artifacts → exact-once OOF reconstruction → experiment ledger → deterministic ranking → frozen recipe. Locked model refit and `InferenceDeploymentBundle` exist separately.
5. **Proposal boundary:** development-only `ModelingAgentContext` → compiled prompt/runtime identity → `OllamaQwenClient` injectable HTTP transport → parsed/validated proposal → bounded correction or fallback → deterministic candidate translation. The agent has no direct Python/tool execution or ranking authority in this path. `ModelingAgentShadowEvaluator` is another consumer, retaining round-specific evidence and comparing empirical OOF outcomes.
6. **Offline training:** the standalone Foundation 5.9 trainer reads train/validation JSONL, tokenizes/masks assistant targets, trains QLoRA, validates per epoch, and selects an adapter checkpoint. It is not invoked for user dataset runs and was not modified or executed by this audit.

## Reproduced defects and fixes

Each group below has regression coverage. Reports from prior milestones were treated as claims; these fixes follow source tracing and failing tests.

| ID | Root cause / observed failure | Safe change and regression evidence |
|---|---|---|
| MAIN-1 | Failed locked refit returned COMPLETE/DEGRADED without outer metric evidence. | Return FAILED, retain finalist/provenance and explicit refit failure reason; scripted refit-failure test. |
| MAIN-2 | Reusing an orchestrator accumulated counts and retained prior preprocessing/recipe/events. Concurrent entry could overwrite that state. | Reset run-local state, create a fresh owned worker authority, reject concurrent/reentrant use with a per-instance lock, and mark unexpected errors FAILED. |
| MAIN-3 | Default categorical dictionaries were rebuilt separately for validation/evaluation, changing numeric meanings and admitting unseen categories. | Fit vocabulary on the corresponding training partition and replay it; unseen values remain zero. Numeric detection scans training values rather than row zero. |
| MAIN-4 | Profiles and exact-target-copy detection inspected outer-evaluation targets/features. A development target copy escaped rejection if holdout values differed. | Use outer-train statistics/leakage checks and inner-fit type evidence; regression verifies protected rows do not affect profile counts. |
| MAIN-5 | Expanded preprocessing matrices were labeled with raw input column names. | Pass actual transformed feature names through baseline, feature-search, transformed portfolio, and refit worker calls. |
| MAIN-6 | Multiclass log loss let sklearn reorder labels independently of probability columns; regression scoring ignored extra columns. | Encode targets by declared class order and validate shape, finiteness, labels, and probability bounds before scoring. |
| MAIN-7 | Reused output roots could delete prior authority receipts; batch-close exceptions were silently swallowed. | Use a private execution directory per run, preserve prior receipts, propagate finalization exceptions, and expose unclosed-batch diagnostics/events. The unresolved batch-completion contract is listed below. |
| PRE-1 | Caller-supplied folds could train on their own validation rows or omit/duplicate OOF rows. | Shared pre-fit validation checks unique rows/folds, nonempty partitions, membership, disjointness, and exact-once coverage. Both searches use it. |
| PRE-2 | PCA/SVD fit numeric-only matrices but replayed numeric + encoded categorical matrices. | Fit reducers on the same frozen branch representation they will transform; guard PCA densification and preserve sparse SVD. |
| PRE-3 | Sparse results skipped finite validation; empty sparse results advertised sparse storage but provided dense storage. | Check stored sparse values and match empty storage to its contract. |
| PRE-4 | Frozen preprocessing refit lost metadata/schema/seed and could reject or change a valid recipe. | Preserve program metadata, schema, and effective reducer seeds during replay. |
| PRE-5 | Re-inference discarded canonical UNSUPPORTED evidence for mixed objects. | Reuse profile type evidence, preventing silent stringification acceptance and duplicate inference work. |
| PRE-6 | `no_mean` still centered numeric values. Accepted column bindings were ignored by numeric/categorical/structural operators. | Honor the scaling profile and bound fit/transform operations to their declared columns. |
| PRE-7 | Probe scoring misinterpreted labels such as 1/2 and reversed probability-column order; mainline omitted the task's class-order handoff. | Carry explicit class order from mainline through search, align probe probabilities against fitted classes, retain class identity in OOF artifacts, and score with indexed labels. |
| MOD-1 | Reversed/nonstandard classification labels produced wrong AUC/log loss; inference returned encoded indices. | Score using declared probability-column indices and decode predictions to original labels. |
| MOD-2 | Concurrent fits shared request/response filenames; temporary directories leaked. | Use a unique, automatically cleaned per-fit directory beneath the caller's root; preserve caller files and set worker BLAS thread limits before startup. |
| MOD-3 | OOF reconstruction accepted duplicate development IDs or inconsistent fold class/task contracts. | Reject corrupted coverage/class/task evidence and bind fold view cache keys to actual fold contents. |
| MOD-4 | Unknown learner IDs aborted search; specific execution failures were flattened into FIT_FAILED. | Record compiler rejection and continue recoverable search; preserve prediction, serialization, resource and nonfinite statuses and record OOF failures before hard stop. |
| MOD-5 | Frozen model recipes stored validation row IDs as feature names; locked refit could change seed/partition. | Store materialized feature names and reject explicit locked seed/partition mismatches. |
| MOD-6 | Evaluation identities omitted task class order and learner registry identity. | Bind task/registry digests and bump evaluation protocol to 1.1, invalidating pre-fix metric cache identities. |
| MOD-7 | Ledger cache hits returned summary scores with no OOF/fold evidence and could freeze empty feature names. | Keep complete process-local evidence, revalidate fold lineage/coverage/metrics before reuse, preserve feature names, and recompute summary-only restored entries. Present-but-corrupted scientific evidence must hard stop. |
| AGENT-1 | Custody/OOF exceptions are siblings of `HardScientificStopError` and reached generic fallback handlers. | Apply the authoritative recovery policy to every exception path in provider/shadow; scientific failures propagate without retries/fallback. |
| AGENT-2 | Per-cycle results exposed cumulative counters and old artifacts; shadow double-counted requests. | Return per-cycle deltas/slices while retaining intentional session totals and duplicate memory. |
| AGENT-3 | Provider/session correction budgets were ignored; shadow's smaller budget could still issue three calls when one remained. | Enforce budgets before each generation and bound each provider cycle by the caller's remaining request/round allowance. |
| AGENT-4 | Parser coerced malformed identifiers/rounds, missing fields escaped as KeyError, and declared typed proposals were rejected. | Preserve types, raise structured malformed errors, and revalidate typed proposals through the same contract. |
| AGENT-5 | Explicit HARD_SCIENTIFIC_STOP categories became recoverable; transport accepted wrong model names or unfinished responses. | Preserve category classification and require matching response identity and terminal completion. |
| AGENT-6 | Shadow associated every correction record with the last round's prompt/response hashes. | Bind each ledger round to its own raw artifact and avoid fabricated evidence on transport failure. |

## Verification

Final combined foundation/offline gate: **530 passed, 12 sklearn deprecation warnings, 345.65s**, with stable final source. This covers all 15 selected `test_v6_*.py` files (including audit regressions), excluding the protected/live/corpus files listed below and the separately run mainline core suite. It is not the entire historical repository test suite. Existing tests were run before and alongside regression additions. Full live/GPU/corpus gates are deliberately outside this pass while Foundation 5.9 is active.

- Mainline full gate: **22 passed in 143.07s**, covering the existing real CPU worker suite plus 11 audit regressions. The late class-order handoff regression then brought the audit-only gate to **12 passed**. Eight initial failures were reproduced; finalization swallowing was independently reproduced. The new lifecycle, receipt preservation, schema, custody and scoring regressions use scripted worker evidence.
- Preprocessing: original 81 tests passed before changes; final expanded gate **106 passed**, including 25 regressions and the classification-order follow-up.
- Modeling: expanded foundation/execution/search gate **103 passed**; after the final cache-corruption hard-stop tightening, all **38 search tests passed**. Summary-only cache restoration and corrupt present evidence have distinct recovery behavior.
- Agent/provider: six offline suites passed 302 tests before the final shadow budget/lineage cases; the subsequent provider/shadow gate passed **135 tests**, plus **5** final focused checks. The combined rerun covers these additions.
- Test exclusions: `*_live.py`, QLoRA smoke tests (which load a real tokenizer and corpus), corpus expansion/remediation tests, and external-evidence/corpus tests. No held-out corpus was opened for validation.
- No installed Ruff, Mypy, or Pyright was found, and no applicable Python lint/type-check configuration was found. Python compilation and whitespace checks serve as the available static gate. The UI was not changed, so a frontend build is not evidence for these backend fixes.
- An intermediate combined run reported 518 passes and two failures: a shadow module loaded before its final hard-stop edit, and parser rejection precedence for the legacy `proposals` envelope. The current shadow implementation was verified again; unknown/forbidden-field rejection precedence was restored without permitting malformed proposals. Both pass in the final 530-test combined run.
- Corrected parser/production-wire/hard-stop verification: **44 passed**.
- Additional legacy import-fence + production-dispatch gate: **20 passed, 1 pre-existing failure**. `test_v6_tree_contains_no_autogluon_reference` lexically rejects existing comment/provenance/rejected-model references in untouched `modeling_agent_external_evidence.py`, `build_finetune_corpus.py`, and `evidence_census_5_8.py`. The observed matches are not imports or framework execution. Neither the historical guard nor these corpus sources were rewritten to conceal the mismatch. This repository-wide gate is not green.

Local diagnostic logs (not durable source): `/tmp/vixana-combined-offline-audit-final-tests.log`, `/tmp/vixana-mainline-audit-final-tests.log`, `/tmp/vixana-audit-final-boundary-tests.log`, `/tmp/vixana-audit-dispatch-tests.log`. The active trainer source was byte-compared against its pre-audit snapshot and is unchanged. Runtime-module syntax checks and `git diff --check` passed.

## Remaining risks and discrepancies — not repaired or certified

**Production integration:** V6 HTTP/UI execution remains unavailable. Mainline still implements the older portfolio/feature-search path; it neither carries every preprocessing survivor into joint modeling search nor consumes the Qwen provider/new inference bundle. Wiring this is a separate implementation, not a safe local bug fix. Historical completion reports cannot establish production reachability.

**Mainline authority/completion:** Mainline still appends closed-form fit coordinates and writes authority private maps from a broad authorization object. `close_batch_if_ready()` can return `None` for an unstarted/unresolved batch; mainline now reports that truth via `authority_batch_closed` and `BATCH_NOT_CLOSED`, but its legacy COMPLETE/DEGRADED convention does not require a stop receipt. Resolving planned/skipped coordinates and the authorization contract requires a dedicated change. A result marked COMPLETE here is not a production release certificate.

**Resources/cancellation:** Modeling search's thread budget is not consistently passed to fitting unless an explicit resource policy is supplied. Peak RSS checks are not a hard process-tree memory limit. Direct subprocess timeout does not provide future descendant-process cancellation supervision. No end-to-end cancellation token is integrated through the new search/provider stack. Concurrent use of a single stateful provider or ledger remains unsupported; callers should own them per session.

**Preprocessing capability contracts:** Some accepted overrides remain unimplemented (`add_indicator`, robust quantiles, one-hot unknown behavior, reducer solver/components). Reducers are allowed in branches that only execute them globally. Text/datetime paths and fold-local type changes need an explicit supported-schema policy. Survivor baseline-retention text conflicts with existing `max_survivors=1` tests. These need reject-or-implement decisions rather than undocumented parameter coercion.

**Identity/custody depth:** Several frozen dataclasses contain mutable dictionaries/arrays. Existing public inputs can supply digests that do not independently prove actual row/data custody. Runtime evaluation keys now bind task and registry but do not attest every installed dependency binary. Ollama response-name validation cannot attest a tag's digest changing after cached discovery. Prompt quarantine is heuristic rather than a complete information allowlist.

`ModelCandidate.candidate_digest` directly excludes runtime measurements and dataset fingerprints, but includes the preprocessing program digest. That program digest includes metadata such as `profile_digest` and description, so strict semantic-only identity separation is not complete transitively. Normalizing that contract would require coordinated identity/version changes; frozen training identities were not rewritten here.

**Observability:** Shadow provider-failure rates count raised exceptions but can omit explicit unavailable-result statuses. Scientific result identities and per-round lineage are corrected; this remaining operational counter should not be interpreted as a complete provider reliability measurement.

**Performance:** Preprocessing search repeats a candidate/fold transformation for each probe. Modeling caches views within a search, but broader caching needs complete evidence/custody ownership. No speculative shared cache was introduced.

**Training follow-up:** The active trainer checks dataset record counts and forbidden path identity, not a complete frozen-manifest/content verification; the training selection stores rounded validation losses. These are static observations for a post-training review, not changes to the running configuration. Provider/shadow evidence fixes may matter when reviewing historical corpus lineage; this audit does not assert that dataset_v4 is invalid and does not regenerate or requalify it. Fine-tuned adapter quality, held-out evaluation, deployment, and training completion remain unverified here.

The older `build_finetune_corpus.py` also contains a synthetic `0.85 - (0.01 * c_idx)` score labeled as empirical benchmark evidence. Its presence does not prove the current remediated dataset_v4 contains that evidence; tracing the frozen corpus lineage is deferred to the training owner's separate review. This older builder was not executed or edited.

## Review outcome

The safe-fix scope preserves the current work and public execution roles: the model proposes, compilers validate, deterministic CPU code executes/ranks, and integrity failures stop. Regressions cover concrete failures rather than source-text assertions. Production readiness remains **blocked** by the documented integration, authorization/completion, resource, and contract gaps. The running Foundation 5.9 task remains owned by its existing process.

| Review layer | Result |
|---|---|
| Plan alignment | PASS for the independent audit and bounded CPU/offline fix pass; active training and unrelated work preserved. |
| System integrity | ISSUES REMAIN: cross-component bugs above repaired, with the remaining authority/custody/capability gaps explicitly unresolved. |
| Production readiness | BLOCKED: unavailable product wiring, incomplete completion/resource contracts, unverified adapter quality, and one pre-existing legacy test failure. |

Workflows used: repository `remember`, `architect`, and `review`; ECC's local-evidence `production-audit`. No external audit service or messaging integration was used.
