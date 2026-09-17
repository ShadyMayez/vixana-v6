from __future__ import annotations

import os
from dataclasses import asdict, dataclass, field
from typing import Any

import requests

from .search_sanitizer import SearchSanitizer


@dataclass(frozen=True)
class ApifySearchResult:
    provider: str
    query: str
    enabled: bool
    token_present: bool
    status: str
    search_summary_cards: list[dict[str, Any]] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


class ApifySearchProvider:
    provider_name = "apify_google"

    def __init__(self, *, actor_id: str | None = None, timeout_seconds: int = 30) -> None:
        self.actor_id = actor_id or os.getenv("APIFY_GOOGLE_SEARCH_ACTOR", "apify~google-search-scraper")
        self.timeout_seconds = timeout_seconds
        self.sanitizer = SearchSanitizer()

    def search(self, query: str, *, limit: int = 5) -> ApifySearchResult:
        enabled = _env_bool("VIXANA_SEARCH_ENABLED", False) or _env_bool("VIXANA_BRAIN_V2_SEARCH_ENABLED", False) or _env_bool("VIXANA_STAGE3_SEARCH_ENABLED", False)
        token = os.getenv("APIFY_API_TOKEN") or os.getenv("APIFY_TOKEN")
        sanitized = self.sanitizer.sanitize(query)
        if not sanitized.allowed:
            return ApifySearchResult(
                provider=self.provider_name,
                query=sanitized.sanitized_query,
                enabled=enabled,
                token_present=bool(token),
                status="blocked_by_sanitizer",
                warnings=[f"blocked:{reason}" for reason in sanitized.blocked_reasons],
            )
        if not enabled:
            return ApifySearchResult(
                provider=self.provider_name,
                query=sanitized.sanitized_query,
                enabled=False,
                token_present=bool(token),
                status="disabled",
                warnings=["Search disabled by environment."],
            )
        if not token:
            return ApifySearchResult(
                provider=self.provider_name,
                query=sanitized.sanitized_query,
                enabled=True,
                token_present=False,
                status="missing_token",
                warnings=["APIFY_API_TOKEN/APIFY_TOKEN missing; search skipped."],
            )
        url = f"https://api.apify.com/v2/acts/{self.actor_id}/run-sync-get-dataset-items"
        payload = {"queries": sanitized.sanitized_query, "maxPagesPerQuery": 1, "resultsPerPage": max(1, min(limit, 10))}
        try:
            response = requests.post(url, params={"token": token}, json=payload, timeout=self.timeout_seconds)
            response.raise_for_status()
            cards = _summary_cards(response.json(), limit)
            return ApifySearchResult(
                provider=self.provider_name,
                query=sanitized.sanitized_query,
                enabled=True,
                token_present=True,
                status="ok" if cards else "empty",
                search_summary_cards=cards,
            )
        except Exception as exc:
            return ApifySearchResult(
                provider=self.provider_name,
                query=sanitized.sanitized_query,
                enabled=True,
                token_present=True,
                status="provider_error",
                warnings=[str(exc)[:300]],
            )


def _summary_cards(items: Any, limit: int) -> list[dict[str, Any]]:
    cards: list[dict[str, Any]] = []
    if not isinstance(items, list):
        return cards
    for item in items[:limit]:
        if not isinstance(item, dict):
            continue
        title = str(item.get("title") or item.get("organicTitle") or item.get("name") or "")[:200]
        url = str(item.get("url") or item.get("link") or "")[:500]
        description = str(item.get("description") or item.get("snippet") or item.get("text") or "")[:500]
        cards.append({"title": title, "url": url, "summary": description, "source": "apify_google"})
    return cards


def _env_bool(name: str, default: bool) -> bool:
    value = os.getenv(name)
    if value is None:
        return default
    return value.strip().lower() in {"1", "true", "yes", "on"}

