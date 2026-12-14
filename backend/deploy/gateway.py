"""The user's own Coolify (Cloud or their server), shown inside the Deploy tab.

Coolify's sign-in cookies are not sent to a page framed from another site. So Vixana opens a small local door on its
own port that forwards everything to that one Coolify: to the window it is the same site as Vixana. Coolify itself
is not changed and keeps its own sign-in.

The door listens on this computer only, answers only to a local host name, refuses other sites' pages (Origin), and
never forwards Vixana's or n8n's cookies.
"""

from __future__ import annotations

import asyncio
import json
import os
import socket
import threading
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

import httpx

LOCAL = {"127.0.0.1", "localhost"}
HOP = {"connection", "keep-alive", "proxy-authenticate", "proxy-authorization", "te", "trailers",
       "transfer-encoding", "upgrade", "host", "content-length", "accept-encoding", "origin", "referer", "cookie"}
DROPPED = {"connection", "keep-alive", "transfer-encoding", "content-length", "content-encoding", "x-frame-options",
           "content-security-policy", "strict-transport-security", "set-cookie", "location"}
TEXT = ("text/html", "application/json", "javascript")
OURS = ("vixana", "n8n")  # cookie names that stay on this computer
PORT = 47322
CLOUD = "https://app.coolify.io"


def own_cookies(header: str) -> str:
    return "; ".join(p.strip() for p in header.split(";") if p.strip() and not p.strip().lower().startswith(OURS))


def local_cookie(value: str) -> str:
    """The same cookie, usable on http://127.0.0.1 (no Secure, no Domain)."""
    parts = [p for p in value.split(";")
             if p.strip().lower() not in ("secure", "partitioned") and not p.strip().lower().startswith("domain=")]
    return ";".join(parts).replace("SameSite=None", "SameSite=Lax").replace("samesite=none", "samesite=lax")


class Gateway:
    """The ASGI app of the door. ``upstream`` is the Coolify's address, ``local`` the door's own."""

    def __init__(self, upstream: str, local: str, transport: httpx.AsyncBaseTransport | None = None) -> None:
        self.upstream = upstream.rstrip("/")
        self.local = local
        self.client = httpx.AsyncClient(transport=transport, timeout=httpx.Timeout(60, read=None),
                                        follow_redirects=False)

    def inward(self, text: bytes) -> bytes:
        """Coolify's own address in a page or answer -> the door's, so links and calls stay inside."""
        up, here = urlsplit(self.upstream), urlsplit(self.local)
        for scheme, mine in ((up.scheme, "http"), ("wss", "ws"), ("ws", "ws")):
            for sep in ("://", ":\\/\\/"):
                text = text.replace(f"{scheme}{sep}{up.netloc}".encode(), f"{mine}{sep}{here.netloc}".encode())
        return text

    def outward(self, value: str) -> str:
        return value.replace(self.local, self.upstream)

    async def __call__(self, scope: dict[str, Any], receive: Any, send: Any) -> None:
        if scope["type"] == "lifespan":
            while True:
                kind = (await receive())["type"]
                await send({"type": f"{kind}.complete"})
                if kind == "lifespan.shutdown":
                    return
        ws = scope["type"] == "websocket"
        headers = {k.decode("latin-1").lower(): v.decode("latin-1") for k, v in scope.get("headers", [])}
        host = headers.get("host", "")
        origin = headers.get("origin")
        if urlsplit(f"//{host}").hostname not in LOCAL or (origin not in (None, "null") and urlsplit(origin).netloc != host):
            if ws:
                return await send({"type": "websocket.close", "code": 1008})
            await send({"type": "http.response.start", "status": 403, "headers": []})
            return await send({"type": "http.response.body", "body": b"only for the Vixana window"})
        raw = scope.get("raw_path") or scope["path"].encode()
        target = raw.decode("latin-1")
        if scope.get("query_string"):
            target += "?" + scope["query_string"].decode("latin-1")
        forward = [(k.decode("latin-1"), v.decode("latin-1")) for k, v in scope.get("headers", [])
                   if k.decode("latin-1").lower() not in HOP and not k.lower().startswith(b"sec-websocket")]
        cookies = own_cookies(headers.get("cookie", ""))
        if cookies:
            forward.append(("cookie", cookies))
        if origin:
            forward.append(("origin", self.upstream))
        if headers.get("referer"):
            forward.append(("referer", self.outward(headers["referer"])))
        if ws:
            return await self._websocket(target, forward, headers, receive, send)

        body, more = b"", True
        while more:
            message = await receive()
            body += message.get("body", b"")
            more = message.get("more_body", False)
        forward.append(("accept-encoding", "identity"))
        request = self.client.build_request(scope["method"], self.upstream + target, headers=forward,
                                            content=body or None)
        try:
            response = await self.client.send(request, stream=True)
        except httpx.HTTPError as exc:
            await send({"type": "http.response.start", "status": 502,
                        "headers": [(b"content-type", b"text/plain; charset=utf-8")]})
            return await send({"type": "http.response.body", "body":
                               f"Coolify did not answer at {self.upstream} ({type(exc).__name__})".encode()})
        try:
            out = [(k.encode("latin-1"), v.encode("latin-1")) for k, v in response.headers.multi_items()
                   if k.lower() not in DROPPED]
            out += [(b"set-cookie", local_cookie(v).encode("latin-1")) for v in response.headers.get_list("set-cookie")]
            if "location" in response.headers:
                out.append((b"location", self.inward(response.headers["location"].encode("latin-1"))))
            kind = response.headers.get("content-type", "")
            if any(t in kind for t in TEXT):
                page = self.inward(await response.aread())
                out.append((b"content-length", str(len(page)).encode()))
                await send({"type": "http.response.start", "status": response.status_code, "headers": out})
                return await send({"type": "http.response.body", "body": page})
            await send({"type": "http.response.start", "status": response.status_code, "headers": out})
            async for chunk in response.aiter_bytes():
                await send({"type": "http.response.body", "body": chunk, "more_body": True})
            await send({"type": "http.response.body", "body": b""})
        finally:
            await response.aclose()

    async def _websocket(self, target: str, forward: list, headers: dict, receive: Any, send: Any) -> None:
        from websockets.asyncio.client import connect

        if (await receive())["type"] != "websocket.connect":
            return
        url = "ws" + self.upstream[4:] + target
        skip = {"origin", "user-agent"}
        protocols = [p.strip() for p in headers.get("sec-websocket-protocol", "").split(",") if p.strip()]
        try:
            upstream = await connect(url, additional_headers=[(k, v) for k, v in forward if k.lower() not in skip],
                                     origin=self.upstream, user_agent_header=headers.get("user-agent"),
                                     subprotocols=protocols or None, max_size=None, open_timeout=30)
        except Exception:  # noqa: BLE001 - the page tries again by itself
            return await send({"type": "websocket.close", "code": 1011})
        await send({"type": "websocket.accept", "subprotocol": upstream.subprotocol})

        async def up() -> None:
            while True:
                message = await receive()
                if message["type"] == "websocket.disconnect":
                    return
                data = message.get("bytes")
                await upstream.send(data if data is not None else message.get("text") or "")

        async def down() -> None:
            async for data in upstream:
                await send({"type": "websocket.send", "bytes" if isinstance(data, bytes) else "text": data})
            await send({"type": "websocket.close", "code": 1000})

        tasks = [asyncio.create_task(up()), asyncio.create_task(down())]
        try:
            await asyncio.wait(tasks, return_when=asyncio.FIRST_COMPLETED)
        finally:
            for task in tasks:
                task.cancel()
            await asyncio.gather(*tasks, return_exceptions=True)
            await upstream.close()


class Dashboard:
    """Which Coolify the Deploy tab shows (``coolify.json``), and the door to it."""

    def __init__(self, home: Path) -> None:
        self.path = home / "coolify.json"
        self._server: Any = None
        self._thread: threading.Thread | None = None
        self._running: tuple[str, int] | None = None
        self._lock = threading.Lock()

    def config(self) -> dict[str, Any]:
        try:
            return json.loads(self.path.read_text())
        except (OSError, ValueError):
            return {}

    def status(self) -> dict[str, Any]:
        return {"address": self.config().get("address", ""), "cloud": CLOUD}

    def open(self, address: str = "") -> dict[str, Any]:
        """Remember ``address`` (or use the one kept) and give the door's address on this computer."""
        cfg = self.config()
        address = (address or cfg.get("address") or "").strip().rstrip("/")
        parts = urlsplit(address)
        if parts.scheme not in ("http", "https") or not parts.hostname or parts.username or parts.path.strip("/"):
            raise ValueError("the address looks like https://coolify.example.com or http://203.0.113.5:8000")
        address = f"{parts.scheme}://{parts.netloc}"
        with self._lock:
            if not self._running or self._running[0] != address or not (self._thread and self._thread.is_alive()):
                self._stop()
                port = self._start(address, int(cfg.get("port") or PORT))
                self._running = (address, port)
            port = self._running[1]
            self.path.parent.mkdir(parents=True, exist_ok=True)
            # the port is kept, so the sign-in cookie stays good across restarts
            self.path.write_text(json.dumps({"address": address, "port": port}))
        return {**self.status(), "local": f"http://127.0.0.1:{port}"}

    def forget(self) -> dict[str, Any]:
        with self._lock:
            self._stop()
            self.path.unlink(missing_ok=True)
        return self.status()

    def _start(self, address: str, port: int) -> int:
        import uvicorn

        sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        if os.name != "nt":
            sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        try:
            sock.bind(("127.0.0.1", port))
        except OSError:
            sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
        app = Gateway(address, f"http://127.0.0.1:{port}")
        self._server = uvicorn.Server(uvicorn.Config(app, log_level="warning", lifespan="off",
                                                     proxy_headers=False, server_header=False))
        self._thread = threading.Thread(target=self._server.run, kwargs={"sockets": [sock]}, daemon=True,
                                        name="coolify-door")
        self._thread.start()
        return port

    def _stop(self) -> None:
        if self._server is not None:
            self._server.should_exit = True
            if self._thread is not None:
                self._thread.join(5)
        self._server = self._thread = self._running = None

    def stop(self) -> None:
        with self._lock:
            self._stop()
