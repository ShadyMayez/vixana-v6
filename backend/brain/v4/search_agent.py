"""SearchAgent — Optional external search for HPO guidance.

Diagram 3 shows "External search — HuggingFace / ArXiv" in Stage 3.
This agent queries public APIs to find:
  - ArXiv abstracts about techniques relevant to the current dataset domain.
  - HuggingFace Dataset Hub cards for similar datasets (metadata only, no downloads).

Results are fed into the EscalationAgent to augment its prompt with
relevant academic techniques.

DISABLED by default. Set env var VIXANA_EXTERNAL_SEARCH=1 to enable.
This keeps the pipeline fully offline by default with zero network
dependencies.
"""

from __future__ import annotations

import logging
import os
import time
import urllib.parse
import urllib.request
from dataclasses import dataclass, field
from typing import Any

logger = logging.getLogger(__name__)

_EXTERNAL_SEARCH_ENV = "VIXANA_EXTERNAL_SEARCH"
_ARXIV_API = "https://export.arxiv.org/api/query"
_HF_API = "https://huggingface.co/api/datasets"
_TIMEOUT = 8.0  # seconds


@dataclass
class SearchHints:
    """Techniques and references found by the SearchAgent."""
    paper_abstracts: list[str] = field(default_factory=list)
    suggested_techniques: list[str] = field(default_factory=list)
    hf_similar_datasets: list[str] = field(default_factory=list)
    source: str = "none"

    def to_dict(self) -> dict[str, Any]:
        return {
            "paper_abstracts": self.paper_abstracts,
            "suggested_techniques": self.suggested_techniques,
            "hf_similar_datasets": self.hf_similar_datasets,
            "source": self.source,
        }

    def is_empty(self) -> bool:
        return not any([self.paper_abstracts, self.suggested_techniques, self.hf_similar_datasets])


class SearchAgent:
    """Searches ArXiv and HuggingFace for techniques relevant to the dataset.

    Only runs when VIXANA_EXTERNAL_SEARCH=1 is set.
    All failures are silently swallowed — external search is best-effort.
    """

    def __init__(self) -> None:
        self.enabled = os.environ.get(_EXTERNAL_SEARCH_ENV, "0").strip() == "1"

    def search(
        self,
        profile: dict[str, Any],
        clues: dict[str, Any],
        best_result: Any | None = None,
    ) -> SearchHints:
        """Run external search and return hints.

        Returns empty SearchHints immediately if disabled.
        """
        if not self.enabled:
            logger.debug("SearchAgent disabled (set %s=1 to enable)", _EXTERNAL_SEARCH_ENV)
            return SearchHints(source="disabled")

        hints = SearchHints(source="external")
        query = self._build_query(profile, clues, best_result)

        logger.info("SearchAgent: querying ArXiv for '%s'", query)
        try:
            abstracts, techniques = self._arxiv_search(query)
            hints.paper_abstracts.extend(abstracts)
            hints.suggested_techniques.extend(techniques)
        except Exception as exc:
            logger.warning("SearchAgent ArXiv search failed: %s", exc)

        logger.info("SearchAgent: querying HuggingFace for similar datasets")
        try:
            hf_datasets = self._hf_search(query)
            hints.hf_similar_datasets.extend(hf_datasets)
        except Exception as exc:
            logger.warning("SearchAgent HuggingFace search failed: %s", exc)

        return hints

    # ─────────────────────────────────────────────────
    # Internal helpers
    # ─────────────────────────────────────────────────

    def _build_query(
        self,
        profile: dict[str, Any],
        clues: dict[str, Any],
        best_result: Any | None,
    ) -> str:
        """Build a natural-language query from dataset characteristics."""
        task = profile.get("task_type", "classification")
        domain = profile.get("domain", "tabular")
        imbalance = float(profile.get("imbalance_ratio", 1.0) or 1.0)
        n_rows = int(profile.get("n_rows", 0) or 0)

        parts = [f"tabular {task}"]
        if imbalance > 3.0:
            parts.append("class imbalance")
        if n_rows < 1000:
            parts.append("small dataset")
        if domain and domain not in ("unknown", "tabular"):
            parts.append(domain)
        if best_result and hasattr(best_result, "model_name"):
            parts.append(best_result.model_name.lower())

        return " ".join(parts[:4])  # keep query short

    def _arxiv_search(self, query: str) -> tuple[list[str], list[str]]:
        """Fetch top-3 ArXiv abstracts and extract technique names."""
        params = urllib.parse.urlencode({
            "search_query": f"ti:{query} OR abs:{query}",
            "max_results": 3,
            "sortBy": "relevance",
            "sortOrder": "descending",
        })
        url = f"{_ARXIV_API}?{params}"
        req = urllib.request.Request(url, headers={"User-Agent": "Vixana/5.0"})
        with urllib.request.urlopen(req, timeout=_TIMEOUT) as resp:
            xml = resp.read().decode("utf-8")

        # Minimal XML parsing — no external deps
        abstracts: list[str] = []
        techniques: list[str] = []
        for chunk in xml.split("<entry>")[1:]:
            summary_start = chunk.find("<summary>") + len("<summary>")
            summary_end = chunk.find("</summary>")
            if summary_start > 8 and summary_end > summary_start:
                abstract = chunk[summary_start:summary_end].strip()
                abstracts.append(abstract[:400])  # cap length
                # Extract technique names from abstract (heuristic)
                for kw in ["TabNet", "FT-Transformer", "SAINT", "XGBoost", "LightGBM",
                            "SMOTE", "ADASYN", "attention", "embedding", "stacking"]:
                    if kw.lower() in abstract.lower() and kw not in techniques:
                        techniques.append(kw)
        return abstracts[:3], techniques[:5]

    def _hf_search(self, query: str) -> list[str]:
        """Fetch HuggingFace dataset names related to the query (metadata only)."""
        params = urllib.parse.urlencode({"search": query, "limit": 5})
        url = f"{_HF_API}?{params}"
        req = urllib.request.Request(url, headers={"User-Agent": "Vixana/5.0"})
        with urllib.request.urlopen(req, timeout=_TIMEOUT) as resp:
            import json
            data = json.loads(resp.read().decode("utf-8"))
        names: list[str] = []
        if isinstance(data, list):
            for item in data[:5]:
                if isinstance(item, dict) and item.get("id"):
                    names.append(str(item["id"]))
        return names
