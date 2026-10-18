# R30 offline dependency recovery

REC-1615 (R17 dependency inventory) and REC-1619 (R18 metadata closure) were
read from their exact catalog origins and SHA-256 verified. R17's executive
disposition explicitly scoped work to offline analysis and synthetic rehearsals;
R18's consolidated change request authorized engineering/read-only inspection,
with host/runtime qualification separately gated. Neither supplied an approved
runtime lock. This recovery preserves that distinction.

The inventory is merged into the existing `dependency_audit.py` as
`declaration_inventory`, with explicit source/spec/attestation inputs, including
the original browser-worker declaration. It reports declaration hashes, exact
pins, missing installed metadata, Python/ABI observations and the original
unqualified status. The existing accepted-source contract now binds its input.
The regex shared with the older audit was corrected so option lines beginning
with `-` remain unresolved rather than becoming alleged package names.

The R18 transitive graph is `dependency_closure.py`. The old absolute private
release path is replaced by an explicit requirements file and required SHA-256
CLI argument. The original extras/marker traversal, conflict/missing detection,
wheel metadata hashes/tags and native-file counts are retained. Materializing
input lines fixes exhausted-generator counts; an optional marker environment
also controls Requires-Python checks, avoiding mixed target/host Python results.
Distribution metadata is observation only: URLs are not fetched or verified,
wheel tags are not ABI qualification, and the result remains unapproved.
`requirements.txt` in the tooling package declares its `packaging` dependency.

The two REC-1622 dependency assertions are ported alongside additional cycle,
later-extra, target-marker, generator, hash/tamper and metadata-limit tests.
REC-1622 remains unresolved because its source-channel and owner-proposal tests
still depend on separately reviewed components. This is not whole-file closure.
The source-channel catalog omission must be reconciled before recovering that
capability. No old runtime or private evidence is needed for these tests.
