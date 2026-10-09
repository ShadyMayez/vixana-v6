"""Phase-3A family-disjoint scientific analysis; no selector checkpoint or corpus."""
from __future__ import annotations

from collections import Counter, defaultdict
import hashlib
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
from sklearn.linear_model import Ridge
from sklearn.model_selection import StratifiedKFold

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "scripts")]
from modeling_dataset_phase1 import read
from modeling_dataset_phase2a_discover import OUT, atomic_write
from modeling_dataset_phase2b_preflight import authority, sha

P3 = OUT.parent / "phase3"
SEED = 63031
KS = (1, 3, 5, 8)
PROFILE_COLS = ("features", "numeric_ratio", "categorical_ratio", "missing_fraction",
                "categorical_cardinality_mean", "categorical_cardinality_max",
                "duplicate_fraction", "numeric_skew_mean", "numeric_kurtosis_mean",
                "outlier_fraction_iqr", "pca_effective_rank", "pca_spectrum_top1")
LANDMARK_COLS = ("linear", "tree", "extra_trees", "hgb", "knn",
                 "tree_minus_linear", "hgb_minus_linear", "hgb_minus_tree")


def write_md(name, body):
    (P3 / name).write_text(body.rstrip() + "\n")


def verify_acceptance():
    families, universes = authority()
    acceptance = read(OUT / "PHASE2B_SCOPED_ACCEPTANCE_V1.json")
    frozen = read(OUT / "PHASE2B_ACCEPTED_WAREHOUSE_SHA256.json")
    manifest = read(OUT / "PHASE2B_ACCEPTED_WAREHOUSE_MANIFEST.json")
    if acceptance["decision"] != "HUMAN_APPROVED_SCOPED_ACCEPTANCE":
        raise ValueError("Phase-2B scoped acceptance is absent")
    if sha(OUT / "PHASE2B_SCOPED_ACCEPTANCE_V1.json") != frozen["acceptance_sha256"]:
        raise ValueError("Acceptance hash drift")
    if sha(OUT / "PHASE2B_ACCEPTED_WAREHOUSE_MANIFEST.json") != frozen["manifest_sha256"]:
        raise ValueError("Accepted warehouse manifest hash drift")
    if frozen["historical_qc_sha256"] != sha(OUT / "PHASE2B_QC_REPORT.json"):
        raise ValueError("Historical QC drift")
    for relative in ("artifacts/modeling_dataset_v2/phase2/SUPERVISED/EMPIRICAL_RESULTS.parquet",
                     "artifacts/modeling_dataset_v2/phase2/SUPERVISED/CONFIRMATION_RESULTS.parquet",
                     "artifacts/modeling_dataset_v2/phase2/DATASET_PROFILE.parquet",
                     "artifacts/modeling_dataset_v2/phase2/LANDMARK_FEATURES.parquet"):
        if sha(ROOT / relative) != manifest["files"][relative]["sha256"]:
            raise ValueError("Accepted table drift: " + relative)
    return families, universes, frozen, manifest


def family_splits(families, accepted_sha):
    ids = [f["family_id"] for f in families]
    tasks = [f["task_type"] for f in families]
    if len(set(ids)) != 184:
        raise ValueError("Alias clusters are not independent")
    folds = []
    cv = StratifiedKFold(n_splits=5, shuffle=True, random_state=SEED)
    for index, (train, test) in enumerate(cv.split(ids, tasks)):
        train_ids = [ids[i] for i in train]
        test_ids = [ids[i] for i in test]
        if set(train_ids) & set(test_ids):
            raise ValueError("Family leakage")
        folds.append({"fold": index, "train_family_ids": train_ids,
                      "test_family_ids": test_ids,
                      "train_task_counts": dict(Counter(tasks[i] for i in train)),
                      "test_task_counts": dict(Counter(tasks[i] for i in test))})
    if Counter(fid for fold in folds for fid in fold["test_family_ids"]) != Counter(ids):
        raise ValueError("Incomplete family-disjoint test coverage")
    doc = {"schema_version": "1.0", "seed": SEED, "fold_count": 5,
           "stratification": "TASK_TYPE", "alias_cluster_boundary": "family_id",
           "protocol_sha256": sha(P3 / "PHASE3A_PROTOCOL.md"),
           "accepted_warehouse_sha256": accepted_sha, "families": len(ids),
           "test_family_id_sha256": hashlib.sha256("\n".join(ids).encode()).hexdigest(),
           "folds": folds, "family_disjoint_verified": True}
    atomic_write(P3 / "PHASE3A_FAMILY_SPLIT_MANIFEST.json", doc)
    return folds


def load_evidence(families, universes):
    family_by_id = {f["family_id"]: f for f in families}
    config = {}
    for task in ("BINARY", "MULTICLASS", "REGRESSION"):
        key = "regression" if task == "REGRESSION" else "classification"
        for c in universes[key]["candidate_configs"]:
            config[(task, c["candidate_id"])] = c
    primary = pd.read_parquet(OUT / "SUPERVISED/EMPIRICAL_RESULTS.parquet")
    confirmation = pd.read_parquet(OUT / "SUPERVISED/CONFIRMATION_RESULTS.parquet")
    primary["task_type"] = primary["family_id"].map(lambda x: family_by_id[x]["task_type"])
    confirmation["task_type"] = confirmation["family_id"].map(lambda x: family_by_id[x]["task_type"])
    for frame in (primary, confirmation):
        frame["learner_id"] = [config[(task, cid)]["learner_id"]
                               for task, cid in zip(frame.task_type, frame.candidate_id)]
        frame["preprocessing_program_id"] = [config[(task, cid)]["preprocessing_program_id"]
                                             for task, cid in zip(frame.task_type, frame.candidate_id)]
    if (len(primary), len(confirmation),
        (primary.status == "COMPLETED").sum(), (confirmation.status == "COMPLETED").sum()) != (5408, 1384, 4883, 1382):
        raise ValueError("Accepted table counts drift")
    profiles = pd.read_parquet(OUT / "DATASET_PROFILE.parquet").set_index("family_id")
    landmarks = pd.read_parquet(OUT / "LANDMARK_FEATURES.parquet").set_index("family_id")
    return primary, confirmation, profiles, landmarks, config


def distributions(primary, confirmation, families):
    rows = []
    norm_summary = defaultdict(list)
    for family_id, group in primary.groupby("family_id", sort=True):
        task = group.task_type.iloc[0]
        good = group[group.status == "COMPLETED"].sort_values("canonical_loss")
        scores = good.canonical_loss.to_numpy(dtype=float)
        if len(scores):
            best, med = float(scores.min()), float(np.median(scores))
            spread = float(np.quantile(scores, .9) - np.quantile(scores, .1))
            oracle_gap = med - best
        else:
            best = med = spread = oracle_gap = math.nan
        norm_summary[task].append({"family_id": family_id, "successful_candidates": len(scores),
                                   "best_loss": best, "median_loss": med,
                                   "p90_p10_spread": spread, "oracle_gap": oracle_gap,
                                   "normalized_defined": bool(np.isfinite(spread) and spread >= 1e-6)})
        ranks = {cid: i + 1 for i, cid in enumerate(good.candidate_id)}
        for row in group.itertuples():
            completed = row.status == "COMPLETED"
            loss = float(row.canonical_loss) if completed else math.nan
            regret = loss - best if completed else math.nan
            rows.append({"family_id": family_id, "dataset_id": row.dataset_id,
                         "task_type": task, "candidate_id": row.candidate_id,
                         "learner_id": row.learner_id,
                         "preprocessing_program_id": row.preprocessing_program_id,
                         "metric": row.metric, "status": row.status,
                         "canonical_loss": loss, "candidate_rank": ranks.get(row.candidate_id),
                         "absolute_regret": regret,
                         "normalized_regret_p90_p10": regret / spread
                         if completed and np.isfinite(spread) and spread >= 1e-6 else math.nan,
                         "near_best_5pct_spread": bool(regret <= .05 * spread)
                         if completed and np.isfinite(spread) and spread >= 1e-6 else None,
                         "runtime_seconds": row.runtime_seconds,
                         "failure_reason": row.failure_reason})
    frame = pd.DataFrame(rows)
    frame.to_parquet(P3 / "PHASE3A_PERFORMANCE_DISTRIBUTIONS.parquet", index=False)
    lines = ["# Phase 3A normalization review", "",
             "Raw binary (1−ROC-AUC), multiclass (log loss), and regression (RMSE) losses are never pooled.",
             "Methods considered: absolute within-family regret, p90−p10 normalized regret, "
             "near-best tolerance, fold-noise-aware regret, and fraction of the median-to-oracle gap closed.",
             "The interdecile denominator is descriptive only; values below 1e-6 are undefined. "
             "Near-best uses 5% of the within-family interdecile spread for exploratory comparison.",
             "Fold-noise-aware thresholds use paired fold differences descriptively. "
             "No final training normalization is selected.", ""]
    for task, values in norm_summary.items():
        spreads = [x["p90_p10_spread"] for x in values if np.isfinite(x["p90_p10_spread"])]
        lines += [f"## {task}", "",
                  f"Families: {len(values)}; no successful candidates: {sum(x['successful_candidates'] == 0 for x in values)}; "
                  f"undefined normalized regret: {sum(not x['normalized_defined'] for x in values)}.",
                  f"Median positive spread: {float(np.median([v for v in spreads if v >= 1e-6])):.6g}; "
                  f"median observed oracle gap: {float(np.nanmedian([x['oracle_gap'] for x in values])):.6g}.",
                  "Absolute regret retains metric units and cannot be averaged across unrelated regression datasets.",
                  "Median-to-best normalization also fails when all candidates tie; near-best classification remains tolerance-sensitive.", ""]
        task_rows = frame[frame.task_type == task]
        good_rows = task_rows[task_rows.status == "COMPLETED"]
        lines += [
            f"Observed successful canonical-loss p10/median/p90: "
            f"{good_rows.canonical_loss.quantile(.1):.6g} / "
            f"{good_rows.canonical_loss.median():.6g} / "
            f"{good_rows.canonical_loss.quantile(.9):.6g}. These pooled quantiles describe the "
            "warehouse only; regression values are not cross-family performance comparisons.",
            f"Median completed runtime {good_rows.runtime_seconds.median():.3f} s; "
            f"status counts {json.dumps(task_rows.status.value_counts().to_dict(), sort_keys=True)}.",
            "Learner median within-family normalized regret (completed, supported only): "
            + json.dumps(good_rows.groupby("learner_id").normalized_regret_p90_p10.median()
                         .dropna().round(4).to_dict(), sort_keys=True),
            "Preprocessing median within-family normalized regret (completed, supported only): "
            + json.dumps(good_rows.groupby("preprocessing_program_id").normalized_regret_p90_p10.median()
                         .dropna().round(4).to_dict(), sort_keys=True),
            "These learner and preprocessing summaries are conditional on applicability and successful "
            "completion; missingness can bias their order.", ""]
    write_md("PHASE3A_NORMALIZATION_REVIEW.md", "\n".join(lines))
    return frame, norm_summary


def pairwise_review(primary, norm_summary):
    counts = Counter()
    by_task = defaultdict(Counter)
    examples = []
    for family_id, group in primary[primary.status == "COMPLETED"].groupby("family_id"):
        task = group.task_type.iloc[0]
        scores = group.canonical_loss.to_numpy(dtype=float)
        spread = float(np.quantile(scores, .9) - np.quantile(scores, .1)) if len(scores) > 1 else math.nan
        for a, b in itertools.combinations(group.itertuples(), 2):
            if len(a.fold_metrics) != len(b.fold_metrics):
                continue
            diffs = np.asarray(a.fold_metrics, dtype=float) - np.asarray(b.fold_metrics, dtype=float)
            # Binary fold metrics are AUC (higher better); other metrics are losses.
            if task == "BINARY":
                diffs = -diffs
            if not np.isfinite(diffs).all():
                continue
            gap = float(a.canonical_loss - b.canonical_loss)
            near = bool(np.isfinite(spread) and spread >= 1e-6 and abs(gap) <= .05 * spread)
            agreement = float(np.mean(np.sign(diffs) == np.sign(gap))) if gap != 0 else 0.0
            fold_se = float(np.std(diffs, ddof=1) / np.sqrt(len(diffs))) if len(diffs) > 1 else math.nan
            fold_signal = bool(np.isfinite(fold_se) and fold_se > 0
                               and abs(float(np.mean(diffs))) > 2 * fold_se)
            kind = ("PREPROCESSING_ONLY" if a.learner_id == b.learner_id
                    and a.preprocessing_program_id != b.preprocessing_program_id else
                    "SAME_LEARNER" if a.learner_id == b.learner_id else "CROSS_LEARNER")
            by_task[task][kind] += 1
            counts["pairs"] += 1
            counts["near_best_tolerance_pairs"] += near
            counts["fold_sign_agreement_at_least_80pct"] += agreement >= .8
            counts["difference_exceeds_two_descriptive_fold_se"] += fold_signal
            counts["discordant_fold_sign_pairs"] += 0 < agreement < .8
            if len(examples) < 8 and near:
                examples.append({"family_id": family_id, "candidate_a": a.candidate_id,
                                 "candidate_b": b.candidate_id, "absolute_gap": abs(gap),
                                 "paired_fold_sign_agreement": agreement})
    write_md("PHASE3A_PAIRWISE_UNCERTAINTY_REPORT.md",
             "# Phase 3A pairwise uncertainty review\n\n"
             f"Successful-candidate pairs with aligned fold metrics: {counts['pairs']}. "
             f"Within the exploratory 5% spread tolerance: {counts['near_best_tolerance_pairs']}. "
             f"At least 80% paired-fold sign agreement: {counts['fold_sign_agreement_at_least_80pct']}; "
             f"mean difference exceeds two descriptive fold standard errors: "
             f"{counts['difference_exceeds_two_descriptive_fold_se']}.\n\n"
             "Pair types by task: " + json.dumps({t: dict(c) for t, c in by_task.items()}, sort_keys=True) + "\n\n"
             "Fold-paired signs are descriptive, not independent-row confidence intervals. "
             "Candidate pairs within a family share data and folds; uncertainty for selector gains is "
             "resampled by family. Close or discordant pairs should remain soft or unlabeled.\n\n"
             "Illustrative near ties (not a training corpus): " + json.dumps(examples, sort_keys=True))
    return counts


def rank_training_targets(primary):
    completed = primary[primary.status == "COMPLETED"].copy()
    completed["rank_percentile"] = completed.groupby("family_id")["canonical_loss"].rank(
        method="average", ascending=True)
    counts = completed.groupby("family_id")["candidate_id"].transform("count")
    completed["rank_percentile"] = (completed["rank_percentile"] - 1) / (counts - 1).clip(lower=1)
    completed["family_weight"] = 1 / counts
    return completed


def static_orders(train_all, train_good, task, configs, fold):
    ids = [c["candidate_id"] for c in configs]
    task_good = train_good[train_good.task_type == task]
    task_all = train_all[train_all.task_type == task]
    global_score = train_good.groupby("candidate_id").rank_percentile.mean().to_dict()
    task_score = task_good.groupby("candidate_id").rank_percentile.mean().to_dict()
    learner_score = train_good.groupby("learner_id").rank_percentile.mean().to_dict()
    success_rate = task_all.assign(ok=task_all.status == "COMPLETED").groupby("candidate_id").ok.mean().to_dict()
    runtime = task_all.groupby("candidate_id").runtime_seconds.median().to_dict()
    median_runtime = float(task_all.runtime_seconds.median())
    by_id = {c["candidate_id"]: c for c in configs}
    orders = {}
    orders["GLOBAL_BEST_CANDIDATES"] = sorted(ids, key=lambda c: (global_score.get(c, math.inf), c))
    orders["TASK_SPECIFIC_PORTFOLIO"] = sorted(ids, key=lambda c: (task_score.get(c, math.inf), c))
    orders["LEARNER_PRIOR_PORTFOLIO"] = sorted(
        ids, key=lambda c: (learner_score.get(by_id[c]["learner_id"], math.inf),
                            task_score.get(c, math.inf), c))
    ordered = orders["TASK_SPECIFIC_PORTFOLIO"]
    first, rest, seen = [], [], set()
    for cid in ordered:
        learner = by_id[cid]["learner_id"]
        (first if learner not in seen else rest).append(cid)
        seen.add(learner)
    orders["DIVERSITY_AWARE_PORTFOLIO"] = first + rest
    orders["COST_AWARE_PORTFOLIO"] = sorted(
        ids, key=lambda c: (
            task_score.get(c, 1.0) + .35 * (1 - success_rate.get(c, 0)) +
            .05 * (runtime.get(c, median_runtime) / max(median_runtime, 1.0)), c))
    rng = random.Random(SEED + fold * 100 + {"BINARY": 1, "MULTICLASS": 2, "REGRESSION": 3}[task])
    orders["RANDOM_CANDIDATE_SELECTION"] = ids.copy()
    rng.shuffle(orders["RANDOM_CANDIDATE_SELECTION"])
    return orders, {"training_task_median_runtime_seconds": median_runtime,
                    "training_candidate_runtime_p75_seconds": float(task_all.runtime_seconds.quantile(.75))}


def feature_matrix(train_good, keys, family_ids, feature_source, feature_columns,
                   medians=None, scales=None, mapping=None):
    if mapping is None:
        mapping = {key: i for i, key in enumerate(sorted(set(
            train_good.task_type.astype(str) + "|" + train_good.candidate_id.astype(str))))}
    if medians is None:
        source = feature_source.loc[sorted(set(train_good.family_id))]
        medians = source[list(feature_columns)].median(numeric_only=True).fillna(0)
        filled = source[list(feature_columns)].fillna(medians)
        scales = filled.std(ddof=0).replace(0, 1).fillna(1)
    family_x = feature_source.loc[family_ids, list(feature_columns)].fillna(medians)
    family_x = ((family_x - medians) / scales).replace([np.inf, -np.inf], 0).fillna(0).to_numpy(dtype=float)
    row_idx = np.arange(len(keys))
    column_idx = np.asarray([mapping[k] for k in keys])
    base = sparse.csr_matrix((np.ones(len(keys)), (row_idx, column_idx)),
                             shape=(len(keys), len(mapping)))
    blocks = [base] + [base.multiply(family_x[:, j, None]).tocsr()
                       for j in range(family_x.shape[1])]
    return sparse.hstack(blocks, format="csr"), medians, scales, mapping


def fit_profile_model(train_good, feature_source, feature_columns):
    keys = list(train_good.task_type.astype(str) + "|" + train_good.candidate_id.astype(str))
    X, medians, scales, mapping = feature_matrix(
        train_good, keys, list(train_good.family_id), feature_source, feature_columns)
    model = Ridge(alpha=20.0, solver="lsqr")
    model.fit(X, train_good.rank_percentile.to_numpy(dtype=float),
              sample_weight=train_good.family_weight.to_numpy(dtype=float) * len(train_good))
    return model, medians, scales, mapping


def profile_order(model_pack, train_good, feature_source, feature_columns, family_id, task,
                  configs, feature_family_id=None):
    model, medians, scales, mapping = model_pack
    ids = [c["candidate_id"] for c in configs]
    keys = [task + "|" + cid for cid in ids]
    chosen_family = feature_family_id or family_id
    X, _, _, _ = feature_matrix(
        train_good, keys, [chosen_family] * len(ids), feature_source,
        feature_columns, medians=medians, scales=scales, mapping=mapping)
    values = model.predict(X)
    return [cid for _, cid in sorted(zip(values, ids), key=lambda x: (x[0], x[1]))]


def evaluate_order(family, task, method, k, order, outcomes, runtime_p75):
    complete = [row for row in outcomes.values() if row.status == "COMPLETED"]
    best = min((float(row.canonical_loss) for row in complete), default=math.nan)
    losses = np.asarray([float(row.canonical_loss) for row in complete])
    spread = float(np.quantile(losses, .9) - np.quantile(losses, .1)) if len(losses) else math.nan
    median_gap = float(np.median(losses) - best) if len(losses) else math.nan
    picked = [outcomes[cid] for cid in order[:k]]
    selected = [row for row in picked if row.status == "COMPLETED"
                and (method != "BUDGETED_ORACLE" or float(row.runtime_seconds) <= runtime_p75)]
    selected_loss = min((float(row.canonical_loss) for row in selected), default=math.nan)
    regret = selected_loss - best if selected else math.nan
    norm = regret / spread if selected and np.isfinite(spread) and spread >= 1e-6 else math.nan
    near_best = bool(regret <= .05 * spread) if np.isfinite(norm) else None
    gap_closed = 1 - regret / median_gap if selected and median_gap >= 1e-6 else math.nan
    cost = sum(float(row.runtime_seconds or 0) for row in picked)
    budget_loss = math.nan
    elapsed = 0.0
    compute_to_near = math.nan
    under_budget = []
    for row in picked:
        elapsed += float(row.runtime_seconds or 0)
        if row.status == "COMPLETED":
            if elapsed <= 300:
                under_budget.append(float(row.canonical_loss))
            if np.isnan(compute_to_near) and np.isfinite(spread) and spread >= 1e-6 and float(row.canonical_loss) - best <= .05 * spread:
                compute_to_near = elapsed
    if under_budget:
        budget_loss = min(under_budget)
    return {"family_id": family, "task_type": task, "method": method, "k": k,
            "oracle_upper_bound": method in ("FAMILY_ORACLE", "BUDGETED_ORACLE"),
            "selected_candidate_ids": order[:k], "selected_completed": len(selected),
            "attempted": len(picked), "regret": regret, "normalized_regret": norm,
            "near_best_recall": near_best, "oracle_gap_closed": gap_closed,
            "observed_runtime_seconds": cost,
            "budgeted_downstream_loss_300s": budget_loss,
            "compute_to_near_best_seconds": compute_to_near,
            "normalized_defined": bool(np.isfinite(norm)),
            "predictive_outcome_supported": bool(selected)}


def run_baselines(primary, profiles, landmarks, families, universes, folds):
    family_by_id = {f["family_id"]: f for f in families}
    good = rank_training_targets(primary)
    feature_source = profiles[list(PROFILE_COLS)]
    landmark_source = profiles[list(PROFILE_COLS)].join(landmarks[list(LANDMARK_COLS)])
    results = []
    for fold in folds:
        train_ids = set(fold["train_family_ids"])
        train_all = primary[primary.family_id.isin(train_ids)]
        train_good = good[good.family_id.isin(train_ids)]
        profile_model = fit_profile_model(train_good, feature_source, PROFILE_COLS)
        landmark_model = fit_profile_model(train_good, landmark_source, PROFILE_COLS + LANDMARK_COLS)
        test_by_task = defaultdict(list)
        for fid in fold["test_family_ids"]:
            test_by_task[family_by_id[fid]["task_type"]].append(fid)
        shuffle_map = {}
        for task, ids in test_by_task.items():
            shuffled = ids.copy()
            random.Random(SEED + fold["fold"] * 17 + len(ids)).shuffle(shuffled)
            if len(ids) > 1 and all(a == b for a, b in zip(ids, shuffled)):
                shuffled = shuffled[1:] + shuffled[:1]
            shuffle_map.update(dict(zip(ids, shuffled)))
        for task, ids in test_by_task.items():
            key = "regression" if task == "REGRESSION" else "classification"
            configs = universes[key]["candidate_configs"]
            orders, cost_training = static_orders(train_all, train_good, task, configs, fold["fold"])
            for fid in ids:
                rows = primary[primary.family_id == fid]
                outcomes = {row.candidate_id: row for row in rows.itertuples()}
                orders_local = dict(orders)
                orders_local["PROFILE_RIDGE_DIAGNOSTIC"] = profile_order(
                    profile_model, train_good, feature_source, PROFILE_COLS, fid, task, configs)
                orders_local["PROFILE_SHUFFLE_CONTROL"] = profile_order(
                    profile_model, train_good, feature_source, PROFILE_COLS, fid, task, configs,
                    feature_family_id=shuffle_map[fid])
                orders_local["LANDMARK_RIDGE_DIAGNOSTIC"] = profile_order(
                    landmark_model, train_good, landmark_source, PROFILE_COLS + LANDMARK_COLS,
                    fid, task, configs)
                ranked_success = sorted((float(row.canonical_loss), row.candidate_id)
                                        for row in outcomes.values() if row.status == "COMPLETED")
                ranked_ids = [cid for _, cid in ranked_success]
                remainder = [c["candidate_id"] for c in configs if c["candidate_id"] not in ranked_ids]
                orders_local["FAMILY_ORACLE"] = ranked_ids + remainder
                cap = cost_training["training_candidate_runtime_p75_seconds"]
                affordable = [(float(row.canonical_loss), row.candidate_id)
                              for row in outcomes.values()
                              if row.status == "COMPLETED" and float(row.runtime_seconds) <= cap]
                affordable_ids = [cid for _, cid in sorted(affordable)]
                orders_local["BUDGETED_ORACLE"] = affordable_ids + [
                    c["candidate_id"] for c in configs if c["candidate_id"] not in affordable_ids]
                for method, order in orders_local.items():
                    if set(order) != set(outcomes) or len(order) != len(outcomes):
                        raise ValueError("Baseline order does not cover the sealed task universe")
                    for k in KS:
                        item = evaluate_order(fid, task, method, k, order, outcomes, cap)
                        item["fold"] = fold["fold"]
                        item["training_families"] = len(train_ids)
                        results.append(item)
    frame = pd.DataFrame(results)
    frame.to_parquet(P3 / "PHASE3A_STATIC_PORTFOLIO_RESULTS.parquet", index=False)
    return frame


def bootstrap_mean(values, seed=SEED, repeats=2000):
    values = np.asarray(values, dtype=float)
    if len(values) < 2:
        return math.nan, math.nan
    rng = np.random.default_rng(seed)
    samples = rng.choice(values, size=(repeats, len(values)), replace=True).mean(axis=1)
    return tuple(map(float, np.quantile(samples, [.025, .975])))


def summarize_baselines(results):
    summary = []
    for (task, method, k), frame in results.groupby(["task_type", "method", "k"]):
        supported = frame[np.isfinite(frame.normalized_regret)]
        summary.append({"task_type": task, "method": method, "k": int(k),
                        "families": len(frame), "predictive_supported": int(frame.predictive_outcome_supported.sum()),
                        "normalized_supported": len(supported),
                        "mean_normalized_regret": float(supported.normalized_regret.mean())
                        if len(supported) else None,
                        "near_best_recall_supported": int(supported.near_best_recall.eq(True).sum()),
                        "budgeted_loss_supported": int(frame.budgeted_downstream_loss_300s.notna().sum()),
                        "compute_to_near_best_supported": int(frame.compute_to_near_best_seconds.notna().sum())})
    out = pd.DataFrame(summary)
    compare = results[(results.k == 3) & results.method.isin(
        ["PROFILE_RIDGE_DIAGNOSTIC", "TASK_SPECIFIC_PORTFOLIO",
         "PROFILE_SHUFFLE_CONTROL", "LEARNER_PRIOR_PORTFOLIO",
         "LANDMARK_RIDGE_DIAGNOSTIC", "DIVERSITY_AWARE_PORTFOLIO"])]
    wide = compare.pivot(index="family_id", columns="method", values="normalized_regret")
    def contrast(a, b):
        pair = wide[[a, b]].dropna()
        difference = pair[a] - pair[b]
        lo, hi = bootstrap_mean(difference.to_numpy())
        return {"matched_families": len(pair), "mean_delta": float(difference.mean()),
                "family_bootstrap_95pct": [lo, hi],
                "direction": "negative favors first method"}
    comparisons = {
        "profile_vs_static": contrast("PROFILE_RIDGE_DIAGNOSTIC", "TASK_SPECIFIC_PORTFOLIO"),
        "profile_vs_shuffle": contrast("PROFILE_RIDGE_DIAGNOSTIC", "PROFILE_SHUFFLE_CONTROL"),
        "profile_vs_learner_prior": contrast("PROFILE_RIDGE_DIAGNOSTIC", "LEARNER_PRIOR_PORTFOLIO"),
        "profile_vs_diversity_static": contrast("PROFILE_RIDGE_DIAGNOSTIC", "DIVERSITY_AWARE_PORTFOLIO"),
        "landmark_vs_static": contrast("LANDMARK_RIDGE_DIAGNOSTIC", "TASK_SPECIFIC_PORTFOLIO"),
    }
    lines = ["# Phase 3A baseline comparison", "",
             "All deployable orders were chosen using training families only within each five-fold split. "
             "Family oracle and budgeted oracle inspect held-out outcomes and are offline upper bounds. "
             "Budgeted oracle admits candidates only under the training-fold task-specific p75 per-cell runtime; "
             "this is distinct from the separate cumulative 300-second policy diagnostic.",
             "Primary endpoint: normalized regret@3. Negative paired delta favors the first method. "
             "A practically meaningful improvement was declared as at least −0.02 before analysis.", ""]
    for name, row in comparisons.items():
        lines += [f"- {name}: matched families {row['matched_families']}, mean delta "
                  f"{row['mean_delta']:.5f}, family-bootstrap 95% interval "
                  f"[{row['family_bootstrap_95pct'][0]:.5f}, {row['family_bootstrap_95pct'][1]:.5f}]"]
    lines += ["", "## Per-task method results", "", out.to_markdown(index=False),
              "", "Denominators exclude families without a completed selected candidate or with "
              "undefined within-family spread. Candidate-count K differs from the separate 300-second "
              "execution-budget diagnostic. No timed-out metric was imputed."]
    write_md("PHASE3A_BASELINE_COMPARISON.md", "\n".join(lines))
    return comparisons, out


def coverage_report(primary, profiles, families):
    by_family = primary.groupby("family_id").agg(
        completed=("status", lambda s: int((s == "COMPLETED").sum())),
        timeouts=("status", lambda s: int((s == "TIMEOUT").sum())),
        not_applicable=("status", lambda s: int((s == "NOT_APPLICABLE").sum())))
    zero_ids = set(by_family.index[by_family.completed == 0])
    positive_ids = set(by_family.index) - zero_ids
    family_by_id = {f["family_id"]: f for f in families}
    def describe(ids):
        subset = [family_by_id[fid] for fid in ids]
        return {"families": len(subset), "by_task": dict(Counter(f["task_type"] for f in subset)),
                "median_rows": float(np.median([f["materialized_rows"] for f in subset])),
                "median_features": float(np.median([f["materialized_features"] for f in subset])),
                "source_counts": dict(Counter(f["source"] for f in subset))}
    reasons = primary[primary.status != "COMPLETED"].groupby(
        ["status", "failure_reason"]).size().sort_values(ascending=False).head(20)
    by_learner = primary.groupby(["learner_id", "status"]).size().unstack(fill_value=0)
    lines = ["# Phase 3A censoring and coverage", "",
             "Predictive quality, applicability, reliability, and execution cost remain distinct outcomes.",
             f"Primary: {int((primary.status == 'COMPLETED').sum())} completed; "
             f"{int((primary.status == 'TIMEOUT').sum())} timeout; "
             f"{int((primary.status == 'FIT_EXCEPTION').sum())} fit exception; "
             f"{int((primary.status == 'NOT_APPLICABLE').sum())} not applicable.", "",
             "Zero-success family stratum: " + json.dumps(describe(zero_ids), sort_keys=True),
             "At-least-one-success stratum: " + json.dumps(describe(positive_ids), sort_keys=True), "",
             "The ten zero-success families remain in the 184-family registry. They provide reliability, "
             "applicability, and coverage evidence but no winner/loser selection labels. "
             "Seven have unsupported text or datetime feature views; three are censored by the 150-second budget. "
             "Generalization claims from the 174 labeled families must name this restriction.", "",
             "## Failure reasons", "", reasons.to_string(), "",
             "## Learner status counts", "", by_learner.to_string(), "",
             "Timeouts are not worst-case predictive losses. A future budget-aware system may need "
             "a quality score, an applicability mask, a success probability, and a runtime prediction "
             "as separate outputs."]
    write_md("PHASE3A_CENSORING_AND_COVERAGE_REPORT.md", "\n".join(lines))
    return {"zero_success": len(zero_ids), "labeled": len(positive_ids),
            "zero_family_ids": sorted(zero_ids)}


def confirmation_review(primary, confirmation):
    joined = primary[primary.status == "COMPLETED"].merge(
        confirmation, on=["family_id", "candidate_id"], suffixes=("_primary", "_confirmation"))
    both = joined[joined.status_confirmation == "COMPLETED"].copy()
    if len(both) != 1382:
        raise ValueError("Confirmation success join drift")
    family_stats = []
    for fid, group in both.groupby("family_id"):
        task = group.task_type_primary.iloc[0]
        x = group.canonical_loss_primary.to_numpy(dtype=float)
        y = group.canonical_loss_confirmation.to_numpy(dtype=float)
        spread = float(np.quantile(x, .9) - np.quantile(x, .1)) if len(x) > 1 else math.nan
        rank_correlation = float(spearmanr(x, y).statistic) if len(x) >= 3 and len(set(x)) > 1 and len(set(y)) > 1 else math.nan
        family_stats.append({"family_id": fid, "task_type": task, "confirmed_successes": len(group),
                             "rank_spearman": rank_correlation,
                             "best_primary_selected_candidate": group.loc[group.canonical_loss_primary.idxmin(), "candidate_id"],
                             "best_confirmation_candidate": group.loc[group.canonical_loss_confirmation.idxmin(), "candidate_id"],
                             "best_changed": group.loc[group.canonical_loss_primary.idxmin(), "candidate_id"] !=
                                             group.loc[group.canonical_loss_confirmation.idxmin(), "candidate_id"],
                             "mean_confirmation_minus_primary": float(np.mean(y - x)),
                             "mean_normalized_shift": float(np.mean(y - x) / spread)
                             if np.isfinite(spread) and spread >= 1e-6 else math.nan})
    data = pd.DataFrame(family_stats)
    full = int((data.confirmed_successes == 8).sum())
    partial = int((data.confirmed_successes < 8).sum())
    lines = ["# Phase 3A confirmation bias review", "",
             f"Strict-eight eligible families: 173; all eight successful: {full}; partial: {partial}; "
             "ineligible: 11. Two confirmation cells timed out in the same partial family.",
             "Confirmation evaluates only the primary-selected top eight. It is not a dense second "
             "matrix and does not establish the global oracle over all candidates.", "",
             f"Among families with at least one successful confirmation: "
             f"best candidate changed in {int(data.best_changed.sum())}/{len(data)}; "
             f"median within-selected rank Spearman "
             f"{float(data.rank_spearman.median()):.4f}.",
             "Mean confirmation-minus-primary shifts by task (canonical loss units, not pooled):"]
    for task, frame in data.groupby("task_type"):
        lines.append(f"- {task}: {len(frame)} families; median shift "
                     f"{float(frame.mean_confirmation_minus_primary.median()):.6g}; "
                     f"median rank Spearman {float(frame.rank_spearman.median()):.4f}")
    lines += ["", "Primary top-eight selection induces optimism and winner's curse. "
              "Family-level shifts and rank changes are descriptive; confirmation timeouts are censored. "
              "The seven-success family has no strict-eight confirmation. "
              "No confirmation score is used to train a baseline order."]
    write_md("PHASE3A_CONFIRMATION_BIAS_REVIEW.md", "\n".join(lines))
    return {"full_families": full, "partial_families": partial,
            "best_changed": int(data.best_changed.sum()),
            "median_rank_spearman": float(data.rank_spearman.median())}


def unsupervised_review():
    sections = ["# Phase 3A separate unsupervised track review", "",
                "These are development-only evidence tracks. They are not combined into one ranking "
                "or claimed as production integration. KNOWN_K remains a separate unstarted study.", ""]
    counts = {}
    for name, folder in (("UNKNOWN_K_CLUSTERING", "CLUSTERING"),
                         ("ANOMALY", "ANOMALY"),
                         ("DIMENSIONALITY_REDUCTION", "DIMENSIONALITY_REDUCTION")):
        rows = [read(path) for path in (OUT / folder / "RECEIPTS").rglob("*.json")]
        status = Counter(r["status"] for r in rows)
        good = [r for r in rows if r["status"] == "COMPLETED"]
        counts[name] = {"families": len(set(r["family_id"] for r in rows)),
                        "receipts": len(rows), "status_counts": dict(status)}
        sections += [f"## {name}", "",
                     f"Families {counts[name]['families']}; receipts {len(rows)}; status counts "
                     + json.dumps(dict(status), sort_keys=True) + "."]
        if name == "UNKNOWN_K_CLUSTERING":
            correlations = []
            for _, group in itertools.groupby(sorted(good, key=lambda r: r["family_id"]), key=lambda r: r["family_id"]):
                values = list(group)
                pairs = [(r["metrics"].get("silhouette"), r["metrics"].get("ami")) for r in values]
                pairs = [(a, b) for a, b in pairs if a is not None and b is not None
                         and np.isfinite(a) and np.isfinite(b)]
                if len(pairs) >= 3 and len(set(a for a, _ in pairs)) > 1 and len(set(b for _, b in pairs)) > 1:
                    correlations.append(float(spearmanr(*zip(*pairs)).statistic))
            sections += [f"Within-family silhouette versus external AMI: {len(correlations)} "
                         f"supported families, median Spearman "
                         f"{float(np.median(correlations)):.4f}." if correlations else
                         "No families support a finite silhouette/AMI rank comparison.",
                         "Ground-truth labels were evaluator-only; internal and external metrics "
                         "can disagree. No UNKNOWN_K result is reinterpreted as KNOWN_K."]
        elif name == "ANOMALY":
            prevalence = [r["metrics"]["anomaly_prevalence"] for r in good]
            roc = [r["metrics"]["roc_auc"] for r in good]
            pr = [r["metrics"]["pr_auc"] for r in good]
            sections += [f"Median ROC-AUC {float(np.median(roc)):.4f}; median PR-AUC "
                         f"{float(np.median(pr)):.4f}; median prevalence "
                         f"{float(np.median(prevalence)):.4f}. "
                         "PR-AUC must be interpreted against prevalence; labels were evaluator-only."]
        else:
            errors = [r["metrics"].get("reconstruction_error") for r in good]
            errors = [x for x in errors if x is not None and np.isfinite(x)]
            variance = [r["metrics"].get("explained_variance") for r in good]
            variance = [x for x in variance if x is not None and np.isfinite(x)]
            reasons = Counter(r.get("reason") for r in rows if r["status"] != "COMPLETED")
            sections += [f"Finite reconstruction-error evaluations: {len(errors)}; finite "
                         f"explained-variance evaluations: {len(variance)}. "
                         "Raw reconstruction errors are not pooled across datasets.",
                         "Inapplicability reasons: " + json.dumps(dict(reasons), sort_keys=True)]
        sections += [""]
    write_md("PHASE3A_UNSUPERVISED_TRACK_REVIEW.md", "\n".join(sections))
    return counts


def finish_reports(frozen, manifest, folds, primary, profiles, families, results,
                   comparisons, baseline_summary, coverage, confirmation, unsup, pair_counts):
    main = comparisons["profile_vs_static"]
    shuffle = comparisons["profile_vs_shuffle"]
    landmark = comparisons["landmark_vs_static"]
    ci = main["family_bootstrap_95pct"]
    if main["matched_families"] < 30 or not all(np.isfinite(ci)):
        signal = "INCONCLUSIVE_INSUFFICIENT_MATCHED_FAMILIES"
    elif ci[1] < -.02 and shuffle["mean_delta"] < 0:
        signal = "PRACTICALLY_MEANINGFUL_DEVELOPMENT_SIGNAL"
    elif ci[1] < 0:
        signal = "SMALL_DEVELOPMENT_SIGNAL"
    else:
        signal = "NOT_DEMONSTRATED"
    label_free = list(PROFILE_COLS)
    label_dependent = [c for c in ("class_balance_min_fraction", "mutual_information_max",
                                  "mutual_information_mean", "target_entropy", "target_kurtosis",
                                  "target_skew") if c in profiles.columns]
    other_label_free = [c for c in ("abs_correlation_mean", "pca_spectrum_top5",
                                   "train_rows_used") if c in profiles.columns]
    write_md("PHASE3A_PROFILE_SIGNAL_ANALYSIS.md",
             "# Phase 3A profile signal\n\n"
             "The fixed-alpha ridge diagnostic uses candidate-by-profile interactions with "
             "training-family-only fitting. It is exploratory and has no saved checkpoint.\n\n"
             "Label-free structural features used: " + ", ".join(label_free) + ".\n\n"
             "Other label-free profile fields not used in this fixed diagnostic: "
             + ", ".join(other_label_free) + ".\n\n"
             "Profile fields requiring labels or training-partition outcome custody: "
             + ", ".join(label_dependent) + ". Landmark scores are evaluated separately "
             "and require a permitted training-partition landmarker pass at inference.\n\n"
             "Matched family-level normalized regret@3 contrasts (negative favors first):\n\n"
             + "\n".join(f"- {k}: {json.dumps(v, sort_keys=True)}"
                         for k, v in comparisons.items()) +
             f"\n\nDataset-conditioning conclusion: **{signal}**. A profile-shuffle result "
             "close to the unshuffled result weakens any conditioning claim. "
             "No confirmatory reserve was used.")
    write_md("PHASE3A_SELECTOR_TRAINING_DESIGN.md",
             "# Phase 3A selector training design; no training authorized\n\n"
             "Prediction-time inputs: task type, sealed candidate identity and parameters, "
             "label-free dataset structure, an applicability mask, and separately budgeted "
             "training-partition landmark evidence if authorized. No held-out candidate outcomes, "
             "protected confirmatory labels, or whole-dataset OOF scores may enter inference features.\n\n"
             "Potential outputs: per-candidate expected predictive regret, success probability, "
             "runtime distribution, and an ordered shortlist. Keep these as separate targets. "
             "Candidates with TIMEOUT or NOT_APPLICABLE have no predictive-quality label.\n\n"
             "Most justified provisional objective: family-weighted pointwise normalized rank/regret "
             "with uncertainty-aware pairwise comparisons only for stable non-tied pairs, "
             "optimized for shortlist regret@3 under matched compute. "
             "The normalization remains unsettled; do not export a corpus yet.\n\n"
             "Evaluation: five family-disjoint folds, task-stratified; compare against task-specific "
             "static, learner prior, diversity, cost-aware, random, and oracle references at K=1/3/5/8. "
             "Tune hyperparameters only inside training families; reserve an outer family fold for evaluation.\n\n"
             "H0: conditioning adds no useful gain beyond matched static/learner priors. "
             "H1: it reduces family-level normalized regret@3 by at least 0.02 on independent "
             "development families, with a family-bootstrap 95% interval below zero and a profile "
             "shuffle control that degrades. This threshold was declared before baseline execution.\n\n"
             "Before another Qwen adapter: demonstrate stable family-level gains, explain missingness "
             "on ten unlabeled families, validate feature custody, beat static and learner-prior baselines "
             "under actual runtime budgets, choose a robust normalization, and obtain a new approval. "
             "No production meta-ranker or LLM checkpoint is made in Phase 3A.")
    exposure = {"schema_version": "1.0", "accepted_warehouse_sha256": frozen["manifest_sha256"],
                "development_family_ids": sorted(f["family_id"] for f in families),
                "development_dataset_ids": sorted(f["dataset_id"] for f in families),
                "family_count": len(families), "phase3a_folds": 5,
                "confirmatory_family_count": 0,
                "science_r6_worktree_modified": False,
                "purpose": "Reconcile later against independent Science/R6 E1–E6 family graph."}
    atomic_write(P3 / "PHASE3A_DEVELOPMENT_EXPOSURE.json", exposure)
    qc = {"schema_version": "1.0", "status": "READY_FOR_HUMAN_REVIEW",
          "protocol_sha256": sha(P3 / "PHASE3A_PROTOCOL.md"),
          "acceptance_sha256": frozen["acceptance_sha256"],
          "accepted_warehouse_manifest_sha256": frozen["manifest_sha256"],
          "family_disjoint_verified": all(not set(f["train_family_ids"]) & set(f["test_family_ids"]) for f in folds),
          "folds": len(folds), "development_families": len(families),
          "primary_successful_evaluations": int((primary.status == "COMPLETED").sum()),
          "no_selection_label_families": coverage["zero_success"],
          "strict_eight_confirmation": confirmation,
          "pairwise_descriptive_pairs": pair_counts["pairs"],
          "static_baseline_methods": sorted(set(results.method) -
                                            {"PROFILE_RIDGE_DIAGNOSTIC", "PROFILE_SHUFFLE_CONTROL",
                                             "LANDMARK_RIDGE_DIAGNOSTIC", "FAMILY_ORACLE", "BUDGETED_ORACLE"}),
          "k_values": list(KS), "profile_shuffle_control": True,
          "learner_prior_baseline": True, "profile_signal": signal,
          "primary_endpoint": "MATCHED_FAMILY_NORMALIZED_REGRET_AT_3",
          "primary_contrast": main,
          "unsupervised_tracks": unsup,
          "confirmatory_families_consumed": 0,
          "historical_phase2b_qc_sha256": sha(OUT / "PHASE2B_QC_REPORT.json"),
          "phase0_artifacts_modified": False, "phase1_artifacts_modified": False,
          "phase2_historical_qc_modified": False,
          "llm_training_executed": False, "production_meta_ranker_trained": False,
          "phase4_started": False}
    atomic_write(P3 / "PHASE3A_QC_REPORT.json", qc)
    task_static = baseline_summary[(baseline_summary.method == "TASK_SPECIFIC_PORTFOLIO")
                                   & (baseline_summary.k == 3)]
    static_values = "; ".join(
        f"{row.task_type} {row.mean_normalized_regret:.4f} on {row.normalized_supported} families"
        for row in task_static.itertuples())
    diversity_reg = baseline_summary[(baseline_summary.task_type == "REGRESSION")
                                     & (baseline_summary.method == "DIVERSITY_AWARE_PORTFOLIO")
                                     & (baseline_summary.k == 3)].iloc[0]
    write_md("PHASE3A_REPORT.md",
             "# Phase 3A scientific analysis\n\n"
             f"Status: READY_FOR_HUMAN_REVIEW. Accepted Phase-2B manifest SHA-256: "
             f"`{frozen['manifest_sha256']}`. Original QC and seals remain unchanged.\n\n"
             "1. **Enough evidence to train?** There are 174 families with primary selection evidence "
             "and 10 with none. The warehouse supports controlled selector research, but this Phase 3A "
             "diagnostic does not demonstrate a dataset-conditioned gain sufficient to justify a new LLM.\n"
             f"2. **Do meta-features help?** Dataset-conditioning signal: {signal}. "
             f"Profile versus task-static normalized regret@3 delta {main['mean_delta']:.5f} "
             f"on {main['matched_families']} matched families, family-bootstrap 95% interval "
             f"[{ci[0]:.5f}, {ci[1]:.5f}]. Landmark versus static delta "
             f"{landmark['mean_delta']:.5f}.\n"
             f"3. **Static portfolio strength:** Task-specific static normalized regret@3: "
             f"{static_values}. The diversity static portfolio reaches "
             f"{diversity_reg.mean_normalized_regret:.4f} on "
             f"{diversity_reg.normalized_supported} regression families. "
             "See the baseline comparison for all methods, K values, and denominators.\n"
             "4. **Potential learned benefit:** This fixed diagnostic shows no positive "
             "profile gain over the matched static portfolio. The family oracle shows possible "
             "headroom, but it is an outcome-aware upper bound and does not establish "
             "achievable learned benefit on unseen families.\n"
             "5. **Objective:** Family-weighted shortlist regret@3 with separate reliability/cost "
             "heads is the provisional design. Hard pairwise labels for near ties are unjustified.\n"
             "6. **Before Qwen:** Prove robust family-level gain over static/learner priors, "
             "profile-shuffle degradation, runtime-budget gain, feature custody, and a stable "
             "normalization; then request a separate training decision.\n"
             "7. **Unsupervised:** UNKNOWN_K clustering, anomaly, and dimensionality reduction "
             "can enter separate selector-design studies with censoring. KNOWN_K requires a "
             "new sealed study.\n\n"
             "No Modeling LLM, production meta-ranker, Qwen corpus, confirmatory reserve, "
             "or Phase 4 was touched.")
    return qc


def main():
    P3.mkdir(parents=True, exist_ok=True)
    if not (P3 / "PHASE3A_PROTOCOL.md").exists():
        raise ValueError("Predeclared Phase-3A protocol is missing")
    families, universes, frozen, manifest = verify_acceptance()
    folds = family_splits(families, frozen["manifest_sha256"])
    primary, confirmation, profiles, landmarks, configs = load_evidence(families, universes)
    distributions(primary, confirmation, families)
    pair_counts = pairwise_review(primary, {})
    results = run_baselines(primary, profiles, landmarks, families, universes, folds)
    comparisons, baseline_summary = summarize_baselines(results)
    coverage = coverage_report(primary, profiles, families)
    confirmation_stats = confirmation_review(primary, confirmation)
    unsup = unsupervised_review()
    qc = finish_reports(frozen, manifest, folds, primary, profiles, families, results,
                        comparisons, baseline_summary, coverage, confirmation_stats, unsup, pair_counts)
    print(json.dumps({"status": qc["status"], "profile_signal": qc["profile_signal"],
                      "primary_contrast": qc["primary_contrast"],
                      "baseline_rows": len(results)}, sort_keys=True))


if __name__ == "__main__":
    main()
