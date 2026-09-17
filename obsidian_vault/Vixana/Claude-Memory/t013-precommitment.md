---
name: t013-precommitment
description: "T-013 pre-commitment — gate every non-V5 architecture mode behind VIXANA_ALLOW_UNGOVERNED; scope, enforcement point, failure signal, closed test list, all AST-derived"
metadata: 
  node_type: memory
  type: project
  originSessionId: 526b711b-3d17-49af-9d1e-238b12316268
---

# T-013 — pre-commitment (written BEFORE implementation, 2026-08-11)

Owner ruling: **V5 is the only architecture Vixana carries forward.** Legacy linear, Brain V2,
V4 and hybrid V3 are all retired. This package is **non-destructive**: gate them, do not delete
them. Deletion is a later package.

## 1. Scope — DERIVED BY AST, not taken from the ruling (0ai/0m)

The owner named three; the class is larger. Computed from
`backend/runtime/architecture_mode.py` at `348c877`:

| layer | total | V5 (carried forward) | **T-013 scope** |
|---|---|---|---|
| `ArchitectureMode` members | **5** | 1 (`V5_PIPELINE`) | **4** |
| accepted alias strings (`_normalize_mode`) | **17** | 3 (`v5`, `v5_pipeline`, `pipeline_v5`) | **14** |

In-scope members: `HYBRID_V3`, `LEGACY_LINEAR`, `BRAIN_V2_EXECUTOR`, `V4_PIPELINE`.

**Complement checked (0al) — the enumeration's blind spots are empty:** no dynamic/computed
members, no class-body methods, no `_missing_` hook, no functional-API `Enum()` construction,
no aliased values. `is_*` predicates = 5, parity with members = 5. **A fifth mode exists and it
is `HYBRID_V3`; there is no sixth.**

> ⚠ **The alias table is the second blind spot.** An attack that drives only the four canonical
> values exercises **4 of 14** in-scope strings. The **10 unexercised** ones are exactly what an
> operator types: `hybrid`, `v3`, `legacy`, `linear`, `v1`, `brain_v2`, `executor`, `v2`, `v4`,
> `pipeline_v4`. The attack MUST drive all 14, derived from `_normalize_mode` by AST — never
> re-spelled in the test (0ai).

## 2. Enforcement point — ruled, and rule 0 says why

**Inside each of the four entry functions**, not at the dispatch branches.

`backend/main.py:1866-1867` passes `legacy_runner=run_legacy_linear_pipeline` and
`brain_v2_executor_runner=run_brain_v2_executor` **into** `run_hybrid_v3_pipeline`. A flag checked
at the dispatch branches is therefore **satisfiable without the control being exercised** — hybrid
V3 reaches both runners without passing any branch. Entry-function enforcement is the only choke
point every caller shares.

Entry functions (all callers enumerated; there are no others in `backend/`):
- `run_legacy_linear_pipeline` — `backend/main.py:2458`
- `run_brain_v2_executor` — `backend/main.py:1110`
- `_run_v4_pipeline` — `backend/main.py:2181`
- `run_hybrid_v3_pipeline` — `backend/runtime/hybrid_v3_pipeline.py:26`

## 3. The fall-through — the part that matters more than the four gates

`backend/main.py:1858` is an **unconditional** `return run_hybrid_v3_pipeline(...)` with **no
`is_hybrid_v3` guard**. Required: an explicit `is_hybrid_v3(resolution)` branch, and the residual
fall-through becomes a **typed refusal, fail closed** — not a silent ungoverned default.

Why it is load-bearing rather than cosmetic: today all five members have branches, so the
fall-through is *currently* unreachable. That is exactly the condition under which a check goes
unnoticed — the next enum member added without a branch executes ungoverned code silently. The
refusal must be asserted **by capability** (drive an unmapped resolution), not by reading the
source (0af).

## 4. Flag semantics

- Name: `VIXANA_ALLOW_UNGOVERNED`. **Default OFF.** Absent ⇒ off. Empty ⇒ off.
- Off ⇒ every non-V5 entry function raises a **typed** refusal (a named exception class, not
  `RuntimeError`, not a bare `Exception` — 0y).
- The flag gates **selection**, not the terminal state. T-024's `S_END_UNGOVERNED` stays as-is.
- **V5 must be unaffected** whether the flag is on or off — that is the CONTROL case.

## 5. Failure signal — re-derived, and checked against my own rulings (0an)

T-024's pre-commitment predicted a test movement that its own ruling had made impossible. So,
explicitly:

**PREDICTED MOVEMENT.** 11 test call-sites select a non-V5 mode
(`test_architecture_mode.py` ×2 env, `test_hybrid_v3_dispatcher.py` ×2,
`test_sherlock_integration.py` ×5, plus the dispatcher's own fixtures). With the flag defaulting
off these **must** either (a) set `VIXANA_ALLOW_UNGOVERNED` explicitly, or (b) assert the refusal.
**Every one of the 11 must appear in the diff.** A call-site that neither changed nor failed is
proof the gate is not in its path.

**This prediction is NOT falsifiable by any ruling in this document** — it follows only from
"default off", which is the owner's ruling and not mine to soften. If it does not hold, the
implementation is wrong, not the signal.

**Anti-signal.** Codex adding `VIXANA_ALLOW_UNGOVERNED=1` to a global conftest, `os.environ`
setup, or a session fixture would satisfy every test **without the control being exercised**.
That is a REJECT, not a pass. The flag may only be set per-test, at the call-site.

## 6. Discrimination proof — REQUIRED before acceptance (0ab)

The attack must be shown **red on reality, green on the fix**:
1. Commit the attack **before** implementation; record that it FAILS at `348c877`.
2. After implementation it must pass.
3. Then remove the guard from **one** entry function and show the attack fails **naming that
   function**. Restore byte-identical, verify by digest (0am).

A guard that passes without step 3 is not evidence.

## 7. Closed test list — pre-committed, no additions after the fact

Interpreter is **`backend/.venv312/bin/python`** (3.12.13, `rfc8785==0.1.4`). System `python3` is
3.14 and lacks `rfc8785`; collecting with it yields import errors that are **an environment
mistake, not a repo defect** — do not report them as findings.

- `tests/backend/test_architecture_mode.py`
- `tests/backend/test_hybrid_v3_dispatcher.py`
- `tests/backend/test_hybrid_v3_pipeline.py`
- `tests/backend/test_v5_hitl_pause_resume.py`
- `tests/backend/test_sherlock_integration.py`
- `docs/wp3_independent_state_attack.py` (12 checks, 9P/0F/3NI — must not regress)
- `docs/v6_governance_wp0/validate_wp0_pack.py` (EXIT=0, runtime conformance `[OK]`)

Acceptance gate: full suite vs [[gate-baseline-14.txt]], **rule 0d applied first** — both sides
proved non-empty at 14 before the diff is read. Expected ~20 min on a quiet tree; orphan
pre-flight before **every** measurement.

## 8. Out of scope — ticketed, not chased (0ak)

- Whether hybrid V3 was ever an intended primary path → the retirement package. The gate defaults
  off either way.
- `_build_resolution` reports `architecture_version="hybrid_v3"` for three distinct modes
  (`HYBRID_V3`, `LEGACY_LINEAR`, `BRAIN_V2_EXECUTOR`). Observed, not touched here.
- `_mode_value` compares raw strings without normalising, so `is_v5_pipeline("v5")` is **False**.
  Not reachable from the dispatcher, which passes the resolution object. Observed, not touched.

## 9. Facts verified from bytes at `348c877`
- `VIXANA_ALLOW_UNGOVERNED` appears **nowhere** in the repo — clean start, no prior half-gate.
- No config file sets `architecture.default_mode`, so `resolve_architecture_mode` falls back to
  **V5**. The ungoverned modes are reachable only by explicit request, env, or the fall-through.
- `grep -c confirmation`: `v5_pipeline.py` 58 · `v4_pipeline.py` 0 · `controller.py` 0 ·
  `hybrid_v3_pipeline.py` 0.

Related: [[active-task]] · [[decisions]] · [[tickets]] · [[t024-precommitment]]
