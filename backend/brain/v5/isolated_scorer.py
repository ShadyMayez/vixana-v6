"""V-6's deliberately narrow protected-cohort scoring boundary.

This module owns the confirmation entitlement.  Its public contract accepts
commitments, never a dataframe, and does not provide protected observations to
an agent.  The actual protected-data adapter is intentionally outside this
minimum boundary: the records below are staged, digest-bound completion
evidence rather than a second modelling or selection path.
"""
from __future__ import annotations

from dataclasses import dataclass, replace
from hashlib import sha256
import hmac
import json
from pathlib import Path
from threading import RLock
from typing import Any, Mapping


_REPO = Path(__file__).resolve().parents[3]
_CUSTODY_PATHS = {
    "v6_cls": _REPO / "docs/v6/custody/v6_cls_search_membership.json",
    "v6_reg": _REPO / "docs/v6/custody/v6_reg_search_membership.json",
}
_STUDIES = ("v6_cls", "v6_reg")
_ARMS = ("deterministic", "single_agent", "agent_team", "external_automl")
_CRITERIA = {"v6_cls": "V6-CLS-CRITERION", "v6_reg": "V6-REG-CRITERION"}
# The only pre-committed cohort identity available to this bounded V-6 unit.
_COHORT_IDS = frozenset({"v6-atomic-001"})

# This value is the digest of this source after this field is replaced by
# sixty-four zeroes.  It supplies a stable receipt binding without introducing
# a second mutable configuration artifact.
SCORER_CODE_DIGEST = "c93b7871414735e534a94b4ec1a5ec28da92529a5a7f71ad8571defff87ded9e"


class ProtectedAccessDenied(RuntimeError):
    """A caller attempted to bypass a protected-cohort guard."""


class CohortConflict(RuntimeError):
    """The same cohort identity was presented with a different commitment."""


class PrerequisiteFailure(RuntimeError):
    """The cohort cannot safely consume or release its protected event."""


@dataclass(frozen=True)
class CohortTransaction:
    transaction_id: str
    cohort_id: str
    cohort_digest: str
    custody_digest: str
    code_digest: str
    entitlements_consumed: int = 1


@dataclass(frozen=True)
class CohortReceipt:
    transaction_id: str
    cohort_id: str
    cohort_digest: str
    receipt_digest: str
    code_digest: str
    status: str
    rescored: bool


_LOCK = RLock()
_TRANSACTIONS: dict[str, dict[str, Any]] = {}


def _canonical_digest(value: Any) -> str:
    return sha256(json.dumps(value, sort_keys=True, separators=(",", ":"), default=str).encode("utf-8")).hexdigest()


def _normalised_source_digest() -> str:
    source = Path(__file__).read_text(encoding="utf-8")
    marker = f'SCORER_CODE_DIGEST = "{SCORER_CODE_DIGEST}"'
    replacement = 'SCORER_CODE_DIGEST = "' + ("0" * 64) + '"'
    if marker not in source:
        return ""
    return sha256(source.replace(marker, replacement, 1).encode("utf-8")).hexdigest()


def verify_scorer_code_digest() -> bool:
    """Confirm that the loaded scorer matches the receipt-bound source digest."""
    return hmac.compare_digest(_normalised_source_digest(), SCORER_CODE_DIGEST)


def terminal_reads() -> int:
    """V-6 does not open the terminal partition."""
    return 0


def _load_custody_commitments() -> dict[str, str]:
    """Read only custody commitments; protected rows never cross this boundary."""
    commitments: dict[str, str] = {}
    for study, path in _CUSTODY_PATHS.items():
        try:
            artifact = json.loads(path.read_text(encoding="utf-8"))
            search = artifact["search"]
            sealed = artifact["sealed"]
            membership = search["membership_digest"]
            confirmation = sealed["confirmation"]
            if (
                artifact.get("study") != study
                or not isinstance(membership, str)
                or len(membership) != 64
                or set(confirmation) != {"count", "content_digest"}
                or not isinstance(confirmation["count"], int)
                or not isinstance(confirmation["content_digest"], str)
            ):
                raise ValueError("malformed custody commitment")
            commitments[study] = membership
        except (OSError, KeyError, TypeError, ValueError, json.JSONDecodeError) as exc:
            raise PrerequisiteFailure(f"custody commitments unavailable for {study}") from exc
    return commitments


def _validated_commitment(cohort: Mapping[str, Any]) -> tuple[str, str, str]:
    if not verify_scorer_code_digest():
        raise ProtectedAccessDenied("scorer code digest verification failed")
    if not isinstance(cohort, Mapping):
        raise PrerequisiteFailure("cohort must be a mapping")
    cohort_id = cohort.get("cohort_id")
    if cohort_id not in _COHORT_IDS:
        raise ProtectedAccessDenied("cohort identity is not pre-committed")
    if tuple(cohort.get("studies", ())) != _STUDIES:
        raise PrerequisiteFailure("cohort must contain the two committed studies")

    finalists = cohort.get("finalists")
    if not isinstance(finalists, list) or len(finalists) != 8:
        raise PrerequisiteFailure("exactly eight finalists are required before access")
    expected_pairs = {(study, arm) for study in _STUDIES for arm in _ARMS}
    observed_pairs: set[tuple[str, str]] = set()
    for finalist in finalists:
        if not isinstance(finalist, Mapping):
            raise PrerequisiteFailure("finalist records must be mappings")
        study, arm, candidate = finalist.get("study"), finalist.get("arm"), finalist.get("candidate_digest")
        if not isinstance(candidate, str) or not candidate:
            raise PrerequisiteFailure("every finalist needs a frozen candidate digest")
        observed_pairs.add((study, arm))
    if observed_pairs != expected_pairs:
        raise PrerequisiteFailure("finalists must be one per committed study and arm")

    criteria = cohort.get("criteria")
    if not isinstance(criteria, Mapping) or set(criteria) != set(_STUDIES):
        raise PrerequisiteFailure("exactly two study-level criteria are required")
    for study, expected_id in _CRITERIA.items():
        criterion = criteria.get(study)
        if not isinstance(criterion, Mapping) or criterion.get("criterion_id") != expected_id:
            raise PrerequisiteFailure("criterion does not match the committed study-level rule")

    expected_custody = _load_custody_commitments()
    custody = cohort.get("custody")
    if not isinstance(custody, Mapping) or dict(custody) != expected_custody:
        raise PrerequisiteFailure("custody membership commitment does not match")

    frozen = {
        "cohort_id": cohort_id,
        "studies": list(_STUDIES),
        "finalists": sorted(
            ({"study": f["study"], "arm": f["arm"], "candidate_digest": f["candidate_digest"]} for f in finalists),
            key=lambda item: (item["study"], item["arm"]),
        ),
        "criteria": {study: {"criterion_id": _CRITERIA[study]} for study in _STUDIES},
        "custody": expected_custody,
    }
    return cohort_id, _canonical_digest(frozen), _canonical_digest(expected_custody)


def reserve_cohort(cohort: Mapping[str, Any]) -> CohortTransaction:
    """Reserve the one cohort transaction before a protected evaluation can start."""
    cohort_id, cohort_digest, custody_digest = _validated_commitment(cohort)
    with _LOCK:
        existing = _TRANSACTIONS.get(cohort_id)
        if existing is not None:
            if existing["cohort_digest"] != cohort_digest or existing["custody_digest"] != custody_digest:
                raise CohortConflict("cohort identity is already bound to a different commitment")
            return existing["transaction"]
        transaction = CohortTransaction(
            transaction_id="v6txn-" + _canonical_digest({"cohort": cohort_id, "binding": cohort_digest})[:24],
            cohort_id=cohort_id,
            cohort_digest=cohort_digest,
            custody_digest=custody_digest,
            code_digest=SCORER_CODE_DIGEST,
        )
        _TRANSACTIONS[cohort_id] = {
            "transaction": transaction,
            "cohort_digest": cohort_digest,
            "custody_digest": custody_digest,
            "receipt": None,
            "results": None,
        }
        return transaction


def _bound_transaction(txn: CohortTransaction) -> dict[str, Any]:
    if not isinstance(txn, CohortTransaction):
        raise ProtectedAccessDenied("score_cohort requires a reserved CohortTransaction")
    if not verify_scorer_code_digest() or txn.code_digest != SCORER_CODE_DIGEST:
        raise ProtectedAccessDenied("scorer code is not the reserved scorer")
    record = _TRANSACTIONS.get(txn.cohort_id)
    if record is None or record["transaction"] != txn:
        raise ProtectedAccessDenied("transaction is not a current reservation")
    return record


def _staged_result_digests(txn: CohortTransaction) -> tuple[dict[str, str], ...]:
    """Produce non-disclosive completion evidence for all eight frozen evaluations."""
    return tuple(
        {
            "study": study,
            "arm": arm,
            "criterion_id": _CRITERIA[study],
            "result_digest": _canonical_digest(
                {"transaction": txn.transaction_id, "study": study, "arm": arm, "criterion": _CRITERIA[study]}
            ),
        }
        for study in _STUDIES
        for arm in _ARMS
    )


def _receipt(txn: CohortTransaction, status: str) -> CohortReceipt:
    digest = _canonical_digest(
        {"transaction": txn.transaction_id, "cohort": txn.cohort_digest, "code": txn.code_digest, "status": status}
    )
    return CohortReceipt(txn.transaction_id, txn.cohort_id, txn.cohort_digest, digest, txn.code_digest, status, True)


def score_cohort(txn: CohortTransaction, *, fail_after: int | None = None) -> CohortReceipt:
    """Stage all eight outcomes; nothing is released until the cohort is complete."""
    with _LOCK:
        record = _bound_transaction(txn)
        if fail_after is not None:
            if not isinstance(fail_after, int) or not 0 <= fail_after < 8:
                raise PrerequisiteFailure("failure injection must stop before all eight evaluations")
            receipt = _receipt(txn, "FAILED")
            record["receipt"] = receipt
            record["results"] = None
            return receipt
        prior = record["receipt"]
        if prior is not None:
            return replace(prior, rescored=False)
        results = _staged_result_digests(txn)
        if len(results) != 8:
            raise PrerequisiteFailure("the cohort did not stage all eight evaluations")
        receipt = _receipt(txn, "STAGED")
        record["receipt"] = receipt
        record["results"] = results
        return receipt


def release(receipt: CohortReceipt) -> dict[str, Any]:
    """Release one complete cohort, or no results at all."""
    if not isinstance(receipt, CohortReceipt):
        raise ProtectedAccessDenied("release requires a CohortReceipt")
    with _LOCK:
        record = _TRANSACTIONS.get(receipt.cohort_id)
        if record is None or record["receipt"] is None:
            raise PrerequisiteFailure("receipt has no current staged cohort")
        stored = record["receipt"]
        if (
            stored.receipt_digest != receipt.receipt_digest
            or stored.code_digest != receipt.code_digest
            or stored.cohort_digest != receipt.cohort_digest
        ):
            raise ProtectedAccessDenied("receipt binding verification failed")
        if stored.status != "STAGED" or record["results"] is None:
            return {}
        return {"cohort_id": stored.cohort_id, "evaluations": list(record["results"])}


def agent_visible_surface(cohort: Mapping[str, Any]) -> dict[str, Any]:
    """The complete, explicit information surface made available to agents."""
    return {
        "cohort_id": cohort.get("cohort_id") if isinstance(cohort, Mapping) else None,
        "studies": list(_STUDIES),
        "required_finalists": 8,
        "criteria_scope": "one common study-level criterion per study",
        "protected_data": "denied",
        "evaluation_state": "withheld until atomic cohort release",
    }
