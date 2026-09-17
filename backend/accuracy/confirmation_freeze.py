"""Phase 16 — pre-confirmation freeze and dry run.

The goal is to make the confirmation event a formality, because everything it depends on
is already fixed and verified.

Two hazards this module exists to defuse:

  1. The first real confirmation must not be the first execution of the confirmation path.
     ``dry_run`` executes the entire path against a resampled slice of SEARCH, which is a
     spendable input, so manifest read, criterion evaluation, transform application,
     scoring and receipt writing have all run before anything protected is touched.

  2. Reserve-then-evaluate. The entitlement is recorded as spent BEFORE the evaluation
     runs, so an evaluation that raises afterwards spends the one shot on nothing.
     ``FreezeManifest.readiness`` refuses to declare readiness until a dry run has
     succeeded, which is the only thing that reduces that risk to near zero.
"""
from __future__ import annotations

import json
from dataclasses import dataclass, field
from hashlib import sha256
from pathlib import Path
import re
from typing import Any, Callable, Mapping, Sequence

REQUIRED_FREEZE_KEYS = (
    "dataset_digest",
    "feature_recipe",
    "fold_definition",
    "model_family",
    "hyperparameters",
    "model_bytes_digest",
    "ensemble_weights",
    "calibrator",
    "decision_threshold",
    "confirmation_criterion",
    "budget",
    "environment_digest",
)

# Presence is not a binding.  These values identify the exact fitted artifact and
# execution context that will reach confirmation, so a null/empty placeholder would
# make a manifest look complete while leaving the confirmation model mutable.
REQUIRED_BOUND_FREEZE_KEYS = (
    "dataset_digest",
    "feature_recipe",
    "fold_definition",
    "model_family",
    "hyperparameters",
    "model_bytes_digest",
    "calibrator",
    "decision_threshold",
    "confirmation_criterion",
    "budget",
    "environment_digest",
)


class FreezeError(ValueError):
    """The freeze manifest is incomplete or the path is not ready."""


class CriterionUnavailable(FreezeError):
    """No confirmation criterion is registered, so confirmation cannot rule."""


@dataclass(frozen=True)
class FreezeManifest:
    payload: Mapping[str, Any]
    manifest_digest: str = ""

    @staticmethod
    def build(items: Mapping[str, Any]) -> "FreezeManifest":
        missing = [k for k in REQUIRED_FREEZE_KEYS if k not in items]
        if missing:
            raise FreezeError(f"freeze manifest is missing required items: {missing}")
        unbound = [k for k in REQUIRED_BOUND_FREEZE_KEYS if items.get(k) in (None, "", {}, [])]
        if unbound:
            raise FreezeError(f"freeze manifest has unbound required items: {unbound}")
        digest = items["model_bytes_digest"]
        if not isinstance(digest, str) or not re.fullmatch(r"[0-9a-f]{64}", digest):
            raise FreezeError("model_bytes_digest must be a lowercase SHA-256 digest")
        body = {k: items[k] for k in sorted(items)}
        digest = sha256(
            json.dumps(body, sort_keys=True, separators=(",", ":"), default=str).encode()
        ).hexdigest()
        return FreezeManifest(payload=body, manifest_digest=digest)

    def assert_criterion_registered(self) -> None:
        """B-1. Without a criterion_ref, confirmation returns INCONCLUSIVE.

        Checked here rather than at the event, because discovering it at the event means
        discovering it after the entitlement is reserved.
        """
        criterion = self.payload.get("confirmation_criterion") or {}
        reference = criterion.get("criterion_ref") if isinstance(criterion, Mapping) else None
        if not reference:
            raise CriterionUnavailable(
                "confirmation_criterion.criterion_ref is null; confirmation would return "
                "INCONCLUSIVE / CONFIRMATION_UNCOMPUTABLE. B-1 must close first."
            )

    def readiness(self, *, dry_run_passed: bool, entitlement_fresh: bool) -> dict[str, Any]:
        """Every precondition, each answered independently."""
        blockers: list[str] = []
        try:
            self.assert_criterion_registered()
            criterion_ok = True
        except CriterionUnavailable as exc:
            criterion_ok = False
            blockers.append(str(exc))
        if not dry_run_passed:
            blockers.append("the confirmation path has not been executed end to end on a "
                            "spendable input; the first real run must not be the first run")
        if not entitlement_fresh:
            blockers.append("no fresh confirmation entitlement; the prior one is spent and "
                            "cannot be reused or reset")
        return {
            "manifest_digest": self.manifest_digest,
            "criterion_registered": criterion_ok,
            "dry_run_passed": bool(dry_run_passed),
            "entitlement_fresh": bool(entitlement_fresh),
            "ready": not blockers,
            "blockers": blockers,
        }

    def write(self, path: str | Path) -> bytes:
        data = (json.dumps(
            {"manifest_digest": self.manifest_digest, "payload": dict(self.payload)},
            indent=2, sort_keys=True, default=str,
        ) + "\n").encode()
        Path(path).write_bytes(data)
        return data


@dataclass(frozen=True)
class Prediction:
    """Written down BEFORE the event. A prediction that fails in a distinguishable
    direction is worth more than one that lands."""

    expected_score: float
    interval_low: float
    interval_high: float
    expected_gap: float
    gap_attribution: str
    pass_expected: bool
    what_would_surprise: Sequence[str] = field(default_factory=tuple)

    def to_dict(self) -> dict[str, Any]:
        if not self.what_would_surprise:
            raise FreezeError(
                "a prediction with nothing that would surprise you is not a prediction"
            )
        return {
            "expected_score": self.expected_score,
            "interval": [self.interval_low, self.interval_high],
            "expected_gap": self.expected_gap,
            "gap_attribution": self.gap_attribution,
            "pass_expected": self.pass_expected,
            "what_would_surprise": list(self.what_would_surprise),
        }


def dry_run(
    manifest: FreezeManifest,
    resampled_search_rows: Sequence[str],
    evaluate: Callable[[Mapping[str, Any], Sequence[str]], Mapping[str, Any]],
    *,
    protected_row_ids: Sequence[str] = (),
) -> dict[str, Any]:
    """Execute the full confirmation path against SEARCH rows, never confirmation rows.

    The protected-row check is a guard, not a formality: a dry run that accidentally
    reached protected rows would spend exactly what it exists to protect.
    """
    protected = set(protected_row_ids)
    intruders = sorted(protected.intersection(resampled_search_rows))
    if intruders:
        raise FreezeError(
            f"dry run was handed {len(intruders)} protected rows "
            f"(first: {intruders[:3]}); refused"
        )
    if not resampled_search_rows:
        raise FreezeError("dry run needs a non-empty resampled slice")
    outcome = evaluate(manifest.payload, list(resampled_search_rows))
    return {
        "executed": True,
        "n_rows": len(resampled_search_rows),
        "manifest_digest": manifest.manifest_digest,
        "protected_rows_touched": 0,
        "outcome": dict(outcome),
    }
