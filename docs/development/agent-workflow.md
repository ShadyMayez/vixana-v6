# Agent workflow

The repository entry files route here for operational detail.

## Roles

Architecture, acceptance criteria, and product direction must be explicit before implementation. The implementation agent edits files, adds or updates tests, runs the relevant test/lint/type-check gates, and reports unexpected changes or blockers without silently redesigning the contract.

## Default loop

1. Restore local session context when one exists.
2. Inventory the affected source and generated surfaces.
3. Agree on a bounded implementation plan.
4. Implement without discarding unrelated worktree changes.
5. Run targeted checks, then broader checks proportional to risk.
6. Review against the plan and repository map.
7. Save only non-sensitive continuation context.

## Safety boundaries

- Never commit, push, delete remote state, or rewrite history without explicit user authorization.
- Never commit credentials, local `.env` files, datasets, model weights, run outputs, dependency directories, or local databases.
- Never edit `obsidian_vault/` as part of routine implementation; it is curated memory, not runtime source.
- If a plan is impossible or materially flawed, stop with the blocking evidence and the smallest alternatives.
- Large diagnostic logs belong in ignored local artifacts, not chat or Git.
