# R31 safe R30 continuation — REC-1620 static roots

REC-1620's original disk source
`/home/shady/.codex/vixana-r18-host-preparation-20261017/r18_import_review.py`
was read and rehashed to its catalog SHA-256
`36af83e8d1f669f4532ba5b8d581bd1a3bcc949cc32319f39c311286e7e1d51a`.
It inspected two archived source files through a fixed R17 import matrix,
claiming six deferred `find_spec` calls, three bridge constructions in class
body and 37 transitive unresolved modules. That matrix is an old snapshot;
the original script's absolute archive paths and historical count are not
current import qualification.

`tools/recovery/r18_static_roots.py` adapts the two direct AST checks to
current **committed** source without importing any V6 module. The accepted R29
bytes of `learner_adapters.py` and `gate6_orchestration.py` are checked against
the baseline commit before analysis. Their SHA-256 values are respectively
`88e94e8f3e91bd9618a7958534a0a9f1215bf917cc7f57d2ebcd284724ea520b`
and `8491f842c5917f8176bd6b0a3b15a1ff1b9d31cde0ccc747e9e8d31862f36596`.
The current AST still shows six function-local `importlib.util.find_spec`
calls and three `TierCLockedRefitBridge` constructions in class scope. The
bridge retains a frozen/slotted dataclass decorator, two literal defaults
and no explicit initializer/post-init method.

These are **syntactic observations**. Function-local discovery can occur when
called; class-scope expressions can execute during import. No current
transitive matrix, third-party dependency closure, host custody, import-time
side-effect proof or execution authorization follows. The tool returns
`classification_change: NONE` and `runtime_import_approved: false`; it does
not change Gate 1's exact 11-module controller proposal or permit either of
these two other V6 modules to import. REC-1620 remains partially unresolved,
with its current static result mapped in the register.

Three tests run the actual analyzer on inert snippets and accepted committed
source in both normal and optimized Python. They distinguish module, class
and deferred-function scopes, detect changed shape, and assert no V6 import
or runtime permit. No historical source was executed or copied wholesale.

Separately, accepted-labeled REC-0006 was read and rehashed to
`f5054c6a2eb22f8b5d0f3f9d023c91bf89e8bb3880554aaf52380345a7193c01`.
Its historical CXR custody script reads a live durable trial ledger and
untracked worktree state, then writes back into its old archive workspace.
That behavior is outside this offline recovery and cannot be treated as an
inert read-only checker. It remains unresolved for a separately designed
repository-owned custody interface; its original `ACCEPTED` label is not an
operational permit.
