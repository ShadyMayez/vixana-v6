"""Real n8n inside the desktop app: installed on demand from npm, run as a child process, signed in for the user.

Vixana's installers do not contain n8n (its licence, the Sustainable Use License, allows free non-commercial
distribution only): the user presses *Install n8n*, and the official ``n8n`` package is installed from npm into
``<VIXANA_HOME>/n8n``, with the official Node.js build when this computer has no Node 24. n8n is not changed: Vixana
adds its own nodes (``N8N_CUSTOM_EXTENSIONS``) and a stylesheet (see ``proxy.py``). Plan:
``docs/architecture/AUTOMATIONS_N8N.md``.

Layout of ``<VIXANA_HOME>/n8n``::

    node/         the Node.js build, when the system has none (>= 24)
    app/          package.json + node_modules/n8n (the pinned version)
    data/.n8n/    n8n's own data (N8N_USER_FOLDER): its database, credentials, encryption key
    owner.json    the local owner account Vixana created (mode 600); the user never types it
"""

from __future__ import annotations

import asyncio
import atexit
import hashlib
import json
import os
import platform
import re
import secrets
import shutil
import socket
import subprocess
import sys
import tarfile
import threading
import time
import uuid
import zipfile
from pathlib import Path
from typing import Any

import httpx

N8N_VERSION = "2.49.9"
NODE_VERSION = "24.16.0"  # official build used when the system has no Node >= 24
NODE_MAJOR = 24
BASE_PATH = "/n8n"  # where Vixana serves n8n (the proxy); n8n is told so with N8N_PATH
WINDOWS = os.name == "nt"
ANSI = re.compile(r"\x1b\[[0-9;?]*[A-Za-z]")
OWNER_EMAIL = "owner@vixana.local"


def _node_platform() -> tuple[str, str]:
    """(archive name, folder name) of the official Node build for this computer."""
    machine = platform.machine().lower()
    arch = {"x86_64": "x64", "amd64": "x64", "aarch64": "arm64", "arm64": "arm64"}.get(machine, machine)
    if WINDOWS:
        name = f"node-v{NODE_VERSION}-win-{arch}"
        return f"{name}.zip", name
    system = "darwin" if sys.platform == "darwin" else "linux"
    name = f"node-v{NODE_VERSION}-{system}-{arch}"
    return f"{name}.tar.xz" if system == "linux" else f"{name}.tar.gz", name


class Job:
    """An install in progress: its output lines and status (running | ok | error | cancelled)."""

    def __init__(self, action: str) -> None:
        self.id = uuid.uuid4().hex[:10]
        self.action = action
        self.lines: list[str] = []
        self.status = "running"
        self.proc: asyncio.subprocess.Process | None = None
        self.task: asyncio.Task | None = None

    def say(self, text: str) -> None:
        for line in ANSI.sub("", text).replace("\r", "\n").splitlines():
            if line.strip():
                self.lines.append(line.rstrip())
        del self.lines[:-400]

    def view(self) -> dict[str, Any]:
        return {"id": self.id, "action": self.action, "status": self.status, "lines": self.lines[-200:]}

    async def cancel(self) -> None:
        if self.proc is not None and self.proc.returncode is None:
            self.proc.terminate()
        if self.task is not None and not self.task.done():
            self.task.cancel()
        if self.status == "running":
            self.status = "cancelled"


class N8n:
    """Install, start, stop and sign in to the local n8n."""

    def __init__(self, home: Path, *, extensions: Path | None = None, backend_url: str = "",
                 log_dir: Path | None = None) -> None:
        self.home = home
        self.extensions = extensions
        # Vixana's own address (serve.py sets VIXANA_SELF_URL), so n8n can start before any request comes in
        self.backend_url = backend_url or os.environ.get("VIXANA_SELF_URL", "")
        self.library: Any = None  # backend.library.store.Library, set by main: the bridge and MCP read it
        self.bridge_token = secrets.token_urlsafe(32)  # n8n's assistant -> Vixana's model bridge
        self.mcp_key = secrets.token_urlsafe(24)  # n8n's assistant -> Vixana's tools
        from .sandbox import LocalSandboxes

        # the code sandbox n8n's workflow builder needs, run by Vixana (bubblewrap on Linux): backend/n8n/sandbox.py
        self.sandboxes = LocalSandboxes(home / "sandboxes", lambda: self.node().parent if self.node() else None)
        self.log_dir = log_dir or home
        self.node_token = secrets.token_urlsafe(32)  # Vixana's nodes inside n8n call back with this
        # the Vixana user n8n works for (the nodes, the assistant): remembered, since n8n may start before the
        # user opens Automations; n8n's single account carries their name
        saved = _read_json(home / "user.json")
        self.user = str(saved.get("id") or "local")
        self.owner_name = str(saved.get("name") or "Vixana")
        self.proxy_key = secrets.token_urlsafe(32)  # the browser cookie that lets the app's own window reach /n8n
        self.proc: subprocess.Popen | None = None
        self.port: int | None = None
        self.broker_port: int | None = None
        self.job: Job | None = None
        self._lock = threading.Lock()
        self._starting = False
        self.last_error: str | None = None

    # ---------------------------------------------------------------------------------------- paths
    @property
    def app_dir(self) -> Path:
        return self.home / "app"

    @property
    def data_dir(self) -> Path:
        return self.home / "data"

    @property
    def entry(self) -> Path:
        return self.app_dir / "node_modules" / "n8n" / "bin" / "n8n"

    def node(self) -> Path | None:
        """Node >= 24: our own build first (a known version), then the system's."""
        own = self.home / "node" / ("node.exe" if WINDOWS else "bin/node")
        if own.is_file():
            return own
        found = shutil.which("node")
        if found and _node_major(found) >= NODE_MAJOR:
            return Path(found)
        return None

    def npm_argv(self) -> list[str] | None:
        node = self.node()
        if node is None:
            return None
        base = node.parent if WINDOWS else node.parent.parent
        cli = base / ("node_modules/npm/bin/npm-cli.js" if WINDOWS else "lib/node_modules/npm/bin/npm-cli.js")
        return [str(node), str(cli)] if cli.is_file() else None

    def installed_version(self) -> str | None:
        try:
            return json.loads((self.app_dir / "node_modules" / "n8n" / "package.json").read_text())["version"]
        except (OSError, ValueError, KeyError):
            return None

    def stored_workflows(self) -> list[dict[str, Any]]:
        """Every workflow in n8n's own database (read-only), also while n8n is stopped: what the Data section lists."""
        import sqlite3

        db = self.data_dir / ".n8n" / "database.sqlite"
        if not db.is_file():
            return []
        try:
            con = sqlite3.connect(f"file:{db}?mode=ro", uri=True, timeout=5)
        except sqlite3.Error:
            return []
        try:
            try:
                rows = con.execute("SELECT id, name, active, createdAt, updatedAt, nodes FROM workflow_entity "
                                   "WHERE COALESCE(isArchived, 0) = 0 ORDER BY updatedAt DESC").fetchall()
            except sqlite3.OperationalError:  # an n8n without archiving
                rows = con.execute("SELECT id, name, active, createdAt, updatedAt, nodes FROM workflow_entity "
                                   "ORDER BY updatedAt DESC").fetchall()
        except sqlite3.Error:
            return []
        finally:
            con.close()
        out = []
        for wid, name, active, created, updated, nodes in rows:
            try:
                count = len(json.loads(nodes or "[]"))
            except ValueError:
                count = 0
            out.append({"id": wid, "name": name, "active": bool(active), "created": created, "updated": updated,
                        "nodes": count})
        return out

    # ---------------------------------------------------------------------------------------- status
    def running(self) -> bool:
        return self.proc is not None and self.proc.poll() is None

    def status(self) -> dict[str, Any]:
        node = self.node()
        version = self.installed_version()
        return {
            "installed": bool(version and self.entry.is_file() and node)
                         and not (self.job is not None and self.job.status == "running"),
            "version": version, "wanted": N8N_VERSION, "node": str(node) if node else None,
            "running": self.running(), "starting": self._starting, "path": BASE_PATH + "/",
            "job": self.job.view() if self.job else None, "error": self.last_error,
            "sandbox": self.sandboxes.status(),
            "home": str(self.home),
        }

    # ---------------------------------------------------------------------------------------- install
    def install(self) -> Job:
        if self.job is not None and self.job.status == "running":
            return self.job
        job = Job("install")
        self.job = job
        job.task = asyncio.get_running_loop().create_task(self._install(job))
        return job

    async def _install(self, job: Job) -> None:
        try:
            self.home.mkdir(parents=True, exist_ok=True)
            if self.node() is None:
                await asyncio.to_thread(self._get_node, job)
            npm = self.npm_argv()
            if npm is None:
                raise RuntimeError("npm was not found next to Node.js")
            self.app_dir.mkdir(parents=True, exist_ok=True)
            pkg = self.app_dir / "package.json"
            if not pkg.exists():
                pkg.write_text(json.dumps({"name": "vixana-n8n", "private": True}, indent=2))
            argv = [*npm, "install", "--no-audit", "--no-fund", "--omit=dev", "--loglevel=http",
                    f"n8n@{N8N_VERSION}"]
            job.say(f"Installing n8n {N8N_VERSION} from npm (the official package). This takes a few minutes.")
            job.say("$ npm " + " ".join(argv[2:]))
            env = {**os.environ, "PATH": os.pathsep.join([str(Path(npm[0]).parent), os.environ.get("PATH", "")])}
            job.proc = await asyncio.create_subprocess_exec(*argv, cwd=str(self.app_dir), env=env,
                                                            stdin=asyncio.subprocess.DEVNULL,
                                                            stdout=asyncio.subprocess.PIPE,
                                                            stderr=asyncio.subprocess.STDOUT)
            assert job.proc.stdout is not None
            while chunk := await job.proc.stdout.read(4096):
                job.say(chunk.decode(errors="replace"))
            code = await job.proc.wait()
            if job.status != "running":
                return
            if code != 0 or not self.entry.is_file():
                raise RuntimeError(f"npm stopped with code {code}")
            job.say(f"n8n {self.installed_version()} is installed.")
            job.status = "ok"
        except asyncio.CancelledError:
            job.status = "cancelled"
        except Exception as exc:  # noqa: BLE001 - shown in the app
            job.say(f"Install failed: {exc}")
            job.status = "error"

    def _get_node(self, job: Job) -> None:
        """Download the official Node.js build, check it against nodejs.org's SHA-256 list, unpack it."""
        archive, folder = _node_platform()
        base = f"https://nodejs.org/dist/v{NODE_VERSION}"
        job.say(f"This computer has no Node.js {NODE_MAJOR}; getting the official build {NODE_VERSION}.")
        with httpx.Client(timeout=60, follow_redirects=True) as client:
            sums = client.get(f"{base}/SHASUMS256.txt").raise_for_status().text
            wanted = next((line.split()[0] for line in sums.splitlines() if line.endswith(" " + archive)), None)
            if not wanted:
                raise RuntimeError(f"{archive} is not in nodejs.org's list")
            target = self.home / archive
            digest = hashlib.sha256()
            with client.stream("GET", f"{base}/{archive}") as resp, open(target, "wb") as out:
                resp.raise_for_status()
                for block in resp.iter_bytes(1 << 20):
                    digest.update(block)
                    out.write(block)
        if digest.hexdigest() != wanted:
            target.unlink(missing_ok=True)
            raise RuntimeError("the Node.js download does not match its published SHA-256; not used")
        job.say("Checked against nodejs.org's SHA-256 list. Unpacking.")
        unpack = self.home / "node.tmp"
        shutil.rmtree(unpack, ignore_errors=True)
        if archive.endswith(".zip"):
            with zipfile.ZipFile(target) as z:
                z.extractall(unpack)
        else:
            with tarfile.open(target) as t:
                t.extractall(unpack, filter="data")
        shutil.rmtree(self.home / "node", ignore_errors=True)
        (unpack / folder).rename(self.home / "node")
        shutil.rmtree(unpack, ignore_errors=True)
        target.unlink(missing_ok=True)

    # ---------------------------------------------------------------------------------------- run
    def env(self) -> dict[str, str]:
        node = self.node()
        env = {k: v for k, v in os.environ.items() if not k.startswith(("N8N_", "VIXANA_"))}
        env.update({
            "PATH": os.pathsep.join([str(node.parent) if node else "", env.get("PATH", "")]),
            "N8N_USER_FOLDER": str(self.data_dir),
            "N8N_LISTEN_ADDRESS": "127.0.0.1",
            "N8N_PORT": str(self.port),
            "N8N_RUNNERS_BROKER_PORT": str(self.broker_port),  # its task runners' port: free, not the fixed 5679
            "N8N_PROTOCOL": "http",
            "N8N_PATH": BASE_PATH + "/",
            "N8N_EDITOR_BASE_URL": f"{self.backend_url}{BASE_PATH}/" if self.backend_url else "",
            "WEBHOOK_URL": f"{self.backend_url}{BASE_PATH}/" if self.backend_url else "",
            "N8N_PUSH_BACKEND": "sse",  # plain HTTP through Vixana's proxy, no websocket
            "N8N_SECURE_COOKIE": "false",  # served on http://127.0.0.1 by the desktop app
            "N8N_DIAGNOSTICS_ENABLED": "false",
            "N8N_VERSION_NOTIFICATIONS_ENABLED": "false",
            "N8N_PERSONALIZATION_ENABLED": "false",
            "N8N_HIRING_BANNER_ENABLED": "false",
            "N8N_TEMPLATES_ENABLED": "true",
            "N8N_RUNNERS_ENABLED": "true",
            "N8N_ENFORCE_SETTINGS_FILE_PERMISSIONS": "true",
            "N8N_PUBLIC_API_DISABLED": "false",
            "N8N_COMMUNITY_PACKAGES_ALLOW_TOOL_USAGE": "true",  # Vixana nodes as AI Agent tools
            "DB_SQLITE_POOL_SIZE": "2",
            # lighter: no Python code runner (not installed; n8n kept retrying it), a capped JS runner, a small history
            "N8N_PYTHON_ENABLED": "false",
            "N8N_RUNNERS_MAX_OLD_SPACE_SIZE": "256",
            "EXECUTIONS_DATA_PRUNE": "true",
            "EXECUTIONS_DATA_MAX_AGE": "336",  # hours: two weeks of runs
            "EXECUTIONS_DATA_PRUNE_MAX_COUNT": "5000",
            "GENERIC_TIMEZONE": _timezone(),
            # the nodes call Vixana directly: 127.0.0.1, since "localhost" may resolve to IPv6 (::1) inside Node
            "VIXANA_BACKEND_URL": self.internal_url,
            # one assistant: n8n's own, running on the agent the user picked in Vixana (backend/assistant/bridge.py)
            # and knowing Vixana's models and data (its tools at /n8n/mcp). Set here, so n8n's screen shows them locked.
            "N8N_INSTANCE_AI_ENABLED": "true",
            "N8N_INSTANCE_AI_MODEL": "openai/vixana",
            "N8N_INSTANCE_AI_MODEL_URL": f"{self.internal_url}/api/studio/n8n/bridge/v1",
            "N8N_INSTANCE_AI_MODEL_API_KEY": self.bridge_token,
            "N8N_INSTANCE_AI_MCP_SERVERS": f"vixana={self.internal_url}/api/studio/n8n/mcp/{self.mcp_key}",
            "N8N_INSTANCE_AI_SANDBOX_ENABLED": "true",
            "N8N_INSTANCE_AI_SANDBOX_PROVIDER": "n8n-sandbox",
            "N8N_SANDBOX_SERVICE_URL": f"{self.internal_url}/api/studio/n8n/sandbox",
            "N8N_SANDBOX_SERVICE_API_KEY": self.sandboxes.key,
            "VIXANA_NODE_TOKEN": self.node_token,
        })
        if self.extensions and self.extensions.is_dir():
            env["N8N_CUSTOM_EXTENSIONS"] = str(self.extensions)
        return {k: v for k, v in env.items() if v != ""}

    def start(self) -> None:
        """Start n8n (in the background) when it is installed and not running."""
        with self._lock:
            if self.running() or self._starting:
                return
            if not self.status()["installed"]:
                raise RuntimeError("n8n is not installed")
            self._starting = True
            self.last_error = None
        threading.Thread(target=self._start, name="n8n-start", daemon=True).start()

    def _start(self) -> None:
        try:
            self.port = _free_port()
            self.broker_port = _free_port()
            self.data_dir.mkdir(parents=True, exist_ok=True)
            self.log_dir.mkdir(parents=True, exist_ok=True)
            log = open(self.log_dir / "n8n.log", "ab")  # noqa: SIM115 - the child keeps it
            node = self.node()
            assert node is not None
            flags = subprocess.CREATE_NEW_PROCESS_GROUP if WINDOWS else 0
            self.proc = subprocess.Popen([str(node), str(self.entry), "start"], cwd=str(self.data_dir),
                                         env=self.env(), stdout=log, stderr=subprocess.STDOUT,
                                         stdin=subprocess.DEVNULL, creationflags=flags,
                                         preexec_fn=_die_with_parent if sys.platform.startswith("linux") else None)
            atexit.register(self.stop)
            deadline = time.time() + 300
            while time.time() < deadline:
                if self.proc.poll() is not None:
                    raise RuntimeError(f"n8n stopped while starting (code {self.proc.returncode}); "
                                       f"see {self.log_dir / 'n8n.log'}")
                try:
                    # /healthz/readiness: up and its database migrated (the first start migrates for a while)
                    if _ready(f"{self.url}/healthz/readiness"):
                        break
                except httpx.HTTPError:
                    pass
                time.sleep(0.7)
            else:
                raise RuntimeError("n8n did not get ready within 5 minutes")
            self.ensure_owner()
        except Exception as exc:  # noqa: BLE001 - shown in the app
            self.last_error = str(exc)
            self.stop()
            return
        finally:
            self._starting = False
        # This thread started n8n, and on Linux n8n is told to stop when the thread that started it ends
        # (PR_SET_PDEATHSIG): so it stays, waiting, for as long as n8n runs.
        proc = self.proc
        if proc is not None:
            code = proc.wait()
            if self.proc is proc and code not in (0, -15):
                self.last_error = f"n8n stopped (code {code}); see {self.log_dir / 'n8n.log'}"
                self.proc = None

    @property
    def internal_url(self) -> str:
        """Vixana's address for n8n to call: 127.0.0.1, since "localhost" may resolve to IPv6 (::1) inside Node."""
        return self.backend_url.replace("://localhost", "://127.0.0.1").rstrip("/")

    def set_user(self, user_id: str, name: str) -> None:
        if (user_id, name) == (self.user, self.owner_name):
            return
        self.user, self.owner_name = user_id, name or "Vixana"
        try:
            self.home.mkdir(parents=True, exist_ok=True)
            (self.home / "user.json").write_text(json.dumps({"id": self.user, "name": self.owner_name}))
        except OSError:
            pass

    async def auto(self) -> None:
        """The desktop app: n8n is part of Vixana. On the first start it is installed (in the background, like the
        engine), then started; on later starts it is just started. The user never presses Install."""
        if self.running() or self._starting:
            return
        if not self.status()["installed"]:
            job = self.install()
            if job.task is not None:
                await job.task
            if job.status != "ok":
                self.last_error = "n8n could not be set up: " + (job.lines[-1] if job.lines else job.status)
                return
        try:
            self.start()
        except RuntimeError as exc:
            self.last_error = str(exc)

    @property
    def url(self) -> str:
        """n8n's own address. It serves at its root; N8N_PATH only tells its pages they are seen under /n8n."""
        return f"http://127.0.0.1:{self.port}"

    def stop(self) -> None:
        proc, self.proc = self.proc, None
        if proc is None or proc.poll() is not None:
            return
        proc.terminate()
        try:
            proc.wait(15)
        except subprocess.TimeoutExpired:
            proc.kill()

    def wait_ready(self, timeout: float = 200) -> bool:
        deadline = time.time() + timeout
        while time.time() < deadline:
            if self.running() and not self._starting:
                return True
            if not self._starting and not self.running():
                return False
            time.sleep(0.3)
        return False

    # ---------------------------------------------------------------------------------------- owner and sign-in
    def _owner(self) -> dict[str, str]:
        path = self.home / "owner.json"
        try:
            return json.loads(path.read_text())
        except (OSError, ValueError):
            owner = {"email": OWNER_EMAIL, "password": "Vx" + secrets.token_urlsafe(24) + "9"}
            path.parent.mkdir(parents=True, exist_ok=True)
            fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
            with os.fdopen(fd, "w") as out:
                json.dump(owner, out)
            return owner

    def ensure_owner(self) -> None:
        """First start: make the owner account, so n8n never shows its own sign-up page."""
        owner = self._owner()
        settings: dict[str, Any] = {}
        for _ in range(30):
            r = httpx.get(f"{self.url}/rest/settings", timeout=10)
            if r.status_code == 200 and r.headers.get("content-type", "").startswith("application/json"):
                settings = r.json().get("data", {})
                break
            time.sleep(1)
        else:
            raise RuntimeError(f"n8n's settings did not answer ({r.status_code})")
        if (settings.get("userManagement") or {}).get("showSetupOnFirstLoad"):
            first, _, last = (self.owner_name or "Vixana").partition(" ")
            r = httpx.post(f"{self.url}/rest/owner/setup", timeout=20, json={
                "email": owner["email"], "firstName": first, "lastName": last or "-", "password": owner["password"]})
            if r.status_code >= 400:
                raise RuntimeError(f"could not set up n8n's owner account: {r.text[:200]}")

    def login_cookie(self) -> tuple[str, str]:
        """Sign in as the local owner: (cookie name, value) for the browser, under ``BASE_PATH``."""
        owner = self._owner()
        r = httpx.post(f"{self.url}/rest/login", timeout=20,
                       json={"emailOrLdapLoginId": owner["email"], "password": owner["password"]})
        if r.status_code >= 400:
            raise RuntimeError(f"n8n sign-in failed: {r.text[:200]}")
        for name, value in r.cookies.items():
            if name.startswith("n8n-auth"):
                return name, value
        raise RuntimeError("n8n did not return a session")


def _read_json(path: Path) -> dict[str, Any]:
    try:
        return json.loads(path.read_text())
    except (OSError, ValueError):
        return {}


def _die_with_parent() -> None:
    """Linux: n8n gets SIGTERM when Vixana's backend goes away, even when the backend is killed outright."""
    import ctypes
    import signal

    try:
        ctypes.CDLL("libc.so.6", use_errno=True).prctl(1, signal.SIGTERM)  # PR_SET_PDEATHSIG
    except OSError:
        pass


def _ready(url: str) -> bool:
    try:
        r = httpx.get(url, timeout=2)
        return r.status_code == 200 and r.headers.get("content-type", "").startswith("application/json")
    except httpx.HTTPError:
        return False


def _node_major(path: str) -> int:
    try:
        out = subprocess.run([path, "--version"], capture_output=True, text=True, timeout=10).stdout
        return int(out.strip().lstrip("v").split(".")[0])
    except (OSError, ValueError, subprocess.SubprocessError):
        return 0


def _free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def _timezone() -> str:
    try:
        link = os.readlink("/etc/localtime")
        return link.split("zoneinfo/", 1)[1]
    except (OSError, IndexError):
        return os.environ.get("TZ", "UTC")
