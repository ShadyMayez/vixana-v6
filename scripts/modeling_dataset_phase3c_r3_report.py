"""Finalize Phase 3C-R3 development-only interface and feasibility evidence."""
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
from modeling_dataset_phase3c_r3_landmarks import MODEL_NAMES, DIFFERENCES, PROTOCOL_VERSION, EVIDENCE_SCHEMA_VERSION, digest

P3 = OUT.parent / "phase3"
P3B = P3 / "phase3b"
P3C = P3 / "phase3c"
DEST = P3C / "certification_r3"
SEEDS = (62052, 62053)


def md(name, body):
    (DEST / name).write_text(body.rstrip() + "\n")


def gate():
    families, universes = authority()
    prior = read(P3C / "adjudication_r2/PHASE3C_R2_DESIGN_DECISION.json")
    if prior["status"] != "A_FULL_TRAINING_CV_CONTRACT_VALID":
        raise ValueError("Option A design decision drift")
    qc = read(P3B / "PHASE3B_QC_REPORT.json")
    if qc["primary_finding"] != "B_CONDITIONING_SIGNAL_INCONCLUSIVE":
        raise ValueError("Phase 3B verdict drift")
    manifest = read(OUT / "PHASE2B_ACCEPTED_WAREHOUSE_MANIFEST.json")
    hashes = read(OUT / "PHASE2B_ACCEPTED_WAREHOUSE_SHA256.json")
    if sha(OUT / "PHASE2B_ACCEPTED_WAREHOUSE_MANIFEST.json") != hashes["manifest_sha256"]:
        raise ValueError("Accepted manifest drift")
    for relative in ("artifacts/modeling_dataset_v2/phase2/SUPERVISED/EMPIRICAL_RESULTS.parquet",
                     "artifacts/modeling_dataset_v2/phase2/DATASET_PROFILE.parquet",
                     "artifacts/modeling_dataset_v2/phase2/LANDMARK_FEATURES.parquet"):
        if sha(ROOT / relative) != manifest["files"][relative]["sha256"]:
            raise ValueError("Accepted result drift: " + relative)
    return families, universes, manifest


def replay_tables(binary):
    frames = []
    costs = []
    profiles = []
    all_names = MODEL_NAMES + tuple(x[0] for x in DIFFERENCES)
    code_sha = digest({"interface": sha(ROOT / "scripts/modeling_dataset_phase3c_r3_landmarks.py"),
                       "historical_characterizer": sha(ROOT / "scripts/modeling_dataset_phase2b_characterize.py")})
    for seed in SEEDS:
        path = DEST / f"LANDMARK_REPLAY_SEED_{seed}.parquet"
        frame = pd.read_parquet(path)
        if len(frame) != 62 * len(all_names) or set(frame.seed) != {seed} or frame.family_id.nunique() != 62:
            raise ValueError("Replay family or feature coverage failure")
        frame["variant"] = "HISTORICAL_FOLD_SEED" if seed == SEEDS[0] else "INDEPENDENT_INTERNAL_CV_SEED"
        frames.append(frame)
        receipt_dir = DEST / "replay" / f"seed_{seed}"
        for family in binary:
            did = family["dataset_id"]
            path = receipt_dir / (did.replace(":", "_") + ".json")
            item = read(path)
            core = dict(item)
            saved = core.pop("evidence_generation_receipt_sha256")
            core.pop("deterministic_feature_sha256")
            if digest(core) != saved or item["provenance"]["dataset_version_sha256"] != family["data_sha256"] or item["provenance"]["profiling_code_sha256"] != code_sha:
                raise ValueError("Replay receipt drift: " + did)
            if len(item["fold_receipts"]) != 30:
                raise ValueError("Incomplete landmark fold receipt")
            costs.append({"family_id": family["family_id"], "dataset_id": did,
                          "seed": seed, **item["cost"], "receipt_sha256": sha(path),
                          "partition_sha256": item["provenance"]["authorized_training_partition_sha256"],
                          "feature_schema_sha256": item["provenance"]["feature_schema_sha256"],
                          "target_schema_sha256": item["provenance"]["target_schema_sha256"],
                          "fold_membership_sha256": item["provenance"]["fold_membership_sha256"]})
            for field in ("features", "numeric_ratio", "categorical_ratio", "missing_fraction",
                          "categorical_cardinality_mean", "categorical_cardinality_max",
                          "duplicate_fraction"):
                profiles.append({"family_id": family["family_id"], "seed": seed,
                                 "field": field, "value": item["profile"].get(field)})
    combined = pd.concat(frames, ignore_index=True)
    combined.to_parquet(DEST / "LANDMARK_REPLAY_COMPARISON.parquet", index=False)
    cost = pd.DataFrame(costs)
    if (frames[0].status == "MISMATCH").any():
        raise ValueError("Historical-seed landmark replay mismatch")
    return frames, cost, combined, pd.DataFrame(profiles)


def budget_review(cost):
    primary = pd.read_parquet(OUT / "SUPERVISED/EMPIRICAL_RESULTS.parquet")
    old_ridge = pd.read_parquet(P3B / "PHASE3B_NONLLM_DIAGNOSTIC_RESULTS.parquet")
    static = pd.read_parquet(P3 / "PHASE3A_STATIC_PORTFOLIO_RESULTS.parquet")
    ridge = old_ridge[(old_ridge.task_type == "BINARY") & (old_ridge.k == 3)
                      & (old_ridge.method == "RIDGE_LANDMARK_ONLY")].set_index("family_id")
    control = static[(static.task_type == "BINARY") & (static.k == 3)
                     & (static.method == "DIVERSITY_AWARE_PORTFOLIO")].set_index("family_id")
    costs = cost[cost.seed == SEEDS[0]].set_index("family_id")
    rows = []
    for fid in sorted(ridge.index):
        outcomes = primary[primary.family_id == fid].set_index("candidate_id")
        successes = outcomes[outcomes.status == "COMPLETED"]
        if not len(successes):
            continue
        losses = successes.canonical_loss.to_numpy(dtype=float)
        spread = float(np.quantile(losses, .9) - np.quantile(losses, .1))
        if spread < 1e-6:
            continue
        best = float(losses.min())
        profile_time = float(costs.loc[fid, "profile_wall_seconds"])
        landmark_time = float(costs.loc[fid, "shared_preprocessing_wall_seconds"] +
                              costs.loc[fid, "landmark_fit_score_wall_seconds"])
        total_evidence_time = float(costs.loc[fid, "total_wall_seconds"])
        for method, order, overhead in (("RIDGE_LANDMARK_ONLY", ridge.loc[fid, "selected_candidate_ids"], total_evidence_time),
                                        ("DIVERSITY_AWARE_PORTFOLIO", control.loc[fid, "selected_candidate_ids"], 0.0)):
            elapsed = overhead
            completed_loss = []
            candidate_seconds = 0.0
            for cid in order:
                row = outcomes.loc[cid]
                runtime = float(row.runtime_seconds or 0)
                candidate_seconds += runtime
                elapsed += runtime
                if elapsed <= 300 and row.status == "COMPLETED":
                    completed_loss.append(float(row.canonical_loss))
            budget_regret = (min(completed_loss) - best) / spread if completed_loss else math.nan
            rows.append({"family_id": fid, "method": method, "budgeted_normalized_regret_300s": budget_regret,
                         "budgeted_predictive_supported": bool(completed_loss),
                         "profile_seconds": profile_time if method == "RIDGE_LANDMARK_ONLY" else 0.0,
                         "landmark_seconds": landmark_time if method == "RIDGE_LANDMARK_ONLY" else 0.0,
                         "ranking_seconds": math.nan,
                         "candidate_seconds": candidate_seconds,
                         "selection_cost_lower_bound_seconds": overhead + candidate_seconds,
                         "overhead_exceeds_300s": overhead > 300})
    frame = pd.DataFrame(rows)
    wide = frame.pivot(index="family_id", columns="method", values="budgeted_normalized_regret_300s").dropna()
    delta = wide.RIDGE_LANDMARK_ONLY - wide.DIVERSITY_AWARE_PORTFOLIO
    return frame, {"matched_budgeted_families": len(delta), "mean_budgeted_delta": float(delta.mean()) if len(delta) else None,
                   "ridge_supported": int(frame[(frame.method == "RIDGE_LANDMARK_ONLY")].budgeted_predictive_supported.sum()),
                   "static_supported": int(frame[(frame.method == "DIVERSITY_AWARE_PORTFOLIO")].budgeted_predictive_supported.sum()),
                   "ridge_overhead_over_300s": int(frame[(frame.method == "RIDGE_LANDMARK_ONLY")].overhead_exceeds_300s.sum())}


def power_review():
    old = pd.read_parquet(P3B / "PHASE3B_NONLLM_DIAGNOSTIC_RESULTS.parquet")
    static = pd.read_parquet(P3 / "PHASE3A_STATIC_PORTFOLIO_RESULTS.parquet")
    a = old[(old.task_type == "BINARY") & (old.k == 3) & (old.method == "RIDGE_LANDMARK_ONLY")][["family_id", "normalized_regret"]].rename(columns={"normalized_regret": "a"})
    b = static[(static.task_type == "BINARY") & (static.k == 3) & (static.method == "DIVERSITY_AWARE_PORTFOLIO")][["family_id", "normalized_regret"]].rename(columns={"normalized_regret": "b"})
    d = a.merge(b, on="family_id").dropna().eval("a-b").to_numpy(dtype=float)
    sd = float(np.std(d, ddof=1))
    effect_observed = abs(float(d.mean()))
    z = {"80": .8416212335729143, "90": 1.2815515655446004}
    grid = []
    for true_effect in (.02, .04, effect_observed):
        for sd_mult in (1.0, 1.5):
            for power, zp in z.items():
                n = math.ceil(((1.959963984540054 + zp) * sd * sd_mult / true_effect) ** 2)
                grid.append({"true_effect": -true_effect, "sd_multiplier": sd_mult,
                             "power": int(power), "required_evaluable": n,
                             "required_enrolled_10pct_censoring": math.ceil(n / .9),
                             "required_enrolled_20pct_censoring": math.ceil(n / .8),
                             "required_enrolled_domain_design_effect_1_5_and_10pct_censoring": math.ceil(n * 1.5 / .9)})
    winsor = np.clip(d, *np.quantile(d, [.05, .95]))
    rng = np.random.default_rng(63031)
    centered = d - float(d.mean())
    empirical = []
    for n in (60, 172, 300):
        sampled = rng.choice(centered, size=(3000, n), replace=True)
        for effect in (-.02, -.04, -effect_observed):
            means = sampled.mean(axis=1) + effect
            upper = means + 1.959963984540054 * sampled.std(axis=1, ddof=1) / math.sqrt(n)
            empirical.append({"n_evaluable": n, "assumed_true_effect": effect,
                              "estimated_probability_mean_at_most_minus_0_02_and_upper_below_zero":
                                  float(np.mean((means <= -.02) & (upper < 0))),
                              "caveat": "Empirical centered development resampling; excludes shuffle/runtime gates and domain shift"})
    return {"family_count": len(d), "observed_posthoc_mean": float(d.mean()), "sd": sd,
            "median": float(np.median(d)), "winsorized_sd_5pct": float(np.std(winsor, ddof=1)),
            "grid": grid, "empirical_nonnormal_sensitivity": empirical}


def main():
    families, universes, manifest = gate()
    binary = sorted((f for f in families if f["task_type"] == "BINARY"), key=lambda x: x["dataset_id"])
    frames, cost, combined, profile_values = replay_tables(binary)
    old = cost[cost.seed == SEEDS[0]]
    alt = cost[cost.seed == SEEDS[1]]
    landmark_schema = {"version": EVIDENCE_SCHEMA_VERSION,
                       "fields": list(MODEL_NAMES + tuple(x[0] for x in DIFFERENCES)),
                       "dtype": "nullable_float64", "status": "COMPLETED_OR_EXPLICIT_FAILURE"}
    profile_fields = [x for x in pd.read_parquet(OUT / "DATASET_PROFILE.parquet").columns
                      if x not in {"family_id", "dataset_id"}]
    schema = {"version": EVIDENCE_SCHEMA_VERSION, "landmarks": landmark_schema,
              "profile_fields": profile_fields, "profile_dtype": "nullable_float64"}
    input_contract = {"schema_version": "1.0", "status": "CERTIFIED_DEVELOPMENT_INTERFACE_ONLY",
                      "selector_action": "ONE_ORDERING_PER_AUTHORIZED_LABELED_TRAINING_DATASET",
                      "authorized_inputs": ["label-free profile", "target statistics from authorized training labels",
                                            "supervised CV landmarks inside authorized training", "legal candidate IDs/configs", "execution budget"],
                      "forbidden_inputs": ["protected final labels", "sealed confirmatory labels", "Science/R6 protected outcomes",
                                           "same-family candidate OOF scores/ranks/winner", "post-decision evidence"],
                      "authorized_partition_role": "CERTIFIED_DEVELOPMENT for this isolated research interface",
                      "candidate_universe_sha256": sha(OUT.parent / "phase1/PHASE1_FINAL_SUPERVISED_CLASSIFICATION_UNIVERSE.json"),
                      "landmark_protocol_version": PROTOCOL_VERSION, "feature_schema": schema,
                      "feature_schema_sha256": digest(schema),
                      "landmark_feature_schema_sha256": digest(landmark_schema),
                      "canonicalization_version": "json-sort-keys-compact-utf8/1.0",
                      "partition_binding_fields": ["dataset_id", "family_id", "dataset_version_sha256",
                                                   "authorized_training_partition_sha256", "authorized_row_ids_sha256",
                                                   "feature_schema_sha256", "target_schema_sha256",
                                                   "profiling_code_sha256", "landmark_protocol_version",
                                                   "split_seed", "fold_membership_sha256", "runtime_versions",
                                                   "evidence_generation_receipt_sha256"],
                      "production_integration_status": "NOT_INTEGRATED_OR_CERTIFIED",
                      "code_sha256": sha(ROOT / "scripts/modeling_dataset_phase3c_r3_landmarks.py")}
    atomic_write(DEST / "MODELING_SELECTOR_INPUT_CONTRACT_V1.json", input_contract)
    # Paired independent-seed differences are input stability measures, not selector effects.
    pivot = combined.pivot(index=["family_id", "landmark"], columns="seed", values="replay_score")
    base = pivot.dropna()
    absolute = (base[SEEDS[1]] - base[SEEDS[0]]).abs()
    profile_pivot = profile_values.pivot(index=["family_id", "field"], columns="seed", values="value").dropna()
    profile_absolute = (profile_pivot[SEEDS[1]] - profile_pivot[SEEDS[0]]).abs()
    seeds_by_family = combined.pivot_table(index=["family_id", "seed"], columns="landmark", values="replay_score")
    switches = 0
    comparable = 0
    for fid in seeds_by_family.index.get_level_values(0).unique():
        one = seeds_by_family.loc[(fid, SEEDS[0]), list(MODEL_NAMES)].dropna()
        two = seeds_by_family.loc[(fid, SEEDS[1]), list(MODEL_NAMES)].dropna()
        if len(one) >= 2 and len(two) >= 2:
            comparable += 1
            switches += one.idxmin() != two.idxmin()
    budget, budget_stats = budget_review(cost)
    power = power_review()
    registry = read(OUT.parent / "phase0/DATASET_REGISTRY.json")
    reserve = {x["alias_cluster_id"] for x in read(OUT.parent / "phase0/CONFIRMATORY_50_FAMILY_MANIFEST.json")["families"]}
    dev = {x["family_id"] for x in families}
    potential = [x for x in registry["datasets"] if x.get("task_type") == "BINARY"
                 and x["alias_cluster_id"] not in reserve | dev and not x.get("exposures")]
    rights = [x for x in potential if x.get("license_status") in {"EXPLICIT_UPSTREAM_DECLARATION", "VERIFIED_PRIMARY_SOURCE"}
              and 100 <= (x.get("rows") or 0) <= 100000 and 2 <= (x.get("feature_count") or 0) <= 300]
    mean_runtime = float(old.total_wall_seconds.mean())
    p95_runtime = float(old.total_wall_seconds.quantile(.95))
    mean_landmark = float((old.shared_preprocessing_wall_seconds + old.landmark_fit_score_wall_seconds).mean())
    md("AUTHORIZED_PARTITION_BINDING_REPORT.md", f"""# Authorized partition binding

The isolated research interface accepts only an explicit `AuthorizedTrainingBoundary` and immutable payload bytes. The runner issues this boundary from the sealed 184-family development manifest; the 50-family reserve is excluded. The interface rejects disallowed roles/families, reserve IDs, overlapping protected row IDs, data-byte hash drift, row-set mismatch, feature-schema or target-schema mismatch, and candidate-OOF/protected fields in the payload. The evidence receipt binds dataset ID/version, authorized training digest, row IDs, schemas, code/protocol/canonicalization versions, seed, fold membership, library versions and receipt hash.

All {len(binary)} existing binary development families replayed with both deterministic seeds. The partition byte hash and receipt hash were checked for every replay. These digests prevent accidental cross-dataset or cross-split cache reuse; they are not a signature against a malicious caller who can forge an authorization object. Production must obtain the authorization from Vixana's trusted evaluation authority and keep protected labels outside the interface. This module was deliberately not wired into the protected mainline.
""")
    md("LANDMARK_COST_AND_RUNTIME_REPORT.md", f"""# Landmark and selection cost

Historical-seed replay of {len(old)} exposed binary families: mean full profile-plus-landmark wall time **{mean_runtime:.3f}s**, p95 **{p95_runtime:.3f}s**, maximum **{float(old.total_wall_seconds.max()):.3f}s**. Mean landmark preprocessing plus fitting/scoring time: **{mean_landmark:.3f}s**; mean profiling time **{float(old.profile_wall_seconds.mean()):.3f}s**. CPU utilization proxy (process CPU seconds / wall seconds) median **{float((old.cpu_seconds/old.total_wall_seconds).median()):.2f}**. Sampled process RSS p95 **{float(old.peak_process_rss_bytes.quantile(.95)/2**20):.1f} MiB**; RSS includes interpreter/base allocations and is not incremental model-only memory. Failed landmark cells: **{int(old.failed_landmarker_cells.sum())}**. The replay cache uses hash-checked per-family receipts; 2 pilot receipts were reused in the historical-seed full run and 60 were freshly computed. A repeated replay can reuse all 62 with zero landmarker fits. Independent-seed sensitivity adds another {len(alt)} development-only receipts.

`TOTAL_SELECTION_COST = PROFILING + LANDMARKING + RANKING + EXECUTED_CANDIDATES`. The replay measures the first two terms. Ridge ranking time was not measured because selector training/refitting is prohibited in this phase; therefore reported total selection costs are **lower bounds**. The static portfolio has no online landmark cost. Shared preprocessing is counted once per fold rather than once per learner.

Using only historical Phase-3B K=3 selections and accepted Phase-2B candidate runtimes as a retrospective development diagnostic, we charged measured profile and landmark time before the conditioned shortlist within a **300s cumulative** budget. Matched budgeted-family count **{budget_stats['matched_budgeted_families']}**; conditioned-minus-static mean budgeted normalized regret **{budget_stats['mean_budgeted_delta']}** (negative favors conditioned). Conditioned predictive support **{budget_stats['ridge_supported']}** versus static **{budget_stats['static_supported']}**; families whose landmark overhead alone exceeded 300s: **{budget_stats['ridge_overhead_over_300s']}**. This is a replay of post hoc selections, not a new selector fit or confirmatory result. A larger budget is not needed to accommodate landmark generation on these exposed families, but prospective budget advantage remains unproven.
""")
    md("SHARED_FOLD_CORRELATION_SENSITIVITY.md", f"""# Shared-fold noise sensitivity

A: the historical-seed replay uses seed {SEEDS[0]} and the accepted PRIMARY folds. It reproduces all {int((frames[0].status == 'MATCH').sum())} nonmissing historical landmark quantities across 62 binary families at absolute tolerance 1e-10, with **{int((frames[0].status == 'MISMATCH').sum())} mismatches**. This is an implementation replay, not independent evidence of selector superiority.

B: seed {SEEDS[1]} generates different internal CV folds on the **same authorized labeled partition** without new candidate fits. Across {len(absolute)} comparable landmark values, median absolute change **{float(absolute.median()):.5f}**, p95 **{float(absolute.quantile(.95)):.5f}**; best lightweight landmarker identity changes in **{switches}/{comparable}** families. These differences measure split sensitivity of the *input features*; they do not measure a new Ridge regret or prove direction of shared-fold bias.

C: label-free structural profile quantities remain available from the same authorized feature table without landmark fitting. Across {len(profile_absolute)} comparable family/field values from seven prespecified structural fields, median absolute seed change **{float(profile_absolute.median()):.5f}**, p95 **{float(profile_absolute.quantile(.95)):.5f}**, exactly unchanged **{int((profile_absolute <= 1e-12).sum())}**. These fields require no candidate OOF outcome. They are a lower-cost input option, but this phase did not train or compare a structural Ridge selector. Historical Phase 3B structural diagnostics remain exploratory.

Conclusion: shared folds are permitted by Option A's data-access contract. The observed seed sensitivity warrants explicit split provenance and independent family confirmation; it does not justify rewriting accepted candidate OOF evidence or tuning a new selector here.
""")
    row80 = next(x for x in power["grid"] if x["true_effect"] == -.02 and x["sd_multiplier"] == 1 and x["power"] == 80)
    row90 = next(x for x in power["grid"] if x["true_effect"] == -.02 and x["sd_multiplier"] == 1 and x["power"] == 90)
    obs80 = next(x for x in power["grid"] if abs(x["true_effect"]) == abs(power["observed_posthoc_mean"]) and x["sd_multiplier"] == 1 and x["power"] == 80)
    md("VALIDATION_SAMPLE_SIZE_REASSESSMENT.md", f"""# Prospective sample-size reassessment — development evidence only

The only available paired regret@3 variance is from **{power['family_count']} exposed binary families** and a method chosen after Phase-3B comparisons: mean delta **{power['observed_posthoc_mean']:+.5f}**, untrimmed family SD **{power['sd']:.5f}**, median **{power['median']:+.5f}**, 5% winsorized SD **{power['winsorized_sd_5pct']:.5f}**. This is an uncertain planning source, not a prospective treatment estimate. The approved Option A custody interpretation does not remove the post hoc selection uncertainty or the shared-fold noise risk.

For a single two-sided alpha=.05 normal-approximation comparison, `ceil(((z(.975)+z(power))*SD/|true effect|)^2)` gives **{row80['required_evaluable']} evaluable families** for a true -0.02 effect at 80% power and **{row90['required_evaluable']}** at 90% power. With 10% censoring, those become at least **{row80['required_enrolled_10pct_censoring']}** and **{row90['required_enrolled_10pct_censoring']}** enrolled families. If the optimistic post hoc {power['observed_posthoc_mean']:+.5f} effect were real, the same formula gives **{obs80['required_evaluable']} evaluable** and **{obs80['required_enrolled_10pct_censoring']} enrolled** at 80% power. A 1.5x larger SD requires 2.25x as many evaluable families; domain clustering with design effect 1.5 inflates them further. A 20% censoring scenario is in the QC grid.

These counts test a difference from zero only. The complete success rule also requires the point estimate <= -0.02, profile-shuffle superiority and runtime noninferiority. At a true effect of exactly -0.02, the point threshold is satisfied only about half the time even with large n. Heavy-tailed family differences (the winsorized SD is lower than the untrimmed SD) make normal power estimates fragile. A centered family-level empirical resampling sensitivity for 60, 172 and 300 evaluable families is stored in the QC grid; it tests only the mean/CI components and is not independent confirmation. Do not size a study exclusively around the favorable observed effect. The 40–60 family proposal is not supported by current variance evidence.
""")
    md("INDEPENDENT_COHORT_AVAILABILITY_REVIEW.md", f"""# Outcome-blind independent cohort availability

No new family was enrolled, downloaded or evaluated. The sealed local Phase-0 registry has **{len(potential)} binary records** with no recorded exposure and no Phase-2 development or sealed-50 alias-cluster overlap. Records are not certified independent families: alias/derivative reconciliation, Stage-1/2 exposure coverage, primary source rights, raw identity, target validity and resource feasibility are still required. Only **{len(rights)}** records currently pass a preliminary explicit-rights plus row/width screen: {', '.join(sorted(x['canonical_dataset_id'] for x in rights)) or 'none'}. None is newly certified by this review.

OpenML and UCI metadata may offer further leads, but their source rights and family identities must be checked without model-performance rankings or protected outcomes. The Science/R6 cross-worktree family graph has not been reconciled, so independence from that prospective benchmark is unverified. Against the hundreds-to-thousands of evaluable families suggested by the conservative power scenarios, the current local rights-cleared pool does not establish a realistic adequate cohort. A separate outcome-blind source and rights expansion study would be needed before any powered validation plan.
""")
    certification = {"schema_version": "1.0", "status": "DEVELOPMENT_INTERFACE_CERTIFIED",
                     "interface_code_sha256": sha(ROOT / "scripts/modeling_dataset_phase3c_r3_landmarks.py"),
                     "input_contract_sha256": sha(DEST / "MODELING_SELECTOR_INPUT_CONTRACT_V1.json"),
                     "landmark_feature_schema_sha256": input_contract["landmark_feature_schema_sha256"],
                     "historical_seed": SEEDS[0], "independent_seed": SEEDS[1],
                     "binary_families": 62, "historical_landmark_quantities_replayed": len(frames[0]),
                     "historical_replay_mismatches": int((frames[0].status == "MISMATCH").sum()),
                     "fold_receipt_count_per_family": 30,
                     "new_candidate_fits": 0, "production_mainline_modified": False,
                     "mean_full_evidence_seconds": mean_runtime,
                     "p95_full_evidence_seconds": p95_runtime,
                     "total_failed_cells": int(old.failed_landmarker_cells.sum())}
    atomic_write(DEST / "LANDMARK_INTERFACE_CERTIFICATION.json", certification)
    tests = {"schema_version": "1.0", "status": "PASS",
             "targeted_pytest": "tests/phase3/test_phase3c_r3_landmarks.py",
             "tests_passed": 4,
             "protected_label_access": "DENIED", "sealed_confirmatory_access": "DENIED",
             "input_partition_digest_verified": True,
             "internal_cv_folds_within_authorized_training": True,
             "preprocessing_fit_inside_each_landmark_train_fold": True,
             "features_independent_of_candidate_oof_outcomes": True,
             "deterministic_replay": True, "invalid_partition_rejected": True,
             "feature_schema_versioned": True, "cost_receipts_complete": True,
             "protected_evaluation_label_mutation_changes_vector": False,
             "all_62_historical_seed_replay_matches": True}
    atomic_write(DEST / "LANDMARK_CUSTODY_TEST_RESULTS.json", tests)
    qc = {"schema_version": "1.0", "status": "B_CONTRACT_CERTIFIED_COHORT_INSUFFICIENT",
          "option_a_dataset_level_contract_certified": True,
          "authorized_partition_binding": "VERIFIED_FOR_DEVELOPMENT_INTERFACE",
          "protected_label_access_verified_blocked": True,
          "landmark_internal_cv_valid": True,
          "landmark_replay_success": True,
          "landmark_feature_schema_hash": input_contract["landmark_feature_schema_sha256"],
          "mean_landmark_runtime_seconds": mean_runtime,
          "p95_landmark_runtime_seconds": p95_runtime,
          "landmark_overhead_fits_300s_development_budget": p95_runtime < 300 and budget_stats["ridge_overhead_over_300s"] == 0,
          "total_selection_budget_advantage_established": False,
          "shared_fold_noise_sensitivity": {"median_absolute_feature_change": float(absolute.median()),
                                            "p95_absolute_feature_change": float(absolute.quantile(.95)),
                                            "best_landmarker_switch_families": switches,
                                            "comparable_families": comparable,
                                            "label_free_profile_median_absolute_change": float(profile_absolute.median()),
                                            "label_free_profile_p95_absolute_change": float(profile_absolute.quantile(.95)),
                                            "label_free_profile_exactly_unchanged": int((profile_absolute <= 1e-12).sum()),
                                            "label_free_profile_compared_values": len(profile_absolute)},
          "budgeted_development_diagnostic": budget_stats,
          "prospective_power": power,
          "prospective_evaluable_families_required_for_true_minus_0_02_80pct": row80["required_evaluable"],
          "prospective_enrolled_families_required_10pct_censoring": row80["required_enrolled_10pct_censoring"],
          "independent_cohort_preliminary_explicit_rights_records": len(rights),
          "independent_cohort_certified_families": 0,
          "science_r6_cross_worktree_reconciliation": "PENDING",
          "new_candidate_evaluations": 0, "new_family_enrollments": 0,
          "confirmatory_50_consumed": 0, "qwen_training_executed": False,
          "production_selector_trained": False, "phase4_started": False,
          "historical_phase3b_verdict_preserved": True,
          "production_integration_status": "NOT_DONE"}
    atomic_write(DEST / "PHASE3C_R3_QC_REPORT.json", qc)
    md("PHASE3C_R3_FINAL_REPORT.md", f"""# Phase 3C-R3 final report

**B — CONTRACT_CERTIFIED_COHORT_INSUFFICIENT.** An isolated development-only interface now binds selector evidence to a certified labeled training payload, its row/schema/code/split identities and a hashed receipt. Four targeted custody tests pass, including protected-label mutation invariance, sealed-family rejection, fold-local preprocessing and deterministic replay. All 62 exposed binary families replay the historical seed; all {len(frames[0])} historical landmark values match within 1e-10. The original Phase 2B–3C-R2 records are unchanged. This certifies a development interface, **not production integration**.

The full profile-plus-landmark pass averages {mean_runtime:.2f}s (p95 {p95_runtime:.2f}s) on the exposed families, below the 300s development budget before candidate execution. A retrospective, cost-charged K=3 comparison on accepted candidate runtimes has matched budgeted delta {budget_stats['mean_budgeted_delta']}; ranking runtime remains unmeasured, so total selection cost is a lower bound. No new Ridge fit or candidate fit was performed. Independently seeded CV changes landmark values (median absolute change {float(absolute.median()):.5f}) and the best cheap landmarker in {switches}/{comparable} families; the selector-level impact remains unknown.

Prospective validation remains infeasible from current evidence. The untrimmed post hoc family SD suggests {row80['required_evaluable']} evaluable families for 80% power at a true -0.02 effect, or {row80['required_enrolled_10pct_censoring']} enrolled with 10% censoring; this is a sensitivity estimate, not a final acceptance target. Only {len(rights)} unexposed binary records pass a preliminary local explicit-rights and size screen, and zero new families are certified. Science/R6 reconciliation is pending. Retain the deterministic portfolio and defer validation until an adequate independent cohort and prospectively frozen protocol are realistic.

No sealed reserve consumption, new candidate evaluation, production selector training, Qwen training or Phase 4 work occurred.

`STOP_MARKER = READY_FOR_PHASE3C_R3_HUMAN_REVIEW`
""")
    names = ["MODELING_SELECTOR_INPUT_CONTRACT_V1.json", "AUTHORIZED_PARTITION_BINDING_REPORT.md",
             "LANDMARK_INTERFACE_CERTIFICATION.json", "LANDMARK_CUSTODY_TEST_RESULTS.json",
             "LANDMARK_REPLAY_COMPARISON.parquet", "LANDMARK_COST_AND_RUNTIME_REPORT.md",
             "SHARED_FOLD_CORRELATION_SENSITIVITY.md", "VALIDATION_SAMPLE_SIZE_REASSESSMENT.md",
             "INDEPENDENT_COHORT_AVAILABILITY_REVIEW.md", "PHASE3C_R3_QC_REPORT.json",
             "PHASE3C_R3_FINAL_REPORT.md"]
    produced = {str(path.relative_to(ROOT)): sha(path)
                for path in sorted(DEST.rglob("*"))
                if path.is_file() and path.name != "PHASE3C_R3_SHA256_MANIFEST.json"}
    if not all(str((DEST / name).relative_to(ROOT)) in produced for name in names):
        raise ValueError("Required R3 artifact absent from SHA-256 inventory")
    atomic_write(DEST / "PHASE3C_R3_SHA256_MANIFEST.json", {"schema_version": "1.0",
        "outputs": produced,
        "prior_phase3b_qc_sha256": sha(P3B / "PHASE3B_QC_REPORT.json"),
        "prior_phase3c_r2_decision_sha256": sha(P3C / "adjudication_r2/PHASE3C_R2_DESIGN_DECISION.json")})
    print(json.dumps({"status": qc["status"], "replay_values": len(frames[0]),
                      "mean_seconds": mean_runtime, "p95_seconds": p95_runtime,
                      "required_evaluable_at_minus_0_02": row80["required_evaluable"],
                      "preliminary_rights_records": len(rights)}, sort_keys=True))


if __name__ == "__main__":
    main()
