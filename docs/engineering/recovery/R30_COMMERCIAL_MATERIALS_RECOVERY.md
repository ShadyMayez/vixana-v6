# R30 G2 offline materials consistency recovery

REC-1413's `tools/prepare_release.py` was recovered from the original G2
synthetic handoff, rehashed against its catalog SHA-256 and compared to the
later local-product archive: the tool is byte-identical in both archives.
The original architecture acceptance supports bounded implementation planning,
not production build/release operation. The current owner directive permits
independently reviewed non-operational tooling; this is an offline consistency
check exercised only against generated source and dummy wheel bytes.

`tools/release_engineering/commercial_materials.py` preserves the materials/1
schema, required host package set, base-image digest requirement, wheel hashes
and canonical Python-file source manifest identity. It uses the existing
release-engine no-follow descriptor helpers. It removes the historical `src`
sys.path insertion, refuses extra wheels, rejects symlinks/special files and
hardlinks instead of silently omitting source symlinks, bounds reads, and checks
file stability while hashing. The result explicitly says consistency, not
release approval. No Docker API, broker, authority, key or worker is imported.

The source digest intentionally covers only `.py` files. Non-Python build
resources, host package authenticity, wheel dependency completeness, image
availability, reproducible builds, licenses and vulnerabilities are unqualified.
No wheel is installed/imported, no package fetched and no image built. This
point-in-time tool does not establish continuous custody under a concurrent
malicious writer. The historical profile and runtime versions are not adopted.

REC-1484's materials test assertions (exact match, source drift and unpinned
base refusal) are preserved using a repository-owned unittest fixture, plus
adversarial inventory/type/schema tests. REC-1484 remains unresolved because
its other authority/broker/collector/CLI tests require separate qualification.
This report does not claim recovery of that complete integration test file.

Review found no imports into protected scientific or operational packages.
All 17 tests pass in normal and optimized Python (13 additional subtests).
