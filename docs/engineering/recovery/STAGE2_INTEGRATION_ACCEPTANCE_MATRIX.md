# Vixana V6 Stage 2 integration evidence and acceptance matrix

Date: 2026-10-19

Disposition: `STAGE2_BLOCKED_BY_SPECIFIC_MISSING_INTEGRATION`

This is the consolidated engineering result for the safe Stage 2 integration
pass. It does not amend scientific acceptance, authorize protected execution or
repeat R31. Accepted R29 scientific source was not modified.

## Evidence matrix

| Mandatory requirement | Owning interface | Status and evidence | Evidence level | Classification / remaining authority |
|---|---|---|---|---|
| Accepted scientific source | `backend/automl/v6` accepted R29 source | No accepted source byte changed in this pass. Existing numerical contracts remain the authority. | Existing accepted evidence | **PASS** for unchanged source; semantic changes would require fresh Science acceptance. |
| Controller import, construction and selected non-fitting methods | R31 isolated launcher | Gates 1–3 are already authorized, executed and consumed. They were not repeated. | Actual isolated execution | **PASS** for their exact 11-module scopes only. |
| Broker protocol, peer verification and durable write-before-transition custody | `stage2_protocol`, `stage2_journal`, `stage2_offline_session` | Existing structural checks now accept an injected inert HMAC verifier. Durable disposable storage uses canonical chained events, exclusive lock, fsync of file and directory, independently persisted count/tail/content anchor, replay refusal and one-record crash recovery. | Implemented and synthetically verified | **PARTIAL**: genuine deployed peer identity, production verifier/key custody and protected broker journal remain unqualified. |
| Collector/executor lifecycle, cancellation and terminal evidence | `stage2_offline_session`, `stage2_terminal`, `stage2_evidence`, `stage2_collector_custody` | Protected-journal validation now requires committed `LAUNCH_OBSERVED` before collector arm. Inert process/resource identities and non-success terminal diagnostics are durably bound. A cancellation request preserves the spent reservation but is not treated as terminal proof; a later matching terminal observation closes the slot. No host collection or worker launch occurs. | Implemented and synthetically verified | **BLOCKED** on genuine process/kernel/resource/descendant observations and deployed protected collector operation. |
| Dataset custody and leakage prevention | `DatasetCustodyExpectation`, `verify_dataset_custody` | Source/target bytes, content commitment, row identities, development/protected non-overlap, split digest and complete non-overlapping validation folds are bound and adversarially tested. | Implemented and synthetically verified | **BLOCKED** on approved authentic dataset provenance, intake/split custody and real pipeline leakage evidence. |
| Controller-to-coordinator architecture | `controller_qualification.analyze` | Static committed-source analysis confirms the coordinator potential-eager boundary is 32 modules and reaches `modeling_search` and `modeling_executor`. The inert handoff binds run/candidate/source/content/split identities. | Static plus inert substitute | **BLOCKED** on separately authorized protected coordinator-to-boundary execution; no runtime claim. |
| Evidence replay, legacy identity and full OOF | `historical_replay.recheck_archived_oof` | Schema 1.1 and explicit schema 1.0 diagnostics require pinned complete payloads, distinct execution identities, source/dependency/split manifests, non-overlapping folds, complete development-row coverage, target alignment, class order and current numerical semantics. | Implemented and synthetically verified | **PARTIAL**: authentic source/worker provenance and the explicit legacy admission decision remain missing. Legacy replay never becomes current admission automatically. |
| Supported integrated runtime | R31 runtime plus current integration modules | R31 qualifies only the isolated 11-module controller scope. The new cross-module rehearsal runs without protected imports. | Partial actual plus synthetic | **BLOCKED** on integrated protected runtime qualification. |
| Consolidated Science exit | `R30_CONTROLLER_READINESS.md`, `R30_SUBSYSTEM_CONTINUATION_HANDOFF.md` | The source requirement says consolidated independent Science. R31 owner self-review is explicitly `NOT_INDEPENDENT` and does not amend this requirement. | Governance requirement | **BLOCKED** pending independent review or an explicit owner-approved amendment to the governing acceptance contract. |

## Connected synthetic rehearsal

The rehearsal connects:

`synthetic dataset custody → inert controller handoff → synthetically verified broker frame → durable reservation → collector arm/process observation → terminal and artifact custody → ingest → full-OOF replay`

It proves interface compatibility, durable ordering, crash recovery, replay
rejection, identity propagation, failure propagation and current numerical replay
under inert inputs. It records all of these as false: protected controller
execution, protected coordinator execution, worker launch, physical fitting,
genuine authentication, actual qualification and Science acceptance.

Focused integration result: 88 tests passed in normal Python and 88 tests passed
under optimized `-O` Python. The original 81-test baseline remains included.
The bounded safety selection, adding the R30 committed-source boundary and R31
preauthorization suite, passed 111 tests in each mode.

## Exact completion boundary

Stage 2 cannot yet receive final owner acceptance. The shortest completion path
is:

1. Select and commit the missing deployment identities, broker service/socket
   configuration, external one-run signer interface and deployed byte/mount
   manifest; then qualify the peer verifier and durable broker journal against
   that exact implementation.
2. Obtain genuine process/kernel/resource/descendant and collector recovery
   evidence without broadening the worker workload.
3. Bind an approved dataset's authentic source/target/split custody and leakage
   evidence; this necessarily requires a separately authorized real-data scope.
4. Qualify the 32-module coordinator-to-boundary path under a separately frozen,
   non-fitting protected-execution proposal.
5. Decide legacy admission compatibility and verify authentic full-OOF evidence.
6. Complete consolidated independent Science review, or explicitly amend that
   governing requirement before owner acceptance.

## Unsigned owner decision draft

This is a draft for owner consideration, not a decision:

> I acknowledge that safe Stage 2 integration engineering is implemented and
> synthetically verified, but Stage 2 is not yet accepted. I select one governance
> path: (a) retain the independent-Science exit requirement and commission that
> review after the protected qualifications above, or (b) explicitly amend the
> governing Stage 2 acceptance contract to permit attributable owner-led final
> scientific review, recording the loss of independence. This draft grants no
> dataset, credential, token, worker, fitting, coordinator or production authority.

## Shortest safe Stage 3 sequence after Stage 2 acceptance

1. Freeze contracts and dependency identities from the accepted Stage 2 matrix.
2. Implement static planning and dry-run packaging for the first non-zero fit
   budget without issuing authority.
3. Prepare a separately reviewed authorization boundary for genuine verifier,
   worker and fit operations.
4. Qualify one minimal synthetic-data physical-fit attempt under that new scope.
5. Only after its evidence is accepted, add coordinator search/ranking and then
   separately authorize any real-data scientific work.
