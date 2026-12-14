"""Data preparation: a list of steps applied to a table, in order. The Data editor records them, a saved dataset keeps
them as its recipe, and the Vixana Data Preparation node repeats them on new rows.

The source table is never changed: ``apply_steps`` returns a new one. Computed columns use a small expression
language (column names, numbers, text, ``+ - * / // %``, comparisons, ``and or not`` and a few functions), parsed
with ``ast``; nothing else of Python can be reached.
"""

from __future__ import annotations

import ast
import operator
from typing import Any

import numpy as np
import pandas as pd

from .store import LibraryError

# steps that point at row positions: meaningful only on the table they were made on, not on new data
POSITIONAL = {"set_cell", "delete_rows", "keep_range"}
MAX_STEPS = 500

_BIN = {ast.Add: operator.add, ast.Sub: operator.sub, ast.Mult: operator.mul, ast.Div: operator.truediv,
        ast.FloorDiv: operator.floordiv, ast.Mod: operator.mod}
_CMP = {ast.Eq: operator.eq, ast.NotEq: operator.ne, ast.Lt: operator.lt, ast.LtE: operator.le, ast.Gt: operator.gt,
        ast.GtE: operator.ge}
_FUNCS = {
    "abs": lambda x: x.abs() if isinstance(x, pd.Series) else abs(x),
    "round": lambda x, n=0: x.round(int(n)) if isinstance(x, pd.Series) else round(x, int(n)),
    "log": np.log, "sqrt": np.sqrt,
    "lower": lambda x: x.astype("string").str.lower(), "upper": lambda x: x.astype("string").str.upper(),
    "length": lambda x: x.astype("string").str.len(), "text": lambda x: x.astype("string"),
    "number": lambda x: pd.to_numeric(x, errors="coerce"),
}


def _is_text(value: Any) -> bool:
    if isinstance(value, pd.Series):
        if pd.api.types.is_numeric_dtype(value) or pd.api.types.is_bool_dtype(value):
            return False
        return value.dropna().map(lambda v: isinstance(v, str)).any()
    return isinstance(value, str)


def formula(df: pd.DataFrame, text: str) -> Any:
    """``monthly_charge * 12``, ``age > 40 and plan == "Basic"``, ``col("monthly charge") / 2``."""
    if len(text) > 500:
        raise LibraryError("that formula is too long")
    try:
        tree = ast.parse(text, mode="eval")
    except SyntaxError as exc:
        raise LibraryError(f"could not read the formula: {exc.msg}") from exc

    def column(name: str) -> pd.Series:
        if name not in df.columns:
            raise LibraryError(f"no column called {name!r}")
        return df[name]

    def walk(node: ast.AST) -> Any:
        if isinstance(node, ast.Constant) and isinstance(node.value, (int, float, str, bool, type(None))):
            return node.value
        if isinstance(node, ast.Name):
            return column(node.id)
        if isinstance(node, ast.BinOp) and type(node.op) in _BIN:
            left, right = walk(node.left), walk(node.right)
            if not isinstance(node.op, ast.Add) and (_is_text(left) or _is_text(right)):
                raise LibraryError("that arithmetic needs numbers; one side is text (change the column's type first)")
            return _BIN[type(node.op)](left, right)
        if isinstance(node, ast.UnaryOp) and isinstance(node.op, ast.USub):
            return -walk(node.operand)
        if isinstance(node, ast.UnaryOp) and isinstance(node.op, ast.Not):
            value = walk(node.operand)
            return ~value.astype(bool) if isinstance(value, pd.Series) else not value
        if isinstance(node, ast.Compare) and len(node.ops) == 1 and type(node.ops[0]) in _CMP:
            return _CMP[type(node.ops[0])](walk(node.left), walk(node.comparators[0]))
        if isinstance(node, ast.BoolOp):
            values = [walk(v) for v in node.values]
            join = operator.and_ if isinstance(node.op, ast.And) else operator.or_
            out = values[0]
            for v in values[1:]:
                out = join(out, v)
            return out
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and not node.keywords:
            args = [walk(a) for a in node.args]
            if node.func.id == "col" and len(args) == 1 and isinstance(args[0], str):
                return column(args[0])
            if node.func.id in _FUNCS:
                return _FUNCS[node.func.id](*args)
        raise LibraryError("a formula can use column names, numbers, text, + - * / %, comparisons, and/or/not and "
                           f"{', '.join(sorted(_FUNCS))}, col(\"name\")")

    try:
        return walk(tree.body)
    except LibraryError:
        raise
    except Exception as exc:  # noqa: BLE001 - e.g. text times text
        raise LibraryError(f"the formula failed: {exc}") from exc


def _need(df: pd.DataFrame, columns: Any) -> list[str]:
    names = [str(c) for c in (columns if isinstance(columns, list) else [columns]) if c not in (None, "")]
    missing = [c for c in names if c not in df.columns]
    if missing:
        raise LibraryError(f"no column called {', '.join(map(repr, missing))}")
    return names


def _typed(value: Any, series: pd.Series) -> Any:
    """A typed value from the editor (text) as the column's kind."""
    if value is None or value == "":
        return None
    if series.isna().all():  # nothing says what the column holds (new rows): a number stays a number
        try:
            number = float(value)
            return int(number) if number.is_integer() else number
        except (TypeError, ValueError):
            return str(value)
    if pd.api.types.is_bool_dtype(series):
        return str(value).strip().lower() in ("1", "true", "yes")
    if pd.api.types.is_numeric_dtype(series):
        try:
            number = float(value)
        except (TypeError, ValueError):
            raise LibraryError(f"{value!r} is not a number (the column {series.name!r} holds numbers; "
                               "change its type first)") from None
        return int(number) if number.is_integer() and pd.api.types.is_integer_dtype(series) else number
    return str(value)


def _mask(df: pd.DataFrame, column: str, op: str, value: Any) -> pd.Series:
    _need(df, column)
    s = df[column]
    if op == "is empty":
        return s.isna() | (s.astype("string").str.strip() == "").fillna(False)
    if op == "is not empty":
        return ~_mask(df, column, "is empty", None)
    if op == "contains":
        return s.astype("string").str.contains(str(value), case=False, regex=False).fillna(False).astype(bool)
    funcs = {"=": operator.eq, "≠": operator.ne, "!=": operator.ne, "<": operator.lt, "≤": operator.le,
             "<=": operator.le, ">": operator.gt, "≥": operator.ge, ">=": operator.ge, "==": operator.eq}
    if op not in funcs:
        raise LibraryError(f"unknown comparison {op!r}")
    if pd.api.types.is_numeric_dtype(s) and not pd.api.types.is_bool_dtype(s):
        try:
            target: Any = float(value)
        except (TypeError, ValueError):
            raise LibraryError(f"{column!r} holds numbers; {value!r} is not one") from None
        left = s
    else:
        target, left = str(value), s.astype("string")
    return funcs[op](left, target).fillna(op in ("≠", "!=")).astype(bool)


def apply_step(df: pd.DataFrame, step: dict[str, Any]) -> pd.DataFrame:
    op = step.get("op")
    if op == "set_cell":
        column = _need(df, step.get("column"))[0]
        row = int(step.get("row", -1))
        if not 0 <= row < len(df):
            raise LibraryError(f"there is no row {row + 1}")
        out = df.copy()
        value = _typed(step.get("value"), out[column])
        if value is None and pd.api.types.is_integer_dtype(out[column]):
            out[column] = out[column].astype("float64")
        elif isinstance(value, float) and pd.api.types.is_integer_dtype(out[column]):
            out[column] = out[column].astype("float64")
        elif isinstance(out[column].dtype, pd.CategoricalDtype):
            out[column] = out[column].astype("object")
        out.iloc[row, out.columns.get_loc(column)] = np.nan if value is None else value
        return out
    if op == "delete_rows":
        rows = [int(r) for r in step.get("rows") or [] if 0 <= int(r) < len(df)]
        return df.drop(df.index[rows]).reset_index(drop=True)
    if op == "keep_range":  # rows start..end as shown (1-based, inclusive): "cut the training rows"
        start = max(1, int(step.get("start") or 1))
        end = min(len(df), int(step.get("end") or len(df)))
        if end < start:
            raise LibraryError("the last row is before the first one")
        return df.iloc[start - 1:end].reset_index(drop=True)
    if op == "filter_rows":
        mask = _mask(df, str(step.get("column")), str(step.get("operator")), step.get("value"))
        return df[mask if step.get("keep", True) else ~mask].reset_index(drop=True)
    if op in ("add_column", "set_column"):
        name = str(step.get("name") or "").strip()
        if not name:
            raise LibraryError("give the column a name")
        value = formula(df, str(step.get("formula") or "")) if step.get("formula") else step.get("value")
        return df.assign(**{name: value})
    if op == "rename":
        column = _need(df, step.get("column"))[0]
        to = str(step.get("to") or "").strip()
        if not to or (to != column and to in df.columns):
            raise LibraryError("choose a new name that no other column has")
        return df.rename(columns={column: to})
    if op == "drop_columns":
        return df.drop(columns=_need(df, step.get("columns")))
    if op == "keep_columns":
        return df[_need(df, step.get("columns"))]
    if op == "set_type":
        column = _need(df, step.get("column"))[0]
        kind = step.get("type")
        s = df[column]
        if kind == "number":
            converted = pd.to_numeric(s, errors="coerce")
        elif kind == "text":
            converted = s.astype("string").astype("object")
        elif kind == "boolean":
            converted = s.astype("string").str.strip().str.lower().isin(["1", "true", "yes"])
        elif kind == "date":
            converted = pd.to_datetime(s, errors="coerce", format="mixed")
        else:
            raise LibraryError("the type is number, text, boolean or date")
        return df.assign(**{column: converted})
    if op == "fill_missing":
        column = _need(df, step.get("column"))[0]
        method = step.get("method", "value")
        s = df[column]
        if s.isna().all() and s.dtype == object:
            s = s.astype("float64")  # an empty column from JSON: let the filled value decide its kind
            if method == "value" and isinstance(_typed(step.get("value"), s), str):
                s = s.astype("object")
        if method == "value":
            fill: Any = _typed(step.get("value"), s)
        elif method in ("mean", "median"):
            if not pd.api.types.is_numeric_dtype(s):
                raise LibraryError(f"{column!r} does not hold numbers: use the most common value")
            fill = getattr(s, method)()
        elif method == "mode":
            common = s.mode(dropna=True)
            fill = common.iloc[0] if len(common) else None
        else:
            raise LibraryError("fill with a value, the mean, the median or the most common value")
        if fill is None:
            return df
        if pd.api.types.is_integer_dtype(s):
            s = s.astype("float64")
        elif isinstance(s.dtype, pd.CategoricalDtype):
            s = s.astype("object")
        return df.assign(**{column: s.fillna(fill)})
    if op == "drop_missing":
        columns = _need(df, step.get("columns") or []) or None
        return df.dropna(subset=columns).reset_index(drop=True)
    if op == "drop_duplicates":
        columns = _need(df, step.get("columns") or []) or None
        return df.drop_duplicates(subset=columns).reset_index(drop=True)
    if op == "sort":
        column = _need(df, step.get("column"))[0]
        return df.sort_values(column, ascending=bool(step.get("ascending", True)), kind="stable").reset_index(drop=True)
    if op == "replace":
        column = _need(df, step.get("column"))[0]
        s = df[column]
        find = _typed(step.get("find"), s)
        new = _typed(step.get("value"), s)
        if isinstance(s.dtype, pd.CategoricalDtype):
            s = s.astype("object")
        mask = s.isna() if find is None else (s == find).fillna(False)
        return df.assign(**{column: s.mask(mask.astype(bool), np.nan if new is None else new)})
    raise LibraryError(f"unknown step {op!r}")


def apply_steps(df: pd.DataFrame, steps: list[dict[str, Any]], *, skip_positional: bool = False) -> pd.DataFrame:
    if len(steps) > MAX_STEPS:
        raise LibraryError(f"at most {MAX_STEPS} steps: save a version and continue from it")
    for i, step in enumerate(steps):
        if skip_positional and step.get("op") in POSITIONAL:
            continue
        try:
            df = apply_step(df, step)
        except LibraryError as exc:
            raise LibraryError(f"step {i + 1} ({step.get('op')}): {exc}") from exc
    return df
