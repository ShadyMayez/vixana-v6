"""Serve the local n8n at ``/n8n`` on Vixana's own address, and add Vixana's stylesheet to its pages.

Only the look changes: every n8n page (HTML) gets one ``<link>`` to ``/n8n-theme.css`` (Vixana's colours on n8n's CSS
variables, Vixana's fonts). Requests and answers are otherwise passed through unchanged, streamed (n8n's live
updates use server-sent events).

Who may call: n8n's webhooks and forms are public, as they are in n8n (their paths are n8n's own secrets). Everything
else needs a Vixana session as well as n8n's own sign-in.
"""

from __future__ import annotations

import hmac
import json
import re
from pathlib import Path
from typing import Any

import httpx

from .runtime import BASE_PATH, N8n

THEME_LINK = '<link rel="stylesheet" href="/n8n-theme.css?v={v}" data-vixana-theme>'  # v: the file's time
# light by default, like Vixana, until the user picks a theme in n8n (before n8n's own scripts read it)
THEME_DEFAULT = b'<script>try{localStorage.getItem("N8N_THEME")||localStorage.setItem("N8N_THEME","light")}catch(e){}</script>'
PUBLIC = re.compile(rf"^{BASE_PATH}/(webhook|webhook-test|webhook-waiting|form|form-test|form-waiting|mcp|mcp-test)/")
HOP = {"connection", "keep-alive", "proxy-authenticate", "proxy-authorization", "te", "trailers",
       "transfer-encoding", "upgrade", "host", "content-length", "accept-encoding"}


PROXY_COOKIE = "vixana_n8n"


def _cookie(scope: dict[str, Any], name: str) -> str:
    for key, value in scope.get("headers", []):
        if key == b"cookie":
            for part in value.decode("latin-1").split(";"):
                k, _, v = part.strip().partition("=")
                if k == name:
                    return v
    return ""


def _signed_in(scope: dict[str, Any], n8n: N8n) -> bool:
    """A Vixana session, or the cookie Vixana gave the app's own window when it opened Automations."""
    from backend.auth import load
    from backend.auth.router import _token_from_scope, store

    if not load().enforced:
        return True
    given = _cookie(scope, PROXY_COOKIE)
    if given and hmac.compare_digest(given, n8n.proxy_key):
        return True
    return store().session_user(_token_from_scope(scope)) is not None


async def _send_json(send: Any, status: int, body: bytes) -> None:
    await send({"type": "http.response.start", "status": status,
                "headers": [(b"content-type", b"application/json"), (b"cache-control", b"no-store")]})
    await send({"type": "http.response.body", "body": body})


class N8nProxy:
    """An ASGI app for ``Mount(BASE_PATH, …)``."""

    def __init__(self, n8n: N8n, theme: Path | None = None) -> None:
        self.n8n = n8n
        self.theme = theme
        self.client = httpx.AsyncClient(timeout=httpx.Timeout(30, read=None), follow_redirects=False)

    async def __call__(self, scope: dict[str, Any], receive: Any, send: Any) -> None:
        if scope["type"] != "http":
            if scope["type"] == "websocket":
                await send({"type": "websocket.close", "code": 1003})
            return
        path = scope.get("path", "")
        root = scope.get("root_path", "")
        if not path.startswith(BASE_PATH):
            path = root + path
        if not PUBLIC.match(path) and not _signed_in(scope, self.n8n):
            return await _send_json(send, 401, b'{"detail": "Sign in required", "signin": true}')
        if not self.n8n.running() or self.n8n.port is None:
            return await _send_json(send, 503, b'{"detail": "n8n is not running; open Automations to start it"}')

        query = scope.get("query_string", b"").decode()
        inner = path[len(BASE_PATH):] or "/"  # n8n serves at its root; its pages know they are under /n8n
        url = f"http://127.0.0.1:{self.n8n.port}{inner}" + (f"?{query}" if query else "")
        headers = [(k.decode(), v.decode()) for k, v in scope.get("headers", []) if k.decode().lower() not in HOP]
        headers.append(("accept-encoding", "identity"))  # pages are edited (the stylesheet); local, so no need
        body = b""
        more = True
        while more:
            message = await receive()
            body += message.get("body", b"")
            more = message.get("more_body", False)

        request = self.client.build_request(scope["method"], url, headers=headers, content=body or None)
        try:
            response = await self.client.send(request, stream=True)
        except httpx.HTTPError as exc:
            return await _send_json(send, 502, f'{{"detail": "n8n did not answer: {type(exc).__name__}"}}'.encode())

        out_headers = [(k.encode(), v.encode()) for k, v in response.headers.multi_items() if k.lower() not in HOP]
        html = response.headers.get("content-type", "").startswith("text/html")
        try:
            if inner == "/rest/module-settings" and response.status_code == 200:
                # Vixana gives n8n's assistant its model (the bridge), so its first-time setup is done: n8n would
                # otherwise hold the chat behind a card asking for a code sandbox (Docker or Daytona), which the
                # assistant works without ("fewer abilities", in n8n's own words).
                data = json.loads(await response.aread())
                block = (data.get("data") or {}).get("instance-ai")
                if isinstance(block, dict):
                    block["setupCompleted"] = True
                page = json.dumps(data).encode()
                out_headers = [h for h in out_headers if h[0].lower() != b"content-length"]
                out_headers.append((b"content-length", str(len(page)).encode()))
                await send({"type": "http.response.start", "status": 200, "headers": out_headers})
                await send({"type": "http.response.body", "body": page})
                return
            if html:
                page = await response.aread()
                if b"</head>" in page and b"data-vixana-theme" not in page:
                    try:
                        version = int(self.theme.stat().st_mtime) if self.theme else 0
                    except OSError:
                        version = 0
                    link = THEME_LINK.format(v=version).encode()
                    page = page.replace(b"<head>", b"<head>" + THEME_DEFAULT, 1).replace(b"</head>", link + b"</head>", 1)
                out_headers.append((b"content-length", str(len(page)).encode()))
                await send({"type": "http.response.start", "status": response.status_code, "headers": out_headers})
                await send({"type": "http.response.body", "body": page})
                return
            await send({"type": "http.response.start", "status": response.status_code, "headers": out_headers})
            async for chunk in response.aiter_raw():
                await send({"type": "http.response.body", "body": chunk, "more_body": True})
            await send({"type": "http.response.body", "body": b""})
        finally:
            await response.aclose()
