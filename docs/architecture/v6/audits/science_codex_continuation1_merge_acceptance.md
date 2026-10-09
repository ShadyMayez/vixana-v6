# Science acceptance checklist for repository reunification

STEP_ID: `VIXANA_V6_SCIENCE_CODEX_CONTINUATION1`
Review only. The separate integration workflow owns any merge; this checklist does not authorize production execution or learner fitting.

## Preserve exact source and behavior

- [ ] Inventory both Git trees, including untracked Science packages and the three existing modified Modeling files; record branch, HEAD, raw hashes and ownership before moving anything. Never let a merge overwrite one worktree's untracked files with a same-named path from the other.
- [ ] Preserve Science's versioned `science_r5_1_typed_ast_adapter_trust_anchor_remediation1/`, `science_r5_1_runtime_sentinel_remediation1/`, `science_r5_1_execution_bridge_remediation1/`, and `science_r5_1_resource_sandbox_remediation1/` packages under `scripts/successor_preparation/`, with their tests in `tests/v6/`. Keep older adapter/consumer code distinct; do not route execution back through a trust-anchor bypass or unguarded preprocessing path.
- [ ] Preserve `physical_row_canonical_r1.py`, strict ARFF recovery versions, source-custody qualification versions, and the existing Gate 6 physical-row materialization/review sources as distinct generations. Do not replace historical graph or audit evidence with new calculations.
- [ ] Retain the Modeling candidate manifest and recipe registry as separate, hash-checked authorities. The current bridge pins Modeling HEAD `9977e1848273f2bbf3dc949b57845e4b9f647a97`, candidate `p1_f1ec28120beea78d68`, recipe `DEFAULT_SIMPLE_COMPAT_R5_1`, manifest SHA-256 `c4a014e57591f08e1b11b0ff33bc971bb2b7057b7320b3385ef9ddc9e382449f`, internal portfolio digest `8883d9113ef52ef86188f5be3e321ac04d22b2cbe1c7982a68000fc0c57848eb`, and recipe registry SHA-256 `c72de4ae833b7433630e413e2ba0485065b77102028dc30c4510a798978e7a0f`. A path or HEAD change needs a new reviewed binding, never a blind constant update.
- [ ] Preserve runtime guard behavior: reject reserved categorical sentinel collisions, validate train and validation partitions before native preprocessing, recompute exact profile/table identity, and prevent raw table or executable callback access at the no-fit learner boundary. Passing tests that intentionally reproduce the native collision defect do not fix it.
- [ ] Preserve sandbox behavior: cgroup v2 baseline-plus-512-MiB cap, zero swap, task cap, capped private writable mounts, read-only source mounts, isolated network/PID namespaces, CPU-only device surface, timeout and tree cleanup. Its probe-only launcher must not be relabeled as an authenticated learner worker.

## Current source snapshots for merge comparison

These are observed hashes at Science `cffcc103100eca4cc8a951be6e3f5194dcc23491` on 2026-10-09, not new frozen scientific digests:

| Source | SHA-256 |
| --- | --- |
| Science remediated adapter `adapter.py` | `13d2d6a0727ad75fe6416dc7defa2443395f17765b96d920906726459838feae` |
| Science hardened consumer `hardened_consumer.py` | `ebfcc6f56dcfe1d1e9c27e229b99f97f5ac2c47f9741b23273715f1bdd9295c7` |
| Science runtime sentinel `sentinel_guard.py` | `ed46d9a007931371c030874cb312a899c196ad6a5c4db5b0f669207cbbd0e5b4` |
| Science no-fit bridge `bridge.py` | `f10d3a2a2d0222904837f5151d5db7eaff59950c432430be76621ad74707f987` |
| Science sandbox `supervisor.py` | `53a62c4125577031dc6a5b56f8b96f441fc2d9135430e68b82f39c98e6e9692d` |
| Modeling `preprocessing_executor.py` | `17bfc08cf5cf800e2f49f3801e2559bfc31eb6a31cc713847e0aadbe04383b9c` |
| Modeling `modeling_worker_child.py` | `30d9938fc180944539027892922f49094b1e64235a875f83f3fd1a00b5f3a0a0` |

## Paths and import contracts

- [ ] Resolve the hard-coded sibling checkout `/home/shady/Vixana-V6-automl` used by the remediated adapter, sentinel, bridge, and consumer. The sandbox also pins `/home/shady/Vixana-V6-science`, the sibling Modeling path, and `/srv/vixana/backend/.venv312/bin/python3`, then builds `PYTHONPATH` and read-only binds from them. A unified checkout at a new path will fail these checks until deliberately redesigned and requalified.
- [ ] Resolve the concurrent Modeling HEAD change observed at final readback: `0548b6c05ed7624205c170946d30dfc50270ab85` now differs from the Science bridge's pinned `9977e1848273f2bbf3dc949b57845e4b9f647a97`. The bridge's source check was directly observed rejecting it, even though sampled runtime and manifest byte hashes remained equal. Review the complete new commit and requalify the trust binding before any bridge admission; do not bypass the HEAD gate.
- [ ] Preserve the actual imported Modeling modules and their recorded source SHA-256 values in bridge contracts, plus the JSON schema and artifacts under `artifacts/data_llm/modeling_r5_1_targeted_contract_correction/`. Ensure the merged Python package layout resolves the intended module, not a stale duplicate elsewhere on `sys.path`.
- [ ] Compare historical evidence by byte digest before and after merge, especially the original physical-row HR1 verdict, scoped E3/E4 acceptance receipts, source custody receipts, adapter trust-anchor evidence, sentinel reviews, and sandbox evidence. Ignored `backend/outputs/` may be a symlink or external output root; inventory it without moving or regenerating it.

## Acceptance gates after a proposed merge

- [ ] Rerun the targeted Science trust-anchor, synthetic consumer, sentinel, profile/fold-local, no-fit bridge and sandbox tests against the unified import layout. Re-run synthetic physical-row canonicalization fixtures. Record collected, passed, failed, skipped and known defect-reproduction cases separately.
- [ ] Check negative controls: unauthorized candidate and recipe rejection, manifest/profile substitution rejection, categorical collision rejection, no external callbacks, no fit/predict reachability, source-hash mismatch rejection, and failure of any unallowlisted worker entry point.
- [ ] Recheck actual sandbox kernel and filesystem controls in the merged layout. The intermittent OOM-evidence race found during this continuation must be investigated; an `UNVERIFIED` OOM result is not a containment PASS.
- [ ] Confirm no historic evidence or Modeling tracked change was silently overwritten. A successful merge or test suite does not resolve native categorical fidelity, global physical-row HR1, authentic learner worker admission, dataset eligibility, or production authorization.
