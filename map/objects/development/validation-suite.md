---
type: object
universe: live
status: verified
verified: 2026-09-17
branch: main
---

# Validation suite — backend tests and frontend build/tests

The validation surface combines pytest for Python behavior with Vitest and Vite for the canonical UI.

## Why this shape

Backend ML behavior and frontend interaction contracts have different runtimes, while root scripts provide one discoverable entry point for each gate.

## Shape

- Root test/build commands are declared in `package.json:5-11`.
- Pytest discovers `tests/` and excludes unbounded integration work by default in `pytest.ini:1-15`.
- Canonical UI test and build scripts live in `vixana/package.json`.

## Connected to

- Tests backend APIs, pipeline stages, governance, agents, and UI behavior.
- Uses local dependency installations that are intentionally not tracked.

## If you change this

- Hits: CI/local commands, marker behavior, fixtures, and developer documentation.
- Does not hit: production runtime semantics unless tests expose a pre-existing mismatch.

## Surfaces

Written and run by developers and agents; results are reviewed before source changes are accepted.

## See

- `package.json:5`
- `pytest.ini:1`
- `vixana/package.json`
