# Stage 3 B0 Core source identity reconciliation

**Status: source drift explained; candidate requalification still required.**

The frozen Core candidate source pin is
`3db6b6911060655b20fb222ed70c4bc672eb7a904b14f81cdcc464041370455d`. Its
declared snapshot commit `88614807c1b4deda62b6d312170715924f0bbc6f` contains
that exact `backend/automl/v6/v6_mainline.py` byte hash. The same file at
historical commit `8ed379c` also hashes to that value.

The current file hashes to
`6212c05f4a37895c09eb07fb9ce00b0947e76c605733b47952acc0d50abd54ca`. The
change is intentional: commits `ae415489` and `903ad2a` changed Mainline's
registered Gate 6 handoff, worker coordination, resource-policy binding,
protected access, and prediction export/custody boundary. This is not
unexplained worktree drift. It also means the old candidate identity cannot
be used to make runtime or objective claims about current production Mainline.

The old comparator snapshot is preserved as historical evidence. Do not
replace its hash in place. A new Core candidate identity must review the full
Mainline-to-worker source seam, bind the current source hash plus the exact
production dependency closure, and receive Owner/Science scope approval before
it is used for a real fit.

The fresh import-only probe against the exact selected 44-package Core
comparator runner stopped before module initialization at
`ModuleNotFoundError: No module named 'rfc8785'`; this package is required by
`backend/automl/v6/canonical.py` but is absent from that narrower manifest.
The existing, separate 25-package Core execution scope includes
`rfc8785==0.1.4`. Its exact locked wheels were verified and installed into an
ignored, isolated CPython 3.11.15 environment without changing either lock.
Under that scope, the current `V6MainlineOrchestrator` imports successfully in
a no-network probe and does not import OpenML. This is module-startup evidence
only; it does not verify adapter initialization, objective flow, or current
candidate identity. The record is
[`stage3_b0_core_mainline_import_observation.json`](stage3_b0_core_mainline_import_observation.json).
The separate six-probe comparator runner logs remain bound by
[`stage3_b0_runner_import_observations.json`](stage3_b0_runner_import_observations.json).

This evidence distinguishes the production Mainline import from the separate
OpenML loader diagnostic. The Mainline source does not import OpenML; the
NumPy compatibility shim remains limited to loader import/preparation and
must not be injected globally into production startup. No dataset content,
fit, prediction, worker, or scoring was used to produce this review.
