# Modeling Dataset V2 — Phase 0 tooling

The user-authorized Phase 0 request establishes dataset family identity and
confirmatory custody. It does not authorize predictive fits, training examples,
OOF evaluation, LLM training, or benchmark execution.

Generated evidence lives in `artifacts/modeling_dataset_v2/phase0/` (ignored).
Historical manifests, adapters, and mainline code are never modified by these
tools. All tooling uses the Python standard library and imports no learner code.

## Components

- `scripts/modeling_dataset_phase0_acquire.py` acquires dataset metadata from
  OpenML/UCI identity endpoints. It never requests runs, scores, predictions, or
  dataset data files. Primary license and schema projections are cached locally.
- `scripts/modeling_dataset_phase0.py` joins the historical canonical registry,
  explicit alias audit, diagnostic identities, Stage 2 family lists, acquisition
  manifests, local OpenML metadata, and UCI metadata. Every input is hashed.
- `scripts/modeling_dataset_phase0_core.py` provides transitive clustering,
  typed row/column fingerprints, exact multiset overlap and a bottom-k sketch,
  manifest validation, and SHA256 verification. Raw fingerprint helpers are for
  explicitly authorized development identity work; protected profiling is refused.
- `tests/phase0/` uses synthetic identity fixtures only.

## Reproduce and validate

From the repository root:

```bash
python -m unittest discover -s tests/phase0 -p 'test_*.py' -v
python scripts/modeling_dataset_phase0.py --output artifacts/modeling_dataset_v2/phase0_rebuild
python scripts/modeling_dataset_phase0.py --validate --allow-blocked --verify-sources
python scripts/modeling_dataset_phase0.py --validate --verify-sources
```

The last command is the scientific gate and must fail for an incomplete or
unresolved reserve. `--allow-blocked` verifies the integrity of a disclosed blocked
snapshot; it cannot turn that snapshot into a scientific PASS. `--finalize`
hash-freezes a snapshot and refuses to overwrite a pre-existing seal.

## Identity and selection rules

Dataset IDs identify source records. Canonical family IDs identify connected
components of SAME_FAMILY and RELATED_FAMILY edges. Unresolved edges between
components quarantine both components. An unresolved direct edge within an
already confirmed component is resolved through the confirmed transitive path.

Checks use source IDs and versions, names and declared variants, source lineage,
schema/shape, and pre-existing content digests. A shared dataset name can be
overridden only by recorded contrary identity evidence. No performance values
participate in any decision. Unexamined pairs are never asserted independent.

The original 20 remain under custody even if a review issue is found. Prior
identity materialization is distinguished from proven modeling exposure, but an
unresolved historical custody question blocks scientific sealing. New additions
are reviewed against primary target definitions and all recorded exposure
clusters. Pending primary license confirmation is explicitly recorded under the
user's Phase-0 eligibility exception; it grants no downstream data-use authority.

Potential development counts are conservative: only previously documented
development or specifically reviewed candidate clusters with adequate metadata
and rights declarations qualify. Discovery-only records are not counted as clean.

The frozen selection policy is metadata based and targets ten new families of
each task type. Any later replacement needs a new version, documented reason,
new hashes, and human review. The report records the scientific stop condition.
