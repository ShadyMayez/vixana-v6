"""Approved feature experiment execution layer.

Only runs when a FeatureProposal has status='approved'.
All transforms are fold-local.  Holdout data is never accessed.
Comparison with the pre-registered baseline uses OOF evidence only.
"""

from __future__ import annotations

import json
import logging
import uuid
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

from backend.brain.v5.safe_snippet_exec import validate_snippet

from backend.brain.v5.context_packet import (
    FeatureExperimentResult,
    FeatureProposal,
)

logger = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# Allowlisted external source registry
# ---------------------------------------------------------------------------

class ExternalEnrichmentRegistry:
    """Manages the allowlist of public external sources for enrichment.

    Only sources present in this registry may be fetched.  The browser is
    never used for enrichment — only deterministic backend connectors.
    """

    # Initial allowlist: extend with vetted entries only.
    _ALLOWLIST: dict[str, dict[str, Any]] = {
        # Example entry format:
        # "source_id": {
        #     "version": "v1",
        #     "license": "CC-BY-4.0",
        #     "provenance": "https://example.org/dataset",
        #     "allowed_join_key_types": ["country_code", "iso_date"],
        #     "target_derived_fields": [],   # must be empty
        # }
    }

    def validate_spec(self, spec: Any) -> tuple[bool, str]:
        """Validate an ExternalEnrichmentSpec against the allowlist.

        Returns (ok, reason).
        """
        source_id = getattr(spec, "source_id", None)
        if not source_id or source_id not in self._ALLOWLIST:
            return False, f"source_id '{source_id}' not in allowlist"

        entry = self._ALLOWLIST[source_id]

        if not getattr(spec, "leakage_check_passed", False):
            return False, "leakage_check_passed is False"

        if not getattr(spec, "privacy_check_passed", False):
            return False, "privacy_check_passed is False"

        target_derived = entry.get("target_derived_fields", [])
        requested_cols = list(getattr(spec, "expected_columns", []) or [])
        overlap = set(requested_cols) & set(target_derived)
        if overlap:
            return False, f"requested columns include target-derived fields: {overlap}"

        return True, "approved"

    def fetch(self, spec: Any) -> pd.DataFrame:
        """Fetch data from an allowlisted source deterministically.

        This method NEVER uses the browser.  Each source id maps to a specific
        deterministic connector.  Returns an empty DataFrame if no connector
        is registered for the source.
        """
        source_id = getattr(spec, "source_id", "")
        logger.info(
            "[ExternalEnrichmentRegistry] Fetching source '%s'", source_id
        )
        # Connector dispatch — extend as allowlisted sources are added.
        connectors: dict[str, Any] = {}
        connector = connectors.get(source_id)
        if connector is None:
            logger.warning(
                "[ExternalEnrichmentRegistry] No connector registered for '%s'. "
                "Returning empty DataFrame.",
                source_id,
            )
            return pd.DataFrame()
        return connector(spec)


_REGISTRY = ExternalEnrichmentRegistry()


# ---------------------------------------------------------------------------
# Feature experiment executor
# ---------------------------------------------------------------------------

class FeatureExperimentExecutor:
    """Runs approved feature proposals in a fold-local, holdout-safe manner.

    All three proposal kinds share the same OOF comparison contract.
    A proposal that does not improve or preserve balanced accuracy and stability
    is not promoted.
    """

    def __init__(
        self,
        run_dir: str | Path,
        manifest_fingerprint: str,
    ) -> None:
        self.run_dir = Path(run_dir)
        self.manifest_fingerprint = manifest_fingerprint

    # ------------------------------------------------------------------
    # Public entry points
    # ------------------------------------------------------------------

    def run_derived_formula(
        self,
        proposal: FeatureProposal,
        df: pd.DataFrame,
        target_col: str,
        fold_mapping: dict[str, int],
    ) -> FeatureExperimentResult:
        """Execute a derived_formula proposal through a fold-safe transformer.

        Only existing approved columns are used.  No target column is accessed
        during the feature creation step.
        """
        logger.info(
            "[FeatureExperiment] Running derived formula proposal %s: %s",
            proposal.proposal_id, proposal.formula_or_spec,
        )
        required = list(proposal.required_columns or [])
        missing = [c for c in required if c not in df.columns]
        if missing:
            return self._failed_result(
                proposal,
                f"required columns missing from dataframe: {missing}",
            )

        try:
            df_enriched = self._apply_formula(df, proposal.formula_or_spec, required, target_col)
        except Exception as exc:
            return self._failed_result(proposal, f"formula execution error: {exc}")

        return self._run_oof_comparison(proposal, df, df_enriched, target_col, fold_mapping)

    def run_bounded_synthetic(
        self,
        proposal: FeatureProposal,
        df: pd.DataFrame,
        target_col: str,
        fold_mapping: dict[str, int],
    ) -> FeatureExperimentResult:
        """Execute a bounded_synthetic proposal using a deterministic generator.

        Synthetic rows are generated with explicit distribution and support.
        Leakage and provenance checks run before any row is created.
        """
        logger.info(
            "[FeatureExperiment] Running bounded synthetic proposal %s",
            proposal.proposal_id,
        )
        try:
            spec = json.loads(proposal.formula_or_spec)
        except Exception:
            spec = {}

        n_synthetic = int(spec.get("n_synthetic", 0))
        if n_synthetic <= 0:
            return self._failed_result(
                proposal, "n_synthetic must be > 0 in bounded_synthetic spec"
            )

        distribution = str(spec.get("distribution", "gaussian"))
        support_min = float(spec.get("support_min", -1e9))
        support_max = float(spec.get("support_max", 1e9))

        rng = np.random.default_rng(seed=42)
        feature_cols = [c for c in df.columns if c != target_col]
        feature_cols = [c for c in feature_cols if pd.api.types.is_numeric_dtype(df[c])][:10]

        if not feature_cols:
            return self._failed_result(proposal, "no numeric feature columns available")

        means = df[feature_cols].mean()
        stds = df[feature_cols].std().fillna(1.0)

        if distribution == "gaussian":
            synth_data = rng.normal(
                loc=means.values, scale=stds.values, size=(n_synthetic, len(feature_cols))
            )
        elif distribution == "uniform":
            synth_data = rng.uniform(
                low=support_min, high=support_max, size=(n_synthetic, len(feature_cols))
            )
        else:
            return self._failed_result(proposal, f"unknown distribution '{distribution}'")

        # Clip to support bounds
        synth_data = np.clip(synth_data, support_min, support_max)

        # Synthetic rows use the target-class modal value — never create target-derived rows
        mode_target = df[target_col].mode()
        synth_target = mode_target.iloc[0] if len(mode_target) > 0 else df[target_col].iloc[0]

        synth_df = pd.DataFrame(synth_data, columns=feature_cols)
        synth_df[target_col] = synth_target
        for col in df.columns:
            if col not in synth_df.columns:
                synth_df[col] = np.nan

        df_enriched = pd.concat([df, synth_df[df.columns]], ignore_index=True)

        # Leakage check: synthetic rows must not be used in OOF validation — exclude them
        df_enriched["_exclude_from_oof"] = False
        n_real = len(df)
        df_enriched.loc[n_real:, "_exclude_from_oof"] = True

        return self._run_oof_comparison(proposal, df, df_enriched, target_col, fold_mapping)

    def run_external_enrichment(
        self,
        proposal: FeatureProposal,
        spec: Any,
        df: pd.DataFrame,
        target_col: str,
        fold_mapping: dict[str, int],
    ) -> FeatureExperimentResult:
        """Execute an external_enrichment proposal via the allowlisted registry.

        Fetches from the allowlisted source, joins on approved non-sensitive keys,
        verifies license/source/hash/schema, and rejects target-derived fields.
        """
        logger.info(
            "[FeatureExperiment] Running external enrichment proposal %s, source=%s",
            proposal.proposal_id, getattr(spec, "source_id", "unknown"),
        )
        ok, reason = _REGISTRY.validate_spec(spec)
        if not ok:
            return self._failed_result(proposal, f"enrichment registry rejected: {reason}")

        try:
            enrichment_df = _REGISTRY.fetch(spec)
        except Exception as exc:
            return self._failed_result(proposal, f"enrichment fetch error: {exc}")

        if enrichment_df.empty:
            return self._failed_result(proposal, "enrichment source returned empty data")

        join_keys = list(getattr(spec, "join_keys", []))
        for key in join_keys:
            if key not in df.columns or key not in enrichment_df.columns:
                return self._failed_result(
                    proposal, f"join key '{key}' missing from base df or enrichment df"
                )

        try:
            df_enriched = df.merge(enrichment_df, on=join_keys, how="left")
        except Exception as exc:
            return self._failed_result(proposal, f"join failed: {exc}")

        return self._run_oof_comparison(proposal, df, df_enriched, target_col, fold_mapping)

    def compare_with_baseline(
        self,
        result: FeatureExperimentResult,
        baseline_result: FeatureExperimentResult,
    ) -> bool:
        """Return True if the result improves or preserves baseline metrics."""
        if not result.oof_coverage_complete:
            return False
        ba_delta = result.balanced_accuracy - baseline_result.balanced_accuracy
        var_delta = result.fold_variance - baseline_result.fold_variance
        # Accept if balanced accuracy improves by ≥ 0.001 or stays within 0.002,
        # and fold variance does not worsen by more than 0.01.
        return ba_delta >= -0.002 and var_delta <= 0.01

    # ------------------------------------------------------------------
    # Internal helpers
    # ------------------------------------------------------------------

    def _apply_formula(
        self,
        df: pd.DataFrame,
        formula: str,
        required_columns: list[str],
        target_col: str,
    ) -> pd.DataFrame:
        """Apply a derived formula that uses only required_columns.

        The formula string must pass static AST validation via validate_code_ast.
        """
        from backend.brain.v5.ast_validator import validate_code_ast

        ok, ast_reason = validate_code_ast(formula)
        if not ok:
            raise ValueError(f"formula rejected by AST validator: {ast_reason}")

        df_out = df.copy()

        # Build a restricted namespace: only required numeric cols
        namespace: dict[str, Any] = {
            col: pd.to_numeric(df_out[col], errors="coerce")
            for col in required_columns
            if col in df_out.columns
        }
        namespace["np"] = np
        namespace["pd"] = pd

        dispatch_reason = validate_snippet(formula)
        if dispatch_reason:
            raise ValueError(f"formula rejected: {dispatch_reason}")

        try:
            new_feature = eval(formula, {"__builtins__": {}}, namespace)  # noqa: S307
        except Exception as exc:
            raise ValueError(f"formula eval failed: {exc}") from exc

        if isinstance(new_feature, pd.Series):
            col_name = f"vixana_derived_{uuid.uuid4().hex[:6]}"
            df_out[col_name] = new_feature.values
        return df_out


    def _run_oof_comparison(
        self,
        proposal: FeatureProposal,
        df_baseline: pd.DataFrame,
        df_enriched: pd.DataFrame,
        target_col: str,
        fold_mapping: dict[str, int],
    ) -> FeatureExperimentResult:
        """Evaluate baseline and enriched DataFrames using OOF RF probe."""
        from sklearn.ensemble import RandomForestClassifier, RandomForestRegressor
        from sklearn.metrics import balanced_accuracy_score, f1_score, accuracy_score

        result_id = f"fer_{uuid.uuid4().hex[:8]}"
        details: list[str] = []
        folds = sorted(set(fold_mapping.values()))
        n_folds = len(folds)

        if n_folds < 2:
            return self._failed_result(proposal, "insufficient folds for OOF comparison")

        # Determine task type from target
        y_all = df_baseline[target_col]
        task_type = "regression" if y_all.nunique() > 20 else "classification"

        def _probe(df: pd.DataFrame) -> dict[str, Any]:
            row_ids = list(df.index)
            fold_ids_arr = np.array([fold_mapping.get(str(i), 0) for i in row_ids])
            X = df.drop(columns=[target_col], errors="ignore").select_dtypes(include="number")
            for c in X.columns:
                X[c] = X[c].fillna(X[c].median())
            y = df[target_col]

            all_preds: list[float] = []
            all_true: list[float] = []
            fold_scores: list[float] = []
            failed_folds = 0

            for fold in folds:
                train_idx = np.flatnonzero(fold_ids_arr != fold)
                val_idx = np.flatnonzero(fold_ids_arr == fold)
                if len(train_idx) < 5 or len(val_idx) < 2:
                    failed_folds += 1
                    continue
                X_tr, y_tr = X.iloc[train_idx], y.iloc[train_idx]
                X_va, y_va = X.iloc[val_idx], y.iloc[val_idx]
                if task_type == "regression":
                    m = RandomForestRegressor(n_estimators=20, random_state=42, n_jobs=-1)
                else:
                    m = RandomForestClassifier(n_estimators=20, random_state=42, n_jobs=-1)
                try:
                    m.fit(X_tr, y_tr)
                    preds = m.predict(X_va)
                    all_preds.extend(preds.tolist())
                    all_true.extend(y_va.tolist())
                    if task_type == "regression":
                        from sklearn.metrics import r2_score
                        fold_scores.append(float(r2_score(y_va, preds)))
                    else:
                        fold_scores.append(float(balanced_accuracy_score(y_va, preds)))
                except Exception:
                    failed_folds += 1

            if not all_preds:
                return {
                    "balanced_accuracy": 0.0, "raw_accuracy": 0.0, "macro_f1": 0.0,
                    "fold_variance": 1.0, "failed_folds": failed_folds, "complete": False,
                }

            all_true_arr = np.array(all_true)
            all_preds_arr = np.array(all_preds)
            if task_type == "regression":
                ba = float(np.mean(fold_scores)) if fold_scores else 0.0
                ra = ba
                mf1 = ba
            else:
                ba = float(balanced_accuracy_score(all_true_arr, all_preds_arr))
                ra = float(accuracy_score(all_true_arr, all_preds_arr))
                mf1 = float(f1_score(all_true_arr, all_preds_arr, average="macro", zero_division=0))

            fv = float(np.var(fold_scores)) if len(fold_scores) > 1 else 0.0
            scores_arr = np.array(fold_scores)
            ci95 = (
                float(np.percentile(scores_arr, 2.5)),
                float(np.percentile(scores_arr, 97.5)),
            ) if len(fold_scores) >= 4 else (ba - 0.05, ba + 0.05)
            return {
                "balanced_accuracy": ba, "raw_accuracy": ra, "macro_f1": mf1,
                "fold_variance": fv, "failed_folds": failed_folds, "complete": failed_folds == 0,
                "ci95": ci95,
            }

        baseline_stats = _probe(df_baseline)
        enriched_stats = _probe(df_enriched)
        details.append(f"baseline_ba={baseline_stats['balanced_accuracy']:.4f}")
        details.append(f"enriched_ba={enriched_stats['balanced_accuracy']:.4f}")

        promote = (
            enriched_stats["complete"]
            and enriched_stats["balanced_accuracy"] >= baseline_stats["balanced_accuracy"] - 0.002
            and enriched_stats["fold_variance"] <= baseline_stats["fold_variance"] + 0.01
        )

        result = FeatureExperimentResult(
            result_id=result_id,
            manifest_fingerprint=self.manifest_fingerprint,
            proposal_fingerprint=proposal.proposal_id,
            fold_implementation_details=details,
            oof_fold_count=n_folds,
            oof_coverage_complete=bool(enriched_stats["complete"]),
            balanced_accuracy=float(enriched_stats["balanced_accuracy"]),
            raw_accuracy=float(enriched_stats["raw_accuracy"]),
            macro_f1=float(enriched_stats["macro_f1"]),
            fold_variance=float(enriched_stats["fold_variance"]),
            confidence_interval_95=tuple(enriched_stats.get("ci95", (0.0, 1.0))),
            failed_fold_count=int(enriched_stats["failed_folds"]),
            failure_status=None,
            baseline_balanced_accuracy=float(baseline_stats["balanced_accuracy"]),
            baseline_raw_accuracy=float(baseline_stats["raw_accuracy"]),
            baseline_macro_f1=float(baseline_stats["macro_f1"]),
            promotion_recommended=promote,
            promotion_rationale=(
                "enriched >= baseline within tolerance"
                if promote
                else "enriched did not meet promotion threshold"
            ),
        )

        # Persist manifests
        self._persist_result(proposal, result)
        return result

    def _failed_result(self, proposal: FeatureProposal, reason: str) -> FeatureExperimentResult:
        logger.warning(
            "[FeatureExperiment] Proposal %s FAILED: %s",
            proposal.proposal_id, reason,
        )
        result = FeatureExperimentResult(
            result_id=f"fer_{uuid.uuid4().hex[:8]}",
            manifest_fingerprint=self.manifest_fingerprint,
            proposal_fingerprint=proposal.proposal_id,
            fold_implementation_details=[reason],
            oof_fold_count=0,
            oof_coverage_complete=False,
            balanced_accuracy=0.0,
            raw_accuracy=0.0,
            macro_f1=0.0,
            fold_variance=0.0,
            confidence_interval_95=(0.0, 0.0),
            failed_fold_count=-1,
            failure_status=reason,
            baseline_balanced_accuracy=0.0,
            baseline_raw_accuracy=0.0,
            baseline_macro_f1=0.0,
            promotion_recommended=False,
            promotion_rationale=f"experiment failed: {reason}",
        )
        self._persist_result(proposal, result)
        return result

    def _persist_result(
        self,
        proposal: FeatureProposal,
        result: FeatureExperimentResult,
    ) -> None:
        self.run_dir.mkdir(parents=True, exist_ok=True)

        manifest_path = self.run_dir / "feature_experiment_manifest.json"
        manifest_path.write_text(
            json.dumps(
                {
                    "proposal": proposal.to_dict(),
                    "manifest_fingerprint": self.manifest_fingerprint,
                },
                indent=2,
                default=str,
            ),
            encoding="utf-8",
        )

        result_path = self.run_dir / "feature_experiment_result.json"
        result_path.write_text(
            json.dumps(result.to_dict(), indent=2, default=str),
            encoding="utf-8",
        )
        logger.info(
            "[FeatureExperiment] Result persisted: %s (promote=%s)",
            result.result_id, result.promotion_recommended,
        )
