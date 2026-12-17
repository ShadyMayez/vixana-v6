"""VS Code inside the desktop app: code-server, downloaded on first use, running only while it is used.

It is a terminal on this computer, so it is not reachable over the network: it listens on a private unix socket
(mode 600) and only Vixana's own address reaches it (``proxy.py``). Extensions come from Open VSX, among them
Claude Code and Codex; the user signs in to them with their own accounts. Linux and macOS (code-server has no unix
socket on Windows).

Layout of ``<VIXANA_HOME>/vscode``::

    app/          the official release (checked against its published SHA-256)
    data/         VS Code's own settings and state
    extensions/
    state.json    the folder last opened
"""

from __future__ import annotations

import atexit
import hashlib
import json
import os
import platform
import shutil
import subprocess
import sys
import tarfile
import tempfile
import threading
import time
from pathlib import Path
from typing import Any

import httpx

from backend.n8n.runtime import _die_with_parent

VERSION = "4.150.0"
SHA256 = {  # of the release archives, as published by GitHub
    "linux-amd64": "d3f85e164e984c41c763fe15583a3c12644849fa353f10a04c48e96a5a4ff210",
    "linux-arm64": "be3c30e6e4269081324c52347035f1cb50a9f2f7ff22ede7fe5a20a9a8894b59",
    "macos-amd64": "ffd5e99fd5a053b371c9307b1b93de45bfade8bc23d838400c6748af79a5f598",
    "macos-arm64": "5c2c2183b4d4f4e797d8335c5a3b530c1a0e7115aefaa8c8898240249ea792ac",
}
EXTENSIONS = ["Anthropic.claude-code", "openai.chatgpt"]
# Vixana's look and behaviour for the editor. Written once per version (so what the user changes later stays changed);
# the colours follow the app's theme (see ``apply_theme``). The palette is the app's: soft black frame, white panel.
SETTINGS_VERSION = 4
SETTINGS = {
    "workbench.startupEditor": "none",
    "workbench.tips.enabled": False,
    "workbench.welcomePage.walkthroughs.openOnInstall": False,
    "workbench.layoutControl.enabled": False,
    "workbench.secondarySideBar.defaultVisibility": "hidden",
    "workbench.editor.empty.hint": "hidden",
    "window.commandCenter": False,
    "window.menuBarVisibility": "compact",
    "window.restoreWindows": "none",
    "telemetry.telemetryLevel": "off",
    "update.showReleaseNotes": False,
    "extensions.ignoreRecommendations": True,
    "security.workspace.trust.enabled": False,  # the folder is the user's own, chosen in Vixana
    "chat.disableAIFeatures": True,  # the built-in Copilot chat; Vixana's agent sits beside the editor
    "editor.minimap.enabled": False,
    "editor.fontSize": 13,
    "editor.lineHeight": 1.65,
    "editor.fontFamily": "'Geist Mono', 'JetBrains Mono', 'Fira Code', Menlo, Consolas, monospace",
    "editor.cursorBlinking": "smooth",
    "editor.renderLineHighlight": "gutter",
    "editor.guides.bracketPairs": False,
    "editor.scrollbar.verticalScrollbarSize": 10,
    "terminal.integrated.fontSize": 12.5,
    "terminal.integrated.fontFamily": "'Geist Mono', Menlo, Consolas, monospace",
    "breadcrumbs.enabled": True,
    "explorer.confirmDelete": True,
    "files.autoSave": "afterDelay",
}
LIGHT = "Light Modern"  # VS Code 1.9x names (older builds called them "Default Light Modern" / "Default Dark Modern")
DARK = "Dark Modern"
LEGACY = {LIGHT: "Default Light Modern", DARK: "Default Dark Modern"}
PALETTE = {
    LIGHT: {
        "editor.background": "#ffffff", "sideBar.background": "#f5f5f4", "sideBar.border": "#e6e6e3",
        "activityBar.background": "#f0f0ee", "activityBar.border": "#e6e6e3", "activityBar.foreground": "#141414",
        "activityBar.inactiveForeground": "#8e8e8e", "activityBarBadge.background": "#141414",
        "titleBar.activeBackground": "#f5f5f4", "titleBar.border": "#e6e6e3",
        "tab.activeBackground": "#ffffff", "tab.inactiveBackground": "#f5f5f4", "tab.border": "#e6e6e3",
        "tab.activeBorderTop": "#141414", "editorGroupHeader.tabsBackground": "#f5f5f4",
        "statusBar.background": "#141414", "statusBar.foreground": "#e4e4e4", "statusBar.noFolderBackground": "#141414",
        "statusBar.debuggingBackground": "#141414", "statusBarItem.hoverBackground": "#2a2a2a",
        "panel.background": "#ffffff", "panel.border": "#e6e6e3", "terminal.background": "#ffffff",
        "list.activeSelectionBackground": "#141414", "list.activeSelectionForeground": "#ffffff",
        "list.hoverBackground": "#ececea", "list.inactiveSelectionBackground": "#e6e6e3",
        "button.background": "#141414", "button.foreground": "#ffffff", "button.hoverBackground": "#2a2a2a",
        "focusBorder": "#141414", "textLink.foreground": "#141414", "progressBar.background": "#141414",
        "editorCursor.foreground": "#141414", "editor.selectionBackground": "#14141422",
        "scrollbarSlider.background": "#14141422", "scrollbarSlider.hoverBackground": "#14141440",
    },
    DARK: {
        "editor.background": "#161616", "sideBar.background": "#121212", "sideBar.border": "#242424",
        "activityBar.background": "#0e0e0e", "activityBar.border": "#242424", "activityBar.foreground": "#ececec",
        "activityBar.inactiveForeground": "#6b6b6b", "activityBarBadge.background": "#ececec",
        "activityBarBadge.foreground": "#111111",
        "titleBar.activeBackground": "#0e0e0e", "titleBar.border": "#242424",
        "tab.activeBackground": "#161616", "tab.inactiveBackground": "#121212", "tab.border": "#242424",
        "tab.activeBorderTop": "#ececec", "editorGroupHeader.tabsBackground": "#121212",
        "statusBar.background": "#0e0e0e", "statusBar.foreground": "#a3a3a3", "statusBar.noFolderBackground": "#0e0e0e",
        "statusBar.debuggingBackground": "#0e0e0e", "statusBarItem.hoverBackground": "#242424",
        "panel.background": "#161616", "panel.border": "#242424", "terminal.background": "#161616",
        "list.activeSelectionBackground": "#ececec", "list.activeSelectionForeground": "#111111",
        "list.hoverBackground": "#1d1d1d", "list.inactiveSelectionBackground": "#262626",
        "button.background": "#ececec", "button.foreground": "#111111", "button.hoverBackground": "#ffffff",
        "focusBorder": "#a3a3a3", "textLink.foreground": "#ececec", "progressBar.background": "#ececec",
        "editorCursor.foreground": "#ececec", "editor.selectionBackground": "#ffffff22",
        "scrollbarSlider.background": "#ffffff22", "scrollbarSlider.hoverBackground": "#ffffff40",
    },
}


def target() -> str | None:
    system = {"linux": "linux", "darwin": "macos"}.get("linux" if sys.platform.startswith("linux") else sys.platform)
    arch = {"x86_64": "amd64", "amd64": "amd64", "aarch64": "arm64", "arm64": "arm64"}.get(platform.machine().lower())
    return f"{system}-{arch}" if system and arch else None


class VsCode:
    def __init__(self, home: Path, projects: Path | None = None) -> None:
        self.home = home
        self.projects = projects or Path.home() / "Vixana Projects"
        self.proc: subprocess.Popen | None = None
        self.socket: str | None = None
        self.job: dict[str, Any] | None = None
        self.error: str | None = None
        self.proxy_key = os.urandom(24).hex()  # the cookie of Vixana's own window
        self.bridge_socket: str | None = None
        self.before_start: Any = None  # set by main: plugs Vixana's tools into the project (backend/vscode/tools.py)
        self._lock = threading.Lock()

    @property
    def binary(self) -> Path:
        return self.home / "app" / "bin" / "code-server"

    def installed(self) -> bool:
        return self.binary.is_file() and not (self.job and self.job["status"] == "running")

    def running(self) -> bool:
        return self.proc is not None and self.proc.poll() is None

    def folder(self) -> Path:
        try:
            saved = Path(json.loads((self.home / "state.json").read_text())["folder"])
            if saved.is_dir():
                return saved
        except (OSError, ValueError, KeyError, TypeError):
            pass
        return self.projects

    def status(self) -> dict[str, Any]:
        return {"supported": target() in SHA256, "installed": self.installed(), "running": self.running(),
                "version": VERSION, "folder": str(self.folder()), "job": self.job, "error": self.error}

    # ---------------------------------------------------------------------------------------- install
    def install(self) -> dict[str, Any]:
        with self._lock:
            if self.job and self.job["status"] == "running":
                return self.job
            if target() not in SHA256:
                raise RuntimeError("VS Code inside Vixana is available on Linux and macOS")
            self.job = {"status": "running", "lines": []}
            threading.Thread(target=self._install, args=(self.job,), daemon=True, name="vscode-install").start()
            return self.job

    def _say(self, job: dict[str, Any], text: str) -> None:
        job["lines"] = [*job["lines"], text.rstrip()][-200:]

    def _install(self, job: dict[str, Any]) -> None:
        try:
            self.home.mkdir(parents=True, exist_ok=True)
            if not self.binary.is_file():
                self._download(job)
            for ext in EXTENSIONS:
                self._say(job, f"Adding the extension {ext} (from Open VSX)")
                done = subprocess.run([str(self.binary), *self._dirs(), "--install-extension", ext],
                                      capture_output=True, text=True, timeout=900, env=self.env())
                if done.returncode != 0:  # VS Code still works; the extension can be added from its own panel
                    self._say(job, f"{ext} was not added: {(done.stderr or done.stdout).strip()[-200:]}")
            self.ensure_bridge()
            job["status"] = "ok"
        except Exception as exc:  # noqa: BLE001 - shown in the app
            self._say(job, str(exc))
            job["status"] = "error"

    def ensure_bridge(self) -> None:
        """Install Vixana's small bridge extension (backend/vscode/bridge.py) once per version."""
        from . import bridge

        marker = self.home / "data" / "vixana-bridge-version"
        try:
            if marker.read_text().strip() == bridge.VERSION and list((self.home / "extensions").glob(f"{bridge.ID}-*")):
                return
        except OSError:
            pass
        vsix = bridge.build_vsix(self.home / "bridge.vsix")
        done = subprocess.run([str(self.binary), *self._dirs(), "--install-extension", str(vsix), "--force"],
                              capture_output=True, text=True, timeout=300, env=self.env())
        if done.returncode == 0:
            marker.parent.mkdir(parents=True, exist_ok=True)
            marker.write_text(bridge.VERSION)
        else:
            self.error = f"The agent bridge was not added: {(done.stderr or done.stdout).strip()[-200:]}"

    def command(self, agent: str) -> bool:
        """Open an agent's own panel in the editor (``claude-code`` or ``codex``). False when it cannot be reached."""
        from . import bridge

        if not self.bridge_socket or not Path(self.bridge_socket).exists():
            return False
        done = False
        with httpx.Client(transport=httpx.HTTPTransport(uds=self.bridge_socket), timeout=15) as client:
            for command in bridge.COMMANDS.get(agent, []):
                done = client.post("http://localhost/", json={"command": command}).status_code == 200
        return done

    def agents(self) -> dict[str, bool]:
        """Which agents' panels are in the editor."""
        if not self.bridge_socket or not Path(self.bridge_socket).exists():
            return {}
        try:
            with httpx.Client(transport=httpx.HTTPTransport(uds=self.bridge_socket), timeout=3) as client:
                return dict(client.get("http://localhost/").json().get("agents") or {})
        except (httpx.HTTPError, ValueError):
            return {}

    def _download(self, job: dict[str, Any]) -> None:
        kind = target()
        name = f"code-server-{VERSION}-{kind}"
        url = f"https://github.com/coder/code-server/releases/download/v{VERSION}/{name}.tar.gz"
        self._say(job, f"Downloading VS Code (code-server {VERSION}, about 220 MB)")
        with tempfile.TemporaryDirectory(prefix="download-", dir=self.home) as tmp:
            archive = Path(tmp) / "code-server.tar.gz"
            digest, got, shown = hashlib.sha256(), 0, 0
            with httpx.stream("GET", url, follow_redirects=True, timeout=120) as r, archive.open("wb") as out:
                r.raise_for_status()
                for chunk in r.iter_bytes(1 << 20):
                    out.write(chunk)
                    digest.update(chunk)
                    got += len(chunk)
                    if got - shown >= 25 << 20:
                        shown = got
                        self._say(job, f"{got >> 20} MB")
            if digest.hexdigest() != SHA256[kind]:
                raise RuntimeError("the download does not match the release's checksum; not installed")
            self._say(job, "Unpacking")
            with tarfile.open(archive) as tar:
                tar.extractall(tmp, filter="data")
            shutil.rmtree(self.home / "app", ignore_errors=True)
            (Path(tmp) / name).rename(self.home / "app")

    # ---------------------------------------------------------------------------------------- run
    def _dirs(self) -> list[str]:
        return ["--user-data-dir", str(self.home / "data"), "--extensions-dir", str(self.home / "extensions")]

    def env(self) -> dict[str, str]:
        """The user's environment (their agents sign in as them), without Vixana's own settings and secrets."""
        return {k: v for k, v in os.environ.items()
                if not k.startswith(("VIXANA_", "VSCODE_", "N8N_")) and k not in ("ELECTRON_RUN_AS_NODE", "PORT")}

    def _settings(self, theme: str = "") -> None:
        """Vixana's look and behaviour, written once per version; the colour theme follows the app's (light or dark)."""
        path = self.home / "data" / "User" / "settings.json"
        marker = self.home / "data" / "vixana-settings-version"
        try:
            current = json.loads(path.read_text()) if path.exists() else {}
            if not isinstance(current, dict):
                current = {}
        except (OSError, ValueError):  # the user's file has comments or is mid-edit: leave it alone
            return
        changed = False
        try:
            applied = int(marker.read_text().strip())
        except (OSError, ValueError):
            applied = 0
        if applied < SETTINGS_VERSION:
            current.update(SETTINGS)
            current["workbench.colorCustomizations"] = {
                **{f"[{name}]": colors for name, colors in PALETTE.items()},
                **{f"[{LEGACY[name]}]": colors for name, colors in PALETTE.items()}}
            changed = True
        if theme in ("light", "dark"):
            name = DARK if theme == "dark" else LIGHT
            if current.get("workbench.colorTheme") != name:
                current["workbench.colorTheme"] = name
                changed = True
        if changed:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(json.dumps(current, indent=2))
            marker.write_text(str(SETTINGS_VERSION))

    def start(self, folder: str = "", theme: str = "") -> None:
        with self._lock:
            if not self.installed():
                raise RuntimeError("VS Code is not installed yet")
            chosen = Path(folder).expanduser() if folder else self.folder()
            if chosen == self.projects:
                chosen.mkdir(parents=True, exist_ok=True)
            if not chosen.is_dir():
                raise RuntimeError(f"no such folder: {chosen}")
            chosen = chosen.resolve()
            (self.home / "state.json").write_text(json.dumps({"folder": str(chosen)}))
            self.error = None
            if self.before_start is not None:
                try:
                    self.before_start(chosen)
                except Exception as exc:  # noqa: BLE001 - VS Code still opens
                    self.error = f"Vixana's tools could not be added to the project: {exc}"
            self._settings(theme)
            try:
                self.ensure_bridge()
            except Exception as exc:  # noqa: BLE001 - the editor still works; only the agent buttons need it
                self.error = f"The agent bridge was not added: {exc}"
            if self.running():
                return
            # a socket path must be short (108 bytes), so it is not under VIXANA_HOME
            run = Path(tempfile.mkdtemp(prefix="vixana-code-", dir=os.environ.get("XDG_RUNTIME_DIR") or None))
            sock = str(run / "s")
            self.bridge_socket = str(run / "b")
            argv = [str(self.binary), "--socket", sock, "--socket-mode", "600", "--auth", "none",
                    "--disable-telemetry", "--disable-update-check", *self._dirs(), str(chosen)]
            ready = threading.Event()

            def run_it() -> None:  # this thread stays: on Linux the child stops when its starting thread ends
                log = (self.home / "vscode.log").open("w")
                try:
                    self.proc = proc = subprocess.Popen(
                        argv, stdout=log, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL,
                        env={**self.env(), "VX_BRIDGE_SOCKET": self.bridge_socket or ""},
                        preexec_fn=_die_with_parent if sys.platform.startswith("linux") else None)
                finally:
                    ready.set()
                    log.close()
                proc.wait()
                shutil.rmtree(run, ignore_errors=True)

            threading.Thread(target=run_it, daemon=True, name="vscode").start()
            ready.wait(30)
            atexit.register(self.stop)
            self.socket = sock
            deadline = time.time() + 60
            with httpx.Client(transport=httpx.HTTPTransport(uds=sock), timeout=2) as client:
                while time.time() < deadline and self.running():
                    try:
                        if client.get("http://localhost/healthz").status_code == 200:
                            return
                    except httpx.HTTPError:
                        pass
                    time.sleep(0.3)
            self.stop()
            raise RuntimeError(f"VS Code did not start; see {self.home / 'vscode.log'}")

    def stop(self) -> None:
        proc, self.proc = self.proc, None
        if proc is None or proc.poll() is not None:
            return
        proc.terminate()
        try:
            proc.wait(10)
        except subprocess.TimeoutExpired:
            proc.kill()
