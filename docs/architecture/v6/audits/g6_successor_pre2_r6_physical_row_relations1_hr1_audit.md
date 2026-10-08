# Physical-row HR1 scientific review — STOPPED

Date: 2026-10-08 (Africa/Cairo)

STEP_ID: `G6-SUCCESSOR-PRE2-R6-PHYSICAL-ROW-RELATIONS1-HR1`

STEP_STATUS: `STOPPED`

FINAL_CLASSIFICATION: `R6_PHYSICAL_ROW_RELATIONS_HR1_FAILED`

This is a fail-fast forensic review under sections 5 and 19 of the supplied authoritative prompt. Required canonical identity semantics fail. This report does not claim completion of audits A–L. No scientific source artifact was repaired. All executable checks ran on isolated copies of the relevant JSON, serializer source and test source. The producer module was never imported or executed; only its pure serializer function was extracted through AST for counterexamples. Independent expected distinctions come from the frozen canonical-row contract.

## A. Physical evidence

All eight physical-row JSON artifacts match their embedded RFC 8785 digest after excluding their self-digest field. The schema-ambiguity policy matches the supplied `5f1fa3dcbd864e46cdd0c46c7f38e91225e1f3c320dca297554e7702fc902e0e` after excluding `policy_canonical_sha256`. Raw hashes and the complete integrity matrix are recorded in the review directory. Dependency compatibility and historical pre-session immutability have not been established.

The materialization JSON contains 3,270 records, 3,270 distinct DIDs and 422 distinct schema digests. These are independently counted artifact entries, **not a proof of required-target coverage or SQLite commitments**. No database connection, copy, checkpoint, or query occurred. Consequently no committed-WAL state was omitted from an asserted database snapshot: no such snapshot is claimed. Database raw hash and all durable-row accounting remain unresolved.

Frozen `successor_canonical_row_identity_r5.json` requires undeclared empty strings to remain values, exact decimal semantics, and preserved string whitespace. Three counterexamples reproduce against the copied serializer (`serialize_canonical_cell`, source lines 183–200):

| Inputs under the same column/type | Required distinction | Observed serialization |
|---|---|---|
| String `""` versus null | Value versus missing | Both `MISSING` |
| Numeric `1.00000000000000000000000000001` versus `1.00000000000000000000000000002` | Different exact numbers | Both value `1` at default Decimal precision 28 |
| String `" ? "` versus missing marker `"?"` | Preserved string whitespace versus missing | Both `MISSING` |

The numeric witness uses exact Decimal tuples to establish different values independently of normalization. These are **serialization collisions before hashing**, not demonstrated SHA-256 collisions. No claim is made that these particular values occur in actual materialized datasets. The current producer does not satisfy the frozen contract, and the reviewed evidence does not establish that all real datasets avoid the failing cases.

`CANONICAL_ROW_SEMANTICS_MATCH_FROZEN_CONTRACT = NO`

`INDEPENDENT_CANONICAL_BYTE_REPLAY_COUNT = 0`

`ROW_IDENTITY_PROOF_LEVEL = INSUFFICIENT_EVIDENCE`

Actual source-row hashes were not independently reproduced. Row multiplicity and true cryptographic collision count remain unverified. Source inspection also shows the worker overwrites local SHA-512 entries without first comparing previous values, while restart paths reload only SHA-256 counts and skip completed groups. No independent durable SHA-512 verification was performed. Cryptographic collision resistance cannot recover distinctions erased before hashing.

## B. Relation verification

The producer reports 2,915 unordered E3 edges (2,087 already E2; 828 new), and 6,386 directed E4 relations (5,830 equality; 556 proper subsets). The arithmetic `5,830 = 2 × 2,915` is consistent, but the actual counted multisets and containment relations were not independently reconstructed before the mandatory stop.

The conflict artifact contains 66,135 edge records. Producer source lines 1030–1043 maps dataset overlaps to the final family keys and inserts sorted family pairs into a set. Thus its intended count unit is **unique unordered hard-family pairs**, not individual row witnesses or dataset pairs. This establishes stored/producer semantics only. Neither correctness nor completeness of those edges has been independently verified from canonical rows.

Raw shared-row witnesses, dataset overlap pairs, independently derived family conflict edges, component counts, affected-task counts and common-row concentration remain unresolved. No overlap threshold was introduced.

## C. Family and governance

The family artifact reports 7,011 hard edges, 3,008 families, 689 multi-DID families, maximum size 93 and 1,861 task-bearing families. These remain producer reports.

**Additional direct blocker:** the reviewed exposure artifact reports `exposure_identity_count = 0`, `exposed_hard_family_count = 0`, `exposed_did_count = 0`, and `exposed_task_count = 0`. The governance artifact independently records `DEVELOPMENT_LINEAGE_EXPOSED = 0`. This contradicts the required reconstruction and propagation of 78 frozen science-side exposure identities. Producer source lines 1062–1067 contains a fallback reading `prior_exp.get("seed_exposure_dids", [])`; this can silently select an empty seed inventory. The exact historical execution path was not established.

The governance artifact reports 5,925 tasks, 12 schema-quarantined tasks, 1,167 overlap-quarantined tasks and 4,758 `CLEAN_ADMISSIBLE` entries. No claim is made that the last label establishes model admissibility. The clean-task count is not scientifically accepted with the exposure input missing. Corrected memberships, intersections, unions, exposure propagation and quarantine counts require independent reconstruction after remediation.

The frozen overlap policy requires quarantine of candidate-clean families in conflict components containing at least two hard families; exposed families retain development exposure as their primary label. Its actual application was not verified. No new interpretation or policy was applied.

Potential impact scope is all 3,270 recorded DIDs across 422 schema groups until source-data impact is bounded. Their explicit lists are in the verdict. Actual affected DIDs, families and tasks are unknown; the scope is not a claim that every dataset is corrupted.

The physical-row file contains eight relation/policy fixture tests plus two artifact/firewall tests. Its serializer copies the same failing semantics. The non-E2 fixture manually supplies row dictionaries rather than parsing its ARFF bytes. Worker collision and resumed durable-custody behavior are not tested there. All 46 Gate 6 tests were neither fully inspected nor rerun: passing tests cannot override the reproduced contract failures.

## D. Custody

```text
INTERNAL_PHYSICAL_ROW_CUSTODY_VERIFIED = NO
INTERNAL_SCIENCE_FAMILY_GRAPH_VERIFIED = NO
INTERNAL_SCIENCE_GOVERNANCE_VERIFIED = NO
SCIENCE_SIDE_CONSERVATIVE_BOUNDARY_VERIFIED = NO
SCIENCE_SIDE_INTERNAL_GOVERNANCE_VERIFIED = NO
CROSS_WORKTREE_EXPOSURE_RECONCILIATION = PENDING
FULL_R6_PROSPECTIVE_INDEPENDENCE = NOT_YET_DETERMINED
LLM_CONFIRMATORY_50_CUSTODY_DOMAIN = SEPARATE
```

Here NO means not verified by this stopped review. The conservative 4,773-DID universe boundary was not independently reconstructed. No LLM-worktree identity or protected outcome was accessed.

Production code, frozen rules, historical artifacts, the authoritative database, and memory.md were not written. The 13 copied inputs were rehashed against their initial raw bytes and remained unchanged. There is no pre-session baseline proving all historical files were never changed. Existing unrelated worktree changes were preserved. Review-only source and output files are the only new work.

No task performance, task eligibility, model admissibility, ranking, roster selection, model send, learner fit, R6 artifact, preregistration hash, external timestamp, PRE3, or cross-worktree sync was initiated.

## E. Review artifacts

Review directory: `backend/outputs/successor_preparation/successor_pre2/reviews/physical_row_hr1/`

It contains all ten requested review JSON outputs, plus `hr1_canonical_row_semantics_verification.json`, the isolated verifier, read-only input copies, execution log and `hr1_review_output_digests.json`. Unperformed audits are explicitly marked unverified; placeholder status files do not constitute completed independent reconstruction.

Canonical SHA-256 of `hr1_final_verdict.json`:

`a20183a178859cbebb8bfe7a557f2eaf52db74d70b3fd9d225d5381ba699799e`

The digest manifest records raw and canonical hashes for the eleven substantive review JSON files and the raw verifier hash. Its entries were independently read back and verified. The manifest excludes itself; the execution log, input copies and this report are outside that output-manifest scope. Input copies have their own raw baselines in the integrity manifest.

## F. Final classification and next step

`R6_PHYSICAL_ROW_RELATIONS_HR1_FAILED`

Required remediation, subject to separate authorization: address the demonstrated serializer violations; establish real-data impact without overwriting history; recover and verify the frozen 78 science exposure identities; provide durable collision/provenance evidence; then repeat independent reconstruction of materialization, E3/E4, conflict graph, family partition and governance. No large download or implementation was initiated in HR1.

```text
R6_PREREGISTRATION_ALLOWED = NO
R6_CREATED = NO
PRE3_ALLOWED = NO
NEXT_STEP = HUMAN_REVIEW_OF_PHYSICAL_ROW_EVIDENCE_REMEDIATION
STOP_MARKER = STOPPED_FOR_PHYSICAL_ROW_EVIDENCE_REMEDIATION
```

STOP FOR HUMAN REVIEW. Do not start the architecture sync.

Workspace observation at final readback: the initial unrelated modified/untracked files no longer appeared in `git status`; HEAD was `19a97a2` (`feat(science): seal Gate 6 PRE2 physical row materialization, exact relations, and audits`). This review issued no commit, reset, staging, or cleanup command. A separate workspace operation therefore changed Git state during the session. All 13 reviewed source files still matched their baseline byte hashes at final readback. Historical immutability claims remain limited accordingly.
