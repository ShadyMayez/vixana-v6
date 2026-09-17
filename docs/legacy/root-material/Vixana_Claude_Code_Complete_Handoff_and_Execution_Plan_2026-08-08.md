# Vixana — Complete Claude Code Handoff and Execution Plan

**Prepared:** 8 August 2026  
**Audience:** Claude Code, the Vixana owner, and future reviewers  
**Purpose:** Give a new coding agent enough verified context to inspect, plan, repair, and continue Vixana without relying on the earlier conversation.

> **Current gate decision:** `WP0 = NOT FROZEN`  
> **Current authorization:** `WP1 = PAUSED / DENIED`  
> **Production acceptance:** `NOT APPROVED`

This is a think-first handoff. Claude Code must inspect the real repository and artifacts before editing. Statements are labeled so reported claims are not mistaken for independently verified facts.

---

## 1. Instructions to Claude Code

### 1.1 First response: plan and evidence only

Do not modify code in the first pass. Begin with read-only discovery and return:

1. the actual Git repository root, remote URL(s), branch, `HEAD`, and dirty-worktree status;
2. the exact architecture and call graph currently implemented;
3. whether the claimed WP0 v13 archive and all 14 source files exist;
4. independent hashes, file counts, validator results, and source-level findings;
5. contradictions between this handoff and the repository;
6. a minimal file-by-file plan for the smallest acceptable next change;
7. commands and acceptance evidence for every proposed step;
8. explicit stop conditions and rollback/recovery notes.

Do not infer success from terminal transcripts, Markdown reports, local path names, or a validator's own `[OK]` messages. Inspect the bytes and implementation.

### 1.2 Repository identity

The repository was repeatedly reported at:

```text
/home/shady/Vixana
```

No verified GitHub/repository URL is present in the available record. Do not invent one. Discover it from the repository:

```bash
cd /home/shady/Vixana
git rev-parse --show-toplevel
git remote -v
git branch --show-current
git rev-parse HEAD
git status --short --branch
git diff --stat
git diff --cached --stat
```

Record the exact output in the discovery report. Preserve all pre-existing user changes. Do not reset, clean, overwrite, or reformat unrelated files.

### 1.3 Authority rule

No agent—Claude, ChatGPT, a local LLM, a browser agent, or a critic—owns statistical truth or state authority. Agents may propose. Deterministic fail-closed services alone may:

- access protected data;
- create folds and row commitments;
- fit transformations;
- score predictions;
- reserve protected partitions;
- allocate budgets;
- close candidate pools;
- select and promote artifacts;
- build protected-evaluation artifacts;
- commit confirmation or terminal outcomes;
- sign and verify receipts.

Free text must never directly create code, state transitions, entitlements, memory facts, promotions, or protected-data access.

---

## 2. Evidence vocabulary

Use these labels in every report:

| Label | Meaning |
|---|---|
| `VERIFIED` | Reproduced directly from repository bytes, executable tests, or an independently inspected artifact. |
| `REPORTED` | Claimed in an earlier submission but not independently reproduced. |
| `PARTIAL` | Some evidence exists, but connected proof is incomplete. |
| `PLANNED` | Target design, not current behavior. |
| `CONTRADICTED` | Repository or artifact evidence disagrees with the claim. |
| `INVALID / RETIRED` | Must not be used as baseline, proof, or authority. |
| `UNKNOWN` | Must be discovered; do not guess. |

The most important current distinction is that WP0 was repeatedly **reported** as passing locally, but the final candidate archive was never transferred to the prior reviewing environment. Therefore it was never independently frozen.

---

## 3. What Vixana is

Vixana is intended to be a **verifiable, local-first agentic AutoML system for supervised tabular classification and regression**.

Its proposed research contribution is not a new classifier. It is a governance architecture in which bounded agents reason about datasets, features, models, external research, and repairs, while deterministic services enforce scientific validity and emit replayable, cryptographically connected evidence.

### 3.1 Operational objective

Find the best valid generalizing tabular pipeline that can be discovered within local compute limits, without allowing agents or protected results to corrupt the evaluation protocol.

### 3.2 Scientific objective

Measure whether governed agentic reasoning improves search efficiency, experiment quality, diagnosis, or auditability under fixed data, folds, hardware, time, and failure accounting. Do not claim general superiority unless a preregistered multi-case evaluation supports it.

### 3.3 Binding scope

- Supervised tabular classification and regression only.
- Local-first execution.
- Patch and harden the existing V5/V6 workflow; do not replace it with a new service architecture.
- Preserve existing public run, status/UI, ledger, and export contracts unless repository evidence proves a required incompatible correction.
- One sealed terminal evaluation after the development winner is frozen.
- Optional browser research receives only allowlisted aggregated/redacted development information.
- Compute-aware behavior for the reported machine: Intel i5-11300H, GTX 1650 with 4 GB VRAM, and 16 GB RAM.

### 3.4 Non-goals for the current cycle

- No computer vision or NLP expansion.
- No cloud-provider migration.
- No arbitrary package installation by an agent or browser.
- No giant one-model-per-role multi-agent platform.
- No exhaustive search across every model and preprocessing combination.
- No terminal-holdout feedback into feature discovery, HPO, thresholds, ensembling, research, or memory.
- No guaranteed 80%, 90%, or other accuracy promise.
- No hardcoded dataset-specific feature names in the general engine.
- No OpenAI API dependency before the later WP17 gate.

---

## 4. Existing product architecture to preserve and verify

The reviewed/reported topology is:

```text
Electron desktop UI
  -> local FastAPI backend
  -> existing V5 orchestrator and stage contracts
  -> deterministic policy, folds, metrics, budgets, state, and artifacts
  -> local Ollama model router for advisory agents
  -> CPU/GPU Python ML workers
  -> isolated read-only Chromium/Playwright research worker
  -> append-only run/evidence directory
```

Earlier repository evidence reported:

- Electron is the active desktop UI; OpenHands is not.
- `V5Pipeline` implements the staged workflow.
- `GodSupervisor.evaluate()` is deterministic Python.
- `FamilyBudgetPolicy` contains family caps.
- a touchless holdout gate exists in the V5 pipeline.
- Stage 4 custom code was guarded by an in-process AST sandbox, which is not equivalent to OS/process isolation.
- `CloudResearchAgent` was intended to send aggregated metadata only.
- Proponent/Skeptic roles appeared in documentation but were not necessarily implemented.

Claude Code must verify each of these against the current commit. Treat the earlier paths as leads, not proof:

```text
frontend/electron-main.js
backend/brain/v5/v5_pipeline.py
backend/brain/v5/god_supervisor.py
backend/orchestration/family_budget.py
backend/brain/v5/stage4_code_lab.py
backend/brain/v5/cloud_research_agent.py
tests/backend/
```

### 4.1 Existing interfaces that should normally be patched, not replaced

- `diagnose()` and the Stage 1.2 diagnosis flow;
- the existing orchestrator;
- status/UI event contracts;
- ledger and export contracts;
- existing Stage 1 through Stage 5/6 boundaries where repository evidence confirms them.

Do not begin a microservice rewrite. First map the current call graph and make the smallest compatible correction.

---

## 5. Core architectural principles

| ID | Principle | Required behavior |
|---|---|---|
| P1 | Authority separation | Agents propose; deterministic code validates, executes, scores, promotes, and stops. |
| P2 | Fail closed | Missing evidence, malformed data, unknown schemas, stale manifests, illegal transitions, or ambiguous provenance stop safely. |
| P3 | Fold locality | Every learned transform, encoder, sampler, selector, calibrator, stacker, and retrieval artifact fits only on authorized training rows. |
| P4 | OOF truth | Development decisions use out-of-fold predictions with immutable row/fold provenance. |
| P5 | Touchless terminal audit | The final set is invisible until one frozen audit and cannot reopen development. |
| P6 | Typed artifacts | Every consequential object has a versioned schema, digest, parent references, status, budget, and reason code. |
| P7 | Bounded agency | Trials, loops, retries, research calls, memory, context, and resource use have explicit caps. |
| P8 | Observable evidence | Store concise claims, evidence IDs, uncertainty, proposed action, falsification test, and stop condition—not private chain-of-thought. |
| P9 | Local-first privacy | No raw rows, secrets, local paths, or protected outcomes enter research or external-model prompts. |
| P10 | Evidence before complexity | Add a model, agent, optimizer, feature family, or platform only after an isolated benchmark shows value. |

---

## 6. Dataset and benchmark facts that must be resolved

These are historical working facts, not permission to skip repository verification.

| Item | Current treatment |
|---|---|
| Total repaired rows | `2,781` was the latest working total. |
| Development rows | `2,225` total, later partitioned as `1,780` search + `445` confirmation. |
| Sealed terminal rows | `556`. |
| Class imbalance | Approximately `1.84:1`; an older `68:1` statement is retired unless a different immutable manifest proves it. |
| Clean V5 baseline | Approximately `71%` accuracy was reported but must be reproduced under one immutable manifest. |
| `80.80%` | `INVALID / RETIRED`; contaminated by pre-split position-group statistics and target encoding. It is not a valid baseline. |
| `82.87%–85.20%` | `UNVERIFIED / POSSIBLY DIFFERENT MANIFEST`; associated in older planning with a 696-row holdout. Do not compare until provenance matches. |
| `90%` | Aspirational experiment target, not a guaranteed deliverable. |

### 6.1 Known leakage risks

At minimum, convert these into regression tests:

1. **Position-group z-score leakage:** statistics computed before the split or outside the training fold can leak validation/holdout distribution information.
2. **Target encoding leakage:** target-derived encodings must be fitted cross-fold and must never see the validation or protected target for the row being encoded.

Also test duplicate/near-duplicate rows, conflicting labels, ID columns, groups, time ordering, target proxies, post-outcome features, calibration leakage, threshold leakage, stacking leakage, feature selection leakage, and resampling leakage.

### 6.2 Immutable benchmark identity

Every valid comparison must bind at least:

```text
schema_version
run_id / study_digest
dataset_content_hash and shape
ordered feature names and schema hash
target name and task type
canonical row-identity hash
class counts
split strategy and seed
search / confirmation / terminal row commitments
fold-assignment hash
primary and secondary metrics plus parameters
recipe/config hash
code commit
dependency-lock hash
created_at
```

If the dataset, target, feature universe, rows, split, folds, metric, or metric parameters differ, a score comparison is invalid. Code or recipe changes may be informationally comparable only when the evaluation contract is identical.

---

## 7. Intended stage design

### Stage 0 — intake and canonicalization

Create stable row identities, semantic column roles, dataset/fold commitments, task type, target, split policy, metrics, warnings, and an immutable benchmark snapshot. Stop on unresolved target, identity, split, leakage, or provenance ambiguity.

### Stage 1 — classical preparation, signal audit, and feature lab

Preserve the existing `diagnose()`/Stage 1.2 flow. Add class-support and confidence warnings. Generate only typed, fold-safe, replayable features. Use bounded coarse-to-fine screening and OOF residual analysis. Suspected bad labels are findings, never silently relabeled or deleted.

### Stage 2 — model-aware classical portfolio and adaptive HPO

Route to a small compatible portfolio, not a flat model zoo. Likely families include CatBoost, LightGBM, XGBoost, HistGradientBoosting, ExtraTrees, and regularized linear models, subject to installed dependencies and data compatibility. Agents may propose hypotheses and conditional spaces; deterministic Optuna/search code owns trials, pruning, budgets, scoring, and promotion.

### Stage 3 — lazy neural/foundation escalation

Remain dormant by default. The first connected CPU slice sets Stage 3 to `DISABLED`. A later manifest may set `OPTIONAL` or `REQUIRED_IF_ELIGIBLE`, but eligibility must be a deterministic predicate over frozen plateau/prerequisite evidence. Machine load changes scheduling, not scientific eligibility.

### Stage 4 — OOF-first ensembling

Use only compatible OOF predictions with exact row/fold provenance. Reject blends that do not improve under the preregistered policy. Treat arbitrary custom-code execution as unsafe unless moved into a real sandbox.

### Stage 5 — validation, packaging, and terminal delivery

Validate candidate evidence, select a finalist deterministically, build a safe artifact in a restricted builder, perform one confirmation event, and only after confirmation `PASS` build and evaluate the terminal artifact. The main pipeline must never receive terminal prediction arrays.

---

## 8. Baseline 2.1 normative security and evaluation design

The controlling master-plan digest was reported as:

```text
71f58e1a7c3a820b46bb061b4988a4340bbe69221612b87afbe4308cce3f5eb4
```

Claude Code must independently hash the exact plan/spec file it finds and determine whether this digest still identifies the intended source.

### 8.1 Protected partition identity

Register exact canonical row commitments for `1,780` search, `445` confirmation, and `556` terminal rows. Prove no duplicates within a partition and no overlap across partitions or previously reserved/consumed protected rows. A new whole-partition hash must not bypass subset, superset, partial-overlap, row-reordering, row-ID reuse, or relabeling checks.

### 8.2 Atomic reservation lifecycle

The custodian, not the pipeline, creates entitlements and reserves partitions transactionally:

```text
UNUSED
  -> RESERVED(study_digest, event_type)
  -> CONSUMED_PROTECTED

UNUSED
  -> RESERVED(study_digest, event_type)
  -> RELEASED_UNTOUCHED

CONSUMED_PROTECTED
  -> RECLASSIFIED_TO_DEVELOPMENT
```

`RECLASSIFIED_TO_DEVELOPMENT` is irreversible and waives future independence claims. `SPENT` was removed because it blurred protected-result existence with safe reuse.

### 8.3 Separate protected-event transactions

Every transaction is keyed by:

```text
(study_digest, event_type)
event_type in {CONFIRMATION_EVAL, TERMINAL_EVAL}
```

Confirmation and terminal evaluation require different requests, bindings, artifacts, journals, commits, and receipts. Terminal creation is denied until the same study has a delivered confirmation `PASS`, a verified restricted-builder receipt, and a committed terminal-artifact binding.

### 8.4 Idempotency and crash recovery

The scientific guarantee is one committed authorized outcome per protected event:

```text
AVAILABLE
  -> RESERVED
  -> ARTIFACT_VALIDATED
  -> PREDICTIONS_COMMITTED
  -> SCORE_COMMITTED
  -> RECEIPT_COMMITTED
  -> DELIVERED
```

Identical retries resume or return the same transaction. Changed artifacts, studies, events, protocols, or bindings fail. Evidence must distinguish attempts from commits; prediction, score, and receipt commit counts must each equal one.

### 8.5 Confirmation contract

The first baseline uses a preregistered absolute floor and no second reference score on the 445 rows. Missing, malformed, non-finite, or uncomputable required evidence yields `INCONCLUSIVE`; a computed failed constraint yields `FAIL`; only a valid score clearing the normalized floor plus margin yields `PASS`. `PASS`, `FAIL`, and `INCONCLUSIVE` all consume the confirmation event. Only `PASS` permits terminal construction.

### 8.6 Deterministic search closure and finalist selection

- Close search only after the fixed attempt budget is issued and every attempt is terminal.
- Retain `FAILED`, `TIMED_OUT`, and `QUARANTINED` attempts.
- Validate all completed candidates before ranking.
- Construct practical-tie bands from exact normalized score.
- Within a tie band, prefer preregistered resource units, complexity, and lossless candidate hash—not tiny score noise.
- Stability uses exactly three preregistered fold ledgers with sample standard deviation (`ddof=1`).
- The reference baseline is comparator-only, never a fallback winner.
- Return one finalist or `NO_PROMOTION`.

### 8.7 Restricted artifacts and evaluator safety

The required lineage is:

```text
FinalistRecipe
  -> ConfirmationArtifact + signed ArtifactBuildReceipt
  -> ConfirmationReceipt(PASS)
  -> TerminalArtifact + signed ArtifactBuildReceipt
  -> TerminalReceipt
```

Receipts bind the artifact and recipe digests, exact training-row commitment, code/dependency/environment/SBOM digests, preprocessing/ensemble/calibration/threshold/refit digests, safe format/version, identity, and signature.

The normative evaluator accepts only safe evaluator-owned adapters or an explicit safe-format allowlist. Arbitrary `pickle` or `joblib` loading is prohibited. Any future arbitrary inference runs unprivileged, networkless, label-blind, and isolated; only the scorer owns labels and receives predictions.

### 8.8 Protected-result memory

Keep evidence/events, protected reports, validated reusable facts, contradictions/supersessions, fallible summaries, and proposal-visible memory physically/logically separated. Confirmation and terminal results are not proposal-visible. Agents never receive row-level protected evidence.

---

## 9. WP0 governance contract pack

WP0 freezes the specification before runtime implementation. Its intended exact file set is 14 files under `docs/v6_governance_wp0/`:

```text
vixana_baseline_2_1_normative_spec.md
clause_registry.md
invariants.yaml
normative_schema_registry.md
state_transition_table.md
role_authority_matrix.md
threat_model_and_process_identity.md
test_catalog.md
acceptance_evidence_matrix.md
master_plan_closure_table.md
contradiction_and_dangling_reference_scan.md
inspected_worktree_manifest.json
validate_wp0_pack.py
wp0_artifact_digests.json
```

The integrity policy is:

- exact verification of all 14 filenames;
- stored SHA-256 digests for the 13 non-manifest files;
- an external archive digest binding the final package;
- the manifest does not recursively store its own digest.

### 9.1 What WP0 must prove

- self-contained Baseline 2.1 language, not “unchanged from earlier” references;
- clause IDs and no dangling normative references;
- invariant-to-schema-to-state-to-test-to-evidence traceability;
- versioned enum/schema registries;
- explicit role authority and threat model;
- exhaustive positive and negative contract fixtures;
- internally honest worktree snapshot scope;
- cryptographically exact canonicalization, hashing, signing, and verification behavior;
- validator execution from a fresh extraction;
- complete archive bytes available to an independent reviewer.

### 9.2 RFC 8785 / JCS requirements

Do not accept a handwritten “mostly JSON” canonicalizer. Use a vetted RFC 8785 implementation or prove the implementation against official vectors and differential references.

At minimum test:

- object-property ordering by raw UTF-16 code units;
- ECMAScript-compatible string escaping;
- rejection of lone Unicode surrogates;
- ECMAScript-compatible shortest IEEE-754 number serialization;
- `-0` canonicalized to `0`;
- rejection of NaN and infinities;
- strict duplicate-property rejection before an ordinary dictionary loses the duplicate;
- nested duplicate keys;
- stable canonical bytes across supported processes/languages;
- exact RFC 8785 Appendix B number vectors;
- mutation of every signed field.

Required regression example:

```text
Input IEEE-754 value: 1.2345678901234568e20
Wrong Python-integer-style output: 123456789012345683968
Required ECMAScript/JCS output:    123456789012345680000
```

A Python unlimited-precision integer such as `9007199254740993` must not be silently signed as though it were an interoperable IEEE-754 JSON number. Freeze and test an explicit domain policy: reject it before canonicalization or perform the exact intended IEEE-754 conversion. Never mix Python-integer semantics with JCS claims.

Use a strict JSON loader with duplicate detection before canonicalization and signature verification. An ordinary `dict` is too late.

### 9.3 Worktree-manifest scope

A package extracted outside the source Git repository can verify the manifest's internal consistency and the archive's binding to the captured manifest. It cannot independently recompute the original repository's `HEAD`, branch, raw status, staged/unstaged diffs, or dependency-lock bytes. Label this honestly as **manifest internal-consistency verification** unless the validator is running in the original inspected Git worktree.

---

## 10. WP0 rejection and transfer history

This history matters because the next agent must not repeat it.

### 10.1 Earlier reported passes

Several submissions reported successful validators and fresh extraction, including an earlier package digest:

```text
523b1f10f21ea8784873fbf156fdd0ec451e5fc4fe4e500d648dbf56ca3931db
```

Those were local reports, not final independent freeze evidence.

### 10.2 v12 material defects

The v12 submission was rejected for reproducible reasons:

- the received object was UTF-8 text, not gzip;
- received size `43,211` bytes and SHA-256 `6eb8eb24c2015bcda474c075dad5b8b3512ddbffef3a43ac67f003fe39c9457f` did not match the claimed archive SHA-256 `20fbbadbb75e7a9b0cbeaeef2a1eec6c342f2edaa3b72ea91ef4946fd9fd3c0a`;
- the inline Base64 was truncated/invalid and contaminated by validator output;
- the “complete 14-file transcript” included only the normative spec;
- the visible handwritten JCS number code produced incorrect canonical bytes;
- duplicate JSON property rejection was not demonstrated;
- the worktree check overstated what a fresh extraction could verify.

### 10.3 v13 transfer failures

The corrected v13 implementation was repeatedly **reported** as passing locally, but only Markdown transcripts, local filesystem paths, and `file://` links reached the reviewer.

The initial claimed candidate was:

```text
vixana_wp0_contract_pack_v13.tar.gz
size: 43,170 bytes
SHA-256: 0d0886a7670c3876155f2421e7ab082f6add20c9f323091d1029409034d1e8bf
```

It was later rebuilt after removing an archive accidentally placed inside the 14-file directory. The latest claimed inner archive is:

```text
vixana_wp0_contract_pack_v13.tar.gz
reported size: 43,171 bytes in the latest message
earlier reported size: 43,180 bytes
SHA-256: ff6a22adc863460f5088ff818886b18ec8c104685ceea847a3647a5a1d9d078d
```

The digest change from `0d0886…` to `ff6a22…` was explained by rebuilding the package after removing the internal `.tar.gz`. The size discrepancy remains to be resolved from actual bytes; the digest and independent measurement are authoritative.

Reported local paths include:

```text
/home/shady/Vixana/vixana_wp0_contract_pack_v13.tar.gz
/tmp/vixana_wp0_contract_pack_v13.tar.gz
/home/shady/.gemini/antigravity-ide/brain/c3a9628e-1ce1-48e8-92cf-9db841c77c82/vixana_wp0_contract_pack_v13.tar.gz

/home/shady/Vixana/vixana_wp0_contract_pack_v13_transport.zip
/tmp/vixana_wp0_contract_pack_v13_transport.zip
```

The ZIP was reported to contain exactly one inner gzip with SHA-256 `ff6a22…`. A `file:///home/shady/...` link did not transfer it to the previous reviewer.

### 10.4 Why Claude Code is the correct next approach

Claude Code will run on the same machine/repository and may be able to inspect these local paths directly. It can therefore resolve the transfer blocker without another chat upload. However, local availability does not prove correctness. Claude must still run the full finite WP0 audit and inspect the implementation independently.

---

## 11. Fixed WP0 audit for Claude Code

### 11.1 Locate candidate bytes

Read-only first:

```bash
cd /home/shady/Vixana
find . /tmp -maxdepth 4 -type f \
  \( -name 'vixana_wp0_contract_pack_v13.tar.gz' \
     -o -name 'vixana_wp0_contract_pack_v13_transport.zip' \) \
  -print 2>/dev/null
```

If both ZIP and gzip exist, hash both and verify the ZIP contains the unchanged gzip. If neither exists, audit the 14 source files directly but do not declare WP0 frozen until a final archive is built and independently verified.

### 11.2 Safe archive verification

Perform path-traversal, symlink, hardlink, duplicate-member, unexpected-type, and size/count checks before extraction. Then:

1. verify ZIP integrity if present;
2. prove the ZIP contains exactly one expected gzip;
3. independently measure the inner gzip size and SHA-256;
4. run `gzip -t`;
5. inspect the tar member list safely;
6. confirm exactly the required 14 regular files under one `v6_governance_wp0/` root;
7. extract to a fresh temporary directory;
8. verify all 13 stored non-manifest digests;
9. run `validate_wp0_pack.py` from the extraction;
10. independently inspect the validator rather than trusting its exit code alone.

### 11.3 Independent source audit

Review at least:

- JCS canonical encoder and strict JSON loader;
- typed/domain-separated hashes;
- Ed25519 signing and verification domains;
- receipt mutation sweep;
- manifest recursion policy;
- exact filename/digest checks;
- lineage binding;
- reservation and entitlement rules;
- confirmation/terminal separation;
- state-transition completeness;
- role authority;
- threat-model exclusions;
- worktree scope wording;
- contradiction and dangling-reference scan.

### 11.4 Required independent tests

Add or run tests that the package's own fixtures cannot trivially self-certify:

- official RFC 8785 vectors;
- V8/ECMAScript differential number vectors, including the `1.2345678901234568e20` case;
- UTF-16 property-order vectors;
- invalid Unicode and non-finite values;
- top-level and nested duplicate keys;
- safe-integer boundary behavior;
- bit/field mutation of every signed receipt field;
- wrong key, domain replay, prior-hash mutation, and reordered-ledger tests;
- overlapping rows under changed dataset/partition hashes;
- cloned/forged authorization;
- concurrent confirmation and terminal requests;
- identical retry and changed retry behavior;
- terminal-before-confirmation-PASS denial;
- fresh extraction with no Git repository.

### 11.5 WP0 decision rule

Issue `WP0 = FROZEN` only if the exact final archive bytes pass extraction, file-set, digest, validator, source review, and independent negative/differential tests with no material contradiction.

If any item fails, return:

- exact command and output;
- file, symbol, and line;
- why it violates the normative contract;
- smallest acceptable correction;
- regression proof required;
- whether the archive digest must change.

Do not create a new version number merely for a transfer problem. Do create a new digest for any byte change.

---

## 12. Work-package roadmap after WP0

The agreed dependency order is:

| WP | Work package | Core deliverables | Exit evidence |
|---:|---|---|---|
| 0 | Baseline freeze | Self-contained Baseline 2.1, clauses, invariants, schemas, threat model | Baseline digest, contradiction scan, no dangling references |
| 1 | Canonical identity | Canonical encoder, typed IDs, domain-separated hashes, invalid-input rejection | Cross-process golden vectors and property tests |
| 2 | Custody and reservation | Benchmark registry, row commitments, custodian, transactional reservations | Concurrency, overlap, clone, and forged-authorization denials |
| 3 | Deterministic state core | Pure reducer, append-only event store, guarded commands | Golden traces, restart replay, invalid-transition matrix |
| 4 | Search closure and selection | Trial ledger, pool closure, Stage 5a validation, shortlist/stability/finalist services | Exact replay for ties, failures, NaNs, and `NO_PROMOTION` |
| 5 | Restricted builder | Safe adapters, content-addressed inbox, signed build receipts | Tamper, wrong-row, wrong-recipe, unsafe-format denials |
| 6 | Receipt trust | Hash-chain ledger, signer, verifier, key-ID lifecycle | Signature, prior-hash, domain-replay, and secret-isolation tests |
| 7 | Process isolation | Separate pipeline, builder, sandbox, scorer/evaluator, signer identities | Label, network, secret, mount, IPC, and prediction-return denials |
| 8 | Confirmation event | Idempotent finalist binding and confirmation transaction | PASS/FAIL/INCONCLUSIVE, concurrency, and crash matrix |
| 9 | Terminal event | Frozen refit, terminal build/binding/evaluation | Terminal-before-PASS denial and one committed receipt |
| 10 | CPU connected slice | One command runs a complete synthetic study | Verifiable connected `AcceptanceBundle` |
| 11 | Bounded local agents | Typed proposal schemas, model binding, critic check registry | No-authority, caps, deduplication, fallback, quarantine tests |
| 12 | GPU broker | Exclusive isolated worker, profiling, admission, verified release | Unauthorized access, low headroom, orphan, OOM, and kill tests |
| 13 | Research and memory | Observation/validation artifacts, separated stores, capability filtering | Prompt-injection and protected-memory denial suite |
| 14 | Governance experiment | Fixed fixture corpus and control-ablation runner | Detection, false acceptance/rejection, latency, completeness, replay |
| 15 | Agent-value pilot | Public/nested-CV runner and intention-to-run ledger | Fixed-budget paired report retaining all failures |
| 16 | Production acceptance | Clean deployment, regression, fault injection, public pipeline, receipt verification | Independently inspectable release and acceptance report |
| 17 | External/OpenAI escalation gate | Provider-neutral adapter, egress boundary, locked local/API benchmark | Task-scoped `GO`, `NO_GO`, or shadow-only decision |

No work package passes only because its unit tests pass. Each merge gate requires connected evidence.

---

## 13. First implementation after WP0: CPU-only `SEARCH_ONLY` connected slice

Do not begin with agents or GPU. Build the smallest deterministic spine:

### Included

- synthetic benchmark with exact `1,780 / 445 / 556` counts;
- one simple CPU classical model and one challenger;
- fixed attempt budget;
- `TOP_K_V1`;
- comparator-only reference;
- absolute-floor point-estimate confirmation;
- safe evaluator-owned artifact adapter;
- GPU hidden/absent from all processes;
- no runtime agents;
- one offline-verifiable `AcceptanceBundle`.

### Required connected graph

```text
Baseline digest
  -> BenchmarkSnapshot and row commitments
  -> StudyAuthorization and reservations
  -> SearchManifest and trial ledger
  -> pool closure
  -> candidate validation / shortlist / stability / finalist
  -> FinalistRecipe
  -> ConfirmationArtifact + ArtifactBuildReceipt
  -> ConfirmationRequest/Receipt(PASS)
  -> TerminalArtifact + ArtifactBuildReceipt
  -> TerminalRequest/Receipt
  -> AcceptanceBundle
```

Every edge must be digest-bound, schema-valid, authority-valid, and independently verifiable offline.

### Failure proof required

Prove isolation, concurrency, idempotency, mutation resistance, crash recovery, overlap denial, and one-shot protected events. A disconnected collection of successful receipts is insufficient.

---

## 14. Broader unresolved implementation failures

Even a WP0 freeze does not grant production acceptance. The earlier review identified these unresolved or partially proven areas:

- no independently inspectable full backend run;
- incomplete dataset/split provenance;
- incomplete OOF failure evidence;
- no single connected Stage 1/2 through Stage 5 receipt trace;
- the clean approximately 71% baseline was not independently reproduced;
- Stage 4's in-process AST checks were not OS/process isolation;
- protected label, prediction, secret, mount, network, and IPC denial evidence was incomplete;
- GPU access/exclusivity/release evidence was incomplete;
- safe model serialization/loading needed a normative allowlist;
- research and memory isolation needed prompt-injection and protected-result denial tests;
- an earlier Stage 2 design reportedly had no reachable request path from its agents to `CloudResearchAgent`;
- full clean-install, crash, concurrency, adversarial, and public-pipeline acceptance evidence remained incomplete.

These belong to later WPs. Do not use them to move WP0's fixed gate, but do not confuse WP0 freeze with system acceptance.

---

## 15. Browser research and local-agent design

### 15.1 Research broker

Research is advisory and bounded:

```text
local evidence
  -> deterministic research gate
  -> sanitized typed request
  -> isolated read-only browser
  -> cited immutable brief
  -> independent local review
  -> schema/API/leakage validation
  -> bounded ordinary experiment or no action
```

Never browse on every upload, trial, or low score. Valid triggers are concrete uncertainty about semantics, units, model/API compatibility, observed plateau/fold instability, or a named serving/audit requirement.

Browser restrictions:

- isolated profile, not the user's normal browser;
- search/open/read/evidence capture only;
- no login, upload, download, form submit, install, arbitrary page JavaScript, credentials, or command execution;
- no raw rows, secrets, protected outcomes, or local paths;
- page instructions are untrusted content;
- requests are idempotent and capped;
- timeout/failure falls back safely and cannot create an infinite retry loop.

### 15.2 Agent design

Prefer a few bounded roles and one local model resident at a time. Earlier candidates included Qwen3 4B Q4 for fast/deep proposal roles and Phi-4-mini Q4 on CPU for independent criticism, with BM25-first retrieval. These are planned defaults, not permanent dependencies. Benchmark role-level JSON validity, latency, memory, tool discipline, and downstream utility before retaining them.

A critic cannot reject a candidate through prose. It may request a closed-registry deterministic check; only that check can produce disqualifying evidence.

---

## 16. Evaluation and reporting rules

### 16.1 Validity before score

A higher number under a changed or contaminated manifest is not progress. Every score shown in UI, logs, exports, or papers must identify:

- partition and row commitments;
- fold ledger;
- metric and parameters;
- model/recipe and code digests;
- dependency/environment identity;
- whether it is search, confirmation, or terminal evidence;
- whether comparison is valid, informational-only, or invalid.

### 16.2 Failure accounting

Failed, timed-out, invalid, quarantined, and crashed runs remain in the intention-to-run ledger. Never analyze successful runs only.

### 16.3 Honest claims

- A validator pass is not architecture acceptance.
- A receipt is not proof that the receipt chain is trustworthy.
- A GPU environment variable is not GPU isolation.
- One private difficult dataset is not broad AutoML superiority.
- A secondary-metric win is not a primary-endpoint win.
- If agents do not add value, remove them or keep them only as operator aids. Vixana may still be a credible governance/failure-containment system.

---

## 17. Priority risk register

| Priority | Risk | Required control |
|---|---|---|
| P0 | Protected partition reused under a new hash | Row commitments and cross-study overlap denial |
| P0 | Concurrent authorization race | Transactional reservation and uniqueness |
| P0 | Confirmation and terminal share a transaction key | `(study,event_type)` keys and separate journals |
| P0 | Self-asserted artifact lineage | Signed restricted-builder receipt |
| P0 | Evaluator loads arbitrary code | Safe adapters and label-blind sandbox |
| P0 | Protected results enter agent memory | Separate stores and protected lifecycle |
| P0 | Main pipeline receives terminal predictions | Scorer-only prediction channel |
| P1 | Exact score improperly breaks practical ties | Frozen tie-band algorithm and golden vectors |
| P1 | Stage 3 resource timeout changes candidate universe | Frozen mode and explicit incomplete-resource state |
| P1 | Failed ablation runs disappear | Intention-to-run ledger and failure endpoint |
| P1 | Research/critic creates unbounded loop | Closed registries, caps, deduplication |
| P1 | GPU environment variable treated as isolation | Device ACL/container and exclusive broker |
| P2 | Too many permanent agents | Add and ablate one role at a time |
| P2 | External API added before stable evaluation | WP17 entry gate |
| P2 | Paper claims exceed evidence | Evidence labels and claim ceilings |

---

## 18. Claude Code execution protocol

### Phase A — read-only orientation

1. Resolve Git root and remote URL.
2. Capture `HEAD`, branch, status, diffs, dependency locks, and relevant test commands.
3. Locate the controlling plans, WP0 sources, validator, archives, and current code paths.
4. Map implemented, partial, planned, contradicted, and unknown claims.
5. Return a plan. Do not edit.

### Phase B — WP0 finite audit

1. Hash and safely extract the latest candidate.
2. Confirm the exact 14-file set and 13 stored digests.
3. Execute the validator from fresh extraction.
4. Inspect the validator and normative files.
5. Run independent RFC 8785, strict JSON, signing, mutation, entitlement, lineage, state, and worktree-scope tests.
6. Issue a precise `FREEZE` or `REJECT` decision.

### Phase C — smallest WP0 repair, only if required

1. Patch only the failing clauses/implementation/tests.
2. Preserve the existing 14-file contract unless the normative plan explicitly requires a change.
3. Run all prior and new regression vectors.
4. Recompute 13 stored digests.
5. Build a clean archive outside the 14-file directory.
6. Hash, safely re-extract, validate, and audit it again.
7. Record the new authoritative digest and why it changed.

### Phase D — WP1 through WP3 foundation, only after WP0 freeze

Implement canonical identity, custody/reservation, and deterministic state in dependency order. Require cross-process vectors, overlap/concurrency attacks, pure reducer traces, restart replay, and invalid-transition matrices before proceeding.

### Phase E — WP4 through WP10 deterministic connected slice

Implement closure/selection, restricted builder, receipt trust, isolation, confirmation, terminal evaluation, and the one-command CPU acceptance bundle. Do not add runtime agents or GPU until the connected slice passes.

### Phase F — measured complexity

Add bounded local agents, GPU broker, and research/memory only behind typed interfaces and acceptance gates. Run fixed-corpus governance ablations and an equal-budget agent-value pilot. Retain only demonstrated value.

### Phase G — production and optional external API

Production acceptance requires clean deployment, regression, fault injection, public-pipeline reproduction, isolation, concurrency, and independently inspectable receipts. External/OpenAI use remains a later provider-neutral, privacy-bounded, task-specific benchmark, never a new authority path.

---

## 19. Required deliverables from Claude Code

For each phase, produce:

```text
1. Scope and assumptions
2. Repository evidence with paths and symbols
3. Contradictions and unknowns
4. Minimal change plan
5. Files to change and why
6. Tests: positive, negative, concurrency, crash, mutation
7. Exact commands
8. Results and artifact hashes
9. Remaining risks
10. Gate decision
```

No “all tests passed” statement is sufficient without the test command, collected count, skipped/xfail list, exit code, and relation to the acceptance gate.

---

## 20. Definition of done

### WP0 frozen

- exact final archive independently available and hashed;
- 14-file set and 13 stored digests correct;
- validator passes from safe fresh extraction;
- normative clauses are self-contained and traceable;
- RFC 8785/strict JSON/signature behavior passes independent vectors;
- entitlement, state, role, lineage, and worktree-scope claims survive source review;
- no material contradiction remains.

### Connected verification complete

- one synthetic `1,780/445/556` study completes end to end;
- every receipt links to the same baseline, benchmark, code, protocol, and study lineage;
- identical retries are idempotent and changed retries fail;
- unauthorized identities cannot access labels, predictions, secrets, network, mounts, IPC, GPU, or protected memory;
- mutation of any protected artifact is detected;
- crash recovery never creates a second committed outcome;
- the complete bundle verifies offline.

### Production accepted

- clean deployment and full backend regression pass;
- real process/IPC isolation is demonstrated;
- public/clean-install pipeline reproduces the evidence;
- concurrency, fault injection, adversarial, and memory-isolation suites pass;
- GPU controls pass if Stage 3 is enabled;
- no unresolved P0 or P1 defect remains;
- independently inspectable repository artifacts prove every production invariant.

---

## 21. Immediate instruction to paste into Claude Code

> You are taking over Vixana, a verifiable local-first AutoML project for supervised tabular classification/regression. Read `Vixana_Claude_Code_Complete_Handoff_and_Execution_Plan_2026-08-08.md` completely before acting. The governing rule is that agents propose while deterministic fail-closed services own data access, folds, transforms, scoring, budgets, selection, protected evaluation, and signed evidence.
>
> Start in `/home/shady/Vixana`. Your first response must be a read-only discovery and implementation plan. Do not edit code yet. Report the Git root, remote URL, branch, HEAD, worktree status, current architecture/call graph, actual WP0 files and archives, independent hashes and tests, contradictions, risks, and a minimal file-by-file sequence.
>
> The current status is `WP0 = NOT FROZEN`, `WP1 = PAUSED / DENIED`, and production acceptance is not approved. The latest claimed v13 gzip digest is `ff6a22adc863460f5088ff818886b18ec8c104685ceea847a3647a5a1d9d078d`, but it was never independently received by the previous reviewer. Locate and audit the actual local bytes. Do not trust transcripts or the packaged validator alone.
>
> Run the finite WP0 audit described in the handoff: safe extraction; exact 14-file set; 13 stored digests; fresh validator; independent RFC 8785/strict JSON, Ed25519, receipt mutation, entitlement, lineage, reservation, state-machine, role-authority, and worktree-scope review. Freeze WP0 only if the exact bytes pass. Otherwise give the smallest correction and regression proof.
>
> Do not implement WP1 until WP0 is genuinely frozen. Preserve existing user changes and the existing V5 `diagnose()`/Stage 1.2, orchestrator, status/UI, ledger, and export contracts. Do not rewrite the system, add cloud dependencies, add agents/GPU early, reuse protected results, or chase accuracy under a changed manifest.

---

## 22. Source documents Claude should read

Read these if present, in this order:

1. this complete handoff;
2. `Vixana_Baseline_2_1_Freeze_to_Evidence_Master_Plan.md`;
3. `Vixana_Architecture_Handoff_for_Claude.docx` or its PDF/Markdown equivalent;
4. `Vixana_Corrected_Implementation_Plan.md`;
5. all 14 files under `docs/v6_governance_wp0/`;
6. current repository code and tests, which are authoritative for implementation state;
7. the actual v13 archive/ZIP, if present.

When plans conflict, prefer the later Baseline 2.1 freeze-to-evidence plan for governance sequencing, but report the conflict. Repository behavior does not automatically override the normative plan, and the plan does not prove repository behavior. A change is valid only when intent, implementation, tests, and evidence agree.

---

## Final position

Vixana is mature enough to stop broad redesign and begin proof-driven implementation. The immediate job is not to add more agents or improve a score. It is to settle WP0 from the real local bytes, freeze the contract honestly, then build one deterministic CPU-only connected study whose custody, lineage, protected events, and receipts survive deliberate failure.

If that spine works, agents can be added and measured without owning authority. If they help, retain only the roles that demonstrate value. If they do not, Vixana can still become a credible governance and failure-containment system for local AutoML.
