"""
Single gated entry point for executing agent-proposed feature snippets.

Snippet execution is a specified, tested capability: an agent proposes a small
pandas expression and the resulting column joins the feature set.  The original
implementation ran it through a bare ``exec`` whose globals dict carried the
full builtins, so a snippet could import modules and reach the host.

This module exists because that unsafe form appeared in TWO places
(``stage1_data_council`` and ``data_transforms``) and was removed from only one
-- while a test scoped to a single method certified "no code execution" for the
whole subsystem.  Routing both callers through one function is what makes the
guarantee checkable in one place instead of per call site.

Two layers, both required:

1. :func:`validate_code_ast` -- a strict AST whitelist rejecting imports outside
   pandas/numpy/math, dunder-attribute escapes, pandas I/O, and eval/exec.
2. An execution namespace with ``__builtins__`` emptied, so a construct that
   slipped past the validator still has no builtins to reach for.
"""

from __future__ import annotations

import ast
import logging
from typing import Any

import numpy as np
import pandas as pd

from backend.brain.v5.ast_validator import validate_code_ast

logger = logging.getLogger(__name__)

# Pandas methods that resolve a RUNTIME STRING to another method. A static AST
# whitelist cannot see through them: `df.apply("ev" + "al", expr=...)` reads as
# a call to `apply` (allowed) with a string concatenation, and then dispatches
# to DataFrame.eval at runtime -- defeating the explicit ban on eval/query.
#
# Found by an independent audit and reproduced: that snippet passed
# validate_code_ast and executed, returning the evaluated column.
_STRING_DISPATCH_METHODS = frozenset(
    {"apply", "applymap", "agg", "aggregate", "transform", "pipe", "map"}
)


class SnippetRejected(Exception):
    """Raised when a snippet fails static validation."""


def _reject_string_dispatch(snippet: str) -> str | None:
    """Reject runtime-string method dispatch and string-building obfuscation.

    Feature snippets are column arithmetic. They never need to name a method
    at runtime, so forbidding it costs nothing and closes the whole class of
    bypass rather than one spelling of it.
    """
    try:
        tree = ast.parse(snippet)
    except SyntaxError as exc:
        return f"Syntax error: {exc.msg}"

    for node in ast.walk(tree):
        # Any string-valued expression built by concatenation is obfuscation
        # for this grammar; a legitimate snippet has no use for it.
        if isinstance(node, ast.BinOp) and isinstance(node.op, ast.Add):
            operands = (node.left, node.right)
            if any(isinstance(o, ast.Constant) and isinstance(o.value, str) for o in operands):
                return "String concatenation is not permitted in feature snippets."

        if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute):
            if node.func.attr in _STRING_DISPATCH_METHODS:
                for arg in list(node.args) + [kw.value for kw in node.keywords]:
                    # A literal callable reference is fine; a string -- or
                    # anything not statically a literal -- is a dispatch vector.
                    if not isinstance(arg, ast.Constant) or isinstance(arg.value, str):
                        return (
                            f"'{node.func.attr}' may not be called with a string or "
                            f"computed argument: it dispatches to arbitrary pandas methods."
                        )
    return None


def validate_snippet(code: str) -> str | None:
    """Run BOTH gates over a snippet or formula. Returns a reason, or None if safe.

    Exposed because two other call sites (iterative_feature_research and
    feature_experiment) eval formula strings after calling validate_code_ast
    alone. That is the same partial defence this module was created to
    consolidate: a name-based whitelist cannot see a method named at runtime.
    Every site that executes caller-supplied code must go through here.
    """
    if not isinstance(code, str) or not code.strip():
        return "Snippet was empty or not a string."
    is_valid, reason = validate_code_ast(code)
    if not is_valid:
        return reason or "Snippet failed AST validation."
    return _reject_string_dispatch(code)


def execute_feature_snippet(
    df: pd.DataFrame, snippet: str, *, context: str = "snippet"
) -> tuple[pd.DataFrame, list[str]]:
    """Validate and execute one feature snippet, returning (frame, new columns).

    Rejection is logged and raised rather than silently swallowed: a snippet
    that never ran must not look like a snippet that produced no columns.
    """
    if not isinstance(snippet, str) or not snippet.strip():
        raise SnippetRejected("Snippet was empty or not a string.")

    is_valid, reason = validate_code_ast(snippet)
    if not is_valid:
        logger.warning("[SafeSnippetExec] %s rejected by AST whitelist: %s", context, reason)
        raise SnippetRejected(reason or "Snippet failed AST validation.")

    # Second pass: the name-based whitelist above cannot see a method named at
    # runtime, so it must not be the only gate.
    dispatch_reason = _reject_string_dispatch(snippet)
    if dispatch_reason:
        logger.warning("[SafeSnippetExec] %s rejected by dispatch guard: %s", context, dispatch_reason)
        raise SnippetRejected(dispatch_reason)

    initial_cols = set(df.columns)
    # Emptying __builtins__ is defence in depth behind the validator; without it
    # Python injects the real builtins into any exec globals mapping.
    scope: dict[str, Any] = {"df": df, "np": np, "pd": pd, "__builtins__": {}}
    exec(snippet, scope)  # noqa: S102 - gated by validate_code_ast above

    result = scope.get("df")
    if not isinstance(result, pd.DataFrame):
        raise SnippetRejected("Snippet did not leave a DataFrame in 'df'.")

    return result, [c for c in result.columns if c not in initial_cols]
