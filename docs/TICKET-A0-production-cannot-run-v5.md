# TICKET — production cannot start V5; key custody undefined outside tests (open)

**Found:** 2026-08-15, Stage A of the V5 diagnostic. **Read-only derivation; nothing changed.**
**Status:** OPEN. Owner ruled a runnable-production package comes first, ahead of the diagnostic.

## A-0 — `V5Pipeline.run()` cannot execute outside pytest

`run()`'s first statement is `_validate_confirmation_signing_configuration()`
(`v5_pipeline.py:228-230`), which raises unless both signing env vars are set. Landed at
`fcbfaf3` (2026-08-10).

A traced run entered **exactly 3 callables** before terminating:

```
brain/v5/v5_pipeline.py  _validate_confirmation_signing_configuration  L198
brain/v5/v5_pipeline.py  run                                          L228
governance/signer.py     __init__                                     L31
SigningConfigurationError: CONFIRMATION_SIGNING_CONFIGURATION_REQUIRED
```

## A-0b — key custody is undefined outside tests

Every occurrence of either variable, whole repo, all file types:

| category | sites |
|---|---|
| definition | `governance/signer.py:23-24` |
| the guard | `v5_pipeline.py:202,209` |
| **strips** them from children | `sandbox_executor.py:130-131` |
| sets (tests) | `tests/conftest.py` + 5 test modules |
| sets (attack instruments) | 4 × `docs/wp*_independent_*_attack.py` |
| **operator / deployment** | **ZERO** |

`Dockerfile` sets `VIXANA_BACKEND_ROLE`, `VIXANA_SESSION_CONTAINERS_ENABLED`,
`VIXANA_BROWSER_USE_PYTHON` — and neither signing variable. No `.env`, systemd unit, compose
file, Makefile or Procfile is tracked.

**Filter limits, stated:** a dynamically-constructed variable name, a value from an untracked
file, or an operator shell profile outside the repo cannot be excluded by this search.

## Sub-tickets

**T-A0-1 — four V5 drivers are dead on arrival.** `run_live_v5_run{1,2,3}.py` and
`scratch_run_v5.py` call `pipeline.run()` without configuring signing. They also write into the
**main checkout** from a worktree (`/home/shady/Vixana/backend/outputs/…`), which the standing
absolute-path detector does not cover.

*Evidence of non-invocation:* each driver calls `output_dir.mkdir(parents=True, exist_ok=True)`
**before** `pipeline.run()`, so any invocation leaves a directory even on failure. All four
directories are absent.

**T-A0-2 — `backend/main.py` drives V5 without configuring signing** (`main.py:2041`).
**Upgraded from unresolved to DERIVED:** not merely unconfigured but **unconfigurable** from
anything in the repository.

**T-A0-3 — key custody undefined.** See A-0b.

## ⛔ Constraints on the package that closes this (owner, 2026-08-15)

1. **Do not weaken the guard, and do not add a default that satisfies it.** A fallback minting a
   key when none is configured converts a fail-closed boundary into a default — the
   `VIXANA_ALLOW_UNGOVERNED` shape, whose ceiling is already on the record. **Fail-closed stays.**
2. **The acceptance test is a REAL RUN, not a passing test.** The package closes when
   `V5Pipeline.run()` executes past line 230 under an operator configuration with **no pytest
   involved**. Anything less leaves A-0b intact.
3. **Key custody is a design question, ruled before implementation.** Answering it inside a wiring
   order would answer it by accident.

## Not concluded

Not that the guard is wrong — `fcbfaf3` explicitly refused to soften it and that refusal was
right. Not that this costs accuracy: **mechanism, no impact measured.** It explains why no live
run can be observed, not why any score is low.
