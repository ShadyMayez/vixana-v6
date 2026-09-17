from __future__ import annotations

import os
from pathlib import Path
from typing import Any

from .apify_search_provider import ApifySearchProvider
from .search_cache import SearchCache
from .search_sanitizer import SearchSanitizer


class SearchEngine:
    """Hybrid V3 search facade. Search influences cards/seeds only, never scores."""

    def __init__(self, *, cache_dir: Path | None = None) -> None:
        self.provider_name = os.getenv("VIXANA_SEARCH_PROVIDER", "apify_google").strip().lower()
        self.sanitizer = SearchSanitizer()
        self.provider = ApifySearchProvider()
        self.cache = SearchCache(cache_dir) if cache_dir else None

    def search(self, query: str, *, limit: int = 5) -> dict[str, Any]:
        sanitized = self.sanitizer.sanitize(query)
        if not sanitized.allowed:
            return {
                "provider": self.provider_name,
                "query": sanitized.sanitized_query,
                "status": "blocked_by_sanitizer",
                "search_summary_cards": [],
                "warnings": sanitized.blocked_reasons,
                "score_mutation_allowed": False,
                "promotion_allowed": False,
            }
        if self.cache:
            cached = self.cache.get(sanitized.sanitized_query)
            if cached is not None:
                return {**cached, "cache_hit": True}
        if self.provider_name != "apify_google":
            result = {
                "provider": self.provider_name,
                "query": sanitized.sanitized_query,
                "status": "unsupported_provider",
                "search_summary_cards": [],
                "warnings": ["Only apify_google is supported by Hybrid V3 search facade."],
                "score_mutation_allowed": False,
                "promotion_allowed": False,
            }
        else:
            result = self.provider.search(sanitized.sanitized_query, limit=limit).to_dict()
            result["score_mutation_allowed"] = False
            result["promotion_allowed"] = False
        if self.cache:
            self.cache.set(sanitized.sanitized_query, result)
        return result

