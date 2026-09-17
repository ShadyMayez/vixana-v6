"""
PhysicsMathAgent
================
Detects physical or mathematical structure in a dataset (via SherlockAgent's
profile), builds the corresponding domain-law features, and returns a
result dict that VixanaSupervisor can use to decide when to apply them.

Usage in main.py (after profiling, before hypothesis generation):
    physics_agent = PhysicsMathAgent()
    physics_result = physics_agent.run(df, profile, sherlock_deduction)
    if physics_result["decision"]["apply"]:
        df = physics_result["enriched_df"]
        profile = physics_result["updated_profile"]
"""
from __future__ import annotations

import traceback
from typing import Any

import numpy as np
import pandas as pd


class PhysicsMathAgent:
    """
    Wraps the physics_math_kb knowledge base as a callable Vixana agent.

    Steps:
      1. detect_physics_signature(profile) — fingerprint the dataset
      2. should_apply_physics_math(...) — decide priority
      3. build_physics_features(df, ...) — compute new columns
      4. check_conservation_laws(df, ...) — data quality flags
      5. Return enriched DataFrame + updated profile + audit log
    """

    def run(
        self,
        df: pd.DataFrame,
        profile: dict[str, Any],
        sherlock_deduction: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        """
        Args:
            df: The full working DataFrame (train + val rows merged, or just train).
            profile: DataProfiler output dict.
            sherlock_deduction: SherlockAgent reasoning output (optional, enriches detection).

        Returns:
            {
              "signature": physics signature dict,
              "decision": should_apply_physics_math output,
              "new_feature_names": list[str],
              "conservation_flags": dict,
              "enriched_df": pd.DataFrame with new phys_ columns added,
              "updated_profile": profile with physics metadata merged in,
              "log": list[str],
            }
        """
        from backend.knowledge_base.physics_math_kb import (
            detect_physics_signature,
            build_physics_features,
            should_apply_physics_math,
        )

        log: list[str] = []
        sherlock_deduction = sherlock_deduction or {}

        # ── 1. Build a merged profile for the detector ────────────────────────
        merged_profile = {
            **profile,
            "column_names": list(df.columns),
            "data_nature": sherlock_deduction.get("data_nature", ""),
            "sherlock_summary": sherlock_deduction.get("sherlock_summary", ""),
            "suspected_time_series": bool(
                sherlock_deduction.get("time_series_profile", {}).get("is_time_series", False)
            ),
            "has_datetime_cols": bool(profile.get("datetime_cols")),
            "numeric_skewness": self._compute_skewness(df),
        }

        # ── 2. Detect physics signature ───────────────────────────────────────
        try:
            signature = detect_physics_signature(merged_profile)
        except Exception as exc:
            log.append(f"[PhysicsMathAgent] detect_physics_signature failed: {exc}")
            return self._empty_result(df, profile, log)

        log.append(
            f"[PhysicsMathAgent] Signature: confidence={signature['confidence']:.2f}, "
            f"sports={signature['sports_biomechanics']}, "
            f"domains={signature['detected_domains']}"
        )

        # ── 3. Decide whether to apply ────────────────────────────────────────
        decision = should_apply_physics_math(merged_profile, signature)
        log.append(f"[PhysicsMathAgent] Decision: apply={decision['apply']}, priority={decision.get('priority')}, reason={decision.get('reason', '')[:120]}")

        if not decision["apply"]:
            return {
                "signature": signature,
                "decision": decision,
                "new_feature_names": [],
                "conservation_flags": {},
                "enriched_df": df,
                "updated_profile": profile,
                "log": log,
            }

        # ── 4. Build physics features ─────────────────────────────────────────
        new_feature_names: list[str] = []
        enriched_df = df.copy()
        try:
            new_features = build_physics_features(enriched_df, signature, merged_profile)
            for col_name, values in new_features.items():
                try:
                    series = pd.Series(values, index=enriched_df.index, name=col_name)
                    series = series.replace([np.inf, -np.inf], np.nan).fillna(0.0)
                    if series.nunique() < 2:
                        # Skip constant or all-NaN features — they add noise
                        continue
                    enriched_df[col_name] = series
                    new_feature_names.append(col_name)
                except Exception as feat_exc:
                    log.append(f"[PhysicsMathAgent] Skipped feature {col_name}: {feat_exc}")
            log.append(f"[PhysicsMathAgent] Added {len(new_feature_names)} physics features: {new_feature_names[:10]}")
        except Exception as exc:
            log.append(f"[PhysicsMathAgent] build_physics_features failed: {traceback.format_exc()[:300]}")

        # ── 5. Conservation law checks (data quality) ─────────────────────────
        conservation_flags = self._check_conservation_laws(enriched_df, signature, log)

        # ── 6. Update profile with physics metadata ───────────────────────────
        updated_profile = {
            **profile,
            "n_cols": int(len(enriched_df.columns)),
            "n_features": max(int(len(enriched_df.columns)) - 1, 0),
            "dtypes": {k: str(v) for k, v in enriched_df.dtypes.to_dict().items()},
            "missing_pct": (enriched_df.isnull().mean() * 100.0).round(4).to_dict(),
            "physics_signature": signature,
            "physics_decision": decision,
            "physics_new_features": new_feature_names,
            "physics_conservation_flags": conservation_flags,
        }

        return {
            "signature": signature,
            "decision": decision,
            "new_feature_names": new_feature_names,
            "conservation_flags": conservation_flags,
            "enriched_df": enriched_df,
            "updated_profile": updated_profile,
            "log": log,
        }

    # ── Helpers ───────────────────────────────────────────────────────────────

    def _compute_skewness(self, df: pd.DataFrame) -> dict[str, float]:
        skews: dict[str, float] = {}
        for col in df.select_dtypes(include=[np.number]).columns:
            try:
                skews[col] = float(df[col].dropna().skew())
            except Exception:
                pass
        return skews

    def _check_conservation_laws(
        self,
        df: pd.DataFrame,
        signature: dict[str, Any],
        log: list[str],
    ) -> dict[str, Any]:
        """
        Checks whether energy conservation (and similar constraints) hold in the data.
        High variance in a conserved quantity = data quality issue.
        """
        flags: dict[str, Any] = {}
        cols_lower = {c.lower(): c for c in df.columns}

        def get(name: str) -> pd.Series | None:
            for k, v in cols_lower.items():
                if name in k:
                    return df[v]
            return None

        def first_available(*names: str) -> pd.Series | None:
            for name in names:
                series = get(name)
                if series is not None:
                    return series
            return None

        # Mechanical energy conservation
        mass = first_available("mass", "weight")
        velocity = first_available("velocity", "speed")
        height = first_available("height", "altitude")
        if mass is not None and velocity is not None and height is not None:
            try:
                total_e = 0.5 * mass * velocity ** 2 + mass * 9.81 * height
                relative_variance = float(total_e.var() / (abs(total_e.mean()) + 1e-9))
                flags["mechanical_energy_variance_ratio"] = relative_variance
                flags["mechanical_energy_conserved"] = relative_variance < 0.10
                if relative_variance > 0.10:
                    log.append(
                        f"[PhysicsMathAgent] Conservation warning: mechanical energy "
                        f"variance ratio={relative_variance:.3f} (>10% — data may have "
                        f"measurement errors or missing friction terms)."
                    )
            except Exception:
                pass

        # Ohm's law residual quality check
        voltage = first_available("voltage", "volt")
        current = first_available("current", "amp")
        resistance = first_available("resistance", "resist")
        if voltage is not None and current is not None and resistance is not None:
            try:
                residual = voltage - current * resistance
                residual_cv = float(residual.std() / (abs(residual.mean()) + 1e-9))
                flags["ohms_law_residual_cv"] = residual_cv
                flags["ohms_law_consistent"] = residual_cv < 0.15
                if residual_cv > 0.15:
                    log.append(
                        f"[PhysicsMathAgent] Conservation warning: Ohm's law residual "
                        f"CV={residual_cv:.3f} — check for outlier V/I/R rows."
                    )
            except Exception:
                pass

        # Ideal gas law check: PV/T should be constant
        pressure = get("pressure")
        volume = get("volume")
        temperature = first_available("temperature", "temp")
        if pressure is not None and volume is not None and temperature is not None:
            try:
                pv_over_t = (pressure * volume) / (temperature + 273.15 + 1e-9)
                cv = float(pv_over_t.std() / (abs(pv_over_t.mean()) + 1e-9))
                flags["ideal_gas_pv_t_cv"] = cv
                flags["ideal_gas_consistent"] = cv < 0.10
                if cv > 0.10:
                    log.append(
                        f"[PhysicsMathAgent] Conservation warning: PV/T coefficient "
                        f"of variation={cv:.3f} — gas may be non-ideal or data noisy."
                    )
            except Exception:
                pass

        return flags

    @staticmethod
    def _empty_result(df: pd.DataFrame, profile: dict, log: list[str]) -> dict[str, Any]:
        return {
            "signature": {"has_physics": False, "has_math": False, "confidence": 0.0},
            "decision": {"apply": False, "reason": "Detection failed"},
            "new_feature_names": [],
            "conservation_flags": {},
            "enriched_df": df,
            "updated_profile": profile,
            "log": log,
        }
