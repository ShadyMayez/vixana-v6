"""Expressions in node parameters, evaluated per item: ``Hello {{ $json.name }}``, ``{{ $json.total * 1.2 }}``.

What an expression may use:

- ``$json`` (the item; ``$json.a.b``, ``$json["with space"]``, ``$json.list[0]``), ``$itemIndex``, ``$now``, ``$today``,
  ``$workflow`` (``.id``, ``.name``), ``$execution`` (``.id``), ``$('Node name').item.json`` (that node's item at the
  same index, or its first), ``$('Node name').all()`` (its items);
- arithmetic, comparisons, ``and`` / ``or`` / ``not`` (and ``&&`` / ``||`` / ``!``), ``x if c else y`` and ``c ? x : y``;
- a few functions: ``str int float bool len round abs min max sum sorted json now today``, and methods on text
  (``upper lower strip split replace startswith endswith`` and ``toUpperCase toLowerCase trim includes``), numbers
  (``toFixed``) and lists (``length``, ``join``, ``includes``).

It is parsed with ``ast`` and only those forms are evaluated: no imports, no attribute access outside the item's
fields and the methods above. A parameter that is exactly ``{{ … }}`` keeps the value's type; anything else becomes text.
"""

from __future__ import annotations

import ast
import json
import math
import re
from datetime import date, datetime
from typing import Any, Callable

TEMPLATE = re.compile(r"\{\{(.+?)\}\}", re.S)


class ExpressionError(ValueError):
    pass


class _Dot(dict):
    """A dict whose keys read as attributes (``$json.name``)."""


class NodeRef:
    def __init__(self, items: list[dict[str, Any]], index: int) -> None:
        self._items, self._index = items, index

    @property
    def item(self) -> dict[str, Any]:
        if not self._items:
            return {"json": {}}
        return {"json": self._items[min(self._index, len(self._items) - 1)]}

    def all(self) -> list[dict[str, Any]]:
        return [{"json": i} for i in self._items]

    def first(self) -> dict[str, Any]:
        return {"json": self._items[0] if self._items else {}}


FUNCS: dict[str, Callable[..., Any]] = {
    "str": str, "int": int, "float": float, "bool": bool, "len": len, "round": round, "abs": abs, "min": min,
    "max": max, "sum": sum, "sorted": sorted, "json": lambda v: json.dumps(v, default=str),
    "now": lambda: datetime.now().isoformat(timespec="seconds"), "today": lambda: date.today().isoformat(),
    "floor": math.floor, "ceil": math.ceil,
}
TEXT_METHODS = {
    "upper": str.upper, "lower": str.lower, "strip": str.strip, "split": str.split, "replace": str.replace,
    "startswith": str.startswith, "endswith": str.endswith, "toUpperCase": str.upper, "toLowerCase": str.lower,
    "trim": str.strip, "includes": lambda s, x: x in s, "startsWith": str.startswith, "endsWith": str.endswith,
    "slice": lambda s, a=0, b=None: s[a:b], "padStart": lambda s, n, c=" ": s.rjust(n, c),
}
LIST_METHODS = {"join": lambda xs, sep=",": sep.join(str(x) for x in xs), "includes": lambda xs, x: x in xs,
                "slice": lambda xs, a=0, b=None: xs[a:b], "indexOf": lambda xs, x: xs.index(x) if x in xs else -1}
NUM_METHODS = {"toFixed": lambda n, d=0: f"{n:.{int(d)}f}", "toString": lambda n: str(n)}
BIN = {ast.Add: lambda a, b: (str(a) + str(b)) if isinstance(a, str) or isinstance(b, str) else a + b,
       ast.Sub: lambda a, b: a - b, ast.Mult: lambda a, b: a * b, ast.Div: lambda a, b: a / b,
       ast.FloorDiv: lambda a, b: a // b, ast.Mod: lambda a, b: a % b, ast.Pow: lambda a, b: a ** min(b, 64)}
CMP = {ast.Eq: lambda a, b: a == b, ast.NotEq: lambda a, b: a != b, ast.Lt: lambda a, b: a < b,
       ast.LtE: lambda a, b: a <= b, ast.Gt: lambda a, b: a > b, ast.GtE: lambda a, b: a >= b,
       ast.In: lambda a, b: a in b, ast.NotIn: lambda a, b: a not in b}


def _translate(text: str) -> str:
    """JavaScript-flavoured syntax people paste from other tools, turned into the Python forms we evaluate."""
    out = text.strip()
    out = re.sub(r"\$\(\s*(['\"])(.+?)\1\s*\)", lambda m: f"__node__({json.dumps(m.group(2))})", out)
    out = re.sub(r"\$(json|itemIndex|now|today|workflow|execution|input)\b", r"__\1__", out)
    out = out.replace("===", "==").replace("!==", "!=").replace("&&", " and ").replace("||", " or ")
    out = re.sub(r"!(?!=)", " not ", out)
    out = re.sub(r"\btrue\b", "True", out)
    out = re.sub(r"\bfalse\b", "False", out)
    out = re.sub(r"\bnull\b", "None", out)
    # c ? a : b  ->  (a) if (c) else (b)   (one level, the common case)
    tern = re.fullmatch(r"(.+?)\?(.+?):(.+)", out)
    if tern and "lambda" not in out:
        out = f"({tern.group(2)}) if ({tern.group(1)}) else ({tern.group(3)})"
    return out


class Scope:
    def __init__(self, item: dict[str, Any], index: int = 0, workflow: dict[str, Any] | None = None,
                 execution_id: str = "", nodes: dict[str, list[dict[str, Any]]] | None = None) -> None:
        self.item, self.index = item, index
        self.workflow = workflow or {}
        self.execution_id = execution_id
        self.nodes = nodes or {}

    def name(self, key: str) -> Any:
        values = {"__json__": self.item, "__itemIndex__": self.index,
                  "__now__": datetime.now().isoformat(timespec="seconds"), "__today__": date.today().isoformat(),
                  "__workflow__": {"id": self.workflow.get("id"), "name": self.workflow.get("name")},
                  "__execution__": {"id": self.execution_id},
                  "__input__": {"item": {"json": self.item}}}
        if key in values:
            return values[key]
        if key in ("True", "False", "None"):
            return {"True": True, "False": False, "None": None}[key]
        raise ExpressionError(f"unknown name {key.replace('__', '$', 1).rstrip('_')!r}")


def evaluate(expr: str, scope: Scope) -> Any:
    source = _translate(expr)
    try:
        tree = ast.parse(source, mode="eval")
    except SyntaxError as exc:
        raise ExpressionError(f"cannot read {{{{ {expr.strip()} }}}}: {exc.msg}") from exc

    def ev(node: ast.AST) -> Any:
        if isinstance(node, ast.Expression):
            return ev(node.body)
        if isinstance(node, ast.Constant):
            return node.value
        if isinstance(node, ast.Name):
            return scope.name(node.id)
        if isinstance(node, (ast.List, ast.Tuple)):
            return [ev(e) for e in node.elts]
        if isinstance(node, ast.Dict):
            return {ev(k): ev(v) for k, v in zip(node.keys, node.values) if k is not None}
        if isinstance(node, ast.Attribute):
            if node.attr.startswith("_"):
                raise ExpressionError(f"{node.attr!r}: names starting with _ are not allowed")
            base = ev(node.value)
            if base is None:
                return None
            if isinstance(base, dict):
                return base.get(node.attr)
            if isinstance(base, NodeRef) and node.attr == "item":
                return base.item
            if isinstance(base, (list, str)) and node.attr == "length":
                return len(base)
            return ("__method__", base, node.attr)
        if isinstance(node, ast.Subscript):
            base, key = ev(node.value), ev(node.slice)
            try:
                return base[key]
            except (KeyError, IndexError, TypeError):
                return None
        if isinstance(node, ast.Call):
            if isinstance(node.func, ast.Name) and node.func.id == "__node__":
                name = ev(node.args[0])
                if name not in scope.nodes:
                    raise ExpressionError(f"no node named {name!r} ran before this one")
                return NodeRef(scope.nodes[name], scope.index)
            args = [ev(a) for a in node.args]
            if isinstance(node.func, ast.Name):
                fn = FUNCS.get(node.func.id)
                if fn is None:
                    raise ExpressionError(f"unknown function {node.func.id!r}")
                return fn(*args)
            target = ev(node.func)
            if isinstance(target, tuple) and len(target) == 3 and target[0] == "__method__":
                _, base, method = target
                table = TEXT_METHODS if isinstance(base, str) else LIST_METHODS if isinstance(base, list) else \
                    NUM_METHODS if isinstance(base, (int, float)) else {}
                if method in table:
                    return table[method](base, *args)
                if isinstance(base, NodeRef) and method in ("all", "first"):
                    return getattr(base, method)()
                raise ExpressionError(f"no method {method!r} on {type(base).__name__}")
            raise ExpressionError("only listed functions can be called")
        if isinstance(node, ast.BinOp) and type(node.op) in BIN:
            return BIN[type(node.op)](ev(node.left), ev(node.right))
        if isinstance(node, ast.UnaryOp):
            v = ev(node.operand)
            if isinstance(node.op, ast.Not):
                return not v
            if isinstance(node.op, ast.USub):
                return -v
            return v
        if isinstance(node, ast.BoolOp):
            if isinstance(node.op, ast.And):
                result: Any = True
                for value in node.values:
                    result = ev(value)
                    if not result:
                        return result
                return result
            for value in node.values:
                result = ev(value)
                if result:
                    return result
            return result
        if isinstance(node, ast.Compare):
            left = ev(node.left)
            for op, comp in zip(node.ops, node.comparators):
                right = ev(comp)
                if type(op) not in CMP or not CMP[type(op)](left, right):
                    return False
                left = right
            return True
        if isinstance(node, ast.IfExp):
            return ev(node.body) if ev(node.test) else ev(node.orelse)
        raise ExpressionError(f"{type(node).__name__} is not allowed in an expression")

    try:
        return ev(tree)
    except ExpressionError:
        raise
    except (TypeError, ValueError, ZeroDivisionError, AttributeError) as exc:
        raise ExpressionError(f"{{{{ {expr.strip()} }}}}: {exc}") from exc


def render(value: Any, scope: Scope) -> Any:
    """A parameter's value for one item: expressions filled in; other values unchanged."""
    if isinstance(value, dict):
        return {k: render(v, scope) for k, v in value.items()}
    if isinstance(value, list):
        return [render(v, scope) for v in value]
    if not isinstance(value, str) or "{{" not in value:
        return value
    text = value[1:] if value.startswith("=") else value
    stripped = text.strip()
    if stripped.count("{{") == 1 and stripped.startswith("{{") and stripped.endswith("}}"):
        return evaluate(stripped[2:-2], scope)  # exactly one expression: keep the value's type

    def one(m: re.Match) -> str:
        v = evaluate(m.group(1), scope)
        return json.dumps(v, default=str) if isinstance(v, (dict, list)) else ("" if v is None else str(v))

    return TEMPLATE.sub(one, text)


def has_expression(value: Any) -> bool:
    if isinstance(value, str):
        return "{{" in value
    if isinstance(value, dict):
        return any(has_expression(v) for v in value.values())
    if isinstance(value, list):
        return any(has_expression(v) for v in value)
    return False
