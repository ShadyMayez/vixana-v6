# Context + Loop + Intent + Specification Engineering Real Run Verification Report

## Summary

- Final decision: **Fail acceptance due privacy/report-surface issues, but real Brain V2 runtime governance wiring executed successfully.**
- Repo: Vixana
- Run date: 2026-06-15
- Brain V2 entrypoint: `backend.main.run_pipeline(...)`, which delegates directly to `run_brain_v2_executor(...)`
- Dataset: generated synthetic demo binary-classification CSV, public-safe, 200 rows, no names/emails/phones/real identifiers
- Run output directory: `backend/outputs/run_context_loop_real_demo`

## Training Run

- Command/function used: direct Python call to `backend.main.run_pipeline(run_id, csv_path, "target", 0.90, 1, task_type_override="classification")`
- Task type: classification
- Target: `target`
- Metric: accuracy
- Target score: `0.90`
- Completed: yes
- Failure reason, if failed: none

The run used these environment settings: `VIXANA_BRAIN_V2_ENABLED=true`, `VIXANA_BRAIN_V2_MODE=executor`, `VIXANA_BRAIN_V2_EXECUTOR_PROFILE=safe`, `VIXANA_BRAIN_V2_SEARCH_ENABLED=false`, `VIXANA_STAGE3_SEARCH_ENABLED=false`, `VIXANA_STAGE3_ENABLED=true`.

## BestModelKeeper Status

- Keeper artifact found: partial. No dedicated `best_model_keeper_state.json` was produced, but runtime status, metrics, registry, and model comparison show keeper-selected output.
- Best score: `0.9000`
- Best model: `HistGradientBoosting`
- Target met: yes
- Export authority preserved: yes, authority scan passed and generated metrics include `keeper_validation_score: 0.9`.
- Notes: `pipeline_config.json` had `score: 0.9` but several descriptive fields were `null` (`model_name`, `target_col`, `feature_names`, `export_from_keeper`). The registry record correctly stored `HistGradientBoosting`, `target`, and `keeper_validation_score`.

## Governance Artifacts

| Artifact | Status | Notes |
|---|---|---|
| `context_manifest.json` | produced | Produced at `before_stage_2_modeling`, `before_stage_3_decision`, and `before_final_export`. |
| `context_provenance_report.json` | produced | Produced at all three governance checkpoints. |
| `context_budget_report.json` | produced | Produced at all three governance checkpoints. |
| `context_isolation_report.json` | produced | Produced at all three governance checkpoints. |
| `compiled_context.json` | produced | Produced at all three governance checkpoints. |
| `context_quality_report.json` | produced | Produced at all three governance checkpoints. Decision was `block`, which is advisory-only in runtime. |
| `context_rot_report.json` | produced | Produced at all three checkpoints. Final export checkpoint decision was `clean`; earlier checkpoints were `block`. |
| `loop_state.json` | produced | Produced at all three checkpoints. Status was `blocked` by advisory governance policy. |
| `loop_progress_report.json` | produced | Produced at all three checkpoints. Final export checkpoint was `target_met`; earlier checkpoints were `blocked`. |
| `loop_termination_report.json` | produced | Produced at all three checkpoints. Decision was `stop_safety_blocked`, advisory-only. |
| `specification_corpus_report.json` | produced | Produced at `before_final_export`; decision was `block_action_due_to_specification`. |
| `context_loop_capability_catalog.json` | produced | Produced at `before_stage_2_modeling`; catalog discovery worked. |

## Governance Decisions Observed

- Context quality: `block`
- Context rot: final checkpoint `clean`; earlier checkpoints `block`
- Loop state decision: `blocked`
- Loop progress decision: final checkpoint `target_met`; earlier checkpoints `blocked`
- Loop termination decision: `stop_safety_blocked`
- Specification validator decision: `block_action_due_to_specification`
- Recommended next action: governance summary reported `block`, but runtime continued because governance is advisory-only in this patch.
- Stop reason: `brain_v2_executor_completed`
- Safety blocker: no fatal runtime blocker; advisory governance blockers were logged.

## UI / Report Visibility

- Context quality visible: not directly exposed in `/status` or `/results` as a friendly field.
- Context rot visible: not directly exposed in `/status` or `/results` as a friendly field.
- Loop decision visible: not directly exposed as a dedicated governance field.
- Loop termination visible: not directly exposed as a dedicated governance field.
- Specification status visible: not directly exposed as a dedicated governance field.
- BestModelKeeper status visible: partially visible through `best_score`, `accuracy_so_far`, `best_model_name`, `export_from_keeper`, and metrics.
- Stage 3 locked/unlocked visible: yes. Gate report showed `gate_checked=true`, `gate_passed=false`, `locked_reason=target_met`.
- Missing UI/report fields: dedicated governance summary fields and artifact links for `context_loop_governance_*` are not currently surfaced through `/status` or `/results`, even though internal state contains artifact paths.

## Privacy Scan

- Result: **failed**
- Findings: 83 findings from the provided strict regex scan.
- Fixes applied: none, because broad artifact redaction would be a runtime behavior change outside this verification request.

Finding categories:

- Absolute local paths are written into runtime artifacts such as registry/results snapshots and governance summaries.
- The provided phone regex flags ISO timestamps and long decimal scores as phone-like strings.
- The provided API-key regex flags safe field names such as token-budget metadata.
- The raw forbidden key regex flags governance safety booleans like `raw_rows_present: false` and policy text such as `external_search_sends_raw_rows: false`.

True risk:

- Absolute local paths in generated JSON artifacts are a real privacy/reporting issue and should be fixed before acceptance.

Likely false positives:

- Phone-like findings were caused by timestamps and decimal score strings.
- API-key-like findings were caused by safe budget/key-name text, not credentials.
- Raw-key findings were caused by safety policy/report fields saying raw data was absent, not by raw data itself.

## Authority Scan

- Result: passed
- Findings: none
- Fixes applied: none

## Stage 3 Gate Verification

- Stage 3 attempted: no
- Gate required: yes
- Gate artifact found: yes, `stage_3_gate_report.json`
- Stage 3 blocked/unlocked correctly: yes. Because the target was met at `0.9000`, Stage 3 remained locked with `locked_reason=target_met`.

## Terminal/Dependency Approval Verification

- Terminal action requested: no runtime terminal/dependency action was requested by Brain V2.
- Approval required: not applicable.
- Approval bypass detected: no.

## Files Modified

- Added this report: `docs/context_loop_engineering_real_run_verification_report.md`

## Issues Found

| Issue | Evidence | Impact |
|---|---|---|
| Privacy scan fails on absolute paths | Generated JSON artifacts include local machine paths. | Reports/artifacts are not yet safe for sharing outside the local project. |
| Privacy scan has noisy false positives | Timestamps and decimal scores match the phone regex; budget/key names match API-key regex. | The current scan is useful but too blunt to distinguish real PII from metadata. |
| Governance fields are not UI/status friendly | `/status` and `/results` expose many Brain V2 fields but no direct `context_quality_status`, `context_rot_status`, or `specification_validation_status`. | Frontend cannot cleanly render the new governance panel yet. |
| Governance summary stores absolute artifact paths | `context_loop_governance_summary.json` stores full artifact paths. | This directly contributes to privacy scan failure. |
| Pipeline config has missing keeper descriptors | `pipeline_config.json` has `score: 0.9` but `model_name`, `target_col`, `feature_names`, and `export_from_keeper` are `null`. | Export/registry authority is preserved, but report consistency needs cleanup. |

## Fixes Applied

- None. This was a runtime verification task; the discovered issues should be patched in the next engineering pass.

## Remaining TODOs

- Redact or relativize artifact paths in generated JSON/MD reports.
- Update governance summaries so artifact paths are relative to the run directory.
- Avoid writing safety-policy keys that trigger the raw-data regex, or update the privacy scanner to distinguish “raw data absent” from raw data exposure.
- Add `/status` and `/results` fields for context quality, context rot, loop state/progress/termination, specification validation, and governance artifact paths.
- Ensure `pipeline_config.json` carries keeper model metadata consistently.
- Add a frontend Brain V2 Governance Panel once the backend status fields exist.

## Final Acceptance Decision

Accepted only if:

- one real Brain V2 training run was attempted: yes
- training completed or failure was honestly documented: yes
- BestModelKeeper status was present or missing status was documented: yes
- governance artifacts were produced or missing wiring was documented: yes
- privacy scan passed: **no**
- authority scan passed: yes
- Stage 3 gate policy was preserved: yes
- terminal/dependency approval policy was preserved: yes
- no raw/private data was exposed: **not accepted yet due absolute local paths; no raw rows/targets/predictions were observed**
- no model was promoted/exported outside BestModelKeeper: yes

Final decision: **Fail acceptance until artifact redaction and status/UI governance fields are patched.**

## Frontend Governance Panel Verification

- Panel component path: `vixana/src/app/components/workspace/BrainV2GovernancePanel.tsx`
- Normalizer path: `vixana/src/app/lib/brain-governance.ts`
- Page/component wired: `vixana/src/app/components/workspace/RunSummaryPanel.tsx`
- Data source used: merged `runStatus` and `runResults` objects already available in the workspace summary panel
- Fields visible: context quality, context rot, loop decision, loop progress decision, loop termination decision, specification validation status, Stage 3 gate status, BestModelKeeper score, target-met status, recommended action, stop reason, safety blocker, safe artifact labels, and warnings
- Missing backend fields: backend does not yet expose a direct normalized governance summary such as `context_quality_status`, `context_rot_status`, `loop_decision`, `specification_validation_status`, or `context_loop_governance_artifacts` in `/status` and `/results`
- Privacy sanitization implemented: yes. The helper redacts emails, phone-like strings, API-key-like strings, absolute local paths, private dataset filenames, and long text/logs
- Artifact path sanitization implemented: yes. The panel displays basename-only artifact labels, not full paths
- Tests added: `vixana/src/app/lib/brain-governance.test.ts`
- Typecheck/lint/build result: focused Vitest passed (`4 passed`); `npm --prefix vixana run build` passed with the existing large-chunk warning
- Remaining UI TODOs: add a backend governance summary field to the Brain V2 API response so the frontend receives normalized governance data directly instead of inferring from mixed status/results fields

## Backend Governance Summary API Verification

- Helper path: `backend/brain/governance_summary.py`
- Backend response file modified: `backend/main.py`
- API/response field added: `governance_summary` on `/status/{run_id}` and `/results/{run_id}`
- Artifact directory source: active run output directory, `backend/outputs/<run_id>`, with recursive lookup for governance artifacts
- Safe fields returned: active stage/objective, context quality status/scores, context rot status/types, loop decision, loop progress decision, loop termination decision, specification validation status, Stage 3 gate status, BestModelKeeper score/target-met status, recommended action, stop reason, safety blocker, safe artifact labels, and warnings
- Privacy sanitization result: helper redacts emails, phone-like strings, API-key-like strings, tokens, passwords, absolute paths, private dataset filenames, raw stdout/stderr text, and long logs. API smoke confirmed `governance_summary` did not contain `/home/` or `train.csv`
- Frontend panel updated to prefer governance_summary: yes, `RunSummaryPanel` passes `runResults.governance_summary || runStatus.governance_summary` before falling back to mixed status/results normalization
- Tests added: `tests/backend/test_governance_summary.py`
- Compile result: passed for `backend/brain/governance_summary.py` and `backend/main.py`
- Smoke test result: passed for helper smoke and direct `/status` + `/results` response smoke
- Frontend verification: focused governance normalizer Vitest passed; `npm --prefix vixana run build` passed with the existing large-chunk warning
- Remaining TODOs: run one full backend + frontend demo and visually confirm the Brain V2 Governance Panel is reading the backend `governance_summary` directly during a real run
