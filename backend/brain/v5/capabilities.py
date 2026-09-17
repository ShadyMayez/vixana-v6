"""
DevelopmentDataCapability & HoldoutAccessBoundary (Layer 1 Rules)
===================================================================
Enforces Data Boundary Firewall capability separation:
  - Development Search Partition (dev_search_df)
  - Development Confirmation Partition (dev_conf_df)
  - HoldoutAccessBoundary: Requires a TerminalEvaluationCapability instance.
    Logs every attempt to an append-only audit log and generates a 64-character
    SHA-256 content digest (NOT a cryptographic signature) for tamper detection.
"""

import hashlib
import json
import logging
import pandas as pd
from typing import Any, List, Optional, Dict

from backend.governance.custody import CustodyBoundary

logger = logging.getLogger(__name__)

class TerminalEvaluationCapability:
    """Capability token object possessed strictly by the terminal evaluator.

    Security model:
      - Authorization is enforced via ``isinstance()`` check in ``HoldoutAccessBoundary``.
      - ``__init_subclass__`` prevents subclassing by development workers.
      - Within a single Python process, any code that can import this class can
        construct an instance. True process-level isolation requires running the
        terminal evaluator in a separate process or behind an IPC boundary.
      - The current design documents this limitation honestly: it is an
        object-capability guard, NOT an unforgeable cryptographic credential.
    """
    __slots__ = ("_capability_hash",)

    def __init_subclass__(cls, **kwargs):
        raise TypeError(
            "[TerminalEvaluationCapability] Subclassing is prohibited. "
            "Development workers must not extend this class."
        )

    def __init__(self, auth_key: str = "terminal_evaluator_key_v5") -> None:
        self._capability_hash = hashlib.sha256(auth_key.encode("utf-8")).hexdigest()

    def verify_capability(self) -> bool:
        return bool(self._capability_hash)


class HoldoutAccessBoundary:
    """
    Enforces capability isolation around the sealed terminal holdout.
    Requires an explicit TerminalEvaluationCapability object for authorization.
    """

    def __init__(self, provenance_token: str = "authorized_dev_v5") -> None:
        self.provenance_token = provenance_token
        self._append_only_audit_log: List[Dict[str, Any]] = []

    def request_access(self, capability: Any, resource_type: str = "sealed_holdout_rows") -> None:
        """
        Validates access using capability object identity.
        Rejects string names (e.g. requester="terminal_evaluator") fail-closed!
        """
        is_authorized = isinstance(capability, TerminalEvaluationCapability) and capability.verify_capability()

        entry = {
            "requester": str(type(capability).__name__),
            "resource_type": str(resource_type),
            "status": "AUTHORIZED" if is_authorized else "DENIED_FAIL_CLOSED",
            "reason": "Terminal evaluation authorized" if is_authorized else "Development workers & agents are strictly prohibited from accessing sealed holdout data.",
        }
        self._append_only_audit_log.append(entry)

        if not is_authorized:
            logger.warning(
                "[HoldoutAccessBoundary DENIED] Access request with capability '%s' for '%s' was denied fail-closed.",
                type(capability).__name__, resource_type
            )
            raise PermissionError(f"[HoldoutAccessBoundary Firewall] Access denied for capability '{type(capability).__name__}' to sealed holdout.")

    def generate_firewall_receipt(self) -> Dict[str, Any]:
        """Generates authentic 64-character SHA-256 HoldoutFirewallReceipt directly from append-only log."""
        attempted = len(self._append_only_audit_log)
        denied = sum(1 for e in self._append_only_audit_log if e["status"] == "DENIED_FAIL_CLOSED")
        successful = sum(1 for e in self._append_only_audit_log if e["status"] == "AUTHORIZED")

        receipt_payload = {
            "component": "HoldoutAccessBoundary",
            "provenance_token": self.provenance_token,
            "attempted_access_count": attempted,
            "denied_access_count": denied,
            "successful_access_count": successful,
            "firewall_status": "PASS_CLOSED" if successful == 0 else "FAIL_LEAKAGE",
            "audit_log": list(self._append_only_audit_log),
        }
        raw_json = json.dumps(receipt_payload, sort_keys=True)
        # 64-character SHA-256 content digest (NOT a cryptographic signature)
        receipt_payload["receipt_content_digest"] = hashlib.sha256(raw_json.encode("utf-8")).hexdigest()
        return receipt_payload


class DevelopmentDataCapability:
    """Explicit wrapper for authorized development data partitions."""

    def __init__(
        self,
        dev_df: pd.DataFrame,
        target_col: str,
        provenance_token: str = "authorized_dev_v5",
        description: str = "Authorized Development Data Partition",
        conf_split_ratio: float = 0.20,
        seed: int = 42,
    ) -> None:
        self._full_dev_df = dev_df.copy(deep=True)
        self.target_col = target_col
        self.provenance_token = provenance_token
        self.description = description
        self.seed = seed
        self.firewall = HoldoutAccessBoundary(provenance_token=provenance_token)

        if "_row_id" not in self._full_dev_df.columns:
            self._full_dev_df["_row_id"] = [f"dev_{i}" for i in range(len(self._full_dev_df))]

        self.authorized_row_ids = list(self._full_dev_df["_row_id"].astype(str).values)
        self._validate_fail_closed()

        y = self._full_dev_df[self.target_col]
        min_class = y.value_counts().min() if y.nunique() > 1 else 0

        if min_class >= 2:
            self._search_df, self._conf_df = CustodyBoundary.train_test_split(
                self._full_dev_df, test_size=conf_split_ratio, random_state=seed, stratify=y
            )
        else:
            self._search_df, self._conf_df = CustodyBoundary.train_test_split(
                self._full_dev_df, test_size=conf_split_ratio, random_state=seed
            )

        self._search_df = self._search_df.copy(deep=True)
        self._conf_df = self._conf_df.copy(deep=True)

        content_repr = json.dumps({
            "token": self.provenance_token,
            "total_rows": len(self._full_dev_df),
            "search_rows": len(self._search_df),
            "conf_rows": len(self._conf_df),
            "cols": sorted(list(self._full_dev_df.columns)),
            "target": self.target_col,
            "row_ids": self.authorized_row_ids[:20],
        }, sort_keys=True)
        self.provenance_hash = hashlib.sha256(content_repr.encode("utf-8")).hexdigest()

        logger.info(
            "[DevelopmentDataCapability] Firewall initialized: %d search rows, %d confirmation rows. Provenance: %s",
            len(self._search_df), len(self._conf_df), self.provenance_hash[:12]
        )

    @property
    def dev_df(self) -> pd.DataFrame:
        """Returns search partition."""
        return self._search_df.copy(deep=True)

    @property
    def dev_search_df(self) -> pd.DataFrame:
        """Returns development search partition."""
        return self._search_df.copy(deep=True)

    @property
    def dev_conf_df(self) -> pd.DataFrame:
        """Returns locked development confirmation partition."""
        return self._conf_df.copy(deep=True)

    def _validate_fail_closed(self) -> None:
        forbidden_terms = {"terminal_holdout", "sealed_holdout", "_is_sealed"}
        for col in self._full_dev_df.columns:
            if any(term in col.lower() for term in forbidden_terms):
                raise ValueError(f"[Data Firewall Failure] Forbidden holdout metadata detected in column '{col}'")

        if self._full_dev_df["_row_id"].duplicated().any():
            raise ValueError("[Data Firewall Failure] Duplicate row IDs detected in development partition.")

        df_ids = list(self._full_dev_df["_row_id"].astype(str).values)
        if df_ids != self.authorized_row_ids:
            raise ValueError("[Data Firewall Failure] Dataframe row IDs do not match authorized_row_ids sequence.")

        if self.target_col not in self._full_dev_df.columns:
            raise ValueError(f"[Data Firewall Failure] Target column '{self.target_col}' missing.")
        
        if self._full_dev_df[self.target_col].isnull().any():
            raise ValueError(f"[Data Firewall Failure] Target column '{self.target_col}' contains missing values.")

        if not self.provenance_token or not isinstance(self.provenance_token, str):
            raise ValueError("[Data Firewall Failure] Invalid or empty provenance token.")

    def is_verified(self) -> bool:
        return bool(
            self.provenance_token
            and len(self.authorized_row_ids) == len(self._full_dev_df)
            and self.target_col in self._full_dev_df.columns
        )

    def generate_firewall_receipt(self) -> Dict[str, Any]:
        return self.firewall.generate_firewall_receipt()

    def to_dict(self) -> dict[str, Any]:
        return {
            "provenance_token": self.provenance_token,
            "provenance_hash": self.provenance_hash,
            "n_total_rows": len(self._full_dev_df),
            "n_search_rows": len(self._search_df),
            "n_conf_rows": len(self._conf_df),
            "target_col": self.target_col,
            "is_verified": self.is_verified(),
        }
