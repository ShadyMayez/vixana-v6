# R30 — G2 completion-proof structure and local diagnostics

REC-1350's remediation contracts are an exact extension of REC-1349:
`AuthorityCompletionProofV1` is the only addition. The resulting
`vixana_commercial/contracts.py` is byte-identical to REC-1350 (SHA-256
`5ea485158e4a7e837be16c182a0ad06ac52b2336fae5caa5c01ffeaeff41eabc`).
Every earlier contract remains unchanged. REC-1349 now maps as adapted because
the module contains this addition, rather than being falsely reported exact.

The class enforces namespace/schema, identifier/digest syntax, timestamp bounds
and four completion states; it preserves strict parsing, immutability and
canonical unsigned serialization. Its signature is opaque text, including an
empty string. Construction and parsing **do not authenticate a proof**.
No verifier, signer, grant, broker, worker or ledger is instantiated. Four tests
exercise all states/namespaces, every required field, unknown fields, invalid
values and the distinction between structural and signature identity.
The architecture acceptance and later remediation submission are not runtime
approval; the current owner authorization specifically permits inert structures.

REC-0344's local-product doctor is adapted into
`vixana_commercial/doctor.py`: effective UID, platform, memory, controller-file,
socket-entry and mount-option observations, plus a printable combined report.
The archive source was rehashed against
`42fff8e1964ce5907f2c09641191501460b50206ec93bbfd03965883ef1dfc78`.
This port corrects demonstrated reporting defects: socket existence does not
prove activity; missing controllers do not prove cgroup v1; `/data` does not
match `/database`; `usrquota`, `grpquota` and `noquota` do not establish project
quotas. Proc mount escapes and unknown/malformed facts are handled explicitly.
The report never grants execution authority or labels a host production-ready.
Ten synthetic tests exercise the parser and diagnostic aggregation without
probing the actual host. Reads are bounded; no command or socket connection is
made. The port deliberately changes misleading PASS/production classifications
to observations and is not a drop-in operational admission policy.

The operational family was source-reviewed as a dependency group and remains
unresolved with specific boundaries: REC-1314 authority and REC-1351 crypto
issue/verify grants using key material; REC-1320 broker and REC-1364 engine
bridge submit execution; REC-1340 collector handles runtime/artifact custody;
REC-1362 endpoints, REC-1446 server and REC-1448 service expose authenticated
services; REC-1387 jobs and REC-1464 input store maintain durable state;
REC-1442 runtime launches/observes containers; REC-1465 supervisor and REC-1532
worker dispatch/finalize execution. Their individual pure helpers may still
be reusable after interface extraction, but whole-module import is not covered.
REC-1470/1482/1484/1498 rely on REC-1344's authority-bearing integration fixture,
which was not run. REC-1484's earlier materials-only assertions remain recovered.

Local-product REC-0175 API, REC-0184 authority and REC-0473 jobs add
service/state/dispatch behavior. REC-0265 is an authenticated API client; even
`fit --dry-run --file` performs input intake before the dry-run request; REC-0488 licensing imports crypto.
REC-0933/1007 instantiate signing/authority-bearing test infrastructure. These
remain independent source/approval reviews; doctor/proof structure recovery
neither declares them obsolete nor enables their runtime.
