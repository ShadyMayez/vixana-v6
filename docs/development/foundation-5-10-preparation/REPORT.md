# Evidence repair and Foundation-5.10 preparation — 2026-10-01

## Outcome

Fixed unsupported claims in the adapter evaluator, corrected both historical report mirrors from archived raw responses, and prepared offline corpus admission/inspection/token-counting helpers and the next-phase protocol. This is preparation, not a completed 1,000-record corpus or a new model-quality experiment.

The implementation plan authorized by the user's request was: preserve baseline artifacts; replace inferred success with measured evidence; make baseline comparison and correction behavior reproducible; prepare family-separated corpus gates; test and review without training, merging or deployment.

## Evidence gaps and fixes

| Issue/root cause | Fix | Verification |
|---|---|---|
| Report's first row named native passthrough despite target-encoder raw output | Correct both report mirrors; retain 14/2 distribution | Historical row regression failed before correction, passes afterward |
| Hardcoded base scores and fallback smoke percentages; mismatched baseline workloads | Missing/mismatched protocols return unavailable/not comparable; hash source artifacts and recompute from archived raw attempts through production validator | Missing artifact, legacy artifact, prompt mismatch, empty protocol, and tampered raw-output tests |
| Unknown task silently defaulted to regression; all survivors globally active | Require explicit task and per-case active-survivor context, bound to prompt digest | Unknown task and wrong-survivor tests; archived 16-response replay with original prompt survivor lists |
| Markdown fences stripped despite claiming strict JSON | Use production parser on original response | Fenced response rejection regression |
| Final acceptance/exhaustion copied from first attempt without corrections | Actual bounded callback loop with real feedback, complete attempt receipts; unmeasured null fields when disabled | Successful correction, budget exhaustion, content/hard stop, propagated generator failure, no-loop semantics |
| Leakage/scientific/mode-collapse claims inferred from placeholders/narrow counters | Content scanning distinguished from custody certification; scientific/OOF/utility and global collapse remain unmeasured | Summary explicitly retains null/unmeasured status; future release requires separate certificates |
| Re-evaluation overwrote frozen adapter artifacts | Explicit fresh output and case contexts required before GPU imports; frozen output roots forbidden | No-argument and forbidden-output tests; 43 frozen files unchanged |
| Proposed corpus could admit invalid targets, invented feedback or family crossover | Preflight invokes real parser/validator, replays feedback, uses frozen family map and scans content | Invalid target, false correction, invented feedback, held-out correction and split-custody tests |
| Duplicate IDs/seeds mistaken for new configurations; actual corrections mistaken for duplicate initial examples | Ignore non-configuration identifiers/seeds for configuration diversity; include invalid attempt and feedback in correction context | Seed/ID duplicate regression and correction-context regression |
| Human inspection could contaminate sealed families | Deterministic stratified selection of at least 500 complete training records only | Insufficient-training failure, reversed-input reproducibility, sealed-family isolation and deep-copy checks |
| Correction metadata could be omitted from training text; truncation could hide targets | Full multi-turn renderer and untruncated census helper | Correction roles/history and over-context accounting tests with a test tokenizer |

## Verification

- First historical row test: 1 failed before report correction.
- Additional review regressions reproduced empty protocol comparison, correction-context deduplication and raw-output/acceptance-flag inconsistencies before their fixes.
- Six-suite offline gate: **173 passed in 41.39s** (evaluation evidence, corpus preflight, agent boundary, prompt, external evidence, proposal provider).
- Final targeted gate after adding raw-attempt revalidation: **27 passed in 1.35s**. Counts overlap; do not add them.
- Saved response replay: **16/16 strict JSON, schema and first-round validator acceptance**. No new generation. See `archived-response-replay.json`; no claim of predictive utility or measured correction recovery on this historical run.
- **43 frozen dataset_v4 / Foundation-5.9 files unchanged**, including adapter and checkpoints; SHA-256 before/after evidence in `frozen-artifact-verification.json`.
- Python compilation and tracked whitespace checks passed. Ruff/Mypy are not installed; no type-check/lint success is claimed. No UI changes/build required.

The tests include scripted callbacks and small existing offline fixtures; no LLM model loading, QLoRA training, GPU inference, corpus acquisition or deployment occurred. Existing unrelated changes remain untouched. No commit or push.

## Review against the plan

Plan alignment: PASS for evidence repair and preparation. Corpus construction was not started and is not claimed complete.

System integrity: production proposal parser/validator retained; no learner substitutions or score fabrication. Historical machine artifacts preserved. Evaluator output schema moves to 2.0 with explicit unmeasured values and new required output/context arguments to prevent silent overwrites.

Readiness: READY FOR REVIEW OF PREPARATION, NOT CORPUS RELEASE. The corpus helper intentionally cannot issue a release certificate. Independent alias/source-rights verification, semantic near-duplicate review, actual feature-view compatibility, Complete-OOF receipt/metric recomputation, exact tokenizer identity/census, leakage custody, quarantine/coverage and inspection evidence remain required on a future constructed corpus. The new live evaluator's GPU path was not exercised here; a later authorized evaluation is required. No amount of passing unit tests guarantees a better model.

## Next work

Use `docs/architecture/V6_MODELING_FOUNDATION_5_10_PREPARATION.md` and `corpus-preparation-policy.json` as the construction handoff. Count convention: 1,000 training records plus separate family-disjoint validation/held-out sets; provisional 800 proposal / 200 correction mix. Quality shortfalls are reported, never padded. A verified 1,000-record specialization corpus is a sensible next experiment, not proof that 1,000 dominates 30,000 equally sound examples.

```text
READY_FOR_1K_CORPUS_HUMAN_REVIEW: NO
MAIN_FINE_TUNING_STARTED: NO
MODEL_MERGED: NO
GGUF_CREATED: NO
OLLAMA_MODEL_REPLACED: NO
STOP_MARKER: READY_FOR_HUMAN_REVIEW
```
