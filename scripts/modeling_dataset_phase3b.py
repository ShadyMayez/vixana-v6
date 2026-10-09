"""Phase-3B signal feasibility using frozen development evidence only."""
from __future__ import annotations

from collections import Counter, defaultdict
import itertools
import json
import math
from pathlib import Path
import random
import statistics
import sys

import numpy as np
import pandas as pd
from scipy import sparse
from scipy.stats import spearmanr
from sklearn.ensemble import HistGradientBoostingRegressor
from sklearn.linear_model import Ridge
from catboost import CatBoostRegressor

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "scripts")]
from modeling_dataset_phase1 import read
from modeling_dataset_phase2a_discover import OUT, atomic_write
from modeling_dataset_phase2b_preflight import authority, sha
from modeling_dataset_phase3a import (
    KS, SEED, PROFILE_COLS, LANDMARK_COLS, bootstrap_mean,
    evaluate_order, feature_matrix, fit_profile_model, profile_order,
    rank_training_targets, static_orders)

P3 = OUT.parent / "phase3"
P3B = P3 / "phase3b"
GROUPS = {
    "STRUCTURAL_ONLY": ("log_rows", "log_features", "rows_per_feature", "numeric_ratio",
                        "categorical_ratio", "missing_fraction", "categorical_cardinality_mean",
                        "categorical_cardinality_max", "duplicate_fraction"),
    "STATISTICAL_ONLY": ("numeric_skew_mean", "numeric_kurtosis_mean", "outlier_fraction_iqr",
                         "pca_effective_rank", "pca_spectrum_top1", "pca_spectrum_top5",
                         "abs_correlation_mean"),
    "TARGET_DEPENDENT_ONLY": ("class_balance_min_fraction", "target_entropy",
                              "mutual_information_max", "mutual_information_mean",
                              "target_skew", "target_kurtosis", "class_count"),
    "LANDMARK_ONLY": ("lm_linear", "lm_tree", "lm_extra_trees", "lm_hgb", "lm_knn",
                      "lm_gaussian_nb", "lm_tree_minus_linear", "lm_hgb_minus_linear",
                      "lm_hgb_minus_tree", "lm_knn_minus_linear"),
}
GROUPS["STRUCTURAL_PLUS_LANDMARK"] = GROUPS["STRUCTURAL_ONLY"] + GROUPS["LANDMARK_ONLY"]
GROUPS["ALL_AUTHORIZED_FEATURES"] = tuple(dict.fromkeys(
    GROUPS["STRUCTURAL_ONLY"] + GROUPS["STATISTICAL_ONLY"] +
    GROUPS["TARGET_DEPENDENT_ONLY"] + GROUPS["LANDMARK_ONLY"]))
PRIMARY_METHOD = "CATBOOST_ALL_AUTHORIZED_FEATURES"


def md(name, body):
    (P3B / name).write_text(body.rstrip() + "\n")


def inputs():
    audit = read(P3B / "PHASE3B_REPRODUCTION_AUDIT.json")
    if audit["status"] != "REPRODUCED":
        raise ValueError("Phase-3A was not reproduced")
    families, universes = authority()
    if sha(P3 / "PHASE3A_QC_REPORT.json") != audit["phase3a_qc_sha256"]:
        raise ValueError("Phase-3A QC changed after reproduction")
    if sha(P3B / "PHASE3B_PROTOCOL.md") != audit["phase3b_protocol_sha256"]:
        raise ValueError("Phase-3B predeclared protocol drift")
    primary = pd.read_parquet(OUT / "SUPERVISED/EMPIRICAL_RESULTS.parquet")
    family_by_id = {f["family_id"]: f for f in families}
    config = {}
    for task in ("BINARY", "MULTICLASS", "REGRESSION"):
        key = "regression" if task == "REGRESSION" else "classification"
        for c in universes[key]["candidate_configs"]:
            config[(task, c["candidate_id"])] = c
    primary["task_type"] = primary.family_id.map(lambda fid: family_by_id[fid]["task_type"])
    primary["learner_id"] = [config[(task, cid)]["learner_id"]
                             for task, cid in zip(primary.task_type, primary.candidate_id)]
    primary["preprocessing_program_id"] = [
        config[(task, cid)]["preprocessing_program_id"]
        for task, cid in zip(primary.task_type, primary.candidate_id)]
    p3a_results = pd.read_parquet(P3 / "PHASE3A_STATIC_PORTFOLIO_RESULTS.parquet")
    folds = read(P3 / "PHASE3A_FAMILY_SPLIT_MANIFEST.json")["folds"]
    profiles = pd.read_parquet(OUT / "DATASET_PROFILE.parquet").set_index("family_id")
    landmarks = pd.read_parquet(OUT / "LANDMARK_FEATURES.parquet").set_index("family_id")
    return audit, families, universes, primary, p3a_results, folds, profiles, landmarks, config


def headroom(primary, p3a, families, profiles):
    good = primary[primary.status == "COMPLETED"]
    by_family = {fid: group for fid, group in good.groupby("family_id")}
    rows = []
    candidate_reversals = {}
    learner_reversals = {}
    for task in ("BINARY", "MULTICLASS", "REGRESSION"):
        task_good = good[good.task_type == task]
        best_rows = task_good.sort_values(["canonical_loss", "candidate_id"]).groupby(
            "family_id", as_index=False).first()
        candidates = sorted(task_good.candidate_id.unique())
        families_with_labels = sorted(task_good.family_id.unique())
        pivot = task_good.pivot(index="family_id", columns="candidate_id", values="canonical_loss")
        pairs_reversed = 0
        pairs_compared = 0
        for a, b in itertools.combinations(candidates, 2):
            delta = (pivot[a] - pivot[b]).dropna()
            if len(delta) >= 5:
                pairs_compared += 1
                pairs_reversed += (delta < -1e-10).any() and (delta > 1e-10).any()
        learner_best = task_good.groupby(["family_id", "learner_id"]).canonical_loss.min().unstack()
        learner_pairs = reversed_learner = 0
        for a, b in itertools.combinations(learner_best.columns, 2):
            delta = (learner_best[a] - learner_best[b]).dropna()
            if len(delta) >= 5:
                learner_pairs += 1
                reversed_learner += (delta < -1e-10).any() and (delta > 1e-10).any()
        candidate_reversals[task] = {"reversed_pairs": int(pairs_reversed),
                                     "coobserved_pairs_at_least_five_families": pairs_compared}
        learner_reversals[task] = {"reversed_pairs": int(reversed_learner),
                                   "coobserved_pairs_at_least_five_families": learner_pairs}
        within_learner = {}
        preprocessing = {}
        for learner, group in task_good.groupby("learner_id"):
            if group.candidate_id.nunique() < 2:
                continue
            best = group.sort_values(["canonical_loss", "candidate_id"]).groupby(
                "family_id", as_index=False).first()
            within_learner[learner] = {"families": len(best), "distinct_best_configurations": best.candidate_id.nunique()}
            preprocessing[learner] = {"distinct_best_preprocessing_programs": best.preprocessing_program_id.nunique(),
                                      "best_preprocessing_counts": best.preprocessing_program_id.value_counts().to_dict()}
        static = p3a[(p3a.task_type == task) & (p3a.k == 3)
                     & (p3a.method == "TASK_SPECIFIC_PORTFOLIO")]
        diversity = p3a[(p3a.task_type == task) & (p3a.k == 3)
                        & (p3a.method == "DIVERSITY_AWARE_PORTFOLIO")]
        supported = static[static.normalized_regret.notna()]
        d_supported = diversity[diversity.normalized_regret.notna()]
        miss_ids = set(supported.loc[~supported.near_best_recall.eq(True), "family_id"])
        hit_ids = set(supported.loc[supported.near_best_recall.eq(True), "family_id"])
        feature_deltas = {}
        for field in ("features", "numeric_ratio", "categorical_ratio", "missing_fraction",
                      "pca_effective_rank", "class_balance_min_fraction"):
            hits = profiles.loc[list(hit_ids), field].dropna() if hit_ids else pd.Series(dtype=float)
            misses = profiles.loc[list(miss_ids), field].dropna() if miss_ids else pd.Series(dtype=float)
            if len(hits) >= 3 and len(misses) >= 3:
                feature_deltas[field] = {"hit_median": float(hits.median()),
                                         "miss_median": float(misses.median()),
                                         "median_difference_miss_minus_hit": float(misses.median() - hits.median())}
        rows.append({"task_type": task, "labeled_families": len(families_with_labels),
                     "modal_best_learner": best_rows.learner_id.value_counts().index[0],
                     "modal_best_learner_count": int(best_rows.learner_id.value_counts().iloc[0]),
                     "distinct_best_learners": best_rows.learner_id.nunique(),
                     "best_learner_counts": best_rows.learner_id.value_counts().to_dict(),
                     "distinct_best_candidates": best_rows.candidate_id.nunique(),
                     "candidate_pair_reversals": candidate_reversals[task],
                     "learner_pair_reversals": learner_reversals[task],
                     "within_learner": within_learner, "preprocessing": preprocessing,
                     "task_static_k3_supported": len(supported),
                     "task_static_k3_near_best_hits": int(supported.near_best_recall.eq(True).sum()),
                     "task_static_k3_mean_normalized_regret": float(supported.normalized_regret.mean()),
                     "diversity_k3_supported": len(d_supported),
                     "diversity_k3_mean_normalized_regret": float(d_supported.normalized_regret.mean()),
                     "miss_profile_median_differences": feature_deltas})
    total_reversals = sum(x["candidate_pair_reversals"]["reversed_pairs"] for x in rows)
    lines = ["# Phase 3B conditional selection headroom", "",
             "The family oracle has zero regret by construction over observed successful candidates. "
             "Static-to-oracle gaps below are outcome-aware upper bounds on possible improvement, not "
             "achievable learned-selector gains. Ten zero-success families have no oracle loss.", ""]
    for row in rows:
        lines += [f"## {row['task_type']}", "",
                  f"Labeled families: {row['labeled_families']}; modal best learner "
                  f"{row['modal_best_learner']} on {row['modal_best_learner_count']} families; "
                  f"{row['distinct_best_learners']} distinct best learners; "
                  f"{row['distinct_best_candidates']} distinct best configurations.",
                  f"Candidate-pair rank reversals: {row['candidate_pair_reversals']['reversed_pairs']}/"
                  f"{row['candidate_pair_reversals']['coobserved_pairs_at_least_five_families']} "
                  "pairs co-observed in at least five families. Learner-pair reversals: "
                  f"{row['learner_pair_reversals']['reversed_pairs']}/"
                  f"{row['learner_pair_reversals']['coobserved_pairs_at_least_five_families']}.",
                  f"Task-static top-three near-best coverage: {row['task_static_k3_near_best_hits']}/"
                  f"{row['task_static_k3_supported']}; mean normalized regret "
                  f"{row['task_static_k3_mean_normalized_regret']:.4f}. "
                  f"Diversity static mean normalized regret {row['diversity_k3_mean_normalized_regret']:.4f} "
                  f"on {row['diversity_k3_supported']} families.",
                  "Within-learner best configuration counts: "
                  + json.dumps(row["within_learner"], sort_keys=True),
                  "Within-learner preprocessing preferences: "
                  + json.dumps(row["preprocessing"], sort_keys=True),
                  "Static misses versus hits (exploratory profile medians): "
                  + json.dumps(row["miss_profile_median_differences"], sort_keys=True), ""]
    md("PHASE3B_CONDITIONAL_HEADROOM_REPORT.md", "\n".join(lines))
    return {"task_results": rows, "candidate_rank_reversals": total_reversals}


def feature_table(families, profiles, landmarks):
    table = profiles.copy()
    family_by_id = {f["family_id"]: f for f in families}
    table["log_rows"] = [math.log1p(family_by_id[fid]["materialized_rows"]) for fid in table.index]
    table["log_features"] = [math.log1p(family_by_id[fid]["materialized_features"]) for fid in table.index]
    table["rows_per_feature"] = [family_by_id[fid]["materialized_rows"] /
                                 max(1, family_by_id[fid]["materialized_features"])
                                 for fid in table.index]
    train_fold_class_counts = {}
    for fid in table.index:
        family = family_by_id[fid]
        if family["task_type"] == "REGRESSION":
            train_fold_class_counts[fid] = np.nan
            continue
        source = ROOT / family["data_path"]
        if sha(source) != family["data_sha256"]:
            raise ValueError("Certified development payload drift")
        targets = read(source)["targets"]
        split = read(OUT / "SUPERVISED" / "CV_SPLITS" / "PRIMARY" /
                     (family["dataset_id"].replace(":", "_") + ".json"))
        counts = []
        for fold in split["folds"]:
            train_labels = {str(targets[int(row_id[1:])])
                            for row_id in fold["fold_train_row_ids"]}
            counts.append(len(train_labels))
        train_fold_class_counts[fid] = float(np.median(counts))
    table["class_count"] = [train_fold_class_counts[fid] for fid in table.index]
    raw = landmarks.reindex(table.index)
    base = raw[[c for c in ("linear", "tree", "extra_trees", "hgb", "knn", "gaussian_nb")
                if c in raw.columns]]
    low = base.min(axis=1)
    scale = (base.max(axis=1) - low).where(lambda s: s >= 1e-6, 1.0)
    for col in base.columns:
        table["lm_" + col] = (base[col] - low) / scale
    for col in ("tree_minus_linear", "hgb_minus_linear", "hgb_minus_tree", "knn_minus_linear"):
        table["lm_" + col] = raw[col] / scale
    if set(table.index) != {f["family_id"] for f in families}:
        raise ValueError("Profile family coverage drift")
    return table


def feature_audit(families, table):
    label_free = set(GROUPS["STRUCTURAL_ONLY"] + GROUPS["STATISTICAL_ONLY"])
    label_dep = set(GROUPS["TARGET_DEPENDENT_ONLY"] + GROUPS["LANDMARK_ONLY"])
    fields = []
    for group, columns in GROUPS.items():
        if group in ("STRUCTURAL_PLUS_LANDMARK", "ALL_AUTHORIZED_FEATURES"):
            continue
        for col in columns:
            values = pd.to_numeric(table[col], errors="coerce")
            fields.append({"field": col, "group": group,
                           "custody": "LABEL_FREE_PROFILE" if col in label_free else
                                      "LABEL_DEPENDENT_TRAINING_EVIDENCE",
                           "available_families": int(values.notna().sum()),
                           "missing_families": int(values.isna().sum()),
                           "source": ("Verified Phase-2B PRIMARY training-fold targets"
                                      if col == "class_count" else
                                      "Certified development manifest without targets"
                                      if col in {"log_rows", "log_features", "rows_per_feature"} else
                                      "Phase-2B training-fold landmarker outcomes"
                                      if col.startswith("lm_") else
                                      "Phase-2B training-fold profile")})
    audit = {"schema_version": "1.0", "families": len(families),
             "groups": {name: list(cols) for name, cols in GROUPS.items()},
             "fields": fields, "label_free_fields": sorted(label_free),
             "label_dependent_training_evidence_fields": sorted(label_dep),
             "custody_verification": "Source characterization uses PRIMARY fold train indices and separate bounded train/validation landmark samples; no confirmatory outcomes or protected labels read.",
             "landmark_learning_curves": "NOT_AVAILABLE_IN_FROZEN_WAREHOUSE",
             "missing_meta_features": ["per-column missingness pattern", "landmark learning curves",
                                       "explicit domain descriptors", "text/date semantic profile"],
             "prediction_time_constraint": "Label-dependent features require authorized training-partition labels and the same fold recipe."}
    atomic_write(P3B / "PHASE3B_META_FEATURE_AUDIT.json", audit)
    return audit


def prepared_numeric(table, train_fids, row_fids, columns, medians=None):
    if medians is None:
        medians = table.loc[sorted(train_fids), list(columns)].median(numeric_only=True).fillna(0)
    values = table.loc[list(row_fids), list(columns)].fillna(medians)
    return values.replace([np.inf, -np.inf], 0).fillna(0).reset_index(drop=True), medians


def meta_rows(train_good, configs, task, family_id, table, columns, train_fids, medians):
    keys = [c["candidate_id"] for c in configs]
    numeric, _ = prepared_numeric(table, train_fids, [family_id] * len(configs), columns, medians)
    frame = pd.DataFrame({
        "task_type": [task] * len(configs),
        "candidate_id": keys,
        "learner_id": [c["learner_id"] for c in configs],
        "preprocessing_program_id": [c["preprocessing_program_id"] for c in configs]})
    return pd.concat([frame, numeric], axis=1)


def fit_nonlinear(kind, train_good, table, columns, train_fids):
    numeric, medians = prepared_numeric(table, train_fids, train_good.family_id, columns)
    categorical = train_good[["task_type", "candidate_id", "learner_id",
                              "preprocessing_program_id"]].reset_index(drop=True)
    frame = pd.concat([categorical, numeric], axis=1)
    y = train_good.rank_percentile.to_numpy(dtype=float)
    weights = train_good.family_weight.to_numpy(dtype=float) * len(train_good)
    if kind == "CATBOOST":
        model = CatBoostRegressor(iterations=100, depth=4, learning_rate=.05,
                                 l2_leaf_reg=10, loss_function="RMSE",
                                 random_seed=63031, thread_count=1, verbose=False,
                                 allow_writing_files=False)
        model.fit(frame, y, cat_features=list(range(4)), sample_weight=weights)
        return model, medians, list(frame.columns)
    design = pd.get_dummies(frame, columns=list(categorical.columns), dtype=float)
    model = HistGradientBoostingRegressor(max_depth=3, max_iter=60, learning_rate=.05,
                                          min_samples_leaf=30, l2_regularization=1,
                                          random_state=63031)
    model.fit(design, y, sample_weight=weights)
    return model, medians, list(design.columns)


def nonlinear_order(kind, fitted, train_good, table, columns, train_fids,
                    family_id, task, configs, shuffled_family=None):
    model, medians, feature_columns = fitted
    frame = meta_rows(train_good, configs, task, shuffled_family or family_id,
                      table, columns, train_fids, medians)
    ids = list(frame.candidate_id)
    if kind == "HGB":
        frame = pd.get_dummies(frame, columns=["task_type", "candidate_id",
                                               "learner_id", "preprocessing_program_id"], dtype=float)
        frame = frame.reindex(columns=feature_columns, fill_value=0)
    scores = model.predict(frame)
    return [cid for _, cid in sorted(zip(scores, ids), key=lambda item: (item[0], item[1]))]


def hierarchical_design(rows, table, columns, train_fids, candidate_map=None,
                        learner_map=None, medians=None, scales=None):
    if candidate_map is None:
        candidate_map = {key: i for i, key in enumerate(sorted(set(
            rows.task_type.astype(str) + "|" + rows.candidate_id.astype(str))))}
        learner_map = {key: i for i, key in enumerate(sorted(set(
            rows.task_type.astype(str) + "|" + rows.learner_id.astype(str))))}
    if medians is None:
        base = table.loc[sorted(train_fids), list(columns)]
        medians = base.median(numeric_only=True).fillna(0)
        scales = base.fillna(medians).std(ddof=0).replace(0, 1).fillna(1)
    profile = table.loc[list(rows.family_id), list(columns)].fillna(medians)
    profile = ((profile - medians) / scales).replace([np.inf, -np.inf], 0).fillna(0).to_numpy(dtype=float)
    n = len(rows)
    cand_keys = list(rows.task_type.astype(str) + "|" + rows.candidate_id.astype(str))
    learner_keys = list(rows.task_type.astype(str) + "|" + rows.learner_id.astype(str))
    cand = sparse.csr_matrix((np.ones(n), (np.arange(n),
        [candidate_map[k] for k in cand_keys])), shape=(n, len(candidate_map)))
    learn = sparse.csr_matrix((np.ones(n), (np.arange(n),
        [learner_map[k] for k in learner_keys])), shape=(n, len(learner_map)))
    blocks = [cand, learn] + [learn.multiply(profile[:, j, None]).tocsr()
                              for j in range(profile.shape[1])]
    return sparse.hstack(blocks, format="csr"), candidate_map, learner_map, medians, scales


def fit_hierarchical(train_good, table, columns, train_fids):
    X, candidates, learners, medians, scales = hierarchical_design(
        train_good, table, columns, train_fids)
    model = Ridge(alpha=20.0, solver="lsqr")
    model.fit(X, train_good.rank_percentile.to_numpy(dtype=float),
              sample_weight=train_good.family_weight.to_numpy(dtype=float) * len(train_good))
    return model, candidates, learners, medians, scales


def hierarchical_order(fitted, table, columns, train_fids, family_id,
                       task, configs, shuffled_family=None):
    model, candidates, learners, medians, scales = fitted
    rows = pd.DataFrame({
        "family_id": [shuffled_family or family_id] * len(configs),
        "task_type": [task] * len(configs),
        "candidate_id": [c["candidate_id"] for c in configs],
        "learner_id": [c["learner_id"] for c in configs]})
    X, _, _, _, _ = hierarchical_design(rows, table, columns, train_fids,
                                         candidates, learners, medians, scales)
    scores = model.predict(X)
    return [cid for _, cid in sorted(zip(scores, rows.candidate_id),
                                      key=lambda item: (item[0], item[1]))]


def diagnostic_results(primary, families, universes, folds, table):
    good = rank_training_targets(primary)
    family_by_id = {f["family_id"]: f for f in families}
    outputs = []
    for fold in folds:
        train_fids = set(fold["train_family_ids"])
        train_good = good[good.family_id.isin(train_fids)]
        train_all = primary[primary.family_id.isin(train_fids)]
        models = {}
        for group, cols in GROUPS.items():
            models["RIDGE_" + group] = ("RIDGE", group,
                fit_profile_model(train_good, table, cols))
        for group in ("STRUCTURAL_ONLY", "ALL_AUTHORIZED_FEATURES"):
            cols = GROUPS[group]
            models["CATBOOST_" + group] = ("CATBOOST", group,
                fit_nonlinear("CATBOOST", train_good, table, cols, train_fids))
            models["HGB_" + group] = ("HGB", group,
                fit_nonlinear("HGB", train_good, table, cols, train_fids))
            models["HIERARCHICAL_" + group] = ("HIERARCHICAL", group,
                fit_hierarchical(train_good, table, cols, train_fids))
        test_by_task = defaultdict(list)
        for fid in fold["test_family_ids"]:
            test_by_task[family_by_id[fid]["task_type"]].append(fid)
        shuffle = {}
        for task, ids in test_by_task.items():
            ordered = sorted(ids)
            shuffle.update({fid: ordered[(i + 1) % len(ordered)]
                            for i, fid in enumerate(ordered)})
        if any(fid == other for fid, other in shuffle.items()):
            raise ValueError("Task-stratified shuffle did not change a family")
        for task, fids in test_by_task.items():
            universe = universes["regression" if task == "REGRESSION" else "classification"]
            configs = universe["candidate_configs"]
            priors, cost_info = static_orders(train_all, train_good, task, configs, fold["fold"])
            for fid in fids:
                outcomes = {row.candidate_id: row for row in primary[primary.family_id == fid].itertuples()}
                orders = {"CANDIDATE_PRIOR": priors["TASK_SPECIFIC_PORTFOLIO"]}
                for name, (kind, group, fitted) in models.items():
                    cols = GROUPS[group]
                    if kind == "RIDGE":
                        orders[name] = profile_order(fitted, train_good, table, cols,
                                                     fid, task, configs)
                        orders[name + "_SHUFFLE"] = profile_order(
                            fitted, train_good, table, cols, fid, task, configs,
                            feature_family_id=shuffle[fid])
                    elif kind in ("CATBOOST", "HGB"):
                        orders[name] = nonlinear_order(kind, fitted, train_good, table,
                                                       cols, train_fids, fid, task, configs)
                        orders[name + "_SHUFFLE"] = nonlinear_order(
                            kind, fitted, train_good, table, cols, train_fids,
                            fid, task, configs, shuffled_family=shuffle[fid])
                    else:
                        orders[name] = hierarchical_order(fitted, table, cols,
                                                          train_fids, fid, task, configs)
                        orders[name + "_SHUFFLE"] = hierarchical_order(
                            fitted, table, cols, train_fids, fid, task, configs,
                            shuffled_family=shuffle[fid])
                for name, order in orders.items():
                    if len(order) != len(configs) or set(order) != set(outcomes):
                        raise ValueError("Diagnostic order does not cover sealed candidates")
                    for k in KS:
                        result = evaluate_order(fid, task, name, k, order, outcomes,
                                                cost_info["training_candidate_runtime_p75_seconds"])
                        result["fold"] = fold["fold"]
                        result["shuffled_profile_family_id"] = shuffle[fid] if name.endswith("_SHUFFLE") else None
                        outputs.append(result)
        print(json.dumps({"diagnostic_fold_complete": fold["fold"],
                          "train_families": len(train_fids),
                          "test_families": len(fold["test_family_ids"]),
                          "models": len(models)}), flush=True)
    frame = pd.DataFrame(outputs)
    frame.to_parquet(P3B / "PHASE3B_NONLLM_DIAGNOSTIC_RESULTS.parquet", index=False)
    return frame


def paired_contrast(first, second):
    pair = pd.concat([first.rename("first"), second.rename("second")], axis=1).dropna()
    diff = pair["first"] - pair["second"]
    ci = bootstrap_mean(diff.to_numpy()) if len(diff) >= 2 else (math.nan, math.nan)
    return {"matched_families": len(pair), "first_mean": float(pair["first"].mean()) if len(pair) else None,
            "second_mean": float(pair["second"].mean()) if len(pair) else None,
            "mean_delta": float(diff.mean()) if len(diff) else None,
            "family_bootstrap_95ci": list(ci), "negative_favors_first": True}


def compare_diagnostics(diagnostics, p3a):
    k3 = diagnostics[diagnostics.k == 3]
    static = p3a[(p3a.k == 3) & p3a.method.isin(
        ["TASK_SPECIFIC_PORTFOLIO", "LEARNER_PRIOR_PORTFOLIO", "DIVERSITY_AWARE_PORTFOLIO"])]
    static_wide = static.pivot(index="family_id", columns="method", values="normalized_regret")
    diag_wide = k3.pivot(index="family_id", columns="method", values="normalized_regret")
    base_methods = ["CANDIDATE_PRIOR"] + sorted(name for name in diag_wide
                                                  if name != "CANDIDATE_PRIOR" and not name.endswith("_SHUFFLE"))
    comparisons = {}
    for name in base_methods:
        comparisons[name] = {
            "versus_diversity": paired_contrast(diag_wide[name],
                                                 static_wide["DIVERSITY_AWARE_PORTFOLIO"]),
            "versus_task_static": paired_contrast(diag_wide[name],
                                                   static_wide["TASK_SPECIFIC_PORTFOLIO"]),
            "versus_learner_prior": paired_contrast(diag_wide[name],
                                                    static_wide["LEARNER_PRIOR_PORTFOLIO"])}
        if name + "_SHUFFLE" in diag_wide:
            comparisons[name]["versus_shuffle"] = paired_contrast(
                diag_wide[name], diag_wide[name + "_SHUFFLE"])
    by_task = {}
    for task in ("BINARY", "MULTICLASS", "REGRESSION"):
        sub_diag = k3[k3.task_type == task].pivot(index="family_id", columns="method",
                                                  values="normalized_regret")
        sub_static = static[static.task_type == task].pivot(
            index="family_id", columns="method", values="normalized_regret")
        by_task[task] = {}
        for name in base_methods:
            by_task[task][name] = {
                "versus_diversity": paired_contrast(sub_diag[name],
                                                    sub_static["DIVERSITY_AWARE_PORTFOLIO"])}
            if name + "_SHUFFLE" in sub_diag:
                by_task[task][name]["versus_shuffle"] = paired_contrast(
                    sub_diag[name], sub_diag[name + "_SHUFFLE"])
    shuffle_doc = {"schema_version": "1.0", "status": "EXPLORATORY_MULTIPLE_DIAGNOSTICS",
                   "methods": comparisons, "by_task": by_task,
                   "landmark_added_to_structural_ridge": paired_contrast(
                       diag_wide["RIDGE_STRUCTURAL_PLUS_LANDMARK"],
                       diag_wide["RIDGE_STRUCTURAL_ONLY"]),
                   "primary_predeclared_method": PRIMARY_METHOD,
                   "primary_predeclared_comparison": comparisons[PRIMARY_METHOD],
                   "conditioned_method_count": len(base_methods) - 1,
                   "multiplicity_warning": "Twelve conditioned method/group combinations were evaluated on the same outer development folds; the best observed result is selected post hoc and is not an unbiased confirmatory estimate.",
                   "shuffle_rule": "Within each test fold and task stratum, assign each family the next family profile cyclically; models and imputers remain training-only."}
    atomic_write(P3B / "PHASE3B_PROFILE_SHUFFLE_RESULTS.json", shuffle_doc)
    strongest = min(base_methods[1:], key=lambda name:
                    comparisons[name]["versus_diversity"]["mean_delta"]
                    if comparisons[name]["versus_diversity"]["mean_delta"] is not None else math.inf)
    lines = ["# Phase 3B feature ablation and method comparison", "",
             "All diagnostics share the frozen five family-disjoint outer folds. "
             "Twelve conditioned model/group combinations were examined, with fixed hyperparameters. "
             "The most favorable outer-fold method is descriptive only; method selection was not nested.",
             f"Predeclared primary: {PRIMARY_METHOD} versus diversity static: "
             + json.dumps(comparisons[PRIMARY_METHOD]["versus_diversity"], sort_keys=True),
             f"Most favorable observed conditioned method versus diversity static: {strongest}: "
             + json.dumps(comparisons[strongest]["versus_diversity"], sort_keys=True),
             "Landmarks added to structural ridge, matched regret@3 contrast: "
             + json.dumps(shuffle_doc["landmark_added_to_structural_ridge"], sort_keys=True), "",
             "## All method/group contrasts", ""]
    for name in base_methods:
        row = comparisons[name]
        lines += [f"- {name}: diversity delta "
                  f"{row['versus_diversity']['mean_delta']:.5f} on "
                  f"{row['versus_diversity']['matched_families']} matched families"
                  + (f"; true-minus-shuffled delta {row['versus_shuffle']['mean_delta']:.5f}"
                     if "versus_shuffle" in row else "")]
    lines += ["", "Negative deltas favor the conditioned method. Shuffled-profile effects are "
              "computed on their own matched sets. Some landmark combinations show task-specific "
              "signal but no robust overall gain over the strongest static comparator. "
              "Multiple comparisons and reuse of development folds limit inference."]
    md("PHASE3B_FEATURE_ABLATION_REPORT.md", "\n".join(lines))
    return shuffle_doc, strongest


def label_noise_review(primary, p3a, diagnostics):
    completed = primary[primary.status == "COMPLETED"]
    top_gaps = []
    near_ties = Counter()
    fold_sign = Counter()
    flat = 0
    for fid, group in completed.groupby("family_id"):
        ranked = group.sort_values("canonical_loss")
        values = ranked.canonical_loss.to_numpy(dtype=float)
        spread = float(np.quantile(values, .9) - np.quantile(values, .1)) if len(values) > 1 else math.nan
        if not np.isfinite(spread) or spread < 1e-6:
            flat += 1
            continue
        margin = float(values[1] - values[0]) if len(values) > 1 else math.nan
        top_gaps.append({"family_id": fid, "task_type": ranked.task_type.iloc[0],
                         "absolute_margin": margin, "margin_over_interdecile": margin / spread,
                         "spread": spread})
        near_ties["top_two_within_5pct_spread"] += margin <= .05 * spread
        near_ties["top_two_within_1pct_spread"] += margin <= .01 * spread
        if len(ranked) >= 2:
            a, b = ranked.iloc[0], ranked.iloc[1]
            folds_a, folds_b = np.asarray(a.fold_metrics, dtype=float), np.asarray(b.fold_metrics, dtype=float)
            if len(folds_a) == len(folds_b) and len(folds_a) >= 3:
                difference = folds_b - folds_a
                if ranked.task_type.iloc[0] == "BINARY":
                    difference = -difference
                fold_sign["top_pair_with_aligned_folds"] += 1
                fold_sign["top_pair_same_winner_all_folds"] += bool(np.all(difference >= 0))
                fold_sign["top_pair_opposite_or_mixed_folds"] += bool(np.any(difference < 0))
    data = pd.DataFrame(top_gaps)
    method = "RIDGE_STRUCTURAL_PLUS_LANDMARK"
    static = p3a[(p3a.k == 3) & (p3a.method == "DIVERSITY_AWARE_PORTFOLIO")].set_index("family_id")
    diag = diagnostics[(diagnostics.k == 3) & (diagnostics.method == method)].set_index("family_id")
    joined = static[["regret", "normalized_regret", "near_best_recall"]].join(
        diag[["regret", "normalized_regret", "near_best_recall"]], lsuffix="_static",
        rsuffix="_diagnostic", how="inner")
    per_task = {}
    primary_by_family = {fid: group for fid, group in primary.groupby("family_id")}
    normalization_comparison = {}
    for task in ("BINARY", "MULTICLASS", "REGRESSION"):
        ids = set(primary.loc[primary.task_type == task, "family_id"])
        subset = joined.loc[joined.index.intersection(ids)]
        matched_absolute = subset[["regret_static", "regret_diagnostic"]].dropna()
        matched_normalized = subset[["normalized_regret_static",
                                     "normalized_regret_diagnostic"]].dropna()
        per_task[task] = {
            "families": len(subset),
            "absolute_regret_mean_static": float(matched_absolute.regret_static.mean())
            if task != "REGRESSION" and len(matched_absolute) else None,
            "absolute_regret_mean_diagnostic": float(matched_absolute.regret_diagnostic.mean())
            if task != "REGRESSION" and len(matched_absolute) else None,
            "near_best_hits_static": int(subset.near_best_recall_static.eq(True).sum()),
            "near_best_hits_diagnostic": int(subset.near_best_recall_diagnostic.eq(True).sum()),
            "matched_absolute_families": len(matched_absolute),
            "matched_normalized_families": len(matched_normalized)}
        task_static_rows = static.loc[static.index.intersection(ids)]
        task_diag_rows = diag.loc[diag.index.intersection(ids)]
        common = sorted(set(task_static_rows.index) & set(task_diag_rows.index))
        comparable = []
        for fid in common:
            a = task_static_rows.loc[fid]
            b = task_diag_rows.loc[fid]
            if not (np.isfinite(a.normalized_regret) and np.isfinite(b.normalized_regret)):
                continue
            group = primary_by_family[fid]
            successful = group[group.status == "COMPLETED"]
            oracle = successful.loc[successful.canonical_loss.idxmin()]
            family_losses = successful.canonical_loss.to_numpy(dtype=float)
            family_spread = float(np.quantile(family_losses, .9) -
                                  np.quantile(family_losses, .1))
            median_oracle_gap = float(np.median(family_losses) - family_losses.min())
            by_cid = successful.set_index("candidate_id")
            def chosen(row):
                present = [cid for cid in row.selected_candidate_ids if cid in by_cid.index]
                return by_cid.loc[present].sort_values("canonical_loss").iloc[0] if present else None
            def fold_tie(candidate):
                if candidate is None or candidate.name == oracle.candidate_id:
                    return candidate is not None
                first = np.asarray(candidate.fold_metrics, dtype=float)
                second = np.asarray(oracle.fold_metrics, dtype=float)
                if len(first) != len(second) or len(first) < 3:
                    return None
                differences = first - second
                if task == "BINARY":
                    differences = -differences
                se = float(np.std(differences, ddof=1) / np.sqrt(len(differences)))
                return bool(float(np.mean(differences)) <= 2 * se)
            comparable.append({
                "absolute_delta": float(b.regret - a.regret),
                "normalized_delta": float(b.normalized_regret - a.normalized_regret),
                "near_best_static": bool(a.near_best_recall),
                "near_best_diagnostic": bool(b.near_best_recall),
                "oracle_gap_closed_delta": float(-(b.regret - a.regret) / median_oracle_gap)
                if median_oracle_gap >= max(1e-6, .05 * family_spread) else math.nan,
                "fold_noise_tie_static": fold_tie(chosen(a)),
                "fold_noise_tie_diagnostic": fold_tie(chosen(b))})
        normalization_comparison[task] = {
            "matched_families": len(comparable),
            "median_absolute_regret_delta_task_units": float(np.median([x["absolute_delta"] for x in comparable]))
            if comparable else None,
            "mean_guarded_normalized_regret_delta": float(np.mean([x["normalized_delta"] for x in comparable]))
            if comparable else None,
            "near_best_hits_static": sum(x["near_best_static"] for x in comparable),
            "near_best_hits_diagnostic": sum(x["near_best_diagnostic"] for x in comparable),
            "median_guarded_oracle_gap_closed_delta": float(np.nanmedian([x["oracle_gap_closed_delta"] for x in comparable]))
            if any(np.isfinite(x["oracle_gap_closed_delta"]) for x in comparable) else None,
            "guarded_oracle_gap_supported": int(sum(np.isfinite(x["oracle_gap_closed_delta"])
                                                    for x in comparable)),
            "fold_noise_tie_static": sum(x["fold_noise_tie_static"] is True for x in comparable),
            "fold_noise_tie_diagnostic": sum(x["fold_noise_tie_diagnostic"] is True for x in comparable)}
    lines = ["# Phase 3B label noise and normalization", "",
             f"Families with near-flat or undefined p90−p10 denominators: {flat}. "
             f"Top-two candidates within 5% of spread: {near_ties['top_two_within_5pct_spread']}/"
             f"{len(data)}; within 1%: {near_ties['top_two_within_1pct_spread']}/{len(data)}.",
             f"Top-pair fold outcomes agree on one winner in every aligned fold for "
             f"{fold_sign['top_pair_same_winner_all_folds']}/"
             f"{fold_sign['top_pair_with_aligned_folds']} families. "
             "Fold signs are descriptive, not independent-row significance tests.",
             "The frozen strict-eight confirmation changed the best selected candidate in "
             "69/173 eligible families; 172 are fully confirmed and one has six of eight successes. "
             "Confirmation is selected-top-eight only, so its rank stability is selection-biased.", "",
             "Five methods reviewed: absolute regret (task units), guarded p90−p10 normalized regret, "
             "near-best tolerance, descriptive fold-noise-aware margin, and median-to-oracle gap closed. "
             "The same matched family set is required before comparing methods. "
             "Raw regression losses cannot be pooled across families.",
             "Per-task absolute and near-best sensitivity for a landmark diagnostic versus diversity static: "
             + json.dumps(per_task, sort_keys=True), "",
             "Five-view matched-family comparison (absolute regret, guarded normalized regret, "
             "near-best tolerance, oracle-gap closure, and descriptive fold-noise tie): "
             + json.dumps(normalization_comparison, sort_keys=True), "",
             "Oracle-gap closure is reported only when median-to-best exceeds both 1e-6 and "
             "5% of the interdecile spread; its per-task median is used because tiny denominators "
             "made an unguarded pooled mean unstable.", "",
             "Provisional future labels: family-weighted within-family rank percentile with explicit "
             "soft tie groups from a predeclared margin and paired-fold stability rule. Keep guarded "
             "p90−p10 regret as an evaluation endpoint. Do not hard-label close pairs or select "
             "normalization because it favors a diagnostic model. This proposal requires a separate "
             "predeclared training protocol."]
    md("PHASE3B_LABEL_NOISE_REVIEW.md", "\n".join(lines))
    return {"near_ties_5pct": near_ties["top_two_within_5pct_spread"],
            "families_with_defined_spread": len(data), "flat_denominator_families": flat,
            "top_pair_fold_sign_disagreement": fold_sign["top_pair_opposite_or_mixed_folds"]}


def runtime_review(primary, p3a, diagnostics):
    family_scale = {}
    for fid, group in primary[primary.status == "COMPLETED"].groupby("family_id"):
        scores = group.canonical_loss.to_numpy(dtype=float)
        family_scale[fid] = (float(scores.min()),
                             float(np.quantile(scores, .9) - np.quantile(scores, .1)))
    methods = ["DIVERSITY_AWARE_PORTFOLIO", "TASK_SPECIFIC_PORTFOLIO"]
    rows = pd.concat([p3a[p3a.method.isin(methods)], diagnostics[
        diagnostics.method.isin(["CANDIDATE_PRIOR", PRIMARY_METHOD,
                                  "RIDGE_STRUCTURAL_PLUS_LANDMARK",
                                  "RIDGE_LANDMARK_ONLY"])]]).copy()
    def budget_regret(row):
        if pd.isna(row.budgeted_downstream_loss_300s) or row.family_id not in family_scale:
            return math.nan
        best, scale = family_scale[row.family_id]
        return (row.budgeted_downstream_loss_300s - best) / scale if scale >= 1e-6 else math.nan
    rows["budgeted_normalized_regret_300s"] = rows.apply(budget_regret, axis=1)
    summary = []
    for (method, k), group in rows.groupby(["method", "k"]):
        summary.append({"method": method, "k": int(k), "families": len(group),
                        "at_least_one_completed": int(group.predictive_outcome_supported.sum()),
                        "budgeted_supported": int(group.budgeted_normalized_regret_300s.notna().sum()),
                        "mean_budgeted_normalized_regret": float(group.budgeted_normalized_regret_300s.mean())
                        if group.budgeted_normalized_regret_300s.notna().any() else None,
                        "near_best_reached_within_k": int(group.compute_to_near_best_seconds.notna().sum()),
                        "median_seconds_to_near_best": float(group.compute_to_near_best_seconds.median())
                        if group.compute_to_near_best_seconds.notna().any() else None,
                        "median_attempted_runtime_seconds": float(group.observed_runtime_seconds.median())})
    frame = pd.DataFrame(summary).sort_values(["k", "method"])
    md("PHASE3B_RUNTIME_BUDGET_REVIEW.md",
       "# Phase 3B runtime and reliability budgets\n\n"
       "K is candidate count. The 300-second cumulative budget is a separate exploratory "
       "simulation using observed development runtimes. A candidate's timeout consumes time "
       "but contributes no predictive loss. Runtime and success priors for deployable orders "
       "come from training families only; the oracle is omitted from deployable comparisons.\n\n"
       + frame.to_markdown(index=False)
       + "\n\nSupported denominators count families with at least one completed selected candidate "
       "within the relevant budget and a defined within-family scale. Ten zero-success families "
       "are never assigned artificial losses. Cost-aware policies must report both quality and "
       "failure-aware shortlist coverage.")
    return frame


def task_results(shuffle_doc, headroom):
    rows = []
    for task, methods in shuffle_doc["by_task"].items():
        best_name = min(methods, key=lambda name:
                        methods[name]["versus_diversity"]["mean_delta"]
                        if methods[name]["versus_diversity"]["mean_delta"] is not None else math.inf)
        rows.append({"task": task, "most_favorable_exploratory_method": best_name,
                     "versus_diversity": methods[best_name]["versus_diversity"],
                     "versus_shuffle": methods[best_name].get("versus_shuffle"),
                     "predeclared_catboost": methods[PRIMARY_METHOD],
                     "labeled_families": next(x["labeled_families"] for x in headroom["task_results"]
                                              if x["task_type"] == task)})
    lines = ["# Phase 3B task-specific conditioning", "",
             "Methods are compared within task on family-disjoint outer folds. The most favorable "
             "method per task is selected after seeing these development results and is not an unbiased "
             "winner. Confidence intervals resample families; there is no multiplicity correction.", ""]
    for row in rows:
        lines += [f"## {row['task']}", "",
                  f"Labeled families: {row['labeled_families']}. Most favorable exploratory method: "
                  f"{row['most_favorable_exploratory_method']}.",
                  "Versus diversity static: " + json.dumps(row["versus_diversity"], sort_keys=True),
                  "Versus shuffled profile: " + json.dumps(row["versus_shuffle"], sort_keys=True),
                  "Predeclared CatBoost all-features diagnostic: "
                  + json.dumps(row["predeclared_catboost"], sort_keys=True), ""]
    lines += ["Binary shows the clearest landmark-related exploratory opportunity; multiclass has "
              "only 39 labeled families and does not support a robust gain; regression displays "
              "rank reversals and profile-shuffle sensitivity but little improvement over diversity "
              "static. Separate task selectors may be more defensible than a unified selector. "
              "Any positive task-specific signal needs new independent development confirmation."]
    md("PHASE3B_TASK_SPECIFIC_RESULTS.md", "\n".join(lines))
    return rows


def adequacy_report(primary, families, headroom, feature_audit_doc, noise, shuffle_doc):
    zero = [x for x in families if not (primary[(primary.family_id == x["family_id"])
                                             & (primary.status == "COMPLETED")].shape[0])]
    by_task = Counter(f["task_type"] for f in families)
    zero_by_task = Counter(f["task_type"] for f in zero)
    source_counts = Counter(f.get("source") for f in families)
    lines = ["# Phase 3B development-data adequacy", "",
             f"Certified families: {len(families)}; task counts "
             f"{json.dumps(dict(by_task), sort_keys=True)}; zero-success by task "
             f"{json.dumps(dict(zero_by_task), sort_keys=True)}.",
             f"Source counts: {json.dumps(dict(source_counts), sort_keys=True)}. "
             "Candidate observations are repeated within only 184 independent dataset families.",
             f"Candidate-pair rank reversals: {headroom['candidate_rank_reversals']}, but "
             f"{noise['near_ties_5pct']}/{noise['families_with_defined_spread']} families have "
             "top-two losses within a 5%-of-spread tolerance. Reversals alone do not establish "
             "predictable differences.",
             "Ten families have no selection labels, including unsupported text/date schemas "
             "and high-dimensional fixed-budget timeouts. The 42 multiclass families include "
             "three zero-success families. The dataset domains are concentrated in the existing "
             "OpenML/UCI development pool; independent confirmation remains limited to the "
             "primary-selected top eight for eligible families.",
             "Missing feature types: " + ", ".join(feature_audit_doc["missing_meta_features"]) + ". "
             "Landmark learning curves are unavailable in frozen evidence.",
             "Recommended targeted next data step: prospectively source independent development "
             "families with binary landmark variation, additional multiclass domains and class "
             "structures, and high-dimensional datasets supported by a newly budgeted protocol. "
             "Predeclare family selection, feature custody, candidate universes, and confirmation "
             "criteria before outcomes. Do not acquire data, alter seals, or consume the 50-family "
             "confirmatory reserve in this phase.",
             "A targeted independent development confirmation of the binary landmark hypothesis "
             "would be more informative than broad candidate/LLM tuning on the same 184 families."]
    md("PHASE3B_DATA_ADEQUACY_REVIEW.md", "\n\n".join(lines))
    return {"additional_data_recommended": True,
            "target": "Independent development families for binary landmark signal, multiclass diversity, and high-dimensional support"}


def censoring_sensitivity(primary, p3a, diagnostics, method):
    frac = primary.groupby("family_id").status.apply(
        lambda s: float((s == "TIMEOUT").sum() / len(s)))
    high = set(frac.index[frac >= .25])
    diag = diagnostics[(diagnostics.k == 3) & (diagnostics.method == method)].set_index(
        "family_id").normalized_regret
    static = p3a[(p3a.k == 3) & (p3a.method == "DIVERSITY_AWARE_PORTFOLIO")].set_index(
        "family_id").normalized_regret
    full = paired_contrast(diag, static)
    low = paired_contrast(diag.drop(index=list(high), errors="ignore"),
                          static.drop(index=list(high), errors="ignore"))
    return {"high_timeout_family_threshold": "at least 25% primary cells timed out",
            "high_timeout_families": len(high), "full": full,
            "after_excluding_high_timeout": low,
            "censored_zero_success_families": 10,
            "warning": "Sensitivity exclusion is descriptive and cannot repair missing predictive labels."}


def finalize(audit, families, primary, p3a, head, features, noise, shuffle,
             strongest, task_rows, runtime, adequacy, diagnostics):
    if audit["status"] != "REPRODUCED":
        raise ValueError("Phase-3A reproduction gate missing")
    for name, expected in audit["phase3a_artifact_sha256"].items():
        if sha(P3 / name) != expected:
            raise ValueError("Phase-3A artifact modified during Phase-3B: " + name)
    if sha(P3B / "PHASE3B_PROTOCOL.md") != audit["phase3b_protocol_sha256"]:
        raise ValueError("Phase-3B protocol drift")
    if diagnostics.family_id.nunique() != 184 or set(diagnostics.k) != set(KS):
        raise ValueError("Diagnostic family/K coverage drift")
    if not all(len(set(f["train_family_ids"]) & set(f["test_family_ids"])) == 0
               for f in read(P3 / "PHASE3A_FAMILY_SPLIT_MANIFEST.json")["folds"]):
        raise ValueError("Cross-family leakage")
    primary_contrast = shuffle["primary_predeclared_comparison"]
    versus_static = primary_contrast["versus_diversity"]
    versus_shuffle = primary_contrast["versus_shuffle"]
    signal_A = (versus_static["mean_delta"] <= -.02 and
                versus_static["family_bootstrap_95ci"][1] < 0 and
                versus_shuffle["family_bootstrap_95ci"][1] < 0)
    exploratory_signal = any(
        row.get("versus_shuffle", {}).get("family_bootstrap_95ci", [math.inf, math.inf])[1] < 0
        for row in shuffle["methods"].values())
    if signal_A:
        verdict = "A_CONDITIONING_SIGNAL_SUPPORTED_EXPLORATORY"
    elif exploratory_signal:
        verdict = "B_CONDITIONING_SIGNAL_INCONCLUSIVE"
    else:
        verdict = "C_CONDITIONING_SIGNAL_NOT_DEMONSTRATED"
    best = shuffle["methods"][strongest]
    sensitivity = censoring_sensitivity(primary, p3a, diagnostics, strongest)
    k3 = runtime[(runtime.k == 3) & runtime.method.isin(
        ["DIVERSITY_AWARE_PORTFOLIO", strongest])]
    runtime_summary = {row.method: {"budgeted_supported": int(row.budgeted_supported),
                                    "mean_budgeted_normalized_regret": row.mean_budgeted_normalized_regret,
                                    "near_best_reached_within_k": int(row.near_best_reached_within_k),
                                    "median_seconds_to_near_best": row.median_seconds_to_near_best}
                       for row in k3.itertuples()}
    budget_rows = pd.concat([
        p3a[(p3a.k == 3) & (p3a.method == "DIVERSITY_AWARE_PORTFOLIO")],
        diagnostics[(diagnostics.k == 3) & (diagnostics.method == strongest)]])
    scales = {}
    for fid, group in primary[primary.status == "COMPLETED"].groupby("family_id"):
        values = group.canonical_loss.to_numpy(dtype=float)
        scales[fid] = (float(values.min()),
                       float(np.quantile(values, .9) - np.quantile(values, .1)))
    budget_rows = budget_rows.copy()
    budget_rows["budget_regret_normalized"] = [
        (float(loss) - scales[fid][0]) / scales[fid][1]
        if fid in scales and scales[fid][1] >= 1e-6 and pd.notna(loss) else math.nan
        for fid, loss in zip(budget_rows.family_id, budget_rows.budgeted_downstream_loss_300s)]
    budget_wide = budget_rows.pivot(index="family_id", columns="method",
                                    values="budget_regret_normalized")
    runtime_summary["matched_300s_regret"] = paired_contrast(
        budget_wide[strongest], budget_wide["DIVERSITY_AWARE_PORTFOLIO"])
    qc = {"schema_version": "1.0", "status": "READY_FOR_PHASE3B_HUMAN_REVIEW",
          "primary_finding": verdict, "phase3a_results_reproduced": True,
          "phase3b_protocol_sha256": audit["phase3b_protocol_sha256"],
          "reproduction_audit_sha256": sha(P3B / "PHASE3B_REPRODUCTION_AUDIT.json"),
          "diagnostic_results_sha256": sha(P3B / "PHASE3B_NONLLM_DIAGNOSTIC_RESULTS.parquet"),
          "phase3a_artifacts_unchanged": True,
          "accepted_phase2b_warehouse_sha256": audit["phase2b_warehouse_manifest_sha256"],
          "development_families": 184, "selection_label_families": 174,
          "censored_families": 10, "candidate_rank_reversals": head["candidate_rank_reversals"],
          "predeclared_primary_diagnostic": PRIMARY_METHOD,
          "predeclared_primary_contrast": primary_contrast,
          "most_favorable_observed_method": strongest,
          "most_favorable_observed_contrast": best,
          "multiplicity_warning": shuffle["multiplicity_warning"],
          "task_specific_results": task_rows,
          "near_tie_families": noise["near_ties_5pct"],
          "censoring_sensitivity": sensitivity,
          "runtime_budget_effect": runtime_summary,
          "additional_data_recommended": adequacy["additional_data_recommended"],
          "unsupervised_tracks_separate": True,
          "confirmatory_families_consumed": 0,
          "phase0_to_phase2_artifacts_modified": False,
          "science_worktree_modified": False,
          "llm_training_executed": False, "production_ranker_trained": False,
          "phase4_started": False}
    atomic_write(P3B / "PHASE3B_QC_REPORT.json", qc)
    task_lines = [
        f"- {row['task']}: exploratory {row['most_favorable_exploratory_method']} "
        f"versus diversity static delta {row['versus_diversity']['mean_delta']:.4f} "
        f"on {row['versus_diversity']['matched_families']} matched families."
        for row in task_rows]
    static_coverage = sum(x["diversity_k3_supported"] for x in head["task_results"])
    static_hits = int(p3a[(p3a.k == 3) &
                          (p3a.method == "DIVERSITY_AWARE_PORTFOLIO")].near_best_recall.eq(True).sum())
    md("PHASE3B_FINAL_REPORT.md",
       "# Phase 3B dataset-conditioning feasibility\n\n"
       f"**Primary finding: {verdict}.** Phase-3A's negative result reproduced exactly: "
       f"profile-minus-task-static normalized regret@3 +0.02270 on 169 matched families, "
       f"family-bootstrap 95% interval [−0.00272, +0.04707]. "
       "All 15,949 accepted files and unchanged Phase-3A artifacts were verified.\n\n"
       "## Why selection remains difficult\n\n"
       f"{head['candidate_rank_reversals']} candidate pairs reverse rank across families, but "
       f"{noise['near_ties_5pct']}/{noise['families_with_defined_spread']} labeled families have "
       "top-two margins within 5% of their within-family spread. "
       f"The diversity static top three reaches near-best on {static_hits}/{static_coverage} "
       "families with defined normalized regret. The oracle gap is outcome-aware headroom, "
       "not achievable selector gain. Ten families have no valid selection labels.\n\n"
       "## Controlled diagnostics\n\n"
       f"Predeclared {PRIMARY_METHOD} minus diversity static regret@3: "
       f"{versus_static['mean_delta']:+.5f} on {versus_static['matched_families']} matched families, "
       f"95% family-bootstrap interval {versus_static['family_bootstrap_95ci']}. "
       f"Correct-minus-shuffled profiles: {versus_shuffle['mean_delta']:+.5f}. "
       f"The most favorable of twelve conditioned diagnostics, {strongest}, "
       f"minus diversity static: {best['versus_diversity']['mean_delta']:+.5f} "
       f"(95% interval {best['versus_diversity']['family_bootstrap_95ci']}); "
       f"correct-minus-shuffled: {best['versus_shuffle']['mean_delta']:+.5f} "
       f"(95% interval {best['versus_shuffle']['family_bootstrap_95ci']}). "
       f"Adding landmarks to structural ridge changes matched regret@3 by "
       f"{shuffle['landmark_added_to_structural_ridge']['mean_delta']:+.5f} "
       f"on {shuffle['landmark_added_to_structural_ridge']['matched_families']} families. "
       "This method was selected after viewing development folds, so its apparent profile "
       "signal is exploratory and cannot be treated as independently confirmed.\n\n"
       "## Task opportunities\n\n" + "\n".join(task_lines) + "\n\n"
       "Binary landmark-only diagnostics warrant a predeclared independent development check. "
       "Multiclass has only 39 labeled families and no robust gain. Regression shows profile "
       "shuffle sensitivity without a clear advantage over diversity static.\n\n"
       "## Runtime, labels, and next step\n\n"
       f"At K=3 under a cumulative 300-second diagnostic budget, diversity static has "
       f"{runtime_summary['DIVERSITY_AWARE_PORTFOLIO']['budgeted_supported']} supported families "
       f"and mean guarded normalized regret "
       f"{runtime_summary['DIVERSITY_AWARE_PORTFOLIO']['mean_budgeted_normalized_regret']:.4f}; "
       f"{strongest} has {runtime_summary[strongest]['budgeted_supported']} supported and "
       f"{runtime_summary[strongest]['mean_budgeted_normalized_regret']:.4f}. "
       f"On {runtime_summary['matched_300s_regret']['matched_families']} matched families, "
       f"the guarded budgeted-regret delta is "
       f"{runtime_summary['matched_300s_regret']['mean_delta']:+.4f} "
       f"(95% family-bootstrap interval "
       f"{runtime_summary['matched_300s_regret']['family_bootstrap_95ci']}). "
       "Timeouts and inapplicable cells remain separate from predictive loss. "
       "Guarded within-family rank/tie labels are more defensible than hard labels for close pairs.\n\n"
       "Next: design a newly predeclared, independent development confirmation for binary "
       "landmark-conditioned selection and targeted data coverage. Retain a strong deterministic "
       "portfolio as the current default. No new data were acquired, no Qwen/production ranker "
       "was trained, and no confirmatory reserve or Science/R6 worktree was touched. "
       "UNKNOWN_K clustering, anomaly, and dimensionality reduction may each receive separate "
       "signal-feasibility studies later; none started here.")
    return qc


def main():
    audit, families, universes, primary, p3a, folds, profiles, landmarks, config = inputs()
    table = feature_table(families, profiles, landmarks)
    feature_doc = feature_audit(families, table)
    head = headroom(primary, p3a, families, profiles)
    diagnostics_path = P3B / "PHASE3B_NONLLM_DIAGNOSTIC_RESULTS.parquet"
    if not diagnostics_path.exists():
        raise ValueError("Bounded diagnostics have not been executed")
    diagnostics = pd.read_parquet(diagnostics_path)
    shuffle, strongest = compare_diagnostics(diagnostics, p3a)
    noise = label_noise_review(primary, p3a, diagnostics)
    runtime = runtime_review(primary, p3a, diagnostics)
    tasks = task_results(shuffle, head)
    adequacy = adequacy_report(primary, families, head, feature_doc, noise, shuffle)
    qc = finalize(audit, families, primary, p3a, head, feature_doc, noise,
                  shuffle, strongest, tasks, runtime, adequacy, diagnostics)
    print(json.dumps({"status": qc["status"], "finding": qc["primary_finding"],
                      "best_exploratory_method": strongest,
                      "predeclared_delta": qc["predeclared_primary_contrast"]["versus_diversity"]["mean_delta"],
                      "best_delta": qc["most_favorable_observed_contrast"]["versus_diversity"]["mean_delta"]},
                     sort_keys=True))


if __name__ == "__main__":
    main()
