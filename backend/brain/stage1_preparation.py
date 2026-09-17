from __future__ import annotations

import time
from dataclasses import dataclass
from math import ceil
from pathlib import Path
from typing import Any

import pandas as pd

from backend.agents.feature_engineer import FeatureEngineer
from backend.agents.feature_hypothesis_engine import FeatureHypothesisEngine
from backend.agents.physics_math_agent import PhysicsMathAgent
from backend.evaluation.baseline_suite import BaselineSuite
from backend.feature_engineering.encoding_experiments import EncodingStrategyTournament
from backend.feature_engineering.feature_ablation import FeatureAblation
from backend.preprocessing.column_policy import evaluate_column_policy
from backend.governance.custody import CustodyBoundary


@dataclass
class Stage1PreparationResult:
    dataframe: pd.DataFrame
    profile: dict[str, Any]
    contract: dict[str, Any]
    report: dict[str, Any]
    artifact_paths: dict[str, str]


class Stage1PreparationGate:
    """Runs real pre-modeling preparation before Brain V2 enters Stage 2."""

    def run(
        self,
        *,
        dataframe: pd.DataFrame,
        target_col: str,
        profile: dict[str, Any],
        sherlock_deduction: dict[str, Any],
        run_dir: Path,
        save_json,
        append_trace_event,
        run_id: str,
        debug: bool = False,
        brain_model: str = "",
        loop_context: dict[str, Any] | None = None,
        contract_version: int = 1,
    ) -> Stage1PreparationResult:
        start = time.time()
        working_df = dataframe.copy()
        prepared_profile = dict(profile)
        artifact_paths: dict[str, str] = {}
        stage_timings: dict[str, float] = {}
        loop_context = dict(loop_context or {})
        loop_features_added: list[str] = []
        if loop_context:
            working_df, loop_features_added = self._apply_loopback_feature_enrichment(
                working_df,
                target_col=target_col,
                profile=prepared_profile,
                loop_context=loop_context,
            )
            loop_enrichment_path = run_dir / "stage_1_loop_feature_enrichment.json"
            save_json(
                loop_enrichment_path,
                {
                    "status": "completed",
                    "contract_version": int(contract_version),
                    "features_added": loop_features_added,
                    "loop_context_summary": {
                        "score_gap": loop_context.get("score_gap", 0.0),
                        "repeated_families": loop_context.get("repeated_non_improving_families", []),
                        "feature_strategies_already_tried": loop_context.get("feature_strategies_already_tried", []),
                    },
                },
            )
            artifact_paths["stage_1_loop_feature_enrichment_path"] = str(loop_enrichment_path)
            prepared_profile["stage_1_loop_context_used"] = True
            prepared_profile["stage_1_loop_features_added"] = loop_features_added
            append_trace_event(
                run_id,
                run_dir,
                "stage_1_loop_feature_enrichment",
                contract_version=int(contract_version),
                feature_count=len(loop_features_added),
                features=loop_features_added[:20],
            )

        policy_start = time.time()
        column_policy = evaluate_column_policy(
            working_df.drop(columns=[target_col], errors="ignore"),
            working_df[target_col],
        ).to_dict()
        prepared_profile.update(
            {
                "drop_columns": column_policy.get("drop_columns", []),
                "keep_columns": column_policy.get("keep_columns", []),
                "id_like_columns": column_policy.get("id_like_columns", []),
                "possible_leakage_columns": column_policy.get("possible_leakage_columns", []),
                "requires_group_validation": bool(column_policy.get("requires_group_validation", False)),
                "group_columns": column_policy.get("group_columns", []),
                "high_cardinality_strategy": dict(prepared_profile.get("high_cardinality_strategy", {})),
            }
        )
        stage_timings["column_policy_seconds"] = round(time.time() - policy_start, 4)
        append_trace_event(run_id, run_dir, "stage_1_column_policy_ready", drop_columns=prepared_profile["drop_columns"])

        physics_start = time.time()
        physics_feature_df = working_df.drop(columns=[target_col], errors="ignore")
        physics_profile = {
            **prepared_profile,
            "n_cols": int(len(physics_feature_df.columns)),
            "n_features": int(len(physics_feature_df.columns)),
            "dtypes": {k: str(v) for k, v in physics_feature_df.dtypes.to_dict().items()},
            "missing_pct": (physics_feature_df.isnull().mean() * 100.0).round(4).to_dict(),
        }
        physics_result = PhysicsMathAgent().run(physics_feature_df, physics_profile, sherlock_deduction)
        physics_report = {
            "signature": physics_result.get("signature", {}),
            "decision": physics_result.get("decision", {}),
            "new_feature_names": physics_result.get("new_feature_names", []),
            "conservation_flags": physics_result.get("conservation_flags", {}),
            "log": physics_result.get("log", []),
        }
        physics_path = run_dir / "physics_math_report.json"
        save_json(physics_path, physics_report)
        artifact_paths["physics_math_report_path"] = str(physics_path)
        if physics_result.get("decision", {}).get("apply") and physics_result.get("new_feature_names"):
            enriched_features = physics_result["enriched_df"]
            working_df = pd.concat([enriched_features, working_df[target_col]], axis=1)
            prepared_profile.update(dict(physics_result.get("updated_profile", prepared_profile)))
            prepared_profile["n_cols"] = int(len(working_df.columns))
            prepared_profile["n_features"] = max(int(len(working_df.columns)) - 1, 0)
        stage_timings["physics_math_seconds"] = round(time.time() - physics_start, 4)
        append_trace_event(
            run_id,
            run_dir,
            "stage_1_physics_math_checked",
            applied=bool(physics_result.get("decision", {}).get("apply")),
            feature_count=len(physics_result.get("new_feature_names", []) or []),
            reason=physics_result.get("decision", {}).get("reason", ""),
        )

        split_start = time.time()
        train_df, val_df, validation_strategy = split_stage1_dataset(
            working_df,
            target_col,
            prepared_profile,
            column_policy=prepared_profile,
            time_series_profile=sherlock_deduction.get("time_series_profile", {}) or {},
        )
        stage_timings["split_seconds"] = round(time.time() - split_start, 4)

        baseline_start = time.time()
        baseline_report = BaselineSuite().evaluate(
            train_df,
            val_df,
            target_col,
            prepared_profile,
            time_series_profile=sherlock_deduction.get("time_series_profile", {}) or {},
        )
        baseline_path = run_dir / "baseline_suite.json"
        save_json(baseline_path, baseline_report)
        artifact_paths["baseline_suite_path"] = str(baseline_path)
        stage_timings["baseline_seconds"] = round(time.time() - baseline_start, 4)
        append_trace_event(run_id, run_dir, "stage_1_baseline_suite_completed", baseline_count=len(baseline_report.get("baselines", {}) or {}))

        feature_start = time.time()
        feature_hypotheses = FeatureHypothesisEngine().generate(
            working_df,
            target_col,
            prepared_profile,
            sherlock_deduction=sherlock_deduction,
        )
        feature_hypotheses_path = run_dir / "feature_hypotheses.json"
        save_json(feature_hypotheses_path, {"feature_hypotheses": feature_hypotheses})
        artifact_paths["feature_hypotheses_path"] = str(feature_hypotheses_path)
        stage_timings["feature_hypothesis_seconds"] = round(time.time() - feature_start, 4)

        encoding_start = time.time()
        encoding_report = EncodingStrategyTournament().run(
            train_df,
            val_df,
            target_col,
            prepared_profile,
            time_series_profile=sherlock_deduction.get("time_series_profile", {}) or {},
        )
        if encoding_report.get("best_strategy"):
            strategy_map = dict(prepared_profile.get("high_cardinality_strategy", {}))
            for column in prepared_profile.get("high_cardinality_cols", []):
                strategy_map[column] = encoding_report["best_strategy"]
            prepared_profile["high_cardinality_strategy"] = strategy_map
        encoding_path = run_dir / "encoding_experiment_results.json"
        save_json(encoding_path, encoding_report)
        artifact_paths["encoding_experiment_results_path"] = str(encoding_path)
        stage_timings["encoding_seconds"] = round(time.time() - encoding_start, 4)

        ablation_start = time.time()
        ablated_train_df, ablated_val_df, feature_ablation_results = FeatureAblation().run(
            train_df,
            val_df,
            target_col,
            prepared_profile,
            feature_hypotheses,
            time_series_profile=sherlock_deduction.get("time_series_profile", {}) or {},
        )
        selected_feature_families = [
            str(item.get("feature_family", ""))
            for item in feature_ablation_results
            if item.get("kept")
        ]
        feature_ablation_path = run_dir / "feature_ablation.json"
        save_json(feature_ablation_path, {"feature_families": feature_ablation_results})
        artifact_paths["feature_ablation_path"] = str(feature_ablation_path)
        feature_family_path = run_dir / "feature_family_results.json"
        save_json(feature_family_path, {"feature_families": feature_ablation_results})
        artifact_paths["feature_family_results_path"] = str(feature_family_path)
        stage_timings["feature_ablation_seconds"] = round(time.time() - ablation_start, 4)
        append_trace_event(
            run_id,
            run_dir,
            "stage_1_feature_ablation_completed",
            family_count=len(feature_ablation_results),
            selected_feature_families=selected_feature_families,
        )

        prepared_df = pd.concat([ablated_train_df, ablated_val_df], axis=0).sort_index()
        prepared_profile["validation_strategy"] = validation_strategy
        prepared_profile["stage_1_selected_feature_families"] = selected_feature_families
        prepared_profile["feature_ablation_completed"] = True

        fe_start = time.time()
        feature_engineering_report: dict[str, Any] = {
            "status": "not_started",
            "agent_model": brain_model,
            "preprocessor": "auto_pipeline",
            "train_rows": int(len(ablated_train_df)),
            "val_rows": int(len(ablated_val_df)),
            "raw_feature_count": int(max(len(ablated_train_df.columns) - 1, 0)),
            "engineered_feature_count": 0,
            "feature_names_preview": [],
            "prepared_columns": [],
            "dropped_columns": [],
            "error": "",
        }
        try:
            engineer = FeatureEngineer()
            engineered_train_df, y_train, engineered_feature_names, feature_bundle = engineer.fit_transform(
                prepared_profile,
                ablated_train_df,
                target_col,
                preprocessor="auto_pipeline",
                time_series_profile=sherlock_deduction.get("time_series_profile", {}) or {},
            )
            engineered_val_df, y_val = engineer.transform(
                prepared_profile,
                ablated_val_df,
                target_col,
                feature_bundle,
                time_series_profile=sherlock_deduction.get("time_series_profile", {}) or {},
            )
            engineered_train_export = engineered_train_df.reset_index(drop=True).copy()
            engineered_train_export[target_col] = y_train.reset_index(drop=True)
            engineered_val_export = engineered_val_df.reset_index(drop=True).copy()
            engineered_val_export[target_col] = y_val.reset_index(drop=True)
            engineered_train_path = run_dir / "stage_1_engineered_train_features.csv"
            engineered_val_path = run_dir / "stage_1_engineered_val_features.csv"
            engineered_train_export.to_csv(engineered_train_path, index=False)
            engineered_val_export.to_csv(engineered_val_path, index=False)
            artifact_paths["stage_1_engineered_train_features_path"] = str(engineered_train_path)
            artifact_paths["stage_1_engineered_val_features_path"] = str(engineered_val_path)
            feature_engineering_report.update(
                {
                    "status": "completed",
                    "engineered_feature_count": int(len(engineered_feature_names)),
                    "feature_names_preview": list(engineered_feature_names[:80]),
                    "prepared_columns": list(feature_bundle.prepared_columns),
                    "dropped_columns": list(feature_bundle.dropped_columns),
                    "train_features_path": str(engineered_train_path),
                    "val_features_path": str(engineered_val_path),
                }
            )
            prepared_profile["stage_1_feature_engineering_completed"] = True
            prepared_profile["stage_1_engineered_feature_count"] = int(len(engineered_feature_names))
            prepared_profile["stage_1_engineered_feature_names_preview"] = list(engineered_feature_names[:80])
        except Exception as exc:
            feature_engineering_report.update({"status": "skipped", "error": str(exc)})
            prepared_profile["stage_1_feature_engineering_completed"] = False
            prepared_profile["stage_1_engineered_feature_count"] = 0
        stage_timings["feature_engineering_seconds"] = round(time.time() - fe_start, 4)
        feature_engineering_report["elapsed_seconds"] = stage_timings["feature_engineering_seconds"]
        feature_engineering_path = run_dir / "stage_1_feature_engineering_report.json"
        save_json(feature_engineering_path, feature_engineering_report)
        artifact_paths["stage_1_feature_engineering_report_path"] = str(feature_engineering_path)
        append_trace_event(
            run_id,
            run_dir,
            "stage_1_feature_engineering_completed",
            status=feature_engineering_report["status"],
            engineered_feature_count=feature_engineering_report["engineered_feature_count"],
            raw_feature_count=feature_engineering_report["raw_feature_count"],
            agent_model=brain_model,
        )

        training_frame_path = run_dir / "stage_1_training_frame.csv"
        train_split_path = run_dir / "stage_1_train_split.csv"
        val_split_path = run_dir / "stage_1_val_split.csv"
        prepared_df.to_csv(training_frame_path, index=False)
        ablated_train_df.to_csv(train_split_path, index=False)
        ablated_val_df.to_csv(val_split_path, index=False)

        contract = {
            "version": int(contract_version),
            "status": "ready",
            "affects_stage_2_training": True,
            "task_type": prepared_profile.get("task_type", ""),
            "target_col": target_col,
            "validation_strategy": validation_strategy,
            "training_frame_path": str(training_frame_path),
            "train_split_path": str(train_split_path),
            "val_split_path": str(val_split_path),
            "profile": prepared_profile,
            "drop_columns": prepared_profile.get("drop_columns", []),
            "high_cardinality_strategy": prepared_profile.get("high_cardinality_strategy", {}),
            "selected_feature_families": selected_feature_families,
            "feature_ablation_completed": True,
            "feature_engineering_completed": feature_engineering_report["status"] == "completed",
            "feature_engineering_status": feature_engineering_report["status"],
            "engineered_feature_count": feature_engineering_report["engineered_feature_count"],
            "engineered_feature_names_preview": feature_engineering_report["feature_names_preview"],
            "stage_1_agent_model": brain_model,
            "loop_context_applied": bool(loop_context),
            "loop_context": loop_context,
            "loop_features_added": loop_features_added,
            "physics_math_applied": bool(physics_result.get("decision", {}).get("apply") and physics_result.get("new_feature_names")),
            "physics_math_features": list(physics_result.get("new_feature_names", []) or []),
            "artifact_paths": dict(artifact_paths),
        }
        contract_path = run_dir / "prepared_data_contract.json"
        save_json(contract_path, contract)
        artifact_paths["prepared_data_contract_path"] = str(contract_path)

        report = {
            "status": "completed",
            "debug": bool(debug),
            "task_type": prepared_profile.get("task_type", ""),
            "validation_strategy": validation_strategy,
            "baseline_count": len(baseline_report.get("baselines", {}) or {}),
            "feature_family_count": len(feature_hypotheses),
            "feature_ablation_count": len(feature_ablation_results),
            "feature_engineering_status": feature_engineering_report["status"],
            "engineered_feature_count": feature_engineering_report["engineered_feature_count"],
            "selected_feature_families": selected_feature_families,
            "physics_math_applied": contract["physics_math_applied"],
            "stage_1_agent_model": brain_model,
            "loop_context_applied": bool(loop_context),
            "loop_features_added": loop_features_added,
            "stage_timings": stage_timings,
            "elapsed_seconds": round(time.time() - start, 4),
            "artifact_paths": dict(artifact_paths),
        }
        report_path = run_dir / "stage_1_preparation_report.json"
        save_json(report_path, report)
        artifact_paths["stage_1_preparation_report_path"] = str(report_path)
        append_trace_event(
            run_id,
            run_dir,
            "stage_1_preparation_completed",
            elapsed_seconds=report["elapsed_seconds"],
            validation_strategy=validation_strategy,
            baseline_count=report["baseline_count"],
            feature_ablation_count=report["feature_ablation_count"],
            selected_feature_families=selected_feature_families,
            debug=bool(debug),
        )
        return Stage1PreparationResult(
            dataframe=prepared_df,
            profile=prepared_profile,
            contract=contract,
            report=report,
            artifact_paths=artifact_paths,
        )

    def _apply_loopback_feature_enrichment(
        self,
        df: pd.DataFrame,
        *,
        target_col: str,
        profile: dict[str, Any],
        loop_context: dict[str, Any],
    ) -> tuple[pd.DataFrame, list[str]]:
        """Add conservative feature ideas when Stage 2 proved the cold strategy stale."""

        if target_col not in df.columns:
            return df, []
        enriched = df.copy()
        task_type = str(profile.get("task_type", "") or loop_context.get("task_type", "")).lower()
        numeric_cols = [
            col
            for col in enriched.select_dtypes(include=["number", "bool"]).columns
            if col != target_col and not str(col).startswith("vixana_loop_")
        ]
        if not numeric_cols:
            return enriched, []

        y = enriched[target_col]
        candidate_scores: list[tuple[float, str]] = []
        for col in numeric_cols:
            try:
                series = pd.to_numeric(enriched[col], errors="coerce")
                if series.nunique(dropna=True) < 3:
                    continue
                score = abs(float(series.corr(pd.to_numeric(y, errors="coerce"))))
                if pd.isna(score):
                    score = 0.0
                candidate_scores.append((score, col))
            except Exception:
                continue
        ranked = [col for _, col in sorted(candidate_scores, reverse=True)[:4]]
        if not ranked:
            ranked = numeric_cols[:4]

        added: list[str] = []
        for col in ranked[:2]:
            series = pd.to_numeric(enriched[col], errors="coerce")
            if series.notna().any():
                new_col = f"vixana_loop_square_{self._safe_column_name(col)}"
                enriched[new_col] = series.fillna(series.median()) ** 2
                added.append(new_col)
        if len(ranked) >= 2:
            left = pd.to_numeric(enriched[ranked[0]], errors="coerce")
            right = pd.to_numeric(enriched[ranked[1]], errors="coerce")
            new_col = f"vixana_loop_interaction_{self._safe_column_name(ranked[0])}_x_{self._safe_column_name(ranked[1])}"
            enriched[new_col] = left.fillna(left.median()) * right.fillna(right.median())
            added.append(new_col)
        for col in ranked[:2]:
            series = pd.to_numeric(enriched[col], errors="coerce")
            if series.nunique(dropna=True) >= 8:
                new_col = f"vixana_loop_bin_{self._safe_column_name(col)}"
                try:
                    enriched[new_col] = pd.qcut(series.rank(method="first"), q=4, labels=False, duplicates="drop")
                    added.append(new_col)
                except Exception:
                    continue

        if task_type == "classification":
            profile["stage_1_loop_classification_review"] = {
                "imbalance_strategy_rechecked": True,
                "threshold_strategy_allowed_in_stage_2": True,
            }
        profile["stage_1_loop_feature_enrichment_completed"] = True
        return enriched, added

    def _safe_column_name(self, value: Any) -> str:
        safe = "".join(ch if ch.isalnum() else "_" for ch in str(value).strip().lower())
        return safe.strip("_")[:48] or "feature"


def split_stage1_dataset(
    df: pd.DataFrame,
    target_col: str,
    profile: dict[str, Any],
    column_policy: dict[str, Any],
    time_series_profile: dict[str, Any] | None = None,
) -> tuple[pd.DataFrame, pd.DataFrame, str]:
    time_series_profile = time_series_profile or {}
    competition_mode = bool(profile.get("competition_mode")) or _is_competition_style_dataset(df, profile)
    if time_series_profile.get("is_time_series"):
        time_column = time_series_profile.get("time_column")
        if time_column and time_column in df.columns:
            ordered = df.sort_values(time_column).reset_index(drop=True)
            cutoff = max(1, int(len(ordered) * 0.8))
            train_df, val_df = CustodyBoundary.chronological_split(ordered, cutoff)
            return train_df, val_df, "chronological_split"

    group_columns = column_policy.get("group_columns", [])
    if column_policy.get("requires_group_validation") and group_columns:
        train_df, val_df = CustodyBoundary.group_shuffle_split(df, df[group_columns[0]].astype(str))
        return train_df, val_df, "group_shuffle_split"

    if profile.get("task_type") == "classification":
        counts = df[target_col].value_counts(dropna=False)
        estimated_test_size = max(1, int(ceil(len(df) * 0.2)))
        estimated_train_size = max(1, len(df) - estimated_test_size)
        can_stratify = (
            len(counts) > 1
            and int(counts.min()) >= 2
            and estimated_test_size >= len(counts)
            and estimated_train_size >= len(counts)
        )
        stratify = df[target_col] if can_stratify else None
        train_df, val_df = CustodyBoundary.train_test_split(df, test_size=0.2, random_state=42, stratify=stratify)
        if competition_mode and stratify is not None:
            return train_df.copy(), val_df.copy(), "competition_stratified_holdout"
        return train_df.copy(), val_df.copy(), "stratified_holdout" if stratify is not None else "standard_holdout"

    train_df, val_df = CustodyBoundary.train_test_split(df, test_size=0.2, random_state=42)
    return train_df.copy(), val_df.copy(), "standard_holdout"


def _is_competition_style_dataset(df: pd.DataFrame, profile: dict[str, Any]) -> bool:
    if str(profile.get("task_type", "")).lower() != "classification":
        return False
    columns_lower = {str(col).lower() for col in df.columns}
    sports_markers = {"school", "position", "player_type", "position_type", "sprint_40yd", "vertical_jump", "broad_jump", "shuttle"}
    marker_count = len(columns_lower & sports_markers)
    return len(df) >= 1000 and marker_count >= 4
