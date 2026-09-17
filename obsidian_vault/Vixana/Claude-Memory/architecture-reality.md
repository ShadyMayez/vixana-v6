---
name: architecture-reality
description: "What Vixana's V5/V6 code actually implements, verified against the repo, vs what the docs claim"
metadata: 
  node_type: memory
  type: project
  originSessionId: cf4529d8-43be-470f-a965-57c51b53855c
---

# Architecture as implemented — verified 2026-08-09

Repo `/home/shady/Vixana`, remote `https://github.com/ShadyMayez/Vixana.git`.

**CURRENT as of end of 2026-08-09: branch `main`, HEAD `0c73a6a`, ahead of `origin/main` by 3
(unpushed).** The work moved branches mid-session: the owner committed `6230d3d` on
`fresh_vixana_v6_clean`, checked out `main`, fast-forwarded the merge, and the WP0-amendment /
custody-seam / gate-fix commits landed on `main` on top. All eight session commits are ancestors
of HEAD; nothing was lost. `fresh_vixana_v6_clean` still exists at `6230d3d`.

*(Historical, start of session: branch `fresh_vixana_v6_clean`, HEAD `a6e62c5`, worktree dirty
with 202 entries / 56 modified / +4919−1008. Those tracked changes are now committed in `1400e09`.)*
The remaining ~3.5 GB of untracked files are the user's — never reset/clean/checkout them.

## Claims from the handoff brief, checked (all EXIST in code)
| Claim | Status | Location |
|---|---|---|
| `V5Pipeline` | VERIFIED | `backend/brain/v5/v5_pipeline.py:104` |
| `GodSupervisor.evaluate()` | VERIFIED | `backend/brain/v5/god_supervisor.py:23,38` |
| `FamilyBudgetPolicy` | VERIFIED | `backend/orchestration/family_budget.py:27` |
| `CloudResearchAgent` | VERIFIED | `backend/brain/v5/cloud_research_agent.py:21` |
| Stage 4 AST sandbox | VERIFIED | `ast_validator.py:206,225` + `sandbox_executor.py:84,138` (subprocess, resource-limited) |
| Touchless holdout gate | VERIFIED | `capabilities.py:47,57`; `v5_pipeline.py:1086,1094`; `terminal_eval_contracts.py:65,92` (one-shot ledger) |
| Proponent / Skeptic roles | VERIFIED — **in code, not just docs** | `backend/agents/adversarial_self_chat_skill.py:9,25`; `validation_skeptic_agent.py:6` |

## Contradictions found
1. **Two competing UIs.** `vixana/` (Vite+React, `vixana/src/main.tsx`) is the live dev UI, proxying
   `/api` → port 8765 (`vixana/vite.config.ts:38`). Legacy `frontend/src/main.jsx` still exists.
   Electron (`frontend/electron-main.js:37`) loads `vixana/dist/index.html` over `file://` and defines
   **no `/api` proxy**, while the UI defaults to `/api` (`vixana/src/app/lib/utils.ts:16`).
   → **Packaged Electron build cannot reach the backend.** Dev mode works; packaged mode is broken.
2. **`joblib.load` still present** in `backend/model_registry.py:317,326`, `portable_export.py:271,323,326`,
   `portable_notebook.py:270`. Not in the evaluator path today, but P0 risk "evaluator loads arbitrary
   code" is only one import away. No `pickle.load`/`torch.load` in first-party code.
3. **Stale `vixana-automl` skill is loaded** into Claude Code sessions and describes a retired
   Ruflo 10-agent swarm with `model.joblib` + `fit_with_monitoring(target=0.90)`. It contradicts P1,
   P5, P10 and the no-accuracy-promise rule. **Treat as RETIRED — delete or rewrite it.**
   `backend/ruflo/swarm_config.json` still exists in the tree too.

## Test invocation (do not guess)
- Backend: `backend/.venv312/bin/python -m pytest` (`package.json:8`), rootdir tests (`pytest.ini:2`).
- Frontend: `cd vixana && npm test` → `vitest run`.
- 346 first-party `.py` under `backend/` (excl. `.venv312`), 112 `test_*.py` under `tests/`.

See [[wp0-audit]], [[active-task]].
