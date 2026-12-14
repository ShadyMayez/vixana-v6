"""The coding agent's tools: read, search, edit and run things in one project folder (the ``code`` context).

Every path is relative to the project folder and is checked to stay inside it (a symbolic link out of it is
refused). Edits answer with a unified diff, which the panel shows; running a command or deleting a file waits for
the user's Approve in *Ask* mode (``risk = RUN``, see ``runs.py``).
"""

from __future__ import annotations

import asyncio
import difflib
import os
import re
import shutil
import subprocess
from pathlib import Path
from typing import Any

from .tools import EDIT, READ, RUN, S, Tool, ToolContext, ToolError, obj

SKIP_DIRS = {".git", "node_modules", "__pycache__", ".venv", "venv", ".mypy_cache", ".pytest_cache", ".next", "dist",
             "build", ".idea", ".ruff_cache", "target", ".tox"}
MAX_READ_BYTES = 400_000
DEFAULT_LINES = 400
MAX_FILE_WRITE = 2_000_000
MAX_DIFF_LINES = 240
SECRET_ENV = re.compile(r"(TOKEN|SECRET|PASSWORD|PASSWD|API_?KEY|PRIVATE_?KEY|CREDENTIAL|AUTH)", re.I)
SECRET_NAMES = re.compile(r"(^\.env($|\.)|id_rsa|id_ed25519|\.pem$|credentials\.json$)", re.I)


def root_of(ctx: ToolContext) -> Path:
    if ctx.workspace is None:
        raise ToolError("no project folder is open")
    return ctx.workspace


def inside(ctx: ToolContext, rel: str, *, must_exist: bool = True) -> Path:
    """A path in the project folder; refuses anything that leaves it or points into .git."""
    root = root_of(ctx).resolve()
    if not isinstance(rel, str) or not rel.strip() or "\x00" in rel:
        raise ToolError("give a file path inside the project, like src/app.py")
    path = (root / rel.strip().lstrip("/")).resolve() if not Path(rel).is_absolute() else Path(rel).resolve()
    if path != root and root not in path.parents:
        raise ToolError(f"{rel} is outside the project folder")
    if ".git" in path.relative_to(root).parts:
        raise ToolError("the .git folder is off limits; use git commands in run_command")
    if must_exist and not path.exists():
        raise ToolError(f"{rel} does not exist")
    return path


def shown(ctx: ToolContext, path: Path) -> str:
    return path.resolve().relative_to(root_of(ctx).resolve()).as_posix() or "."


def unified_diff(rel: str, old: str, new: str) -> str:
    lines = list(difflib.unified_diff(old.splitlines(), new.splitlines(), f"a/{rel}", f"b/{rel}", lineterm="", n=3))
    if len(lines) > MAX_DIFF_LINES:
        lines = lines[:MAX_DIFF_LINES] + [f"… {len(lines) - MAX_DIFF_LINES} more diff lines"]
    return "\n".join(lines)


def read_text(path: Path) -> str:
    data = path.read_bytes()
    if b"\x00" in data[:4096]:
        raise ToolError(f"{path.name} is a binary file")
    return data.decode("utf-8", errors="replace")


# ------------------------------------------------------------------------------------------------ tools
async def _overview(ctx: ToolContext, a: dict) -> Any:
    root = root_of(ctx)
    lines: list[str] = []
    count = 0
    for base, dirs, files in os.walk(root):
        dirs[:] = sorted(d for d in dirs if d not in SKIP_DIRS and not d.startswith(".venv"))
        depth = Path(base).relative_to(root).parts
        if len(depth) >= 3:
            dirs[:] = []
        indent = "  " * len(depth)
        if depth:
            lines.append(f"{indent[:-2]}{depth[-1]}/")
        for f in sorted(files)[:60]:
            lines.append(f"{indent}{f}")
            count += 1
        if count > 400:
            lines.append("… (more files not shown; use search_files)")
            break

    def git(*args: str) -> str:
        try:
            done = subprocess.run(["git", "-C", str(root), *args], capture_output=True, text=True, timeout=5)
            return done.stdout.strip() if done.returncode == 0 else ""
        except (OSError, subprocess.SubprocessError):
            return ""

    return {"folder": str(root), "git_branch": git("rev-parse", "--abbrev-ref", "HEAD") or None,
            "git_status": git("status", "--short")[:2000] or None, "files": "\n".join(lines)}


async def _read(ctx: ToolContext, a: dict) -> Any:
    path = inside(ctx, a["path"])
    if path.is_dir():
        return "\n".join(sorted(p.name + ("/" if p.is_dir() else "") for p in path.iterdir() if p.name != ".git")[:300])
    if path.stat().st_size > MAX_READ_BYTES * 4:
        raise ToolError("the file is very large; read a range with start_line and end_line")
    text = read_text(path).splitlines()
    start = max(1, int(a.get("start_line") or 1))
    end = min(len(text), int(a.get("end_line") or start + DEFAULT_LINES - 1))
    body = "\n".join(f"{i:>5}  {text[i - 1]}" for i in range(start, end + 1))
    more = f"\n… {len(text) - end} more lines; call again with start_line={end + 1}" if end < len(text) else ""
    return f"{shown(ctx, path)} ({len(text)} lines)\n{body}{more}"


async def _search(ctx: ToolContext, a: dict) -> Any:
    root = root_of(ctx).resolve()
    query = str(a["query"])
    rg = shutil.which("rg")
    if rg:
        args = [rg, "-n", "--no-heading", "--max-count", "5", "--max-columns", "200", "-S", "--", query, "."]
        if a.get("glob"):
            args[1:1] = ["-g", str(a["glob"])]
        done = await asyncio.to_thread(subprocess.run, args, cwd=root, capture_output=True, text=True, timeout=30)
        lines = [l[2:] if l.startswith("./") else l for l in done.stdout.splitlines()]
    else:
        pattern = re.compile(re.escape(query), re.I)
        lines = []
        for base, dirs, files in os.walk(root):
            dirs[:] = [d for d in dirs if d not in SKIP_DIRS]
            for f in files:
                if a.get("glob") and not Path(f).match(str(a["glob"])):
                    continue
                p = Path(base) / f
                try:
                    if p.stat().st_size > 1_000_000:
                        continue
                    for i, line in enumerate(read_text(p).splitlines(), 1):
                        if pattern.search(line):
                            lines.append(f"{p.relative_to(root).as_posix()}:{i}:{line.strip()[:200]}")
                except (OSError, ToolError):
                    continue
            if len(lines) > 200:
                break
    if not lines:
        return "No matches."
    return "\n".join(lines[:200]) + (f"\n… {len(lines) - 200} more" if len(lines) > 200 else "")


async def _write(ctx: ToolContext, a: dict) -> Any:
    path = inside(ctx, a["path"], must_exist=False)
    content = a["content"]
    if len(content.encode("utf-8")) > MAX_FILE_WRITE:
        raise ToolError("that file is too large to write in one step")
    if SECRET_NAMES.search(path.name):
        raise ToolError(f"{path.name} looks like a secrets file; ask the user to edit it themselves")
    rel = shown(ctx, path)
    old = read_text(path) if path.exists() and path.is_file() else None
    if path.is_dir():
        raise ToolError(f"{rel} is a folder")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content, encoding="utf-8")
    if old is None:
        return f"Created {rel} ({len(content.splitlines())} lines)\n" + unified_diff(rel, "", content)
    return f"Rewrote {rel}\n" + (unified_diff(rel, old, content) or "(no change)")


async def _edit(ctx: ToolContext, a: dict) -> Any:
    path = inside(ctx, a["path"])
    if not path.is_file():
        raise ToolError(f"{a['path']} is not a file")
    if SECRET_NAMES.search(path.name):
        raise ToolError(f"{path.name} looks like a secrets file; ask the user to edit it themselves")
    old_text, new_text = a["old"], a["new"]
    if not old_text:
        raise ToolError("old must be the exact text to replace (not empty); use write_file for a new file")
    text = read_text(path)
    found = text.count(old_text)
    if found == 0:
        raise ToolError("old was not found; read the file again and copy the exact text, with its whitespace")
    if found > 1 and not a.get("replace_all"):
        raise ToolError(f"old matches {found} places; add more surrounding lines to make it unique, or set replace_all")
    updated = text.replace(old_text, new_text) if a.get("replace_all") else text.replace(old_text, new_text, 1)
    path.write_text(updated, encoding="utf-8")
    rel = shown(ctx, path)
    return f"Edited {rel}\n" + unified_diff(rel, text, updated)


async def _delete(ctx: ToolContext, a: dict) -> Any:
    path = inside(ctx, a["path"])
    if path == root_of(ctx).resolve():
        raise ToolError("the project folder itself cannot be deleted")
    rel = shown(ctx, path)
    if path.is_dir():
        raise ToolError(f"{rel} is a folder; delete files one by one, or ask the user")
    path.unlink()
    return f"Deleted {rel}"


async def _run(ctx: ToolContext, a: dict) -> Any:
    command = str(a["command"]).strip()
    if not command:
        raise ToolError("give a command to run")
    timeout = min(max(float(a.get("timeout_seconds") or 120), 1), 900)
    # the agent's commands get the user's environment, without Vixana's own settings and anything that looks like a secret
    env = {k: v for k, v in os.environ.items() if not k.startswith(("VIXANA_", "N8N_")) and not SECRET_ENV.search(k)}
    shell = ["bash", "-lc", command] if os.name != "nt" else ["cmd", "/c", command]
    proc = await asyncio.create_subprocess_exec(*shell, cwd=str(root_of(ctx)), env=env, stdin=asyncio.subprocess.DEVNULL,
                                                stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.STDOUT)
    try:
        out, _ = await asyncio.wait_for(proc.communicate(), timeout)
    except asyncio.TimeoutError:
        proc.kill()
        out = (await proc.stdout.read()) if proc.stdout else b""
        text = out.decode("utf-8", errors="replace")
        raise ToolError(f"the command ran past {timeout:.0f} seconds and was stopped.\n{text[-3000:]}")
    text = out.decode("utf-8", errors="replace")
    if len(text) > 12000:
        text = text[:4000] + f"\n… [{len(text) - 10000:,} characters cut] …\n" + text[-6000:]
    return f"exit code {proc.returncode}\n{text}".rstrip()


PATH = {"type": "string", "description": "Path inside the project folder, e.g. src/app.py"}
WORKSPACE_TOOLS = [
    Tool("workspace_overview", "The project folder: its files (three levels deep, build and dependency folders left "
         "out), the git branch and the uncommitted changes. Call this first.", obj({}), "code", READ, _overview,
         lambda a: "Looked at the project"),
    Tool("read_file", "Read a text file with line numbers. Long files come in parts: pass start_line and end_line. A "
         "folder path lists its entries.", obj({"path": PATH, "start_line": {"type": "number"}, "end_line": {"type": "number"}},
                                              ["path"]), "code", READ, _read, lambda a: f"Read {a.get('path')}"),
    Tool("search_files", "Search the project's text files for a word or phrase (case-insensitive, ripgrep when "
         "available). Returns path:line:text. Optionally limit by a glob like '*.py'.",
         obj({"query": S, "glob": S}, ["query"]), "code", READ, _search, lambda a: f"Searched for {a.get('query')}"),
    Tool("edit_file", "Replace exact text in a file: old must match once (or set replace_all). The user sees the "
         "diff at once. Prefer this to rewriting a whole file.",
         obj({"path": PATH, "old": {"type": "string", "description": "The exact text to replace, including whitespace"},
              "new": {"type": "string", "description": "The replacement"}, "replace_all": {"type": "boolean"}},
             ["path", "old", "new"]), "code", EDIT, _edit, lambda a: f"Edited {a.get('path')}"),
    Tool("write_file", "Create a file, or replace one completely, with the given content. The user sees the diff.",
         obj({"path": PATH, "content": {"type": "string", "description": "The complete new content"}}, ["path", "content"]),
         "code", EDIT, _write, lambda a: f"Wrote {a.get('path')}"),
    Tool("delete_file", "Delete one file.", obj({"path": PATH}, ["path"]), "code", RUN, _delete,
         lambda a: f"Deleted {a.get('path')}"),
    Tool("run_command", "Run a shell command in the project folder (tests, a build, git, a script) and return its "
         "output and exit code. It cannot ask questions (no input) and is stopped after timeout_seconds (default 120).",
         obj({"command": S, "timeout_seconds": {"type": "number"}}, ["command"]), "code", RUN, _run,
         lambda a: f"Ran {str(a.get('command', ''))[:60]}"),
]
