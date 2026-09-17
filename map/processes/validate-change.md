---
type: process
universe: live
status: verified
verified: 2026-09-17
branch: main
---

# Validate a source change

## Input

A bounded source change with identified affected cards and acceptance criteria.

## Movement

1. Open `effects/CONTEXT.md` and the relevant object cards.
2. Run the smallest targeted tests covering the edited contract.
3. Run `npm run test:backend` for broad backend validation when dependencies are installed.
4. Run `npm run test:frontend` and `npm run build:frontend` for canonical UI changes.
5. Review ignored/tracked boundaries before committing.

## Output

Test/build evidence and an updated system-map card when a source boundary or first-order impact changed.

## Connected to

- Consumes: `objects/development/validation-suite.md` and the affected runtime/interface cards.
- Produces: acceptance evidence; no runtime product is committed.

## If you change this

- Hits: developer workflow, test scripts, CI expectations, and map freshness.
- Does not hit: model behavior merely by changing validation commands.

## See

- `package.json:5`
- `pytest.ini:1`
- `AGENTS.md`
