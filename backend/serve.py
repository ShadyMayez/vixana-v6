"""Production entry point: the Studio (built web app) and the API on one origin.

    python -m backend.serve --host 0.0.0.0 --port 8765

- ``/api/*``  the backend (``backend.main:app``), behind the sign-in guard;
- ``/*``      the Studio build (``VIXANA_STUDIO_DIST``, default ``vixana/dist``); unknown paths get ``index.html`` so
              the Studio's own routes (``/automl/…``) work on reload;
- ``/healthz`` a cheap liveness check for Docker and the desktop app (no Ollama call, no sign-in).

The Docker image and the desktop app both run this. Sign-in is configured by ``VIXANA_AUTH_MODE`` and friends
(``backend/auth/config.py``).
"""

from __future__ import annotations

import argparse
import os
from pathlib import Path

from backend.compat import use_windows_stand_ins

use_windows_stand_ins()  # before the engines are imported (they need `resource`, which Windows lacks)

from starlette.applications import Starlette
from starlette.exceptions import HTTPException as StarletteHTTPException
from starlette.middleware import Middleware
from starlette.responses import FileResponse, JSONResponse, Response
from starlette.routing import Mount, Route
from starlette.staticfiles import StaticFiles
from starlette.types import Scope

REPO_ROOT = Path(__file__).resolve().parents[1]
SECURITY_HEADERS = {
    "x-content-type-options": "nosniff",
    "referrer-policy": "strict-origin-when-cross-origin",
    "x-frame-options": "SAMEORIGIN",
}


class SecurityHeaders:
    """Adds ``SECURITY_HEADERS`` to every HTTP response that does not set them (plain ASGI, any Starlette)."""

    def __init__(self, app: object) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: object, send: object) -> None:
        if scope["type"] != "http":
            return await self.app(scope, receive, send)  # type: ignore[operator]

        async def send_with_headers(message: dict) -> None:
            if message["type"] == "http.response.start":
                present = {k.lower() for k, _ in message.get("headers", [])}
                extra = [(k.encode(), v.encode()) for k, v in SECURITY_HEADERS.items() if k.encode() not in present]
                message = {**message, "headers": list(message.get("headers", [])) + extra}
            await send(message)  # type: ignore[operator]

        return await self.app(scope, receive, send_with_headers)  # type: ignore[operator]


class SpaFiles(StaticFiles):
    """Static files with an ``index.html`` fallback for client-side routes."""

    async def get_response(self, path: str, scope: Scope) -> Response:
        page = path in ("", ".", "index.html")
        try:
            response = await super().get_response(path, scope)
        except StarletteHTTPException as exc:
            if exc.status_code != 404 or path.startswith("api/"):
                raise
            response = await super().get_response("index.html", scope)
            page = True  # a Studio route (it may end in .ipynb): the page itself
        if page or not Path(path).suffix:
            # the page must be checked on every load, so an update shows at once; its assets are content-hashed
            response.headers["cache-control"] = "no-cache"
        return response


def studio_dist() -> Path:
    return Path(os.environ.get("VIXANA_STUDIO_DIST") or REPO_ROOT / "vixana" / "dist")


async def healthz(_request: object) -> JSONResponse:
    from .auth import load

    return JSONResponse({"ok": True, "auth_mode": load().mode, "studio": (studio_dist() / "index.html").exists()})


def build_app() -> Starlette:
    from contextlib import asynccontextmanager

    from .main import app as api

    @asynccontextmanager
    async def lifespan(_app: Starlette):  # type: ignore[no-untyped-def]
        # A mounted app gets no startup or shutdown events of its own: run the API's (its startup and shutdown
        # handlers: the automation scheduler, stopping notebook kernels) inside this app's lifespan.
        async with api.router.lifespan_context(api):
            yield

    from .main import N8N, VSCODE
    from .n8n.proxy import N8nProxy
    from .vscode.proxy import VsCodeProxy

    # /n8n: the local n8n (desktop app), served on this origin with Vixana's stylesheet added
    routes = [Route("/healthz", healthz), Mount("/api", app=api), Mount("/n8n", app=N8nProxy(N8N, theme=studio_dist() / "n8n-theme.css")),
              Mount("/vscode", app=VsCodeProxy(VSCODE))]  # VS Code (desktop app), with its WebSockets
    dist = studio_dist()
    if (dist / "index.html").exists():
        routes.append(Mount("/", app=SpaFiles(directory=dist, html=True)))
    else:
        async def no_studio(_request: object) -> JSONResponse:
            return JSONResponse({"detail": f"Studio build not found at {dist}; run `npm run build` in vixana/"},
                                status_code=503)
        routes.append(Route("/", no_studio))
    return Starlette(routes=routes, middleware=[Middleware(SecurityHeaders)], lifespan=lifespan)


def watch_parent() -> None:
    """Desktop app: stop this backend (and what it started) if the app that launched it goes away, even when the
    app was killed and could not stop us itself. The app passes its PID in ``VIXANA_PARENT_PID``."""
    raw = os.environ.get("VIXANA_PARENT_PID")
    if not raw:
        return
    import signal
    import threading
    import time

    parent = int(raw)

    def alive() -> bool:
        try:
            import psutil

            return psutil.pid_exists(parent) and os.getppid() == parent if os.name != "nt" else psutil.pid_exists(parent)
        except ModuleNotFoundError:
            return os.getppid() == parent

    def loop() -> None:
        while alive():
            time.sleep(2.0)
        from .desktop import settings

        if settings()["keep_running"]:
            # the window was closed: keep running in the background, so active automations go on (backend/desktop.py)
            print("Vixana window closed: the backend keeps running in the background for automations", flush=True)
            return
        if os.name != "nt":
            try:
                os.killpg(os.getpgrp(), signal.SIGTERM)
            except OSError:
                pass
        os._exit(0)

    threading.Thread(target=loop, name="vixana-parent-watch", daemon=True).start()


def quiet_engine_warnings() -> None:
    """The frozen engine passes LightGBM's ``eval_set``, which LightGBM 4.7 deprecates. It warns on every fit and
    filled the desktop log. Hide only that message; the engine itself is unchanged."""
    import warnings

    warnings.filterwarnings("ignore", message=r"The argument 'eval_set' is deprecated", category=FutureWarning)


def main() -> None:
    os.environ.setdefault("MLFLOW_DISABLE_AGENT_HINT", "1")  # MLflow 3 prints a hint for coding agents into the log
    ap = argparse.ArgumentParser(description="Serve the Vixana Studio and API")
    ap.add_argument("--host", default=os.environ.get("VIXANA_HOST", "127.0.0.1"))
    ap.add_argument("--port", type=int, default=int(os.environ.get("VIXANA_PORT", "8765")))
    ap.add_argument("--log-level", default="info")
    a = ap.parse_args()
    os.environ["VIXANA_SELF_URL"] = f"http://127.0.0.1:{a.port}"  # what local helpers (n8n) call back on
    import atexit

    from .desktop import announce, forget

    announce(a.port)  # desktop: which backend runs here, so the app can reuse it (backend/desktop.py)
    atexit.register(forget)
    quiet_engine_warnings()
    watch_parent()
    import uvicorn

    uvicorn.run(build_app(), host=a.host, port=a.port, log_level=a.log_level, proxy_headers=True,
                forwarded_allow_ips=os.environ.get("VIXANA_FORWARDED_ALLOW_IPS", "127.0.0.1"))


if __name__ == "__main__":
    main()
