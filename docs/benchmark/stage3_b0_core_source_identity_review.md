# Stage 3 B0 Core source identity reconciliation

**Status: source drift explained; candidate requalification still required.**

The frozen Core candidate source pin is
`3db6b6911060655b20fb222ed70c4bc672eb7a904b14f81cdcc464041370455d`. Its
declared snapshot commit `88614807c1b4deda62b6d312170715924f0bbc6f` contains
that exact `backend/automl/v6/v6_mainline.py` byte hash. The same file at
historical commit `8ed379c` also hashes to that value.

The current file hashes to
`ae64f990d7df57802ed48eb32df6f5813b28f08c71a3b9b85c6f501bd771d1ef`. The
change is intentional: commits `ae415489` and `903ad2a` changed Mainline's
registered Gate 6 handoff, worker coordination, resource-policy binding,
protected access, and prediction export/custody boundary. This is not
unexplained worktree drift. This milestone also removed an unapproved numeric
resource-policy hardcode, removed the generic fixed-seed fallback, and made a
B0 prediction export end in `PENDING_EXTERNAL_VALIDATION` rather than
benchmark completion. These changes are source-reviewed and regression-tested
without invoking the fit path. The old candidate identity cannot be used to
make runtime or objective claims about current production Mainline.

The old comparator snapshot is preserved as historical evidence. Do not
replace its hash in place. A new Core candidate identity must review the full
Mainline-to-worker source seam, bind the current source hash plus the exact
production dependency closure, and receive Owner/Science scope approval before
it is used for a real fit. The separate current identity is
[`stage3_b0_core_production_candidate.json`](stage3_b0_core_production_candidate.json),
digest `183d010df9166bd5dbe36396c27e6f9b3fc699d731c3e83577f1ec1dfdd597a3`.
It binds a 40-file source closure to the existing 25-package
`core_execution` lock, which includes `rfc8785`. It does not alter the
historical candidate pin or separate 44-package comparator lock, and it does
not claim adapter/objective or host qualification.

The fresh import-only probe against the exact selected 44-package Core
comparator runner stopped before module initialization at
`ModuleNotFoundError: No module named 'rfc8785'`; this package is required by
`backend/automl/v6/canonical.py` but is absent from that narrower manifest.
The existing, separate 25-package Core execution scope includes
`rfc8785==0.1.4`. Its exact locked wheels were verified and installed into an
ignored, isolated CPython 3.11.15 environment without changing either lock.
Under that scope, the current `V6MainlineOrchestrator` imports successfully in
a no-network probe and does not import OpenML. The current observation digest
is `a19aa6d5fbd0302755a5cc55812bfe1db6ecb2747ae7d328e4f3809d088ff1d2`.
This is module-startup evidence only; it does not verify adapter
initialization, objective flow, or protected-host execution. The record is
[`stage3_b0_core_mainline_import_observation.json`](stage3_b0_core_mainline_import_observation.json).
The separate six-probe comparator runner logs remain bound by
[`stage3_b0_runner_import_observations.json`](stage3_b0_runner_import_observations.json).

This evidence distinguishes the production Mainline import from the separate
OpenML loader diagnostic. The Mainline source does not import OpenML; the
NumPy compatibility shim remains limited to loader import/preparation and
must not be injected globally into production startup. No dataset content,
fit, prediction, worker, or scoring was used to produce this review.
