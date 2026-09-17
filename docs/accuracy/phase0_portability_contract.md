# Accuracy program Phase 0 — operational portability contract

## Hypothesis

The accepted V0–V8 code and SEARCH-only V-6 development harness can execute from
an arbitrary checkout root, including `/srv/vixana`, without resolving any active
path through a developer username and without changing the established test gate.

## Scope and discrepancy

The proposed program named 14 active `/home/shady` occurrences. That count matches
the earlier `main` checkout. The accepted V0–V8 baseline at `454c231` contains two
additional active occurrences introduced later (`v6_arms.py` and
`run_v5_production.py`), so Phase 0 removes 16 active occurrences. Historical docs,
test redaction fixtures, generated reports, and `v6_arms_frozen.py` are not rewritten.
The frozen module is evidence for the consumed V-6 event and remains immutable.

## Invariants

- Dataset, output, vault, browser-worker, and container paths resolve through
  `backend/config/operational_paths.json` plus explicit environment overrides.
- Relative paths are anchored to the executing checkout, never the current working
  directory.
- The V-6 SEARCH membership artifacts remain the split authority. No confirmation
  or terminal rows, labels, or scores are opened.
- The consumed V-6 entitlement is neither reset nor invoked.
- `phase0_harness_receipt.json` canonically binds the accepted and current Git
  revisions; harness source bytes; dataset and manifest bytes; feature schemas and
  transform ASTs; SEARCH and fold identities; metric/threshold policy; seeds;
  candidate registration; compute budget; and the exact Python/dependency lock.
- `phase0_run.py` refuses any effective identity other than `vixana-agent`, any
  project root or working directory other than `/srv/vixana`, any interpreter outside
  that deployment, an owner home that is traversable, or a stale/unlocked receipt.
- The identity run performs real SEARCH fit/predict for both V-6 studies and records
  the effective UID, root, manifest/receipt digests, execution evidence, and zero
  protected row reads in its artifact.
- Existing unrelated failures remain failures; Phase 0 may not weaken their tests.

## Active-source path policy

The repository tree, supported production source extensions, and container build
specifications are the source of truth; there is no registered filename list. The
scan explicitly excludes test modules/trees, docs, fixtures, scratch material,
generated/vendor trees, virtual environments, caches, and runtime outputs. A frozen
executable-evidence module is excluded only when it carries the immutable snapshot
marker and has no production importer. A literal owner-home reference used solely by
the fail-closed security guard requires the auditable inline policy marker.

## Acceptance

1. Focused portability and provenance tests pass from a different working directory.
2. A newly added, unregistered active production source containing an owner-home
   path makes the detector fail, and removal restores the tree byte-identically.
3. Every receipt component has a discrimination test. A controlled live harness
   mutation invalidates the stored receipt, and restoration is byte-identical.
4. The real SEARCH harness runs as `vixana-agent` from `/srv/vixana` and reports
   fit/predict evidence with zero protected row reads.
5. The full versioned gate has the same 14 failing test identities as the accepted
   baseline; no new failure is allowed.
6. The package is staged and the focused acceptance command executes from
   `/srv/vixana` as `vixana-agent` without owner-home traversal.
