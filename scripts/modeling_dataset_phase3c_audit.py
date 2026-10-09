"""Phase 3C entry audit; fail closed on Phase 3B landmark custody leakage."""
from __future__ import annotations

import hashlib
import json
import math
from pathlib import Path
import sys

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "scripts")]
from modeling_dataset_phase1 import read
from modeling_dataset_phase2a_discover import OUT, atomic_write
from modeling_dataset_phase2b_preflight import authority, sha

P3 = OUT.parent / "phase3"
P3B = P3 / "phase3b"
DEST = P3 / "phase3c"
BLOCKED = "STOP_LANDMARK_CUSTODY_AND_SAMPLE_SIZE"


def write_md(name, body):
    (DEST / name).write_text(body.rstrip() + "\n")


def verify_history():
    families, universes = authority()
    hashes = read(OUT / "PHASE2B_ACCEPTED_WAREHOUSE_SHA256.json")
    manifest = read(OUT / "PHASE2B_ACCEPTED_WAREHOUSE_MANIFEST.json")
    old_audit = read(P3B / "PHASE3B_REPRODUCTION_AUDIT.json")
    old_qc = read(P3B / "PHASE3B_QC_REPORT.json")
    if sha(OUT / "PHASE2B_SCOPED_ACCEPTANCE_V1.json") != hashes["acceptance_sha256"]:
        raise ValueError("Phase 2B acceptance drift")
    if sha(OUT / "PHASE2B_ACCEPTED_WAREHOUSE_MANIFEST.json") != hashes["manifest_sha256"]:
        raise ValueError("Phase 2B manifest drift")
    if manifest["file_count"] != len(manifest["files"]) or manifest["file_count"] != 15949:
        raise ValueError("Phase 2B file count drift")
    for rel, expected in manifest["files"].items():
        path = ROOT / rel
        if not path.is_file() or path.stat().st_size != expected["bytes"] or sha(path) != expected["sha256"]:
            raise ValueError("Accepted warehouse file drift: " + rel)
    for name, expected in old_audit["phase3a_artifact_sha256"].items():
        if sha(P3 / name) != expected:
            raise ValueError("Phase 3A drift: " + name)
    for name, expected in {
        "PHASE3B_PROTOCOL.md": old_qc["phase3b_protocol_sha256"],
        "PHASE3B_NONLLM_DIAGNOSTIC_RESULTS.parquet": old_qc["diagnostic_results_sha256"],
        "PHASE3B_REPRODUCTION_AUDIT.json": old_qc["reproduction_audit_sha256"],
    }.items():
        if sha(P3B / name) != expected:
            raise ValueError("Phase 3B drift: " + name)
    if old_qc["primary_finding"] != "B_CONDITIONING_SIGNAL_INCONCLUSIVE":
        raise ValueError("Historical conclusion drift")
    reserve = read(OUT.parent / "phase0/CONFIRMATORY_50_FAMILY_MANIFEST.json")
    development_ids = {f["family_id"] for f in families}
    reserve_ids = {f["alias_cluster_id"] for f in reserve["families"]}
    if len(development_ids) != 184 or len(reserve_ids) != 50 or development_ids & reserve_ids:
        raise ValueError("Development/reserve identity drift")
    if len(universes["classification"]["candidate_ids"]) != 32:
        raise ValueError("Candidate universe drift")
    return families, universes, manifest, old_qc


def main():
    families, universes, manifest, old_qc = verify_history()
    DEST.mkdir(parents=True, exist_ok=True)
    # Remove only superseded draft outputs created during this Phase 3C turn.
    for name in ("PHASE3C_FROZEN_RIDGE_DIAGNOSTIC.pkl", "PHASE3C_TRAINING_FAMILY_MANIFEST.json",
                 "PHASE3C_FROZEN_COMPONENT_SHA256_MANIFEST.json"):
        (DEST / name).unlink(missing_ok=True)
    source = ROOT / "scripts/modeling_dataset_phase2b_characterize.py"
    lines = source.read_text().splitlines()
    required = ("val=np.array", "x_train,x_val=x.iloc[train],x.iloc[val]",
                "y_train,y_val=y[train],y[val]", "landmark_score(family['task_type'],model,v,y_val,classes)",
                "wide=good.pivot_table")
    positions = {needle: [i + 1 for i, line in enumerate(lines) if needle in line] for needle in required}
    if any(not item for item in positions.values()):
        raise ValueError("Landmark implementation changed; manually re-audit")
    evidence = next((OUT / "phase2b_characterization/landmarkers").glob("*/fold_0_linear.json"))
    receipt = read(evidence)
    split = read(OUT / "SUPERVISED/CV_SPLITS/PRIMARY" /
                 (receipt["dataset_id"].replace(":", "_") + ".json"))
    if receipt["fold_manifest_sha256"] != split["fold_manifest_sha256"] or receipt["validation_rows"] <= 0:
        raise ValueError("Expected shared outer validation split not found")
    # The exploratory development estimate is the only variance evidence used.
    diagnostic = pd.read_parquet(P3B / "PHASE3B_NONLLM_DIAGNOSTIC_RESULTS.parquet")
    static = pd.read_parquet(P3 / "PHASE3A_STATIC_PORTFOLIO_RESULTS.parquet")
    a = diagnostic[(diagnostic.task_type == "BINARY") & (diagnostic.k == 3)
                   & (diagnostic.method == "RIDGE_LANDMARK_ONLY")][["family_id", "normalized_regret"]].rename(columns={"normalized_regret": "t"})
    b = static[(static.task_type == "BINARY") & (static.k == 3)
               & (static.method == "DIVERSITY_AWARE_PORTFOLIO")][["family_id", "normalized_regret"]].rename(columns={"normalized_regret": "c"})
    delta = a.merge(b, on="family_id").dropna().eval("t-c").to_numpy(dtype=float)
    sd = float(np.std(delta, ddof=1))
    observed = float(np.mean(delta))
    approx_n_observed = math.ceil(((1.96 + .8416212335729143) * sd / abs(observed)) ** 2)
    approx_n_002 = math.ceil(((1.96 + .8416212335729143) * sd / .02) ** 2)
    custody = {"schema_version": "1.0", "status": "BLOCKED_LEAKAGE_PATH_FOUND",
               "required_rule": "Landmarker labels must come only from authorized training partitions; use internal training-only validation.",
               "observed_source_sha256": sha(source), "source_lines": positions,
               "trace": ["PRIMARY outer fold defines train and val row IDs",
                         "Phase-2B characterizer reads outer val rows and labels as x_val/y_val",
                         "landmark_score uses y_val to compute a supervised loss",
                         "landmark losses are aggregated by family into LANDMARK_FEATURES.parquet",
                         "Phase-3B RIDGE_LANDMARK_ONLY consumes that table while candidate OOF outcomes use the same PRIMARY folds"],
               "example_receipt": str(evidence.relative_to(ROOT)),
               "example_fold_manifest_sha256": receipt["fold_manifest_sha256"],
               "matches_candidate_primary_split": True,
               "example_outer_validation_rows_used": receipt["validation_rows"],
               "consequence": "Exact Phase-3B landmark input is incompatible with Phase-3C training-partition-only custody. A clean replacement changes the feature-generating mechanism and must be specified before cohort enrollment.",
               "protected_science_or_sealed_50_labels_read_in_this_audit": False}
    atomic_write(DEST / "PHASE3C_LANDMARK_CUSTODY_CONTRACT.json", custody)
    generic = {"schema_version": "1.0", "status": "NOT_FROZEN_LEAKAGE_STOP", "reason": custody["consequence"]}
    atomic_write(DEST / "PHASE3C_SELECTOR_MECHANISM_SPEC.json", {**generic,
        "proposed_treatment": "RIDGE_LANDMARK_ONLY", "phase3b_algorithm_source": "scripts/modeling_dataset_phase3a.py:fit_profile_model/profile_order and scripts/modeling_dataset_phase3b.py:feature_table",
        "ridge_alpha": 20.0, "ridge_solver": "lsqr", "training_family_count": 62,
        "model_artifact_sha256": None, "mechanism_decision_required": "Define and independently validate a training-only internal landmark recipe; decide whether old development training features and labels must be recomputed."})
    atomic_write(DEST / "PHASE3C_FROZEN_BASELINE_SPEC.json", {**generic,
        "proposed_control": "DIVERSITY_AWARE_PORTFOLIO", "candidate_universe_sha256": sha(OUT.parent / "phase1/PHASE1_FINAL_SUPERVISED_CLASSIFICATION_UNIVERSE.json"),
        "candidate_count": 32, "baseline_fit_or_order_frozen": False})
    atomic_write(DEST / "PHASE3C_HYPOTHESIS_AND_ENDPOINT.json", {**generic,
        "primary_task": "BINARY_CLASSIFICATION", "treatment": "RIDGE_LANDMARK_ONLY",
        "control": "DIVERSITY_AWARE_PORTFOLIO", "endpoint": "NORMALIZED_REGRET_AT_3",
        "practical_improvement_threshold": -.02, "historical_phase3b_verdict": old_qc["primary_finding"]})
    atomic_write(DEST / "PHASE3C_DATASET_ADMISSION_POLICY.json", {**generic,
        "planned_outcome_blind_criteria": ["independent family and alias identity", "explicit source rights",
            "valid binary target", "at least five minority examples", "raw-data integrity",
            "tabular representation", "resource feasibility without model outcomes"],
        "new_family_selection_started": False})
    atomic_write(DEST / "PHASE3C_EXECUTION_PLAN.json", {**generic,
        "planned_cell_timeout_seconds": 150, "candidate_count": 32,
        "candidate_fits_performed": 0, "evaluation_execution_authorized": False})
    atomic_write(DEST / "PHASE3C_NEW_FAMILY_IDENTITY_AUDIT.json", {"schema_version": "1.0",
        "status": "NO_COHORT_SELECTED_LEAKAGE_STOP", "development_family_count": 184,
        "sealed_confirmatory_family_count": 50, "new_family_ids": [],
        "overlap_prior_development": 0, "overlap_sealed_50": 0,
        "warning": "Empty-set overlap is not an independence certificate; Stage-1/2 and Science/R6 reconciliation pending."})
    atomic_write(DEST / "PHASE3C_DEVELOPMENT_CONFIRMATION_COHORT.json", {"schema_version": "1.0",
        "status": "NOT_ENROLLED", "families": [], "enrolled_families": 0,
        "evaluable_families": 0, "censored_families": 0, "coverage_failures": 0,
        "new_candidate_fits": 0, "new_outcomes_inspected": False})
    atomic_write(DEST / "PHASE3C_EXPOSURE_MANIFEST.json", {"schema_version": "1.0",
        "status": "NO_NEW_DEVELOPMENT_EXPOSURE", "records": [],
        "future_record_type": "NEW_DEVELOPMENT_EXPOSURE", "science_r6_reconciliation": "PENDING"})
    write_md("PHASE3C_PREREGISTRATION_PROTOCOL.md", """# Phase 3C preregistration — blocked draft

Proposed binary primary treatment: `RIDGE_LANDMARK_ONLY`; control: `DIVERSITY_AWARE_PORTFOLIO`; endpoint: paired normalized regret@3; practical threshold: -0.02. The selector mechanism and protocol are **not frozen**. The Phase-3B landmark feature lineage uses PRIMARY outer validation labels, violating the requested training-partition-only custody. No enrollment or candidate execution may begin before a new mechanism specification and prospective power decision. See the custody audit and sample-size assessment. This document is a decision record, not an executable preregistration.
""")
    write_md("PHASE3C_SAMPLE_SIZE_ASSESSMENT.md", f"""# Phase 3C prospective sample-size warning

On {len(delta)} previously exposed evaluable Phase-3B binary pairs, the exploratory treatment-minus-control mean was {observed:.6f} and untrimmed family SD was {sd:.6f}. These are contaminated by the landmark custody issue and should **not** be used to justify execution. They are reported only to show that 40–60 families is not automatically sufficient.

Under a simple two-sided 5% normal approximation with 80% power and no attrition, roughly {approx_n_observed} evaluable families are needed to detect the observed exploratory gain, or {approx_n_002} to detect a true gain of 0.02 against zero. Formula: ceil(((1.96 + 0.84162) × SD / absolute effect)^2). These estimates concern a single significance contrast, not the full composite success rule; requiring point estimate <= -0.02, shuffle superiority and runtime noninferiority needs at least as much evidence. At true effect exactly -0.02, the point-estimate threshold itself is met only about half the time regardless of sample size. Recompute power after a leakage-free mechanism and variance estimate are defined.
""")
    qc = {"schema_version": "1.0", "status": BLOCKED,
          "phase0_phase1_verified": True, "accepted_warehouse_files_verified": len(manifest["files"]),
          "phase3a_artifacts_verified": True, "phase3b_artifacts_verified": True,
          "phase3b_finding_preserved": old_qc["primary_finding"],
          "selector_mechanism_frozen": False, "baseline_frozen": False,
          "preregistration_frozen": False, "new_independent_families_certified": 0,
          "prospective_sample_size_adequate": False, "new_cohort_development_exposure_recorded": 0,
          "overlap_prior_development": 0, "overlap_sealed_50": 0,
          "science_r6_reconciliation": "PENDING", "new_cohort_candidate_fits": 0,
          "new_cohort_outcomes_inspected": False, "confirmatory_50_consumed": 0,
          "qwen_training_executed": False, "phase4_started": False,
          "historical_phase0_to_phase3b_modified": False,
          "leakage_evidence_sha256": sha(DEST / "PHASE3C_LANDMARK_CUSTODY_CONTRACT.json"),
          "sample_size_from_exploratory_mean": approx_n_observed,
          "sample_size_for_true_minus_0_02": approx_n_002}
    atomic_write(DEST / "PHASE3C_QC_REPORT.json", qc)
    write_md("PHASE3C_FINAL_REPORT.md", f"""# Phase 3C entry audit and hard stop

**{BLOCKED}.** Phase 0/1 seals, all 15,949 accepted Phase-2B files, Phase-3A artifacts and Phase-3B diagnostic provenance passed integrity checks. The Phase-3B scientific verdict remains `B_CONDITIONING_SIGNAL_INCONCLUSIVE`, but its exploratory binary landmark comparison cannot be treated as leakage-controlled evidence.

The Phase-2B characterizer computes supervised landmark loss on `y_val` from the same PRIMARY outer CV folds that generate candidate OOF outcomes, then aggregates those scores into the table used by Phase-3B. A concrete receipt and matching fold-manifest hash are recorded in `PHASE3C_LANDMARK_CUSTODY_CONTRACT.json`. This violates Phase-3C's training-only landmark requirement. A replacement internal validation recipe would change the mechanism; it needs a prospective decision and clean development-only recomputation before a model artifact can be frozen.

Separately, Phase-3B's exploratory paired SD implies approximately {approx_n_observed} evaluable independent families to detect its observed gain at conventional 80% power, already above the proposed 40–60. This variance is itself affected by the custody defect, so the proper sample-size calculation must be repeated after remediation.

No new family was selected, acquired, certified or exposed. No new candidate evaluation, protected outcome inspection, Qwen training, production ranker or Phase 4 work occurred. The draft model created during entry review was removed; there is no frozen selector or preregistration. The baseline, admission and execution files are blocked decision records only. Science/R6 reconciliation remains pending.

**Decision required:** specify a training-only internal landmark mechanism and development-evidence recomputation, then reassess attainable sample size and rights-cleared independent cohort before any enrollment.

`STOP_MARKER = READY_FOR_PHASE3C_HUMAN_REVIEW`
""")
    names = ["PHASE3C_PREREGISTRATION_PROTOCOL.md", "PHASE3C_HYPOTHESIS_AND_ENDPOINT.json",
             "PHASE3C_SELECTOR_MECHANISM_SPEC.json", "PHASE3C_FROZEN_BASELINE_SPEC.json",
             "PHASE3C_LANDMARK_CUSTODY_CONTRACT.json", "PHASE3C_DATASET_ADMISSION_POLICY.json",
             "PHASE3C_NEW_FAMILY_IDENTITY_AUDIT.json", "PHASE3C_DEVELOPMENT_CONFIRMATION_COHORT.json",
             "PHASE3C_SAMPLE_SIZE_ASSESSMENT.md", "PHASE3C_EXPOSURE_MANIFEST.json",
             "PHASE3C_EXECUTION_PLAN.json", "PHASE3C_QC_REPORT.json", "PHASE3C_FINAL_REPORT.md"]
    atomic_write(DEST / "PHASE3C_SHA256_MANIFEST.json", {"schema_version": "1.0",
        "status": "AUDIT_RECORD_ONLY_NO_PROTOCOL_COMPONENT_FROZEN", "frozen_components": {},
        "audit_artifacts": {n: sha(DEST / n) for n in names},
        "phase1_classification_universe_sha256": sha(OUT.parent / "phase1/PHASE1_FINAL_SUPERVISED_CLASSIFICATION_UNIVERSE.json"),
        "phase2b_accepted_warehouse_manifest_sha256": sha(OUT / "PHASE2B_ACCEPTED_WAREHOUSE_MANIFEST.json")})
    print(json.dumps({"status": BLOCKED, "accepted_files": len(manifest["files"]),
                      "source_receipt": str(evidence.relative_to(ROOT)), "new_families": 0}, sort_keys=True))


if __name__ == "__main__":
    main()
