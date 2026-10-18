# R31 Gate 1 — owner-led real import result

The owner governance amendment is recorded in
`R31_GATE1_OWNER_GOVERNANCE_DECISION.md` (decision ID
`R31-GATE1-OWNER-SCIENCE-20261018-1`, SHA-256
`cbb16961c253e0489be83a5c5a4ff43a3fd5f271b4a299f5d47b59cf7aee3548`).
It is `OWNER_SCIENTIFIC_SELF_REVIEW`, **not independent review**. The direct
owner instruction SHA-256 is
`b70aace60c0b93bef56c2da0bb4a8c0f83327646b5a20ba25cb0e8aa4bdad35b`.
The prior independently reviewed proposal
`1812670127b8f4ca09cde74e54fa9694792f29f2549107394aebb95e9d6aca32`
is preserved but superseded for live Gate 1 governance.

The new owner-led proposal is
`c47eeb1a143d4c812becacff70a96a6f4f8e8ca43767d8aa4748b3df8bf77d69`.
It pins source commit `04416a45dc49d67012045c712a0c6fec42093df6`,
tree `6584dd7e0afab44d3b79f15c978d934e131d58bd`, the accepted R29
13-file source set, five executing launcher/security files, the 2,495-entry
Ubuntu 24.04.5 runtime manifest
`f050aeea01bbfcafbd928bb735b08c8ccad2a108c2a722a23502f053c2e2c68e`,
Python 3.12.3 interpreter
`e50d468e8b0adfb05733f5b87b3cff34829c4a8c1aea50c865aa8bdfe4bb150f`,
Bubblewrap binary
`6da06f152b0865172d73348c34cb88487c326ce2f21cd980fc25ff10c4dbcdfb`
and RFC 8785 0.1.4 installed files. The old execution-relevant package was
not modified. The new launcher decision path and tests are in commit
`04416a45dc49d67012045c712a0c6fec42093df6`.

All **20 new synthetic attempts passed**, ten fixed modes in normal and
optimized Python, without importing the real controller. The qualification
summary SHA-256 is
`32d328cfc3b40538ea28d4e7aba844379f68286c99019e48ea6c8f8726ead3cb`.
The full safe host gate passed in normal and optimized Python: **424 passed,
1 intentional skip, 798 subtests** per mode. The preflight reverified
package/runtime bytes, committed launcher/source, all synthetic receipts and
the committed owner decision. It observed no open writable FD into the new
package or runtime; the roots are owner-private. Its SHA-256 is
`09772d98b94f2e013dd0ca835d93ba6a156ee6f790241c5d4a5346a9480d1c45`.
The `/proc` scan cannot inspect every system process and is not atomic writer
exclusion. The owner explicitly accepted the trusted/quiescent-host premise.

## Single real attempt

The launcher consumed the create-only reservation **before** invoking
Bubblewrap. Its file SHA-256 is
`51e758c6b49a8e32ef2aca853b3e375b8d9e55e4367d7a5fb70dcc0e52c5a4a4`;
it records `attempt_spent: true` for the new proposal and binds the committed
owner decision SHA-256. The one `gate1-normal` attempt then succeeded with
return code 0, elapsed wall time **0.4555 s**, output **5,540 bytes**,
empty stderr, and no watchdog termination or post-check error. Its receipt
SHA-256 is
`448d4516e3b1665bc25fde066a717354fd37d20424bb53f64b749fcd2866a5d0`.
No retry or optimized real attempt occurred.

The child reported `GUARDS_INSTALLED` and a final `PASS`. Its observed V6
inventory is exactly these 11 allowed modules:

```text
backend.automl.v6
backend.automl.v6.authorization
backend.automl.v6.bounded_improvement_controller
backend.automl.v6.canonical
backend.automl.v6.contracts
backend.automl.v6.decision_trace
backend.automl.v6.lineage
backend.automl.v6.metric_registry
backend.automl.v6.policies
backend.automl.v6.scientific_integrity
backend.automl.v6.trial_authority
```

The Python audit hook recorded 44 file-open events and six directory-list
events. Every recorded file-open path is in the approved source, standard
library or RFC 8785 set; no unexpected access/refusal was reported. All 13
source hashes matched both before and after. The parent package/runtime
post-readback also passed. The fixed limits were CPU 2 s, address space
256 MiB, 32 FDs, wall clock 6 s and combined output 64 KiB. The receipt
observes elapsed time and output size; it does **not** measure peak CPU,
memory or FD use. Python audit is not complete native syscall tracing.

This establishes a successful, isolated **import-only Gate 1 observation**
under the owner-accepted host assumption. It does not establish controller
correctness, constructor safety, token authentication, fit safety, operational
custody, complete native syscall behavior, or Stage 2 exit. Gate 2 and Gate 3
remain unexecuted and need separate proposals and authorization. The lazy
authority proxy was not delegated, reflected on or serialized.
