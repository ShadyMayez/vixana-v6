"""The core nodes a workflow tool needs, as Vixana's own implementations (no code or definitions from other tools).

Items are the rows of a table; a cell may hold text, a number, a list or an object. Every text parameter may hold
``{{ … }}`` expressions (``templating.py``), filled in per item.

Groups, as the node list shows them: Triggers, AI, Flow, Data transformation, Files, Core, Vixana.
"""

from __future__ import annotations

import hashlib
import hmac
import json
import re
import subprocess
import sys
import time
import uuid
import xml.etree.ElementTree as ET
from datetime import datetime, timedelta
from typing import Any

import pandas as pd

from .nodes import (NodeContext, NodeError, P, _http, _json_param, records, resolve_path)
from .templating import ExpressionError, render

Inputs = dict[str, pd.DataFrame]
Outputs = dict[str, pd.DataFrame]

OPS = ["is equal to", "is not equal to", "contains", "does not contain", "starts with", "ends with", "matches regex",
       "is greater than", "is greater or equal", "is less than", "is less or equal", "is empty", "is not empty",
       "is true", "is false", "exists", "does not exist"]
UNARY = {"is empty", "is not empty", "is true", "is false", "exists", "does not exist"}


# ------------------------------------------------------------------------------------------------ helpers
def items_of(inputs: Inputs, port: str = "in") -> list[dict[str, Any]]:
    df = inputs.get(port)
    return records(df) if df is not None else []


def table(rows: list[dict[str, Any]]) -> pd.DataFrame:
    return pd.DataFrame(rows) if rows else pd.DataFrame()


def each(params: dict[str, Any], rows: list[dict[str, Any]], ctx: NodeContext):
    """(index, item, the parameters with expressions filled in for that item)."""
    for i, row in enumerate(rows):
        try:
            yield i, row, render(params, ctx.scope(row, i))
        except ExpressionError as exc:
            raise NodeError(f"item {i}: {exc}") from exc


def _num(value: Any) -> float | None:
    if isinstance(value, bool):
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def check(left: Any, op: str, right: Any) -> bool:
    if op == "exists":
        return left is not None
    if op == "does not exist":
        return left is None
    if op == "is empty":
        return left is None or left == "" or left == [] or left == {}
    if op == "is not empty":
        return not (left is None or left == "" or left == [] or left == {})
    if op == "is true":
        return left is True or str(left).lower() in ("true", "1", "yes")
    if op == "is false":
        return left is False or str(left).lower() in ("false", "0", "no")
    ln, rn = _num(left), _num(right)
    numeric = ln is not None and rn is not None
    if op in ("is greater than", "is greater or equal", "is less than", "is less or equal"):
        if not numeric:
            a, b = str(left), str(right)
        else:
            a, b = ln, rn
        return {"is greater than": a > b, "is greater or equal": a >= b,  # type: ignore[operator]
                "is less than": a < b, "is less or equal": a <= b}[op]  # type: ignore[operator]
    if op == "is equal to":
        return ln == rn if numeric else str(left) == str(right)
    if op == "is not equal to":
        return ln != rn if numeric else str(left) != str(right)
    text, other = "" if left is None else str(left), "" if right is None else str(right)
    if op == "contains":
        return other in text if not isinstance(left, list) else right in left
    if op == "does not contain":
        return other not in text if not isinstance(left, list) else right not in left
    if op == "starts with":
        return text.startswith(other)
    if op == "ends with":
        return text.endswith(other)
    if op == "matches regex":
        try:
            return re.search(other, text) is not None
        except re.error as exc:
            raise NodeError(f"bad regular expression {other!r}: {exc}") from exc
    raise NodeError(f"unknown comparison {op!r}")


def conditions_hold(conditions: Any, combinator: str) -> bool:
    rows = conditions if isinstance(conditions, list) else _json_param(conditions, "Conditions") or []
    results = [check(c.get("left"), c.get("operator") or "is equal to", c.get("right")) for c in rows
               if isinstance(c, dict)]
    if not results:
        return True
    return all(results) if (combinator or "and") == "and" else any(results)


def set_path(target: dict[str, Any], path: str, value: Any) -> None:
    parts = [p for p in path.split(".") if p]
    cur = target
    for part in parts[:-1]:
        cur = cur.setdefault(part, {}) if isinstance(cur.get(part), dict) or part not in cur else cur[part]
        if not isinstance(cur, dict):
            raise NodeError(f"cannot set {path!r}: {part!r} is not an object")
    if parts:
        cur[parts[-1]] = value


def get_path(source: dict[str, Any], path: str) -> Any:
    cur: Any = source
    for part in [p for p in str(path).split(".") if p]:
        if isinstance(cur, dict):
            cur = cur.get(part)
        elif isinstance(cur, list) and part.isdigit():
            cur = cur[int(part)] if int(part) < len(cur) else None
        else:
            return None
    return cur


def _names(text: Any) -> list[str]:
    if isinstance(text, list):
        return [str(t).strip() for t in text if str(t).strip()]
    return [c.strip() for c in str(text or "").split(",") if c.strip()]


COND = P("conditions", "Conditions", "conditions", [{"left": "", "operator": "is equal to", "right": ""}],
         help="Drag a field from the input on the left, choose a comparison, give a value. Expressions allowed.")
COMBINE = P("combinator", "Combine conditions", "select", "and", options=["and", "or"])


# ------------------------------------------------------------------------------------------------ flow
def run_if(node, params, inputs, ctx) -> Outputs:
    rows = items_of(inputs)
    yes, no = [], []
    for _, row, p in each(params, rows, ctx):
        (yes if conditions_hold(p["conditions"], p["combinator"]) else no).append(row)
    return {"true": table(yes), "false": table(no)}


def run_filter2(node, params, inputs, ctx) -> Outputs:
    rows = items_of(inputs)
    kept = [row for _, row, p in each(params, rows, ctx) if conditions_hold(p["conditions"], p["combinator"])]
    if len(kept) < len(rows):
        ctx.note(node["id"], f"kept {len(kept)} of {len(rows)} items")
    return {"main": table(kept)}


def switch_outputs(params: dict[str, Any]) -> list[str]:
    rules = params.get("rules") or []
    rules = rules if isinstance(rules, list) else _json_param(rules, "Rules") or []
    outs = [str(r.get("output") or f"output {i}") if isinstance(r, dict) else f"output {i}" for i, r in enumerate(rules)]
    seen, unique = set(), []
    for i, name in enumerate(outs or ["output 0"]):
        name = name if name not in seen else f"{name} {i}"
        seen.add(name)
        unique.append(name)
    if params.get("fallback", "none") == "extra output":
        unique.append("fallback")
    return unique


def run_switch(node, params, inputs, ctx) -> Outputs:
    rows = items_of(inputs)
    names = switch_outputs(params)
    buckets: dict[str, list] = {n: [] for n in names}
    for _, row, p in each(params, rows, ctx):
        rules = p["rules"] if isinstance(p["rules"], list) else []
        hit = False
        for i, rule in enumerate(rules):
            if isinstance(rule, dict) and check(rule.get("left"), rule.get("operator") or "is equal to", rule.get("right")):
                buckets[names[i]].append(row)
                hit = True
                if not p.get("all_matching"):
                    break
        if not hit and p.get("fallback") == "extra output":
            buckets["fallback"].append(row)
        elif not hit and p.get("fallback") == "output 0" and names:
            buckets[names[0]].append(row)
    return {n: table(r) for n, r in buckets.items()}


def run_merge2(node, params, inputs, ctx) -> Outputs:
    a, b = items_of(inputs, "a"), items_of(inputs, "b")
    mode = params.get("mode") or "append"
    if mode == "append":
        return {"main": table(a + b)}
    if mode == "choose branch":
        return {"main": table(a if (params.get("branch") or "a") == "a" else b)}
    if mode == "combine by position":
        n = max(len(a), len(b)) if params.get("include_unpaired") else min(len(a), len(b))
        return {"main": table([{**(a[i] if i < len(a) else {}), **(b[i] if i < len(b) else {})} for i in range(n)])}
    keys_a, keys_b = _names(params.get("field_a")), _names(params.get("field_b") or params.get("field_a"))
    if not keys_a or len(keys_a) != len(keys_b):
        raise NodeError("name the fields to match (the same number for both inputs)")
    index: dict[tuple, list] = {}
    for row in b:
        index.setdefault(tuple(get_path(row, k) for k in keys_b), []).append(row)
    how = params.get("keep") or "matches"
    out, matched_b = [], set()
    for row in a:
        key = tuple(get_path(row, k) for k in keys_a)
        hits = index.get(key, [])
        for h in hits:
            out.append({**row, **h})
            matched_b.add(id(h))
        if not hits and how in ("matches and unmatched of a", "everything"):
            out.append(row)
    if how == "everything":
        out += [r for r in b if id(r) not in matched_b]
    return {"main": table(out)}


def run_wait(node, params, inputs, ctx) -> Outputs:
    seconds = min(max(float(params.get("amount") or 0) * {"seconds": 1, "minutes": 60, "hours": 3600}.get(
        params.get("unit") or "seconds", 1), 0), 3600)
    time.sleep(seconds)
    return {"main": inputs.get("in", pd.DataFrame())}


def run_noop(node, params, inputs, ctx) -> Outputs:
    return {"main": inputs.get("in", pd.DataFrame())}


def run_stop(node, params, inputs, ctx) -> Outputs:
    rows = items_of(inputs)
    message = render(params.get("message") or "Stopped by the workflow", ctx.scope(rows[0] if rows else {}, 0))
    raise NodeError(str(message))


def run_execute_workflow(node, params, inputs, ctx) -> Outputs:
    runner = ctx.services.get("run_workflow")
    if runner is None:
        raise NodeError("running another automation is not available here")
    target = str(params.get("workflow_id") or "").strip()
    if not target:
        raise NodeError("choose the automation to run")
    if target == ctx.workflow.get("id"):
        raise NodeError("an automation cannot run itself")
    rows = items_of(inputs)
    record, answer = runner(target, rows)
    if record.get("status") != "success":
        raise NodeError(f"the automation {target} failed: {record.get('error')}")
    return {"main": answer if answer is not None else pd.DataFrame()}


# ------------------------------------------------------------------------------------------------ data transformation
def run_set(node, params, inputs, ctx) -> Outputs:
    rows = items_of(inputs) or [{}]
    out = []
    for _, row, p in each(params, rows, ctx):
        item = json.loads(json.dumps(row)) if p.get("include_other", True) else {}
        fields = p["fields"] if isinstance(p["fields"], list) else _json_param(p["fields"], "Fields") or []
        for f in fields:
            if isinstance(f, dict) and str(f.get("name") or "").strip():
                value = f.get("value")
                kind = f.get("type") or "auto"
                if kind == "number":
                    value = _num(value)
                elif kind == "boolean":
                    value = str(value).lower() in ("true", "1", "yes")
                elif kind == "text":
                    value = "" if value is None else str(value)
                elif kind == "json" and isinstance(value, str):
                    value = _json_param(value, f["name"])
                set_path(item, str(f["name"]).strip(), value)
        out.append(item)
    return {"main": table(out)}


def run_rename(node, params, inputs, ctx) -> Outputs:
    pairs = params.get("pairs") or []
    pairs = pairs if isinstance(pairs, list) else _json_param(pairs, "Renames") or []
    out = []
    for row in items_of(inputs):
        item = dict(row)
        for pair in pairs:
            old, new = str(pair.get("key") or ""), str(pair.get("value") or "")
            if old and new and old in item:
                item[new] = item.pop(old)
        out.append(item)
    return {"main": table(out)}


def run_split_out(node, params, inputs, ctx) -> Outputs:
    field = str(params.get("field") or "").strip()
    if not field:
        raise NodeError("name the field that holds the list")
    keep = params.get("include") or "no other fields"
    out = []
    for row in items_of(inputs):
        values = get_path(row, field)
        if values is None:
            continue
        for v in values if isinstance(values, list) else [values]:
            base = {k: x for k, x in row.items() if k != field.split(".")[0]} if keep == "all other fields" else {}
            out.append({**base, **(v if isinstance(v, dict) else {field.split(".")[-1]: v})})
    return {"main": table(out)}


def run_aggregate(node, params, inputs, ctx) -> Outputs:
    rows = items_of(inputs)
    if (params.get("mode") or "individual fields") == "all item data":
        return {"main": table([{str(params.get("into") or "data"): rows}])}
    fields = _names(params.get("fields"))
    if not fields:
        raise NodeError("name the fields to collect")
    return {"main": table([{f.split(".")[-1]: [get_path(r, f) for r in rows if get_path(r, f) is not None]
                            for f in fields}])}


AGGS = ["count", "count unique", "sum", "average", "min", "max", "concatenate", "append"]


def run_summarize(node, params, inputs, ctx) -> Outputs:
    df = inputs.get("in", pd.DataFrame())
    by = [c for c in _names(params.get("group_by"))]
    specs = params.get("aggregations") or []
    specs = specs if isinstance(specs, list) else _json_param(specs, "Aggregations") or []
    missing = [c for c in by + [str(s.get("field")) for s in specs if s.get("field")] if c not in df.columns]
    if missing:
        raise NodeError(f"no field named {', '.join(map(repr, missing))}")
    groups = df.groupby(by, dropna=False, sort=False) if by else [((), df)]
    out = []
    for key, part in groups:
        key = key if isinstance(key, tuple) else (key,)
        row = {b: k for b, k in zip(by, key)}
        for s in specs:
            agg, field = s.get("aggregation") or "count", s.get("field")
            col = part[field] if field else pd.Series(range(len(part)))
            name = f"{agg.replace(' ', '_')}_{field}" if field else agg.replace(" ", "_")
            num = pd.to_numeric(col, errors="coerce")
            row[name] = {"count": int(col.notna().sum()), "count unique": int(col.nunique()),
                         "sum": float(num.sum()), "average": float(num.mean()) if num.notna().any() else None,
                         "min": col.min(), "max": col.max(),
                         "concatenate": (s.get("separator") or ", ").join(str(v) for v in col.dropna()),
                         "append": col.dropna().tolist()}[agg]
        out.append(row)
    return {"main": pd.DataFrame(out)}


def run_sort2(node, params, inputs, ctx) -> Outputs:
    df = inputs.get("in", pd.DataFrame())
    if (params.get("mode") or "fields") == "random":
        return {"main": df.sample(frac=1).reset_index(drop=True)}
    specs = params.get("fields") or []
    specs = specs if isinstance(specs, list) else _json_param(specs, "Sort by") or []
    cols = [str(s.get("field")) for s in specs if s.get("field")]
    missing = [c for c in cols if c not in df.columns]
    if missing:
        raise NodeError(f"no field named {', '.join(map(repr, missing))}")
    if not cols:
        return {"main": df}
    asc = [(s.get("order") or "ascending") == "ascending" for s in specs if s.get("field")]
    return {"main": df.sort_values(cols, ascending=asc, kind="stable").reset_index(drop=True)}


def run_limit(node, params, inputs, ctx) -> Outputs:
    df = inputs.get("in", pd.DataFrame())
    n = max(0, int(params.get("max_items") or 1))
    return {"main": (df.tail(n) if params.get("keep") == "last items" else df.head(n)).reset_index(drop=True)}


def run_dedupe(node, params, inputs, ctx) -> Outputs:
    rows = items_of(inputs)
    fields = _names(params.get("fields")) if params.get("compare") == "selected fields" else []
    seen, out = set(), []
    for row in rows:
        key = json.dumps([get_path(row, f) for f in fields] if fields else row, sort_keys=True, default=str)
        if key not in seen:
            seen.add(key)
            out.append(row)
    return {"main": table(out)}


def _canon(value: Any) -> Any:
    """For comparing items: numbers as floats (a table column turns 30 into 30.0), empty fields dropped."""
    if isinstance(value, dict):
        return {k: _canon(v) for k, v in value.items() if v is not None}
    if isinstance(value, list):
        return [_canon(v) for v in value]
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        return float(value)
    return value


def run_compare(node, params, inputs, ctx) -> Outputs:
    a, b = items_of(inputs, "a"), items_of(inputs, "b")
    fa, fb = _names(params.get("field_a")), _names(params.get("field_b") or params.get("field_a"))
    if not fa or len(fa) != len(fb):
        raise NodeError("name the fields to match (the same number for both inputs)")
    ib = {tuple(get_path(r, k) for k in fb): r for r in b}
    ia = {tuple(get_path(r, k) for k in fa): r for r in a}
    only_a, same, diff = [], [], []
    for key, row in ia.items():
        other = ib.get(key)
        if other is None:
            only_a.append(row)
        elif json.dumps(_canon(row), sort_keys=True, default=str) == json.dumps(_canon(other), sort_keys=True,
                                                                                default=str):
            same.append(row)
        else:
            diff.append({"keys": dict(zip(fa, key)), "a": row, "b": other})
    only_b = [row for key, row in ib.items() if key not in ia]
    return {"in a only": table(only_a), "same": table(same), "different": table(diff), "in b only": table(only_b)}


UNITS = {"seconds": "seconds", "minutes": "minutes", "hours": "hours", "days": "days", "weeks": "weeks"}


def _parse_date(value: Any) -> datetime:
    if isinstance(value, (int, float)):
        return datetime.fromtimestamp(value / 1000 if value > 1e11 else value)
    try:
        return pd.to_datetime(str(value)).to_pydatetime()
    except (ValueError, TypeError) as exc:
        raise NodeError(f"not a date: {value!r}") from exc


def run_datetime(node, params, inputs, ctx) -> Outputs:
    rows = items_of(inputs) or [{}]
    out = []
    for _, row, p in each(params, rows, ctx):
        op = p.get("operation") or "format"
        value = datetime.now() if op == "current date" else _parse_date(p.get("date"))
        if op in ("add", "subtract"):
            delta = timedelta(**{UNITS.get(p.get("unit") or "days", "days"): float(p.get("amount") or 0)})
            value = value + delta if op == "add" else value - delta
        fmt = str(p.get("format") or "%Y-%m-%dT%H:%M:%S")
        out.append({**row, str(p.get("output_field") or "date"): value.strftime(fmt) if fmt != "iso" else value.isoformat()})
    return {"main": table(out)}


def run_crypto(node, params, inputs, ctx) -> Outputs:
    rows = items_of(inputs) or [{}]
    out = []
    for _, row, p in each(params, rows, ctx):
        action = p.get("action") or "hash"
        algo = p.get("algorithm") or "sha256"
        text = "" if p.get("value") is None else str(p.get("value"))
        if action == "hash":
            result = hashlib.new(algo, text.encode()).hexdigest()
        elif action == "hmac":
            result = hmac.new(str(p.get("secret") or "").encode(), text.encode(), algo).hexdigest()
        else:
            result = str(uuid.uuid4())
        out.append({**row, str(p.get("output_field") or "data"): result})
    return {"main": table(out)}


def _xml_to_obj(el: ET.Element) -> Any:
    children = list(el)
    if not children:
        return el.text if not el.attrib else {**el.attrib, "_text": el.text}
    obj: dict[str, Any] = dict(el.attrib)
    for c in children:
        val = _xml_to_obj(c)
        if c.tag in obj:
            obj[c.tag] = obj[c.tag] if isinstance(obj[c.tag], list) else [obj[c.tag]]
            obj[c.tag].append(val)
        else:
            obj[c.tag] = val
    return obj


def _obj_to_xml(tag: str, value: Any) -> ET.Element:
    el = ET.Element(re.sub(r"[^\w.-]", "_", tag) or "item")
    if isinstance(value, dict):
        for k, v in value.items():
            for one in v if isinstance(v, list) else [v]:
                el.append(_obj_to_xml(k, one))
    elif value is not None:
        el.text = str(value)
    return el


def run_xml(node, params, inputs, ctx) -> Outputs:
    rows = items_of(inputs)
    field = str(params.get("field") or "data")
    out = []
    for row in rows:
        if (params.get("mode") or "xml to json") == "xml to json":
            try:
                root = ET.fromstring(str(get_path(row, field) or ""))
            except ET.ParseError as exc:
                raise NodeError(f"not valid XML in {field!r}: {exc}") from exc
            out.append({**row, field: {root.tag: _xml_to_obj(root)}})
        else:
            out.append({**row, field: ET.tostring(_obj_to_xml(str(params.get("root") or "root"),
                                                              get_path(row, field) if field in row else row),
                                                  encoding="unicode")})
    return {"main": table(out)}


CODE_WRAPPER = r'''
import json, sys
__rows = json.load(sys.stdin)
__mode = sys.argv[1]
def __norm(value):
    if value is None:
        return []
    if isinstance(value, dict):
        value = [value]
    out = []
    for v in value:
        if isinstance(v, dict) and set(v) == {"json"}:
            v = v["json"]
        out.append(v if isinstance(v, dict) else {"value": v})
    return out
def __user(items, item, json_):
    __USER__
if __mode == "all":
    __result = __norm(__user([{"json": r} for r in __rows], None, None))
else:
    __result = []
    for __r in __rows:
        __result += __norm(__user(None, {"json": __r}, __r))
print("\n__VIXANA_RESULT__" + json.dumps(__result, default=str))
'''


def run_code(node, params, inputs, ctx) -> Outputs:
    code = str(params.get("code") or "").strip()
    if not code:
        raise NodeError("write some Python")
    body = "\n".join("    " + line for line in code.splitlines())
    script = CODE_WRAPPER.replace("    __USER__", body)
    mode = "all" if (params.get("mode") or "once for all items") == "once for all items" else "each"
    rows = items_of(inputs)
    try:
        done = subprocess.run([sys.executable, "-c", script, mode], input=json.dumps(rows, default=str), text=True,
                              capture_output=True, timeout=max(1, min(int(params.get("timeout") or 60), 3600)),
                              cwd=str(ctx.files_dir))
    except subprocess.TimeoutExpired as exc:
        raise NodeError("the code ran longer than its time limit") from exc
    out, _, result = done.stdout.rpartition("\n__VIXANA_RESULT__")
    if done.returncode != 0 or not result:
        tail = (done.stderr or "").strip().splitlines()[-6:]
        raise NodeError("the code failed: " + " | ".join(tail) if tail else "the code returned nothing")
    if out.strip():
        ctx.note(node["id"], "printed: " + out.strip()[-400:])
    return {"main": table(json.loads(result))}


# ------------------------------------------------------------------------------------------------ files
def run_to_file(node, params, inputs, ctx) -> Outputs:
    from vixana_cli.data import DataError, write_table

    df = inputs.get("in", pd.DataFrame())
    fmt = params.get("format") or "csv"
    path = resolve_path(params.get("path") or f"export-{{date}}.{fmt}", ctx)
    if path.suffix.lower().lstrip(".") != fmt and fmt != "txt":
        path = path.with_suffix(f".{fmt}")
    try:
        if fmt == "txt":
            path.parent.mkdir(parents=True, exist_ok=True)
            field = str(params.get("field") or "text")
            path.write_text("\n".join(str(r.get(field, "")) for r in records(df)), encoding="utf-8")
        else:
            write_table(df, path)
    except (DataError, OSError) as exc:
        raise NodeError(f"cannot write {path}: {exc}") from exc
    return {"main": table([{"file": str(path), "name": path.name, "rows": int(len(df)),
                            "bytes": path.stat().st_size}])}


def run_from_file(node, params, inputs, ctx) -> Outputs:
    from vixana_cli.data import DataError, read_table

    rows = items_of(inputs) or [{}]
    out = []
    for _, row, p in each(params, rows, ctx):
        path = resolve_path(p.get("path") or "", ctx)
        suffix = path.suffix.lower()
        try:
            if suffix == ".pdf":
                try:
                    from pypdf import PdfReader
                except ImportError as exc:
                    raise NodeError("reading PDF needs the pypdf package") from exc
                text = "\n".join(page.extract_text() or "" for page in PdfReader(str(path)).pages)
                out.append({**row, "text": text, "file": str(path)})
            elif suffix in (".txt", ".md", ".log"):
                out.append({**row, "text": path.read_text(encoding="utf-8", errors="replace"), "file": str(path)})
            else:
                out += records(read_table(path))
        except (DataError, OSError) as exc:
            raise NodeError(str(exc)) from exc
    return {"main": table(out)}


# ------------------------------------------------------------------------------------------------ core
def run_http2(node, params, inputs, ctx) -> Outputs:
    rows = items_of(inputs) or [{}]
    out = []
    for i, row, p in each(params, rows, ctx):
        url = str(p.get("url") or "")
        query = {str(q.get("key")): q.get("value") for q in (p.get("query") or []) if isinstance(q, dict) and q.get("key")}
        if query:
            from urllib.parse import urlencode
            url += ("&" if "?" in url else "?") + urlencode(query)
        headers = {str(h.get("key")): str(h.get("value")) for h in (p.get("headers") or []) if isinstance(h, dict) and h.get("key")}
        headers.update(credential_headers(ctx, p.get("credential")))
        body = None
        if (p.get("method") or "GET") in ("POST", "PUT", "PATCH", "DELETE") and p.get("send_body"):
            raw = p.get("body")
            body = raw if isinstance(raw, (dict, list)) else (_json_param(raw, "Body") if str(raw or "").strip() else row)
        status, data = _http(p.get("method") or "GET", url, headers, body, int(p.get("timeout") or 30))
        text = data.decode("utf-8", errors="replace")
        try:
            value: Any = json.loads(text)
        except ValueError:
            value = text
        if isinstance(value, list) and p.get("split_list", True):
            out += [v if isinstance(v, dict) else {"data": v} for v in value]
        elif isinstance(value, dict):
            out.append(value)
        else:
            out.append({"data": value, "status": status})
        if p.get("once"):
            break
    return {"main": table(out)}


def credential_headers(ctx: NodeContext, name: Any) -> dict[str, str]:
    if not name:
        return {}
    getter = ctx.services.get("credential")
    cred = getter(str(name)) if getter else None
    if not cred:
        raise NodeError(f"no saved credential named {name!r}")
    kind, data = cred.get("type"), cred.get("data") or {}
    if kind == "bearer":
        return {"Authorization": f"Bearer {data.get('token', '')}"}
    if kind == "header":
        return {str(data.get("name") or "Authorization"): str(data.get("value") or "")}
    if kind == "basic":
        import base64
        raw = f"{data.get('user', '')}:{data.get('password', '')}".encode()
        return {"Authorization": "Basic " + base64.b64encode(raw).decode()}
    return {}


def run_email(node, params, inputs, ctx) -> Outputs:
    import smtplib
    import ssl
    from email.message import EmailMessage

    getter = ctx.services.get("credential")
    cred = getter(str(params.get("credential") or "")) if getter else None
    if not cred or cred.get("type") != "smtp":
        raise NodeError("choose an SMTP credential (Settings in this node)")
    c = cred["data"]
    rows = items_of(inputs) or [{}]
    sent = []
    port = int(c.get("port") or 587)
    for _, row, p in each(params, rows, ctx):
        msg = EmailMessage()
        msg["From"], msg["To"], msg["Subject"] = p.get("from") or c.get("user"), p.get("to"), p.get("subject") or ""
        msg.set_content(str(p.get("text") or ""))
        if p.get("html"):
            msg.add_alternative(str(p["html"]), subtype="html")
        try:
            if port == 465:
                with smtplib.SMTP_SSL(c.get("host"), port, context=ssl.create_default_context(), timeout=30) as s:
                    s.login(c.get("user"), c.get("password"))
                    s.send_message(msg)
            else:
                with smtplib.SMTP(c.get("host"), port, timeout=30) as s:
                    s.starttls(context=ssl.create_default_context())
                    s.login(c.get("user"), c.get("password"))
                    s.send_message(msg)
        except (smtplib.SMTPException, OSError) as exc:
            raise NodeError(f"could not send to {p.get('to')}: {exc}") from exc
        sent.append({**row, "sent_to": p.get("to")})
    return {"main": table(sent)}


def run_command(node, params, inputs, ctx) -> Outputs:
    rows = items_of(inputs) or [{}]
    out = []
    for _, row, p in each(params, rows, ctx):
        command = str(p.get("command") or "").strip()
        if not command:
            raise NodeError("write a command")
        try:
            done = subprocess.run(command, shell=True, capture_output=True, text=True, cwd=str(ctx.files_dir),
                                  timeout=max(1, min(int(p.get("timeout") or 300), 3600)))
        except subprocess.TimeoutExpired as exc:
            raise NodeError("the command ran longer than its time limit") from exc
        out.append({**row, "exitCode": done.returncode, "stdout": done.stdout[-20000:], "stderr": done.stderr[-5000:]})
        if p.get("once", True):
            break
    return {"main": table(out)}


def run_rss(node, params, inputs, ctx) -> Outputs:
    status, data = _http("GET", str(params.get("url") or ""), {}, None, int(params.get("timeout") or 30))
    try:
        root = ET.fromstring(data)
    except ET.ParseError as exc:
        raise NodeError(f"not an RSS or Atom feed: {exc}") from exc
    ns = {"a": "http://www.w3.org/2005/Atom"}
    out = []
    for item in root.iter("item"):
        out.append({t: (item.findtext(t) or "") for t in ("title", "link", "pubDate", "description", "guid")})
    for entry in root.findall("a:entry", ns):
        link = entry.find("a:link", ns)
        out.append({"title": entry.findtext("a:title", "", ns), "link": link.get("href") if link is not None else "",
                    "pubDate": entry.findtext("a:updated", "", ns), "description": entry.findtext("a:summary", "", ns)})
    return {"main": table(out[: int(params.get("limit") or 50)])}


def run_manual_data(node, params, inputs, ctx) -> Outputs:
    value = _json_param(params.get("rows"), "Items")
    if isinstance(value, dict):
        value = [value]
    return {"main": table([v if isinstance(v, dict) else {"value": v} for v in value or []])}


# ------------------------------------------------------------------------------------------------ catalog
KV = lambda key, label, **kw: P(key, label, "keyvalues", [], **kw)  # noqa: E731

CORE_CATALOG: list[dict[str, Any]] = [
    # flow
    {"type": "flow.if", "label": "If", "group": "Flow", "icon": "split", "inputs": ["in"], "outputs": ["true", "false"],
     "description": "Send each item to true or false by conditions.", "params": [COND, COMBINE], "subtitle": None},
    {"type": "flow.switch", "label": "Switch", "group": "Flow", "icon": "switch", "inputs": ["in"],
     "outputs": ["output 0"], "dynamic_outputs": "switch",
     "description": "Send each item to an output by rules.",
     "params": [P("rules", "Routing rules", "rules", [{"left": "", "operator": "is equal to", "right": "", "output": "output 0"}],
                  help="Each rule is an output. The first rule that holds takes the item."),
                P("fallback", "Items no rule matches", "select", "none", options=["none", "extra output", "output 0"]),
                P("all_matching", "Send to every matching output", "bool", False)]},
    {"type": "flow.filter", "label": "Filter", "group": "Flow", "icon": "filter", "inputs": ["in"], "outputs": ["main"],
     "description": "Keep only the items that meet conditions.", "params": [COND, COMBINE]},
    {"type": "flow.merge", "label": "Merge", "group": "Flow", "icon": "merge", "inputs": ["a", "b"], "outputs": ["main"],
     "description": "Join two streams: one after the other, by position, by matching fields, or choose one.",
     "params": [P("mode", "Mode", "select", "append", options=["append", "combine by matching fields",
                                                              "combine by position", "choose branch"]),
                P("field_a", "Field in input a", "text", "", show_if={"mode": "combine by matching fields"}),
                P("field_b", "Field in input b", "text", "", show_if={"mode": "combine by matching fields"}),
                P("keep", "Output", "select", "matches", options=["matches", "matches and unmatched of a", "everything"],
                  show_if={"mode": "combine by matching fields"}),
                P("include_unpaired", "Keep unpaired items", "bool", False, show_if={"mode": "combine by position"}),
                P("branch", "Use", "select", "a", options=["a", "b"], show_if={"mode": "choose branch"})]},
    {"type": "flow.wait", "label": "Wait", "group": "Flow", "icon": "pause", "inputs": ["in"], "outputs": ["main"],
     "description": "Wait before going on (up to an hour).",
     "params": [P("amount", "Wait", "number", 5), P("unit", "Unit", "select", "seconds", options=["seconds", "minutes", "hours"])]},
    {"type": "flow.noop", "label": "No operation", "group": "Flow", "icon": "arrow", "inputs": ["in"], "outputs": ["main"],
     "description": "Do nothing; useful to tidy a canvas.", "params": []},
    {"type": "flow.stop", "label": "Stop and error", "group": "Flow", "icon": "stop", "inputs": ["in"], "outputs": [],
     "description": "Stop the run with an error message.", "params": [P("message", "Error message", "text", "")]},
    {"type": "flow.execute", "label": "Execute workflow", "group": "Flow", "icon": "workflow", "inputs": ["in"],
     "outputs": ["main"], "description": "Run another automation with these items and pass on what it returns.",
     "params": [P("workflow_id", "Automation", "workflow", "", required=True)]},
    # data transformation
    {"type": "data.set", "label": "Edit fields (Set)", "group": "Data transformation", "icon": "pen", "inputs": ["in"],
     "optional_input": True, "outputs": ["main"], "description": "Add or change fields, with expressions.",
     "params": [P("fields", "Fields to set", "assignments", [{"name": "", "value": "", "type": "auto"}]),
                P("include_other", "Keep the other fields", "bool", True)]},
    {"type": "data.rename", "label": "Rename keys", "group": "Data transformation", "icon": "rename", "inputs": ["in"],
     "outputs": ["main"], "description": "Rename fields.", "params": [KV("pairs", "Renames (current → new)")]},
    {"type": "data.split_out", "label": "Split out", "group": "Data transformation", "icon": "split-out", "inputs": ["in"],
     "outputs": ["main"], "description": "Turn a list inside an item into separate items.",
     "params": [P("field", "Field with the list", "text", "", required=True),
                P("include", "Include", "select", "no other fields", options=["no other fields", "all other fields"])]},
    {"type": "data.aggregate", "label": "Aggregate", "group": "Data transformation", "icon": "aggregate", "inputs": ["in"],
     "outputs": ["main"], "description": "Collect items or fields into one item with lists.",
     "params": [P("mode", "Aggregate", "select", "individual fields", options=["individual fields", "all item data"]),
                P("fields", "Fields (comma separated)", "text", "", show_if={"mode": "individual fields"}),
                P("into", "Put into field", "text", "data", show_if={"mode": "all item data"})]},
    {"type": "data.summarize", "label": "Summarize", "group": "Data transformation", "icon": "sigma", "inputs": ["in"],
     "outputs": ["main"], "description": "Group and count, sum, average… like a pivot table.",
     "params": [P("aggregations", "Aggregations", "aggregations", [{"aggregation": "count", "field": ""}]),
                P("group_by", "Group by fields (comma separated)", "text", "")]},
    {"type": "data.sort", "label": "Sort", "group": "Data transformation", "icon": "sort", "inputs": ["in"],
     "outputs": ["main"], "description": "Order items by fields, or shuffle them.",
     "params": [P("mode", "Sort", "select", "fields", options=["fields", "random"]),
                P("fields", "Fields", "sortfields", [{"field": "", "order": "ascending"}], show_if={"mode": "fields"})]},
    {"type": "data.limit", "label": "Limit", "group": "Data transformation", "icon": "limit", "inputs": ["in"],
     "outputs": ["main"], "description": "Keep only the first or last items.",
     "params": [P("max_items", "Max items", "integer", 1, min=0),
                P("keep", "Keep", "select", "first items", options=["first items", "last items"])]},
    {"type": "data.dedupe", "label": "Remove duplicates", "group": "Data transformation", "icon": "dedupe",
     "inputs": ["in"], "outputs": ["main"], "description": "Drop items that repeat.",
     "params": [P("compare", "Compare", "select", "all fields", options=["all fields", "selected fields"]),
                P("fields", "Fields", "text", "", show_if={"compare": "selected fields"})]},
    {"type": "data.compare", "label": "Compare datasets", "group": "Data transformation", "icon": "compare",
     "inputs": ["a", "b"], "outputs": ["in a only", "same", "different", "in b only"],
     "description": "Find what is only in a, only in b, the same, or different.",
     "params": [P("field_a", "Field in a", "text", "", required=True), P("field_b", "Field in b", "text", "")]},
    {"type": "data.datetime", "label": "Date & time", "group": "Data transformation", "icon": "calendar",
     "inputs": ["in"], "optional_input": True, "outputs": ["main"], "description": "Get, add to, or format dates.",
     "params": [P("operation", "Operation", "select", "format", options=["format", "add", "subtract", "current date"]),
                P("date", "Date", "text", "", placeholder="{{ $json.created }}"),
                P("amount", "Amount", "number", 1, show_if={"operation": "add"}),
                P("unit", "Unit", "select", "days", options=list(UNITS)),
                P("format", "Format", "text", "%Y-%m-%d", help="Python strftime, or iso"),
                P("output_field", "Output field", "text", "date")]},
    {"type": "data.crypto", "label": "Crypto", "group": "Data transformation", "icon": "lock", "inputs": ["in"],
     "outputs": ["main"], "description": "Hash, sign (HMAC) or make an id.",
     "params": [P("action", "Action", "select", "hash", options=["hash", "hmac", "uuid"]),
                P("algorithm", "Algorithm", "select", "sha256", options=["md5", "sha1", "sha256", "sha512"]),
                P("value", "Value", "text", ""), P("secret", "Secret", "text", "", show_if={"action": "hmac"}),
                P("output_field", "Output field", "text", "data")]},
    {"type": "data.xml", "label": "XML", "group": "Data transformation", "icon": "code", "inputs": ["in"],
     "outputs": ["main"], "description": "Convert between XML and JSON.",
     "params": [P("mode", "Mode", "select", "xml to json", options=["xml to json", "json to xml"]),
                P("field", "Field", "text", "data"), P("root", "Root element", "text", "root",
                                                      show_if={"mode": "json to xml"})]},
    {"type": "data.code", "label": "Code", "group": "Data transformation", "icon": "terminal", "inputs": ["in"],
     "optional_input": True, "outputs": ["main"], "description": "Write Python to change the items.",
     "params": [P("mode", "Mode", "select", "once for all items", options=["once for all items", "once for each item"]),
                P("code", "Python", "code",
                  "# items: a list of {'json': {...}}; return the new list\nfor item in items:\n    item['json']['new'] = 1\nreturn items"),
                P("timeout", "Time limit (seconds)", "integer", 60)]},
    {"type": "data.manual", "label": "Manual data", "group": "Core", "icon": "rows", "inputs": ["in"],
     "optional_input": True, "outputs": ["main"], "description": "Items you type, as JSON.",
     "params": [P("rows", "Items (JSON)", "json", '[\n  {"name": "example", "value": 1}\n]')]},
    # files
    {"type": "file.to", "label": "Convert to file", "group": "Files", "icon": "file-out", "inputs": ["in"],
     "outputs": ["main"], "description": "Write all items to a CSV, Excel, JSON, Parquet or text file.",
     "params": [P("format", "Format", "select", "csv", options=["csv", "xlsx", "json", "parquet", "txt"]),
                P("path", "File", "path", "export-{date}.csv"),
                P("field", "Text field", "text", "text", show_if={"format": "txt"})]},
    {"type": "file.from", "label": "Extract from file", "group": "Files", "icon": "file-in", "inputs": ["in"],
     "optional_input": True, "outputs": ["main"], "description": "Read items from a CSV, Excel, JSON, PDF or text file.",
     "params": [P("path", "File", "path", "", placeholder="{{ $json.file }} or a path", required=True)]},
    # core
    {"type": "core.http", "label": "HTTP Request", "group": "Core", "icon": "globe", "inputs": ["in"],
     "optional_input": True, "outputs": ["main"], "description": "Call any API.",
     "params": [P("method", "Method", "select", "GET", options=["GET", "POST", "PUT", "PATCH", "DELETE"]),
                P("url", "URL", "text", "", required=True, placeholder="https://api.example.com/items/{{ $json.id }}"),
                P("credential", "Authentication", "credential", "", credential_types=["bearer", "header", "basic"]),
                KV("query", "Query parameters"), KV("headers", "Headers"),
                P("send_body", "Send a body", "bool", False),
                P("body", "Body (JSON; empty: the item)", "json", "", show_if={"send_body": True}),
                P("split_list", "A list answer becomes items", "bool", True),
                P("once", "Call once (not per item)", "bool", False),
                P("timeout", "Time limit (seconds)", "integer", 30)]},
    {"type": "core.email", "label": "Send email", "group": "Core", "icon": "mail", "inputs": ["in"], "outputs": ["main"],
     "description": "Send an email for each item (SMTP).",
     "params": [P("credential", "SMTP account", "credential", "", credential_types=["smtp"], required=True),
                P("from", "From", "text", ""), P("to", "To", "text", "", required=True),
                P("subject", "Subject", "text", ""), P("text", "Text", "textarea", ""),
                P("html", "HTML (optional)", "textarea", "")]},
    {"type": "core.command", "label": "Execute command", "group": "Core", "icon": "terminal", "inputs": ["in"],
     "optional_input": True, "outputs": ["main"], "description": "Run a command on this computer.",
     "params": [P("command", "Command", "text", "", required=True), P("once", "Run once (not per item)", "bool", True),
                P("timeout", "Time limit (seconds)", "integer", 300)]},
    {"type": "core.rss", "label": "RSS read", "group": "Core", "icon": "rss", "inputs": ["in"], "optional_input": True,
     "outputs": ["main"], "description": "Read the items of an RSS or Atom feed.",
     "params": [P("url", "Feed URL", "text", "", required=True), P("limit", "Max items", "integer", 50)]},
]

CORE_RUNNERS = {
    "flow.if": run_if, "flow.switch": run_switch, "flow.filter": run_filter2, "flow.merge": run_merge2,
    "flow.wait": run_wait, "flow.noop": run_noop, "flow.stop": run_stop, "flow.execute": run_execute_workflow,
    "data.set": run_set, "data.rename": run_rename, "data.split_out": run_split_out, "data.aggregate": run_aggregate,
    "data.summarize": run_summarize, "data.sort": run_sort2, "data.limit": run_limit, "data.dedupe": run_dedupe,
    "data.compare": run_compare, "data.datetime": run_datetime, "data.crypto": run_crypto, "data.xml": run_xml,
    "data.code": run_code, "data.manual": run_manual_data, "file.to": run_to_file, "file.from": run_from_file,
    "core.http": run_http2, "core.email": run_email, "core.command": run_command, "core.rss": run_rss,
}
