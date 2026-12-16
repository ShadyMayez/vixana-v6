"""Tools for building a project end to end: find data, bring it into the Data library, start an experiment.

- ``search_public_datasets``  searches the Hugging Face Hub (no key needed) and returns the table files of each match;
- ``add_dataset_from_url``    downloads one table from a public https address into the Data library (asks first);
- ``start_experiment``        starts a Vixana experiment on a library dataset (asks first) and returns its run id.

Downloads are careful: https only, a public host only (no loopback, private or link-local address, checked again on each
redirect), a size cap, and only table formats Vixana reads. Phase 2 of ``docs/architecture/VIXANA_AGENT_AND_DATA_CENTER.md``.
"""

from __future__ import annotations

import ipaddress
import re
import socket
from pathlib import Path
from typing import Any
from urllib.parse import urljoin, urlparse

from .tool_types import READ, RUN, S, Tool, ToolContext, ToolError, obj

MAX_DOWNLOAD = 200 * 1024 * 1024
TABLE_FILES = (".csv", ".tsv", ".parquet", ".jsonl", ".json", ".xlsx")
HF_API = "https://huggingface.co/api/datasets"
HOSTS_FOR_SEARCH = {"huggingface.co"}


# ------------------------------------------------------------------------------------------------ safe fetching
def public_host(host: str) -> bool:
    """True when every address the host resolves to is a public one."""
    try:
        infos = socket.getaddrinfo(host, None)
    except OSError:
        return False
    for info in infos:
        ip = ipaddress.ip_address(info[4][0])
        if ip.is_private or ip.is_loopback or ip.is_link_local or ip.is_multicast or ip.is_reserved or ip.is_unspecified:
            return False
    return bool(infos)


def check_url(url: str) -> str:
    parts = urlparse(url.strip())
    if parts.scheme != "https" or not parts.hostname or parts.username or parts.password:
        raise ToolError("only plain https addresses of public sites can be downloaded")
    if not public_host(parts.hostname):
        raise ToolError(f"{parts.hostname} is not a public address")
    return parts.geturl()


def fetch(url: str, *, limit: int = MAX_DOWNLOAD, timeout: float = 60) -> tuple[bytes, str]:
    """Download ``url`` (following up to 4 redirects, each checked); returns (bytes, final address)."""
    import httpx

    current = check_url(url)
    with httpx.Client(timeout=timeout, follow_redirects=False, headers={"User-Agent": "Vixana-Agent"}) as client:
        for _ in range(5):
            with client.stream("GET", current) as r:
                if r.status_code in (301, 302, 303, 307, 308) and r.headers.get("location"):
                    current = check_url(urljoin(current, r.headers["location"]))
                    continue
                if r.status_code >= 400:
                    raise ToolError(f"{urlparse(current).hostname} answered {r.status_code}")
                if int(r.headers.get("content-length") or 0) > limit:
                    raise ToolError(f"the file is larger than {limit // (1024 * 1024)} MB")
                chunks, size = [], 0
                for chunk in r.iter_bytes(1 << 16):
                    size += len(chunk)
                    if size > limit:
                        raise ToolError(f"the file is larger than {limit // (1024 * 1024)} MB")
                    chunks.append(chunk)
                return b"".join(chunks), current
    raise ToolError("too many redirects")


def get_json(url: str) -> Any:
    import httpx

    parts = urlparse(url)
    if parts.hostname not in HOSTS_FOR_SEARCH:
        raise ToolError("search only talks to huggingface.co")
    try:
        r = httpx.get(url, timeout=30, headers={"User-Agent": "Vixana-Agent"})
        r.raise_for_status()
        return r.json()
    except (httpx.HTTPError, ValueError) as exc:
        raise ToolError(f"the search failed: {exc}") from exc


# ------------------------------------------------------------------------------------------------ tools
async def _search(ctx: ToolContext, a: dict) -> Any:
    import asyncio

    query = str(a["query"]).strip()
    if not query:
        raise ToolError("what kind of data? give a few words")
    limit = max(1, min(int(a.get("limit") or 8), 15))
    rows = await asyncio.to_thread(get_json, f"{HF_API}?search={query.replace(' ', '+')}&limit={limit}&sort=downloads&direction=-1&full=true")
    out = []
    for d in rows if isinstance(rows, list) else []:
        files = [s["rfilename"] for s in d.get("siblings") or [] if str(s.get("rfilename", "")).lower().endswith(TABLE_FILES)]
        did = d.get("id", "")
        if not did or not files:
            continue
        out.append({
            "id": did, "downloads": d.get("downloads"), "tags": (d.get("tags") or [])[:8], "license": next(
                (t.split(":", 1)[1] for t in d.get("tags") or [] if t.startswith("license:")), "unknown"),
            "table_files": [{"file": f, "url": f"https://huggingface.co/datasets/{did}/resolve/main/{f}"} for f in files[:4]],
            "page": f"https://huggingface.co/datasets/{did}"})
    if not out:
        return f"No datasets with table files found for {query!r}. Try other words, or ask the user for a file."
    return {"source": "Hugging Face Hub", "note": "Check the license and that the data fits the request before adding it.",
            "datasets": out}


async def _add(ctx: ToolContext, a: dict) -> Any:
    import asyncio

    if ctx.library is None:
        raise ToolError("the Data library is not available here")
    url = str(a["url"])
    name = str(a.get("name") or Path(urlparse(url).path).name or "dataset.csv")
    if not name.lower().endswith(TABLE_FILES):
        name += Path(urlparse(url).path).suffix or ".csv"
    if not name.lower().endswith(TABLE_FILES):
        raise ToolError(f"Vixana reads {', '.join(TABLE_FILES)} tables")
    data, final = await asyncio.to_thread(fetch, url)
    from backend.library.store import LibraryError

    try:
        item = ctx.library.add_file(ctx.user, re.sub(r"[^\w.\- ]+", "_", name)[:120], data, source="uploaded",
                                    origin=final, note=("Found by the agent. " + str(a.get("why") or ""))[:200])
    except LibraryError as exc:
        raise ToolError(str(exc)) from exc
    return {"added": item.get("name"), "id": item.get("id"), "rows": item.get("rows"), "columns": item.get("columns"),
            "size_bytes": len(data), "from": final,
            "next": "Preview it with preview_dataset, check the target column, then start_experiment."}


async def _start(ctx: ToolContext, a: dict) -> Any:
    import asyncio

    import httpx

    if ctx.library is None or not ctx.api_base:
        raise ToolError("starting an experiment is not available in this chat")
    ref = str(a["dataset"])
    try:
        dataset_id = ctx.library.find_dataset(ctx.user, ref)
        path = ctx.library.dataset_path(ctx.user, dataset_id)
    except Exception as exc:  # noqa: BLE001 - a missing dataset is the model's mistake to fix
        raise ToolError(f"no dataset {ref!r}; call list_vixana_datasets") from exc
    minutes = int(a.get("minutes") or 5)
    if not 1 <= minutes <= 240:
        raise ToolError("minutes must be between 1 and 240")
    arch = str(a.get("engine") or "cpu").lower()
    form = {"target_col": str(a["target"]), "goal_metric": str(a.get("goal") or 0.9), "max_minutes": str(minutes),
            "architecture_mode": "g_final" if arch == "gpu" else "core_v5_7"}
    if a.get("problem") in ("classification", "regression"):
        form["task_type"] = a["problem"]

    def post() -> Any:
        with path.open("rb") as handle:
            r = httpx.post(f"{ctx.api_base}/run", data=form, files={"file": (str(a.get("name") or path.name), handle)},
                           headers=ctx.api_headers or {}, timeout=120)
        if r.status_code >= 400:
            try:
                detail = r.json().get("detail")
            except ValueError:
                detail = r.text[:200]
            raise ToolError(f"Vixana refused the experiment: {detail}")
        return r.json()

    started = await asyncio.to_thread(post)
    return {"run_id": started.get("run_id"), "engine": form["architecture_mode"], "minutes": minutes,
            "next": f"It trains for up to {minutes} minutes. Check it with inspect_experiment (run_id above); open "
                    f"navigate_to /automl/{started.get('run_id')} to show the user."}


SCOUT_TOOLS = [
    Tool("search_public_datasets", "Search the Hugging Face Hub for public datasets that have table files (CSV, Parquet, "
         "JSON lines, Excel). Returns each match with its license and direct file addresses. Use it to find data for a "
         "request; check the license and fit before adding.", obj({"query": S, "limit": {"type": "number"}}, ["query"]),
         "studio", READ, _search, lambda a: f"Searched public datasets: {a.get('query')}"),
    Tool("add_dataset_from_url", "Download one table from a public https address into the user's Data library (CSV, TSV, "
         "Parquet, JSON lines, Excel; 200 MB at most). Say why in `why`. The user approves each download.",
         obj({"url": S, "name": S, "why": S}, ["url"]), "studio", RUN, _add, lambda a: f"Added data from {a.get('url')}"),
    Tool("start_experiment", "Start a Vixana experiment on a dataset of the library: it trains many models and keeps the "
         "best. dataset: its id or name; target: the column to predict; minutes: the time budget (5 is a good first run); "
         "engine: cpu or gpu; problem: classification or regression (omit to let Vixana decide). The user approves it.",
         obj({"dataset": S, "target": S, "minutes": {"type": "number"}, "engine": {"type": "string", "enum": ["cpu", "gpu"]},
              "problem": {"type": "string", "enum": ["classification", "regression"]}, "goal": {"type": "number"}},
             ["dataset", "target"]), "studio", RUN, _start, lambda a: f"Started an experiment on {a.get('dataset')}"),
]
