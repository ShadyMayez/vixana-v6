"""Build an operator-preregistered ConfirmationCriterion.

⛔ THIS IS THE PRODUCER B-1 FOUND MISSING. The consumer was complete and reachable —
config -> build_manifest -> write_immutable_manifest (x-mode, criterion_ref inside
compute_manifest_hash) -> confirmation reads criterion_ref -> evaluate_confirmation.
Nothing constructed the value. This does.

⛔ IT IS NOT THE AGENTIC ANSWER AND DOES NOT PRETEND TO BE. `derivation_method` is
`operator_preregistered`, which is a distinct enum value from `agent_proposed`
precisely so the record can tell them apart when a framing agent eventually
produces one through the same commitment path.

⛔ THE FLOOR IS NOT CHOSEN HERE. It is read from the pre-registration committed at
`30ee519` before this module existed:

    floor = raw_pre_transform_baseline + MDE(confirmation_partition_size)
          = 0.6809 + 0.0664 = 0.7473

Both inputs were fixed independently of the observed confirmation score of 0.8292 —
one is a pre-training probe, the other a function of partition size alone. See
`docs/confirmation_floor_preregistration.md` for why that ordering is what makes
the floor credible rather than fitted.
"""
from __future__ import annotations

import hashlib
import json
from typing import Any

# Committed at 30ee519, BEFORE this module existed. Not recomputed here: a value
# re-derived at the point of use is a value that can drift from its commitment.
PREREGISTERED_FLOOR = 0.7473
PREREGISTRATION_DOC = "docs/confirmation_floor_preregistration.md"
RAW_BASELINE = 0.6809
MDE_AT_CONFIRMATION_N = 0.0664


def build_operator_criterion(*, metric_id: str, study_digest: str,
                             direction: str = "MAXIMIZE",
                             threshold_value: float = PREREGISTERED_FLOOR,
                             evidence_ids: tuple[str, ...] | None = None) -> dict[str, Any]:
    """The committed floor, as a mapping ready for `config["confirmation_criterion"]`.

    `threshold_value`/`evidence_ids` default to bank-marketing's own registration so the
    existing `run_v5_production.py` call site is unaffected. Other callers (e.g. a
    per-dataset P9 floor) must pass their own -- reusing 0.7473 for an input this
    function was not derived for is a floor computed for a run that never happened.
    """
    if evidence_ids is None:
        evidence_ids = (
            f"{PREREGISTRATION_DOC}#floor",
            f"raw_pre_transform_baseline={RAW_BASELINE}",
            f"mde_at_confirmation_n={MDE_AT_CONFIRMATION_N}",
        )
    payload = {
        "criterion_id": "crit_operator_preregistered_v1",
        "schema_version": "1",
        "study_digest": study_digest,
        "metric_id": metric_id,
        "metric_version": "1",
        "metric_params": {},
        "direction": direction,
        "comparison_mode": "ABSOLUTE",
        "threshold_value": threshold_value,
        "baseline_artifact_digest": None,      # required to be None for ABSOLUTE
        "uncertainty_method": "none",
        "confidence_level": 0.95,
        "margin": 0.0,
        "aggregation_policy": "mean",
        "slice_policy": "none",
        # ⛔ the enum value that distinguishes this from an agent-proposed floor
        "derivation_method": "operator_preregistered",
        # ⛔ POPULATED ON FIRST REAL USE. A provenance field left empty on its first
        # use stays empty; this references the pre-registration rather than run
        # evidence, which is what an operator-preregistered floor legitimately has.
        "evidence_ids": evidence_ids,
        "development_closure_receipt": "operator_preregistered_before_run",
        "committed_by": "operator",
        "commitment_digest": "",
    }
    # commitment_digest binds the criterion's own content, so a field edited after
    # commitment is detectable independently of the manifest hash.
    body = {k: v for k, v in payload.items() if k != "commitment_digest"}
    payload["commitment_digest"] = hashlib.sha256(
        json.dumps(body, sort_keys=True, default=str).encode()
    ).hexdigest()
    return payload


__all__ = ["build_operator_criterion", "PREREGISTERED_FLOOR", "PREREGISTRATION_DOC"]
