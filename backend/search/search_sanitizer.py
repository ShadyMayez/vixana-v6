from __future__ import annotations

import re
from dataclasses import asdict, dataclass, field
from typing import Any


BLOCKED_PATTERNS = {
    "email": re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}"),
    "phone": re.compile(r"(?<!\d)(?:\+?\d[\d\s().-]{7,}\d)(?!\d)"),
    "path": re.compile(r"(/home/|/mnt/|/Users/|C:\\|D:\\|/root/|/etc/|/var/|/usr/)"),
    "secret": re.compile(r"(?i)(api[_-]?key|token|secret|password|bearer\s+[a-z0-9._-]+|sk-[a-z0-9])"),
    "dataset_file": re.compile(r"(?i)(train\.csv|test\.csv|submission\.csv|\.parquet|\.xlsx|\.feather)"),
}

BLOCKED_TERMS = {
    "raw row",
    "raw rows",
    "target values",
    "raw target",
    "prediction values",
    "row level probabilities",
    "private leaderboard",
}


@dataclass(frozen=True)
class SanitizedSearchQuery:
    original_query: str
    sanitized_query: str
    allowed: bool
    blocked_reasons: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


class SearchSanitizer:
    def sanitize(self, query: str) -> SanitizedSearchQuery:
        original = str(query or "")
        sanitized = " ".join(original.strip().split())
        reasons: list[str] = []
        lowered = sanitized.lower()
        for name, pattern in BLOCKED_PATTERNS.items():
            if pattern.search(sanitized):
                reasons.append(name)
        for term in BLOCKED_TERMS:
            if term in lowered:
                reasons.append(term.replace(" ", "_"))
        if len(sanitized) < 8:
            reasons.append("query_too_short")
        if not reasons:
            sanitized = _abstract_dataset_terms(sanitized)
        return SanitizedSearchQuery(
            original_query=original,
            sanitized_query=sanitized[:300],
            allowed=not reasons,
            blocked_reasons=sorted(set(reasons)),
        )


def sanitize_search_query(query: str) -> SanitizedSearchQuery:
    return SearchSanitizer().sanitize(query)


def is_query_safe(query: str) -> bool:
    return sanitize_search_query(query).allowed


def _abstract_dataset_terms(query: str) -> str:
    cleaned = re.sub(r"\b\d{6,}\b", "[number]", query)
    cleaned = re.sub(r"(?i)\b(passengerid|customerid|userid|ssn|email|phone)\b", "identifier-like feature", cleaned)
    return cleaned

