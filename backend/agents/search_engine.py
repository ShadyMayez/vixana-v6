from __future__ import annotations

import html
import json
import os
import re
import xml.etree.ElementTree as ET
from datetime import datetime
from typing import Any
from urllib.parse import quote_plus

import requests
from pydantic import BaseModel, Field

from .knowledge_registry import KnowledgeRegistry, pydantic_dump, pydantic_validate

ML_RELEVANCE_TOKENS = {
    "tabular",
    "classification",
    "regression",
    "forecasting",
    "categorical",
    "imbalance",
    "machine learning",
    "encoding",
    "feature engineering",
    "feature interaction",
    "interaction detection",
    "mutual information",
    "association rules",
    "association rule mining",
    "dependency discovery",
    "relationship mining",
    "data mining",
    "shap interaction",
    "symbolic regression",
    "featuretools",
    "mrmr",
    "relieff",
    "clustering",
    "graph mining",
    "lightgbm",
    "xgboost",
    "catboost",
}
IRRELEVANT_DOMAIN_TOKENS = {
    "galaxy",
    "astronomy",
    "diamond",
    "cavity",
    "cosmology",
    "quiver",
    "superconduct",
    "particle physics",
}


class SearchQuery(BaseModel):
    query: str
    source_hint: str
    why: str


class PrivacyCheck(BaseModel):
    contains_raw_data: bool = False
    contains_sensitive_values: bool = False
    safe_to_search: bool = True


class SearchQueryPlan(BaseModel):
    safe_task_description: str
    phase1_queries: list[SearchQuery] = Field(default_factory=list)
    phase2_queries: list[SearchQuery] = Field(default_factory=list)
    privacy_check: PrivacyCheck = Field(default_factory=PrivacyCheck)
    limit_per_source: int = 0
    estimated_raw_result_budget: int = 0
    max_external_leads: int = 0
    sources: list[str] = Field(default_factory=list)
    primary_provider: str = "apify_google"
    fallback_provider: str = "builtin"
    fallback_used: bool = False
    provider_status: dict[str, Any] = Field(default_factory=dict)


class ExternalLead(BaseModel):
    title: str
    source: str
    url: str
    method: str
    why_relevant: str
    local_feasibility: str
    expected_value: str
    implementation_hint: str
    risk: str
    score: float


class SearchHypothesis(BaseModel):
    name: str
    processing: list[str] = Field(default_factory=list)
    model: str
    validation: str
    reason: str
    confidence: float


class SearchSynthesis(BaseModel):
    best_external_leads: list[ExternalLead] = Field(default_factory=list)
    recommended_action: str = "use_builtin"
    new_hypotheses: list[SearchHypothesis] = Field(default_factory=list)
    summary: str = ""


class SearchEngine:
    """Privacy-safe external research layer built on abstract task descriptions only."""

    _LIVE_SOURCES = ("huggingface", "github", "arxiv", "general")
    _APIFY_SOURCE = "apify_google"

    def __init__(
        self,
        knowledge_registry: KnowledgeRegistry,
        timeout: int = 12,
        default_limit_per_source: int = 4,
        hard_case_limit_per_source: int = 6,
        max_external_leads: int = 8,
    ) -> None:
        self.knowledge_registry = knowledge_registry
        self.timeout = timeout
        self.default_limit_per_source = max(1, int(default_limit_per_source))
        self.hard_case_limit_per_source = max(self.default_limit_per_source, int(hard_case_limit_per_source))
        self.max_external_leads = max(1, int(max_external_leads))
        self.search_sources = self.knowledge_registry.search_sources()

    def plan_and_search(
        self,
        sherlock_deduction: dict[str, Any],
        clues: dict[str, Any],
        limit_per_source: int | None = None,
    ) -> tuple[dict[str, Any], dict[str, Any]]:
        effective_limit = max(1, int(limit_per_source or self._query_budget(sherlock_deduction, clues)))
        plan = pydantic_validate(SearchQueryPlan, self._build_plan(sherlock_deduction, clues, effective_limit))
        provider_status = self._provider_status()
        if not plan.privacy_check.safe_to_search:
            synthesis = SearchSynthesis(
                best_external_leads=[],
                recommended_action="use_builtin",
                new_hypotheses=[],
                summary="External search was blocked by the privacy guardrail.",
            )
            provider_status["status"] = "privacy_blocked"
            plan_payload = pydantic_dump(plan)
            plan_payload.update(
                {
                    "primary_provider": provider_status["primary_provider"],
                    "fallback_provider": provider_status["fallback_provider"],
                    "fallback_used": False,
                    "provider_status": provider_status,
                }
            )
            return plan_payload, pydantic_dump(synthesis)

        raw_results: list[dict[str, Any]] = []
        all_queries = list(plan.phase1_queries) + list(plan.phase2_queries)
        primary_provider = self._primary_provider_name()
        if primary_provider == self._APIFY_SOURCE:
            raw_results, provider_status = self._search_apify_primary(all_queries, effective_limit, provider_status)
            if not raw_results:
                provider_status["fallback_used"] = True
                raw_results = self._search_builtin(all_queries, effective_limit)
        else:
            raw_results = self._search_builtin(all_queries, effective_limit)
            provider_status["status"] = "builtin"

        if not raw_results and primary_provider == self._APIFY_SOURCE:
            provider_status["fallback_used"] = True
            if provider_status.get("status") not in {"apify_unavailable", "apify_error", "apify_empty"}:
                provider_status["status"] = "fallback_builtin"
        provider_status["raw_result_count"] = len(raw_results)

        synthesis = pydantic_validate(SearchSynthesis, self._synthesize(sherlock_deduction, plan, raw_results))
        plan_payload = pydantic_dump(plan)
        plan_payload.update(
            {
                "primary_provider": provider_status["primary_provider"],
                "fallback_provider": provider_status["fallback_provider"],
                "fallback_used": bool(provider_status.get("fallback_used")),
                "provider_status": provider_status,
            }
        )
        return plan_payload, pydantic_dump(synthesis)

    def _build_plan(self, sherlock_deduction: dict[str, Any], clues: dict[str, Any], limit_per_source: int) -> dict[str, Any]:
        safe_task_description = self._safe_task_description(sherlock_deduction, clues)
        privacy_check = self._privacy_check(safe_task_description)
        domain = self._detect_domain(clues)
        relationship_focus = self._relationship_mining_requested(sherlock_deduction, clues)
        challenge_terms: list[str] = []
        if clues.get("high_cardinality_cols"):
            challenge_terms.append("high cardinality categorical")
        if clues.get("text_like_cols"):
            challenge_terms.append("text columns")
        if clues.get("time_series_profile", {}).get("is_time_series"):
            challenge_terms.append("time series")
        if float(clues.get("imbalance_ratio", 1.0)) > 5:
            challenge_terms.append("class imbalance")
        if relationship_focus:
            challenge_terms.append("data mining feature interactions deeper relationships")
        challenge = " ".join(challenge_terms) or "tabular"

        phase1 = [
            {
                "query": f"{challenge} {safe_task_description} best models",
                "source_hint": "general",
                "why": "Check whether the task has a known standard solution family.",
            },
            {
                "query": f"{challenge} {safe_task_description} github machine learning",
                "source_hint": "github",
                "why": "Find reproducible public implementations aligned with the task.",
            },
        ]
        phase2 = [
            {
                "query": f"{challenge} {safe_task_description} huggingface",
                "source_hint": "huggingface",
                "why": "Discover local-feasible pretrained models or model cards.",
            },
            {
                "query": f"{challenge} {safe_task_description} arxiv",
                "source_hint": "arxiv",
                "why": "Find recent research or methods for difficult versions of the task.",
            },
        ]
        if sherlock_deduction.get("novelty_score", 0) >= 50:
            phase2.append(
                {
                    "query": f"{challenge} {safe_task_description} papers with code benchmark",
                    "source_hint": "general",
                    "why": "Probe for benchmarked public baselines when novelty is high.",
                }
            )

        if relationship_focus:
            phase1.extend(
                [
                    {
                        "query": f"tabular data mining feature interaction discovery mutual information association rules {safe_task_description}",
                        "source_hint": "general",
                        "why": "Find techniques that uncover deeper feature relationships beyond one-column effects.",
                    },
                    {
                        "query": f"feature interaction discovery tabular data github mutual information SHAP interactions association rules",
                        "source_hint": "github",
                        "why": "Find reproducible implementations for interaction mining and relationship discovery.",
                    },
                ]
            )
            phase2.extend(
                [
                    {
                        "query": f"nonlinear dependency discovery tabular data feature interactions arxiv",
                        "source_hint": "arxiv",
                        "why": "Find research methods for nonlinear dependencies and interaction learning.",
                    },
                    {
                        "query": f"mRMR ReliefF mutual information feature selection tabular classification",
                        "source_hint": "general",
                        "why": "Find locally implementable feature selection methods for relationship discovery.",
                    },
                    {
                        "query": f"symbolic regression automated feature engineering tabular relationships featuretools",
                        "source_hint": "general",
                        "why": "Find feature synthesis techniques that generate relationship features.",
                    },
                ]
            )

        if domain == "sports_combine":
            phase1.extend(
                [
                    {
                        "query": "NFL combine draft prediction machine learning features",
                        "source_hint": "general",
                        "why": "Find domain-specific feature engineering for sports draft prediction.",
                    },
                    {
                        "query": "NFL draft prediction combine metrics classification",
                        "source_hint": "github",
                        "why": "Search for practical draft prediction pipelines and repositories.",
                    },
                ]
            )
            phase2.extend(
                [
                    {
                        "query": "sports draft prediction feature engineering combine",
                        "source_hint": "general",
                        "why": "Look for position-normalized and athletic-composite feature ideas.",
                    },
                    {
                        "query": "football player draft prediction height weight speed score",
                        "source_hint": "arxiv",
                        "why": "Find sports analytics methods that use combine-like measurements.",
                    },
                    {
                        "query": "high cardinality school position categorical encoding classification",
                        "source_hint": "github",
                        "why": "Find actionable encoding methods for school and position features.",
                    },
                ]
            )

        payload = {
            "safe_task_description": safe_task_description,
            "phase1_queries": phase1,
            "phase2_queries": phase2,
            "privacy_check": privacy_check,
            "limit_per_source": limit_per_source,
            "estimated_raw_result_budget": (len(phase1) + len(phase2)) * limit_per_source,
            "max_external_leads": self.max_external_leads,
            "sources": [self._APIFY_SOURCE, *self._LIVE_SOURCES],
            "primary_provider": self._primary_provider_name(),
            "fallback_provider": "builtin",
        }
        return payload

    def _query_budget(self, sherlock_deduction: dict[str, Any], clues: dict[str, Any]) -> int:
        is_hard_case = bool(
            sherlock_deduction.get("novelty_score", 0) >= 50
            or self._relationship_mining_requested(sherlock_deduction, clues)
            or clues.get("text_like_cols")
            or clues.get("high_cardinality_cols")
            or clues.get("time_series_profile", {}).get("is_time_series")
            or float(clues.get("imbalance_ratio", 1.0)) > 20
        )
        return self.hard_case_limit_per_source if is_hard_case else self.default_limit_per_source

    def _relationship_mining_requested(self, sherlock_deduction: dict[str, Any], clues: dict[str, Any]) -> bool:
        if bool(clues.get("relationship_mining") or clues.get("discover_relationships") or clues.get("deeper_relationship_search")):
            return True
        focus_text = " ".join(
            str(value)
            for value in [
                sherlock_deduction.get("research_focus", ""),
                sherlock_deduction.get("failure_pattern", ""),
                clues.get("research_focus", ""),
                clues.get("question", ""),
            ]
        ).lower()
        tokens = [
            "data mining",
            "deeper relationship",
            "deep relationship",
            "feature interaction",
            "interaction discovery",
            "relationship mining",
            "dependency discovery",
            "association rule",
            "mutual information",
            "shap interaction",
            "symbolic regression",
            "feature synthesis",
        ]
        return any(token in focus_text for token in tokens)

    def _detect_domain(self, clues: dict[str, Any]) -> str:
        columns = {str(item).lower() for item in clues.get("numeric_cols", []) + clues.get("categorical_cols", []) + [clues.get("target_col", "")]}
        sports_tokens = {"drafted", "position", "position_type", "player_type", "school", "sprint_40yd", "vertical_jump", "broad_jump", "bench_press_reps", "agility_3cone", "shuttle"}
        if sports_tokens.intersection(columns):
            return "sports_combine"
        return "generic"

    def _privacy_check(self, safe_task_description: str) -> dict[str, Any]:
        lowered = safe_task_description.lower()
        contains_email = bool(re.search(r"[a-z0-9._%+-]+@[a-z0-9.-]+\.[a-z]{2,}", lowered))
        contains_long_number = bool(re.search(r"\b\d{5,}\b", lowered))
        contains_sensitive = contains_email or contains_long_number
        return {
            "contains_raw_data": False,
            "contains_sensitive_values": contains_sensitive,
            "safe_to_search": not contains_sensitive,
        }

    def _safe_task_description(self, sherlock_deduction: dict[str, Any], clues: dict[str, Any]) -> str:
        task = sherlock_deduction.get("task_type", clues.get("task_type_guess", "unknown")).replace("_", " ")
        feature_types = clues.get("feature_type_summary", {})
        descriptors = ["tabular"]
        if feature_types.get("text_like"):
            descriptors.append("mixed text")
        if clues.get("time_series_profile", {}).get("is_time_series"):
            descriptors.append("time series")
        if clues.get("high_cardinality_cols"):
            descriptors.append("high cardinality")
        if self._relationship_mining_requested(sherlock_deduction, clues):
            descriptors.append("relationship mining feature interaction discovery")
        return f"{' '.join(descriptors)} {task}".strip()

    def _search_query(self, query: str, source_hint: str, limit: int) -> list[dict[str, Any]]:
        if source_hint == "huggingface":
            return self._search_huggingface(query, limit)
        if source_hint == "github":
            return self._search_github(query, limit)
        if source_hint == "arxiv":
            return self._search_arxiv(query, limit)
        return self._search_general_web(query, limit)

    def _search_builtin(self, queries: list[SearchQuery], limit: int) -> list[dict[str, Any]]:
        raw_results: list[dict[str, Any]] = []
        for query in queries:
            raw_results.extend(self._search_query(query.query, query.source_hint, limit))
        return raw_results

    def _primary_provider_name(self) -> str:
        provider = os.getenv("VIXANA_SEARCH_PROVIDER", self._APIFY_SOURCE).strip().lower()
        if provider in {"apify", "apify_google", "apify-google", "google"}:
            return self._APIFY_SOURCE
        return "builtin"

    def _provider_status(self) -> dict[str, Any]:
        return {
            "primary_provider": self._primary_provider_name(),
            "fallback_provider": "builtin",
            "fallback_used": False,
            "status": "pending",
            "errors": [],
        }

    def _search_apify_primary(
        self,
        queries: list[SearchQuery],
        limit: int,
        provider_status: dict[str, Any],
    ) -> tuple[list[dict[str, Any]], dict[str, Any]]:
        token = os.getenv("APIFY_API_TOKEN") or os.getenv("APIFY_TOKEN")
        if not token:
            provider_status.update({"status": "apify_unavailable", "reason": "missing_api_token"})
            return [], provider_status
        if os.getenv("VIXANA_APIFY_SEARCH_ENABLED", "true").strip().lower() in {"0", "false", "no"}:
            provider_status.update({"status": "apify_unavailable", "reason": "disabled_by_env"})
            return [], provider_status

        max_queries = self._safe_int_env("VIXANA_APIFY_MAX_QUERIES", 8, minimum=1, maximum=max(len(queries), 1))
        results_per_page = self._safe_int_env("VIXANA_APIFY_RESULTS_PER_QUERY", limit, minimum=1, maximum=10)
        selected_queries = queries[:max_queries]
        actor = os.getenv("APIFY_GOOGLE_SEARCH_ACTOR", "apify~google-search-scraper").strip() or "apify~google-search-scraper"
        endpoint = f"https://api.apify.com/v2/acts/{actor}/run-sync-get-dataset-items"
        payload = {
            "queries": "\n".join(query.query for query in selected_queries),
            "resultsPerPage": results_per_page,
            "maxPagesPerQuery": 1,
            "languageCode": "en",
            "countryCode": os.getenv("VIXANA_APIFY_COUNTRY_CODE", "us"),
            "mobileResults": False,
        }
        try:
            response = requests.post(
                endpoint,
                params={"timeout": min(max(int(self.timeout * 10), 30), 180), "memory": 1024},
                headers={"Authorization": f"Bearer {token}", "Content-Type": "application/json"},
                json=payload,
                timeout=max(self.timeout, 30),
            )
            response.raise_for_status()
            items = response.json()
        except Exception as exc:
            provider_status.update({"status": "apify_error", "error": str(exc)[:240]})
            provider_status["errors"].append("apify_request_failed")
            return [], provider_status

        raw_results = self._normalize_apify_items(items if isinstance(items, list) else [], selected_queries, limit)
        provider_status.update(
            {
                "status": "apify_ok" if raw_results else "apify_empty",
                "actor": actor,
                "query_count": len(selected_queries),
                "item_count": len(items) if isinstance(items, list) else 0,
                "apify_result_count": len(raw_results),
            }
        )
        return raw_results, provider_status

    def _normalize_apify_items(
        self,
        items: list[dict[str, Any]],
        queries: list[SearchQuery],
        limit: int,
    ) -> list[dict[str, Any]]:
        results: list[dict[str, Any]] = []
        query_texts = [query.query for query in queries] or [""]
        for item_index, item in enumerate(items):
            nested_results = (
                item.get("organicResults")
                or item.get("nonPromotedSearchResults")
                or item.get("results")
                or []
            )
            if not isinstance(nested_results, list):
                continue
            query_text = str(item.get("searchQueryTerm") or item.get("query") or query_texts[min(item_index, len(query_texts) - 1)])
            for nested in nested_results[:limit]:
                if not isinstance(nested, dict):
                    continue
                title = str(nested.get("title") or nested.get("name") or "Google search result").strip()
                url = str(nested.get("url") or nested.get("link") or "").strip()
                summary = str(nested.get("description") or nested.get("snippet") or nested.get("text") or title).strip()
                if not url:
                    continue
                results.append(
                    {
                        "title": title,
                        "source": self._APIFY_SOURCE,
                        "url": url,
                        "summary": summary,
                        "downloads": 0.0,
                        "updated": nested.get("date") or item.get("date") or "",
                        "query": query_text,
                    }
                )
        return results

    def _safe_int_env(self, name: str, default: int, minimum: int, maximum: int) -> int:
        try:
            value = int(os.getenv(name, str(default)))
        except Exception:
            value = default
        return max(minimum, min(value, maximum))

    def _search_huggingface(self, query: str, limit: int) -> list[dict[str, Any]]:
        try:
            response = requests.get(
                f"https://huggingface.co/api/models?search={quote_plus(query)}&limit={limit}",
                timeout=self.timeout,
            )
            response.raise_for_status()
            payload = response.json()
        except Exception:
            return []
        results: list[dict[str, Any]] = []
        for item in payload[:limit]:
            results.append(
                {
                    "title": item.get("id", "Unknown Hugging Face model"),
                    "source": "huggingface",
                    "url": f"https://huggingface.co/{item.get('id', '')}",
                    "summary": item.get("pipeline_tag", "pretrained model"),
                    "downloads": float(item.get("downloads", 0) or 0),
                    "updated": item.get("lastModified", ""),
                }
            )
        return results

    def _search_github(self, query: str, limit: int) -> list[dict[str, Any]]:
        try:
            response = requests.get(
                f"https://api.github.com/search/repositories?q={quote_plus(query)}+machine+learning&sort=stars&per_page={limit}",
                headers={"Accept": "application/vnd.github+json"},
                timeout=self.timeout,
            )
            response.raise_for_status()
            payload = response.json()
        except Exception:
            return []
        results: list[dict[str, Any]] = []
        for item in payload.get("items", [])[:limit]:
            results.append(
                {
                    "title": item.get("full_name", "Unknown GitHub repository"),
                    "source": "github",
                    "url": item.get("html_url", ""),
                    "summary": item.get("description", "") or "repository",
                    "downloads": float(item.get("stargazers_count", 0) or 0),
                    "updated": item.get("updated_at", ""),
                }
            )
        return results

    def _search_arxiv(self, query: str, limit: int) -> list[dict[str, Any]]:
        try:
            response = requests.get(
                f"https://export.arxiv.org/api/query?search_query=all:{quote_plus(query)}&max_results={limit}",
                timeout=self.timeout,
            )
            response.raise_for_status()
        except Exception:
            return []
        try:
            root = ET.fromstring(response.text)
        except ET.ParseError:
            return []
        ns = {"atom": "http://www.w3.org/2005/Atom"}
        results: list[dict[str, Any]] = []
        for entry in root.findall("atom:entry", ns)[:limit]:
            title = (entry.findtext("atom:title", default="", namespaces=ns) or "").strip()
            summary = (entry.findtext("atom:summary", default="", namespaces=ns) or "").strip()
            url = entry.findtext("atom:id", default="", namespaces=ns)
            updated = entry.findtext("atom:updated", default="", namespaces=ns)
            results.append(
                {
                    "title": title or "Untitled arXiv entry",
                    "source": "arxiv",
                    "url": url,
                    "summary": summary,
                    "downloads": 0.0,
                    "updated": updated,
                }
            )
        return results

    def _search_general_web(self, query: str, limit: int) -> list[dict[str, Any]]:
        try:
            response = requests.get(
                f"https://html.duckduckgo.com/html/?q={quote_plus(query)}",
                headers={"User-Agent": "Mozilla/5.0"},
                timeout=self.timeout,
            )
            response.raise_for_status()
        except Exception:
            return []
        anchors = re.findall(
            r'<a[^>]+class="result__a"[^>]+href="([^"]+)"[^>]*>(.*?)</a>',
            response.text,
            flags=re.IGNORECASE | re.DOTALL,
        )
        results: list[dict[str, Any]] = []
        for href, label in anchors[:limit]:
            title = re.sub(r"<.*?>", "", html.unescape(label)).strip()
            results.append(
                {
                    "title": title or "Web result",
                    "source": "web",
                    "url": html.unescape(href),
                    "summary": title,
                    "downloads": 0.0,
                    "updated": "",
                }
            )
        return results

    def _synthesize(
        self,
        sherlock_deduction: dict[str, Any],
        plan: SearchQueryPlan,
        raw_results: list[dict[str, Any]],
    ) -> dict[str, Any]:
        scored = []
        for result in raw_results:
            score = self._score_result(result, sherlock_deduction, plan.safe_task_description)
            scored.append((score, result))
        scored.sort(key=lambda item: item[0], reverse=True)

        leads: list[dict[str, Any]] = []
        hypotheses: list[dict[str, Any]] = []
        seen_titles: set[str] = set()
        for score, result in scored:
            if score < 0.46:
                continue
            title_key = result["title"].lower()
            if title_key in seen_titles:
                continue
            seen_titles.add(title_key)
            method = self._infer_method(result)
            lead = {
                "title": result["title"],
                "source": result["source"],
                "url": result["url"],
                "method": method,
                "why_relevant": self._why_relevant(result, sherlock_deduction),
                "local_feasibility": "high" if result["source"] in {"github", "huggingface", self._APIFY_SOURCE} else "medium",
                "expected_value": "high" if score >= 0.72 else "medium",
                "implementation_hint": self._implementation_hint(method),
                "risk": "Validate the method locally before trusting it.",
                "score": round(score, 4),
            }
            leads.append(lead)
            if len(hypotheses) < 4:
                mapped = self._map_result_to_hypothesis(method, sherlock_deduction)
                if mapped:
                    hypotheses.append(mapped)
            if len(leads) >= self.max_external_leads:
                break

        recommended_action = "use_builtin"
        if leads and any(lead["expected_value"] == "high" for lead in leads):
            recommended_action = "adapt_notebook" if any(lead["source"] == "github" for lead in leads) else "try_external_model"
        summary = "No useful public research leads were found; continue with builtin hypotheses."
        if leads:
            summary = (
                f"Search surfaced {len(leads)} relevant external leads, with the strongest signals around "
                f"{', '.join(lead['method'] for lead in leads[:3])}."
            )
        elif self._detect_domain({"numeric_cols": [], "categorical_cols": [], "target_col": sherlock_deduction.get("target_behavior", {}).get("target_type", "")}) == "sports_combine":
            summary = "No useful external leads found for the current sports/combine task; Vixana should expand internal feature hypotheses instead."

        payload = {
            "best_external_leads": leads,
            "recommended_action": recommended_action,
            "new_hypotheses": hypotheses,
            "summary": summary,
        }
        return payload

    def _score_result(self, result: dict[str, Any], deduction: dict[str, Any], safe_task_description: str) -> float:
        text = f"{result.get('title', '')} {result.get('summary', '')}".lower()
        keywords = {token for token in re.split(r"[^a-z0-9_]+", safe_task_description.lower()) if token}
        overlap = len([word for word in keywords if word in text]) / max(len(keywords), 1)
        ml_overlap = len([token for token in ML_RELEVANCE_TOKENS if token in text]) / max(len(ML_RELEVANCE_TOKENS), 1)
        source_quality = {"apify_google": 0.86, "huggingface": 0.82, "github": 0.78, "arxiv": 0.74, "web": 0.58}.get(result["source"], 0.5)
        code_bonus = 0.12 if result["source"] in {"github", "huggingface", self._APIFY_SOURCE} else 0.04
        local_feasibility = 0.1 if any(token in text for token in ["lightgbm", "xgboost", "catboost", "tabular"]) else 0.02
        recency = self._recency_score(result.get("updated", ""))
        reproducibility = 0.08 if result["source"] == "github" else 0.05
        task_match = 0.1 if deduction.get("task_type", "").split("_")[0] in text else 0.03
        irrelevant_penalty = 0.0
        if any(token in text for token in IRRELEVANT_DOMAIN_TOKENS) and ml_overlap < 0.1:
            irrelevant_penalty = 0.45
        if overlap < 0.1 and ml_overlap < 0.08:
            irrelevant_penalty += 0.25
        score = source_quality * 0.35 + overlap * 0.2 + ml_overlap * 0.15 + code_bonus + local_feasibility + recency * 0.1 + reproducibility + task_match - irrelevant_penalty
        return max(0.0, min(0.99, score))

    def _recency_score(self, updated: str) -> float:
        if not updated:
            return 0.0
        for fmt in ("%Y-%m-%dT%H:%M:%SZ", "%Y-%m-%dT%H:%M:%S.%fZ", "%Y-%m-%d"):
            try:
                dt = datetime.strptime(updated, fmt)
                age_days = max((datetime.utcnow() - dt).days, 0)
                return max(0.0, 1.0 - min(age_days / 3650.0, 1.0))
            except Exception:
                continue
        return 0.0

    def _infer_method(self, result: dict[str, Any]) -> str:
        text = f"{result.get('title', '')} {result.get('summary', '')}".lower()
        relationship_methods = [
            ("association", "association_rules"),
            ("apriori", "association_rules"),
            ("fp-growth", "association_rules"),
            ("fpgrowth", "association_rules"),
            ("mutual information", "mutual_information"),
            ("mrmr", "mrmr"),
            ("relieff", "relieff"),
            ("relief", "relieff"),
            ("shap interaction", "shap_interactions"),
            ("feature interaction", "feature_interactions"),
            ("interaction detection", "feature_interactions"),
            ("dependency discovery", "dependency_discovery"),
            ("symbolic regression", "symbolic_regression"),
            ("featuretools", "featuretools"),
            ("deep feature synthesis", "featuretools"),
            ("graph mining", "graph_mining"),
            ("clustering", "clustering"),
        ]
        for token, method in relationship_methods:
            if token in text:
                return method
        for token in ["catboost", "lightgbm", "xgboost", "transformer", "prophet", "sarima", "tabnet", "lag"]:
            if token in text:
                return token
        return result["source"]

    def _why_relevant(self, result: dict[str, Any], deduction: dict[str, Any]) -> str:
        task = deduction.get("task_type", "unknown").replace("_", " ")
        return f"This result overlaps the current {task} task description and may improve the current hypothesis set."

    def _implementation_hint(self, method: str) -> str:
        hints = {
            "catboost": "Map the lead into a CatBoost hypothesis with categorical-aware preprocessing.",
            "lightgbm": "Compare the lead against the local LightGBM family with adjusted preprocessing.",
            "xgboost": "Add a boosting-family variant with tuned depth and class weighting.",
            "transformer": "Treat this as research guidance unless a local runtime is already installed.",
            "lag": "Translate this into lag and rolling feature engineering before model search.",
            "association_rules": "Mine frequent co-occurrence or categorical association features, then validate them as new tabular features.",
            "mutual_information": "Rank nonlinear feature-target and feature-feature dependencies; use top interactions for bounded feature search.",
            "mrmr": "Use relevance-redundancy feature selection before stronger HPO.",
            "relieff": "Try neighbor-based feature relevance to expose conditional feature effects.",
            "shap_interactions": "Audit the current best model for pairwise interactions before generating features.",
            "feature_interactions": "Generate a small bounded set of pairwise numeric/categorical interaction features and ablate.",
            "dependency_discovery": "Treat discovered dependencies as candidate feature groups, not direct model authority.",
            "symbolic_regression": "Use symbolic feature formulas only as bounded generated features and validate with keeper-safe training.",
            "featuretools": "Run deep feature synthesis only on safe relational/group keys and validate via ablation.",
            "graph_mining": "Convert graph/community signals into tabular features only when relationships are explicit in the schema.",
            "clustering": "Add cluster labels/distances as candidate features, then reject if validation score is lower.",
        }
        return hints.get(method, "Use the lead as hypothesis guidance rather than a direct dependency.")

    def _map_result_to_hypothesis(self, method: str, deduction: dict[str, Any]) -> dict[str, Any] | None:
        mapping = {
            "catboost": ("CatBoost", ["target_or_frequency_encoding"], "standard"),
            "lightgbm": ("LightGBM", ["robust_tabular_baseline"], "standard"),
            "xgboost": ("XGBoost", ["class_weight_threshold_tuning"], "standard"),
            "lag": ("LightGBM", ["lag_rolling_calendar_features"], "chronological"),
            "association_rules": ("CatBoost", ["association_rule_features", "categorical_cooccurrence_counts"], "standard"),
            "mutual_information": ("LightGBM", ["mutual_information_feature_groups", "top_pairwise_interactions"], "standard"),
            "mrmr": ("LightGBM", ["mrmr_feature_selection", "redundancy_pruning"], "standard"),
            "relieff": ("ExtraTrees", ["relieff_neighbor_feature_relevance"], "standard"),
            "shap_interactions": ("LightGBM", ["shap_interaction_audit", "top_interaction_features"], "standard"),
            "feature_interactions": ("XGBoost", ["bounded_pairwise_interactions", "interaction_ablation"], "standard"),
            "dependency_discovery": ("ExtraTrees", ["dependency_group_features", "interaction_ablation"], "standard"),
            "symbolic_regression": ("LightGBM", ["symbolic_formula_features", "safe_generated_feature_ablation"], "standard"),
            "featuretools": ("LightGBM", ["deep_feature_synthesis", "generated_feature_ablation"], "standard"),
            "graph_mining": ("CatBoost", ["community_or_graph_aggregate_features"], "standard"),
            "clustering": ("LightGBM", ["cluster_label_features", "cluster_distance_features"], "standard"),
        }
        if "draft" in method or "sports" in method or "combine" in method:
            return {
                "name": "position_normalized_combine_scores",
                "processing": ["position-wise z-score", "athletic_composite_features", "missing_indicators"],
                "model": "CatBoost" if deduction.get("task_type", "").endswith("classification") else "CatBoostRegressor",
                "validation": "standard" if not deduction.get("time_series_profile", {}).get("is_time_series") else "chronological",
                "reason": "Combine measurements often need position-aware normalization and domain composites.",
                "confidence": 0.8,
            }
        if method not in mapping:
            return None
        model, processing, validation = mapping[method]
        return {
            "name": f"external_{method}_lead",
            "processing": processing,
            "model": model,
            "validation": validation if not deduction.get("time_series_profile", {}).get("is_time_series") else "chronological",
            "reason": f"External research surfaced {method} as a relevant lead for this dataset.",
            "confidence": 0.74,
        }
