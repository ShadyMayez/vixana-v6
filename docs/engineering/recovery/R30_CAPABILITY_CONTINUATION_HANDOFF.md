# R30 capability continuation — source and bounded component integration

Starting `main`: `0433aa87b1432e6c39506b096d1621385e47b4d2`, tree
`39ff0876510e2cc7f61c7f7e2ce7fd454cf3d8ee`.
Source/test integration HEAD: `88d22ed5267478eab016b78decf93cbc37590f9e`.
The following accounting commit records this handoff; the final evidence receipt
binds its full ending HEAD/tree. R30 and Stage 2 exit remain incomplete.

| Capability | Repository result | Source commit and boundary |
|---|---|---|
| Bounded worker-artifact intake | Complete fixed-name, bounded-read, independently hashed, no-replace copy routine; FD ancestor checks and zero-write refusal | `d667e9f`; disposable file operations with simulated role metadata, no genuine cross-UID custody or scientific acceptance |
| Frozen Stage 2 broker planning | Complete declarative policy and fixed command/unit/gate construction, historical resource profile including prospective first-fold thresholds | `d667e9f`; strings/data only, no signing, launch or current runtime budget |
| Inert commercial entitlement | Complete wire model, immutable feature snapshot, unsigned serialization and negative type-confusion guards | `a520b6c`; no crypto verifier, active/grace decision or authority |
| Controller/D3 qualification evidence | Committed-source dependency paths, method/source hashes, constructor calls, historical default/provenance source assertions | `3d839fd`; static analysis, never controller construction or AST execution |
| Intake-to-prediction validation | Copied synthetic JSON feeds unchanged R29 vector/class-order validation; hash-valid but semantically invalid claims refused | `88d22ed`; actual component implementations, no full controller workflow or authenticated evidence claim |

New source: `tools/release_engineering/artifact_custody.py`,
`stage2_broker_plan.py`, `stage2_resource_profile.py`,
`vixana_commercial/entitlement_contracts.py`, and
`tools/recovery/controller_qualification.py`. Five new `test_r30_*.py` suites
cover artifact custody, broker planning, entitlement contracts, controller source
contracts and artifact semantics. The existing source-export runner now accepts
`--suite capability`; its default earlier deep-recovery suite is preserved.

## Provenance and accounting

Eighteen original records were rehashed and reviewed. Three are newly fully
integrated: REC-2237 adapted, REC-2271 exact, REC-2272 adapted as the earlier
profile retained within the later complete profile. Broker, entitlement and
historical test-file extractions retain partial/unresolved dispositions when
operational or behavioral portions remain missing. No new wholesale
supersession is claimed. REC-2271's unique 80% stop thresholds were preserved,
not silently discarded because another profile had the same filename.

The original register still has **2,605 unique IDs**: 1,413 already in Git,
13 exact integrations, 34 adapted integrations, 8 verified supersessions,
3 security blocks, 1 Science block, 1 historical nonreusable item, and
**1,132 unresolved**. **302 originally accepted-labeled artifacts remain
unresolved**; this count is joined from the original `Science Status` field.
All four existing supplemental discoveries remain unchanged; none was invented
for newly written tooling. The register builder rehashed all 1,191 eligible
original origins using the existing catalog, without repeating a filesystem
inventory.

`R30_CAPABILITY_SOURCE_GIT_MAPPING.csv` records original hashes, destinations,
result hashes, Git blobs/full commits, coverage and partial limitations. The
three group reports and `R30_CONTROLLER_READINESS.md` contain the source/approval
comparisons. Historical 612/resource-closure documents explicitly call their
source a dormant candidate and leave host/native execution blocked. Current
owner authority covers these inert integrations; no production acceptance is
inferred from archive/catalog labels.

## Scientific and D3 progress

The accepted prediction contract is now exercised through copied synthetic
artifacts, including declared class ordering, column realignment, target
encoding, label/probability binding and invalid probability refusal. A fresh
subprocess permits exactly eight inert V6 modules; it blocks controller,
coordinator, worker and trial-authority imports. No learned predictions are
generated and no model is loaded.

REC-2349's mixed-version source refusal and REC-2350's legacy field defaults can
be checked without imports. Runtime budget, ranking, cache, constructor and
legacy replay assertions remain separate. REC-1091/2346 are not executed by
extracting their controller code. REC-2347's earlier 17 numerical tests remain
preserved; coordinator adapter/replay qualification remains open.

D3 REC-0045's full diff against accepted R29 shows why restoring schema 1.0
would regress class-order binding and finite/identity/row/fold/leakage/target
checks. The old population-dispersion behavior also requires explicit legacy
compatibility treatment. Current source remains unchanged. The new source
regressions observe the surviving provenance keys and validation dependencies;
they do not claim actual empirical replay or authentic supervisor receipts.

The separate ten-gate readiness table is in `R30_CONTROLLER_READINESS.md`.
Controller import has an 11-module potential-eager closure including
trial_authority; the coordinator has 32 modules reaching modeling code.
Construction separately calls DecisionLedger, SearchBudget and the simulated
adapter. Exact module/method hashes and dependency paths are in the generated
qualification receipt. Science must approve the import scope, then the bounded
construction/method scope with protected IO/fit/token/worker access denied.
R25's distinct human acknowledgment and fresh owner window remain independent.

## Validation

Final normal and optimized safe gates each pass **297 tests, 1 intentional skip,
279 subtests**. This preserves the prior 250-test baseline and adds 47 tests.
The skip is the existing R29 import-allowlist delegation; its separate runner
was not executed. The new prediction import guard was executed in both modes.
The full gates retain duplicate-ZIP-fixture and old materializer fork/thread
warnings; optimized Python adds pytest's expected assertion warning.

All **47 new tests and 118 subtests** also pass in each mode from **65 committed
files** exported at `88d22ed`, read-only in Bubblewrap with neither `.codex` nor
the original checkout visible. Networking is unshared. `/usr`, system libraries,
installed test dependencies, disposable `/tmp`, `/proc`, `/dev`, read-only source
and a separate writable results directory are supplied. The four protected
controller/D3 files in the export are parsed as text, never imported. The
prediction contract and inert initializer dependencies are separately guarded.
This is scoped component independence, not an application rebuild or runtime
qualification. No new skip or environment failure was converted into a pass.

Reproduce the full gate with `python -m pytest -q tests/v6/test_r30_*.py tests/v6/test_r29_scientific_admission.py tests/v6/test_isolated_materializer.py`
and repeat with `python -O`. Reproduce isolation with an unused output directory:

```sh
python scripts/recovery/verify_r30_deep_export.py --suite capability --output artifacts/r30/capability-export-reproduction --dependencies /home/shady/.local/lib/python3.14/site-packages
```

Supply the installed Python dependency directory appropriate to the host. Linux,
Git and functioning unprivileged Bubblewrap namespaces are required.

## Review, preservation and next steps

Review skill: the recovered interfaces match the authorized inert scope and
reuse accepted R29 serialization/vector semantics. Artifact intake was corrected
at its directory traversal and write-loop boundaries. Entitlement serialization
now detaches mutable input without changing wire identity. Static inventories
remain explicitly non-authorizing. Real cross-UID custody and controller
execution are missing qualifications, not claims established by these tests.

All **859 pre-existing untracked paths remain untracked**; private contents were
not read or rehashed. Protected `backend/automl/v6` is unchanged from the starting
HEAD and R29 baseline. Git remains standalone with `.git` common directory.
Only reviewed files were staged. No push, genuine token/key/ledger activity,
real dataset, fit, worker launch, service activation or privileged install ran.

Continue from the 1,132 unresolved rows, prioritizing acceptance scope and actual
Stage 2 capability needs. Specific remaining work: broker request/control/recovery
signature verification and journal/IPC tests (REC-2238–2241/2493–2494); collector
attribution/completeness (REC-2293); entitlement verifier and authority confusion
fixtures (REC-0488/1007); D3 schema-1.0 replay compatibility (REC-0045); and the
controller/coordinator behavioral cases listed above. Keep current scientific
semantics and the existing R11/R28 security blocks. Dataset custody, Ubuntu
runtime, true end-to-end non-fitting workflow and independent Science exit
remain unestablished.

Evidence ZIP:
`artifacts/r30/VIXANA_R30_CAPABILITY_RECOVERY_PARTIAL_20261018.zip`.
It contains committed changes, the tracked-source test export, final test logs/XML,
source comparisons, qualification inventory, provenance/register, Git receipts,
preservation summary and SHA-256 manifest. Original archives, raw private path
inventories, keys, tokens, datasets and protected ledgers are excluded. Verify
with `python scripts/recovery/package_r30_consolidated.py --verify PATH_TO_ZIP`.

Latest continuation: see `R30_SUBSYSTEM_CONTINUATION_HANDOFF.md` for connected
offline lifecycle, collector, replay and entitlement integration.
