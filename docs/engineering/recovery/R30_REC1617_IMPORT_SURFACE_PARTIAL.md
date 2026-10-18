# R30 REC-1617 — partial static import-surface recovery

The original R17 `r17_static_audit.py` was read without execution from
`VIXANA_V6_R17_RUNTIME_QUALIFICATION_EVIDENCE_20261017.zip`. Its member
SHA-256 is
`dd4086f88adfa742e5b6a902d7f6a9e6d249577d775a12912f142ce241fb9ab9`.
The catalog labels it `REVIEW_NEEDED`; it is not a current import permit.

`tools/recovery/r30_import_surface.py` adapts only its pure AST import-edge,
dynamic-call and implicit package-initializer observations. It reads current
committed V6 Git blobs and checks every byte against the accepted R29
baseline. Its current inventory reports 205 V6 Python modules and six
syntactic dynamic import calls. All-AST edges include function-local and
unreachable statements, deliberately distinct from the existing potential-
eager graph. No module is imported and no AST fragment is executed.

The historical R17 203-module classification matrix, fixed R17 source/tree,
old third-party and custody assertions, and `STATICALLY_QUALIFIED` label are
not transplanted. The result explicitly says it is not a runtime or Science
permit. REC-1617 remains `UNRESOLVED_WITH_EVIDENCE` for whole-artifact
disposition. The source and tests provide a narrower repository-owned syntax
capability without changing accepted V6 bytes or the frozen R31 Gate 1 package.

Run `python -m tools.recovery.r30_import_surface --ref HEAD` for the JSON
observation. Synthetic and current-source tests are in
`tests/v6/test_r30_import_surface.py`.
