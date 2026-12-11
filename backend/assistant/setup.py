"""Install and sign in to agent programs from inside Vixana, as an editor's extension does.

- **Install** runs the vendor's own official installer (the one-liner each vendor publishes; links in ``DOCS``) and
  shows its output. Nothing is downloaded from anywhere else.
- **Sign in** runs the program's own sign-in (``claude auth login``, ``codex login``, ``opencode auth login``; for
  Antigravity the Agent Client Protocol ``authenticate`` with Google). The program opens the browser itself; its
  links and codes are shown in the app too, and anything it asks for (a pasted code) can be typed back. Vixana never
  sees the account's password or tokens: they stay in each program's own store.
- **Status** asks each program whether it is signed in (``claude auth status``, ``codex login status``, ``opencode
  auth list``, an ACP session for Antigravity).
"""

from __future__ import annotations

import asyncio
import json
import os
import re
import uuid
from pathlib import Path
from typing import Any

from .agents import child_env
from .providers import AGENTS, _cli, claude_account_args

WINDOWS = os.name == "nt"
PS = ["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-Command"]

INSTALL: dict[str, dict[str, list[str] | None]] = {
    "claude-code": {"posix": ["bash", "-c", "curl -fsSL https://claude.ai/install.sh | bash"],
                    "windows": [*PS, "irm https://claude.ai/install.ps1 | iex"]},
    "codex": {"posix": ["sh", "-c", "curl -fsSL https://chatgpt.com/codex/install.sh | sh"],
              "windows": [*PS, "irm https://chatgpt.com/codex/install.ps1 | iex"]},
    "antigravity": {"posix": ["bash", "-c", "curl -fsSL https://antigravity.google/cli/install.sh | bash"],
                    "windows": [*PS, "irm https://antigravity.google/cli/install.ps1 | iex"]},
    "opencode": {"posix": ["bash", "-c", "curl -fsSL https://opencode.ai/v2/install | bash"], "windows": None},
}
DOCS = {
    "claude-code": "https://code.claude.com/docs/en/setup",
    "codex": "https://developers.openai.com/codex/cli",
    "antigravity": "https://antigravity.google/docs/install?tab=cli",
    "opencode": "https://opencode.ai/docs",
}
URL = re.compile(r"https?://[^\s'\"<>)\]]+")
ANSI = re.compile(r"\x1b\[[0-9;?]*[A-Za-z]")


def install_command(agent: str) -> list[str] | None:
    return (INSTALL.get(agent) or {}).get("windows" if WINDOWS else "posix")


def env() -> dict[str, str]:
    """The agents' environment, with the folders their installers use on PATH (a desktop app may start with a
    short PATH)."""
    e = child_env()
    home = Path.home()
    extra = [home / ".local" / "bin", home / ".npm-global" / "bin", home / ".opencode" / "bin", home / ".bun" / "bin"]
    if WINDOWS:
        local = Path(os.environ.get("LOCALAPPDATA", home / "AppData" / "Local"))
        extra += [local / "agy" / "bin", home / ".local" / "bin"]
    e["PATH"] = os.pathsep.join([*(str(p) for p in extra), e.get("PATH", "")])
    return e


# ------------------------------------------------------------------------------------------------ status
async def _run(argv: list[str], timeout: float = 20) -> tuple[int, str]:
    proc = await asyncio.create_subprocess_exec(*argv, stdin=asyncio.subprocess.DEVNULL, env=env(),
                                                stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.STDOUT)
    try:
        out, _ = await asyncio.wait_for(proc.communicate(), timeout)
    except asyncio.TimeoutError:
        proc.kill()
        return -1, "timed out"
    return proc.returncode or 0, ANSI.sub("", out.decode(errors="replace"))


async def status(agent: str) -> dict[str, Any]:
    """``{installed, signed_in: True | False | None (unknown), detail}`` for one agent program."""
    spec = AGENTS.get(agent)
    if spec is None:
        raise KeyError(agent)
    path = _cli(spec["command"])
    if path is None:
        return {"installed": False, "signed_in": False, "detail": "Not installed"}
    try:
        if agent == "claude-code":
            code, out = await _run([path, *claude_account_args(), "auth", "status", "--json"])
            data = json.loads(out[out.find("{"):]) if "{" in out else {}
            account = data.get("account") if isinstance(data.get("account"), dict) else {}
            who = data.get("email") or account.get("email")
            return {"installed": True, "signed_in": bool(data.get("loggedIn")),
                    "detail": f"Signed in{' as ' + who if who else ''}" if data.get("loggedIn") else "Not signed in"}
        if agent == "codex":
            code, out = await _run([path, "login", "status"])
            ok = code == 0 and "logged in" in out.lower() and "not logged in" not in out.lower()
            return {"installed": True, "signed_in": ok, "detail": out.strip().splitlines()[-1] if out.strip() else ""}
        if agent == "opencode":
            code, out = await _run([path, "auth", "list"])
            count = re.search(r"(\d+)\s+credentials?", out)
            n = int(count.group(1)) if count else 0
            return {"installed": True, "signed_in": True if n else None,
                    "detail": f"{n} provider account(s)" if n else "Uses its own configured providers"}
        if agent == "antigravity":
            return await _acp_status(path)
    except (OSError, ValueError) as exc:
        return {"installed": True, "signed_in": None, "detail": str(exc)[:200]}
    return {"installed": True, "signed_in": None, "detail": ""}


async def _acp_status(path: str) -> dict[str, Any]:
    """Antigravity has no status command: open an ACP session; it is refused when nobody is signed in."""
    proc = await asyncio.create_subprocess_exec(path, "acp", stdin=asyncio.subprocess.PIPE, env=env(),
                                                stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.DEVNULL,
                                                limit=16 * 1024 * 1024, cwd=str(Path.home()))

    async def ask(mid: int, method: str, params: dict) -> dict:
        proc.stdin.write((json.dumps({"jsonrpc": "2.0", "id": mid, "method": method, "params": params}) + "\n").encode())
        await proc.stdin.drain()
        while True:
            line = await proc.stdout.readline()
            if not line:
                raise RuntimeError("the agent stopped")
            msg = json.loads(line)
            if msg.get("id") == mid:
                return msg

    try:
        await asyncio.wait_for(ask(1, "initialize", {"protocolVersion": 1, "clientCapabilities": {}}), 30)
        reply = await asyncio.wait_for(ask(2, "session/new", {"cwd": str(Path.home()), "mcpServers": []}), 30)
        if "error" in reply:
            text = str(reply["error"].get("message", reply["error"]))
            return {"installed": True, "signed_in": False if "auth" in text.lower() else None, "detail": text[:200]}
        return {"installed": True, "signed_in": True, "detail": "Signed in"}
    except (asyncio.TimeoutError, RuntimeError, ValueError) as exc:
        return {"installed": True, "signed_in": None, "detail": f"Could not check: {exc}"[:200]}
    finally:
        if proc.returncode is None:
            proc.kill()


# ------------------------------------------------------------------------------------------------ jobs
class SetupJob:
    """An install or a sign-in in progress: its output lines, the links it printed, and a way to answer it."""

    def __init__(self, agent: str, action: str) -> None:
        self.id = uuid.uuid4().hex[:10]
        self.agent, self.action = agent, action
        self.lines: list[str] = []
        self.urls: list[str] = []
        self.status = "running"  # running | ok | error | cancelled
        self.proc: asyncio.subprocess.Process | None = None
        self.task: asyncio.Task | None = None

    def say(self, text: str) -> None:
        for line in ANSI.sub("", text).replace("\r", "\n").splitlines():
            line = line.rstrip()
            if not line:
                continue
            self.lines.append(line)
            for url in URL.findall(line):
                if url not in self.urls:
                    self.urls.append(url)
        del self.lines[:-400]

    def view(self) -> dict[str, Any]:
        return {"id": self.id, "agent": self.agent, "action": self.action, "status": self.status,
                "lines": self.lines[-200:], "urls": self.urls[-5:]}

    async def send(self, text: str) -> None:
        if self.proc is None or self.proc.stdin is None or self.proc.returncode is not None:
            raise RuntimeError("the program is not waiting for input")
        self.proc.stdin.write((text.strip() + "\n").encode())
        await self.proc.stdin.drain()
        self.say(f"> {'•' * min(len(text.strip()), 12)}")  # what was typed is not echoed: it may be a code

    async def cancel(self) -> None:
        if self.proc is not None and self.proc.returncode is None:
            self.proc.terminate()
        if self.task is not None and not self.task.done():
            self.task.cancel()
        if self.status == "running":
            self.status = "cancelled"


async def _stream(job: SetupJob, argv: list[str], ok_message: str) -> None:
    job.say("$ " + " ".join(a if " " not in a else f'"{a}"' for a in argv))
    try:
        job.proc = await asyncio.create_subprocess_exec(*argv, env=env(), cwd=str(Path.home()),
                                                        stdin=asyncio.subprocess.PIPE, stdout=asyncio.subprocess.PIPE,
                                                        stderr=asyncio.subprocess.STDOUT)
    except OSError as exc:
        job.say(f"Could not start: {exc}")
        job.status = "error"
        return
    assert job.proc.stdout is not None
    while True:
        chunk = await job.proc.stdout.read(4096)
        if not chunk:
            break
        job.say(chunk.decode(errors="replace"))
    code = await job.proc.wait()
    if job.status == "running":
        job.status = "ok" if code == 0 else "error"
        job.say(ok_message if code == 0 else f"Stopped with code {code}.")


async def _acp_login(job: SetupJob, path: str) -> None:
    """Antigravity: sign in with Google through the Agent Client Protocol (it opens the browser itself)."""
    job.say("Starting Antigravity's sign-in with Google. Your browser opens; choose your account there.")
    proc = await asyncio.create_subprocess_exec(path, "acp", stdin=asyncio.subprocess.PIPE, env=env(),
                                                stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE,
                                                limit=16 * 1024 * 1024, cwd=str(Path.home()))
    job.proc = proc

    async def pump_stderr() -> None:
        assert proc.stderr is not None
        async for line in proc.stderr:
            text = line.decode(errors="replace")
            if URL.search(text) or "code" in text.lower():
                job.say(text)

    tail = asyncio.create_task(pump_stderr())

    async def ask(mid: int, method: str, params: dict, timeout: float) -> dict:
        proc.stdin.write((json.dumps({"jsonrpc": "2.0", "id": mid, "method": method, "params": params}) + "\n").encode())
        await proc.stdin.drain()

        async def wait() -> dict:
            while True:
                line = await proc.stdout.readline()
                if not line:
                    raise RuntimeError("Antigravity stopped")
                msg = json.loads(line)
                if msg.get("id") == mid:
                    return msg
                if msg.get("method"):  # a notification may carry the sign-in link
                    job.say(json.dumps(msg.get("params", {}))[:400])
        return await asyncio.wait_for(wait(), timeout)

    try:
        init = await ask(1, "initialize", {"protocolVersion": 1, "clientCapabilities": {},
                                           "clientInfo": {"name": "vixana", "version": "6.4"}}, 60)
        methods = [m.get("id") for m in (init.get("result") or {}).get("authMethods") or []]
        method = "oauth-personal" if "oauth-personal" in methods else (methods[0] if methods else "oauth-personal")
        reply = await ask(2, "authenticate", {"methodId": method}, 600)
        if "error" in reply:
            job.say(f"Antigravity: {reply['error'].get('message', reply['error'])}")
            job.status = "error"
        else:
            job.status = "ok"
            job.say("Signed in to Antigravity.")
    except (asyncio.TimeoutError, RuntimeError, ValueError) as exc:
        job.say(f"Sign-in did not finish: {exc}")
        job.status = "error"
    finally:
        tail.cancel()
        if proc.returncode is None:
            proc.kill()


def start(agent: str, action: str) -> SetupJob:
    spec = AGENTS.get(agent)
    if spec is None:
        raise KeyError(agent)
    job = SetupJob(agent, action)
    if action == "install":
        argv = install_command(agent)
        if argv is None:
            raise ValueError(f"{spec['label']} has no installer for this system; see {DOCS[agent]}")
        job.task = asyncio.create_task(_stream(job, argv, f"{spec['label']} is installed. Now sign in."))
        return job
    path = _cli(spec["command"])
    if path is None:
        raise ValueError(f"{spec['label']} is not installed yet")
    if agent == "antigravity":
        job.task = asyncio.create_task(_acp_login(job, path))
    elif agent == "claude-code":
        job.task = asyncio.create_task(_stream(job, [path, *claude_account_args(), "auth", "login"], "Signed in to Claude Code."))
    elif agent == "codex":
        job.task = asyncio.create_task(_stream(job, [path, "login"], "Signed in to Codex."))
    else:
        job.task = asyncio.create_task(_stream(job, [path, "auth", "login"], "Signed in to OpenCode."))
    return job
