---
name: t033-precommitment
description: "T-033 pre-commitment — stop the suite writing into the repo Obsidian vault; 2 unrooted test constructions, production out of scope"
metadata: 
  node_type: memory
  type: project
  originSessionId: 526b711b-3d17-49af-9d1e-238b12316268
---

# T-033 — pre-commitment (written BEFORE implementation, 2026-08-11)

Promoted by owner ruling after **four** manual reverts (`04fc871`, `86cb16f`, `f9b3487`, `1dd75b0`).
It contaminates Claude's own memory substrate and corrupts the quiet-tree precondition that every
measurement in this project depends on (0i).

## 1. Root cause — verified from bytes at `aedd264`
`ObsidianMemoryBridge.__init__` defaults `vault_root` to the **relative** `Path("obsidian_vault") /
"Vixana"`, so it resolves against the **process CWD** — the repo root during a gate run. Every write
lands in the tracked vault.

`HybridV3Memory.__init__(run_id, run_dir, *, obsidian_root=None)` already accepts a root and passes
it straight to the bridge, so **no production change is required** to fix the tests.

## 2. The class, enumerated by AST — NOT the one file I kept reverting (0m)
Constructions of `ObsidianMemory` / `ObsidianMemoryBridge` / `HybridV3Memory`, classified by whether
a vault root is supplied. **Signatures read from source, not assumed:** `ObsidianMemory(vault_dir)`
and `ObsidianMemoryBridge(vault_root)` can be rooted **positionally**; `HybridV3Memory`'s
`obsidian_root` is **keyword-only**, so position cannot root it.

**14 constructions, 6 unrooted. Exactly 2 are in `tests/` — that is this package's scope:**
- `tests/backend/test_hybrid_v3_agent_connectivity.py:71` — the **confirmed writer**
  (`run_connectivity`, the file reverted four times)
- `tests/backend/test_hybrid_v3_memory.py:22` — unrooted and **latent**; its sibling call at `:24`
  already does it correctly via `write_run_summary_markdown(..., tmp_path / "vault")`, so the
  correct pattern is already in the same file

> ⚠ **My first enumeration was WRONG and I am recording it.** It reported 8 unrooted, flagging
> `test_sherlock_integration.py:1969` and `:4087`. Both are **correctly rooted** — they pass
> `tmp_path / "missing-vault"` **positionally**, and my detector only honoured positional roots for
> one of the three classes. **A detector with a per-class blind spot produced a false accusation**,
> which is 0al pointed at my own instrument. Corrected count: **6**, of which 2 in tests.

## 3. Out of scope — ticketed, not fixed
The **4 unrooted production constructions**: `backend/main.py:139`,
`backend/brain/controller.py:691` and `:2648` (all `ObsidianMemory`, whose default is the **global**
`/home/shady/Obsidian/Claude-Memory`), and `backend/runtime/hybrid_v3_pipeline.py:55`
(`HybridV3Memory` → relative repo vault). **Verified: the global vault has no writes in the last 6
hours**, so production is not currently contaminating it in this environment. Production write
policy is a design question, not a test-hygiene fix → **T-040**.

## 4. Failure signal — re-derived (0an)
- `git status --porcelain obsidian_vault/` must be **clean after a full gate run**. That is the
  whole point and it is directly observable — I have reverted this file four times, so a fifth
  recurrence is unambiguous.
- Gate on `tests/`: **14F / 841P / 2S / 2D**, failing set byte-identical to
  [[gate-baseline-14.txt]] (`5d439c07`). **Counts must not move at all** — this is test-fixture
  hygiene, not behaviour.

Not falsifiable by any ruling here: it follows only from "the tests write to a temp dir instead".

## 5. Attack — `docs/t033_independent_vault_write_attack.py`
**AST-structural, never substring (0-NAME).** Discrimination by **injection into a synthetic tree**
(0ap option 3) — no repo byte mutated.
- **CONTROL** — synthetic file with a *rooted* construction ⇒ detector reports 0 unrooted. Without
  it, a detector that always reports 0 passes T-A vacuously.
- **DISCRIMINATION** — synthetic file with an *unrooted* construction ⇒ detector reports exactly 1.
- **T-A** — zero unrooted vault constructions under `tests/`.
- **T-B** — nothing under `obsidian_vault/` **outside `Claude-Memory/`** is dirty in git. Behavioural,
  and it is the actual harm.
- **T-C** — the three constructor signatures still match what the detector assumes; if a signature
  moves, the detector's per-class rooting rule is stale ⇒ **NOT_EXERCISED**, never a silent pass.
  This is the check my own first enumeration failed.

## 6. Closed test list
`tests/backend/test_hybrid_v3_agent_connectivity.py`, `tests/backend/test_hybrid_v3_memory.py`,
the T-033 attack, plus the four existing attacks and the WP0 validator — none may regress.
**Full gate on `tests/`**, 0d first, then `git status obsidian_vault/`.

## 7. Dispatch
Codex implements. Claude writes only the attack and this note. Contains a dispatch, so **0aq** needs
no separate authorisation.

Related: [[tickets]] T-033 · [[decisions]] 0i/0m/0al/0-NAME/0ap
