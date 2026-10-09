# Foundation 5.10B — execution in progress

The user approved the pilot and requested a larger independently verified corpus, explicitly prohibiting LLM training. The clean final run is active. No production readiness is claimed here. Earlier bullets below record development history; the latest section gives the current state.

- Exhausted the bounded OpenML catalogue's 1,546 metadata discovery candidates. Cache: `artifacts/llm_finetune/foundation_5_10b_development/`.
- Source preflights reject synthetic/survival/time-series tasks, unresolved targets/licenses/origins, incompatible features, aliases/content copies and identified target proxies. Initial expanded preflight retained 46 families (40 training); an additional explicitly linked primary UCI rights check is running before final admission. These are preliminary counts.
- New code: acquisition, upstream rights, checkpointed evaluation, empirical target rendering, independent verification/refits, review packaging and a clean pipeline runner under `backend/automl/v6/corpus_*5_10b.py`.
- Source novelty checks include known aliases, upstream locators, order-invariant rows/columns, affine-normalized near copies; training also removes identical measured predictions for the same family/learner/configuration across recipes.
- Configuration plan: 64 substantive configs per compatible training learner/recipe cell; eight fixed configs per non-training cell. Seed-only replicas excluded. Training targets screened into the upper half of development OOF within each cell; prior incumbent comes only from earlier completed development trials.
- Real development smoke evaluations running in `artifacts/llm_finetune/foundation_5_10b_smoke/` (8 training families, one validation, one held-out). They must finish rendering/verification before the clean final run.
- Regression gate: 604 passed, 12 existing warnings, 306.60 seconds (`/tmp/vixana-510b-regression.log`). Later source-rights validation changes require a final targeted rerun. A malformed list-valued source description caused a reproduced development error; red/green tests and resolution fix are retained in `/tmp/vixana-510b-rights-*.log`.
- Final output directory reserved: `artifacts/llm_finetune/foundation_5_10b/`. It currently contains only log-server scaffolding. Review server: http://127.0.0.1:8766/ . Pilot server: port8765.
- Next: complete upstream rights evidence and acquisition eligibility, complete smoke render/independent verification, then run `corpus_pipeline_5_10b --root artifacts/llm_finetune/foundation_5_10b --cache artifacts/llm_finetune/foundation_5_10b_development` using `.venv-finetune/bin/python` and single-thread BLAS environment. This will build from empty evaluation/render directories, check immutable sources/baselines and zero unhandled tracebacks, and create the requested production-named review artifacts and 1,000-example full inspection sample.

No LLM training, adapter merge, GGUF creation or Ollama replacement is authorized in this milestone.

## Clean final run launched

Final preflight:611tests passed,12existing warnings,331.98seconds. Final development verifier passed2174records/4256OOF, including source-feature coverage and functional novelty. Clean runner now active in `artifacts/llm_finetune/foundation_5_10b/`; authoritative progress is `logs/pipeline.log` and `logs/status.json`. Source modules are frozen for this run: do not edit backend V6 Python files while it executes. No LLM training.

## Frozen acquisition and final-run limitations

The clean acquisition admitted 81 families: 70 training, 2 validation and 9 held-out. The immutable evaluation design contains 39,872 three-fold OOF candidates (119,616 planned initial model fits), before failures/quarantine and additional independent refits. Actual completed/certified counts must come from the final verification receipts, not this plan.

Training source task distribution: 29 binary, 20 multiclass, 21 regression families. Validation has one multiclass and one regression family, **no binary family**. Held-out has three binary, one multiclass and five regression families. Preserve these inherited/frozen splits; do not rebalance using completed results. The validation and multiclass held-out family counts are important generalization limitations.

This acquisition misses the requested 100 training-family target by 30 and the preferred 120 total-family target by 39. Quarantine and bounded discovery are documented; this does not prove additional admissible public sources do not exist. Do not pad the corpus or describe readiness for human review as training approval.

Review package completion remains pending evaluation, rendering, independent reconstruction, stratified raw-data refits and the final immutable-source/baseline/traceback gates.

## Recovery after accidental chat closure

The user requested continuation after accidentally closing the chat. Original pipeline PID 2877462 and all evaluation workers were absent. Durable state: 43 finished dataset events (42 receipts, one pre-existing timeout quarantine), 22,000 worker-reported OOF completions including partial batches, no traceback logs, and no changes to the 136 frozen V6 Python sources. These are not final certified counts.

Recovery uses `scripts/resume_foundation_5_10b.py`, leaving the original frozen V6 modules unchanged. It verifies baseline/source hashes, snapshots saved checkpoint hashes, preserves completed receipts and timeout quarantines, checks batch source/descriptor/candidate membership before reuse, and executes only missing batches for unfinished datasets. Logs are appended and a separate resume-history receipt explicitly records the interruption. Final certificates must disclose `uninterrupted_run: false`; no uninterrupted execution claim is allowed. The original run did begin from clean acquisition/evaluation/render directories.

The continuation is detached from the chat process and retains the original three-worker bound. It then runs rendering, independent verification, stratified refits and review packaging. Recovery regression gate: 41 targeted tests passed in 2.42 seconds; Python compilation and whitespace checks passed. No LLM training.

Recovery launch evidence: the first detached bootstrap resolved the virtualenv Python symlink to system Python and failed importing `rfc8785`, before any recovery function or additional fit ran. The traceback is preserved at `artifacts/llm_finetune/foundation_5_10b/recovery_attempts/bootstrap_system_python.log`, with a hashed explanation in `bootstrap_failure.json`. The corrected launch preserves the virtualenv interpreter path. This bootstrap failure must be disclosed separately from corpus-stage traceback counts; do not claim there were no failures across all attempts.
