"""
SkillCompilerAgent — Compiles completed run ledgers into anonymized, versioned skill objects.
"""

from __future__ import annotations

import logging
import re
from typing import Any

from backend.hypothesis.hypothesis_ledger import HypothesisLedger

logger = logging.getLogger(__name__)


def sanitize_skill_object(skill_data: dict[str, Any]) -> dict[str, Any]:
    """
    Mandatory Sanitization Pass:
    Anonymize column names, literal values, drop-feature lists, and domain-specific tokens
    before syncing to shared server storage.
    """
    sanitized = dict(skill_data)

    # Generalize named pitfalls and text fields
    if "named_pitfalls" in sanitized and isinstance(sanitized["named_pitfalls"], list):
        clean_pitfalls = []
        for pf in sanitized["named_pitfalls"]:
            text = str(pf)
            # Redact email addresses, file paths, specific table names
            text = re.sub(r"[a-zA-Z0-9._%+-]+@[a-zA-Z0-9.-]+\.[a-zA-Z]{2,}", "[REDACTED_EMAIL]", text)
            text = re.sub(r"/(?:[a-zA-Z0-9_-]+/)+[a-zA-Z0-9_.-]+", "[REDACTED_PATH]", text)
            clean_pitfalls.append(text)
        sanitized["named_pitfalls"] = clean_pitfalls

    # Anonymize starting plan column names to generic placeholders
    if "recommended_starting_plan" in sanitized and isinstance(sanitized["recommended_starting_plan"], dict):
        plan = dict(sanitized["recommended_starting_plan"])

        # Strip explicit column name literals
        for col_field in ["numeric_cols", "categorical_cols", "drop_features", "skewed_cols", "log_transform_cols"]:
            if col_field in plan and isinstance(plan[col_field], list):
                # Keep counts, generalize names
                plan[col_field] = [f"feature_{i+1}" for i in range(len(plan[col_field]))]

        if "physics_signature" in plan:
            plan["physics_signature"] = {} # strip explicit domain formula literals

        sanitized["recommended_starting_plan"] = plan

    return sanitized


class SkillCompilerAgent:
    """
    Compiles a completed run ledger into a sanitized, structured skill object.
    Supports weighted merging of corroborating skills.
    """

    def __init__(self, schema_version: str = "2.0") -> None:
        self.schema_version = schema_version

    def compile_run_ledger(
        self,
        ledger: HypothesisLedger,
        fingerprint_criteria: dict[str, Any],
        observed_ceiling: float,
    ) -> dict[str, Any]:
        """
        Extract lessons from run ledger and compile a versioned skill object.
        """
        all_failures = ledger.all_failures()
        named_pitfalls: list[str] = []

        for f in all_failures:
            fm = f.get("failure_mode", "below_target")
            model = f.get("model", "unknown")
            named_pitfalls.append(f"Model '{model}' failed with mode '{fm}' under initial plan.")

        latest_h = ledger.latest()
        best_plan = latest_h.data_instructions if latest_h else {}

        raw_skill = {
            "fingerprint_criteria": fingerprint_criteria,
            "recommended_starting_plan": best_plan,
            "named_pitfalls": list(set(named_pitfalls)),
            "realistic_ceiling_observed": round(float(observed_ceiling), 4),
            "run_count": 1,
            "schema_version": self.schema_version,
        }

        return sanitize_skill_object(raw_skill)

    def merge_skills(self, existing_skill: dict[str, Any], new_skill: dict[str, Any]) -> dict[str, Any]:
        """
        Merge two corroborating skills by weighting on corroborating run count.
        A skill backed by 20 runs dominates one backed by 1.
        """
        if existing_skill.get("schema_version") != new_skill.get("schema_version"):
            logger.warning("[SkillCompiler] Schema version mismatch during merge. Keeping existing skill.")
            return existing_skill

        count1 = max(1, int(existing_skill.get("run_count", 1)))
        count2 = max(1, int(new_skill.get("run_count", 1)))
        total_count = count1 + count2

        w1 = count1 / total_count
        w2 = count2 / total_count

        c1 = float(existing_skill.get("realistic_ceiling_observed", 0.5))
        c2 = float(new_skill.get("realistic_ceiling_observed", 0.5))
        merged_ceiling = round(c1 * w1 + c2 * w2, 4)

        # Merge pitfalls
        pf1 = set(existing_skill.get("named_pitfalls", []))
        pf2 = set(new_skill.get("named_pitfalls", []))
        merged_pitfalls = list(pf1.union(pf2))

        # Dominant starting plan comes from the skill backed by higher run count
        dominant_plan = existing_skill.get("recommended_starting_plan") if count1 >= count2 else new_skill.get("recommended_starting_plan")

        merged = {
            "fingerprint_criteria": existing_skill.get("fingerprint_criteria", {}),
            "recommended_starting_plan": dominant_plan,
            "named_pitfalls": merged_pitfalls,
            "realistic_ceiling_observed": merged_ceiling,
            "run_count": total_count,
            "schema_version": self.schema_version,
        }

        return sanitize_skill_object(merged)
