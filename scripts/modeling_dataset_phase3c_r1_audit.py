"""Development-only Phase 3C-R1 custody audit and aggregation hard stop."""
from __future__ import annotations

from collections import Counter
import json
from pathlib import Path
import sys

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "scripts")]
from modeling_dataset_phase1 import read
from modeling_dataset_phase2a_discover import OUT, atomic_write
from modeling_dataset_phase2b_preflight import authority, sha
from modeling_dataset_phase3b import GROUPS

P3 = OUT.parent / "phase3"
P3B = P3 / "phase3b"
P3C = P3 / "phase3c"
DEST = P3C / "remediation_r1"
STATUS = "D_CUSTODY_REMEDIATION_BLOCKED"


def md(name, body):
    (DEST / name).write_text(body.rstrip() + "\n")


def historical_gate():
    families, universes = authority()
    accepted = read(OUT / "PHASE2B_ACCEPTED_WAREHOUSE_SHA256.json")
    manifest = read(OUT / "PHASE2B_ACCEPTED_WAREHOUSE_MANIFEST.json")
    p3b_audit = read(P3B / "PHASE3B_REPRODUCTION_AUDIT.json")
    p3b_qc = read(P3B / "PHASE3B_QC_REPORT.json")
    p3c_qc = read(P3C / "PHASE3C_QC_REPORT.json")
    if sha(OUT / "PHASE2B_SCOPED_ACCEPTANCE_V1.json") != accepted["acceptance_sha256"]:
        raise ValueError("Phase 2B acceptance drift")
    if sha(OUT / "PHASE2B_ACCEPTED_WAREHOUSE_MANIFEST.json") != accepted["manifest_sha256"]:
        raise ValueError("Accepted warehouse manifest drift")
    if manifest["file_count"] != len(manifest["files"]) or manifest["file_count"] != 15949:
        raise ValueError("Accepted warehouse count drift")
    for relative, evidence in manifest["files"].items():
        path = ROOT / relative
        if not path.is_file() or path.stat().st_size != evidence["bytes"] or sha(path) != evidence["sha256"]:
            raise ValueError("Accepted warehouse drift: " + relative)
    for name, expected in p3b_audit["phase3a_artifact_sha256"].items():
        if sha(P3 / name) != expected:
            raise ValueError("Phase 3A drift: " + name)
    for name, expected in {
        "PHASE3B_PROTOCOL.md": p3b_qc["phase3b_protocol_sha256"],
        "PHASE3B_NONLLM_DIAGNOSTIC_RESULTS.parquet": p3b_qc["diagnostic_results_sha256"],
        "PHASE3B_REPRODUCTION_AUDIT.json": p3b_qc["reproduction_audit_sha256"],
    }.items():
        if sha(P3B / name) != expected:
            raise ValueError("Phase 3B drift: " + name)
    if p3b_qc["primary_finding"] != "B_CONDITIONING_SIGNAL_INCONCLUSIVE" or p3c_qc["status"] != "STOP_LANDMARK_CUSTODY_AND_SAMPLE_SIZE":
        raise ValueError("Historical scientific status drift")
    if len(universes["classification"]["candidate_configs"]) != 32:
        raise ValueError("Candidate universe drift")
    return families, manifest


def fold_proof(binary):
    results = []
    for family in binary:
        path = OUT / "SUPERVISED/CV_SPLITS/PRIMARY" / (family["dataset_id"].replace(":", "_") + ".json")
        split = read(path)
        train = [set(x["fold_train_row_ids"]) for x in split["folds"]]
        valid = [set(x["fold_val_row_ids"]) for x in split["folds"]]
        if len(train) < 3:
            raise ValueError("Unexpected binary fold count")
        for k in range(len(train)):
            if train[k] & valid[k]:
                raise ValueError("PRIMARY fold itself is not disjoint")
            other_train = set().union(*(train[j] for j in range(len(train)) if j != k))
            results.append({"family_id": family["family_id"], "dataset_id": family["dataset_id"],
                            "fold": k, "outer_validation_rows": len(valid[k]),
                            "validation_rows_present_in_other_outer_training_partitions": len(valid[k] & other_train),
                            "all_validation_labels_reintroduced": valid[k] <= other_train,
                            "primary_fold_manifest_sha256": split["fold_manifest_sha256"]})
    if len({x["family_id"] for x in results}) != 62 or not all(x["all_validation_labels_reintroduced"] for x in results):
        raise ValueError("Aggregation proof does not match expected fold geometry")
    receipt = read(OUT / "phase2b_characterization/landmarkers" /
                   (binary[0]["dataset_id"].replace(":", "_")) / "fold_0_linear.json")
    if receipt["fold_manifest_sha256"] != results[0]["primary_fold_manifest_sha256"]:
        raise ValueError("Landmarker receipt and candidate PRIMARY split diverge")
    return results, receipt


def custody_matrix():
    profile = pd.read_parquet(OUT / "DATASET_PROFILE.parquet")
    landmarks = pd.read_parquet(OUT / "LANDMARK_FEATURES.parquet")
    label_dependent = {"class_balance_min_fraction", "target_entropy", "target_skew",
                       "target_kurtosis", "mutual_information_mean", "mutual_information_max"}
    fields = []
    for col in profile.columns:
        if col in {"family_id", "dataset_id"}:
            continue
        dependent = col in label_dependent
        fields.append({"field": col, "source": "DATASET_PROFILE.parquet; mean of per-PRIMARY-fold profile_fold",
                       "dependencies": ["outer-fold training labels", "outer-fold training features"] if dependent else ["outer-fold training features"],
                       "current_phase3c_input_authority": "NOT_AUTHORIZED_AS_AGGREGATED_LABEL_FEATURE" if dependent else "CONDITIONAL_ON_LABEL_FREE_X_AVAILABILITY",
                       "inference_equivalent": "Recompute on one authorized training partition" if dependent else "May use feature-only X if available before selection; otherwise use one authorized training partition",
                       "reason": "Other PRIMARY training partitions contain this fold's validation labels" if dependent else "No label dependency; row-feature availability must be declared"})
    for col in landmarks.columns:
        if col in {"family_id", "dataset_id"}:
            continue
        fields.append({"field": col, "source": "LANDMARK_FEATURES.parquet; mean PRIMARY-fold landmark loss or difference",
                       "dependencies": ["PRIMARY outer training labels", "PRIMARY outer validation labels", "inner-unaware preprocessing fit"],
                       "current_phase3c_input_authority": "NOT_AUTHORIZED_FOR_PHASE3C_SELECTOR_INPUT",
                       "inference_equivalent": "Internal CV scores computed solely inside a single authorized training partition",
                       "reason": "Old landmark_score directly uses y_val from PRIMARY outer validation; cross-fold aggregation also reintroduces labels"})
    for col in ("log_rows", "log_features", "rows_per_feature"):
        fields.append({"field": col, "source": "Certified Phase-2A family manifest",
                       "dependencies": ["dataset shape only"], "current_phase3c_input_authority": "LABEL_FREE_IF_SHAPE_AVAILABLE_BEFORE_SELECTION",
                       "inference_equivalent": "Shape of available candidate-training dataset", "reason": "No outcome or label value dependency"})
    fields.append({"field": "class_count", "source": "Phase-3B feature_table; median class count over PRIMARY training folds",
                   "dependencies": ["outer-fold training labels"], "current_phase3c_input_authority": "NOT_AUTHORIZED_AS_AGGREGATED_LABEL_FEATURE",
                   "inference_equivalent": "Count classes on a single authorized training partition", "reason": "Cross-fold aggregate includes corresponding validation labels through other training folds"})
    fields.append({"field": "candidate_prior_order", "source": "Phase-3A static_orders",
                   "dependencies": ["other development families' candidate outcomes"],
                   "current_phase3c_input_authority": "AUTHORIZED_IF_FAMILY_DISJOINT_TRAINING_ONLY",
                   "inference_equivalent": "Frozen static order fitted on prior development families", "reason": "No evaluated-family outcome is passed to static_orders"})
    for col in ("candidate_reliability", "candidate_runtime_prior"):
        fields.append({"field": col, "source": "Phase-3A static_orders; training-family status/runtime summaries",
                       "dependencies": ["other development families' candidate status/runtime"],
                       "current_phase3c_input_authority": "AUTHORIZED_ONLY_AS_TRAINING_FAMILY_PRIOR",
                       "inference_equivalent": "Frozen prior from exposed development families", "reason": "Evaluation-family status/runtime must remain outcome-only"})
    fields.append({"field": "evaluation_family_candidate_loss_status_runtime", "source": "Phase-2B PRIMARY candidate outcomes",
                   "dependencies": ["evaluated-family OOF labels", "evaluated-family candidate fits"],
                   "current_phase3c_input_authority": "OUTCOME_ONLY_NEVER_SELECTOR_INPUT",
                   "inference_equivalent": "Unavailable before candidate evaluation", "reason": "Used by regret, coverage and runtime analysis only"})
    return {"schema_version": "1.0", "status": "AUDITED", "field_count": len(fields),
            "fields": fields, "phase3b_feature_groups": {k: list(v) for k, v in GROUPS.items()},
            "old_landmark_authority": "NOT_AUTHORIZED_FOR_PHASE3C_SELECTOR_INPUT",
            "protected_sealed_50_leakage_established": False}


def main():
    families, manifest = historical_gate()
    binary = sorted((x for x in families if x["task_type"] == "BINARY"), key=lambda x: x["dataset_id"])
    proof, receipt = fold_proof(binary)
    DEST.mkdir(parents=True, exist_ok=True)
    matrix = custody_matrix()
    atomic_write(DEST / "META_FEATURE_CUSTODY_MATRIX.json", matrix)
    source = ROOT / "scripts/modeling_dataset_phase2b_characterize.py"
    md("LANDMARK_LEAKAGE_PATH_AUDIT.md", f"""# Phase 3C-R1 leakage-path audit

Historical authority passed: Phase 0/1 seals, {len(manifest['files'])} accepted Phase-2B warehouse files, Phase 3A hashes, Phase 3B diagnostic hashes, and the Phase 3C stop. Phase 2B candidate OOF outcomes remain historically accepted; this audit concerns downstream selector inputs only.

`process_family` in `scripts/modeling_dataset_phase2b_characterize.py` reads PRIMARY outer training and validation row IDs. `profile_fold` uses the training rows; its supervised mutual information, class balance and entropy use training labels. Landmark preprocessing is fit on a bounded subset of PRIMARY training rows, the landmark model is fit there, and `landmark_score` uses PRIMARY validation labels `y_val` (source SHA-256 `{sha(source)}`). The resulting receipt shares PRIMARY fold manifest SHA-256 `{receipt['fold_manifest_sha256']}` with candidate CV. `aggregate` averages successful landmark losses by family into `LANDMARK_FEATURES.parquet`; Phase 3B turns that table into `lm_*` inputs to `RIDGE_LANDMARK_ONLY` and compares with PRIMARY candidate OOF results.

The old landmark features are `NOT_AUTHORIZED_FOR_PHASE3C_SELECTOR_INPUT`. This is an inference-contract violation. It does not show sealed-50 or Science/R6 label exposure and does not invalidate the original candidate OOF fits. Phase 3A/B family-disjoint meta folds prevent cross-family training leakage, but do not remove this within-family custody issue. Candidate reliability/runtime priors in `static_orders` are derived from other training families; evaluation-family candidate outcomes enter only the outcome analysis, not the selector.

See `META_FEATURE_CUSTODY_MATRIX.json` for every stored profile/landmark field and additional Phase-3B derived features.
""")
    total_folds = len(proof)
    total_validation = sum(x["outer_validation_rows"] for x in proof)
    md("LANDMARK_AGGREGATION_INDEPENDENCE_PROOF.md", f"""# Family-level aggregation independence proof

Let PRIMARY fold j have training rows T_j and validation rows V_j, with T_j ∩ V_j = ∅. The old landmark score L_j uses labels in V_j directly. Replacing it by internal-CV scores I(T_j) would remove that direct path for **fold j only**.

The family-level vector used in Phase 3B is an aggregate over all j. For any fold k, every row in V_k belongs to T_j for every other PRIMARY fold j. Therefore the aggregate of I(T_j) for all j still depends on labels in V_k. The intersection of the T_j is empty under these exhaustive disjoint validation folds, so one common training-only partition cannot represent every PRIMARY evaluation fold simultaneously.

This was checked against the actual split manifests for all 62 binary families and all {total_folds} PRIMARY folds: {total_validation}/{total_validation} validation-row occurrences are present in other training partitions. Example: `{proof[0]['dataset_id']}` fold 0 has {proof[0]['outer_validation_rows']} validation rows, and all {proof[0]['validation_rows_present_in_other_outer_training_partitions']} occur in another PRIMARY training partition. The landmark receipt's fold hash matches its candidate PRIMARY split.

**Conclusion: `LANDMARK_AGGREGATION_CUSTODY_VALID = NO` for a single family vector evaluated against the historical full PRIMARY OOF aggregate.** A new explicit development-only partition/evaluation contract is required. Do not recompute 62 families into a single vector under the old full-OOF endpoint.
""")
    md("TRAINING_ONLY_LANDMARK_PROTOCOL.md", """# Proposed training-only landmark protocol — approval required before execution

Proposed development-only evaluation unit: one predetermined PRIMARY fold per existing binary family, fold index 0, selected by index alone before reading performance. Its outer training rows T_0 are the *only* permitted source for profile and landmark labels. Its outer validation rows V_0 are outcome-only. Reuse a candidate's existing fold-0 receipt/metric only if hash, row IDs, score and completeness can be independently verified; otherwise mark the candidate censored. This changes the historical five-fold family outcome definition and therefore requires explicit review before execution. An alternative is a new fixed train/evaluation split with new candidate fits, also requiring prospective approval.

For the proposed T_0, construct deterministic stratified internal three-fold splits from T_0 with seed 62052 and sorted canonical row IDs; never access V_0 labels. In each internal fold, fit the existing Phase-2B numeric/categorical imputation, scaling and encoding on inner training rows only. Fit the six unchanged lightweight binary landmarkers with their historical fixed configurations and compute 1−ROC-AUC on that inner validation fold; if either class is absent or a fit fails, record an explicit inapplicable/failure receipt. Aggregate successful inner-fold scores by predeclared arithmetic mean per learner only when all three inner folds complete; derive the same four pairwise learner differences and Phase-3B range normalization. Record T_0 row-ID hash, each inner train/validation row-ID hash, preprocessing/learner version, score, runtime, peak RSS and atomic receipt hash. Never read V_0 features or labels to fit a landmark or preprocessing step.

For each meta-level family-disjoint split, fit the unchanged Ridge(alpha=20, solver=lsqr) on training-family fold-0 candidate losses/ranks, with one-family total weight; derive diversity static and candidate-prior orders from those training families only. Evaluate on held-out development families using matched fold-0 outcomes. This is a **new mechanism and endpoint**, not an exact reproduction of Phase 3B. Family-level bootstrap remains the uncertainty unit. The 300-second cumulative budget must charge all inner-landmark time before candidate execution.

Before any reconstruction, add and pass targeted tests for outer-label mutation invariance, inner-fold subset and determinism, preprocessing fit boundary, receipt provenance, and protected-label nonaccess. This protocol is a concrete review proposal; no replacement landmark fit or selector fit was executed in Phase 3C-R1.
""")
    tests = {"schema_version": "1.0", "status": "HARD_STOP_BEFORE_REPLACEMENT_TESTS",
             "existing_fold_geometry_checked": len(proof), "binary_families_checked": 62,
             "outer_fold_self_disjoint": True,
             "validation_row_occurrences_reintroduced_by_other_train_folds": total_validation,
             "validation_row_occurrences_total": total_validation,
             "receipt_matches_candidate_primary_split": True,
             "requested_replacement_regression_tests": {
                 "NO_OUTER_VALIDATION_LABELS_IN_CORRESPONDING_LANDMARK_FEATURE": "NOT_RUN_NO_REPLACEMENT_IMPLEMENTED",
                 "INTERNAL_VALIDATION_SUBSET_OF_AUTHORIZED_TRAINING": "NOT_RUN_NO_REPLACEMENT_IMPLEMENTED",
                 "LANDMARK_PREPROCESSING_FIT_INSIDE_INNER_TRAIN": "NOT_RUN_NO_REPLACEMENT_IMPLEMENTED",
                 "LANDMARK_RESULT_REPRODUCIBLE": "NOT_RUN_NO_REPLACEMENT_IMPLEMENTED",
                 "LANDMARK_RECEIPT_HAS_EXPLICIT_SPLIT_PROVENANCE": "NOT_RUN_NO_REPLACEMENT_IMPLEMENTED",
                 "PROTECTED_EVALUATION_LABELS_NOT_ACCESSED": "NOT_RUN_NO_REPLACEMENT_IMPLEMENTED"},
             "custody_tests_passed": False}
    atomic_write(DEST / "LANDMARK_CUSTODY_TEST_REPORT.json", tests)
    registry = read(OUT.parent / "phase0/DATASET_REGISTRY.json")
    reserve = {f["alias_cluster_id"] for f in read(OUT.parent / "phase0/CONFIRMATORY_50_FAMILY_MANIFEST.json")["families"]}
    occupied = {f["family_id"] for f in families} | reserve
    possible = [r for r in registry["datasets"] if r.get("task_type") == "BINARY"
                and r["alias_cluster_id"] not in occupied and not r.get("exposures")]
    rights = [r for r in possible if r.get("license_status") in {"EXPLICIT_UPSTREAM_DECLARATION", "VERIFIED_PRIMARY_SOURCE"}
              and 100 <= (r.get("rows") or 0) <= 100000 and 2 <= (r.get("feature_count") or 0) <= 300]
    md("INDEPENDENT_COHORT_FEASIBILITY_REPORT.md", f"""# Independent binary cohort feasibility — metadata only

No new families were acquired, enrolled or certified. The sealed Phase-0 registry contains {len(possible)} binary records with no recorded exposure and no Phase-2 development or sealed-50 cluster overlap. They are **records, not independent certified families**: aliases, derived versions, rights, actual target validity, source availability and Stage-1/2 exposure require further reconciliation. Only {len(rights)} records pass a preliminary explicit-rights and row/width screen: {', '.join(sorted(r['canonical_dataset_id'] for r in rights)) or 'none'}. This is not a claim that those records are admissible.

Potential sources remain OpenML and UCI, subject to primary rights verification, raw-content hashes, alias graph review, binary target validation and the existing resource policy. Public model rankings were not used. Science/R6 worktree independence is pending. Because the corrected selector does not yet have a valid evaluation result, no defensible required independent cohort size can be established. The old ~172 estimate is provisional and was derived from an unsuitable landmark input. The currently rights-screened local pool cannot support a 40–60 family claim, let alone a larger powered study.

Recommended alternative: review the single-fold development protocol, determine whether a corrected signal survives, then perform outcome-blind source discovery and power planning. Retain the deterministic portfolio until independent confirmation is feasible.
""")
    not_produced = ["CORRECTED_BINARY_LANDMARK_MANIFEST.json", "CORRECTED_BINARY_LANDMARK_RESULTS.parquet",
                    "CORRECTED_BINARY_SELECTOR_DIAGNOSTIC.parquet", "CORRECTED_PROFILE_SHUFFLE_ANALYSIS.md",
                    "LANDMARK_RUNTIME_COST_ANALYSIS.md", "UPDATED_SAMPLE_SIZE_ASSESSMENT.md"]
    for name in not_produced:
        if (DEST / name).exists():
            raise ValueError("Stale downstream artifact present after custody hard stop: " + name)
    qc = {"schema_version": "1.0", "status": STATUS, "scientific_verdict": "D_CUSTODY_REMEDIATION_BLOCKED",
          "historical_phase3b_verdict_preserved": True, "phase3c_original_stop_preserved": True,
          "phase0_phase1_seals_verified": True, "accepted_phase2b_files_verified": len(manifest["files"]),
          "phase3a_phase3b_artifacts_verified": True, "label_dependent_features_audited": sum(bool(set(x["dependencies"]) & {"outer-fold training labels", "PRIMARY outer validation labels", "evaluated-family OOF labels"}) for x in matrix["fields"]),
          "feature_matrix_fields": matrix["field_count"], "binary_families_fold_geometry_audited": 62,
          "training_only_landmark_protocol_valid": False, "landmark_aggregation_custody_valid": False,
          "landmark_custody_tests_passed": False, "binary_development_families_processed": 0,
          "corrected_landmark_families": 0, "downstream_not_produced": not_produced,
          "new_family_enrollments": 0, "confirmatory_50_consumed": 0,
          "science_r6_worktree_modified": False, "qwen_training_executed": False,
          "production_ranker_trained": False, "phase4_started": False,
          "protected_sealed_50_leakage_established": False,
          "proposal_requires_approval": True}
    atomic_write(DEST / "PHASE3C_R1_QC_REPORT.json", qc)
    md("PHASE3C_R1_FINAL_REPORT.md", f"""# Phase 3C-R1 final report

**D — CUSTODY_REMEDIATION_BLOCKED.** Historical Phase 3A/B/C findings remain unchanged. The complete path audit classified {matrix['field_count']} profile, landmark and prior/outcome fields. Old supervised landmark scores are `NOT_AUTHORIZED_FOR_PHASE3C_SELECTOR_INPUT`; this does not invalidate Phase-2B candidate OOF results or establish protected sealed-50 leakage.

Internal three-fold landmarking inside each PRIMARY training partition would eliminate direct use of its own outer validation labels, but averaging scores across PRIMARY folds would reintroduce every fold's validation labels through the other training partitions. The actual 62 binary-family split manifests prove this for all {total_folds} folds and {total_validation} validation-row occurrences. A single family-level vector cannot be safely compared against the historical all-fold OOF outcome under the requested contract.

A concrete development-only single-fold protocol is proposed in `TRAINING_ONLY_LANDMARK_PROTOCOL.md`. It changes the evaluation endpoint and requires human review before execution. Accordingly, no corrected landmark fit, selector diagnostic, shuffle analysis, runtime comparison or revised power estimate was produced. QC marks all six downstream artifacts `NOT_PRODUCED`. The prior ~172-family estimate remains provisional. Local metadata identifies only {len(rights)} preliminary unexposed binary records with explicit rights and basic size support; no independent cohort was certified.

Next step: approve or revise the proposed single-fold development evaluation design, then implement custody tests and reconstruct only the 62 exposed binary families. No new family, sealed reserve, Qwen or Phase 4 work occurred.

`STOP_MARKER = READY_FOR_PHASE3C_R1_HUMAN_REVIEW`
""")
    produced = ["LANDMARK_LEAKAGE_PATH_AUDIT.md", "META_FEATURE_CUSTODY_MATRIX.json",
                "TRAINING_ONLY_LANDMARK_PROTOCOL.md", "LANDMARK_AGGREGATION_INDEPENDENCE_PROOF.md",
                "LANDMARK_CUSTODY_TEST_REPORT.json", "INDEPENDENT_COHORT_FEASIBILITY_REPORT.md",
                "PHASE3C_R1_QC_REPORT.json", "PHASE3C_R1_FINAL_REPORT.md"]
    atomic_write(DEST / "PHASE3C_R1_SHA256_MANIFEST.json", {"schema_version": "1.0",
        "status": "HARD_STOP_AUDIT_ARTIFACTS_ONLY", "produced": {n: sha(DEST / n) for n in produced},
        "not_produced": not_produced,
        "phase2b_accepted_manifest_sha256": sha(OUT / "PHASE2B_ACCEPTED_WAREHOUSE_MANIFEST.json"),
        "phase3b_qc_sha256": sha(P3B / "PHASE3B_QC_REPORT.json"),
        "phase3c_qc_sha256": sha(P3C / "PHASE3C_QC_REPORT.json")})
    print(json.dumps({"status": STATUS, "binary_families_audited": 62,
                      "outer_folds_audited": total_folds, "label_dependent_fields": qc["label_dependent_features_audited"],
                      "downstream_not_produced": len(not_produced)}, sort_keys=True))


if __name__ == "__main__":
    main()
