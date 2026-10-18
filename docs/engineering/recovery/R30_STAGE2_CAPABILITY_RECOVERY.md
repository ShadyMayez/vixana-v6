# R30 Stage 2 artifact intake and broker planning

This pass integrates two missing non-operational capabilities in
`tools/release_engineering`, without modifying or importing the protected engine.

`artifact_custody.py` ports the complete REC-2237 intake routine: fixed fold
basenames, bounded regular-file reads, independently computed hashes, source
mutation refusal, exclusive private temporary output, fsync and no-replace
publication. It returns `COPIED_UNVERIFIED_SCIENCE`, never scientific acceptance.
The original ancestor lstat-then-open sequence is replaced by checks on each
opened directory FD; a zero-progress write now fails and cleans its temporary
file instead of looping. Thirteen tests exercise actual disposable byte copying,
short writes, source growth, collision preservation, symlinks, hardlinks,
FIFOs, limits and refusal paths. Kernel UID metadata is explicitly simulated
for the two-role success cases: all files belong to the invoking user. A real
untrusted-ancestor rejection also runs. No root invocation, chown, worker,
protected path, cross-UID production custody or scientific artifact is tested.

`stage2_broker_plan.py` recovers the complete declarative policy and fixed
command/gate/unit construction subset of REC-2241. There is no runner, socket,
key reader, verifier or submission API. The old whole-module cryptography import
is absent. Exactly three immutable fold identities and typed run IDs are now
required. Planning is possible with the historical default `enabled=False`;
constructing the returned argv is not an activation decision. Eight tests cover
all folds, fixed paths, resource/control bytes, identity types, substitution and
absence of operational APIs. The pure command assertions in REC-2493/2494 are
retained without their signing fixture. Their other cases remain unresolved.

`stage2_resource_profile.py` is the exact REC-2271 version, including its three
prospective 80% first-fold stop thresholds. REC-2272 is its exact earlier prefix,
so is mapped adapted, not discarded. None of these constants becomes a current
runtime budget. Comparing REC-2238/2239/2240 with REC-2241 shows that the latter
adds `ProtectControlGroups=yes`. Old complete broker modules also contain
signature/control/recovery paths, so their entire artifacts are not falsely
classified as superseded by the extracted configuration capability.

Approval scope: the 612 handoff's SOURCE_OPERATION_AUTHORITY_MATRIX and
NEXT_DECISION explicitly describe static command/source tests and an
OS-unverified, native-execution-blocked candidate. The earlier resource-closure
EXECUTIVE_DECISION likewise requests Science review; its dormant profile is
not an active budget. The current owner authorizes these inert repository
integrations and disposable tests, not the proposed host services. Historical
catalog labels do not upgrade this scope. All selected originals were rehashed;
full origin/result/Git bindings are in R30_CAPABILITY_SOURCE_GIT_MAPPING.csv.

Use `python -m pytest tests/v6/test_r30_artifact_custody.py tests/v6/test_r30_broker_plan.py`
and repeat with `python -O`. Host custody, real service identities, signed
requests, collector completeness and independent Science review remain separate.
REC-2293's terminal collector was read but not ported: it includes host cgroup
reads, service calls and root custody; its data classifier needs separate schema
and attribution review before it can be treated as an admission boundary.

Seven additional `test_r30_artifact_semantics.py` cases compose disposable intake
with the unchanged accepted R29 prediction transport contract. They exercise
real class-column alignment, encoded targets, prediction/label payload binding,
invalid probability refusal and regression artifact semantics on synthetic
arrays. A correctly copied/hash-bound file can still fail vector validation.
A fresh-process guard permits exactly eight inert V6 modules; no controller,
worker, trial authority or fit code loads. Successful vector validation still
does not authenticate the supplied claims or promote COPIED_UNVERIFIED_SCIENCE
to scientific acceptance. This is a bounded component integration test, not the
missing end-to-end controller qualification.
