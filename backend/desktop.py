"""The desktop app's backend in the background: automations keep running when the window is closed.

- ``<VIXANA_HOME>/desktop.json`` holds the user's choices: ``keep_running`` (on by default: closing the window leaves
  this backend, and n8n with its active workflows, running) and ``start_at_login`` (start in the background when the
  user logs in, with no window).
- ``<VIXANA_HOME>/backend.json`` (mode 600) says which backend is running: pid, port, app version and a token. The
  desktop app reads it to reuse a running backend instead of starting a second one, and to stop an older one after an
  update (``POST /api/studio/desktop/shutdown`` with the token, from this computer only).
"""

from __future__ import annotations

import json
import os
import secrets
import signal
import sys
import threading
import time
from pathlib import Path
from typing import Any

from fastapi import APIRouter, HTTPException, Request

DEFAULTS = {"keep_running": True, "start_at_login": False}
TOKEN = secrets.token_urlsafe(32)
AUTOSTART_NAME = "vixana-background"


def home() -> Path:
    return Path(os.environ.get("VIXANA_HOME") or Path.home() / ".local" / "share" / "vixana")


def settings() -> dict[str, Any]:
    try:
        data = json.loads((home() / "desktop.json").read_text())
    except (OSError, ValueError):
        data = {}
    return {k: bool(data.get(k, v)) for k, v in DEFAULTS.items()}


def save_settings(patch: dict[str, Any]) -> dict[str, Any]:
    data = {**settings(), **{k: bool(v) for k, v in patch.items() if k in DEFAULTS}}
    home().mkdir(parents=True, exist_ok=True)
    (home() / "desktop.json").write_text(json.dumps(data, indent=2))
    if "start_at_login" in patch:
        set_autostart(data["start_at_login"])
    return data


def _write_private(path: Path, data: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w") as out:
        json.dump(data, out)


def announce(port: int) -> None:
    """Desktop backend: say which backend runs here, for the app to reuse or stop it."""
    if not os.environ.get("VIXANA_PARENT_PID"):
        return
    _write_private(home() / "backend.json", {"pid": os.getpid(), "port": port, "token": TOKEN,
                                             "version": os.environ.get("VIXANA_APP_VERSION", ""),
                                             "started": time.time()})


def forget() -> None:
    path = home() / "backend.json"
    try:
        if json.loads(path.read_text()).get("pid") == os.getpid():
            path.unlink()
    except (OSError, ValueError):
        pass


def stop_soon(delay: float = 0.5) -> None:
    """End this backend (and its process group: n8n, kernels, training) after the answer is sent."""
    def later() -> None:
        time.sleep(delay)
        forget()
        if os.name != "nt":
            try:
                os.killpg(os.getpgrp(), signal.SIGTERM)
            except OSError:
                pass
        os._exit(0)

    threading.Thread(target=later, name="vixana-stop", daemon=True).start()


# ------------------------------------------------------------------------------------------------ start at login
def _app_command() -> list[str] | None:
    exe = os.environ.get("VIXANA_APP_EXE")
    if not exe:
        return None
    # keep a chosen Python (VIXANA_PYTHON) for the login start too
    python = os.environ.get("VIXANA_PYTHON") if os.name != "nt" else None
    return [*(["env", f"VIXANA_PYTHON={python}"] if python else []), exe, "--background"]


def set_autostart(on: bool) -> None:
    cmd = _app_command()
    if sys.platform.startswith("linux"):
        folder = Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config") / "autostart"
        entry = folder / f"{AUTOSTART_NAME}.desktop"
        if not on or not cmd:
            entry.unlink(missing_ok=True)
            return
        folder.mkdir(parents=True, exist_ok=True)
        quoted = " ".join(f'"{c}"' if " " in c else c for c in cmd)
        entry.write_text("[Desktop Entry]\nType=Application\nName=Vixana (background)\n"
                         "Comment=Keeps Vixana's automations running\n"
                         f"Exec={quoted}\nX-GNOME-Autostart-enabled=true\nNoDisplay=true\n")
    elif os.name == "nt":
        import winreg  # type: ignore[import-not-found]

        key = winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software\Microsoft\Windows\CurrentVersion\Run", 0,
                             winreg.KEY_SET_VALUE)
        try:
            if on and cmd:
                winreg.SetValueEx(key, "Vixana", 0, winreg.REG_SZ, " ".join(f'"{c}"' if " " in c else c for c in cmd))
            else:
                try:
                    winreg.DeleteValue(key, "Vixana")
                except FileNotFoundError:
                    pass
        finally:
            winreg.CloseKey(key)


# ------------------------------------------------------------------------------------------------ API
def build_router() -> Any:
    import hmac

    router = APIRouter(prefix="/studio/desktop", tags=["desktop"])

    @router.get("/background")
    def get_background() -> dict[str, Any]:
        return {**settings(), "desktop": bool(os.environ.get("VIXANA_PARENT_PID")),
                "can_start_at_login": bool(_app_command()) and (sys.platform.startswith("linux") or os.name == "nt")}

    @router.put("/background")
    def put_background(payload: dict[str, Any]) -> dict[str, Any]:
        save_settings(payload)
        return get_background()

    @router.post("/shutdown")
    def shutdown(request: Request) -> dict[str, Any]:
        """The desktop app stopping an older backend after an update: its token, from this computer only."""
        host = request.client.host if request.client else ""
        given = request.headers.get("x-vixana-desktop-token", "")
        if host not in ("127.0.0.1", "::1", "localhost") or not given or not hmac.compare_digest(given, TOKEN):
            raise HTTPException(status_code=403, detail="not allowed")
        stop_soon()
        return {"stopping": True}

    return router
