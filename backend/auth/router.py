"""Sign-in routes and the guard that protects every other API route.

Routes (under ``/api`` when the Studio is served by ``backend.serve``):

=================================  ==============================================================================
``GET  /auth/config``              mode, which sign-in methods work, Google client IDs (public values only)
``POST /auth/google``              ``{id_token, client}`` from the desktop app or CLI -> ``{token, user, expires_at}``
``GET  /auth/google/start``        browser sign-in on a server: redirect to Google (code + PKCE)
``GET  /auth/google/callback``     Google redirects here; sets the ``vixana_session`` cookie, back to the Studio
``POST /auth/dev``                 ``dev`` mode only, from this machine only: local test sign-in, no Google
``GET  /auth/me``                  the signed-in user (``off`` mode: a local user)
``GET  /auth/picture``             that user's Google profile picture, fetched here (the desktop window's web engine
                                   may not reach Google's image servers itself)
``POST /auth/logout``              ends this session (cookie or bearer token)
``GET  /auth/users``               admins only
=================================  ==============================================================================

The guard (``AuthGuard``, plain ASGI so it covers websockets too) accepts ``Authorization: Bearer <token>`` or the
``vixana_session`` cookie, and answers 401 for anything else, except the sign-in routes, ``/health`` and CORS
preflights. In ``off`` mode it lets everything through.
"""

from __future__ import annotations

import ipaddress
import json
import re
import secrets
from http.cookies import SimpleCookie
from typing import Any

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import JSONResponse, RedirectResponse, Response
from pydantic import BaseModel

from . import config as auth_config
from .google import SignInError, authorization_url, exchange_code, pkce_pair, verify_id_token
from .store import AuthStore

COOKIE = "vixana_session"
PUBLIC_PATHS = {"/health", "/auth/config", "/auth/google", "/auth/google/start", "/auth/google/callback",
                "/auth/dev", "/auth/logout"}
LOCAL_USER = {"id": "local", "email": "local@vixana", "display_name": "Local user", "picture": "",
              "provider": "none", "is_admin": True}

_STORE: AuthStore | None = None


def store() -> AuthStore:
    global _STORE
    cfg = auth_config.load()
    if _STORE is None or _STORE.path != cfg.db_path:
        _STORE = AuthStore(cfg.db_path)
    return _STORE


def _token_from_scope(scope: dict[str, Any]) -> str:
    headers = {k.decode("latin-1").lower(): v.decode("latin-1") for k, v in scope.get("headers", [])}
    auth = headers.get("authorization", "")
    if auth.lower().startswith("bearer "):
        return auth[7:].strip()
    if "cookie" in headers:
        jar = SimpleCookie()
        try:
            jar.load(headers["cookie"])
        except Exception:
            return ""
        if COOKIE in jar:
            return jar[COOKIE].value
    if scope.get("type") == "websocket":  # browsers cannot set headers on websockets
        from urllib.parse import parse_qs
        return (parse_qs(scope.get("query_string", b"").decode()).get("token") or [""])[0]
    return ""


def _route_path(scope: dict[str, Any]) -> str:
    path, root = scope.get("path", ""), scope.get("root_path", "")
    return path[len(root):] if root and path.startswith(root) else path


# An automation's webhook is called by other programs on this computer, which have no session; the route checks the
# workflow's own secret instead (backend/automations/router.py). Only POSTs to exactly this path pass.
HOOK_PATH = re.compile(r"^/studio/automations/hooks/[A-Za-z0-9_-]{1,64}/[A-Za-z0-9_-]{1,128}$")
# Vixana's MCP server (an agent program the assistant started) calls these with its chat's own token instead of a
# session; the routes check that token (backend/assistant/router.py).
FORM_PATH = re.compile(r"^/studio/automations/forms/[A-Za-z0-9_-]{1,64}/[A-Za-z0-9_-]{1,128}$")
ASSISTANT_MCP_PATH = re.compile(r"^/studio/assistant/mcp/(tools|instructions|call)$")
# Vixana's nodes inside the local n8n: they carry the token Vixana gave n8n (checked in backend/library/router.py)
# n8n's assistant calling Vixana: the model bridge (n8n's key, checked in backend/n8n/router.py) and Vixana's tools
N8N_ASSISTANT_PATH = re.compile(r"^/studio/n8n/(bridge/v1/(chat/completions|models|responses)|mcp/[A-Za-z0-9_-]{8,64}|sandbox/sandboxes(/.*)?)$")
# A read-only share link made in the Data Center; its token is the key, and the route answers this computer only.
SHARE_PATH = re.compile(r"^/studio/library/share/[A-Za-z0-9_-]{16,80}$")
LIBRARY_NODE_PATH = re.compile(r"^/studio/library/node/(models|predict|datasets|datasets/rows|datasets/save|recipes|prepare)$")


def _public_hook(scope: dict[str, Any], path: str) -> bool:
    if scope.get("type") != "http":
        return False
    if scope.get("method") == "POST" and HOOK_PATH.match(path):
        return True
    if scope.get("method") in ("GET", "POST") and FORM_PATH.match(path):  # a hosted form: its secret is the key
        return True
    if re.match(r"^/studio/deploy/node/(applications|redeploy/[A-Za-z0-9-]{4,64})$", path):  # token-checked
        return True
    if path == "/studio/vscode/mcp" and scope.get("method") == "POST":  # coding agents; token-checked
        return True
    if scope.get("method") == "GET" and SHARE_PATH.match(path):
        return True
    if scope.get("method") in ("GET", "POST") and LIBRARY_NODE_PATH.match(path):
        return True
    if scope.get("method") == "POST" and path == "/studio/desktop/shutdown":  # token-checked, this computer only
        return True
    if scope.get("method") in ("GET", "POST", "PUT", "DELETE") and N8N_ASSISTANT_PATH.match(path):
        return True
    return scope.get("method") in ("GET", "POST") and bool(ASSISTANT_MCP_PATH.match(path))


class AuthGuard:
    def __init__(self, app: Any) -> None:
        self.app = app

    async def __call__(self, scope: dict[str, Any], receive: Any, send: Any) -> None:
        if scope["type"] not in ("http", "websocket"):
            return await self.app(scope, receive, send)
        cfg = auth_config.load()
        state = scope.setdefault("state", {})
        if not cfg.enforced:
            state["user"] = LOCAL_USER
            return await self.app(scope, receive, send)
        path = _route_path(scope)
        if path in PUBLIC_PATHS or scope.get("method") == "OPTIONS" or _public_hook(scope, path):
            return await self.app(scope, receive, send)
        user = store().session_user(_token_from_scope(scope))
        if user is None:
            if scope["type"] == "websocket":
                await send({"type": "websocket.close", "code": 4401})
                return
            body = json.dumps({"detail": "Sign in required", "signin": True}).encode()
            await send({"type": "http.response.start", "status": 401,
                        "headers": [(b"content-type", b"application/json"), (b"www-authenticate", b"Bearer")]})
            await send({"type": "http.response.body", "body": body})
            return
        state["user"] = user
        return await self.app(scope, receive, send)


class GoogleTokenPayload(BaseModel):
    id_token: str
    client: str = "desktop"


class DevPayload(BaseModel):
    email: str = "dev@localhost"
    display_name: str = "Local test user"


def _is_loopback(request: Request) -> bool:
    host = request.client.host if request.client else ""
    try:
        return ipaddress.ip_address(host).is_loopback
    except ValueError:
        return host in ("localhost", "testclient")


def _secure(cfg: auth_config.AuthConfig) -> bool:
    return cfg.public_url.startswith("https://")


def _session_response(identity: dict[str, Any], *, client: str, provider: str, set_cookie: bool,
                      redirect_to: str | None = None) -> Any:
    cfg = auth_config.load()
    user = store().upsert_user(provider=provider, subject=identity["subject"], email=identity["email"],
                               display_name=identity["display_name"], picture=identity.get("picture", ""),
                               is_admin=cfg.is_admin(identity["email"]))
    token, expires = store().create_session(user["id"], client=client, days=cfg.session_days)
    response: Any = (RedirectResponse(redirect_to, status_code=303) if redirect_to
                     else JSONResponse({"token": token, "user": user, "expires_at": expires}))
    if set_cookie:
        response.set_cookie(COOKIE, token, max_age=cfg.session_days * 86400, httponly=True, samesite="lax",
                            secure=_secure(cfg), path="/")
    return response


_PICTURES: dict[str, tuple[bytes, str]] = {}


def _picture(url: str) -> tuple[bytes, str] | None:
    """A Google profile picture (only Google's image hosts, at most 2 MB), kept in memory once fetched."""
    from urllib.parse import urlparse
    from urllib.request import Request as UrlRequest, urlopen

    host = urlparse(url).hostname or ""
    if not url.startswith("https://") or not (host == "googleusercontent.com" or host.endswith(".googleusercontent.com")):
        return None
    if url not in _PICTURES:
        try:
            with urlopen(UrlRequest(url, headers={"User-Agent": "Vixana"}), timeout=10) as resp:
                kind = resp.headers.get_content_type()
                body = resp.read(2_000_001)
        except OSError:
            return None
        if not kind.startswith("image/") or len(body) > 2_000_000:
            return None
        _PICTURES[url] = (body, kind)
    return _PICTURES[url]


def build_auth_router() -> APIRouter:
    router = APIRouter(prefix="/auth", tags=["auth"])

    @router.get("/config")
    def auth_config_view() -> dict[str, Any]:
        cfg = auth_config.load()
        return {"mode": cfg.mode, "google": cfg.google_ready, "browser_signin": cfg.web_ready,
                "dev_signin": cfg.mode == "dev", "client_ids": list(cfg.client_ids),
                "web_client_id": cfg.web_client_id, "restricted": bool(cfg.allowed_emails or cfg.allowed_domains)}

    @router.post("/google")
    def google_signin(payload: GoogleTokenPayload, request: Request) -> Any:
        cfg = auth_config.load()
        try:
            identity = verify_id_token(payload.id_token, cfg)
        except SignInError as exc:
            raise HTTPException(status_code=401, detail=str(exc)) from None
        return _session_response(identity, client=payload.client[:32], provider="google",
                                 set_cookie=payload.client in ("studio", "desktop"))

    @router.get("/google/start")
    def google_start(return_to: str = "/") -> Any:
        cfg = auth_config.load()
        if not cfg.web_ready:
            raise HTTPException(status_code=503, detail="Browser sign-in is not configured on this server "
                                "(VIXANA_GOOGLE_WEB_CLIENT_ID, _SECRET and VIXANA_PUBLIC_URL).")
        safe = return_to if return_to.startswith("/") and not return_to.startswith("//") else "/"
        state = secrets.token_urlsafe(24)
        verifier, challenge = pkce_pair()
        store().put_state(state, verifier, safe)
        return RedirectResponse(authorization_url(cfg, state, challenge), status_code=303)

    @router.get("/google/callback")
    def google_callback(state: str = "", code: str = "", error: str = "") -> Any:
        cfg = auth_config.load()
        pending = store().pop_state(state) if state else None
        if error or not code or pending is None:
            return RedirectResponse("/login?error=" + ("cancelled" if error else "expired"), status_code=303)
        try:
            identity = verify_id_token(exchange_code(cfg, code, pending["code_verifier"]), cfg)
        except SignInError as exc:
            from urllib.parse import quote
            return RedirectResponse("/login?error=" + quote(str(exc)), status_code=303)
        return _session_response(identity, client="browser", provider="google", set_cookie=True,
                                 redirect_to=pending["return_to"])

    @router.post("/dev")
    def dev_signin(request: Request, payload: DevPayload | None = None) -> Any:
        cfg = auth_config.load()
        if cfg.mode != "dev" or not _is_loopback(request):
            raise HTTPException(status_code=404, detail="Not found")
        payload = payload or DevPayload()
        identity = {"subject": "dev:" + payload.email.lower(), "email": payload.email,
                    "display_name": payload.display_name}
        return _session_response(identity, client="dev", provider="dev", set_cookie=True)

    @router.get("/me")
    def me(request: Request) -> dict[str, Any]:
        user = request.scope.get("state", {}).get("user")
        if user is None:
            raise HTTPException(status_code=401, detail="Sign in required")
        return {"user": user, "mode": auth_config.load().mode}

    @router.get("/picture")
    def picture(request: Request) -> Any:
        user = request.scope.get("state", {}).get("user")
        if user is None:
            raise HTTPException(status_code=401, detail="Sign in required")
        got = _picture(str(user.get("picture") or ""))
        if got is None:
            raise HTTPException(status_code=404, detail="No picture")
        body, media_type = got
        return Response(content=body, media_type=media_type, headers={"Cache-Control": "private, max-age=86400"})

    @router.post("/logout")
    def logout(request: Request) -> Any:
        token = _token_from_scope(request.scope)
        if token:
            store().revoke(token)
        response = JSONResponse({"ok": True})
        response.delete_cookie(COOKIE, path="/")
        return response

    @router.get("/users")
    def users(request: Request) -> list[dict[str, Any]]:
        user = request.scope.get("state", {}).get("user") or {}
        if not user.get("is_admin"):
            raise HTTPException(status_code=403, detail="Admins only")
        if not auth_config.load().enforced:
            return [LOCAL_USER]
        return store().list_users()

    return router


def install(app: Any) -> None:
    """Add the sign-in routes and the guard to the FastAPI app."""
    app.include_router(build_auth_router())
    app.add_middleware(AuthGuard)
