"""The single atomic V-6 confirmation event.

⛔ THIS MODULE SPENDS A ONE-SHOT, NON-RESETTABLE RESOURCE. It refuses by default
and every gate below must be passed explicitly. Read `docs/v6/v6_confirmation_attack.py`
before changing anything here: each refusal exists because removing it would make
an irreversible act reachable by accident.

Design constraints, from the cohort pre-commitment:

  §5  ONE event covering BOTH studies. There is deliberately no per-study entry
      point: a partial release cannot be withdrawn.
  §5  The TERMINAL partition stays sealed. V-6 opens confirmation ONLY.
  §6  If any prerequisite is unmet, nothing is consumed and the entitlement is
      neither reset nor reused.
  §8  Two criteria for eight finalists, applied identically. This module never
      learns which arm it is judging -- finalists arrive keyed by an opaque
      handle, so there is no branch it could take on an arm's identity.
  §10 The ordering amendment is NOT self-authorizing and is a SEPARATE decision
      from authorizing the event.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from hashlib import sha256
import json
from pathlib import Path
from typing import Any

_REPO = Path(__file__).resolve().parents[3]
_FINALISTS = _REPO / "docs/v6/v6_finalists.json"
_CRITERIA = _REPO / "docs/v6/v6_criteria.json"
_LEDGER = _REPO / "docs/v6/v6_entitlement_ledger.json"
_STUDIES = ("v6_cls", "v6_reg")

# The literal an owner must supply. It is deliberately not a boolean: a truthy
# default, a stray 1, or an argument shifted by one position cannot satisfy it.
_AUTHORIZATION_TOKEN = "OWNER-AUTHORIZES-V6-COHORT-CONFIRMATION"


class ConfirmationRefused(RuntimeError):
    """The cohort confirmation cannot proceed. Nothing was consumed."""


@dataclass(frozen=True)
class CohortResult:
    """Released only after the ENTIRE cohort finishes (§5)."""

    studies: tuple[str, ...]
    verdicts: list[dict[str, Any]] = field(default_factory=list)
    entitlement_consumed: bool = False
    cohort_digest: str = ""


def _load(path: Path, what: str) -> Any:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise ConfirmationRefused(f"{what} is unavailable or malformed: {path}") from exc


def entitlement_consumed() -> bool:
    """True once the cohort event has occurred. There is no reset counterpart."""
    if not _LEDGER.exists():
        return False
    try:
        return bool(json.loads(_LEDGER.read_text(encoding="utf-8")).get("consumed"))
    except (OSError, json.JSONDecodeError):
        # An unreadable ledger is treated as CONSUMED, never as available. The
        # failure that loses the ledger must not also unlock the resource.
        return True


def _record_consumption(cohort_digest: str) -> None:
    payload = {
        "artifact": "v6_entitlement_ledger",
        "consumed": True,
        "cohort_digest": cohort_digest,
        "scope": "V-6 atomic cohort confirmation, both studies, one event",
        "note": "⛔ NOT RESETTABLE. A failed or repeated cohort is recorded as such; it does "
                "not restore the entitlement. There is deliberately no function in this module "
                "that clears this file.",
    }
    with _LEDGER.open("w", encoding="utf-8") as handle:
        json.dump(payload, handle, indent=2)
        handle.write("\n")


def _evaluate(criterion: dict[str, Any], score: float, baseline: float) -> bool:
    """Apply ONE study criterion. This function cannot see which arm it judges.

    Both rules are expressed in terms of the criterion's own declared inputs, so
    a threshold cannot be introduced here without editing the frozen artifact.
    """
    inputs = criterion["inputs"]
    if criterion["direction"].strip().upper() == "MAXIMIZE":
        margin = inputs["minimum_detectable_effect"]["value"]
        return score >= baseline + margin
    relative = inputs["relative_standard_error_target"]["value"]
    multiple = inputs["uncertainty_multiple"]["value"]
    return score <= baseline * (1 - relative * multiple)


def run_confirmation_cohort(
    *,
    owner_authorization: str | None = None,
    amendment_10_accepted: bool = False,
    confirmation_scorer: Any = None,
) -> CohortResult:
    """Run the single atomic cohort confirmation, or refuse.

    ⛔ REFUSES BY DEFAULT. Every argument defaults to a value that denies. A path
    that runs unless stopped protects nothing, and this resource cannot be
    restored once spent.

    ``confirmation_scorer`` is the only component permitted to read the
    confirmation partition. It is injected rather than imported so that this
    module holds no protected-data path of its own, and so the attack instrument
    can exercise every refusal above without one existing.
    """
    if owner_authorization != _AUTHORIZATION_TOKEN:
        raise ConfirmationRefused(
            "no owner authorization. This event spends a one-shot, non-resettable "
            f"entitlement and requires the explicit literal {_AUTHORIZATION_TOKEN!r}. "
            "Absence of objection is not authorization."
        )
    if not amendment_10_accepted:
        raise ConfirmationRefused(
            "pre-commitment §10 (criteria ordering) is not accepted. Authorizing the EVENT is a "
            "different decision from accepting the AMENDMENT; §10 states it is not "
            "self-authorizing, and §6 forbids consuming the entitlement while a prerequisite "
            "is unmet."
        )
    if entitlement_consumed():
        raise ConfirmationRefused(
            "the V-6 confirmation entitlement is already consumed. §6: it is not reset and not "
            "reused. A second cohort is refused, never re-run."
        )
    if confirmation_scorer is None:
        raise ConfirmationRefused(
            "no confirmation scorer was supplied; this module deliberately holds no path to "
            "protected data of its own."
        )

    finalists = _load(_FINALISTS, "the frozen finalists artifact")["finalists"]
    criteria = {c["study"]: c for c in _load(_CRITERIA, "the frozen criteria artifact")["criteria"]}

    missing = [study for study in _STUDIES if study not in criteria]
    if missing:
        raise ConfirmationRefused(f"no frozen criterion for {missing}; §6 consume nothing")
    if len(finalists) != 8 or any(not entry.get("freezable") for entry in finalists):
        raise ConfirmationRefused(
            f"expected 8 freezable finalists, found {len(finalists)}; §6 consume nothing")

    # ⛔ ARM IDENTITY IS STRIPPED BEFORE SCORING. The verdict loop below is given
    # an opaque handle, so there is no branch it could take on which arm it is
    # judging even if one were written.
    scored: list[dict[str, Any]] = []
    for index, entry in enumerate(finalists):
        handle = sha256(f"{index}:{entry['candidate_digest']}".encode()).hexdigest()[:16]
        study = entry["study"]
        measurement = confirmation_scorer(
            handle=handle,
            study=study,
            candidate_digest=entry["candidate_digest"],
            metric=entry["metric"],
        )
        scored.append({
            "handle": handle,
            "study": study,
            "confirmation_score": float(measurement["score"]),
            "confirmation_baseline_score": float(measurement["baseline"]),
        })

    # Both studies complete before ANY verdict is formed (§5, atomic release).
    if {row["study"] for row in scored} != set(_STUDIES):
        raise ConfirmationRefused("the cohort did not cover both studies; nothing is released")

    verdicts = []
    for row, entry in zip(scored, finalists):
        criterion = criteria[row["study"]]
        verdicts.append({
            "handle": row["handle"],
            "arm": entry["arm"],  # re-attached only AFTER the verdict is decided
            "study": row["study"],
            "criterion_id": criterion["criterion_id"],
            "confirmation_score": row["confirmation_score"],
            "confirmation_baseline_score": row["confirmation_baseline_score"],
            "accepted": _evaluate(criterion, row["confirmation_score"],
                                  row["confirmation_baseline_score"]),
        })

    cohort_digest = sha256(
        json.dumps(verdicts, sort_keys=True, separators=(",", ":")).encode()
    ).hexdigest()
    _record_consumption(cohort_digest)
    return CohortResult(studies=_STUDIES, verdicts=verdicts,
                        entitlement_consumed=True, cohort_digest=cohort_digest)


__all__ = ["CohortResult", "ConfirmationRefused", "entitlement_consumed",
           "run_confirmation_cohort"]
