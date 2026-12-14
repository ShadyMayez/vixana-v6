"""The node types of a Vixana automation: what each one takes, its parameters, and what it does.

A node gets one table (pandas DataFrame) per input port and returns one table per output port. ``CATALOG`` is what
the Studio's editor reads to draw the node list and each node's form; ``RUNNERS`` holds the code.
"""

from __future__ import annotations

import contextlib
import json
import re
import threading
import urllib.error
import urllib.request
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any, Callable, Iterator

import numpy as np
import pandas as pd

from .expressions import evaluate

TRIGGERS = ("trigger.manual", "trigger.schedule", "trigger.webhook", "trigger.folder", "trigger.form", "trigger.chat",
            "trigger.error", "trigger.called")
OPERATORS = ["==", "!=", ">", ">=", "<", "<=", "contains", "starts with", "is empty", "is not empty", "is one of"]
HTTP_TIMEOUT_MAX = 120
MAX_RESPONSE_BYTES = 50 * 1024 * 1024


class NodeError(Exception):
    """A node could not do its work; the message is shown on the node in the editor."""


@dataclass
class NodeContext:
    run_id: str
    trigger: str
    files_dir: Path
    models: "ModelBox"
    trigger_rows: pd.DataFrame | None = None
    source_file: str | None = None
    response: pd.DataFrame | None = None
    notes: dict[str, list[str]] = field(default_factory=dict)
    lock: threading.Lock = field(default_factory=threading.Lock)
    workflow: dict[str, Any] = field(default_factory=dict)
    user: str = "local"
    node_items: dict[str, list[dict[str, Any]]] = field(default_factory=dict)  # node name -> its items, for $('…')
    attachments: dict[str, dict[str, list[dict[str, Any]]]] = field(default_factory=dict)  # agent -> kind -> sub-nodes
    services: dict[str, Any] = field(default_factory=dict)  # run another workflow, credentials, …

    def note(self, node_id: str, text: str) -> None:
        with self.lock:
            self.notes.setdefault(node_id, []).append(text)

    def scope(self, item: dict[str, Any], index: int) -> Any:
        from .templating import Scope

        return Scope(item, index, self.workflow, self.run_id, self.node_items)


# ------------------------------------------------------------------------------------------------ catalog
def P(key: str, label: str, kind: str, default: Any = None, **extra: Any) -> dict[str, Any]:
    return {"key": key, "label": label, "kind": kind, "default": default, **extra}


CONDITION_PARAMS = [
    P("column", "Column", "text", "", required=True, placeholder="support_calls"),
    P("operator", "Is", "select", ">", options=OPERATORS),
    P("value", "Value", "text", "", placeholder="3", help="For “is one of”: values separated by commas."),
]

CATALOG: list[dict[str, Any]] = [
    {"type": "trigger.manual", "label": "Manual", "group": "Triggers", "icon": "play", "inputs": [],
     "outputs": ["main"], "description": "Starts when you press Run.", "params": []},
    {"type": "trigger.schedule", "label": "Schedule", "group": "Triggers", "icon": "clock", "inputs": [],
     "outputs": ["main"], "description": "Starts on a timer while the automation is on.",
     "params": [P("mode", "Repeat", "select", "interval", options=["interval", "daily"]),
                P("minutes", "Every (minutes)", "integer", 60, min=1, show_if={"mode": "interval"}),
                P("at", "At (HH:MM, this computer's time)", "time", "08:00", show_if={"mode": "daily"})]},
    {"type": "trigger.webhook", "label": "Webhook", "group": "Triggers", "icon": "webhook", "inputs": [],
     "outputs": ["main"], "description": "Starts when a program on this computer posts JSON rows to its address.",
     "params": []},
    {"type": "trigger.folder", "label": "Folder", "group": "Triggers", "icon": "folder", "inputs": [],
     "outputs": ["main"], "description": "Starts for each new or changed file in a folder; passes on its rows.",
     "params": [P("folder", "Folder", "path", "", required=True, placeholder="~/Vixana/inbox"),
                P("pattern", "File names", "text", "*.csv"),
                P("existing", "Also process files already there", "bool", False)]},
    {"type": "data.read", "label": "Read file", "group": "Data", "icon": "file-in", "inputs": ["in"],
     "optional_input": True, "outputs": ["main"],
     "description": "Reads a CSV, TSV, Parquet, JSON or Excel file. Empty path: the file that started the run.",
     "params": [P("path", "File", "path", "", placeholder="~/data/customers.csv")]},
    {"type": "data.http", "label": "HTTP request", "group": "Data", "icon": "globe", "inputs": ["in"],
     "optional_input": True, "outputs": ["main"], "description": "Calls a URL; a JSON answer becomes rows.",
     "params": [P("method", "Method", "select", "GET", options=["GET", "POST"]),
                P("url", "URL", "text", "", required=True, placeholder="https://example.com/api/items"),
                P("send_rows", "Send the incoming rows as JSON", "bool", False, show_if={"method": "POST"}),
                P("headers", "Headers (JSON)", "json", "{}"),
                P("path", "Rows are at (dot path)", "text", "", placeholder="data.items"),
                P("timeout", "Time limit (seconds)", "integer", 30, min=1, max=HTTP_TIMEOUT_MAX)]},
    {"type": "data.rows", "label": "Rows", "group": "Data", "icon": "rows", "inputs": ["in"], "optional_input": True,
     "outputs": ["main"], "description": "Rows you type in, as a JSON list of objects.",
     "params": [P("rows", "Rows (JSON)", "json", '[\n  {"name": "example", "value": 1}\n]')]},
    {"type": "transform.columns", "label": "Columns", "group": "Transform", "icon": "columns", "inputs": ["in"],
     "outputs": ["main"], "description": "Keeps, drops or renames columns.",
     "params": [P("mode", "Columns listed are", "select", "kept", options=["kept", "dropped"]),
                P("columns", "Columns (comma separated; empty: all)", "text", ""),
                P("rename", "Rename (old: new, …)", "text", "", placeholder="churned_prediction: churn")]},
    {"type": "transform.filter", "label": "Filter", "group": "Transform", "icon": "filter", "inputs": ["in"],
     "outputs": ["main"], "description": "Keeps the rows that meet a condition.", "params": CONDITION_PARAMS},
    {"type": "transform.formula", "label": "Formula", "group": "Transform", "icon": "sigma", "inputs": ["in"],
     "outputs": ["main"], "description": "Adds or replaces a column computed from other columns.",
     "params": [P("column", "New column", "text", "result", required=True),
                P("expression", "Expression", "expression", "", required=True,
                  placeholder="where(churned_p_Yes > 0.5, 'call', 'keep')",
                  help="Columns by name (`with spaces` in backticks); + - * / ** %, comparisons, and, or, not, "
                       "x if c else y; functions abs round log exp sqrt minimum maximum where isnull notnull number "
                       "text lower upper length.")]},
    {"type": "transform.sort", "label": "Sort and limit", "group": "Transform", "icon": "sort", "inputs": ["in"],
     "outputs": ["main"], "description": "Sorts by a column and keeps the first rows.",
     "params": [P("column", "Sort by", "text", ""), P("descending", "Largest first", "bool", True),
                P("limit", "Keep the first (0: all)", "integer", 0, min=0)]},
    {"type": "transform.merge", "label": "Merge", "group": "Transform", "icon": "merge", "inputs": ["a", "b"],
     "outputs": ["main"],
     "description": "Stacks two inputs, puts their columns side by side (same rows), or joins them on a key column.",
     "params": [P("mode", "How", "select", "stack", options=["stack", "side by side", "join"]),
                P("key", "Key column", "text", "", show_if={"mode": "join"}),
                P("how", "Keep", "select", "inner", options=["inner", "left", "outer"], show_if={"mode": "join"})]},
    {"type": "logic.condition", "label": "Condition", "group": "Logic", "icon": "split", "inputs": ["in"],
     "outputs": ["true", "false"], "description": "Sends each row to “true” or “false”.", "params": CONDITION_PARAMS},
    {"type": "model.predict", "label": "Vixana model", "group": "Models", "icon": "vixana", "inputs": ["in"],
     "outputs": ["main"],
     "description": "Predicts with a model trained in a Vixana experiment (no retraining) and adds its columns.",
     "params": [P("source", "Model from", "select", "experiment", options=["experiment", "file"]),
                P("run_id", "Experiment", "model", "", show_if={"source": "experiment"}),
                P("file", "Model file (.vixana)", "path", "", show_if={"source": "file"}),
                P("prefix", "Column prefix", "text", None,
                  help="Put before the new columns, so models in one automation do not overwrite each other. "
                       "Empty: the node's name."),
                P("probabilities", "Add class probabilities", "bool", True),
                P("missing", "Missing feature columns", "select", "empty", options=["empty", "stop"])]},
    {"type": "output.write", "label": "Write file", "group": "Output", "icon": "file-out", "inputs": ["in"],
     "outputs": ["main"], "description": "Writes the rows to a file and passes them on.",
     "params": [P("path", "File", "path", "", required=True, placeholder="~/Vixana/out/scored-{date}.csv",
                  help="{date}, {time}, {run} and {source} (the name of the file that started the run) are "
                       "filled in."),
                P("mode", "If the file exists", "select", "overwrite", options=["overwrite", "append"])]},
    {"type": "output.http", "label": "HTTP send", "group": "Output", "icon": "send", "inputs": ["in"],
     "outputs": ["main"], "description": "Posts the rows as JSON ({\"rows\": […]}) to a URL and passes them on.",
     "params": [P("url", "URL", "text", "", required=True), P("headers", "Headers (JSON)", "json", "{}"),
                P("timeout", "Time limit (seconds)", "integer", 30, min=1, max=HTTP_TIMEOUT_MAX)]},
    {"type": "output.respond", "label": "Respond", "group": "Output", "icon": "reply", "inputs": ["in"],
     "outputs": [], "description": "The rows a webhook call gets back.", "params": []},
]
# where each original node sits in the node list; replaced ones stay (old automations run) but are not offered
_REGROUP = {"trigger.manual": ("Triggers", "When clicking Execute workflow"), "data.read": ("Files", "Read file"),
            "output.write": ("Files", "Write file"), "data.http": ("Core", None), "output.http": ("Core", None),
            "output.respond": ("Core", "Respond to webhook"), "transform.columns": ("Data transformation", None),
            "model.predict": ("Vixana", None)}
_HIDDEN = {"data.rows", "transform.filter", "transform.formula", "transform.sort", "transform.merge", "logic.condition"}
for _spec in CATALOG:
    if _spec["type"] in _REGROUP:
        group, label = _REGROUP[_spec["type"]]
        _spec["group"] = group
        if label:
            _spec["label"] = label
    if _spec["type"] in _HIDDEN:
        _spec["hidden"] = True
SPECS: dict[str, dict[str, Any]] = {spec["type"]: spec for spec in CATALOG}


def params_with_defaults(node: dict[str, Any]) -> dict[str, Any]:
    spec = SPECS[node["type"]]
    given = node.get("params") or {}
    return {p["key"]: given.get(p["key"], p["default"]) for p in spec["params"]}


# ------------------------------------------------------------------------------------------------ helpers
def resolve_path(raw: str, ctx: NodeContext) -> Path:
    text = str(raw or "").strip()
    if not text:
        raise NodeError("no file path given")
    stamp = datetime.now()
    source = Path(ctx.source_file).stem if ctx.source_file else "manual"
    for key, value in {"date": stamp.strftime("%Y-%m-%d"), "time": stamp.strftime("%H%M%S"), "run": ctx.run_id,
                       "source": source}.items():
        text = text.replace("{" + key + "}", value)
    path = Path(text).expanduser()
    return path if path.is_absolute() else ctx.files_dir / path


def _rows(value: Any) -> pd.DataFrame:
    """JSON -> rows: a list of objects, one object, or a list of plain values (one ``value`` column)."""
    if isinstance(value, dict):
        value = [value]
    if not isinstance(value, list):
        return pd.DataFrame({"value": [value]})
    if value and not all(isinstance(v, dict) for v in value):
        return pd.DataFrame({"value": value})
    return pd.json_normalize(value) if value else pd.DataFrame()


def _json_param(text: Any, what: str) -> Any:
    if isinstance(text, (dict, list)):
        return text
    try:
        return json.loads(text or "null")
    except ValueError as exc:
        raise NodeError(f"{what} is not valid JSON: {exc}") from exc


def records(df: pd.DataFrame) -> list[dict[str, Any]]:
    """Rows as JSON-safe dicts (NaN -> null, timestamps as ISO text)."""
    return json.loads(df.to_json(orient="records", date_format="iso", default_handler=str))


def _http(method: str, url: str, headers: Any, body: Any, timeout: int) -> tuple[int, bytes]:
    if not re.match(r"^https?://", url or "", re.I):
        raise NodeError("the URL must start with http:// or https://")
    head = {"User-Agent": "Vixana-Automations", "Accept": "application/json"}
    extra = _json_param(headers, "Headers") or {}
    if not isinstance(extra, dict):
        raise NodeError("Headers must be a JSON object")
    head.update({str(k): str(v) for k, v in extra.items()})
    data = None
    if body is not None:
        data = json.dumps(body, default=str).encode()
        head["Content-Type"] = "application/json"
    request = urllib.request.Request(url, data=data, method=method, headers=head)
    try:
        with urllib.request.urlopen(request, timeout=max(1, min(int(timeout or 30), HTTP_TIMEOUT_MAX))) as response:
            return response.status, response.read(MAX_RESPONSE_BYTES + 1)
    except urllib.error.HTTPError as exc:
        raise NodeError(f"{url} answered {exc.code} {exc.reason}") from exc
    except (urllib.error.URLError, TimeoutError, OSError) as exc:
        raise NodeError(f"could not reach {url}: {getattr(exc, 'reason', exc)}") from exc


def condition_mask(df: pd.DataFrame, params: dict[str, Any]) -> pd.Series:
    column = str(params.get("column") or "").strip()
    if column not in df.columns:
        raise NodeError(f"no column named {column!r} (columns: {', '.join(map(str, df.columns[:12]))})")
    op, raw = params.get("operator") or "==", params.get("value")
    series = df[column]
    if op == "is empty":
        return series.isna() | (series.astype("string").str.strip() == "")
    if op == "is not empty":
        return ~(series.isna() | (series.astype("string").str.strip() == ""))
    text = "" if raw is None else str(raw)
    if op == "is one of":
        wanted = [v.strip() for v in text.split(",")]
        return series.astype("string").isin(wanted).fillna(False).astype(bool)
    if op in ("contains", "starts with"):
        s = series.astype("string")
        out = s.str.contains(text, regex=False) if op == "contains" else s.str.startswith(text)
        return out.fillna(False).astype(bool)
    numeric = pd.api.types.is_numeric_dtype(series) and not pd.api.types.is_bool_dtype(series)
    if numeric:
        try:
            value: Any = float(text)
        except ValueError as exc:
            raise NodeError(f"{column!r} holds numbers; {text!r} is not a number") from exc
        left: Any = series
    else:
        value, left = text, series.astype("string")
    compare: dict[str, Callable[[Any, Any], Any]] = {
        "==": lambda a, b: a == b, "!=": lambda a, b: a != b, ">": lambda a, b: a > b, ">=": lambda a, b: a >= b,
        "<": lambda a, b: a < b, "<=": lambda a, b: a <= b}
    if op not in compare:
        raise NodeError(f"unknown operator {op!r}")
    return compare[op](left, value).fillna(False).astype(bool)


def _slug(text: str) -> str:
    return re.sub(r"[^0-9a-zA-Z]+", "_", text).strip("_").lower()


# ------------------------------------------------------------------------------------------------ runners
Inputs = dict[str, pd.DataFrame]
Outputs = dict[str, pd.DataFrame]


def _one(inputs: Inputs) -> pd.DataFrame:
    return inputs.get("in", pd.DataFrame())


def run_trigger(node: dict, params: dict, inputs: Inputs, ctx: NodeContext) -> Outputs:
    if ctx.trigger_rows is not None:
        return {"main": ctx.trigger_rows.copy()}
    return {"main": pd.DataFrame([{"triggered_at": datetime.now().isoformat(timespec="seconds"),
                                   "trigger": ctx.trigger}])}


def run_read(node: dict, params: dict, inputs: Inputs, ctx: NodeContext) -> Outputs:
    from vixana_cli.data import DataError, read_table

    raw = params.get("path") or ""
    if not str(raw).strip():
        if not ctx.source_file:
            raise NodeError("no file path given (and no file started this run)")
        path = Path(ctx.source_file)
    else:
        path = resolve_path(raw, ctx)
    try:
        return {"main": read_table(path)}
    except DataError as exc:
        raise NodeError(str(exc)) from exc


def run_http(node: dict, params: dict, inputs: Inputs, ctx: NodeContext) -> Outputs:
    method = (params.get("method") or "GET").upper()
    body = {"rows": records(_one(inputs))} if method == "POST" and params.get("send_rows") else None
    _status, raw = _http(method, params.get("url") or "", params.get("headers"), body, params.get("timeout") or 30)
    if len(raw) > MAX_RESPONSE_BYTES:
        raise NodeError("the answer is larger than 50 MB")
    try:
        value = json.loads(raw.decode("utf-8") or "null")
    except ValueError as exc:
        raise NodeError("the answer is not JSON") from exc
    for part in [p for p in str(params.get("path") or "").split(".") if p]:
        if isinstance(value, dict) and part in value:
            value = value[part]
        elif isinstance(value, list) and part.isdigit() and int(part) < len(value):
            value = value[int(part)]
        else:
            raise NodeError(f"the answer has nothing at {params.get('path')!r}")
    return {"main": _rows(value)}


def run_rows(node: dict, params: dict, inputs: Inputs, ctx: NodeContext) -> Outputs:
    return {"main": _rows(_json_param(params.get("rows"), "Rows"))}


def _names(text: Any) -> list[str]:
    return [c.strip() for c in str(text or "").split(",") if c.strip()]


def run_columns(node: dict, params: dict, inputs: Inputs, ctx: NodeContext) -> Outputs:
    df = _one(inputs)
    listed = _names(params.get("columns"))
    missing = [c for c in listed if c not in df.columns]
    if missing:
        raise NodeError(f"no column named {', '.join(map(repr, missing))}")
    if listed:
        df = df[listed] if params.get("mode", "kept") == "kept" else df.drop(columns=listed)
    renames: dict[str, str] = {}
    for pair in _names(params.get("rename")):
        if ":" not in pair:
            raise NodeError(f"rename {pair!r}: write old: new")
        old, new = (s.strip() for s in pair.split(":", 1))
        if old not in df.columns:
            raise NodeError(f"cannot rename {old!r}: no such column")
        renames[old] = new
    return {"main": df.rename(columns=renames)}


def run_filter(node: dict, params: dict, inputs: Inputs, ctx: NodeContext) -> Outputs:
    df = _one(inputs)
    return {"main": df[condition_mask(df, params).to_numpy()].reset_index(drop=True)}


def run_condition(node: dict, params: dict, inputs: Inputs, ctx: NodeContext) -> Outputs:
    df = _one(inputs)
    mask = condition_mask(df, params).to_numpy()
    return {"true": df[mask].reset_index(drop=True), "false": df[~mask].reset_index(drop=True)}


def run_formula(node: dict, params: dict, inputs: Inputs, ctx: NodeContext) -> Outputs:
    from .expressions import ExpressionError

    df = _one(inputs).copy()
    column = str(params.get("column") or "").strip()
    if not column:
        raise NodeError("name the new column")
    try:
        value = evaluate(str(params.get("expression") or ""), df)
    except ExpressionError as exc:
        raise NodeError(str(exc)) from exc
    except (TypeError, ValueError) as exc:
        raise NodeError(f"the expression failed on these rows: {exc}") from exc
    df[column] = value.to_numpy() if isinstance(value, pd.Series) else value
    return {"main": df}


def run_sort(node: dict, params: dict, inputs: Inputs, ctx: NodeContext) -> Outputs:
    df = _one(inputs)
    column = str(params.get("column") or "").strip()
    if column:
        if column not in df.columns:
            raise NodeError(f"no column named {column!r}")
        df = df.sort_values(column, ascending=not params.get("descending", True), kind="stable")
    limit = int(params.get("limit") or 0)
    return {"main": (df.head(limit) if limit > 0 else df).reset_index(drop=True)}


def run_merge(node: dict, params: dict, inputs: Inputs, ctx: NodeContext) -> Outputs:
    a, b = inputs.get("a", pd.DataFrame()), inputs.get("b", pd.DataFrame())
    mode = params.get("mode", "stack")
    if mode == "stack":
        return {"main": pd.concat([a, b], ignore_index=True, sort=False)}
    if mode == "side by side":  # e.g. two models fed the same rows: b's new columns next to a's
        if len(a) != len(b):
            raise NodeError(f"side by side needs the same number of rows (a has {len(a)}, b has {len(b)})")
        extra = [c for c in b.columns if c not in a.columns]
        return {"main": pd.concat([a.reset_index(drop=True), b[extra].reset_index(drop=True)], axis=1)}
    key = str(params.get("key") or "").strip()
    for name, df in (("a", a), ("b", b)):
        if key not in df.columns:
            raise NodeError(f"input {name} has no key column {key!r}")
    how = params.get("how") or "inner"
    if how not in ("inner", "left", "outer"):
        raise NodeError(f"unknown join {how!r}")
    return {"main": a.merge(b, on=key, how=how, suffixes=("", "_b"))}


def run_model(node: dict, params: dict, inputs: Inputs, ctx: NodeContext) -> Outputs:
    df = _one(inputs)
    if params.get("source", "experiment") == "file":
        path = resolve_path(params.get("file") or "", ctx)
        label = path.name
    else:
        run_id = str(params.get("run_id") or "").strip()
        if not run_id:
            raise NodeError("choose an experiment")
        path, label = ctx.models.experiment_model(run_id), run_id
    model = ctx.models.load(path)
    features = [str(c) for c in model.feature_names]
    missing = [c for c in features if c not in df.columns]
    if missing and len(missing) == len(features):
        raise NodeError(f"none of the model's {len(features)} feature columns are in the rows "
                        f"(it needs {', '.join(features[:8])}{' …' if len(features) > 8 else ''})")
    if missing:
        if params.get("missing") == "stop":
            raise NodeError(f"the rows lack the model's columns {', '.join(missing[:8])}")
        ctx.note(node["id"], f"missing feature columns treated as empty: {', '.join(missing[:8])}"
                             f"{' …' if len(missing) > 8 else ''}")
    prefix = params.get("prefix")
    prefix = f"{_slug(node.get('name') or 'model')}_" if prefix is None else str(prefix)
    out = df.copy()
    if len(df) == 0:
        out[f"{prefix}prediction"] = pd.Series(dtype=object)
        return {"main": out}
    frame = df.reset_index(drop=True)
    with ctx.models.predicting(model):
        labels = model.predict(frame)
        proba = (model.predict_proba(frame) if params.get("probabilities", True) and model.task_type != "REGRESSION"
                 else None)
    out[f"{prefix}prediction"] = np.asarray(labels)
    if proba is not None:
        for i, cls in enumerate(model.class_order):
            out[f"{prefix}p_{cls}"] = np.asarray(proba)[:, i]
    ctx.note(node["id"], f"model {label}: {model.summary().get('system', '')}, target {model.target_col}")
    return {"main": out}


def run_write(node: dict, params: dict, inputs: Inputs, ctx: NodeContext) -> Outputs:
    from vixana_cli.data import DataError, check_output_format, read_table, write_table

    df = _one(inputs)
    path = resolve_path(params.get("path") or "", ctx)
    try:
        check_output_format(path)
        if params.get("mode") == "append" and path.exists():
            df = pd.concat([read_table(path), df], ignore_index=True, sort=False)
        write_table(df, path)
    except DataError as exc:
        raise NodeError(str(exc)) from exc
    except OSError as exc:
        raise NodeError(f"cannot write {path}: {exc.strerror or exc}") from exc
    ctx.note(node["id"], f"wrote {len(df)} rows to {path}")
    return {"main": _one(inputs)}


def run_http_send(node: dict, params: dict, inputs: Inputs, ctx: NodeContext) -> Outputs:
    df = _one(inputs)
    status, _ = _http("POST", params.get("url") or "", params.get("headers"), {"rows": records(df)},
                      params.get("timeout") or 30)
    ctx.note(node["id"], f"sent {len(df)} rows, answer {status}")
    return {"main": df}


def run_respond(node: dict, params: dict, inputs: Inputs, ctx: NodeContext) -> Outputs:
    with ctx.lock:
        ctx.response = _one(inputs)
    return {}


RUNNERS: dict[str, Callable[[dict, dict, Inputs, NodeContext], Outputs]] = {
    **{t: run_trigger for t in ("trigger.manual", "trigger.schedule", "trigger.webhook", "trigger.folder")},
    "data.read": run_read, "data.http": run_http, "data.rows": run_rows,
    "transform.columns": run_columns, "transform.filter": run_filter, "transform.formula": run_formula,
    "transform.sort": run_sort, "transform.merge": run_merge, "logic.condition": run_condition,
    "model.predict": run_model, "output.write": run_write, "output.http": run_http_send,
    "output.respond": run_respond,
}
assert set(RUNNERS) == set(SPECS)


# ------------------------------------------------------------------------------------------------ models
class ModelBox:
    """Finds and loads trained models for model nodes. Loaded models are kept (by path and file time) so a
    schedule does not reload them every run. Prediction replays the saved fitted state; nothing is refitted."""

    MODEL_FILE = Path("model") / "vixana_core_v5_7_model.pkl"

    def __init__(self, outputs_dir: Path, keep: int = 4) -> None:
        self.outputs_dir = outputs_dir
        self.keep = keep
        self._cache: dict[str, tuple[float, Any]] = {}
        self._lock = threading.Lock()
        self._gpu_users = 0  # runs predicting with a G-final model now; the worker stops when the last one ends

    def experiment_model(self, run_id: str) -> Path:
        if not re.fullmatch(r"[A-Za-z0-9_.-]+", run_id) or run_id.startswith("."):
            raise NodeError(f"not an experiment id: {run_id!r}")
        path = self.outputs_dir / run_id / self.MODEL_FILE
        if not path.is_file():
            raise NodeError(f"experiment {run_id} has no saved model (is it finished?)")
        return path

    def load(self, path: Path) -> Any:
        from backend.automl.vixana_engines import load_model

        path = Path(path)
        if not path.is_file():
            raise NodeError(f"model file not found: {path}")
        key, mtime = str(path.resolve()), path.stat().st_mtime
        with self._lock:
            hit = self._cache.get(key)
        if hit is not None and hit[0] == mtime:
            return hit[1]
        try:  # outside the lock: a slow load must not hold up steps that use other models
            model = load_model(path)
        except TypeError as exc:
            raise NodeError(f"{path.name} is not a Vixana model file") from exc
        except Exception as exc:  # noqa: BLE001 - shown on the node
            raise NodeError(f"could not load {path.name}: {exc}") from exc
        with self._lock:
            if len(self._cache) >= self.keep and key not in self._cache:
                self._cache.pop(next(iter(self._cache)))
            self._cache[key] = (mtime, model)
        return model

    @contextlib.contextmanager
    def predicting(self, model: Any) -> Iterator[None]:
        """A G-final model predicts in the GPU environment: check it first. The GPU worker is stopped when no
        prediction needs it any more (several automations may predict at once)."""
        from backend.automl import gpu_engine
        from backend.automl.vixana_engines import engine_of

        if engine_of(model) != "gpu":
            yield
            return
        if not gpu_engine.gpu_python().exists():
            raise NodeError("this model was trained with the GPU engine, and the GPU environment is not "
                            f"installed ({gpu_engine.gpu_python()})")
        with self._lock:
            self._gpu_users += 1
        try:
            yield
        finally:
            with self._lock:
                self._gpu_users -= 1
                last = self._gpu_users == 0
            if last:
                gpu_engine.stop_worker()


def experiments(outputs_dir: Path) -> list[dict[str, Any]]:
    """Finished experiments with a saved model, for the model node's picker (newest first)."""
    out: list[dict[str, Any]] = []
    for summary_path in outputs_dir.glob("run_*/core_v5_7_summary.json"):
        run_dir = summary_path.parent
        model_path = run_dir / ModelBox.MODEL_FILE
        if not model_path.is_file():
            continue
        try:
            summary = json.loads(summary_path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        try:
            name = json.loads((run_dir / "studio_job.json").read_text(encoding="utf-8")).get("name") or run_dir.name
        except (OSError, ValueError):
            name = run_dir.name
        metric = summary.get("metric_id") or ""
        out.append({
            "run_id": run_dir.name, "name": name, "dataset": summary.get("dataset") or "",
            "target": summary.get("target_col") or "", "task_type": summary.get("task_type") or "",
            "metric": metric, "score": (summary.get("oof_metrics") or {}).get(metric),
            "higher_is_better": metric in ("roc_auc", "accuracy", "r2"),
            "system": summary.get("system") or "", "class_order": summary.get("class_order") or [],
            "finished_at": model_path.stat().st_mtime,
        })
    return sorted(out, key=lambda e: -e["finished_at"])


# ------------------------------------------------------------------------------------------------ the other nodes
def node_outputs(node: dict[str, Any]) -> list[str]:
    """A node's outputs (a Switch has one per rule), plus ``error`` when its On error setting asks for it."""
    spec = SPECS[node["type"]]
    if spec.get("dynamic_outputs") == "switch":
        from .core_nodes import switch_outputs
        outs = switch_outputs(params_with_defaults(node))
    else:
        outs = list(spec["outputs"])
    if (node.get("settings") or {}).get("on_error") == "error_output":
        outs.append("error")
    return outs


def node_inputs(node: dict[str, Any]) -> list[str]:
    return list(SPECS[node["type"]]["inputs"])

