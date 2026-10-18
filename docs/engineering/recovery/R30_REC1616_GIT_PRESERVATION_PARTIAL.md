# R30 REC-1616 — partial Git preservation observer

The original `r17_preservation.py` was read without execution from
`VIXANA_V6_R17_RUNTIME_QUALIFICATION_EVIDENCE_20261017.zip`; its member
SHA-256 is
`dc805f775936d18206cc8a4289185c7ab2fd922794320ee206d2692dfd08f97a`.
The original catalog calls it `REVIEW_NEEDED`, not operationally approved.

`tools/recovery/r30_git_preservation.py` is a bounded adaptation of its
read-only Git observation. It reports the standalone common Git directory,
HEAD, tree, branch, reference inventory hash, tracked-status hash and index
hash. It disables optional Git locks and filesystem monitor configuration.
Its result explicitly says it is a point-in-time sample with **no writer
exclusion**. A synthetic repository test shows a change to a tracked file
changes the status observation while an unrelated untracked private marker
does not enter the result. A linked worktree is refused.

Historical fixed branch refs are stale and are not copied as current pins.
The original `FETCH_HEAD` metadata observation and ledger/signing-key
metadata probes are omitted. The new tool does not locate or inspect private
key, ledger, dataset or archive paths. Therefore REC-1616 remains
`UNRESOLVED_WITH_EVIDENCE` for whole-artifact disposition and host custody.
This partial adaptation gives reviewers a repository-owned, repeatable Git
identity observation; it cannot prove no concurrent writer, private-content
preservation, or release readiness. No protected V6 module is imported.

Run `python -m tools.recovery.r30_git_preservation .` for a local observation.
The tests are `tests/v6/test_r30_git_preservation.py` in normal and optimized
Python. The source origin and current result are recorded in the full R30
register without reducing its unresolved count.
