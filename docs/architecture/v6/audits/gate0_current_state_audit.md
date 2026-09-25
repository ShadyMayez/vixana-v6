# Gate 0 — current-state truth audit

Status: **VERIFIED (source-truth only)**  
As of: 2026-09-17  
Inspected commit: `bad6037afa9bbc2a3a859e3c3e169b45b30c9e0e`

This gate did not fit a learner, call live Ollama, resume a benchmark, or run a
comparative experiment. It establishes engineering facts only; it provides no
scientific performance evidence.

The normative machine-readable records are:

- `docs/architecture/v6/audits/gate0_current_state_audit.json`
- `docs/architecture/v6/audits/gate0_legacy_reuse_decisions.json`
- `docs/architecture/v6/audits/gate0_defect_traceability.json`

## Production truth

The current API defaults to `v5_pipeline`. `backend.main.run_pipeline` resolves
that mode and invokes `_run_v5_pipeline`, which creates the V4 `OllamaBrain` and
the monolithic V5 `V5Pipeline`. There is no `v6_pipeline` architecture mode or
production V6 package.

The production path is therefore:

```text
POST /run
  -> backend.main.start_run (default v5_pipeline)
  -> backend.runtime.architecture_mode.resolve_architecture_mode
  -> backend.main.run_pipeline
  -> backend.main._run_v5_pipeline
  -> backend.brain.v5.v5_pipeline.V5Pipeline.run
```

V5 contains useful mechanisms, but class existence and isolated tests are often
stronger than actual production integration:

| Capability | Implemented | Production caller | Downstream consumer | Gate 0 conclusion |
|---|---:|---:|---:|---|
| One-SE helper | yes | no | no | Reimplement inside the central V6 shortlist policy. |
| Typed feature vocabulary | yes | no | no | Port concepts with canonical IDs, types, and bounded DAG composition. |
| Bagged OOF | optional | yes | no for averaged predictions | Port only with indexed evidence and a real consumer. |
| OOF probability calibration | yes | yes | no | Same-row fitting is invalid for V6 evidence; reimplement with lineage. |
| Weighted selection with replacement | yes | no | no | Reimplement on complete aligned `PredictionBlock`s. |
| Stacking | yes | yes | yes | Do not port; V6.0 defers stacking. |
| Raw generated Python | opt-in | yes | yes | Do not port; typed `FeatureProgram` only. |
| TabPFN-labelled wrapper | yes | yes | yes | Do not port because it can substitute a different learner backend. |
| Custody primitives | yes | yes | yes | Reuse/port through new V6 authority identities and protocol tests. |
| V6 dispatch | no | no | no | Add explicitly at Gate 5; preserve V5 routing. |

## Important corrections to legacy claims

- The legacy spec's exact reachability count is historical evidence, not a
  current census. Gate 5 will enforce a V6 architecture manifest with owned
  consumers or explicit dormant reasons.
- V5 now contains fail-closed transform-state behavior and discriminating replay
  tests. Those tests were inspected, not executed, so V-013 and V-014 remain
  `FIXED_UNVERIFIED` for this audit. V6 will reimplement the operators and prove
  their locality independently.
- Calibration code now exists, contrary to the original absolute V-029 wording,
  but it fits and transforms the same OOF predictions and its stored result has
  no downstream production consumer. This is not approved cross-fitting.
- Bagged OOF and weighted-ensemble code exist, but the former's averaged
  predictions are not consumed and the latter has no production caller.
- The legacy TabPFN-facing wrapper records an internal `fit_backend_`, including
  `vixana_nn_fallback`. A learner label alone is therefore not evidence that
  TabPFN ran.
- The current V4 Ollama client can return a schema-shaped deterministic fallback
  after structured failure. V6 must represent that as failure/unavailability,
  not as a proposal.

## S3 debt retained for context

S3 findings are not part of the required S1/S2 closure matrix, but their Gate 0
decisions are explicit:

| ID | Decision |
|---|---|
| V-011 | Do not port the unused legacy feature-selection policy; build the typed V6 service. |
| V-012 | Reimplement the manifest; do not preserve stale consumer comments. |
| V-015 | Treat the legacy regression tests as V5 evidence only; do not port `avoid_families`. |
| V-023 | Port custody with fixes and retain the same-user isolation limitation explicitly. |
| V-024 | Translate each applicable withdrawn-pilot defect into V6 contract tests rather than claiming legacy closure. |

Manuscript-rendering findings V-040 through V-046 are outside the implementation
engine and are not V6 runtime defects.

## Gate decision

Gate 0 is verified because the actual entry path, implementation/caller/consumer
distinctions, every S1/S2 disposition, and one of the four required reuse
decisions for each considered legacy component are recorded. Gate 1 may build
the isolated contracts and scripted vertical slice. Real-fit and live-model
verification remain pending separate authorization.

## Closure verification

Canonical tracked audit:
`docs/architecture/v6/audits/gate0_current_state_audit.md`

Recorded on 2026-09-17 before Gate 1 began:

| Command | Result |
|---|---|
| `git check-ignore -v docs/architecture/v6/audits/gate0_current_state_audit.md` | Exit 1 with no output: canonical audit is not ignored. |
| `git status --short` | Gate 0 paths are visible under `docs/architecture/v6/` and `tests/v6/`; only the previously known `AGENTS.md`, `CLAUDE.md`, `VIXANA_V6_SPEC.md`, and implementation-brief changes are also present. |
| `python -m pytest tests/v6/test_gate0_truth_audit.py -q` | `7 passed in 0.06s`. |
| Gate 0 evidence consistency check | 24 reuse decisions, 26 S1/S2 defects, five production-path steps, two explicit fallback findings, and zero missing evidence paths. |
| `git status --short -- backend config frontend` | Exit 0 with no output: no production backend, config, or frontend code changed. |
| `git diff --check` | Exit 0 with no output. |

The audit execution record remains `NOT_RUN_NOT_AUTHORIZED` for learner fitting,
benchmarks, comparative experiments, and live Ollama.
