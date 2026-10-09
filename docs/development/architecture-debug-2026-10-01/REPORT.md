# V6 architecture debugging and measured upgrade — 1 October 2026

This continues the authorized independent audit and the user's request to improve components with before/after verification. It preserves the Foundation 5.9 training process, frozen corpus/checkpoints, prior implementation changes and phase-three research. No model training, live LLM/GPU use, corpus regeneration, deployment, reset, commit or push occurred.

## Plan and scope

Use the existing audit's unresolved boundaries to reproduce concrete failures; repair resource-budget handoff, scientific-stop propagation and preprocessing declaration/execution mismatches; remove repeated preprocessing fits only if scientific results stay identical; run regression and relevant offline integration gates; review the final changes and preserve a continuation record. Production HTTP wiring and end-to-end cancellation remain separate work.

## Reproductions, fixes and affected components

| ID | Before | Change | After verification |
|---|---|---|---|
| ARCH-1 | `ModelingSearchBudget.thread_limit` never reached the executor. A requested cap of 2 used the executor default 4; mapping resource policies were ignored for thread limits. | Search passes its thread ceiling explicitly. Executor resolves object/mapping policies and applies the stricter ceiling, retaining the old direct-call default when neither ceiling is supplied. Nonpositive/noninteger thread limits fail validation. | Three actual small CPU-fit cases verify budget-only, looser policy and tighter policy behavior using fitted-model metadata. Existing isolated-worker propagation tests remain in the full gate. |
| ARCH-2 | Broad catch handlers converted integrity errors during preprocessing, model fitting or prediction into recoverable candidate failures. Sibling preprocessing custody/OOF exceptions were missing from agent recovery classification. | Add dependency-free `scientific_integrity.py`: shared marker and the pre-existing textual classification rules. Existing stage exception names/modules and legacy bases remain available. Execution and agent recovery share this policy; integrity failures propagate before a next probe/candidate can run. | Failure injection verifies exactly one call followed by the original exception, across three modeling stages and both preprocessing/modeling custody handoffs. Neutral-message policy tests verify classification is type-based. |
| ARCH-3 | Accepted preprocessing requests could silently execute different behavior: indicators, robust quantile overrides, one-hot unknown/drop modes, reducer component/solver/algorithm overrides. | Compiler rejects currently unimplemented settings instead of issuing misleading evidence. Supported defaults and the existing one-hot `drop=None/'first'` choices remain valid. | Seven unsupported-option cases fail before execution. These features are explicitly unsupported, not newly implemented. Existing successful transformations remain covered. |
| ARCH-4 | PCA/SVD could be declared in branches where execution ignored them; GLOBAL affinity acted like permission for any branch. | Match explicit branch affinity and declare the currently implemented reducers global-only. Structural/NOOP operators retain their explicit multi-branch affinities. | Two branch-reducer regressions reject ignored declarations; normal global reducer tests still run. |
| ARCH-5 | Each compatible probe refitted the same candidate/fold preprocessing pipeline. | Reuse fitted fold pipelines within one candidate and search call. Key by the complete fold descriptor. Transform fresh train/validation matrices for every probe, preserving input ownership. Record cache hits as operational telemetry only. | Paired cached/uncached searches have identical scientific and OOF digests; a fresh search refits; a tiny cache allowance falls back to refitting. |

Public entry points remain available. New optional keyword arguments are `ModelingExecutor.fit(thread_limit=...)` and `PreprocessingSearchEngine.search(pipeline_cache_max_bytes=...)`; the latter accepts zero to disable reuse. Unsupported preprocessing declarations now fail explicitly, an intentional correction to prior silent acceptance.

## Measured before/after result

The reproducible CPU fixture has 48 rows, two numerical columns, one three-level categorical column, binary labels and three inner folds. The benchmark wraps only `PreprocessingExecutor.fit` to count physical preprocessing fits; it does not alter inference, scoring or selection.

| Measure | Before reuse | After reuse |
|---|---:|---:|
| Preprocessing fits | 57 | 21 |
| Distinct candidate/fold combinations | 21 | 21 |
| OOF artifacts | 19 | 19 |
| Selected survivors | 3 | 3 |
| Single observed elapsed time | 0.910 s | 0.711 s |

**63.16% fewer preprocessing fits**, with byte-identical OOF digests, survivor identities and scientific-result digest `cf45794e878eec1c72025efd82a5dbfb8a1b8c32cad483a66936efa7696a599e`. The single small-fixture timing is illustrative, not a general latency benchmark or an accuracy-improvement claim. Reduced work and unchanged scientific output are the supported conclusions.

Evidence: [before](preprocessing-benchmark-before.json), [after](preprocessing-benchmark-after.json), [benchmark source](preprocessing_benchmark.py). Run the script from the repository root with `PYTHONPATH=.` and an explicit output filename, using CPU-only environment/thread limits. The before artifact was captured before the cache implementation; rerunning today's script produces the after implementation.

Cache capacity defaults to 64 MiB **of conservative estimated charge**, further capped at one quarter of an explicit resource-policy limit. Each entry is charged the candidate planner's full estimated peak footprint. This is an admission/retention estimate, not an OS-enforced byte measurement. No cross-candidate, cross-search, persistent or global cache was introduced. Preprocessing failures are not cached. Fresh materializations prevent a probe from modifying another probe's feature arrays through cache reuse.

## Verification

The first targeted reproduction run had **14 failures and 1 pass**. One PCA case originally hit an unrelated missing-scaler rejection; its fixture was corrected to exercise the intended parameter boundary. The repaired targeted gate passed **15 tests**. Two separate custody handoff regressions then failed before their fix and passed afterward. Cache regression checks passed for reuse/isolation and budget fallback; the pre-upgrade benchmark independently measured duplicated fits.

An intermediate six-suite offline gate passed **183 tests**. After extracting the shared integrity policy, the boundary/modeling-search/preprocessing-regression gate passed **121 tests**. The combined 15-suite offline gate passed **557 tests, 12 sklearn deprecation warnings, in 444.15 seconds**. It started before the last extraction of the shared integrity helper, so a final consumer gate rechecks the modified policy/search/provider/shadow paths against the final source, including two additional neutral-message exception tests. The final six-suite consumer gate passed **300 tests, 8 sklearn deprecation warnings, in 286.99 seconds** against the final source. These are overlapping validation runs, not 857 independent tests. Only CPU/offline synthetic fixtures were used. Live-model, QLoRA, protected-corpus, adapter, held-out and GPU gates are outside this pass.

Static review checks public exception inheritance, zero agent-layer dependency in the shared policy, thread-ceiling precedence, explicit branch support, cache scope/keys, fresh probe matrices, scientific/operational identity separation, and original training-source byte equality. Syntax and tracked whitespace checks are included. No frontend changes require a UI build. The earlier report's unavailable Python linters/type checkers and unrelated historical lexical guard failure remain limitations; this pass is not a repository-wide production signoff.

## Remaining work and limits

- Production V6 HTTP/UI remains unavailable; mainline still needs deliberate integration with complete-OOF modeling and the proposal provider.
- Search-wide cancellation and process-tree memory supervision remain incomplete. This pass corrects thread propagation; it does not claim that RSS monitoring is a hard memory limit or that every memory-budget path is repaired.
- Mainline authority/batch completion semantics still need a separate coordinated implementation.
- Rejected indicators, arbitrary robust quantiles, unknown-category policies and custom reducer settings require implementation plus behavioral tests before they can be advertised as executable.
- Deep mutable-object custody, evidence attestation and historical frozen-corpus lineage retain the limitations in the prior audit. No frozen identities or training assets were rewritten.
- No claim about fine-tuned model quality follows from these software tests. The phase-three research remains a separate acquisition/design handoff.

Review followed the repository architect/review workflow. An additional independent agent review could not complete because the agent service reported a usage limit; the final review here is the primary agent's source/diff review plus executable regression and integration checks.

## Final review outcome

- Plan alignment: bounded debugging and measured performance upgrade completed; existing work and training preserved.
- System integrity: reproduced failures fixed with 21 added regression cases; shared stop classification avoids importing the agent layer from execution failure handlers.
- Validation: 557-test combined integration gate plus final 300-test policy-consumer gate passed; syntax/source hashes/whitespace and trainer byte comparison passed. Ruff, Mypy and Pyright are unavailable.
- Production readiness: not certified; integration/cancellation/resource-authority limitations above remain.

See [verification ledger](verification.json) and [source hashes](source-snapshots.json). Foundation 5.9 PID 472354 remained active at final inspection, approximately 6h39m elapsed.
