# Vixana runner limitations

## Scratch-copy and guarded-digest exclusions are intentionally different

The scratch copy includes `.git`, because the Phase-0 harness needs repository
ancestry inside its disposable working tree. The guarded source digest excludes
`.git`, because Git commands can rewrite mutable bookkeeping such as the index,
`FETCH_HEAD`, and reflogs even when no source content changes. Commit identity is
still independently pinned by the requested-versus-observed `HEAD` guard, while
working-tree source content remains fully digested.

The repository-root `.codex` directory is excluded from both the scratch copy
and guarded source digest. Codex's command sandbox uses that path as a temporary
mount point, so it can appear and disappear while an observer waits for a runner
artifact even though no repository source content changed. Treating this
tool-managed mount point like the existing `.cache`, virtual environment,
dependency, and bytecode exclusions prevents observer activity from invalidating
an otherwise unchanged source tree. No other working-tree source path is
excluded by these rules.

## AF3R-3 checks the canonical execution root

The original AF3R-3 namespace proxy checked only that
`/home/shady/Vixana/test/train.csv` became a redacted owner-home path and
dataset filename. That was weaker than the awareness-board invariant: it did
not exercise the canonical `/srv/vixana` root, so it stayed green while the
real awareness test rejected an unredacted `/srv/vixana/backend/outputs/...`
artifact path. AF3R-3 now uses that canonical-root shape and requires the
sanitized result to begin with `[REDACTED_PATH]/`. It is intentionally an
honest failing signal until the separately governed sanitizer policy covers
the canonical root.

## Network policy isolates the current benchmark

The service permits `AF_UNIX`, `AF_INET`, and `AF_INET6` socket creation but
runs with `PrivateNetwork=yes`. Filesystem Unix sockets and loopback sockets
created inside the unit's network namespace work; host loopback services and
external networks remain unreachable. The existing `v5_latency` benchmark
cannot reach a host Ollama HTTP listener unless it is deliberately placed in
the same network namespace.

## Why jobs execute in disposable scratch copies

The repo-writing test inventory below is the evidence that justified scratch
execution under `ProtectSystem=strict`:

- `tests/backend/test_custody_seam.py::test_partition_scanner_flags_a_deliberate_noncompliant_call` writes `backend/_custody_w3_probe.py`.
- `tests/backend/test_sherlock_integration.py` contains four unmarked tests writing under `backend/outputs/`:
  - `test_supervisor_driven_run_pipeline_writes_new_artifacts`
  - `test_run_pipeline_continues_across_ranked_finalists_until_target_is_met`
  - `test_run_pipeline_reseeds_supervisor_for_multiple_learning_cycles`
  - `test_lean_tabular_run_skips_search_and_writes_debate_artifacts`
- Forty tests across `test_v4_data_intake.py`, `test_v4_hpo_evidence.py`, and `test_v4_stage0_dispatcher.py` instantiate `V4Pipeline`; its `RunMemory()` constructor attempts to create `backend/data/v4_memory.db`.
- Modules importing `backend/main.py` trigger import-time creation of `backend/data/user_workspaces`, `model_registry.db`, `session_projects.db`, and `.vixana_sessions`. Confirmed consumers include:
  - `test_custody_seam.py`
  - `test_gate_resident_controls.py`
  - `test_hybrid_v3_dispatcher.py`
  - `test_log_deduplication.py`
  - `test_sherlock_integration.py`
  - `test_target_metric_normalization.py`
  - `test_v5_hitl_pause_resume.py`
  - `test_v5_metric_provenance.py`
  - two `test_live_run_stage_vocabulary.py` tests
  - `test_backend_status_exposes_hpo_contract`

These tests are not excluded by the normal `not integration` marker gate. They
can fail when run directly in the canonical tree under `ProtectSystem=strict`
for read-only-filesystem reasons unrelated to the code under test.
