"""
Vixana Phase 1 Split Policy & Identifier Quarantine Engine (v5.0)
===================================================================
Establishes typed SplitPolicyDecision, temporal split validation, and identifier quarantine.
"""
from __future__ import annotations
import hashlib
import json
import logging
from decimal import Decimal, ROUND_FLOOR
from dataclasses import dataclass, field
from enum import Enum
from typing import Any, Dict, List, Optional, Set, Tuple
import numpy as np
import pandas as pd
from sklearn.model_selection import KFold, StratifiedKFold, TimeSeriesSplit

from backend.governance.custody import CustodyBoundary

logger = logging.getLogger(__name__)


# Committed custody envelopes, MetricPolicy, and the split engine share this
# closed task vocabulary.  Do not infer a classification subtype from target
# values: an envelope must commit it explicitly.
CANONICAL_TASK_TYPES = frozenset({"binary", "multiclass", "regression"})
_CLASSIFICATION_TASK_TYPES = frozenset({"binary", "multiclass"})


def _allowed_task_types() -> str:
    return ", ".join(sorted(CANONICAL_TASK_TYPES))


def normalize_task_type(task_type: str | None, *, subtype: str | None = None) -> str:
    """Return a committed canonical task type or fail with an actionable error.

    ``classification`` is a legacy umbrella term, not a committed task type.
    It is accepted only through this explicit compatibility adapter and only
    when its binary/multiclass subtype is supplied by the caller.  The splitter
    itself never supplies that subtype from target cardinality.
    """
    if task_type in CANONICAL_TASK_TYPES:
        return task_type

    allowed = _allowed_task_types()
    if task_type == "classification":
        if subtype in _CLASSIFICATION_TASK_TYPES:
            return subtype
        raise InfeasibleSplitPolicy(
            "legacy task_type 'classification' is ambiguous and requires an explicit "
            "subtype of 'binary' or 'multiclass'; "
            f"allowed canonical task types: {allowed}"
        )

    raise InfeasibleSplitPolicy(
        f"unsupported committed task_type: {task_type!r}; "
        f"allowed canonical task types: {allowed}"
    )


def _row_content_digests(df: pd.DataFrame, *, row_id_col: str = "_row_id") -> list[str]:
    """Return deterministic SHA-256 digests of row values, excluding row labels."""
    content = df.drop(columns=[row_id_col], errors="ignore")
    columns = [str(column) for column in content.columns]
    digests: list[str] = []
    for row in content.itertuples(index=False, name=None):
        payload = json.dumps(
            {
                "columns": columns,
                "values": [
                    {"type": type(value).__qualname__, "value": str(value)}
                    for value in row
                ],
            },
            ensure_ascii=False,
            separators=(",", ":"),
        )
        digests.append(hashlib.sha256(payload.encode("utf-8")).hexdigest())
    return digests


def _dataset_content_digest(df: pd.DataFrame, *, row_id_col: str = "_row_id") -> str:
    """Commit to the ordered row content of a dataset, never its row identifiers."""
    payload = json.dumps(
        _row_content_digests(df, row_id_col=row_id_col),
        separators=(",", ":"),
    )
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


class PartitionOverlapViolation(RuntimeError):
    """Raised when row content appears in more than one split partition."""


class SplitStrategy(str, Enum):
    STRATIFIED = "stratified"
    TIME_AWARE = "time_aware"
    GROUP_AWARE = "group_aware"
    UNRESOLVED = "SPLIT_POLICY_UNRESOLVED"


class SplitPolicy(str, Enum):
    """The committed, closed vocabulary for custody split assignment."""

    IID_STRATIFIED_CLASSIFICATION = "IID_STRATIFIED_CLASSIFICATION"
    IID_RANDOM_REGRESSION = "IID_RANDOM_REGRESSION"
    GROUP_HOLDOUT = "GROUP_HOLDOUT"
    TEMPORAL_HOLDOUT = "TEMPORAL_HOLDOUT"
    GROUPED_TEMPORAL_HOLDOUT = "GROUPED_TEMPORAL_HOLDOUT"


class InfeasibleSplitPolicy(ValueError):
    """A committed split policy cannot be satisfied without relaxing it."""

    code = "INFEASIBLE_SPLIT_POLICY"


@dataclass
class SplitPolicyDecision:
    requested_strategy: str
    resolved_strategy: SplitStrategy
    evidence: Dict[str, Any] = field(default_factory=dict)
    time_column: Optional[str] = None
    group_column: Optional[str] = None
    ordering_policy: str = "row_order"
    embargo: float = 0.0
    validation_result: bool = True
    policy_hash: str = ""
    fold_assignment_hash: str = ""

    def to_dict(self) -> Dict[str, Any]:
        return {
            "requested_strategy": self.requested_strategy,
            "resolved_strategy": self.resolved_strategy.value,
            "evidence": self.evidence,
            "time_column": self.time_column,
            "group_column": self.group_column,
            "ordering_policy": self.ordering_policy,
            "embargo": self.embargo,
            "validation_result": self.validation_result,
            "policy_hash": self.policy_hash,
            "fold_assignment_hash": self.fold_assignment_hash,
        }


class IdentifierQuarantine:
    """
    Quarantines identifier columns (e.g. 'Id', 'ID', '_row_id') by default.
    Prohibits ratios, products, encodings, and group statistics on identifiers
    unless a typed provenance decision establishes predictive meaning.
    """

    DEFAULT_ID_PATTERNS = {"id", "player_id", "row_id", "_row_id", "index", "player"}

    @classmethod
    def is_identifier(cls, col_name: str) -> bool:
        norm = col_name.lower().strip()
        return norm in cls.DEFAULT_ID_PATTERNS or norm.endswith("_id") or norm.startswith("id_")

    @classmethod
    def filter_features(cls, columns: List[str], allowed_ids: Optional[Set[str]] = None) -> List[str]:
        allowed = allowed_ids or set()
        clean_cols = []
        for c in columns:
            if cls.is_identifier(c) and c not in allowed:
                logger.info("[IdentifierQuarantine] Quarantining identifier feature column '%s'", c)
                continue
            clean_cols.append(c)
        return clean_cols


class SplitPolicyEngine:
    """
    Resolves and enforces fold-assignment splits and temporal ordering integrity.
    """

    def resolve_split_policy(
        self,
        df: pd.DataFrame,
        requested_strategy: str,
        target_col: str,
        time_col: Optional[str] = None,
        group_col: Optional[str] = None,
    ) -> SplitPolicyDecision:
        evidence = {"n_rows": len(df), "target_col": target_col}

        # Check temporal column validity
        if requested_strategy == "time_aware" and time_col and time_col in df.columns:
            # Verify temporal ordering monotonicity
            time_vals = df[time_col].dropna().values
            is_sorted = bool(np.all(time_vals[:-1] <= time_vals[1:])) if len(time_vals) > 1 else True
            evidence["time_col_present"] = True
            evidence["is_sorted"] = is_sorted

            policy_payload = json.dumps(
                {
                    "resolved_strategy": SplitStrategy.TIME_AWARE.value,
                    "target_col": target_col,
                    "time_col": time_col,
                    "dataset_content_digest": _dataset_content_digest(df),
                },
                sort_keys=True,
                separators=(",", ":"),
            )
            policy_hash = hashlib.sha256(policy_payload.encode("utf-8")).hexdigest()[:12]
            return SplitPolicyDecision(
                requested_strategy=requested_strategy,
                resolved_strategy=SplitStrategy.TIME_AWARE,
                evidence=evidence,
                time_column=time_col,
                ordering_policy="chronological" if is_sorted else "sorted_by_time_col",
                validation_result=True,
                policy_hash=policy_hash,
            )

        # This legacy decision API can preserve an explicitly requested
        # stratified strategy, but it must not infer a task from target
        # cardinality.  New custody assignment uses generate_split(), whose
        # task type and SplitPolicy are both committed inputs.
        resolved = (
            SplitStrategy.STRATIFIED
            if requested_strategy == SplitStrategy.STRATIFIED.value
            else SplitStrategy.UNRESOLVED
        )

        policy_payload = json.dumps(
            {
                "resolved_strategy": resolved.value,
                "target_col": target_col,
                "dataset_content_digest": _dataset_content_digest(df),
            },
            sort_keys=True,
            separators=(",", ":"),
        )
        policy_hash = hashlib.sha256(policy_payload.encode("utf-8")).hexdigest()[:12]
        return SplitPolicyDecision(
            requested_strategy=requested_strategy,
            resolved_strategy=resolved,
            evidence=evidence,
            ordering_policy="row_order",
            validation_result=resolved != SplitStrategy.UNRESOLVED,
            policy_hash=policy_hash,
        )

    def generate_fold_assignments(
        self,
        df: pd.DataFrame,
        target_col: str,
        policy: SplitPolicyDecision,
        n_splits: int = 5,
        seed: int = 42,
    ) -> List[Tuple[np.ndarray, np.ndarray]]:
        """
        Generates fold train/val index splits matching the resolved policy.
        Enforces that future rows cannot train models predicting earlier rows when TIME_AWARE.
        """
        if policy.resolved_strategy == SplitStrategy.TIME_AWARE and policy.time_column and policy.time_column in df.columns:
            df_sorted = df.sort_values(by=policy.time_column)
            tss = TimeSeriesSplit(n_splits=n_splits)
            splits = list(tss.split(df_sorted))
            logger.info("[SplitPolicyEngine] Generated %d TimeSeriesSplit folds aligned on '%s'.", n_splits, policy.time_column)
            return splits

        # Stratified K-Fold default
        skf = StratifiedKFold(n_splits=n_splits, shuffle=True, random_state=seed)
        splits = list(skf.split(df, df[target_col]))
        logger.info("[SplitPolicyEngine] Generated %d StratifiedKFold splits.", n_splits)
        return splits


@dataclass
class ThreeWaySplitResult:
    """Three-way partition for V6 governance pipeline.

    search_df:        Used for OOF search (Stage 1-4 loop)
    confirmation_df:  Used for one-shot confirmation (Stage 5c)
    holdout_df:       Sealed holdout (terminal evaluation only)
    """
    search_df: pd.DataFrame
    confirmation_df: pd.DataFrame
    holdout_df: pd.DataFrame
    search_row_ids: list[Any]
    confirmation_row_ids: list[Any]
    holdout_row_ids: list[Any]
    split_hash: str  # SHA-256 of partitioned row-content commitments
    row_id_col: str = "_row_id"
    # Windowed policies retain every row that is not assigned to a partition in
    # an explicit exclusion receipt.  Legacy IID results leave these empty.
    excluded_df: Optional[pd.DataFrame] = None
    excluded_row_ids: list[Any] = field(default_factory=list)
    excluded_digest: Optional[str] = None
    policy: Optional[SplitPolicy] = None
    split_policy_digest: Optional[str] = None
    # The canonical task type resolved for this split. Carried so the custody
    # receipt can state it in the clear beside the digest that binds it; a
    # commitment nobody can read is only checkable by recomputation.
    task_type: Optional[str] = None

    def validate_disjoint(self, allow_duplicates: bool = False) -> bool:
        """Verify pairwise disjointness from row content, not mutable labels."""
        if allow_duplicates:
            s_ids = set(self.search_row_ids)
            c_ids = set(self.confirmation_row_ids)
            h_ids = set(self.holdout_row_ids)
            return (
                len(s_ids & c_ids) == 0
                and len(s_ids & h_ids) == 0
                and len(c_ids & h_ids) == 0
            )
        s_set = set(_row_content_digests(self.search_df, row_id_col=self.row_id_col))
        c_set = set(_row_content_digests(self.confirmation_df, row_id_col=self.row_id_col))
        h_set = set(_row_content_digests(self.holdout_df, row_id_col=self.row_id_col))
        return (
            len(s_set & c_set) == 0
            and len(s_set & h_set) == 0
            and len(c_set & h_set) == 0
        )



def row_content_binding(row, feature_columns) -> str:
    """THE single canonical row->content binding used by custody producers AND verifiers.

    ⛔ ONE DEFINITION ONLY. A second implementation agrees until one of them
    changes; this project has already lost time to two components computing the
    same digest slightly differently. Both the custody artifact producer and
    `v6_arms` verification call THIS function.

    Canonicalisation, reproduced against the shipped V-6 artifacts at 1820/1820:
      * payload = every column EXCEPT the target -- `_row_id` IS INCLUDED;
      * json.dumps(payload, sort_keys=True, default=str) -- `default=str` matters,
        because numpy.float64 is not JSON-serialisable, so the digest is over
        pandas' string rendering rather than over the float;
      * sha256, truncated to 16 hex characters.

    The target is excluded so a binding carries NO label information -- proved by
    permuting the target and confirming every binding byte-identical.
    """
    payload = {k: v for k, v in row.items() if k in feature_columns}
    return hashlib.sha256(
        json.dumps(payload, sort_keys=True, default=str).encode()
    ).hexdigest()[:16]


def binding_feature_columns(columns, target_col):
    """Columns entering a row content binding: everything but the target."""
    return [c for c in columns if c != target_col]

def generate_three_way_split(
    df: pd.DataFrame,
    target_col: str,
    row_id_col: str = "_row_id",
    *,
    search_ratio: float = 0.64,
    confirmation_ratio: float = 0.16,
    seed: int = 42,
    task_type: str | None = None,
    stratify: bool | None = None,
) -> ThreeWaySplitResult:
    """Generate a three-way split (search, confirmation, holdout).

    Default ratios: 64% search / 16% confirmation / 20% holdout.
    These match the V6 spec's recommended partition sizes.

    The split is deterministic for a given seed and row ordering.
    Partitions maintain class balance via stratification for classification tasks.

    Args:
        df: Full dataset (must contain target_col and row_id_col).
        target_col: Target column name.
        row_id_col: Row identifier column name.
        search_ratio: Fraction for search partition.
        confirmation_ratio: Fraction for confirmation partition.
        seed: Random seed for reproducibility.
        task_type: Optional task type ("binary", "multiclass", "regression").
        stratify: Optional explicit flag to enable/disable stratification.

    Returns:
        ThreeWaySplitResult with three disjoint DataFrames.
    """
    holdout_ratio = 1.0 - search_ratio - confirmation_ratio
    if holdout_ratio <= 0 or holdout_ratio >= 1.0:
        raise ValueError(
            f"Invalid split ratios: search={search_ratio}, "
            f"confirmation={confirmation_ratio}, "
            f"holdout={holdout_ratio:.2f}"
        )

    # Ensure row IDs exist
    if row_id_col not in df.columns:
        df = df.copy()
        df[row_id_col] = list(range(len(df)))

    y = df[target_col]

    # Derive integer partition sizes from policy ratios before splitting.  The
    # protected partition rounds down so it never removes more development rows
    # than the policy permits; the remaining partitions then cover every row.
    total_rows = len(df)
    ratio_total = Decimal(str(search_ratio)) + Decimal(str(confirmation_ratio))
    terminal_ratio = Decimal("1") - ratio_total
    terminal_n = int((Decimal(total_rows) * terminal_ratio).to_integral_value(rounding=ROUND_FLOOR))
    dev_n = total_rows - terminal_n
    confirmation_n = round(
        Decimal(dev_n) * Decimal(str(confirmation_ratio)) / ratio_total
    )
    search_n = dev_n - confirmation_n
    if min(search_n, confirmation_n, terminal_n) <= 0:
        raise ValueError(
            "Three-way split ratios produce an empty partition for "
            f"{total_rows} rows: search={search_n}, "
            f"confirmation={confirmation_n}, terminal={terminal_n}"
        )

    if stratify is False or task_type == "regression":
        stratify_y = None
    elif stratify is True:
        stratify_y = y
    else:
        is_float_target = pd.api.types.is_float_dtype(y) and y.nunique() > 20
        stratify_y = y if (not is_float_target and y.value_counts().min() >= 2) else None

    # Step 1: Split off sealed holdout
    df_dev, df_holdout = CustodyBoundary.train_test_split(
        df,
        test_size=terminal_n,
        random_state=seed,
        stratify=stratify_y,
    )

    # Step 2: Split development into search + confirmation
    stratify_dev = (
        df_dev[target_col]
        if (stratify_y is not None and df_dev[target_col].value_counts().min() >= 2)
        else None
    )
    df_search, df_confirmation = CustodyBoundary.train_test_split(
        df_dev,
        test_size=confirmation_n,
        random_state=seed,
        stratify=stratify_dev,
    )

    search_ids = df_search[row_id_col].tolist()
    conf_ids = df_confirmation[row_id_col].tolist()
    holdout_ids = df_holdout[row_id_col].tolist()

    # Compute split hash for provenance
    assignment_payload = json.dumps({
        "search": sorted(_row_content_digests(df_search, row_id_col=row_id_col)),
        "confirmation": sorted(_row_content_digests(df_confirmation, row_id_col=row_id_col)),
        "holdout": sorted(_row_content_digests(df_holdout, row_id_col=row_id_col)),
    }, sort_keys=True, separators=(",", ":"))
    split_hash = hashlib.sha256(assignment_payload.encode("utf-8")).hexdigest()

    result = ThreeWaySplitResult(
        search_df=df_search.reset_index(drop=True),
        confirmation_df=df_confirmation.reset_index(drop=True),
        holdout_df=df_holdout.reset_index(drop=True),
        search_row_ids=search_ids,
        confirmation_row_ids=conf_ids,
        holdout_row_ids=holdout_ids,
        split_hash=split_hash,
        row_id_col=row_id_col,
    )

    # Validate disjointness (fail-closed unless dataset has inherent duplicate rows)
    has_inherent_duplicates = bool(df.drop(columns=[row_id_col], errors="ignore").duplicated().any())
    if not has_inherent_duplicates and not result.validate_disjoint():
        raise PartitionOverlapViolation(
            "[generate_three_way_split] CRITICAL: row content overlaps across "
            "search, confirmation, or holdout partitions."
        )
    elif has_inherent_duplicates and not result.validate_disjoint(allow_duplicates=True):
        raise PartitionOverlapViolation(
            "[generate_three_way_split] CRITICAL: row index overlaps across "
            "search, confirmation, or holdout partitions."
        )

    logger.info(
        "[generate_three_way_split] Split complete: "
        "search=%d, confirmation=%d, holdout=%d (hash=%s)",
        len(search_ids), len(conf_ids), len(holdout_ids), split_hash[:12],
    )

    return result


def _membership_digest(row_ids: list[Any]) -> str:
    """Commit to an unordered, identity-bound membership list."""
    return hashlib.sha256(
        json.dumps(sorted(str(row_id) for row_id in row_ids), sort_keys=True).encode("utf-8")
    ).hexdigest()


def _policy_partition_sizes(
    total: int,
    *,
    search_ratio: float,
    confirmation_ratio: float,
) -> tuple[int, int, int]:
    """Use the legacy custody rounding rule for an explicit policy receipt."""
    holdout_ratio = 1.0 - search_ratio - confirmation_ratio
    if holdout_ratio <= 0 or holdout_ratio >= 1.0:
        raise InfeasibleSplitPolicy(
            f"invalid split ratios: search={search_ratio}, confirmation={confirmation_ratio}, "
            f"holdout={holdout_ratio:.2f}"
        )
    ratio_total = Decimal(str(search_ratio)) + Decimal(str(confirmation_ratio))
    terminal_n = int(
        (Decimal(total) * (Decimal("1") - ratio_total)).to_integral_value(rounding=ROUND_FLOOR)
    )
    development_n = total - terminal_n
    confirmation_n = int(round(Decimal(development_n) * Decimal(str(confirmation_ratio)) / ratio_total))
    search_n = development_n - confirmation_n
    if min(search_n, confirmation_n, terminal_n) <= 0:
        raise InfeasibleSplitPolicy(
            "split ratios produce an empty partition for "
            f"{total} units: search={search_n}, confirmation={confirmation_n}, terminal={terminal_n}"
        )
    return search_n, confirmation_n, terminal_n


def _validate_policy_request(
    df: pd.DataFrame,
    *,
    target_col: str,
    task_type: str | None,
    policy: SplitPolicy,
    row_id_col: str,
    group_key: Optional[str],
    time_key: Optional[str],
    time_direction: Optional[str],
) -> str:
    """Validate custody inputs without inspecting target values."""
    if target_col not in df.columns:
        raise InfeasibleSplitPolicy(f"target column is missing: {target_col!r}")
    canonical_task_type = normalize_task_type(task_type)
    if (
        policy is SplitPolicy.IID_STRATIFIED_CLASSIFICATION
        and canonical_task_type not in _CLASSIFICATION_TASK_TYPES
    ):
        raise InfeasibleSplitPolicy(
            "IID_STRATIFIED_CLASSIFICATION requires task_type='binary' or 'multiclass'"
        )
    if policy is SplitPolicy.IID_RANDOM_REGRESSION and canonical_task_type != "regression":
        raise InfeasibleSplitPolicy("IID_RANDOM_REGRESSION requires task_type='regression'")

    if row_id_col not in df.columns:
        raise InfeasibleSplitPolicy(f"row identity column is missing: {row_id_col!r}")
    row_ids = df[row_id_col]
    if row_ids.isna().any() or row_ids.duplicated().any():
        raise InfeasibleSplitPolicy("row identities must be non-null and unique")

    needs_group = policy in {SplitPolicy.GROUP_HOLDOUT, SplitPolicy.GROUPED_TEMPORAL_HOLDOUT}
    needs_time = policy in {SplitPolicy.TEMPORAL_HOLDOUT, SplitPolicy.GROUPED_TEMPORAL_HOLDOUT}
    if needs_group:
        if not group_key or group_key not in df.columns:
            raise InfeasibleSplitPolicy(f"required group column is missing: {group_key!r}")
        if df[group_key].isna().any():
            raise InfeasibleSplitPolicy("group membership contains null values")
    if needs_time:
        if not time_key or time_key not in df.columns:
            raise InfeasibleSplitPolicy(f"required time column is missing: {time_key!r}")
        if df[time_key].isna().any():
            raise InfeasibleSplitPolicy("time membership contains null values")
        if time_direction not in {"ascending", "descending"}:
            raise InfeasibleSplitPolicy("time_direction must be 'ascending' or 'descending'")

    return canonical_task_type


def _group_cohorts(
    df: pd.DataFrame,
    *,
    group_key: str,
    seed: int,
    search_ratio: float,
    confirmation_ratio: float,
) -> tuple[set[Any], set[Any], set[Any]]:
    """Assign whole groups to deterministic, disjoint custody cohorts."""
    groups = sorted(df[group_key].unique().tolist(), key=lambda value: (type(value).__qualname__, str(value)))
    if len(groups) < 3:
        raise InfeasibleSplitPolicy("at least three distinct groups are required for three-way group holdout")
    try:
        search_n, confirmation_n, terminal_n = _policy_partition_sizes(
            len(groups), search_ratio=search_ratio, confirmation_ratio=confirmation_ratio
        )
    except InfeasibleSplitPolicy:
        # A tiny but otherwise valid cohort set can still support one group per
        # partition.  This is not relaxation: each partition remains nonempty
        # and every group remains wholly assigned.
        remaining = len(groups) - 3
        weights = np.array([search_ratio, confirmation_ratio, 1.0 - search_ratio - confirmation_ratio])
        raw = weights * remaining
        allocation = np.floor(raw).astype(int)
        for index in np.argsort(-(raw - allocation), kind="stable")[: remaining - int(allocation.sum())]:
            allocation[index] += 1
        search_n, confirmation_n, terminal_n = (int(value) + 1 for value in allocation)

    ordered = [groups[index] for index in np.random.RandomState(seed).permutation(len(groups))]
    search_groups = set(ordered[:search_n])
    confirmation_groups = set(ordered[search_n:search_n + confirmation_n])
    terminal_groups = set(ordered[search_n + confirmation_n:search_n + confirmation_n + terminal_n])
    if not search_groups or not confirmation_groups or not terminal_groups:
        raise InfeasibleSplitPolicy("group cohort assignment produced an empty partition")
    return search_groups, confirmation_groups, terminal_groups


def _time_windows(
    df: pd.DataFrame,
    *,
    time_key: str,
    time_direction: str,
    search_ratio: float,
    confirmation_ratio: float,
) -> tuple[set[Any], set[Any], set[Any]]:
    """Partition whole, ordered time blocks so equal-time rows never cross a boundary."""
    try:
        values = sorted(df[time_key].unique().tolist(), reverse=time_direction == "descending")
    except TypeError as exc:
        raise InfeasibleSplitPolicy("time values are not mutually orderable") from exc
    search_n, confirmation_n, terminal_n = _policy_partition_sizes(
        len(values), search_ratio=search_ratio, confirmation_ratio=confirmation_ratio
    )
    search_window = set(values[:search_n])
    confirmation_window = set(values[search_n:search_n + confirmation_n])
    terminal_window = set(values[search_n + confirmation_n:search_n + confirmation_n + terminal_n])
    if not search_window or not confirmation_window or not terminal_window:
        raise InfeasibleSplitPolicy("time window assignment produced an empty partition")
    return search_window, confirmation_window, terminal_window


def _policy_digest(
    *,
    policy: SplitPolicy,
    task_type: str,
    target_col: str,
    row_id_col: str,
    group_key: Optional[str],
    time_key: Optional[str],
    time_direction: Optional[str],
    search_ratio: float,
    confirmation_ratio: float,
    seed: int,
) -> str:
    payload = {
        "policy": policy.value,
        "task_type": task_type,
        "target_col": target_col,
        "row_id_col": row_id_col,
        "group_key": group_key,
        "time_key": time_key,
        "time_direction": time_direction,
        "search_ratio": search_ratio,
        "confirmation_ratio": confirmation_ratio,
        "seed": seed,
    }
    return hashlib.sha256(json.dumps(payload, sort_keys=True, separators=(",", ":")).encode("utf-8")).hexdigest()


def _policy_result(
    df: pd.DataFrame,
    *,
    search_mask: pd.Series,
    confirmation_mask: pd.Series,
    holdout_mask: pd.Series,
    excluded_mask: pd.Series,
    row_id_col: str,
    policy: SplitPolicy,
    policy_digest: str,
    task_type: Optional[str] = None,
) -> ThreeWaySplitResult:
    """Materialize a fully accounted custody result and bind it to content."""
    masks = (search_mask, confirmation_mask, holdout_mask, excluded_mask)
    if any(mask.dtype != bool for mask in masks):
        raise InfeasibleSplitPolicy("internal split masks are invalid")
    assignments = sum(mask.astype(int) for mask in masks)
    if not bool((assignments == 1).all()):
        raise InfeasibleSplitPolicy("split assignment must account for every row exactly once")

    search_df = df.loc[search_mask].copy().reset_index(drop=True)
    confirmation_df = df.loc[confirmation_mask].copy().reset_index(drop=True)
    holdout_df = df.loc[holdout_mask].copy().reset_index(drop=True)
    excluded_df = df.loc[excluded_mask].copy().reset_index(drop=True)
    search_ids = search_df[row_id_col].tolist()
    confirmation_ids = confirmation_df[row_id_col].tolist()
    holdout_ids = holdout_df[row_id_col].tolist()
    excluded_ids = excluded_df[row_id_col].tolist()
    if not search_ids or not confirmation_ids or not holdout_ids:
        raise InfeasibleSplitPolicy("a committed three-way policy produced an empty partition")

    assignment_payload = {
        "policy": policy.value,
        "search": sorted(_row_content_digests(search_df, row_id_col=row_id_col)),
        "confirmation": sorted(_row_content_digests(confirmation_df, row_id_col=row_id_col)),
        "holdout": sorted(_row_content_digests(holdout_df, row_id_col=row_id_col)),
        "excluded": sorted(_row_content_digests(excluded_df, row_id_col=row_id_col)),
    }
    split_hash = hashlib.sha256(
        json.dumps(assignment_payload, sort_keys=True, separators=(",", ":")).encode("utf-8")
    ).hexdigest()
    return ThreeWaySplitResult(
        search_df=search_df,
        confirmation_df=confirmation_df,
        holdout_df=holdout_df,
        search_row_ids=search_ids,
        confirmation_row_ids=confirmation_ids,
        holdout_row_ids=holdout_ids,
        split_hash=split_hash,
        row_id_col=row_id_col,
        excluded_df=excluded_df,
        excluded_row_ids=excluded_ids,
        excluded_digest=_membership_digest(excluded_ids),
        policy=policy,
        split_policy_digest=policy_digest,
        task_type=task_type,
    )


def build_search_membership_artifact(
    result: ThreeWaySplitResult,
    *,
    artifact: str,
    study: str,
    dataset_sha256: str,
    exclusion_rule: str,
    target_col: str,
) -> Dict[str, Any]:
    """Build the public custody receipt without exposing sealed membership.

    The receipt carries content-bound search identities only.  Confirmation and
    terminal partitions remain count-and-commitment-only, while window
    exclusions remain identity-bound through their digest and reconciled count.
    """
    if result.policy is None or result.split_policy_digest is None:
        raise InfeasibleSplitPolicy("a custody artifact requires an explicit policy receipt")
    if result.excluded_df is None or result.excluded_digest is None:
        raise InfeasibleSplitPolicy("a custody artifact requires an explicit exclusion receipt")
    all_ids = (
        list(result.search_row_ids)
        + list(result.confirmation_row_ids)
        + list(result.holdout_row_ids)
        + list(result.excluded_row_ids)
    )
    if len(all_ids) != len(set(all_ids)):
        raise InfeasibleSplitPolicy("custody artifact rows are not mutually disjoint")
    if len(all_ids) != (
        len(result.search_df) + len(result.confirmation_df) + len(result.holdout_df) + len(result.excluded_df)
    ):
        raise InfeasibleSplitPolicy("custody artifact row accounting is inconsistent")
    if any(not isinstance(row_id, str) or not row_id for row_id in result.search_row_ids):
        raise InfeasibleSplitPolicy("public search membership identities must be non-empty strings")

    # ⛔ THE PRODUCER NOW CALLS THE CANONICAL BINDING FUNCTION. It previously used
    # `_row_content_digests`, a DIFFERENT canonicalisation from the one
    # `row_content_binding` documents as "the single canonical row->content
    # binding used by custody producers AND verifiers". That docstring was false:
    # producer and verifier computed different digests, which is exactly the
    # two-implementations defect the docstring warns against, inside the module
    # that warns about it.
    #
    # Using row_content_binding also preserves the property that a binding
    # carries NO label information -- it excludes the target, whereas
    # _row_content_digests includes it.
    binding_columns = binding_feature_columns(result.search_df.columns, target_col)
    search_bindings = {
        str(row[result.row_id_col]): row_content_binding(row, binding_columns)
        for _, row in result.search_df.iterrows()
    }
    if set(search_bindings) != set(result.search_row_ids):
        raise InfeasibleSplitPolicy("search bindings do not cover the search identities exactly")
    return {
        "schema_version": "1.0.0",
        "artifact": artifact,
        "authority": (
            "produced by the deterministic custody path (split_policy.generate_split); "
            "NOT by the connected run and NOT by any agent"
        ),
        "immutable": True,
        "study": study,
        "dataset_sha256": dataset_sha256,
        "split_hash": result.split_hash,
        "split_policy_digest": result.split_policy_digest,
        # ⛔ STATED IN THE CLEAR, BESIDE THE DIGEST THAT BINDS IT. The receipt
        # previously carried only the digest, so a reader could not see which
        # policy was committed without recomputing the hash -- and the two V-6
        # artifacts shipped with a policy declaration that no producer had
        # emitted. Emitting both makes the declaration auditable AND bound: the
        # digest covers policy and task_type, so a mismatch between these fields
        # and the digest is detectable.
        "split_policy": result.policy.value,
        "task_type": result.task_type,
        "row_id_col": result.row_id_col,
        "search": {
            "count": len(result.search_row_ids),
            "content_digest": _dataset_content_digest(result.search_df, row_id_col=result.row_id_col),
            "membership_digest": _membership_digest(result.search_row_ids),
            "row_ids": result.search_row_ids,
            "row_content_bindings": search_bindings,
        },
        "sealed": {
            "confirmation": {
                "count": len(result.confirmation_row_ids),
                "content_digest": _dataset_content_digest(result.confirmation_df, row_id_col=result.row_id_col),
            },
            "terminal": {
                "count": len(result.holdout_row_ids),
                "content_digest": _dataset_content_digest(result.holdout_df, row_id_col=result.row_id_col),
            },
        },
        "exclusions": {
            "rule": exclusion_rule,
            "excluded_count": len(result.excluded_row_ids),
            "excluded_digest": result.excluded_digest,
        },
        "prohibited_content": (
            "NO protected row ids, labels, class rates, features or results. Sealed partitions "
            "contribute counts and commitment digests ONLY. Excluded identities are digest-bound only."
        ),
    }


def generate_split(
    df: pd.DataFrame,
    *,
    target_col: str,
    task_type: str | None,
    policy: SplitPolicy | str,
    group_key: Optional[str] = None,
    time_key: Optional[str] = None,
    time_direction: Optional[str] = None,
    seed: int = 42,
    row_id_col: str = "_row_id",
    search_ratio: float = 0.64,
    confirmation_ratio: float = 0.16,
) -> ThreeWaySplitResult:
    """Generate a manifest-selected three-way custody split.

    This entry point deliberately never infers task type or policy.  Only
    IID classification reads target values, solely as the stratification label.
    """
    try:
        resolved_policy = policy if isinstance(policy, SplitPolicy) else SplitPolicy(policy)
    except ValueError as exc:
        raise InfeasibleSplitPolicy(f"unknown committed split policy: {policy!r}") from exc
    canonical_task_type = _validate_policy_request(
        df,
        target_col=target_col,
        task_type=task_type,
        policy=resolved_policy,
        row_id_col=row_id_col,
        group_key=group_key,
        time_key=time_key,
        time_direction=time_direction,
    )
    digest = _policy_digest(
        policy=resolved_policy,
        task_type=canonical_task_type,
        target_col=target_col,
        row_id_col=row_id_col,
        group_key=group_key,
        time_key=time_key,
        time_direction=time_direction,
        search_ratio=search_ratio,
        confirmation_ratio=confirmation_ratio,
        seed=seed,
    )

    if resolved_policy is SplitPolicy.IID_STRATIFIED_CLASSIFICATION:
        # Legacy implementation intentionally retained for byte-identical V-4
        # custody.  This is the only policy permitted to inspect target values.
        result = generate_three_way_split(
            df, target_col=target_col, row_id_col=row_id_col,
            search_ratio=search_ratio, confirmation_ratio=confirmation_ratio, seed=seed,
        )
        result.policy = resolved_policy
        result.split_policy_digest = digest
        result.task_type = canonical_task_type
        return result

    if resolved_policy is SplitPolicy.IID_RANDOM_REGRESSION:
        search_n, confirmation_n, terminal_n = _policy_partition_sizes(
            len(df), search_ratio=search_ratio, confirmation_ratio=confirmation_ratio
        )
        development, holdout = CustodyBoundary.train_test_split(
            df, test_size=terminal_n, random_state=seed, stratify=None
        )
        search, confirmation = CustodyBoundary.train_test_split(
            development, test_size=confirmation_n, random_state=seed, stratify=None
        )
        result = _policy_result(
            df,
            search_mask=df[row_id_col].isin(search[row_id_col]),
            confirmation_mask=df[row_id_col].isin(confirmation[row_id_col]),
            holdout_mask=df[row_id_col].isin(holdout[row_id_col]),
            excluded_mask=pd.Series(False, index=df.index),
            row_id_col=row_id_col,
            policy=resolved_policy,
            policy_digest=digest,
            task_type=canonical_task_type,
        )
        if len(result.search_row_ids) != search_n:
            raise InfeasibleSplitPolicy("IID regression assignment size mismatch")
        return result

    if resolved_policy is SplitPolicy.GROUP_HOLDOUT:
        search_groups, confirmation_groups, terminal_groups = _group_cohorts(
            df, group_key=group_key, seed=seed, search_ratio=search_ratio, confirmation_ratio=confirmation_ratio
        )
        return _policy_result(
            df,
            search_mask=df[group_key].isin(search_groups),
            confirmation_mask=df[group_key].isin(confirmation_groups),
            holdout_mask=df[group_key].isin(terminal_groups),
            excluded_mask=pd.Series(False, index=df.index),
            row_id_col=row_id_col,
            policy=resolved_policy,
            policy_digest=digest,
            task_type=canonical_task_type,
        )

    search_window, confirmation_window, terminal_window = _time_windows(
        df,
        time_key=time_key,
        time_direction=time_direction,
        search_ratio=search_ratio,
        confirmation_ratio=confirmation_ratio,
    )
    if resolved_policy is SplitPolicy.TEMPORAL_HOLDOUT:
        return _policy_result(
            df,
            search_mask=df[time_key].isin(search_window),
            confirmation_mask=df[time_key].isin(confirmation_window),
            holdout_mask=df[time_key].isin(terminal_window),
            excluded_mask=pd.Series(False, index=df.index),
            row_id_col=row_id_col,
            policy=resolved_policy,
            policy_digest=digest,
            task_type=canonical_task_type,
        )

    # GROUPED_TEMPORAL_HOLDOUT: groups and time windows are both hard
    # constraints.  Every off-window cohort row is made explicit as excluded;
    # this must never fall through to a relaxed group-only or time-only split.
    search_groups, confirmation_groups, terminal_groups = _group_cohorts(
        df, group_key=group_key, seed=seed, search_ratio=search_ratio, confirmation_ratio=confirmation_ratio
    )
    search_mask = df[group_key].isin(search_groups) & df[time_key].isin(search_window)
    confirmation_mask = df[group_key].isin(confirmation_groups) & df[time_key].isin(confirmation_window)
    holdout_mask = df[group_key].isin(terminal_groups) & df[time_key].isin(terminal_window)
    assigned_mask = search_mask | confirmation_mask | holdout_mask
    return _policy_result(
        df,
        search_mask=search_mask,
        confirmation_mask=confirmation_mask,
        holdout_mask=holdout_mask,
        excluded_mask=~assigned_mask,
        row_id_col=row_id_col,
        policy=resolved_policy,
        policy_digest=digest,
            task_type=canonical_task_type,
    )
