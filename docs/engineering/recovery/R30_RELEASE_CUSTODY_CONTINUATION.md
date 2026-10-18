# R30 release custody continuation

Starting HEAD: `dc3442cbe36a8e0e8c0f0053b2c93945b069953e`.

This batch closes the missing R16 transfer → policy → independent readback
source chain around the already committed R15/R16 release engine. It also
recovers the corrected short-lived external-proof interface, document-only
account review, offline attestation verifier and six-operation synthetic
read-only mount probe. No production verifier or host invocation is supplied.

The original R16 correction archive's
`R16_SCIENCE_CORRECTION_DISPOSITION.md` records the controlling disposition
`R16_DISPOSABLE_ENGINEERING_EVIDENCE_ACCEPTED_WITH_EXPLICIT_LIMITATIONS__HOST_CUSTODY_AND_INSTALLATION_NOT_AUTHORIZED`.
Its `PERMIT_FRESHNESS_AND_PORTABILITY_CONTRACT.md` explicitly requires external
nonce consumption/replay protection, independently authenticated approvals,
revocation and a trusted administrator process. Python object checks alone do
not establish that trust. Recovery does not promote the historical source pin
to the current R29 source or authorize account allocation/installation.

Original catalog IDs REC-1585, 1587, 1588, 1590, 1591, 1592, 1594, 1596,
1608 and 1610 map to repository-owned modules and tests. Every selected source
was independently SHA-256 checked against the register before copying.
Imports were adapted to `tools.release_engineering`; test imports use the
existing synthetic R14/R15 fixtures. REC-1588 and REC-1592 remain byte-exact.
The historical archived-identity test requiring the private 2,292-file
attestation is replaced by a generated three-file/two-candidate attestation
roundtrip and tamper test. Its original fixed-count observation remains
historical evidence, not a new runtime result.

Direct old/corrected diffs show that REC-1586's permit lacked expiry, nonce,
revocation and single-use state; REC-1589's installer lacked begin/finish and
per-copy revalidation; REC-1593's policy lacked active-permit/revalidation
checks. The corrected versions preserve the release policy and readback
algorithms while adding these gates. REC-1609's tests are retained by the
corrected suite, with additional freshness regressions and the explicitly
replaced archived-identity check. These four versions have evidence-backed
functional supersessions, not filename-based dismissals.

Normal/optimized synthetic tests cover same-UID disposable policy application,
source/mode/extra-path/symlink/ACL drift, interruptions and preservation,
reviewer/order/NSS bindings, expiry, revocation, proof nonce/phase/host scope,
account-order refusal, and fail-before-write hooks. OS tests observe only
synthetic mount denial, never service identity or SELinux production custody.
The first sandboxed OS probe failed at NETLINK_ROUTE namespace setup; an
approved run outside that sandbox passed. Logs and final counts are recorded
in the continuation evidence package.
