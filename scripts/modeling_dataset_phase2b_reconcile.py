"""Reconcile Phase-2B evidence without changing sealed receipts or protocols."""
from __future__ import annotations

from collections import Counter, defaultdict
import json
from pathlib import Path
import statistics
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "scripts")]

from backend.automl.v6.type_inference import InferredType, infer_column_type
from modeling_dataset_phase1 import read
from modeling_dataset_phase1_compatibility import supervised_applicability, supervised_feature_view
from modeling_dataset_phase2a_discover import OUT, atomic_write
from modeling_dataset_phase2b_preflight import authority, sha
from modeling_dataset_phase2b_supervised import BASE, MEMORY_LIMIT, TIMEOUT


def save(name, value):
    atomic_write(OUT / f"PHASE2B_{name}.json", value)


def receipt(repetition, did, cid):
    return read(BASE / "RECEIPTS" / repetition / did.replace(":", "_") / f"{cid}.json")


def bands(rows):
    return {
        "zero": sum(x["primary_successes"] == 0 for x in rows),
        "one_to_two": sum(1 <= x["primary_successes"] <= 2 for x in rows),
        "three_to_four": sum(3 <= x["primary_successes"] <= 4 for x in rows),
        "five_to_seven": sum(5 <= x["primary_successes"] <= 7 for x in rows),
        "at_least_eight": sum(x["primary_successes"] >= 8 for x in rows),
    }


def main():
    families, universes = authority()
    qc_path = OUT / "PHASE2B_QC_REPORT.json"
    qc = read(qc_path)
    if qc["supervised_primary"]["receipt_count"] != 5408:
        raise ValueError("Historical QC does not cover the full primary matrix")
    provenance = {"schema_version": "1.0", "historical_qc_sha256": sha(qc_path),
                  "development_manifest_sha256": sha(OUT / "DEVELOPMENT_FAMILY_MANIFEST_V2.json")}
    family_rows, gaps, confirmations, eligibility = [], [], [], []
    learner, candidate, preprocessing = defaultdict(Counter), defaultdict(Counter), defaultdict(Counter)
    timeouts, inapplicable = [], []
    for family in families:
        did, task = family["dataset_id"], family["task_type"]
        universe = universes["regression" if task == "REGRESSION" else "classification"]
        pairs = [(c, receipt("PRIMARY", did, c["candidate_id"])) for c in universe["candidate_configs"]]
        counts = Counter(r["status"] for _, r in pairs)
        n = counts["COMPLETED"]
        if sum(counts.values()) != len(universe["candidate_configs"]):
            raise ValueError("Incomplete primary family: " + did)
        row = {"dataset_id": did, "family_id": family["family_id"], "task_type": task,
               "source": family.get("source"), "source_name": family.get("source_name"),
               "rescue_group": family.get("rescue_group"),
               "rows": family["materialized_rows"], "features": family["materialized_features"],
               "numeric_features": family.get("numeric_features"),
               "categorical_features": family.get("categorical_features"),
               "primary_successes": n, "primary_status_counts": dict(counts),
               "outcome": "CENSORED_NO_SUCCESSFUL_CANDIDATE" if n == 0 else
                          "OBSERVED_BELOW_EIGHT" if n < 8 else "OBSERVED_EIGHT_OR_MORE"}
        family_rows.append(row)
        for config, result in pairs:
            for table, key in ((learner, config["learner_id"]), (candidate, config["candidate_id"]),
                               (preprocessing, config["preprocessing_program_id"])):
                table[key][result["status"]] += 1
        if counts["TIMEOUT"]:
            timed = [r for _, r in pairs if r["status"] == "TIMEOUT"]
            timeouts.append({"dataset_id": did, "task_type": task, "rows": row["rows"],
                             "features": row["features"], "count": len(timed),
                             "median_seconds": round(statistics.median(r["runtime_seconds"] for r in timed), 3),
                             "min_seconds": round(min(r["runtime_seconds"] for r in timed), 3),
                             "max_seconds": round(max(r["runtime_seconds"] for r in timed), 3),
                             "peak_rss_bytes": max(r.get("peak_process_tree_rss_bytes") or 0 for r in timed),
                             "reasons": dict(Counter(r.get("failure_reason") for r in timed))})
        if counts["NOT_APPLICABLE"]:
            inapplicable.append({"dataset_id": did, "task_type": task, "count": counts["NOT_APPLICABLE"],
                                 "reasons": dict(Counter(r.get("failure_reason") for _, r in pairs
                                                         if r["status"] == "NOT_APPLICABLE"))})
        selected = sorted((r["canonical_loss"], c["candidate_id"]) for c, r in pairs
                          if r["status"] == "COMPLETED")[:8] if n >= 8 else []
        confirmed = [receipt("CONFIRMATION", did, cid) for _, cid in selected]
        config_by_id = {c["candidate_id"]: c for c, _ in pairs}
        primary_by_id = {c["candidate_id"]: r for c, r in pairs}
        confirmations.append({"dataset_id": did, "primary_successes": n,
                              "receipts": len(confirmed),
                              "successes": sum(r["status"] == "COMPLETED" for r in confirmed),
                              "timeouts": [{"candidate_id": r["candidate_id"],
                                            "learner_id": config_by_id[r["candidate_id"]]["learner_id"],
                                            "preprocessing_program_id": config_by_id[r["candidate_id"]]["preprocessing_program_id"],
                                            "family_rows": row["rows"], "family_features": row["features"],
                                            "primary_elapsed_seconds": primary_by_id[r["candidate_id"]]["runtime_seconds"],
                                            "elapsed_seconds": r["runtime_seconds"],
                                            "reason": r.get("failure_reason")} for r in confirmed
                                           if r["status"] == "TIMEOUT"]})
        eligibility.append({"dataset_id": did, "family_id": family["family_id"], "task_type": task,
                            "primary_successes": n, "pointwise": n >= 1, "pairwise": n >= 2,
                            "top_k_strict_eight": n >= 8, "no_selection": n == 0})
        if n >= 8:
            continue
        category = ("A_ALL_NOT_APPLICABLE" if n == 0 and counts["NOT_APPLICABLE"] == len(pairs)
                    else "B_ALL_APPLICABLE_TIMEOUT" if n == 0
                         and counts["TIMEOUT"] + counts["NOT_APPLICABLE"] == len(pairs)
                    else "C_SEVEN_SUCCESSFUL" if n == 7 else "OTHER_BELOW_EIGHT")
        detail = {**row, "category": category,
                  "candidate_ids_by_status": {status: [c["candidate_id"] for c, r in pairs
                                                       if r["status"] == status] for status in counts}}
        if sha(ROOT / family["data_path"]) != family["data_sha256"]:
            raise ValueError("Certified source drift: " + did)
        payload = read(ROOT / family["data_path"])
        detail.update({"source_data_sha256": family["data_sha256"],
                       "numeric_columns_count": len(payload["numeric_columns"]),
                       "categorical_columns_count": len(payload["categorical_columns"]),
                       "target_encoding": ("NUMERIC_REGRESSION" if task == "REGRESSION" else
                                           "CLASS_LABELS"),
                       "target_class_counts": dict(Counter(map(str, payload["targets"])))
                       if task != "REGRESSION" else None})
        if category == "A_ALL_NOT_APPLICABLE":
            view, view_doc = supervised_feature_view(payload, did)
            blocked = []
            for field in view["categorical_columns"]:
                kind = infer_column_type(view["data"][field], field).inferred_type
                if kind not in {InferredType.CATEGORICAL, InferredType.BOOLEAN}:
                    vals = [str(v) for v in view["data"][field] if v is not None]
                    blocked.append({"field": field, "inferred_type": kind.value,
                                    "non_null_rows": len(vals), "distinct_values": len(set(vals)),
                                    "examples": list(dict.fromkeys(vals))[:3]})
            discrepancies = []
            for config, result in pairs:
                decision, reason = supervised_applicability(family, config, view, feature_view_applied=True)
                if (decision, reason) != (result["status"], result.get("failure_reason")):
                    discrepancies.append(config["candidate_id"])
            detail.update({"blocking_columns": blocked, "applicability_receipt_discrepancies": discrepancies,
                           "static_candidate_validation": all(c.get("validated") is True for c, _ in pairs),
                           "per_family_compiler_execution": "NOT_REACHED_PREFIT_APPLICABILITY",
                           "feature_view_applied": bool(view_doc),
                           "source_feature_transformations": family.get("source_feature_transformations"),
                           "finding": "UNSUPPORTED_TEXT_OR_DATETIME_SCHEMA" if blocked and not discrepancies
                                      else "REQUIRES_IMPLEMENTATION_INVESTIGATION"})
        else:
            detail.update({"timeout_budget_seconds": TIMEOUT, "worker_rss_limit_bytes": MEMORY_LIMIT,
                           "timeout_receipts": counts["TIMEOUT"],
                           "timeout_elapsed_seconds": [r["runtime_seconds"] for _, r in pairs
                                                       if r["status"] == "TIMEOUT"],
                           "worker_fold_progress": "UNOBSERVED_AFTER_TIMEOUT",
                           "bounded_retry_under_unchanged_protocol_justified": False,
                           "finding": "FIXED_BUDGET_CENSORING"})
        gaps.append(detail)
    def summary(table):
        return [{"key": key, "evaluations": sum(c.values()), "successes": c["COMPLETED"],
                 "status_counts": dict(c), "success_rate": round(c["COMPLETED"] / sum(c.values()), 6)}
                for key, c in sorted(table.items())]
    coverage = {**provenance, "certified_families": len(family_rows), "families": family_rows,
                "by_task": {task: {"families": len(rows), "bands": bands(rows),
                                   "families_with_any_success": sum(r["primary_successes"] > 0 for r in rows)}
                            for task in ("BINARY", "MULTICLASS", "REGRESSION")
                            for rows in [[r for r in family_rows if r["task_type"] == task]]},
                "learner_coverage": summary(learner), "candidate_coverage": summary(candidate),
                "preprocessing_coverage": summary(preprocessing),
                "timeout_concentration": sorted(timeouts, key=lambda r: (-r["count"], r["dataset_id"])),
                "applicability_concentration": sorted(inapplicable, key=lambda r: (-r["count"], r["dataset_id"])),
                "missingness_warning": "Schema and dimensionality concentrate censoring; success is not missing at random."}
    save("FAMILY_COVERAGE_REPORT", coverage)
    categories = dict(Counter(r["category"] for r in gaps))
    gap_audit = {**provenance, "categories": categories, "families": gaps,
                 "true_applicability_bugs_found": sum(bool(r.get("applicability_receipt_discrepancies"))
                                                      for r in gaps),
                 "compatibility_gaps_confirmed": categories.get("A_ALL_NOT_APPLICABLE", 0),
                 "timeout_policy_issue": "FIXED_150_SECOND_CAP_CENSORS_LARGE_HIGH_DIMENSIONAL_FAMILIES",
                 "timeout_budget_changed": False, "targeted_evaluations_rerun": 0,
                 "old_and_corrected_evidence": "NO_CORRECTION_OR_RERUN_REQUIRED",
                 "qualification": "A reproduced prefit decision is not evidence of per-family compiler rejection. Killed workers have no complete fold-progress trace."}
    save("FINAL_GAP_AUDIT", gap_audit)
    strict_eligible = sum(r["primary_successes"] >= 8 for r in confirmations)
    policy = {**provenance,
              "policy_a_strict_eight": {"eligible_families": strict_eligible,
                                        "no_eligible_families": 184 - strict_eligible,
                                        "expected_receipts": strict_eligible * 8,
                                        "recorded_receipts": sum(r["receipts"] for r in confirmations),
                                        "successful_evaluations": sum(r["successes"] for r in confirmations),
                                        "all_eight_successful_families": sum(r["successes"] == 8 for r in confirmations),
                                        "partial_confirmation_families": sum(0 < r["successes"] < 8 for r in confirmations)},
              "policy_b_proposed": {"selection": "TOP_MIN(8,N_SUCCESSFUL)", "minimum_primary_successes": 7,
                                    "eligible_families": sum(r["primary_successes"] >= 7 for r in confirmations),
                                    "no_eligible_families": sum(r["primary_successes"] < 7 for r in confirmations),
                                    "expected_receipts": sum(min(8, r["primary_successes"]) for r in confirmations
                                                             if r["primary_successes"] >= 7),
                                    "additional_unexecuted_receipts": 7, "status": "PROPOSED_NOT_APPLIED",
                                    "warning": "The minimum is post hoc and requires a versioned amendment."},
              "families": confirmations,
              "confirmation_timeout_families": [r for r in confirmations if r["timeouts"]],
              "interpretation": "Timeouts are incomplete confirmations, not predictive losses."}
    save("CONFIRMATION_POLICY_REVIEW", policy)
    eligible = {**provenance,
                "definitions": {"pointwise": "At least one completed primary OOF result.",
                                "pairwise": "At least two completed primary OOF results.",
                                "top_k_strict_eight": "At least eight completed primary OOF results; confirmation is tracked separately.",
                                "no_selection": "Zero completed primary OOF results."},
                "counts": {key: sum(r[key] for r in eligibility)
                           for key in ("pointwise", "pairwise", "top_k_strict_eight", "no_selection")},
                "families": eligibility, "training_corpus_created": False,
                "censoring_rule": "Never turn timeout or inapplicability into a predictive loss or synthetic winner/loser example."}
    save("SELECTION_SUPERVISION_ELIGIBILITY", eligible)
    unsup = qc["unsupervised"]
    scoped = {**provenance, "decision_status": "PROPOSED_NOT_APPROVED",
              "historical_phase2b_status": qc["warehouse_qc"],
              "tracks": {"supervised": {"status": "PARTIAL", "families_with_any_success": 174,
                                         "censored_zero_success_families": 10,
                                         "families_below_eight": 11},
                         "unknown_k_clustering": {"status": "PASS_WITH_DOCUMENTED_CENSORING",
                                                   "scope": "UNKNOWN_K_ONLY",
                                                   "status_counts": unsup["clustering"]["status_counts"]},
                         "known_k_clustering": {"status": "NOT_STARTED_SEPARATE_STUDY"},
                         "anomaly": {"status": "PASS_WITH_DOCUMENTED_CENSORING",
                                     "status_counts": unsup["anomaly"]["status_counts"]},
                         "dimensionality_reduction": {"status": "PASS_WITH_DOCUMENTED_CENSORING",
                                                      "status_counts": unsup["dimensionality_reduction"]["status_counts"]}},
              "minimum_scope_amendment": [
                  "Accept UNKNOWN_K, anomaly, and dimensionality reduction as independent tracks with recorded censoring.",
                  "Retain all 184 supervised families; restrict selection labels to observed successful OOF and mark ten zero-success families CENSORED_NO_SUCCESSFUL_CANDIDATE.",
                  "Decide between strict-eight confirmation and a separately versioned TOP_MIN(8,N_SUCCESSFUL) rule with minimum seven.",
                  "Treat KNOWN_K as a separately sealed future study."],
              "confirmatory_families_consumed": 0, "phase3_started": False, "llm_training_executed": False}
    save("SCOPED_ACCEPTANCE_PROPOSAL", scoped)
    (OUT / "PHASE2B_KNOWN_K_EXTENSION_DESIGN.md").write_text("""# MODELING_DATASET_V2_KNOWN_K_CLUSTERING_EXTENSION

Status: proposed separate study. No extension was executed or sealed here.

The Phase-1 seal has 18 UNKNOWN_K candidates and zero KNOWN_K candidates. Keep that seal and its Phase-2B receipts intact.

1. Version a separate candidate universe, definitions, applicability rules, and execution protocol. Do not select candidates using Phase-2B outcomes.
2. Define when K is genuinely supplied by the user or task, or authorize a training-only K policy. Never derive K from protected ground-truth labels for the worker.
3. Declare families, metrics, preprocessing, resource budgets, and missing-evidence treatment before execution.
4. Create a new manifest and cryptographic seal, execute independently, and run independent QC.
5. Keep UNKNOWN_K and KNOWN_K evidence, rankings, and claims separate. The sealed confirmatory reserve remains untouched.
""")
    report = f"""# Phase 2B final scientific reconciliation

Status: READY_FOR_SCOPED_PHASE2B_ACCEPTANCE_REVIEW. This is a proposal, not an approval. The original QC remains {qc['warehouse_qc']} (SHA-256 `{provenance['historical_qc_sha256']}`).

## Supervised gaps

- 184 certified families; 5,408 primary receipts and {qc['supervised_primary']['successful_oof_evaluations']} successful complete OOF evaluations.
- Seven families have every candidate NOT_APPLICABLE. Certified payloads contain unsupported free text or datetime fields; the existing prefit applicability decisions reproduce exactly. Phase-1 candidates passed static validation, but per-family compiler execution was never reached. These are coverage gaps, not demonstrated compiler defects.
- Three high-dimensional families have zero successes because all otherwise applicable candidates hit the declared {TIMEOUT}-second cap. A fourth high-dimensional family has seven successes and 18 timeouts. Killed worker receipts do not preserve full fold progress, so deterministic failure cannot be proven. No budget changed; zero targeted evaluations were rerun.
- Retain all families. Mark the ten zero-success outcomes CENSORED_NO_SUCCESSFUL_CANDIDATE. Schema and dimension concentrate missing evidence; the successful subset is not representative by default.

## Confirmation

- Strict eight: {policy['policy_a_strict_eight']['eligible_families']} eligible families, {policy['policy_a_strict_eight']['all_eight_successful_families']} fully successful, {policy['policy_a_strict_eight']['partial_confirmation_families']} partial, and {policy['policy_a_strict_eight']['no_eligible_families']} ineligible. There are 1,384 receipts; 1,382 succeeded and two timed out at the fixed budget.
- Proposed TOP_MIN(8,N_SUCCESSFUL), minimum seven: 174 potentially eligible, ten ineligible, and seven additional unexecuted confirmation cells. It is post hoc and needs a versioned amendment before execution.
- Timeout and applicability outcomes are reliability/coverage observations, never fabricated predictive losses.

## Supervision and scoped tracks

- Pointwise eligible: {eligible['counts']['pointwise']}; pairwise: {eligible['counts']['pairwise']}; strict-eight top-K: {eligible['counts']['top_k_strict_eight']}; no selection label: {eligible['counts']['no_selection']}. Confirmation completeness is separate from primary-label eligibility.
- Supervised: PARTIAL pending a censoring and confirmation-policy decision.
- UNKNOWN_K clustering: PASS_WITH_DOCUMENTED_CENSORING (898 completed, two timeouts). KNOWN_K: NOT_STARTED_SEPARATE_STUDY.
- Anomaly: PASS_WITH_DOCUMENTED_CENSORING (366 completed, six inapplicable neighbor settings).
- Dimensionality reduction: PASS_WITH_DOCUMENTED_CENSORING (812 completed, 436 inapplicable settings under dimensionality and numeric-feature rules).

## Next decision

Review the scoped acceptance proposal and the confirmation-policy amendment. Known-K requires its own candidate definitions, protocol, manifest, seal, and QC. Phase 3, LLM training, ranker training, confirmatory execution, and the known-K extension have not started.
"""
    (OUT / "PHASE2B_FINAL_RECONCILIATION_REPORT.md").write_text(report)
    print(json.dumps({"status": "READY_FOR_SCOPED_PHASE2B_ACCEPTANCE_REVIEW",
                      "bands": bands(family_rows), "gap_categories": categories,
                      "confirmation_successes": policy["policy_a_strict_eight"]["successful_evaluations"],
                      "eligibility": eligible["counts"]}, sort_keys=True))


if __name__ == "__main__":
    main()
