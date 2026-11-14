"""RESEARCH_ONLY execution of the V6 Mainline Core V1 algorithm.

This module runs the same Core V1 search as ``V6MainlineOrchestrator.run_pipeline``
(4 raw learners, 8 deterministic CatBoost-anchored feature programs, 4 learners on
the selected representation, finalist selection, one locked refit = 17 fits) but
executes each fit in the calling process instead of through a Gate 6 worker.

It is deliberately separate from the production path:
- it never constructs or consults Gate 6 authority, commitments or ledgers;
- it never calls ``guarded_backend_fit`` or writes physical-fit provenance records;
- every result is labelled ``RESEARCH_ONLY_NOT_PRODUCTION_QUALIFIED``.

The caller owns process isolation (CPU affinity, memory rlimit, wall deadline).
Held-out evaluation rows are passed without labels, so the outer evaluation cannot
influence search or selection; scoring is done by an independent scorer.
"""

from __future__ import annotations

import hashlib
import json
import math
import resource
import time
from collections import Counter
from dataclasses import dataclass, field
from numbers import Real
from typing import Any, Mapping, Sequence

import numpy as np

from .canonical import canonical_digest
from .contracts import FeatureValueType, MetricDirection, TaskSpec, TaskType
from .feature_programs import ColumnBinding, FeatureProgram, FeatureSchema, compute_program_static_cost
from .gate6_tier_c import TierCNestedSplitPolicy
from .learner_adapters import (
    _catboost_convert_features,
    _catboost_convert_targets,
    resolve_learner_adapter,
)
from .v6_deterministic_feature_search import DeterministicFeatureProgramGeneratorV1, execute_feature_program
from .v6_mainline import get_core_v1_learner_ids, score_predictions_deterministic, validate_metric_mapping
from .v6_mainline_contracts import CandidateTierTag, RepresentationKind, V6MainlineCandidateEvidence
from .v6_mainline_selection import SELECTION_POLICY_IDENTITY, rank_candidates, select_finalist_candidate


EXECUTION_CLASS = "RESEARCH_ONLY_NOT_PRODUCTION_QUALIFIED"
RESEARCH_CORE_IDENTITY = "V6_MAINLINE_CORE_V1_RESEARCH_INPROCESS/1"
REGRESSION_INNER_POLICY_ID = "RESEARCH_REGRESSION_INNER_HASH_SPLIT_V1"


class ResearchCoreError(Exception):
    """Raised when the research run violates a Core V1 invariant."""


def derive_slot_seed(rule: str, task_id: int, comparator: str, repeat: int, fold: int, root_seed: int) -> int:
    """SHA-256 first four digest bytes of the compact ASCII JSON slot tuple (B0 seed policy)."""
    payload = json.dumps([rule, task_id, comparator, repeat, fold, root_seed], separators=(",", ":"))
    return int.from_bytes(hashlib.sha256(payload.encode("ascii")).digest()[:4], "big")


def rows_digest(row_ids: Sequence[str]) -> str:
    """Digest of a compact JSON array of string row IDs (matches the official split pins)."""
    return hashlib.sha256(json.dumps([str(r) for r in row_ids], separators=(",", ":")).encode("ascii")).hexdigest()


def compute_inner_split(task_spec: TaskSpec, openml_task_id: int,
                        row_ids: Sequence[str], targets: Sequence[Any]) -> tuple[tuple[str, ...], tuple[str, ...]]:
    """Inner fit/validation split of the outer-train partition.

    Classification uses the registered Tier C stratified hash policy unchanged.
    Regression cannot be stratified by label, so the same SHA-256 row score ranks all
    rows and the first floor(20%) become validation.
    """
    policy = TierCNestedSplitPolicy()
    if task_spec.task_type is not TaskType.REGRESSION:
        return policy.compute_inner_split(openml_task_id, [(str(r), str(y)) for r, y in zip(row_ids, targets)])

    def row_score(rid: str) -> str:
        key = f"{REGRESSION_INNER_POLICY_ID}:{policy.inner_seed}:{openml_task_id}:{rid}"
        return hashlib.sha256(key.encode("utf-8")).hexdigest()

    ranked = sorted((str(r) for r in row_ids), key=row_score)
    n_val = max(1, math.floor(policy.inner_validation_fraction * len(ranked)))
    return tuple(ranked[n_val:]), tuple(ranked[:n_val])


def build_core_estimator(adapter: Any, task_type: TaskType) -> Any:
    """Construct the exact estimator that the Core adapter's ``fit`` would construct.

    Mirrors ``learner_adapters`` construction from the adapter's frozen configuration,
    seed and thread limit; parity is covered by tests against the adapter itself.
    """
    cfg = adapter.configuration
    seed = adapter.seed
    threads = adapter.thread_limit
    learner_id = adapter.learner_id
    regression = task_type is TaskType.REGRESSION
    if learner_id in ("logistic_regression", "ridge_regression", "linear_baseline"):
        if regression or learner_id == "ridge_regression":
            from sklearn.linear_model import Ridge
            return Ridge(alpha=float(cfg.get("alpha", 1.0)), solver=str(cfg.get("solver", "auto")), random_state=seed)
        from sklearn.linear_model import LogisticRegression
        return LogisticRegression(
            solver=str(cfg.get("solver", "lbfgs")), C=float(cfg.get("C", 1.0)),
            max_iter=int(cfg.get("max_iter", 100)), random_state=seed, n_jobs=threads,
        )
    if learner_id == "hist_gradient_boosting":
        from sklearn.ensemble import HistGradientBoostingClassifier, HistGradientBoostingRegressor
        cls = HistGradientBoostingRegressor if regression else HistGradientBoostingClassifier
        return cls(
            loss=str(cfg.get("loss", "squared_error" if regression else "log_loss")),
            learning_rate=float(cfg.get("learning_rate", 0.1)), max_iter=int(cfg.get("max_iter", 50)),
            max_leaf_nodes=int(cfg.get("max_leaf_nodes", 31)), min_samples_leaf=int(cfg.get("min_samples_leaf", 20)),
            early_stopping=bool(cfg.get("early_stopping", False)), verbose=int(cfg.get("verbose", 0)),
            random_state=seed,
        )
    if learner_id == "extra_trees":
        from sklearn.ensemble import ExtraTreesClassifier, ExtraTreesRegressor
        cls = ExtraTreesRegressor if regression else ExtraTreesClassifier
        max_depth = cfg.get("max_depth")
        return cls(
            n_estimators=int(cfg.get("n_estimators", 50)),
            criterion=str(cfg.get("criterion", "squared_error" if regression else "gini")),
            max_depth=int(max_depth) if max_depth is not None else None,
            min_samples_split=int(cfg.get("min_samples_split", 2)), min_samples_leaf=int(cfg.get("min_samples_leaf", 1)),
            max_features=cfg.get("max_features", "sqrt"), bootstrap=bool(cfg.get("bootstrap", False)),
            verbose=int(cfg.get("verbose", 0)), random_state=seed, n_jobs=threads,
        )
    if learner_id == "catboost":
        from catboost import CatBoostClassifier, CatBoostRegressor
        default_loss = "RMSE" if regression else ("MultiClass" if task_type is TaskType.MULTICLASS else "Logloss")
        kwargs: dict[str, Any] = {
            "iterations": int(cfg.get("iterations", 50)), "learning_rate": float(cfg.get("learning_rate", 0.1)),
            "depth": int(cfg.get("depth", 6)), "task_type": "CPU", "verbose": 0,
            "allow_writing_files": bool(cfg.get("allow_writing_files", False)), "random_seed": seed,
            "thread_count": threads, "loss_function": str(cfg.get("loss_function", default_loss)),
        }
        if cfg.get("train_dir") is not None:
            kwargs["train_dir"] = str(cfg["train_dir"])
        return (CatBoostRegressor if regression else CatBoostClassifier)(**kwargs)
    raise ResearchCoreError(f"no research estimator mirror for learner {learner_id!r}")


@dataclass
class ResearchFitReceipt:
    coordinate: str
    learner_id: str
    representation_id: str
    phase: str
    status: str
    train_rows: int
    eval_rows: int
    feature_count: int
    wall_seconds: float
    cpu_seconds: float
    peak_rss_bytes: int
    configuration_digest: str
    prediction_digest: str | None = None
    metric_value: float | None = None
    failure: str | None = None


@dataclass
class ResearchCoreResult:
    execution_class: str
    core_identity: str
    selection_policy_identity: str
    seed: int
    thread_limit: int
    task_id: str
    metric_id: str
    metric_direction: str
    class_order: tuple[str, ...]
    inner_fit_rows_digest: str
    inner_validation_rows_digest: str
    outer_train_rows_digest: str
    outer_eval_rows_digest: str
    profile: dict[str, Any]
    leakage_audit: dict[str, Any]
    fit_receipts: list[ResearchFitReceipt]
    feature_programs: list[dict[str, Any]]
    selected_representation: dict[str, Any]
    ranking: list[str]
    finalist: dict[str, Any]
    eval_row_ids: tuple[str, ...]
    eval_predictions: list[list[float]] | None
    degraded_reasons: list[str] = field(default_factory=list)
    wall_seconds: float = 0.0
    physical_fit_count: int = 0
    status: str = "FAILED"


def _is_numeric_column(values: Sequence[Any]) -> bool:
    return all(v is None or (isinstance(v, Real) and not isinstance(v, (bool, np.bool_))) for v in values)


def _peak_rss_bytes() -> int:
    return int(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss) * 1024


class ResearchCoreRunner:
    """In-process Core V1 runner for owner-authorized research experiments."""

    def __init__(self, *, seed: int, thread_limit: int = 2,
                 feature_generator: DeterministicFeatureProgramGeneratorV1 | None = None) -> None:
        if seed < 0 or thread_limit <= 0:
            raise ValueError("seed must be non-negative and thread_limit positive")
        self._seed = seed
        self._threads = thread_limit
        self._feature_generator = feature_generator or DeterministicFeatureProgramGeneratorV1()
        self._receipts: list[ResearchFitReceipt] = []

    def _fit_predict(self, *, coordinate: str, learner_id: str, representation_id: str, phase: str,
                     task_spec: TaskSpec, train_X: np.ndarray, train_y: Sequence[Any],
                     eval_X: np.ndarray) -> tuple[list[list[float]] | None, ResearchFitReceipt]:
        adapter_cls = resolve_learner_adapter(learner_id)
        adapter = adapter_cls(learner_id=learner_id, seed=self._seed, thread_limit=self._threads,
                              task_type=task_spec.task_type)
        receipt = ResearchFitReceipt(
            coordinate=coordinate, learner_id=learner_id, representation_id=representation_id, phase=phase,
            status="FAILED", train_rows=int(train_X.shape[0]), eval_rows=int(eval_X.shape[0]),
            feature_count=int(train_X.shape[1]), wall_seconds=0.0, cpu_seconds=0.0, peak_rss_bytes=0,
            configuration_digest=adapter.configuration_digest,
        )
        wall0, cpu0 = time.perf_counter(), time.process_time()
        try:
            regression = task_spec.task_type is TaskType.REGRESSION
            y = [float(v) for v in train_y] if regression else [str(v) for v in train_y]
            X_fit, y_fit = train_X, np.asarray(y)
            if learner_id == "catboost":
                X_fit = _catboost_convert_features(train_X)
                y_fit = _catboost_convert_targets(y_fit, expected_rows=X_fit.shape[0])
            estimator = build_core_estimator(adapter, task_spec.task_type)
            estimator.fit(X_fit, y_fit)
            values, classes = adapter.predict(estimator, eval_X)
            rows = [list(row) for row in values]
            if not regression:
                order = [str(c) for c in task_spec.class_labels]
                if sorted(classes) != sorted(order):
                    raise ResearchCoreError(f"fitted classes {classes} differ from task class order {order}")
                index = [list(classes).index(c) for c in order]
                rows = [[row[i] for i in index] for row in rows]
            arr = np.asarray(rows, dtype=float)
            if not np.isfinite(arr).all():
                raise ResearchCoreError("non-finite predictions")
            receipt.status = "COMPLETED"
            receipt.prediction_digest = canonical_digest(rows)
            return rows, receipt
        except Exception as exc:  # a failed fit is recorded, never retried
            receipt.failure = f"{type(exc).__name__}: {exc}"[:500]
            return None, receipt
        finally:
            receipt.wall_seconds = time.perf_counter() - wall0
            receipt.cpu_seconds = time.process_time() - cpu0
            receipt.peak_rss_bytes = _peak_rss_bytes()
            self._receipts.append(receipt)

    def _candidate(self, *, coordinate: str, learner_id: str, representation_id: str,
                   representation_kind: RepresentationKind, feature_program_digest: str | None,
                   tier_tags: tuple[CandidateTierTag, ...], task_spec: TaskSpec, split_digest: str,
                   train_X: np.ndarray, train_y: Sequence[Any], eval_X: np.ndarray,
                   eval_y: Sequence[Any], phase: str) -> V6MainlineCandidateEvidence:
        preds, receipt = self._fit_predict(
            coordinate=coordinate, learner_id=learner_id, representation_id=representation_id, phase=phase,
            task_spec=task_spec, train_X=train_X, train_y=train_y, eval_X=eval_X,
        )
        score = None
        if preds is not None:
            try:
                score = score_predictions_deterministic(
                    metric_spec=task_spec.metric, task_type=task_spec.task_type,
                    y_true=[str(v) for v in eval_y] if task_spec.class_labels else list(eval_y),
                    predictions=preds, class_order=tuple(task_spec.class_labels),
                )
            except Exception as exc:
                receipt.status, receipt.failure = "FAILED", f"SCORING_FAILED: {exc}"[:500]
        receipt.metric_value = score
        valid = score is not None and math.isfinite(score)
        return V6MainlineCandidateEvidence(
            candidate_id=coordinate, learner_id=learner_id, learner_config_digest=receipt.configuration_digest,
            representation_id=representation_id, representation_kind=representation_kind,
            feature_program_digest=feature_program_digest, split_digest=split_digest,
            execution_identity=f"research_{coordinate}",
            prediction_evidence_digest=receipt.prediction_digest if valid else None,
            metric_evidence_digest=(canonical_digest({"metric_id": task_spec.metric.metric_id, "score": score,
                                                      "coordinate": coordinate}) if valid else None),
            metric_id=task_spec.metric.metric_id, metric_direction=task_spec.metric.direction,
            metric_value=score if valid else None, cpu_seconds=receipt.cpu_seconds,
            wall_seconds=receipt.wall_seconds, peak_rss_bytes=receipt.peak_rss_bytes, is_valid=valid,
            tier_tags=tier_tags, failure_reason=None if valid else (receipt.failure or "NO_SCORE"),
        )

    def run(self, *, task_spec: TaskSpec, openml_task_id: int, dataset_digest: str,
            train_features: Mapping[str, Sequence[Any]], train_targets: Sequence[Any],
            train_row_ids: Sequence[str], eval_features: Mapping[str, Sequence[Any]],
            eval_row_ids: Sequence[str]) -> ResearchCoreResult:
        """Run Core V1 search on outer-train and predict the unlabeled outer-eval rows."""
        t0 = time.perf_counter()
        self._receipts = []
        validate_metric_mapping(task_spec.task_type, task_spec.metric.metric_id, task_spec.metric.direction)
        train_row_ids = tuple(str(r) for r in train_row_ids)
        eval_row_ids = tuple(str(r) for r in eval_row_ids)
        if (not train_row_ids or len(set(train_row_ids)) != len(train_row_ids)
                or len(set(eval_row_ids)) != len(eval_row_ids) or len(train_targets) != len(train_row_ids)
                or set(train_features) != set(eval_features)
                or any(len(v) != len(train_row_ids) for v in train_features.values())
                or any(len(v) != len(eval_row_ids) for v in eval_features.values())):
            raise ResearchCoreError("intake requires unique, row-aligned train and eval partitions")
        if task_spec.class_labels and any(str(y) not in task_spec.class_labels for y in train_targets):
            raise ResearchCoreError("training labels differ from the declared class order")

        index = {rid: i for i, rid in enumerate(train_row_ids)}
        inner_fit_ids, inner_val_ids = compute_inner_split(task_spec, openml_task_id, train_row_ids, train_targets)

        def subset(ids: Sequence[str]) -> tuple[dict[str, list[Any]], list[Any]]:
            idx = [index[r] for r in ids]
            return ({c: [train_features[c][i] for i in idx] for c in train_features},
                    [train_targets[i] for i in idx])

        inner_fit_feat, inner_fit_y = subset(inner_fit_ids)
        inner_val_feat, inner_val_y = subset(inner_val_ids)
        outer_train_feat, outer_train_y = dict(train_features), list(train_targets)

        # PROFILE and deterministic leakage audit (as Mainline stage 2).
        feature_names = tuple(sorted(train_features))
        numeric_columns = {c for c in feature_names if _is_numeric_column(inner_fit_feat[c])}
        target_str = [str(t) for t in outer_train_y]
        violations = []
        if task_spec.target_column in feature_names:
            violations.append("TARGET_COLUMN_IN_PREDICTORS")
        if any([str(v) for v in outer_train_feat[c]] == target_str for c in feature_names):
            violations.append("EXACT_TARGET_COPY_DETECTED")
        if set(train_row_ids) & set(eval_row_ids):
            violations.append("TRAIN_EVAL_ROW_OVERLAP")
        if (set(inner_fit_ids) | set(inner_val_ids)) != set(train_row_ids) or set(inner_fit_ids) & set(inner_val_ids):
            violations.append("INNER_PARTITION_INVALID")
        if violations:
            raise ResearchCoreError(f"deterministic leakage audit failed: {violations}")
        profile = {
            "row_count": len(train_row_ids), "feature_count": len(feature_names),
            "numeric_count": len(numeric_columns), "categorical_count": len(feature_names) - len(numeric_columns),
            "target_distribution": dict(sorted(Counter(target_str).items())) if task_spec.class_labels else None,
            "constant_columns": [c for c in feature_names if len(set(outer_train_feat[c])) <= 1],
        }
        split_digest = canonical_digest({"inner_fit": rows_digest(inner_fit_ids), "inner_val": rows_digest(inner_val_ids),
                                         "outer_train": rows_digest(train_row_ids), "outer_eval": rows_digest(eval_row_ids)})
        feature_schema = FeatureSchema(
            schema_id=f"schema_{task_spec.task_id}",
            columns=tuple(ColumnBinding(column_id=c, value_type=FeatureValueType.NUMERIC if c in numeric_columns
                                        else FeatureValueType.CATEGORICAL) for c in feature_names),
            dataset_digest=dataset_digest,
        )

        def category_mappings(feats: Mapping[str, Sequence[Any]]) -> dict[str, dict[str, float]]:
            return {c: {cat: float(i + 1) for i, cat in enumerate(sorted({str(v) for v in feats[c] if v is not None}))}
                    for c in feature_names if c not in numeric_columns}

        def to_matrix(feats: Mapping[str, Sequence[Any]], maps: dict[str, dict[str, float]]) -> np.ndarray:
            cols = []
            for c in feature_names:
                if c in numeric_columns:
                    cols.append([float(v) if v is not None and math.isfinite(float(v)) else 0.0 for v in feats[c]])
                else:
                    cols.append([maps[c].get(str(v), 0.0) if v is not None else 0.0 for v in feats[c]])
            return np.column_stack(cols)

        search_maps = category_mappings(inner_fit_feat)
        inner_fit_X = to_matrix(inner_fit_feat, search_maps)
        inner_val_X = to_matrix(inner_val_feat, search_maps)
        learners = get_core_v1_learner_ids(task_spec.task_type)
        degraded: list[str] = []

        # BASELINE_PORTFOLIO (B0/B1): four learners on the raw canonical view.
        raw_candidates = [
            self._candidate(
                coordinate=f"raw_{lid}_eval", learner_id=lid, representation_id="RAW_CANONICAL_FEATURE_VIEW",
                representation_kind=RepresentationKind.RAW_CANONICAL_FEATURE_VIEW, feature_program_digest=None,
                tier_tags=(CandidateTierTag.B0, CandidateTierTag.B1) if lid == "catboost" else (CandidateTierTag.B1,),
                task_spec=task_spec, split_digest=split_digest, train_X=inner_fit_X, train_y=inner_fit_y,
                eval_X=inner_val_X, eval_y=inner_val_y, phase="internal_search",
            )
            for lid in learners
        ]

        # DETERMINISTIC_FEATURE_SEARCH (B2): K=8 programs on the CatBoost anchor.
        gen = self._feature_generator
        yield_result = gen.generate_candidates(schema=feature_schema, inner_fit_features=inner_fit_feat,
                                               inner_fit_targets=inner_fit_y, task_type=task_spec.task_type, target_k=8)
        programs = yield_result.programs
        if len(programs) < 8:
            degraded.append(f"DETERMINISTIC_FEATURE_YIELD_INCOMPLETE (yielded K={len(programs)})")
        scored_programs: list[tuple[float, FeatureProgram, V6MainlineCandidateEvidence]] = []
        for k, prog in enumerate(programs):
            col_fit = execute_feature_program(prog, feature_schema, inner_fit_ids, inner_fit_feat, gen.grammar_policy)
            col_val = execute_feature_program(prog, feature_schema, inner_val_ids, inner_val_feat, gen.grammar_policy)
            cand = self._candidate(
                coordinate=f"feature_anchor_search_{k}", learner_id="catboost",
                representation_id=f"FEATURE_PROGRAM_{prog.program_id}",
                representation_kind=RepresentationKind.SELECTED_FEATURE_VIEW, feature_program_digest=prog.digest,
                tier_tags=(CandidateTierTag.B2,), task_spec=task_spec, split_digest=split_digest,
                train_X=np.column_stack([inner_fit_X, col_fit]), train_y=inner_fit_y,
                eval_X=np.column_stack([inner_val_X, col_val]), eval_y=inner_val_y, phase="internal_search",
            )
            if cand.is_valid and cand.metric_value is not None:
                scored_programs.append((cand.metric_value, prog, cand))

        best_program: FeatureProgram | None = None
        if scored_programs:
            def program_key(item: tuple[float, FeatureProgram, Any]) -> tuple[float, int, str]:
                score, prog, _ = item
                cost = compute_program_static_cost(prog, gen.grammar_policy, gen.cost_policy)
                return (-score if task_spec.metric.direction is MetricDirection.FAVOR_HIGHER else score,
                        cost.total_cost, prog.digest)
            scored_programs.sort(key=program_key)
            best_score, best_program, _ = scored_programs[0]
            selected = {"representation_id": f"SELECTED_{best_program.program_id}",
                        "feature_program_id": best_program.program_id, "anchor_score": best_score,
                        "status": "SELECTED_DETERMINISTIC_PROGRAM", "evaluated_k": len(programs)}
        else:
            selected = {"representation_id": "RAW_CANONICAL_FEATURE_VIEW", "feature_program_id": None,
                        "anchor_score": None, "status": "RAW_FALLBACK_DEGRADED", "evaluated_k": len(programs)}
            degraded.append("DEGRADED_FEATURE_SEARCH (no valid feature candidates)")

        # MODEL_PORTFOLIO_EVALUATION (B2): four learners on the selected representation.
        transformed: list[V6MainlineCandidateEvidence] = []
        if best_program is not None:
            col_fit = execute_feature_program(best_program, feature_schema, inner_fit_ids, inner_fit_feat, gen.grammar_policy)
            col_val = execute_feature_program(best_program, feature_schema, inner_val_ids, inner_val_feat, gen.grammar_policy)
            tf_X, tv_X = np.column_stack([inner_fit_X, col_fit]), np.column_stack([inner_val_X, col_val])
            transformed = [
                self._candidate(
                    coordinate=f"trans_{lid}_eval", learner_id=lid, representation_id=selected["representation_id"],
                    representation_kind=RepresentationKind.SELECTED_FEATURE_VIEW,
                    feature_program_digest=best_program.digest, tier_tags=(CandidateTierTag.B2,),
                    task_spec=task_spec, split_digest=split_digest, train_X=tf_X, train_y=inner_fit_y,
                    eval_X=tv_X, eval_y=inner_val_y, phase="internal_search",
                )
                for lid in learners
            ]

        # FINALIST_FROZEN: the registered Core V1 selection policy over raw + transformed.
        pool = tuple(raw_candidates + transformed)
        winner = select_finalist_candidate(pool, expected_metric=task_spec.metric)
        ranking = [c.candidate_id for c in rank_candidates(pool, expected_metric=task_spec.metric)]

        # LOCKED_REFIT on all outer-train rows; predict the unlabeled outer-eval rows.
        refit_maps = category_mappings(outer_train_feat)
        outer_train_X = to_matrix(outer_train_feat, refit_maps)
        outer_eval_X = to_matrix(eval_features, refit_maps)
        if winner.representation_kind is RepresentationKind.SELECTED_FEATURE_VIEW and best_program is not None:
            outer_train_X = np.column_stack([outer_train_X, execute_feature_program(
                best_program, feature_schema, train_row_ids, outer_train_feat, gen.grammar_policy)])
            outer_eval_X = np.column_stack([outer_eval_X, execute_feature_program(
                best_program, feature_schema, eval_row_ids, eval_features, gen.grammar_policy)])
        eval_predictions, refit_receipt = self._fit_predict(
            coordinate="finalist_refit_eval", learner_id=winner.learner_id,
            representation_id=winner.representation_id, phase="locked_refit", task_spec=task_spec,
            train_X=outer_train_X, train_y=outer_train_y, eval_X=outer_eval_X,
        )
        if eval_predictions is None:
            degraded.append(f"LOCKED_REFIT_FAILED: {refit_receipt.failure}")
        failed = [r.coordinate for r in self._receipts if r.status != "COMPLETED"]
        if failed:
            degraded.append(f"FAILED_FITS: {failed}")

        status = "FAILED" if eval_predictions is None else ("DEGRADED" if degraded else "PENDING_INDEPENDENT_SCORING")
        return ResearchCoreResult(
            execution_class=EXECUTION_CLASS, core_identity=RESEARCH_CORE_IDENTITY,
            selection_policy_identity=SELECTION_POLICY_IDENTITY, seed=self._seed, thread_limit=self._threads,
            task_id=task_spec.task_id, metric_id=task_spec.metric.metric_id,
            metric_direction=task_spec.metric.direction.value, class_order=tuple(task_spec.class_labels),
            inner_fit_rows_digest=rows_digest(inner_fit_ids), inner_validation_rows_digest=rows_digest(inner_val_ids),
            outer_train_rows_digest=rows_digest(train_row_ids), outer_eval_rows_digest=rows_digest(eval_row_ids),
            profile=profile,
            leakage_audit={"passed": True, "violations": [], "outer_eval_labels_supplied": False},
            fit_receipts=list(self._receipts),
            feature_programs=[{"id": p.program_id, "digest": p.digest} for p in programs],
            selected_representation=selected, ranking=ranking,
            finalist={"candidate_id": winner.candidate_id, "learner_id": winner.learner_id,
                      "representation_id": winner.representation_id, "inner_validation_score": winner.metric_value},
            eval_row_ids=eval_row_ids, eval_predictions=eval_predictions, degraded_reasons=degraded,
            wall_seconds=time.perf_counter() - t0,
            physical_fit_count=sum(1 for r in self._receipts if r.status == "COMPLETED"),
            status=status,
        )
