# G6-S24C-PRE14 forensic trace (before implementation)

Q1-R11 remains `FINAL_RUNTIME_QUALIFICATION_FAILED_REMEDIATION_REQUIRED` at runtime `ec7da8f4602755ea46fb7cd96c7f018eec32c16345ce684253350d9b9520bcdb` (79 files). Its partial materialization and parity evidence has no final authority.

## A. Execution location

Q1-R11 deliberately preserved fit producing pytest roots under `/tmp/vixana-q1-r11-early-tests`. This is a persistent per-attempt pytest base temporary directory outside the source tree, so tests can write development evidence without modifying tracked source or using a mutable repository execution root. The source evidence is the Q1-R11 report section AB and the preserved `test_direct_adapter_fit_has_du0/direct/test_only_fit_started.json`.

## B. Custody path

`census_physical_fits` checks each physical STARTED/FINISHED record's actual path against `_record_path(Path(record["work_dir_identity"]), ...)`. `_safe_work_dir` requires an existing real directory and rejects symlink components. The Gate6 layout adds `gate6_physical_provenance/<fit_identity>`. Moving bytes beneath the repository without changing records fails path equality; changing records would destroy original custody.

## C. Absolute sensitive identities

`work_dir_identity`, `model_artifact_path`, and `prediction_artifact_path` are absolute. The scanner reads the artifact files and compares SHA-256, reads Gate6 proof at `work_dir_identity/gate6_fit_start_proofs/<nonce>.json`, and reconciles physical records with Gate6 started/finished ledger receipts. PID, start token, nonce, attempt and receipt digests must remain byte-for-byte unchanged. The parser uses path resolution when checking artifact containment; a detached verifier must validate the original lexical path and map reads to sealed bytes without consulting `/tmp`.

## D. Census reconstruction

Census V1 requires repository relative execution roots, scans physical records, Gate6 ledger and proof files, detects extra model/prediction artifacts, and creates digest-bound start/terminal references and counts. A durable snapshot must carry the complete file set and original source-root identity, preserve each file's raw bytes, and allow the same centralized PRE13 `reconcile_managed_fit_outcome` rule to execute against those bytes.

## E. Model and prediction files

Yes. The scanner rehashes both files referenced by FINISHED records and rejects unknown artifact files. The later verifier needs the captured model/prediction bytes, or a change could go undetected. Capturing only provenance JSON is insufficient.

## F. Later readers

`verify_physical_fit_census_v1` rereads provenance and rebuilds from live roots. `verify_final_runtime_qualification_v2` explicitly parses Census V1 and rebuilds it twice with the repository root. `build_final_runtime_qualification_v2` calls that verifier. `final_scientific_specification.py` V2 and Freeze V2 call Qualification V2 verification, so both indirectly depend on live roots. The ordinary `read_scientific_reference` confines references to a trusted repository root and rejects symlinks and raw/canonical substitutions; that rule must remain intact.

## Contract decision

The execution-source representation and detached reconstruction semantics require Census V2. Qualification V2 explicitly requires Census V1, so a future final qualification needs Qualification V3. Scientific Spec and Freeze V2 in turn explicitly bind Qualification V2, so their V3 variants are necessary without scientific-field changes. No historical V1/V2 artifact may be rewritten.
