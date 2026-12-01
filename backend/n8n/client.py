"""Vixana talking to its local n8n, for the assistant: workflows, node types and executions.

Workflows and executions go through n8n's public API (``/api/v1``) with an API key Vixana makes once as the local
owner (kept in ``<n8n home>/api_key.json``, mode 600). The node catalogue (``/types/nodes.json``) is read with the
owner's session, as n8n's own editor reads it.
"""

from __future__ import annotations

import json
import os
import threading
from typing import Any

import httpx

from .runtime import N8n

KEEP_PARAM_KEYS = ("name", "displayName", "type", "default", "required", "description", "options",
                   "displayOptions", "typeOptions", "placeholder")


class N8nError(RuntimeError):
    """Shown to the assistant as it is."""


class N8nClient:
    def __init__(self, n8n: N8n) -> None:
        self.n8n = n8n
        self._session: httpx.Client | None = None
        self._types: list[dict[str, Any]] | None = None
        self._lock = threading.Lock()

    # ---------------------------------------------------------------------------------------- plumbing
    def _ready(self) -> None:
        if not self.n8n.running() or self.n8n.port is None:
            raise N8nError("n8n is not running: open Automations in Vixana first")

    def session(self) -> httpx.Client:
        self._ready()
        with self._lock:
            base = self.n8n.url
            if self._session is None or str(self._session.base_url).rstrip("/") != base:
                name, value = self.n8n.login_cookie()
                self._session = httpx.Client(base_url=base, timeout=30, cookies={name: value})
            return self._session

    def api_key(self) -> str:
        path = self.n8n.home / "api_key.json"
        try:
            return json.loads(path.read_text())["key"]
        except (OSError, ValueError, KeyError):
            pass
        s = self.session()
        r = s.get("/rest/api-keys/scopes")
        scopes = r.json().get("data") if r.status_code == 200 else None
        body: dict[str, Any] = {"label": "Vixana assistant", "expiresAt": None}
        if scopes:
            body["scopes"] = scopes
        r = s.post("/rest/api-keys", json=body)
        if r.status_code >= 400:
            raise N8nError(f"could not make an n8n API key: {r.text[:300]}")
        data = r.json().get("data", {})
        key = data.get("rawApiKey") or data.get("apiKey")
        if not key:
            raise N8nError("n8n did not return an API key")
        fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(fd, "w") as out:
            json.dump({"key": key}, out)
        return key

    def api(self, method: str, path: str, **kw: Any) -> Any:
        self._ready()
        for attempt in (1, 2):
            r = httpx.request(method, f"{self.n8n.url}/api/v1{path}", timeout=30,
                              headers={"X-N8N-API-KEY": self.api_key()}, **kw)
            if r.status_code == 401 and attempt == 1:  # a key from an earlier n8n data folder: make a new one
                (self.n8n.home / "api_key.json").unlink(missing_ok=True)
                continue
            if r.status_code >= 400:
                raise N8nError(f"n8n answered {r.status_code}: {r.text[:500]}")
            return r.json() if r.content else None
        return None

    # ---------------------------------------------------------------------------------------- workflows
    def workflows(self) -> list[dict[str, Any]]:
        data = self.api("GET", "/workflows", params={"limit": 100}).get("data", [])
        return [{"id": w["id"], "name": w["name"], "active": w.get("active"), "updatedAt": w.get("updatedAt"),
                 "nodes": len(w.get("nodes") or [])} for w in data]

    def workflow(self, wid: str) -> dict[str, Any]:
        w = self.api("GET", f"/workflows/{wid}")
        return {k: w.get(k) for k in ("id", "name", "active", "nodes", "connections", "settings")}

    def save_workflow(self, wid: str | None, name: str, nodes: list[dict[str, Any]],
                      connections: dict[str, Any], settings: dict[str, Any] | None = None) -> dict[str, Any]:
        body = {"name": name, "nodes": nodes, "connections": connections,
                "settings": settings or {"executionOrder": "v1"}}
        w = self.api("PUT", f"/workflows/{wid}", json=body) if wid else self.api("POST", "/workflows", json=body)
        return {"id": w["id"], "name": w["name"], "nodes": [n["name"] for n in w.get("nodes", [])]}

    def executions(self, wid: str, limit: int = 5) -> list[dict[str, Any]]:
        data = self.api("GET", "/executions", params={"workflowId": wid, "limit": limit, "includeData": "true"})
        out = []
        for e in data.get("data", []):
            run = ((e.get("data") or {}).get("resultData") or {})
            nodes = {}
            for node, runs in (run.get("runData") or {}).items():
                last = runs[-1] if runs else {}
                items = (((last.get("data") or {}).get("main") or [[]])[0]) or []
                nodes[node] = {"status": last.get("executionStatus"), "items": len(items),
                               "first_items": [i.get("json") for i in items[:3]],
                               "error": (last.get("error") or {}).get("message")}
            out.append({"id": e.get("id"), "status": e.get("status"), "startedAt": e.get("startedAt"),
                        "mode": e.get("mode"), "error": ((run.get("error") or {}).get("message")), "nodes": nodes})
        return out

    # ---------------------------------------------------------------------------------------- node types
    def node_types(self) -> list[dict[str, Any]]:
        if self._types is None:
            r = self.session().get("/types/nodes.json")
            if r.status_code >= 400:
                raise N8nError(f"could not read n8n's node list ({r.status_code})")
            self._types = r.json()
        return self._types

    def find_nodes(self, query: str, limit: int = 25) -> list[dict[str, Any]]:
        q = query.lower().strip()
        seen: dict[str, dict[str, Any]] = {}
        for t in self.node_types():
            text = f"{t.get('name')} {t.get('displayName')} {t.get('description')} {' '.join(t.get('codex', {}).get('alias', []) or [])}"
            if q and q not in text.lower():
                continue
            versions = t.get("version")
            latest = max(versions) if isinstance(versions, list) else versions
            prev = seen.get(t["name"])
            if prev is None or (latest or 0) > (prev["version"] or 0):
                seen[t["name"]] = {"type": t["name"], "displayName": t.get("displayName"), "version": latest,
                                   "description": t.get("description"), "group": t.get("group"),
                                   "credentials": [c.get("name") for c in t.get("credentials") or []]}
        return list(seen.values())[:limit]

    def node_details(self, node_type: str) -> dict[str, Any]:
        matches = [t for t in self.node_types() if t["name"] == node_type]
        if not matches:
            raise N8nError(f"no node type {node_type!r}; search with find_n8n_nodes")
        t = max(matches, key=lambda m: max(m["version"]) if isinstance(m.get("version"), list) else m.get("version") or 0)
        props = [{k: p[k] for k in KEEP_PARAM_KEYS if k in p} for p in t.get("properties") or []]
        for p in props:
            if isinstance(p.get("options"), list):
                p["options"] = [{k: o[k] for k in ("name", "value", "displayName", "type", "default") if k in o}
                                for o in p["options"]][:40]
        return {"type": t["name"], "displayName": t.get("displayName"), "version": t.get("version"),
                "inputs": t.get("inputs"), "outputs": t.get("outputs"),
                "credentials": t.get("credentials"), "properties": props}
