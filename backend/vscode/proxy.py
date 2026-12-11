"""Serve code-server at ``/vscode`` on Vixana's own address (pages and WebSockets, over its unix socket).

This reaches a terminal on this computer, so it is stricter than ``/n8n``, whatever the sign-in mode: only the
window Vixana gave the session cookie to, only under a local host name (no DNS rebinding), and never for another
site's page (the Origin must be this address; a page on another local port counts as another site).
"""

from __future__ import annotations

import asyncio
import hmac
from typing import Any
from urllib.parse import urlsplit

import httpx

from .runtime import VsCode

PREFIX = "/vscode"
COOKIE = "vixana_vscode"
LOCAL = {"127.0.0.1", "localhost", "::1"}
HOP = {"connection", "keep-alive", "proxy-authenticate", "proxy-authorization", "te", "trailers",
       "transfer-encoding", "upgrade", "host", "content-length", "cookie"}


def allowed(headers: dict[str, str], key: str, *, websocket: bool) -> bool:
    host = headers.get("host", "")
    if urlsplit(f"//{host}").hostname not in LOCAL:
        return False
    origin = headers.get("origin")
    if origin is not None and urlsplit(origin).netloc != host:
        return False
    if websocket and origin is None:
        return False
    for part in headers.get("cookie", "").split(";"):
        name, _, value = part.strip().partition("=")
        if name == COOKIE:
            return hmac.compare_digest(value.encode(), key.encode())
    return False


class VsCodeProxy:
    """An ASGI app for ``Mount(PREFIX, …)``."""

    def __init__(self, code: VsCode) -> None:
        self.code = code
        self._client: tuple[str, httpx.AsyncClient] | None = None

    def client(self, socket: str) -> httpx.AsyncClient:
        if self._client is None or self._client[0] != socket:
            self._client = (socket, httpx.AsyncClient(transport=httpx.AsyncHTTPTransport(uds=socket),
                                                      timeout=httpx.Timeout(30, read=None), follow_redirects=False))
        return self._client[1]

    async def __call__(self, scope: dict[str, Any], receive: Any, send: Any) -> None:
        if scope["type"] not in ("http", "websocket"):
            return
        ws = scope["type"] == "websocket"
        headers = {k.decode("latin-1").lower(): v.decode("latin-1") for k, v in scope.get("headers", [])}
        path = scope.get("path", "")
        if not path.startswith(PREFIX):
            path = scope.get("root_path", "") + path
        inner = path[len(PREFIX):]
        query = scope.get("query_string", b"").decode()
        if not allowed(headers, self.code.proxy_key, websocket=ws):
            return await _refuse(send, ws, 401, b"Open VS Code from Vixana")
        if not self.code.running() or not self.code.socket:
            return await _refuse(send, ws, 503, b"VS Code is not running; open Code in Vixana")
        if not inner and not ws:  # VS Code's addresses are relative: it needs the trailing slash
            await send({"type": "http.response.start", "status": 308,
                        "headers": [(b"location", (PREFIX + "/" + (f"?{query}" if query else "")).encode())]})
            return await send({"type": "http.response.body", "body": b""})
        target = (inner or "/") + (f"?{query}" if query else "")
        if ws:
            return await self._websocket(headers, target, receive, send)

        body, more = b"", True
        while more:
            message = await receive()
            body += message.get("body", b"")
            more = message.get("more_body", False)
        forward = [(k, v) for k, v in headers.items() if k not in HOP]
        forward.append(("host", headers.get("host", "localhost")))
        client = self.client(self.code.socket)
        request = client.build_request(scope["method"], f"http://localhost{target}", headers=forward,
                                       content=body or None)
        try:
            response = await client.send(request, stream=True)
        except httpx.HTTPError as exc:
            return await _refuse(send, False, 502, f"VS Code did not answer: {type(exc).__name__}".encode())
        try:
            await send({"type": "http.response.start", "status": response.status_code,
                        "headers": [(k.encode("latin-1"), v.encode("latin-1")) for k, v in response.headers.multi_items()
                                    if k.lower() not in HOP or k.lower() == "content-length"]})
            async for chunk in response.aiter_raw():
                await send({"type": "http.response.body", "body": chunk, "more_body": True})
            await send({"type": "http.response.body", "body": b""})
        finally:
            await response.aclose()

    async def _websocket(self, headers: dict[str, str], target: str, receive: Any, send: Any) -> None:
        from websockets.asyncio.client import unix_connect

        if (await receive())["type"] != "websocket.connect":
            return
        try:
            upstream = await unix_connect(
                self.code.socket, uri=f"ws://{headers['host']}{target}", origin=headers.get("origin"),
                user_agent_header=headers.get("user-agent"), max_size=None, compression=None, open_timeout=30)
        except Exception:  # noqa: BLE001 - the page reconnects by itself
            return await send({"type": "websocket.close", "code": 1011})
        await send({"type": "websocket.accept"})

        async def up() -> None:
            while True:
                message = await receive()
                if message["type"] == "websocket.disconnect":
                    return
                data = message.get("bytes")
                await upstream.send(data if data is not None else message.get("text") or "")

        async def down() -> None:
            async for data in upstream:
                key = "bytes" if isinstance(data, bytes) else "text"
                await send({"type": "websocket.send", key: data})
            await send({"type": "websocket.close", "code": 1000})

        tasks = [asyncio.create_task(up()), asyncio.create_task(down())]
        try:
            await asyncio.wait(tasks, return_when=asyncio.FIRST_COMPLETED)
        finally:
            for task in tasks:
                task.cancel()
            await asyncio.gather(*tasks, return_exceptions=True)
            await upstream.close()


async def _refuse(send: Any, ws: bool, status: int, body: bytes) -> None:
    if ws:
        return await send({"type": "websocket.close", "code": 1008})
    await send({"type": "http.response.start", "status": status,
                "headers": [(b"content-type", b"text/plain; charset=utf-8"), (b"cache-control", b"no-store")]})
    await send({"type": "http.response.body", "body": body})
