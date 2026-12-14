"""What the assistant does to a notebook: read cells and outputs, edit, insert, delete, run.

It works on the notebook file and on the notebook's own kernel (``backend.notebooks.KernelPool``), the one the open
editor uses. A cell the assistant runs therefore streams its output into the open notebook as if the user had pressed
Run. After each change the file is saved and the whole notebook is sent to the open editor (``{"type": "cells"}``
on the notebook's websocket), so the page and the file never disagree.
"""

from __future__ import annotations

import asyncio
import html
import json
import os
import re
import uuid
from pathlib import Path
from typing import Any

MAX_OUTPUT_CHARS = 6000  # of one cell's output, as the model sees it
MAX_SOURCE_CHARS = 20000
ANSI = re.compile(r"\x1b\[[0-9;]*[A-Za-z]")
TAGS = re.compile(r"<[^>]+>")


class NotebookOpError(Exception):
    """Shown to the model as the tool's error."""


def _join(value: Any) -> str:
    return "".join(value) if isinstance(value, list) else str(value or "")


def output_text(output: dict[str, Any]) -> str:
    """One output as plain text for the model: streams and errors as they are, tables and HTML as text, images
    by size only."""
    kind = output.get("output_type")
    if kind == "stream":
        return ANSI.sub("", _join(output.get("text")))
    if kind == "error":
        trace = "\n".join(output.get("traceback") or [])
        return ANSI.sub("", trace or f"{output.get('ename')}: {output.get('evalue')}")
    data = output.get("data") or {}
    if "text/plain" in data:
        text = _join(data["text/plain"])
        if "text/html" in data and len(text) < 200 and "<table" in _join(data["text/html"]):
            text = _html_text(_join(data["text/html"]))  # a DataFrame's HTML is clearer than its short repr
        return text
    if "text/html" in data:
        return _html_text(_join(data["text/html"]))
    for mime in ("image/png", "image/jpeg", "image/svg+xml"):
        if mime in data:
            return f"[{mime} image, {len(_join(data[mime])) * 3 // 4 // 1024} KB]"
    if "text/markdown" in data:
        return _join(data["text/markdown"])
    return f"[{', '.join(data) or 'empty'} output]"


def _html_text(text: str) -> str:
    text = re.sub(r"</(tr|p|div|h\d|li)>", "\n", text, flags=re.I)
    text = re.sub(r"</t[dh]>", "\t", text, flags=re.I)
    return html.unescape(TAGS.sub("", text)).strip()


def outputs_text(outputs: list[dict[str, Any]], limit: int = MAX_OUTPUT_CHARS) -> str:
    text = "\n".join(t for t in (output_text(o) for o in outputs) if t)
    if len(text) > limit:
        half = limit // 2
        text = f"{text[:half]}\n… [{len(text) - limit:,} characters cut] …\n{text[-half:]}"
    return text


def _append(outputs: list[dict[str, Any]], out: dict[str, Any]) -> None:
    """Like the editor: consecutive stream chunks of the same name join into one output."""
    if (out.get("output_type") == "stream" and outputs and outputs[-1].get("output_type") == "stream"
            and outputs[-1].get("name") == out.get("name")):
        outputs[-1]["text"] = _join(outputs[-1].get("text")) + _join(out.get("text"))
        return
    outputs.append(dict(out))


class NotebookWorkspace:
    """One notebook, as the assistant sees it."""

    def __init__(self, files: Any, pool: Any, user: str, rel: str) -> None:
        self.files, self.pool, self.user, self.rel = files, pool, user, rel.strip("/")
        self.path: Path = files.resolve(user, self.rel)
        if not self.path.exists():
            raise NotebookOpError(f"notebook not found: {self.rel}")
        self.key = f"{user}:{self.rel}"
        self.lock = asyncio.Lock()

    # ---------------------------------------------------------------- file
    def load(self) -> dict[str, Any]:
        try:
            nb = json.loads(self.path.read_text(encoding="utf-8"))
        except ValueError as exc:
            raise NotebookOpError(f"{self.path.name} is not a valid notebook") from exc
        changed = False
        for cell in nb.get("cells", []):
            if not cell.get("id"):
                cell["id"] = uuid.uuid4().hex[:8]
                changed = True
        if nb.get("nbformat_minor", 0) < 5:
            nb["nbformat_minor"] = 5
            changed = True
        if changed:
            self._write(nb)
        return nb

    def _write(self, nb: dict[str, Any]) -> None:
        import nbformat

        node = nbformat.from_dict(nb)
        nbformat.validate(node)
        tmp = self.path.with_name(f".{self.path.name}.{uuid.uuid4().hex[:8]}.tmp")
        tmp.write_text(nbformat.writes(node), encoding="utf-8")
        os.replace(tmp, self.path)

    async def save(self, nb: dict[str, Any]) -> None:
        self._write(nb)
        session = self.pool.sessions.get(self.key)
        if session is not None:  # an open editor is subscribed to this notebook's kernel session
            await session.broadcast({"type": "cells", "content": nb, "by": "assistant"})

    @staticmethod
    def _find(nb: dict[str, Any], cell_id: str) -> tuple[int, dict[str, Any]]:
        for i, cell in enumerate(nb.get("cells", [])):
            if cell.get("id") == cell_id:
                return i, cell
        ids = ", ".join(c.get("id", "?") for c in nb.get("cells", [])[:40])
        raise NotebookOpError(f"no cell with id {cell_id!r}; cell ids: {ids}")

    # ---------------------------------------------------------------- reading
    def overview(self) -> dict[str, Any]:
        nb = self.load()
        cells = []
        for i, c in enumerate(nb.get("cells", [])):
            src = _join(c.get("source"))
            first = next((line for line in src.splitlines() if line.strip()), "")
            outs = c.get("outputs") or []
            status = "error" if any(o.get("output_type") == "error" for o in outs) else ("ran" if outs else "")
            cells.append({"index": i, "id": c.get("id"), "type": c.get("cell_type"), "lines": len(src.splitlines()),
                          "first_line": first[:120], "output": status,
                          "execution_count": c.get("execution_count")})
        session = self.pool.sessions.get(self.key)
        return {"notebook": self.rel, "name": self.path.stem, "kernel": session.state if session else "not started",
                "cells": cells, "experiment": experiment_facts(self.files.outputs_dir, self.rel)}

    def read(self, cell_ids: list[str] | None = None) -> list[dict[str, Any]]:
        nb = self.load()
        wanted = set(cell_ids or [])
        out = []
        for i, c in enumerate(nb.get("cells", [])):
            if wanted and c.get("id") not in wanted:
                continue
            src = _join(c.get("source"))
            out.append({"index": i, "id": c.get("id"), "type": c.get("cell_type"),
                        "source": src if len(src) <= MAX_SOURCE_CHARS else src[:MAX_SOURCE_CHARS] + "\n# … cut",
                        "execution_count": c.get("execution_count"),
                        "output": outputs_text(c.get("outputs") or []) if c.get("cell_type") == "code" else ""})
        if wanted and len(out) < len(wanted):
            missing = wanted - {o["id"] for o in out}
            raise NotebookOpError(f"no cells with ids {sorted(missing)}")
        return out

    # ---------------------------------------------------------------- editing
    async def edit(self, cell_id: str, source: str) -> dict[str, Any]:
        async with self.lock:
            nb = self.load()
            _, cell = self._find(nb, cell_id)
            cell["source"] = source
            await self.save(nb)
        return {"id": cell_id, "lines": len(source.splitlines())}

    async def insert(self, source: str, cell_type: str = "code", after: str | None = None) -> dict[str, Any]:
        import nbformat

        if cell_type not in ("code", "markdown"):
            raise NotebookOpError("cell_type must be code or markdown")
        async with self.lock:
            nb = self.load()
            cells = nb.setdefault("cells", [])
            make = nbformat.v4.new_code_cell if cell_type == "code" else nbformat.v4.new_markdown_cell
            cell = json.loads(json.dumps(make(source)))
            cell["id"] = uuid.uuid4().hex[:8]
            pos = len(cells) if after is None else self._find(nb, after)[0] + 1
            cells.insert(pos, cell)
            await self.save(nb)
        return {"id": cell["id"], "index": pos}

    async def delete(self, cell_id: str) -> dict[str, Any]:
        async with self.lock:
            nb = self.load()
            i, _ = self._find(nb, cell_id)
            nb["cells"].pop(i)
            await self.save(nb)
        return {"deleted": cell_id}

    async def move(self, cell_id: str, after: str | None) -> dict[str, Any]:
        async with self.lock:
            nb = self.load()
            i, cell = self._find(nb, cell_id)
            nb["cells"].pop(i)
            pos = 0 if after is None else self._find(nb, after)[0] + 1
            nb["cells"].insert(pos, cell)
            await self.save(nb)
        return {"id": cell_id, "index": pos}

    # ---------------------------------------------------------------- running
    async def _kernel(self) -> Any:
        try:
            return await self.pool.get(self.key, self.path.parent)
        except Exception as exc:  # noqa: BLE001 - the kernel did not start
            raise NotebookOpError(f"Python did not start: {exc}") from exc

    async def _execute(self, session: Any, cell_id: str, code: str, timeout: float) -> tuple[str, list, int | None]:
        """Run ``code`` as ``cell_id`` and collect what it printed; the open editor sees the same messages."""
        queue: asyncio.Queue = asyncio.Queue()
        session.subscribers.add(queue)
        outputs: list[dict[str, Any]] = []
        count: int | None = None
        status = "timeout"
        try:
            while session.state == "busy":  # someone else's cell is running: wait for it
                await asyncio.sleep(0.2)
            session.execute(cell_id, code)
            loop = asyncio.get_running_loop()
            deadline = loop.time() + timeout
            while True:
                left = deadline - loop.time()
                if left <= 0:
                    await session.interrupt()
                    break
                try:
                    msg = await asyncio.wait_for(queue.get(), timeout=left)
                except asyncio.TimeoutError:
                    await session.interrupt()
                    break
                if msg.get("type") == "status" and msg.get("state") == "dead":
                    status = "dead"
                    break
                if msg.get("cell_id") != cell_id:
                    continue
                if msg["type"] == "execute_input":
                    count = msg.get("execution_count")
                elif msg["type"] == "output":
                    _append(outputs, msg["output"])
                elif msg["type"] == "clear":
                    outputs.clear()
                elif msg["type"] == "done":
                    status = msg.get("status", "ok")
                    break
        finally:
            session.subscribers.discard(queue)
        return status, outputs, count

    async def run(self, cell_ids: list[str], timeout: float = 600.0) -> list[dict[str, Any]]:
        if not cell_ids:
            raise NotebookOpError("name the cells to run")
        nb = self.load()
        for cid in cell_ids:
            self._find(nb, cid)
        session = await self._kernel()
        results = []
        for cid in cell_ids:
            nb = self.load()
            _, cell = self._find(nb, cid)
            if cell.get("cell_type") != "code":
                results.append({"id": cid, "status": "skipped", "output": "(markdown cell)"})
                continue
            status, outputs, count = await self._execute(session, cid, _join(cell.get("source")), timeout)
            async with self.lock:
                nb = self.load()
                _, cell = self._find(nb, cid)
                cell["outputs"], cell["execution_count"] = outputs, count
                await self.save(nb)
            results.append({"id": cid, "status": status, "execution_count": count, "output": outputs_text(outputs)})
            if status != "ok":
                break  # like Run all: stop at the first failure
        return results

    async def inspect(self, code: str, timeout: float = 120.0) -> dict[str, Any]:
        """Run code in the kernel without adding a cell (look at a variable, a shape, a score)."""
        session = await self._kernel()
        status, outputs, _ = await self._execute(session, f"assistant-{uuid.uuid4().hex[:6]}", code, timeout)
        return {"status": status, "output": outputs_text(outputs)}


def experiment_facts(outputs_dir: Path, rel: str) -> dict[str, Any] | None:
    """For a notebook inside an experiment's folder: what that experiment found (read-only)."""
    parts = rel.split("/")
    if len(parts) < 3 or parts[0] != "jobs":
        return None
    run_dir = Path(outputs_dir) / parts[1]
    try:
        summary = json.loads((run_dir / "core_v5_7_summary.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    try:
        metrics = json.loads((run_dir / "metrics.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        metrics = {}
    try:
        board = json.loads((run_dir / "leaderboard.json").read_text(encoding="utf-8"))[:8]
    except (OSError, ValueError):
        board = []
    data = sorted(p.name for p in run_dir.glob("*.csv") if p.name not in ("leaderboard.csv", "oof_predictions.csv"))
    return {"run_id": parts[1], "system": summary.get("system"), "task_type": summary.get("task_type"),
            "target": summary.get("target_col"), "metric": summary.get("metric_id"),
            "class_order": summary.get("class_order"), "oof_metrics": metrics.get("oof") or summary.get("oof_metrics"),
            "test_metrics": metrics.get("test"), "data_files": data, "folder": str(run_dir),
            "leaderboard_top": [{k: row.get(k) for k in ("model", "cv_score", "ensemble_weight", "status")}
                                for row in board]}
