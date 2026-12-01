"""Automations on disk, their runs, and the scheduler that starts them.

    <studio>/automations/<user>/workflows/<id>.json     one workflow
    <studio>/automations/<user>/runs/<id>/<run>.json    its runs (the newest ``KEEP_RUNS``)
    <studio>/automations/<user>/state.json              schedule times (survive a restart)
    <studio>/automations/<user>/files/                  relative file paths in nodes start here

The scheduler is one thread. Every ``TICK`` seconds it looks at the active workflows whose trigger is a schedule or
a folder and starts the ones that are due. A workflow never runs twice at once.
"""

from __future__ import annotations

import fnmatch
import json
import logging
import os
import re
import secrets
import threading
import time
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

import pandas as pd

from .engine import WorkflowError, execute, now_iso, validate
from .nodes import SPECS, TRIGGERS, ModelBox

log = logging.getLogger(__name__)
KEEP_RUNS = 200
TICK = float(os.environ.get("VIXANA_AUTOMATIONS_TICK", "15"))
FILE_SETTLE_SECONDS = 2.0
ID = re.compile(r"^[A-Za-z0-9_-]{1,64}$")


def enabled() -> bool:
    """On in the desktop app (it sets ``VIXANA_AUTOMATIONS=1``); off on a shared server."""
    return os.environ.get("VIXANA_AUTOMATIONS", "").strip().lower() in ("1", "true", "yes", "on")


def legacy_enabled() -> bool:
    """Vixana's own 6.3-6.5 workflow engine (before automations moved to n8n): off in the app since 6.5. Its API and
    scheduler answer only when ``VIXANA_LEGACY_AUTOMATIONS=1`` (kept for its tests and for reading old workflows)."""
    return enabled() and os.environ.get("VIXANA_LEGACY_AUTOMATIONS", "").strip().lower() in ("1", "true", "yes", "on")


def _write_json(path: Path, data: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + f".{os.getpid()}.{threading.get_ident()}.tmp")
    tmp.write_text(json.dumps(data, indent=1, default=str), encoding="utf-8")
    os.replace(tmp, path)


def _read_json(path: Path, fallback: Any = None) -> Any:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return fallback


def trigger_of(workflow: dict[str, Any]) -> dict[str, Any] | None:
    return next((n for n in workflow.get("nodes") or [] if n.get("type") in TRIGGERS), None)


def clean_workflow(data: dict[str, Any], existing: dict[str, Any] | None = None) -> dict[str, Any]:
    """Keep only the fields a workflow has, with sane sizes; the id and secret never come from the client."""
    nodes = []
    for raw in list(data.get("nodes") or [])[:200]:
        if not isinstance(raw, dict) or raw.get("type") not in SPECS or not ID.match(str(raw.get("id") or "")):
            raise WorkflowError(f"bad node: {str(raw)[:80]}")
        settings = {k: v for k, v in dict(raw.get("settings") or {}).items()
                    if k in ("always_output", "execute_once", "retry", "max_tries", "wait_ms", "on_error", "notes",
                             "notes_on_canvas")}
        nodes.append({"id": str(raw["id"]), "type": raw["type"], "name": str(raw.get("name") or "")[:60],
                      "x": float(raw.get("x") or 0), "y": float(raw.get("y") or 0),
                      "params": dict(raw.get("params") or {}), "settings": settings,
                      "disabled": bool(raw.get("disabled"))})
    ids = {n["id"] for n in nodes}
    edges = []
    for raw in list(data.get("edges") or [])[:400]:
        if not isinstance(raw, dict) or raw.get("source") not in ids or raw.get("target") not in ids:
            continue  # a connection to a deleted node
        edges.append({"id": str(raw.get("id") or f"e{len(edges)}")[:64], "source": raw["source"],
                      "port": str(raw.get("port") or "main"), "target": raw["target"],
                      "target_port": str(raw.get("target_port") or "") or None})
    base = existing or {}
    return {
        "id": base.get("id"), "name": (str(data.get("name") or base.get("name") or "Untitled automation"))[:80],
        "description": str(data.get("description") or "")[:500], "active": bool(data.get("active")),
        "nodes": nodes, "edges": edges, "secret": base.get("secret") or secrets.token_urlsafe(32),
        "created_at": base.get("created_at") or now_iso(), "updated_at": now_iso(),
    }


class Store:
    def __init__(self, root: Path) -> None:
        self.root = root

    def user_dir(self, user: str) -> Path:
        return self.root / user

    def files_dir(self, user: str) -> Path:
        path = self.user_dir(user) / "files"
        path.mkdir(parents=True, exist_ok=True)
        return path

    def _path(self, user: str, wid: str) -> Path:
        if not ID.match(wid):
            raise KeyError(wid)
        return self.user_dir(user) / "workflows" / f"{wid}.json"

    def list(self, user: str) -> list[dict[str, Any]]:
        folder = self.user_dir(user) / "workflows"
        items = [_read_json(p) for p in folder.glob("*.json")] if folder.exists() else []
        return sorted([w for w in items if w], key=lambda w: w.get("updated_at") or "", reverse=True)

    def get(self, user: str, wid: str) -> dict[str, Any] | None:
        try:
            return _read_json(self._path(user, wid))
        except KeyError:
            return None

    def save(self, user: str, workflow: dict[str, Any]) -> dict[str, Any]:
        if not workflow.get("id"):
            workflow["id"] = "w" + secrets.token_hex(6)
        _write_json(self._path(user, workflow["id"]), workflow)
        return workflow

    def delete(self, user: str, wid: str) -> bool:
        path = self._path(user, wid)
        if not path.exists():
            return False
        path.unlink()
        runs = self.user_dir(user) / "runs" / wid
        if runs.exists():
            for p in runs.glob("*.json"):
                p.unlink(missing_ok=True)
            runs.rmdir()
        return True

    def owners(self) -> list[str]:
        return [p.name for p in self.root.iterdir() if p.is_dir() and (p / "workflows").exists()] \
            if self.root.exists() else []

    def find(self, wid: str) -> tuple[str, dict[str, Any]] | None:
        for user in self.owners():
            workflow = self.get(user, wid)
            if workflow:
                return user, workflow
        return None

    # runs
    def run_path(self, user: str, wid: str, run_id: str) -> Path:
        if not ID.match(wid) or not ID.match(run_id):
            raise KeyError(run_id)
        return self.user_dir(user) / "runs" / wid / f"{run_id}.json"

    def save_run(self, user: str, wid: str, record: dict[str, Any]) -> None:
        _write_json(self.run_path(user, wid, record["id"]), record)

    def runs(self, user: str, wid: str, limit: int = 50) -> list[dict[str, Any]]:
        folder = self.user_dir(user) / "runs" / wid
        if not folder.exists() or not ID.match(wid):
            return []
        paths = sorted(folder.glob("*.json"), key=lambda p: p.stat().st_mtime, reverse=True)
        for old in paths[KEEP_RUNS:]:
            old.unlink(missing_ok=True)
        out = []
        for p in paths[:limit]:
            r = _read_json(p)
            if r:
                out.append({k: r.get(k) for k in ("id", "trigger", "status", "started_at", "finished_at", "error",
                                                    "source_file")})
        return out

    def run(self, user: str, wid: str, run_id: str) -> dict[str, Any] | None:
        try:
            return _read_json(self.run_path(user, wid, run_id))
        except KeyError:
            return None

    # credentials: account details nodes use (SMTP, API tokens), kept with file mode 600, never sent to the page
    def _cred_path(self, user: str) -> Path:
        return self.user_dir(user) / "credentials.json"

    def credentials(self, user: str) -> dict[str, Any]:
        return _read_json(self._cred_path(user), {}) or {}

    def credential(self, user: str, name: str) -> dict[str, Any] | None:
        return self.credentials(user).get(name)

    def save_credential(self, user: str, name: str, kind: str, data: dict[str, Any]) -> None:
        import stat

        creds = self.credentials(user)
        old = (creds.get(name) or {}).get("data") or {}
        merged = {**old, **{k: v for k, v in data.items() if v not in (None, "")}}  # empty fields keep the old value
        creds[name] = {"type": kind, "data": merged, "updated": now_iso()}
        path = self._cred_path(user)
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix(".tmp")
        fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, stat.S_IRUSR | stat.S_IWUSR)
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            json.dump(creds, handle)
        os.replace(tmp, path)

    def delete_credential(self, user: str, name: str) -> bool:
        creds = self.credentials(user)
        if creds.pop(name, None) is None:
            return False
        _write_json(self._cred_path(user), creds)
        os.chmod(self._cred_path(user), 0o600)
        return True

    def state(self, user: str) -> dict[str, Any]:
        return _read_json(self.user_dir(user) / "state.json", {}) or {}

    def save_state(self, user: str, state: dict[str, Any]) -> None:
        _write_json(self.user_dir(user) / "state.json", state)


def schedule_due(params: dict[str, Any], last: float | None, now: datetime) -> bool:
    """Whether a schedule trigger should fire at ``now`` when it last fired at ``last`` (a timestamp; ``None``: never,
    which only starts the clock). Daily: once per day at HH:MM; a time missed while the app was closed fires once
    on the next check."""
    if last is None:
        return False
    if (params.get("mode") or "interval") == "interval":
        minutes = max(1, int(params.get("minutes") or 60))
        return now.timestamp() - last >= minutes * 60
    match = re.fullmatch(r"(\d{1,2}):(\d{2})", str(params.get("at") or "").strip())
    if not match or int(match.group(1)) > 23 or int(match.group(2)) > 59:
        return False
    slot = now.replace(hour=int(match.group(1)), minute=int(match.group(2)), second=0, microsecond=0)
    if slot > now:
        slot -= timedelta(days=1)
    return last < slot.timestamp()


class Automations:
    """The store, the model cache, the runs in progress, and the scheduler."""

    def __init__(self, studio_home: Path, outputs_dir: Path) -> None:
        self.store = Store(studio_home / "automations")
        self.outputs_dir = outputs_dir
        self.models = ModelBox(outputs_dir)
        self._busy: set[str] = set()
        self._busy_lock = threading.Lock()
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self._seen: dict[str, dict[str, float]] = {}  # workflow -> {file: mtime} for folder triggers

    # ---------------------------------------------------------------- running
    def services(self, user: str, depth: int = 0) -> dict[str, Any]:
        """What nodes may ask of Vixana while they run: another automation, a saved credential."""
        def run_workflow(wid: str, rows: list[dict[str, Any]]) -> tuple[dict[str, Any], pd.DataFrame | None]:
            if depth >= 5:
                raise RuntimeError("automations call each other more than 5 deep")
            target = self.store.get(user, wid)
            if target is None:
                return {"status": "error", "error": f"no automation {wid}"}, None
            return self.start_run(user, target, trigger="called", rows=pd.DataFrame(rows) if rows else None,
                                  wait=True, depth=depth + 1)

        return {"run_workflow": run_workflow, "credential": lambda name: self.store.credential(user, name)}

    def start_run(self, user: str, workflow: dict[str, Any], *, trigger: str, rows: pd.DataFrame | None = None,
                  source_file: str | None = None, wait: bool = False, until: str | None = None,
                  depth: int = 0) -> tuple[dict[str, Any], pd.DataFrame | None]:
        """Run ``workflow`` (in this thread when ``wait``, else in a new one). Refuses while it is already running."""
        wid = workflow["id"]
        exclusive = trigger not in ("webhook", "called", "chat", "form")  # those calls may overlap; each is its own run
        with self._busy_lock:
            if exclusive and wid in self._busy:
                raise RuntimeError("this automation is already running")
            if exclusive:
                self._busy.add(wid)
        run_id = f"r{time.strftime('%Y%m%d-%H%M%S')}-{secrets.token_hex(3)}"
        first = {"id": run_id, "workflow_id": wid, "workflow_name": workflow.get("name"), "trigger": trigger,
                 "source_file": source_file, "started_at": now_iso(), "finished_at": None, "status": "running",
                 "error": None, "nodes": {}}
        self.store.save_run(user, wid, first)
        result: dict[str, Any] = {}
        last_write = [0.0]

        def progress(record: dict[str, Any]) -> None:
            if time.monotonic() - last_write[0] > 0.4:
                last_write[0] = time.monotonic()
                self.store.save_run(user, wid, record)

        def work() -> None:
            try:
                record, answer = execute(workflow, trigger=trigger, files_dir=self.store.files_dir(user),
                                         models=self.models, trigger_rows=rows, source_file=source_file,
                                         run_id=run_id, on_update=progress, until=until, user=user,
                                         services=self.services(user, depth))
            except Exception as exc:  # noqa: BLE001 - never lose a run silently
                log.exception("automation %s failed", wid)
                record, answer = {**first, "status": "error", "error": f"{type(exc).__name__}: {exc}",
                                  "finished_at": now_iso()}, None
            finally:
                if exclusive:
                    with self._busy_lock:
                        self._busy.discard(wid)
            self.store.save_run(user, wid, record)
            result.update(record=record, answer=answer)
            if record.get("status") == "error" and trigger != "error":
                self._on_failure(user, workflow, record)

        if wait:
            work()
            return result["record"], result.get("answer")
        threading.Thread(target=work, daemon=True, name=f"automation-{wid}").start()
        return first, None

    def _on_failure(self, user: str, workflow: dict[str, Any], record: dict[str, Any]) -> None:
        """Start every active automation with an Error trigger (not for itself)."""
        for other in self.store.list(user):
            trig = trigger_of(other)
            if (other.get("active") and trig and trig["type"] == "trigger.error" and other["id"] != workflow["id"]):
                failed_node = next((n for n in (record.get("nodes") or {}).values() if n.get("status") == "error"), {})
                row = {"workflow": {"id": workflow["id"], "name": workflow.get("name")},
                       "execution": {"id": record["id"], "error": record.get("error"),
                                     "lastNodeExecuted": failed_node.get("name")}}
                try:
                    self.start_run(user, other, trigger="error", rows=pd.DataFrame([row]))
                except RuntimeError:
                    pass

    def running(self, wid: str) -> bool:
        with self._busy_lock:
            return wid in self._busy

    # ---------------------------------------------------------------- scheduler
    def start(self) -> None:
        if self._thread is None or not self._thread.is_alive():
            self._stop.clear()
            self._thread = threading.Thread(target=self._loop, daemon=True, name="vixana-automations")
            self._thread.start()

    def stop(self) -> None:
        self._stop.set()

    def _loop(self) -> None:
        while not self._stop.wait(TICK):
            try:
                self.tick()
            except Exception:  # noqa: BLE001 - the scheduler must keep going
                log.exception("automation scheduler tick failed")

    def tick(self, now: datetime | None = None) -> list[str]:
        """Start every due workflow once; returns the ids started (for tests)."""
        now = now or datetime.now()
        started: list[str] = []
        for user in self.store.owners():
            state = self.store.state(user)
            changed = False
            for workflow in self.store.list(user):
                trigger = trigger_of(workflow)
                if not workflow.get("active") or trigger is None or self.running(workflow["id"]):
                    continue
                params = {**{p["key"]: p["default"] for p in SPECS[trigger["type"]]["params"]},
                          **(trigger.get("params") or {})}
                wid = workflow["id"]
                if trigger["type"] == "trigger.schedule":
                    entry = state.setdefault(wid, {})
                    if entry.get("schedule_key") != json.dumps(params, sort_keys=True):  # new or changed schedule
                        entry.update(schedule_key=json.dumps(params, sort_keys=True), last=now.timestamp())
                        changed = True
                    elif schedule_due(params, entry.get("last"), now):
                        entry["last"] = now.timestamp()
                        changed = True
                        try:
                            self.start_run(user, workflow, trigger="schedule")
                            started.append(wid)
                        except RuntimeError:  # a manual run started meanwhile; this slot is skipped
                            pass
                elif trigger["type"] == "trigger.folder":
                    for path in self._new_files(wid, params, now):
                        try:
                            from vixana_cli.data import read_table
                            rows = read_table(path)
                        except Exception as exc:  # noqa: BLE001 - recorded as a failed run
                            stamp = now_iso()
                            self.store.save_run(user, wid, {
                                "id": f"r{time.strftime('%Y%m%d-%H%M%S')}-{secrets.token_hex(3)}",
                                "workflow_id": wid, "workflow_name": workflow.get("name"), "trigger": "folder",
                                "source_file": str(path), "started_at": stamp, "finished_at": stamp,
                                "status": "error", "error": f"cannot read {path.name}: {exc}", "nodes": {}})
                            continue
                        try:  # in this thread, so files are handled one by one, in order
                            self.start_run(user, workflow, trigger="folder", rows=rows, source_file=str(path),
                                           wait=True)
                            started.append(wid)
                        except RuntimeError:
                            self._seen.get(self._folder_key(wid, params), {}).pop(str(path), None)  # next tick
            if changed:
                self.store.save_state(user, state)
        return started

    @staticmethod
    def _folder_key(wid: str, params: dict[str, Any]) -> str:
        return f"{wid}:{Path(str(params.get('folder') or '')).expanduser()}:{params.get('pattern') or '*.csv'}"

    def _new_files(self, wid: str, params: dict[str, Any], now: datetime) -> list[Path]:
        folder = Path(str(params.get("folder") or "")).expanduser()
        if not str(params.get("folder") or "").strip() or not folder.is_dir():
            return []
        pattern = str(params.get("pattern") or "*.csv")
        current: dict[str, float] = {}
        for p in folder.iterdir():
            if p.is_file() and fnmatch.fnmatch(p.name, pattern):
                current[str(p)] = p.stat().st_mtime
        key = self._folder_key(wid, params)
        if key not in self._seen:
            self._seen[key] = {} if params.get("existing") else dict(current)
        seen = self._seen[key]
        fresh = [Path(f) for f, m in sorted(current.items(), key=lambda kv: kv[1])
                 if seen.get(f) != m and now.timestamp() - m >= FILE_SETTLE_SECONDS]
        for f in fresh:
            seen[str(f)] = current[str(f)]
        return fresh

    def check_active(self, workflow: dict[str, Any]) -> None:
        """An automation can be switched on only if it can run."""
        if workflow.get("active"):
            validate(workflow)
            if trigger_of(workflow)["type"] == "trigger.manual":
                raise WorkflowError("a Manual trigger runs only when you press Run; to run on its own, start "
                                    "with another trigger (Schedule, Webhook, Folder, Form, Chat, ...)")
