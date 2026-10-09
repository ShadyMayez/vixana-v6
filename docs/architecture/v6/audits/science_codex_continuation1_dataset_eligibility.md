# Science contract for proposed fine-tuning records

STEP_ID: `VIXANA_V6_SCIENCE_CODEX_CONTINUATION1`
Scope: review contract for the separate AutoML dataset workflow. This document admits no dataset or fine-tuning run.

## Record and evidence required

Every proposed record must carry a stable record ID; exact source artifact ID and byte digest; source authority, acquisition epoch, license/permission basis, and custody receipt; dataset and task IDs where applicable; input and label provenance; schema and task declaration; split and reserved-evaluation lineage; and the versioned evidence IDs used for each check. A digest or a model-generated label alone is not evidence of scientific correctness.

| Check | Evidence needed | Fail-closed decision |
| --- | --- | --- |
| Source permission and custody | Permitted source and use, immutable raw digest, receipt, source epoch, transformation lineage | Reject a prohibited source; otherwise `UNVERIFIED` if provenance or rights are missing. |
| Label support | Independently checkable label origin, task semantics, transformation and review receipt | Reject a demonstrably false or prohibited label; otherwise `UNVERIFIED` if support is absent. |
| Schema and task | Declared target, feature roles and types, parse/canonicalization version, valid task/metric pairing | Reject invalid structure or unsupported task; preserve unknown parse semantics as `UNVERIFIED`. |
| Reserved evaluation isolation | Frozen reserved roster, all source/derived record IDs, transformation ancestry and exact content comparison | Reject confirmed overlap or evaluation-derived labels; `UNVERIFIED` if the comparison universe is incomplete. |
| Dataset identity and family | Accepted raw identity (E2), canonical table equality (E3), exact multiset subset (E4), and other accepted family links with source-bound receipts | Treat known related datasets as one leakage unit. Absence of an edge in the unfinished global graph is **not** independence proof. |
| Row overlap and leakage | Counted canonical rows, exact row intersections across all relevant families, split lineage, exposure propagation | Quarantine any prospective clean family in a verified cross-family conflict component, including bridges through exposed families. `UNVERIFIED` where rows or source bindings are missing. |
| Fine-tuning split assignment | Family-disjoint partition, duplicate/near-duplicate review, reserved-set exclusion, stable assignment receipt | Quarantine ambiguous families; reject confirmed train/evaluation contamination. |

Decision precedence is `REJECTED` for a proven prohibition or integrity violation, `QUARANTINED` for a verified relation that requires isolation pending scientific adjudication, `UNVERIFIED` for any missing required evidence, and `ACCEPTED` only when every required check is positively evidenced for the specific proposed use. `UNVERIFIED` never silently becomes `ACCEPTED`; a clean-looking schema, a matching hash, and an absent graph edge are insufficient. The output for each record must include status, reason codes, evidence IDs and hashes, unresolved checks, reviewer identity, and decision timestamp. A dataset-level decision must also cover every duplicate, subset, and family-linked record; per-record acceptance cannot bypass a family-level hold.

Two relations have **scoped** documentary acceptance: counted canonical-row multiset equality for DID 11 and DID 41077, and counted proper multiset subset for DID 327 within DID 17. They constrain split/family treatment for those IDs. They do not validate other pairs or repair the historical global graph. See `backend/outputs/successor_preparation/successor_pre2/reviews/e3e4_scoped_relation_acceptance1/scoped_acceptance_verdict.json` and `docs/architecture/v6/audits/g6_successor_pre2_r6_physical_row_relations1_hr1_audit.md`.

The original physical-row HR1 is unaccepted. Global E3/E4, row-conflict, family, exposure and prospective-independence claims must remain unverified until independently reconstructed and accepted. Reserved evaluation data, protected DID 50, and source acquisition are outside this review. This contract does not authorize using any proposed fine-tuning example.
