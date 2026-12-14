"""Runs an automation: checks the graph, then runs each node once the nodes it reads from are done.

- Independent branches run at the same time (a small thread pool).
- A node whose input tables are all empty is skipped (unless its *Always output data* setting is on).
- A failing node stops the nodes after it, unless its *On error* setting says *continue* (its input goes on, with an
  ``error`` column) or *error output* (those rows leave through an extra ``error`` output).
- AI sub-nodes (chat model, memory, tools) do not run on their own: the AI node they are attached to uses them.
- ``until``: run only that node and the nodes before it (the editor's *Execute step*).

Each node's status, time, row counts, first rows and error go into the run record.
"""

from __future__ import annotations

import time
import traceback
import uuid
from concurrent.futures import FIRST_COMPLETED, Future, ThreadPoolExecutor, wait
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import pandas as pd

from .nodes import (SPECS, TRIGGERS, ModelBox, NodeContext, NodeError, RUNNERS, node_inputs, node_outputs,
                    params_with_defaults, records)

MAX_WORKERS = 4
PREVIEW_ROWS = 50
MAX_NODES = 300
NODE_ITEMS_KEPT = 2000


class WorkflowError(ValueError):
    """The workflow cannot run as drawn; the message says why."""


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def is_sub(node: dict[str, Any]) -> bool:
    return bool(SPECS.get(node.get("type"), {}).get("sub"))


def is_ai_edge(edge: dict[str, Any]) -> bool:
    return (edge.get("port") or "main") == "ai"


def validate(workflow: dict[str, Any]) -> list[str]:
    """Node ids (data nodes only) in an order that respects every connection; raises ``WorkflowError`` when the
    graph is wrong."""
    nodes = workflow.get("nodes") or []
    edges = workflow.get("edges") or []
    if not nodes:
        raise WorkflowError("the automation has no nodes")
    if len(nodes) > MAX_NODES:
        raise WorkflowError(f"at most {MAX_NODES} nodes")
    by_id: dict[str, dict] = {}
    for node in nodes:
        if node.get("type") not in SPECS:
            raise WorkflowError(f"unknown node type {node.get('type')!r}")
        if not node.get("id") or node["id"] in by_id:
            raise WorkflowError("every node needs its own id")
        by_id[node["id"]] = node
    triggers = [n for n in nodes if n["type"] in TRIGGERS]
    if len(triggers) != 1:
        raise WorkflowError("an automation needs exactly one trigger" if not triggers
                            else "an automation can have only one trigger")
    data_ids = [n["id"] for n in nodes if not is_sub(n)]
    incoming: dict[str, set[str]] = {nid: set() for nid in data_ids}
    outgoing: dict[str, set[str]] = {nid: set() for nid in data_ids}
    for edge in edges:
        source, target = by_id.get(edge.get("source")), by_id.get(edge.get("target"))
        if source is None or target is None:
            raise WorkflowError("a connection points at a node that does not exist")
        if source["id"] == target["id"]:
            raise WorkflowError("a node cannot connect to itself")
        tspec = SPECS[target["type"]]
        if is_ai_edge(edge):
            kind = SPECS[source["type"]].get("sub")
            if not kind or kind not in (tspec.get("ai_inputs") or []) or (edge.get("target_port") or kind) != kind:
                raise WorkflowError(f"{source.get('name')} cannot attach to {target.get('name')}")
            continue
        if is_sub(source) or is_sub(target):
            raise WorkflowError(f"{source.get('name')}: AI sub-nodes attach only to an AI node's ports below it")
        if (edge.get("port") or "main") not in node_outputs(source):
            raise WorkflowError(f"{source.get('name') or source['id']} has no output {edge.get('port')!r}")
        inputs = node_inputs(target)
        if not inputs:
            raise WorkflowError(f"{target.get('name') or target['id']} takes no input")
        if (edge.get("target_port") or inputs[0]) not in inputs:
            raise WorkflowError(f"{target.get('name') or target['id']} has no input {edge.get('target_port')!r}")
        incoming[target["id"]].add(source["id"])
        outgoing[source["id"]].add(target["id"])
    for node in nodes:
        spec = SPECS[node["type"]]
        name = node.get("name") or spec["label"]
        if is_sub(node):
            continue
        if node_inputs(node) and not spec.get("optional_input") and not incoming[node["id"]]:
            raise WorkflowError(f"{name} has nothing connected to its input")
        for kind in spec.get("ai_required") or []:
            if not any(e.get("target") == node["id"] and is_ai_edge(e) and
                       SPECS[by_id[e["source"]]["type"]].get("sub") == kind for e in edges):
                raise WorkflowError(f"{name} needs a {kind.replace('_', ' ')} attached below it")
        params = params_with_defaults(node)
        for p in spec["params"]:
            show_if = p.get("show_if") or {}
            visible = all(params.get(k) == v for k, v in show_if.items())
            if p.get("required") and visible and not str(params.get(p["key"]) or "").strip():
                raise WorkflowError(f"{name}: {p['label']} is required")
    order: list[str] = []
    waiting = {nid: len(src) for nid, src in incoming.items()}
    ready = [nid for nid, n in waiting.items() if n == 0]
    while ready:
        nid = ready.pop(0)
        order.append(nid)
        for nxt in sorted(outgoing[nid]):
            waiting[nxt] -= 1
            if waiting[nxt] == 0:
                ready.append(nxt)
    if len(order) != len(data_ids):
        raise WorkflowError("the connections make a loop; automations run one way, from the trigger on")
    return order


def target_port(edge: dict[str, Any], target: dict[str, Any]) -> str:
    inputs = node_inputs(target)
    return edge.get("target_port") or (inputs[0] if inputs else "in")


def preview(df: pd.DataFrame) -> dict[str, Any]:
    return {"rows": records(df.head(PREVIEW_ROWS)), "columns": [str(c) for c in df.columns], "count": int(len(df))}


def ancestors(edges: list[dict[str, Any]], nid: str) -> set[str]:
    seen, stack = {nid}, [nid]
    while stack:
        cur = stack.pop()
        for e in edges:
            if e["target"] == cur and not is_ai_edge(e) and e["source"] not in seen:
                seen.add(e["source"])
                stack.append(e["source"])
    return seen


def _settings(node: dict[str, Any]) -> dict[str, Any]:
    return {"always_output": False, "execute_once": False, "retry": False, "max_tries": 3, "wait_ms": 1000,
            "on_error": "stop", **(node.get("settings") or {})}


def execute(workflow: dict[str, Any], *, trigger: str, files_dir: Path, models: ModelBox,
            trigger_rows: pd.DataFrame | None = None, source_file: str | None = None,
            run_id: str | None = None, on_update: Any = None, until: str | None = None,
            user: str = "local", services: dict[str, Any] | None = None) -> tuple[dict[str, Any], pd.DataFrame | None]:
    """Run ``workflow`` once. Returns the run record and the table for a webhook's answer (the Respond node's
    rows, else the last finished node's)."""
    run_id = run_id or f"r{time.strftime('%Y%m%d-%H%M%S')}-{uuid.uuid4().hex[:6]}"
    record: dict[str, Any] = {"id": run_id, "workflow_id": workflow.get("id"), "workflow_name": workflow.get("name"),
                              "trigger": trigger, "source_file": source_file, "started_at": now_iso(),
                              "finished_at": None, "status": "running", "error": None, "nodes": {}, "until": until}
    try:
        order = validate(workflow)
    except WorkflowError as exc:
        record.update(status="error", error=str(exc), finished_at=now_iso())
        return record, None
    by_id = {n["id"]: n for n in workflow["nodes"]}
    edges = [e for e in workflow.get("edges") or [] if not is_ai_edge(e)]
    if until:
        if until not in by_id:
            record.update(status="error", error="that node is not in this automation", finished_at=now_iso())
            return record, None
        keep = ancestors(edges, until)
        order = [nid for nid in order if nid in keep]
    attachments: dict[str, dict[str, list[dict[str, Any]]]] = {}
    for e in workflow.get("edges") or []:
        if is_ai_edge(e) and e["source"] in by_id and e["target"] in by_id:
            sub = by_id[e["source"]]
            attachments.setdefault(e["target"], {}).setdefault(SPECS[sub["type"]]["sub"], []).append(sub)
    ctx = NodeContext(run_id=run_id, trigger=trigger, files_dir=files_dir, models=models, trigger_rows=trigger_rows,
                      source_file=source_file, workflow={"id": workflow.get("id"), "name": workflow.get("name")},
                      user=user, attachments=attachments, services=services or {})
    outputs: dict[str, dict[str, pd.DataFrame]] = {}
    state: dict[str, str] = {nid: "waiting" for nid in order}
    last_finished: list[str] = []
    for nid in order:
        node = by_id[nid]
        record["nodes"][nid] = {"status": "waiting", "type": node["type"], "name": node.get("name") or ""}

    def inputs_of(nid: str) -> tuple[dict[str, pd.DataFrame], int, bool]:
        """The node's input tables, their row total, and whether any connection fed it at all."""
        parts: dict[str, list[pd.DataFrame]] = {}
        fed = False
        for e in edges:
            if e["target"] != nid or e["source"] not in state:
                continue
            fed = True
            table = outputs.get(e["source"], {}).get(e.get("port") or "main")
            if table is not None:
                parts.setdefault(target_port(e, by_id[nid]), []).append(table)
        tables = {port: (ts[0] if len(ts) == 1 else pd.concat(ts, ignore_index=True, sort=False))
                  for port, ts in parts.items()}
        return tables, sum(len(t) for t in tables.values()), fed

    def run_node(nid: str, tables: dict[str, pd.DataFrame]) -> dict[str, pd.DataFrame]:
        node = by_id[nid]
        settings = _settings(node)
        if node.get("disabled"):  # deactivated: the rows go through unchanged
            joined = pd.concat(list(tables.values()), ignore_index=True, sort=False) if tables else pd.DataFrame()
            outs = node_outputs(node)
            return {outs[0] if outs else "main": joined}
        if settings["execute_once"]:
            tables = {port: t.head(1) for port, t in tables.items()}
        tries = max(1, int(settings["max_tries"])) if settings["retry"] else 1
        result: dict[str, pd.DataFrame] = {}
        for attempt in range(tries):
            try:
                result = RUNNERS[node["type"]](node, params_with_defaults(node), tables, ctx)
                break
            except Exception:
                if attempt + 1 >= tries:
                    raise
                ctx.note(nid, f"try {attempt + 1} failed; trying again")
                time.sleep(min(max(0, int(settings["wait_ms"])), 60000) / 1000)
        if settings["always_output"]:
            outs = node_outputs(node)
            main = outs[0] if outs else "main"
            if result.get(main) is None or len(result[main]) == 0:
                result = {**result, main: pd.DataFrame([{}])}
        return result

    def upstream(nid: str) -> list[str]:
        return [e["source"] for e in edges if e["target"] == nid and e["source"] in state]

    def failed(nid: str, entry: dict[str, Any], message: str, tables: dict[str, pd.DataFrame]) -> None:
        on_error = _settings(by_id[nid])["on_error"]
        if on_error in ("continue", "error_output"):
            rows = pd.concat(list(tables.values()), ignore_index=True, sort=False) if tables else pd.DataFrame([{}])
            rows = rows.copy()
            rows["error"] = message
            outs = node_outputs(by_id[nid])
            result = {port: pd.DataFrame() for port in outs}
            result["error" if on_error == "error_output" else (outs[0] if outs else "main")] = rows
            outputs[nid] = result
            state[nid] = "success"
            last_finished.append(nid)
            entry.update(status="success", error=message, outputs={p: preview(df) for p, df in result.items()},
                         rows_out=sum(len(df) for df in result.values()))
            return
        state[nid] = "error"
        entry.update(status="error", error=message)

    started_at: dict[str, float] = {}
    inputs_seen: dict[str, dict[str, pd.DataFrame]] = {}
    with ThreadPoolExecutor(max_workers=MAX_WORKERS, thread_name_prefix=f"auto-{run_id}") as pool:
        running: dict[Future, str] = {}
        while True:
            for nid in order:
                if state[nid] != "waiting":
                    continue
                ups = upstream(nid)
                if any(state[u] in ("waiting", "running") for u in ups):
                    continue
                entry = record["nodes"][nid]
                if any(state[u] in ("error", "blocked") for u in ups):
                    state[nid] = "blocked"
                    entry.update(status="blocked", error="an earlier node failed")
                    continue
                tables, total, fed = inputs_of(nid)
                node = by_id[nid]
                if fed and total == 0 and not _settings(node)["always_output"]:
                    state[nid] = "skipped"
                    entry.update(status="skipped", rows_in=0, note="no rows reached this node")
                    outputs[nid] = {port: pd.DataFrame() for port in node_outputs(node)}
                    continue
                state[nid] = "running"
                entry.update(status="running", rows_in=total)
                inputs_seen[nid] = tables
                started_at[nid] = time.perf_counter()
                if on_update:
                    on_update(record)
                running[pool.submit(run_node, nid, tables)] = nid
            if not running:
                break
            done, _ = wait(running, return_when=FIRST_COMPLETED)
            for future in done:
                nid = running.pop(future)
                entry = record["nodes"][nid]
                entry["seconds"] = round(time.perf_counter() - started_at[nid], 3)
                try:
                    result = future.result()
                except NodeError as exc:
                    failed(nid, entry, str(exc), inputs_seen.get(nid, {}))
                    continue
                except Exception as exc:  # noqa: BLE001 - a bug or an engine error: keep it on the node
                    failed(nid, entry, f"{type(exc).__name__}: {exc}", inputs_seen.get(nid, {}))
                    entry.setdefault("trace", traceback.format_exc(limit=6))
                    continue
                outputs[nid] = result
                state[nid] = "success"
                last_finished.append(nid)
                name = by_id[nid].get("name") or nid
                main = next(iter(result.values()), pd.DataFrame())
                with ctx.lock:
                    ctx.node_items[name] = records(main.head(NODE_ITEMS_KEPT))
                entry.update(status="success", outputs={port: preview(df) for port, df in result.items()},
                             rows_out=sum(len(df) for df in result.values()))
            if on_update:
                on_update(record)
    for nid, texts in ctx.notes.items():
        if nid in record["nodes"]:
            record["nodes"][nid]["notes"] = texts
    failed_ids = [nid for nid, s in state.items() if s == "error"]
    record["status"] = "error" if failed_ids else "success"
    if failed_ids:
        first = record["nodes"][failed_ids[0]]
        record["error"] = f"{first['name'] or by_id[failed_ids[0]]['type']}: {first.get('error')}"
    record["finished_at"] = now_iso()
    answer = ctx.response
    if answer is None and last_finished:
        tables = outputs.get(last_finished[-1]) or {}
        answer = next(iter(tables.values()), None)
    return record, answer
