# Scope: B, desktop app experience (work/b-desktop-experience)

- **What:** make the three most visible failure messages say what to do next: Git missing for skill packs, the engine not answering, and unreadable server errors (validation lists, bare 4xx/5xx).
- **Why:** today these show `[Errno 2] No such file or directory: 'git'`, the browser's "Failed to fetch", or "Request failed (422)", which are dead ends for a user (docs/release/RELEASING.md lists the Git gap).
- **Test:** `tests/backend/test_skill_packs_git.py` (4 tests) and `vixana/src/api.errors.test.ts` (5 tests); existing studio tests still pass (79 UI tests, 16 backend tests in the touched area).
- **Risk:** low. Messages only; no data, engine or API shape changes. A server `detail` string is still shown as is.
- **Files:** `backend/assistant/skill_packs.py`, `vixana/src/lib/api.ts`, the two test files.
- **Not in scope:** the binary positive-class fix (changes reported results; needs the owner's yes) and the notebook variable viewer.
