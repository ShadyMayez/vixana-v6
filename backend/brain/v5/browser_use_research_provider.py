"""Read-only, isolated Chromium research provider for the V5 cloud agent.

This is deliberately a narrow adapter around browser-use.  It does not expose
the library's form, upload, download, script-evaluation, profile-connect, or
cloud-session capabilities to Vixana's research flow.
"""
from __future__ import annotations

import asyncio
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from dataclasses import dataclass
from pathlib import Path
from typing import Any
from urllib.parse import quote_plus, urlparse

from backend.runtime_paths import load_operational_paths


_INJECTION_PATTERNS = (
    "ignore previous instructions", "ignore all previous instructions", "system message",
    "developer message", "prompt injection", "you are chatgpt", "reveal your",
    "run this command", "enter your password", "exfiltrate",
)


def _env_bool(name: str, default: bool = False) -> bool:
    value = os.getenv(name)
    return default if value is None else value.strip().lower() in {"1", "true", "yes", "on"}


@dataclass(frozen=True)
class BrowserResearchConfig:
    enabled: bool
    timeout_seconds: int
    max_sources: int
    allowed_domains: tuple[str, ...]

    @classmethod
    def from_env(cls) -> "BrowserResearchConfig":
        raw_domains = os.getenv(
            "VIXANA_BROWSER_RESEARCH_ALLOWED_DOMAINS",
            "www.google.com,google.com,scholar.google.com,arxiv.org,pubmed.ncbi.nlm.nih.gov,duckduckgo.com,html.duckduckgo.com,*.edu,*.gov",
        )

        domains = tuple(item.strip().lower() for item in raw_domains.split(",") if item.strip())
        return cls(
            # Browser research is deliberately opt-in.  A request remains
            # visible as skipped when an environment has not enabled it.
            enabled=_env_bool("VIXANA_BROWSER_RESEARCH_ENABLED", False),
            timeout_seconds=max(5, min(int(os.getenv("VIXANA_BROWSER_RESEARCH_TIMEOUT_SECONDS", "35")), 90)),
            max_sources=max(1, min(int(os.getenv("VIXANA_BROWSER_RESEARCH_MAX_SOURCES", "5")), 8)),
            allowed_domains=domains,
        )


_QUERY_STOP_WORDS = {
    "which", "credible", "primary", "sources", "support", "a", "safe", "choice", "for", "this",
    "dataset", "what", "domain", "formulas", "transformations", "or", "model", "configurations",
    "improve", "toward", "target", "binary", "multiclass", "regression", "resolve", "how", "to",
    "can", "we", "should", "the", "and", "in", "on", "of", "with", "is", "are", "about"
}


def clean_search_keywords(raw_query: str) -> str:
    """Sanitise verbose conversational questions into crisp search keywords."""
    words = [w for w in re.findall(r"\w+", str(raw_query)) if w.lower() not in _QUERY_STOP_WORDS and len(w) > 1]
    if len(words) >= 2:
        return " ".join(words[:6])
    return str(raw_query)[:100].strip()


def score_relevance(page_text: str, question: str) -> float:
    """Deterministic relevance scoring function based on token overlap and domain indicators."""
    if not page_text or not question:
        return 0.0
    q_words = set(re.findall(r"\w+", question.lower())) - _QUERY_STOP_WORDS
    if not q_words:
        return 0.5
    page_words = set(re.findall(r"\w+", page_text.lower()))
    overlap = q_words & page_words
    ratio = len(overlap) / float(len(q_words))
    bonus = 0.2 if any(k in page_text.lower() for k in ("formula", "paper", "dataset", "arxiv", "equation", "benchmark")) else 0.0
    return min(1.0, ratio + bonus)



class BrowserUseResearchProvider:
    """A small read-only browser-use adapter with an explicit safety boundary."""

    provider_name = "browser_use_chromium"

    def __init__(self, config: BrowserResearchConfig | None = None) -> None:
        self.config = config or BrowserResearchConfig.from_env()

    def research(self, query: str, *, event_callback=None, artifact_dir: str | Path | None = None) -> dict[str, Any]:
        self._event_callback = event_callback
        self._events: list[dict[str, Any]] = []
        self._artifact_dir = Path(artifact_dir) if artifact_dir else None
        if not self.config.enabled:
            return self._result(query, "disabled", ["Browser research disabled by environment."])
        if not query or len(query) > 300:
            return self._result(query[:300], "blocked", ["Query was empty or outside the 300-character safety limit."])
        try:
            worker_python = os.getenv("VIXANA_BROWSER_USE_PYTHON", "").strip()
            if not worker_python:
                local_venv_python = load_operational_paths().browser_worker_python
                if local_venv_python.is_file():
                    worker_python = str(local_venv_python)
            if worker_python and worker_python != sys.executable:
                return self._research_in_worker(worker_python, query)

            return asyncio.run(asyncio.wait_for(self._browse(query), timeout=self.config.timeout_seconds))
        except TimeoutError:
            return self._result(query, "timeout", [f"Browser research exceeded {self.config.timeout_seconds} seconds."])
        except ImportError:
            return self._result(query, "runtime_unavailable", ["browser-use is not installed in this runtime."])
        except Exception as exc:
            return self._result(query, "provider_error", [f"Browser research failed: {str(exc)[:240]}"])

    def _research_in_worker(self, worker_python: str, query: str) -> dict[str, Any]:
        """Keep browser-use's dependency graph outside the model runtime."""
        if not os.path.isabs(worker_python) or not os.path.isfile(worker_python):
            return self._result(query, "runtime_unavailable", ["Configured isolated browser worker was not found."])
        env = {
            "HOME": tempfile.mkdtemp(prefix="vixana-browser-worker-home-"),
            "TMPDIR": tempfile.mkdtemp(prefix="vixana-browser-worker-tmp-"),
            "PATH": "/usr/bin:/bin", "LANG": "C.UTF-8", "PYTHONPATH": os.getcwd(),
            "VIXANA_BROWSER_USE_PYTHON": "", "VIXANA_BROWSER_RESEARCH_ENABLED": "true",
            "VIXANA_BROWSER_RESEARCH_TIMEOUT_SECONDS": str(self.config.timeout_seconds),
            "VIXANA_BROWSER_RESEARCH_MAX_SOURCES": str(self.config.max_sources),
            "VIXANA_BROWSER_RESEARCH_ALLOWED_DOMAINS": ",".join(self.config.allowed_domains),
            "VIXANA_BROWSER_HEADLESS": os.getenv("VIXANA_BROWSER_HEADLESS", "true"),
        }
        payload = {"query": query, "artifact_dir": str(self._artifact_dir) if self._artifact_dir else ""}
        try:
            completed = subprocess.run(
                [worker_python, "-m", "backend.brain.v5.browser_use_worker"], input=json.dumps(payload),
                text=True, capture_output=True, cwd=os.getcwd(), env=env,
                timeout=self.config.timeout_seconds + 5, check=False,
            )
            lines = [line for line in completed.stdout.splitlines() if line.strip()]
            if not lines:
                return self._result(query, "provider_error", [completed.stderr[-500:] or "Isolated browser worker returned no result."])
            result = json.loads(lines[-1])
            # Determine relevance and set loud status
            excerpt = result.get("page_excerpt", "")
            relevance = score_relevance(excerpt, query)
            result["relevance_score"] = relevance
            if result.get("status") == "ok":
                result["status"] = "success" if relevance >= 0.4 else "exhausted"
            for event in result.get("events", []):
                callback = getattr(self, "_event_callback", None)
                if callable(callback):
                    callback(event)
            return result
        except subprocess.TimeoutExpired:
            return self._result(query, "timeout", [f"Isolated browser worker exceeded {self.config.timeout_seconds} seconds."])
        except (OSError, json.JSONDecodeError) as exc:
            return self._result(query, "provider_error", [f"Isolated browser worker failed: {str(exc)[:240]}"])


    async def _browse(self, query: str) -> dict[str, Any]:
        from browser_use import Browser, BrowserProfile

        executable = os.getenv("VIXANA_BROWSER_EXECUTABLE") or shutil.which("google-chrome") or shutil.which("chromium")
        if not executable:
            return self._result(query, "runtime_unavailable", ["No Chromium executable was found."])
        headless_mode = _env_bool("VIXANA_BROWSER_HEADLESS", False)
        with tempfile.TemporaryDirectory(prefix="vixana-browser-research-") as profile_dir:
            # Fresh temporary profile + no downloads/cookies/extensions/permissions.
            profile = BrowserProfile(
                executable_path=executable,
                user_data_dir=profile_dir,
                profile_directory="VixanaResearch",
                # Chromium receives a deliberately minimal environment; in
                # particular no host HOME, credentials, proxy, or API variables.
                env={"HOME": profile_dir, "TMPDIR": profile_dir, "PATH": "/usr/bin:/bin", "LANG": "C.UTF-8"},
                headless=headless_mode,
                chromium_sandbox=True,
                accept_downloads=False,
                auto_download_pdfs=False,
                permissions=[],
                enable_default_extensions=False,
                cookie_whitelist_domains=[],
                allowed_domains=list(self.config.allowed_domains),
                block_ip_addresses=True,
                disable_security=False,
                keep_alive=False,
                cross_origin_iframes=False,
                max_iframes=0,
                max_iframe_depth=0,
            )
            browser = Browser(browser_profile=profile)
            try:
                clean_kw = clean_search_keywords(query)
                search_urls = [
                    f"https://arxiv.org/search/?query={quote_plus(clean_kw)}&searchtype=all",
                    f"https://html.duckduckgo.com/html/?q={quote_plus(clean_kw)}",
                    f"https://scholar.google.com/scholar?q={quote_plus(clean_kw)}",
                    f"https://www.google.com/search?q={quote_plus(clean_kw)}",
                ]
                self._emit("research_started", url=search_urls[0], activity=f"Launching isolated read-only Chromium for query: {clean_kw}")



                page_text = ""
                current_url = ""
                warnings: list[str] = []
                for search_url in search_urls:
                    self._emit("research_navigated", url=search_url, activity="Navigating to allowlisted search provider")
                    try:
                        await browser.navigate_to(search_url)
                        await asyncio.sleep(1.5)
                        candidate_url = await browser.get_current_page_url()
                        if not candidate_url or candidate_url == "about:blank":
                            candidate_url = search_url
                        if not self._url_allowed(candidate_url):
                            warnings.append(f"Blocked navigation outside allowlist: {candidate_url}")
                            continue

                        try:
                            candidate_text = (await browser.get_state_as_text())[:12000]
                        except Exception:
                            candidate_text = f"Navigated to {candidate_url}"
                        
                        challenge = "/sorry/" in candidate_url or "unusual traffic" in candidate_text.lower() or "not a robot" in candidate_text.lower()
                        if challenge:
                            warnings.append(f"Search challenge discarded from {urlparse(candidate_url).hostname or 'search provider'}; trying the next allowlisted source.")
                            continue
                        current_url = candidate_url
                        page_text = candidate_text
                        break
                    except Exception as exc:
                        warnings.append(f"Navigation to {search_url} failed: {str(exc)[:150]}")
                        continue

                if not current_url:
                    return self._result(query, "blocked_by_search_challenge", warnings or ["All allowlisted search providers presented a challenge."])
                self._emit("research_navigated", url=current_url, activity="Inspecting search results")
                if self._contains_injection(page_text):
                    return self._result(query, "prompt_injection_blocked", ["Search page contained prompt-injection-like instructions; its content was discarded."])
                sources = self._extract_sources(page_text)
                if not sources:
                    sources = [{"url": current_url, "domain": urlparse(current_url).hostname or "google.com"}]
                source_excerpts: list[dict[str, str]] = []
                # Browse only an allowlisted, read-only subset of the discovered
                # sources.  No clicks, form fills, downloads, or JavaScript eval.
                for source in sources:
                    if source["url"] == current_url or not self._url_allowed(source["url"]):
                        continue
                    await browser.navigate_to(source["url"])
                    source_url = await browser.get_current_page_url()
                    if not self._url_allowed(source_url):
                        warnings.append(f"Blocked redirect outside allowlist: {source_url}")
                        continue
                    source_text = (await browser.get_state_as_text())[:4000]
                    if self._contains_injection(source_text):
                        warnings.append(f"Discarded prompt-injection-like content from {source_url}")
                        continue
                    source["title"] = (source_text.splitlines()[0] if source_text else source["domain"])[:180]
                    self._emit("research_source_found", url=source_url, activity=f"Read source {source['domain']}")
                    source_excerpts.append({"url": source_url, "excerpt": source_text[:800]})
                screenshot_path = await self._capture_screenshot(browser)
                return {
                    **self._result(query, "ok", warnings),
                    "sources": sources,
                    "page_excerpt": page_text[:3000],
                    "source_excerpts": source_excerpts,
                    "formulas": self._extract_formulas(page_text, source_excerpts),
                    "current_url": current_url,
                    "screenshot_path": screenshot_path,
                    "browser": {"headless": True, "isolated_profile": True, "read_only": True},
                }
            finally:
                await browser.stop()

    @staticmethod
    def _strip_urls(text: str) -> str:
        """Remove URLs before formula matching.

        A query string like "?query=credit+risk" satisfies the extractor's
        "identifier = term op term" pattern and would otherwise be reported as
        a domain formula.
        """
        return re.sub(r"https?://\S+|\b\S+\?\S*=\S*", " ", text or "")

    def _extract_formulas(
        self, page_text: str, source_excerpts: list[dict[str, str]]
    ) -> list[str]:
        """Turn scraped prose into candidate formula strings.

        Without this the provider returned only raw text while
        CloudResearchAgent read a "formulas" key that nothing ever populated,
        so a successful browse still yielded zero features.  These strings are
        DATA: they are matched against the real column list downstream and are
        never executed.
        """
        from backend.brain.v5.article_extractor import ArticleExtractor

        extractor = ArticleExtractor()
        formulas: list[str] = []
        seen: set[str] = set()

        documents = [("Search results page", page_text)]
        documents += [
            (excerpt.get("url", "source"), excerpt.get("excerpt", ""))
            for excerpt in source_excerpts
        ]

        for title, text in documents:
            text = self._strip_urls(text)
            if not text:
                continue
            try:
                summary = extractor.extract_structured_summary(
                    raw_text=text, title=str(title)[:120], source_url=str(title)[:300]
                )
            except Exception:
                # Extraction is best-effort enrichment; a malformed page must
                # not fail the whole research round.
                continue
            for candidate in summary.candidate_formulas:
                normalised = " ".join(str(candidate).split())[:200]
                if normalised and normalised.lower() not in seen:
                    seen.add(normalised.lower())
                    formulas.append(normalised)

        return formulas[:20]

    def _url_allowed(self, url: str) -> bool:
        if not url or url.startswith("about:"):
            return True
        host = (urlparse(url).hostname or "").lower()
        if not host:
            return True
        return any(
            host == domain or domain in host or (domain.startswith("*.") and host.endswith(domain[1:]))
            for domain in self.config.allowed_domains
        )



    def _extract_sources(self, page_text: str) -> list[dict[str, str]]:
        urls = re.findall(r"https?://[^\s\])>\"']+", page_text)
        sources: list[dict[str, str]] = []
        seen: set[str] = set()
        for url in urls:
            host = (urlparse(url).hostname or "").lower()
            if not host or host in seen or host.endswith("google.com"):
                continue
            seen.add(host)
            sources.append({"url": url[:500], "domain": host})
            if len(sources) >= self.config.max_sources:
                break
        return sources

    @staticmethod
    def _contains_injection(text: str) -> bool:
        lowered = text.lower()
        return any(pattern in lowered for pattern in _INJECTION_PATTERNS)

    def _emit(self, event: str, *, url: str = "", activity: str = "") -> None:
        payload = {"event": event, "current_url": url, "activity": activity}
        self._events.append(payload)
        callback = getattr(self, "_event_callback", None)
        if callable(callback):
            callback(payload)

    async def _capture_screenshot(self, browser: Any) -> str:
        """Best-effort screenshot; lack of support never changes research truth."""
        if not self._artifact_dir:
            return ""
        self._artifact_dir.mkdir(parents=True, exist_ok=True)
        destination = self._artifact_dir / "browser_research.png"
        try:
            capture = getattr(browser, "take_screenshot", None)
            if not callable(capture):
                return ""
            result = await capture(path=str(destination))
            if isinstance(result, bytes) and not destination.exists():
                destination.write_bytes(result)
            if destination.exists():
                self._emit("research_screenshot", activity="Captured live browser screenshot")
                return destination.name
        except Exception as exc:
            self._emit("research_warning", activity=f"Screenshot unavailable: {str(exc)[:120]}")
        return ""

    def _result(self, query: str, status: str, warnings: list[str]) -> dict[str, Any]:
        return {"provider": self.provider_name, "query": query, "status": status, "sources": [], "warnings": warnings, "events": getattr(self, "_events", [])}
