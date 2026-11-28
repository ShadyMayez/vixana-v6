"""A small, safe expression language for the Formula node: arithmetic, comparisons and a few functions on columns.

    monthly_charge * 12
    `support calls` > 3 and plan == "Premium"
    where(churn_p_Yes > 0.5, "call", "ignore")
    round(log(usage_hours + 1), 2)

Names are columns (backticks for names with spaces or symbols). The expression is parsed with ``ast`` and only the
node types below are evaluated, on pandas Series; there are no attributes, subscripts, imports or other calls.
"""

from __future__ import annotations

import ast
import re
from typing import Any, Callable

import numpy as np
import pandas as pd


class ExpressionError(ValueError):
    pass


def _where(cond: Any, a: Any, b: Any) -> Any:
    return np.where(_as_bool(cond), a, b)


def _as_bool(value: Any) -> Any:
    return value.astype(bool) if isinstance(value, pd.Series) else np.asarray(value, dtype=bool)


def _text(fn: Callable[[pd.Series], pd.Series]) -> Callable[[Any], Any]:
    def call(value: Any) -> Any:
        series = value if isinstance(value, pd.Series) else pd.Series(value)
        return fn(series.astype("string"))
    return call


FUNCTIONS: dict[str, Callable[..., Any]] = {
    "abs": np.abs,
    "round": lambda x, n=0: np.round(x, int(n)),
    "log": np.log,
    "exp": np.exp,
    "sqrt": np.sqrt,
    "minimum": np.minimum,
    "maximum": np.maximum,
    "where": _where,
    "isnull": lambda x: pd.isna(x),
    "notnull": lambda x: pd.notna(x),
    "number": lambda x: pd.to_numeric(x, errors="coerce"),
    "text": _text(lambda s: s),
    "lower": _text(lambda s: s.str.lower()),
    "upper": _text(lambda s: s.str.upper()),
    "length": _text(lambda s: s.str.len()),
}

_BINARY = {
    ast.Add: lambda a, b: a + b, ast.Sub: lambda a, b: a - b, ast.Mult: lambda a, b: a * b,
    ast.Div: lambda a, b: a / b, ast.FloorDiv: lambda a, b: a // b, ast.Mod: lambda a, b: a % b,
    ast.Pow: lambda a, b: a ** b,
}
_COMPARE = {
    ast.Eq: lambda a, b: a == b, ast.NotEq: lambda a, b: a != b, ast.Lt: lambda a, b: a < b,
    ast.LtE: lambda a, b: a <= b, ast.Gt: lambda a, b: a > b, ast.GtE: lambda a, b: a >= b,
}
_BACKTICK = re.compile(r"`([^`]+)`")


def _prepare(text: str) -> tuple[ast.Expression, dict[str, str]]:
    names: dict[str, str] = {}

    def swap(m: re.Match) -> str:
        key = f"__col{len(names)}"
        names[key] = m.group(1)
        return key

    source = _BACKTICK.sub(swap, text.strip())
    if not source:
        raise ExpressionError("the expression is empty")
    try:
        tree = ast.parse(source, mode="eval")
    except SyntaxError as exc:
        raise ExpressionError(f"cannot read the expression: {exc.msg}") from exc
    return tree, names


def evaluate(text: str, df: pd.DataFrame) -> Any:
    """The expression's value on ``df``: a Series (or a scalar, broadcast by the caller)."""
    tree, aliases = _prepare(text)

    def column(name: str) -> pd.Series:
        real = aliases.get(name, name)
        if real not in df.columns:
            raise ExpressionError(f"no column named {real!r}")
        return df[real]

    def ev(node: ast.AST) -> Any:
        if isinstance(node, ast.Expression):
            return ev(node.body)
        if isinstance(node, ast.Constant) and isinstance(node.value, (int, float, str, bool, type(None))):
            return node.value
        if isinstance(node, ast.Name):
            if node.id in ("True", "False", "None"):
                return {"True": True, "False": False, "None": None}[node.id]
            return column(node.id)
        if isinstance(node, ast.BinOp) and type(node.op) in _BINARY:
            return _BINARY[type(node.op)](ev(node.left), ev(node.right))
        if isinstance(node, ast.UnaryOp):
            value = ev(node.operand)
            if isinstance(node.op, ast.USub):
                return -value
            if isinstance(node.op, ast.UAdd):
                return value
            if isinstance(node.op, ast.Not):
                return ~_as_bool(value)
        if isinstance(node, ast.BoolOp):
            values = [_as_bool(ev(v)) for v in node.values]
            out = values[0]
            for v in values[1:]:
                out = (out & v) if isinstance(node.op, ast.And) else (out | v)
            return out
        if isinstance(node, ast.Compare):
            left, out = ev(node.left), None
            for op, comparator in zip(node.ops, node.comparators):
                if type(op) not in _COMPARE:
                    raise ExpressionError("only ==, !=, <, <=, > and >= compare values")
                right = ev(comparator)
                part = _COMPARE[type(op)](left, right)
                out = part if out is None else (out & part)
                left = right
            return out
        if isinstance(node, ast.IfExp):
            return _where(ev(node.test), ev(node.body), ev(node.orelse))
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and not node.keywords:
            fn = FUNCTIONS.get(node.func.id)
            if fn is None:
                raise ExpressionError(f"unknown function {node.func.id!r}; use one of {', '.join(sorted(FUNCTIONS))}")
            return fn(*[ev(a) for a in node.args])
        raise ExpressionError(f"{type(node).__name__} is not allowed in an expression")

    return ev(tree)
