# Context + Loop + Intent + Specification Engineering Full Demo Verification Report

## Summary

- Final decision: **Pass with manual-browser note**
- Repo: Vixana
- Demo date: 2026-06-15
- Backend command: `VIXANA_BRAIN_V2_ENABLED=true VIXANA_BRAIN_V2_MODE=executor VIXANA_BRAIN_V2_EXECUTOR_PROFILE=safe VIXANA_BRAIN_V2_SEARCH_ENABLED=false VIXANA_STAGE3_SEARCH_ENABLED=false VIXANA_STAGE3_ENABLED=true backend/.venv312/bin/uvicorn backend.main:app --host 127.0.0.1 --port 8765`
- Frontend command: `npm --prefix vixana run dev -- --host 127.0.0.1 --port 3000`
- Dataset: generated synthetic demo binary-classification CSV, public-safe, 200 rows, no real identifiers
- Brain V2 entrypoint: `POST /run`
- Output directory: `backend/outputs/run_72b46b6679a5`

## Backend Result

- Training run attempted: yes, through the real FastAPI route
- Training completed: yes
- Backend response includes `governance_summary`: yes, in both `/status/{run_id}` and `/results/{run_id}`
- `governance_summary` keys present: all requested keys were present
- Missing `governance_summary` keys: none
- BestModelKeeper status: best score `1.0000`, best model `RidgeClassifier`, target score `0.9000`
- Stage 3 status: `Locked`; Stage 3 gate passed `false`
- Recommended next action: `stop_target_met`

Safe backend response sample shape:

```json
{
  "run_id": "run_72b46b6679a5",
  "stage": "completed",
  "best_model_name": "RidgeClassifier",
  "best_score": 1.0,
  "target_score": 0.9,
  "status_has_governance_summary": true,
  "results_has_governance_summary": true,
  "governance_summary": {
    "activeStage": "stage_2_modeling",
    "activeObjective": "Best validated score meets or exceeds the target.",
    "contextQualityStatus": "pass",
    "contextQualityScores": {
      "relevance": 1.0,
      "sufficiency": 1.0,
      "isolation": 1.0,
      "economy": 1.0,
      "provenance": 1.0
    },
    "contextRotStatus": "clean",
    "contextRotTypes": [],
    "loopDecision": "stop_safety_blocked",
    "loopProgressDecision": "target_met",
    "loopTerminationDecision": "stop_target_met",
    "specificationValidationStatus": "block_action_due_to_specification",
    "stage3Status": "Locked",
    "stage3GatePassed": false,
    "bestModelScore": 1.0,
    "bestModelTargetMet": null,
    "recommendedNextAction": "stop_target_met",
    "stopReason": "target_met",
    "safetyBlockerReason": "",
    "artifacts": [
      "trace.jsonl",
      "data_quality_guard.json",
      "target_guard.json",
      "sherlock_deduction.json",
      "brain_v2_profile.json"
    ],
    "warnings": [
      "Conflicting specifications detected.",
      "Critical specification violations detected.",
      "Some specifications are missing required fields.",
      "Specification drift or incomplete contracts detected."
    ]
  }
}
```

## Frontend Result

- Frontend path: `vixana/src/app`
- Governance panel path: `vixana/src/app/components/workspace/BrainV2GovernancePanel.tsx`
- Normalizer path: `vixana/src/app/lib/brain-governance.ts`
- Panel reads `governance_summary` directly: yes. `RunSummaryPanel` passes `runResults?.governance_summary || runStatus?.governance_summary` before falling back to mixed response data.
- Fields displayed: Brain V2 Governance, Context, Loop, Stage 3 + Keeper, Recommended Action, Artifacts, and Warnings
- Missing fields: none from the safe backend summary sample
- Build/typecheck/lint result: focused Vitest passed; Vite build passed with the existing large-chunk warning
- Manual UI confirmation: frontend served successfully at localhost and source wiring was confirmed; a click-through browser screenshot was not available from this terminal session

## Privacy Result

- Backend summary sanitization: passed helper smoke check
- Frontend sanitization: passed focused Vitest coverage
- Artifact/report privacy scan: passed for the safe demo output folder
- Findings: none in the safe demo output
- Fixes applied: none

The full local API payload contains machine-local artifact locations as expected for local downloads, so the saved verification sample intentionally contains only the display-safe response shape and `governance_summary`.

## Authority Result

- BestModelKeeper-only preserved: yes
- Forbidden authority claims found: none
- Fixes applied: none

## Files Modified

- `docs/context_loop_engineering_full_demo_verification_report.md`

## Issues Found

- Browser click-through was not performed from this terminal. The verification used live backend/frontend servers, API route execution, frontend source wiring, focused frontend tests, and production build.
- Vite still reports the existing large bundle warning.

## Remaining TODOs

- Perform one manual browser pass and screenshot the Brain V2 Governance Panel during or after a run.
- Consider a future config/UI toggle named Brain V2 Governance Mode.

## Final Acceptance Decision

Accepted:

- backend response includes `governance_summary`
- frontend panel reads `governance_summary` first
- governance fields are visible or safely marked missing
- privacy scan passes for demo output
- authority scan passes
- no fake values were used
- BestModelKeeper-only authority is preserved

## Brain V2 Governance Mode Toggle Verification

- Backend mode helper path: `backend/brain/governance_mode.py`
- Backend config/env flag: `VIXANA_BRAIN_V2_GOVERNANCE_MODE`
- Default mode: `true` / `On`
- Request override keys: `governance_mode`, `governanceMode`, `brain_v2_governance_mode`, `enable_governance`
- Backend response fields: `governance_mode`, `governance_mode_label`, and `governance_summary.governanceMode/governanceModeLabel`
- Frontend normalizer updated: `vixana/src/app/lib/brain-governance.ts`
- Frontend panel updated: `vixana/src/app/components/workspace/BrainV2GovernancePanel.tsx`
- Frontend run-settings toggle added: yes, in `vixana/src/app/pages/WorkspacePage.tsx`
- Compile result: passed for `backend/brain/governance_mode.py`, `backend/brain/governance_summary.py`, `backend/brain/controller.py`, and `backend/main.py`
- Smoke test result: passed; resolver defaults on, env false disables, request aliases override, and summaries report `On`/`Off`
- Frontend check result: passed; focused Vitest normalizer coverage and `npm --prefix vixana run build` succeeded with the existing large-chunk warning
- Remaining TODOs: create a final Brain V2 Governance Mode user guide explaining how to enable/disable it, what each signal means, and how to debug missing governance artifacts.
