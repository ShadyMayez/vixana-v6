"""Runs an automation: checks the graph, then runs each node once the nodes it reads from are done.

Independent branches run at the same time (a small thread pool). A node whose input tables are all empty is
skipped, except a trigger or a data source; a node that fails stops the nodes that read from it, and the rest of
the workflow still finishes. Each node's status, time, row counts, first rows and error go into the run record.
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

from .nodes import SPECS, TRIGGERS, ModelBox, NodeContext, NodeError, RUNNERS, params_with_defaults, records

MAX_WORKERS = 4
PREVIEW_ROWS = 20
MAX_NODES = 200


class WorkflowError(ValueError):
    """The workflow cannot run as drawn; the message says why."""


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def validate(workflow: dict[str, Any]) -> list[str]:
    """Node ids in an order that respects every connection; raises ``WorkflowError`` when the graph is wrong."""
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
    incoming: dict[str, set[str]] = {nid: set() for nid in by_id}
    outgoing: dict[str, set[str]] = {nid: set() for nid in by_id}
    for edge in edges:
        source, target = by_id.get(edge.get("source")), by_id.get(edge.get("target"))
        if source is None or target is None:
            raise WorkflowError("a connection points at a node that does not exist")
        if edge.get("port", "main") not in SPECS[source["type"]]["outputs"]:
            raise WorkflowError(f"{source.get('name') or source['id']} has no output {edge.get('port')!r}")
        inputs = SPECS[target["type"]]["inputs"]
        if not inputs:
            raise WorkflowError(f"{target.get('name') or target['id']} takes no input")
        if (edge.get("target_port") or inputs[0]) not in inputs:
            raise WorkflowError(f"{target.get('name') or target['id']} has no input {edge.get('target_port')!r}")
        if source["id"] == target["id"]:
            raise WorkflowError("a node cannot connect to itself")
        incoming[target["id"]].add(source["id"])
        outgoing[source["id"]].add(target["id"])
    for node in nodes:
        spec = SPECS[node["type"]]
        if spec["inputs"] and not spec.get("optional_input") and not incoming[node["id"]]:
            raise WorkflowError(f"{node.get('name') or spec['label']} has nothing connected to its input")
        for p in spec["params"]:
            show_if = p.get("show_if") or {}
            params = params_with_defaults(node)
            visible = all(params.get(k) == v for k, v in show_if.items())
            if p.get("required") and visible and not str(params.get(p["key"]) or "").strip():
                raise WorkflowError(f"{node.get('name') or spec['label']}: {p['label']} is required")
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
    if len(order) != len(nodes):
        raise WorkflowError("the connections make a loop; automations run one way, from the trigger on")
    return order


def target_port(edge: dict[str, Any], target_type: str) -> str:
    inputs = SPECS[target_type]["inputs"]
    return edge.get("target_port") or (inputs[0] if inputs else "in")


def preview(df: pd.DataFrame) -> dict[str, Any]:
    return {"rows": records(df.head(PREVIEW_ROWS)), "columns": [str(c) for c in df.columns], "count": int(len(df))}


def execute(workflow: dict[str, Any], *, trigger: str, files_dir: Path, models: ModelBox,
            trigger_rows: pd.DataFrame | None = None, source_file: str | None = None,
            run_id: str | None = None, on_update: Any = None) -> tuple[dict[str, Any], pd.DataFrame | None]:
    """Run ``workflow`` once. Returns the run record and the table for a webhook's answer (the Respond node's
    rows, else the last finished node's)."""
    run_id = run_id or f"r{time.strftime('%Y%m%d-%H%M%S')}-{uuid.uuid4().hex[:6]}"
    record: dict[str, Any] = {"id": run_id, "workflow_id": workflow.get("id"), "workflow_name": workflow.get("name"),
                              "trigger": trigger, "source_file": source_file, "started_at": now_iso(),
                              "finished_at": None, "status": "running", "error": None, "nodes": {}}
    try:
        order = validate(workflow)
    except WorkflowError as exc:
        record.update(status="error", error=str(exc), finished_at=now_iso())
        return record, None
    by_id = {n["id"]: n for n in workflow["nodes"]}
    edges = workflow.get("edges") or []
    ctx = NodeContext(run_id=run_id, trigger=trigger, files_dir=files_dir, models=models,
                      trigger_rows=trigger_rows, source_file=source_file)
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
            if e["target"] != nid:
                continue
            fed = True
            table = outputs.get(e["source"], {}).get(e.get("port") or "main")
            if table is not None:
                parts.setdefault(target_port(e, by_id[nid]["type"]), []).append(table)
        tables = {port: (ts[0] if len(ts) == 1 else pd.concat(ts, ignore_index=True, sort=False))
                  for port, ts in parts.items()}
        return tables, sum(len(t) for t in tables.values()), fed

    def run_node(nid: str, tables: dict[str, pd.DataFrame]) -> dict[str, pd.DataFrame]:
        node = by_id[nid]
        return RUNNERS[node["type"]](node, params_with_defaults(node), tables, ctx)

    def upstream(nid: str) -> list[str]:
        return [e["source"] for e in edges if e["target"] == nid]

    started_at: dict[str, float] = {}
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
                spec = SPECS[by_id[nid]["type"]]
                if fed and total == 0:
                    state[nid] = "skipped"
                    entry.update(status="skipped", rows_in=0, note="no rows reached this node")
                    outputs[nid] = {port: pd.DataFrame() for port in spec["outputs"]}
                    continue
                state[nid] = "running"
                entry.update(status="running", rows_in=total)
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
                    state[nid] = "error"
                    entry.update(status="error", error=str(exc))
                    continue
                except Exception as exc:  # noqa: BLE001 - a bug or an engine error: keep it on the node
                    state[nid] = "error"
                    entry.update(status="error", error=f"{type(exc).__name__}: {exc}",
                                 trace=traceback.format_exc(limit=6))
                    continue
                outputs[nid] = result
                state[nid] = "success"
                last_finished.append(nid)
                entry.update(status="success", outputs={port: preview(df) for port, df in result.items()},
                             rows_out=sum(len(df) for df in result.values()))
            if on_update:
                on_update(record)
    models.finish()
    for nid, texts in ctx.notes.items():
        record["nodes"][nid]["notes"] = texts
    failed = [nid for nid, s in state.items() if s == "error"]
    record["status"] = "error" if failed else "success"
    if failed:
        first = record["nodes"][failed[0]]
        record["error"] = f"{first['name'] or by_id[failed[0]]['type']}: {first.get('error')}"
    record["finished_at"] = now_iso()
    answer = ctx.response
    if answer is None and last_finished:
        tables = outputs.get(last_finished[-1]) or {}
        answer = next(iter(tables.values()), None)
    return record, answer
