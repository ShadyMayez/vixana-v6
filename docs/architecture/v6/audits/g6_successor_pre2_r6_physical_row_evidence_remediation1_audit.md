# Gate 6 physical-row evidence remediation — stopped at source replay boundary

Date: 2026-10-08 (Africa/Cairo)

STEP_ID: `G6-SUCCESSOR-PRE2-R6-PHYSICAL-ROW-EVIDENCE-REMEDIATION1`

STEP_STATUS: `STOPPED`

FINAL_CLASSIFICATION: `R6_PHYSICAL_ROW_EVIDENCE_REMEDIATION_INCOMPLETE`

## Repository provenance

At fresh preflight, branch `v6/science` was clean at `cffcc103100eca4cc8a951be6e3f5194dcc23491`. The user supplied Science Antigravity's attribution of commits `19a97a2` and `cffcc10` and its write hold. A process and file-descriptor check found no materializer or SQLite writer. All 13 inputs copied by physical-row HR1 still matched their raw hashes. The old 32 GB SQLite database had no WAL file; its raw fingerprint from the immediately preceding read-only investigation was `d5905046ab9a5324f3124f0ce99a3fc862c990d3337a73d1d9c8e452544135c9` on stable size/mtime. That fingerprint is not a database snapshot proof. Fresh provenance is in `backend/outputs/successor_preparation/successor_pre2/remediation1/provenance_preflight.json`.

`REPOSITORY_SINGLE_WRITER_PREFLIGHT = PASS`

## Frozen contract and staged repairs

The existing frozen `successor_canonical_row_identity_r5.json` was not changed. A new isolated implementation, `scripts/successor_preparation/physical_row_canonical_r1.py`, preserves empty and quoted literal values, quoted whitespace, UTF-8 byte lengths, NFC strings, and exact decimal distinctions without default Decimal precision. Its ARFF tokenizer retains whether a question mark was quoted. It handles dense and sparse examples; unsupported escapes and unverifiable sparse defaults fail closed. The [Weka ARFF developer reference](https://waikato.github.io/weka-wiki/formats_and_processing/arff_developer/) supports unquoted `?` as missing, quoting for values with spaces, and zero/default semantics in sparse ARFF. Corpus-wide parser compatibility and declared date normalization remain unverified.

A separate `frozen_science_exposure_r1.py` loader reads the actual frozen PRE1 inventory, checks its raw SHA-256 and the 78-DID membership digest, and requires DID 0. It rejects altered/missing inventory. The old producer reads a `seed_exposure_dids` field absent from both its universe and fallback exposure artifacts, so that old route deterministically produces zero. The new loader is tested but **not yet wired into a corrected producer**.

A staged `durable_row_custody_r1.py` store persists SHA-256 and SHA-512 row commitments with counted multiplicity. Tests demonstrate reopening, an injected primary-fingerprint conflict, and a committed-WAL-aware SQLite backup. This store is also not yet wired into corrected evidence generation.

These are valid offline implementation checkpoints, not proof that the scientific pipeline has been repaired. The old production generator has not been invoked or changed, and its output paths remain untouched.

## DID-level impact and source availability

The complete old target membership hash is `6807743019314854b295913d5d291aeb686ab0cb237dd8cf1423bd10eee76831`. The new impact manifest classifies each of the 3,270 DIDs across 422 schema groups, using no inference from the lossy old row hashes:

| Measure | Result |
|---|---:|
| Proven unaffected DIDs | 0 |
| Proven affected DIDs | 0 |
| Unresolved DIDs requiring authoritative source replay | 3,270 |
| Verified local raw payloads for target DIDs | 0 |
| Distinct old raw-byte identities | 2,888 |
| Potential representative network retrievals | 2,888 |
| Estimated bytes from old byte lengths | 33,021,134,162 |
| Maximum one payload from old evidence | 946,180,415 |
| Target DIDs with derived OpenML Parquet cache | 56 |

These are impact **unknowns**, not a finding that every real row is wrong. The Parquet cache cannot establish original token spelling, quoting, or string whitespace. No network request was made. The 2,888-object/33.0 GB estimate assumes historical raw-byte identity can select one representative per object; each received object would still need byte-hash and parser/provenance verification. The previous execution's ~31 GB streamed figure and this deduplicated planning estimate use different accounting.

No complete corrected generation can be asserted without source bytes. Automatically transferring approximately 33 GB would violate this mission's instruction to determine impact first and avoid an unconditional bulk redownload. The impact manifest and retrieval report preserve the exact DID/object membership for a bounded subsequent source-recovery decision.

## Validation and review

Focused new tests: 18 passed. Selected existing Gate 6 tests plus the new tests: 41 passed. The old Gate 6 tests validate historical artifacts and do not establish corrected evidence completeness. Python compilation of the new modules passed.

Review findings:

1. **Critical:** The staged serializer, exposure loader, and custody store are not integrated into a versioned production materializer. The known old pipeline remains defective. This is intentional at the source replay boundary, and the remediation is incomplete.
2. **Critical:** Every target DID lacks a verified local raw payload, so corrected canonical rows, E3/E4, hard families, conflicts, exposure propagation, and governance cannot be reconstructed or accepted.
3. **Important:** ARFF dialect coverage beyond tested examples, date canonicalization, and sparse string defaults need corpus-level source validation before a materializer can mark a DID complete.

The full remediation contract has not passed. No corrected E3/E4 graph, row-conflict graph, hard-family partition, exposure propagation, governance artifact, roster, or preregistration was generated. No LLM worktree information or protected confirmatory outcome was accessed.

## Evidence and stop status

Review-only outputs are under `backend/outputs/successor_preparation/successor_pre2/remediation1/`. `review_artifact_digest_manifest.json` records raw and RFC 8785 canonical hashes for every generated JSON artifact and raw hashes for staged source and tests. Its own digest is excluded. Canonical SHA-256 of `final_remediation_status.json` is `931bd27b64c0e5dc93f4e90f02ba7d8299a75d98636ca39a4cbfa4a6eff2eaa5`.

```text
CANONICAL_ROW_CONTRACT_VERIFIED = PARTIAL_OFFLINE_ONLY
REAL_DATA_IMPACT_RECONCILED = NO
DURABLE_ROW_EVIDENCE_COMPLETE = NO
EXPOSURE_IDENTITY_COUNT = 78 (frozen inventory loaded offline; not propagated)
E3_GRAPH_RECONSTRUCTED = NO
E4_GRAPH_RECONSTRUCTED = NO
ROW_CONFLICT_GRAPH_RECONSTRUCTED = NO
HARD_FAMILY_PARTITION_RECONSTRUCTED = NO
SCIENCE_SIDE_GOVERNANCE_RECONSTRUCTED = NO
CROSS_WORKTREE_EXPOSURE_RECONCILIATION = PENDING
FULL_R6_PROSPECTIVE_INDEPENDENCE = NOT_YET_DETERMINED
R6_PREREGISTRATION_ALLOWED = NO
R6_CREATED = NO
PRE3_ALLOWED = NO
STOP_MARKER = STOPPED_FOR_HUMAN_REMEDIATION_REVIEW
```

Required next action: human review of the source-replay boundary, including any available authoritative raw archive or a controlled retrieval plan. After source evidence is available, integrate the staged code into a **new** generation, verify each source and row commitment, then rebuild the physical graphs and science governance before remediation HR1. The architecture sync remains blocked.
