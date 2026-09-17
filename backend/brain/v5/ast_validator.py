"""
ast_validator.py — Static AST Whitelist & Sandbox-Escape Validator for Stage 4.

Pre-screens LLM-generated feature calculation code before any subprocess execution.
Uses a strict AST Node Whitelist, Structural Method Allowlisting, and Pandas I/O Denylist:
- Whitelists only safe AST structural constructs (functions, assignments, math, subscripts, calls).
- Structural Allowlist: Restricts attribute/method access to an explicit set of safe pandas/numpy operations.
- Denies all pandas I/O methods (read_csv, read_pickle, to_pickle, read_sql, etc.) and code evaluation (.query(), .eval()).
- Rejects imports outside pandas, numpy, and math.
- Detects and rejects attribute-chain exploits (__class__, __subclasses__, __globals__, __mro__, etc.).
- Banned builtins: getattr, setattr, delattr, eval, exec, open, compile, globals, locals, vars, dir, type, __import__.
- Inspects string literals for obfuscated attribute or module names.
"""

from __future__ import annotations

import ast
from typing import Tuple

# Allowed module imports (names and aliases)
ALLOWED_MODULES = {"pandas", "pd", "numpy", "np", "math"}

# Pandas I/O methods and dynamic code execution methods explicitly banned
FORBIDDEN_PANDAS_METHODS = {
    "read_csv", "read_json", "read_html", "read_excel", "read_parquet",
    "read_pickle", "read_sql", "read_feather", "read_hdf", "read_stata",
    "read_sas", "read_spss", "read_clipboard", "read_fwf", "read_gbq",
    "to_pickle", "to_sql", "to_csv", "to_json", "to_html", "to_excel",
    "to_feather", "to_parquet", "to_hdf", "to_stata", "to_gbq", "to_clipboard",
    "query", "eval"
}

# Strictly forbidden identifier names (builtins, modules, dangerous functions)
FORBIDDEN_IDENTIFIERS = {
    "os", "sys", "subprocess", "socket", "shutil", "urllib", "requests",
    "builtins", "pathlib", "ctypes", "open", "eval", "exec", "__import__",
    "globals", "locals", "getattr", "setattr", "delattr", "hasattr", "compile",
    "breakpoint", "input", "exit", "quit", "file", "system", "vars", "dir",
    "type", "isinstance", "issubclass"
} | FORBIDDEN_PANDAS_METHODS

# Forbidden dunder/internal attribute names used in sandbox escapes
FORBIDDEN_ATTRIBUTES = {
    "__class__", "__subclasses__", "__bases__", "__mro__", "__globals__",
    "__builtins__", "__code__", "__closure__", "__dict__", "__module__",
    "__import__", "__name__", "__qualname__", "__self__", "__func__"
} | FORBIDDEN_PANDAS_METHODS

# Structural Allowlist: ONLY these attributes and methods are permitted on any object/module
ALLOWED_ATTRIBUTES_AND_METHODS = {
    # Variables and functions
    "df", "np", "pd", "math", "custom_feature", "Series", "DataFrame",
    # Math & Arithmetic operations
    "add", "sub", "mul", "div", "truediv", "floordiv", "mod", "pow", "abs",
    "log", "log1p", "log10", "exp", "expm1", "sqrt", "square", "sin", "cos", "tan",
    "clip", "round", "sum", "mean", "std", "var", "min", "max", "median", "quantile",
    # Data transformations
    "iloc", "loc", "astype", "fillna", "bfill", "ffill", "isna", "isnull",
    "notna", "notnull", "isin", "replace", "select_dtypes", "copy", "drop",
    "rename", "reset_index", "set_index", "apply", "map", "transform", "values",
    "to_numpy", "shape", "columns", "index", "dtype", "dtypes", "nunique", "value_counts",
    # Accessors
    "str", "cat", "dt",
    # Numpy specific math helpers
    "where", "maximum", "minimum", "nan", "inf", "pi", "e"
}

# Whitelisted AST Node Types
ALLOWED_AST_NODES = (
    ast.Module,
    ast.FunctionDef,
    ast.arguments,
    ast.arg,
    ast.Assign,
    ast.AugAssign,
    ast.Return,
    ast.If,
    ast.For,
    ast.Compare,
    ast.BinOp,
    ast.UnaryOp,
    ast.Subscript,
    ast.Slice,
    ast.Name,
    ast.Attribute,
    ast.Call,
    ast.Constant,
    ast.List,
    ast.Tuple,
    ast.Dict,
    ast.Set,
    ast.Expr,
    ast.Pass,
    ast.Load,
    ast.Store,
    ast.Add,
    ast.Sub,
    ast.Mult,
    ast.Div,
    ast.FloorDiv,
    ast.Mod,
    ast.Pow,
    ast.BitAnd,
    ast.BitOr,
    ast.BitXor,
    ast.LShift,
    ast.RShift,
    ast.And,
    ast.Or,
    ast.Not,
    ast.Eq,
    ast.NotEq,
    ast.Lt,
    ast.LtE,
    ast.Gt,
    ast.GtE,
    ast.Is,
    ast.IsNot,
    ast.In,
    ast.NotIn,
    ast.USub,
    ast.UAdd,
    ast.Import,
    ast.ImportFrom,
    ast.alias,
    ast.keyword,
)


class _ASTWhitelistVisitor(ast.NodeVisitor):
    def __init__(self) -> None:
        self.is_valid = True
        self.error_reason: str | None = None

    def _reject(self, node: ast.AST, reason: str) -> None:
        if self.is_valid:
            self.is_valid = False
            line_no = getattr(node, "lineno", "?")
            self.error_reason = f"AST Security Rejection (line {line_no}): {reason}"

    def generic_visit(self, node: ast.AST) -> None:
        # Enforce AST Node Whitelist
        if not isinstance(node, ALLOWED_AST_NODES):
            node_type = type(node).__name__
            self._reject(node, f"Disallowed AST construct '{node_type}'.")
            return
        super().generic_visit(node)

    def visit_Import(self, node: ast.Import) -> None:
        for alias in node.names:
            mod_root = alias.name.split(".")[0]
            if mod_root not in ALLOWED_MODULES:
                self._reject(node, f"Forbidden import '{alias.name}'. Only pandas, numpy, and math are permitted.")
        self.generic_visit(node)

    def visit_ImportFrom(self, node: ast.ImportFrom) -> None:
        if node.module:
            mod_root = node.module.split(".")[0]
            if mod_root not in ALLOWED_MODULES:
                self._reject(node, f"Forbidden import from '{node.module}'. Only pandas, numpy, and math are permitted.")
        else:
            self._reject(node, "Relative imports are strictly forbidden.")
        self.generic_visit(node)

    def visit_Name(self, node: ast.Name) -> None:
        if node.id in FORBIDDEN_IDENTIFIERS:
            self._reject(node, f"Usage of forbidden identifier '{node.id}' is disallowed.")
        if node.id in FORBIDDEN_ATTRIBUTES or (node.id.startswith("__") and node.id.endswith("__")):
            self._reject(node, f"Dunder identifier '{node.id}' is disallowed.")
        self.generic_visit(node)

    def visit_Attribute(self, node: ast.Attribute) -> None:
        if node.attr in FORBIDDEN_IDENTIFIERS or node.attr in FORBIDDEN_ATTRIBUTES:
            self._reject(node, f"Access to forbidden attribute '{node.attr}' is disallowed.")
        if node.attr.startswith("__") and node.attr.endswith("__"):
            self._reject(node, f"Dunder attribute access '{node.attr}' is disallowed.")
        if node.attr not in ALLOWED_ATTRIBUTES_AND_METHODS:
            self._reject(node, f"Attribute/Method '{node.attr}' is not in the approved structural safety allowlist.")
        self.generic_visit(node)

    def visit_Call(self, node: ast.Call) -> None:
        # Check function identifier
        if isinstance(node.func, ast.Name):
            if node.func.id in FORBIDDEN_IDENTIFIERS:
                self._reject(node, f"Call to forbidden builtin/function '{node.func.id}' is disallowed.")
        elif isinstance(node.func, ast.Attribute):
            if node.func.attr in FORBIDDEN_IDENTIFIERS or node.func.attr in FORBIDDEN_ATTRIBUTES:
                self._reject(node, f"Call to forbidden attribute '{node.func.attr}' is disallowed.")
            if node.func.attr not in ALLOWED_ATTRIBUTES_AND_METHODS:
                self._reject(node, f"Call to method '{node.func.attr}' is not in the approved structural safety allowlist.")
        self.generic_visit(node)

    def visit_Constant(self, node: ast.Constant) -> None:
        # Check string constants for obfuscated attribute or module injection
        if isinstance(node.value, str):
            s_val = node.value.strip()
            for forbidden_tok in FORBIDDEN_ATTRIBUTES:
                if forbidden_tok in s_val:
                    self._reject(node, f"String literal contains forbidden token '{forbidden_tok}'.")
            for forbidden_id in ("import ", "subprocess", "os.system", "os.popen", "eval(", "exec(", "read_csv", "read_pickle", ".query("):
                if forbidden_id in s_val:
                    self._reject(node, f"String literal contains dangerous command sequence '{forbidden_id}'.")
        self.generic_visit(node)


def validate_code_ast(code_body: str) -> Tuple[bool, str | None]:
    """
    Statically parse and validate candidate code body against security whitelist & escape rules.

    Returns:
        (is_valid, error_reason_if_invalid)
    """
    if not code_body or not code_body.strip():
        return False, "Code body is empty."

    # Format code body: if user didn't write def custom_feature(df): wrap it
    test_code = code_body.strip()
    if "def custom_feature" not in test_code:
        indented = "\n".join("    " + line for line in test_code.splitlines())
        full_code = f"def custom_feature(df):\n{indented}\n"
    else:
        full_code = test_code

    try:
        tree = ast.parse(full_code)
    except SyntaxError as exc:
        return False, f"AST Syntax Error at line {exc.lineno}: {exc.msg}"

    visitor = _ASTWhitelistVisitor()
    visitor.visit(tree)

    return visitor.is_valid, visitor.error_reason
