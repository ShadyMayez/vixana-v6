# R30 batch A/D: current-tree contract and import-boundary recovery

This batch adapts historical R27/R28 static engineering to the committed R29 tree. Source origins and SHA-256 are recorded under REC-1767, REC-1772, REC-1775, REC-1793, REC-1794, REC-1795 and the original R29 test REC-1806 in `REPOSITORY_INTEGRATION_RECONCILIATION.csv`. Their archive/disk bytes were rehashed by the R30 register builder before adaptation. The old scripts were not executed: they target disposable candidate roots or the pre-R29 accepted commit. The two R28 contract-test variants were diffed; the fresh-extraction variant omits the old worker-capability positive branch but retains the obsolete `AUTO` success assertion.

`tools/recovery/ast_import_boundary.py` keeps the R27/R28 AST treatment of top-level branches, class bodies, function-local import deferral, and import-time calls, but reads regular Python blobs from an explicit Git commit in this repository. It reports source hashes, potential-eager reachability, named authority/modeling hazards and the `DecisionLedger` in-memory guard. It does **not** import VIXANA or declare any root runtime-safe. Function-local and dynamic imports, native effects and actual service custody remain outside this static result. The controller potential-eager closure at this batch baseline has 11 modules and still reaches `trial_authority`; the ledger root has no named authority/modeling hazard but is not authorized for import by that fact.

`tests/v6/test_r30_ast_import_boundary.py` carries the useful R27/R28 assertions into the current tree: class-body imports are eager, function-local imports are deferred, default expressions execute at import, all 205 committed Python modules parse, the controller still has an authority reachability hazard, ledger persistence remains sink-guarded, and the shared metric registry and cancellation contract are present. These are static tests; they never construct the controller or ledger.

The existing `tests/v6/test_r29_scientific_admission.py` now includes R28's additional invalid split inputs. Its existing tests already preserve the valid task/metric/split cases, implementation-only `SCRIPTED_TEST`, `REAL_FIT` rejection, and R29's fail-closed `AUTO` and worker admission. The R28 positive `AUTO` and self-digested worker-capability expectations were deliberately not carried forward because they conflict with committed R29 semantics. Neither an old eight-module launcher nor an old authority implementation was promoted.

Run from the repository root:

```sh
python -m unittest discover -s tests/v6 -p test_r30_ast_import_boundary.py -v
python -O -m unittest discover -s tests/v6 -p test_r30_ast_import_boundary.py -v
python -m unittest tests.v6.test_r29_scientific_admission -v
python -O -m unittest tests.v6.test_r29_scientific_admission -v
python tools/recovery/ast_import_boundary.py --repo . --ref HEAD
```

The CLI output is an observation at the named commit, not an execution authorization. This batch changes tests and developer tooling only; no accepted scientific source file is modified.
