"""Committed-source import surface adapted from historical REC-1617.

This scans Python syntax only. It never imports any V6 module, executes AST
nodes, or reuses the historical R17 module-safety classification as a permit.
"""

from __future__ import annotations

import argparse
import ast
import importlib.util
import json
from pathlib import Path

from . import ast_import_boundary as boundary


DYNAMIC = {"__import__", "importlib.import_module", "importlib.util.find_spec"}
BASELINE = "f624a5a8d7247b741ed6757d573b2f00f6ff07a1"


def inspect_source(source: bytes, module: str, is_package: bool, known: set[str]) -> dict:
    """Report all syntactic V6 imports and dynamic call sites with scope."""
    tree = ast.parse(source)
    package = module if is_package else module.rpartition(".")[0]
    edges: set[str] = set()
    calls: list[dict] = []

    def visit(node: ast.AST, scope: str) -> None:
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.Lambda)):
            # Decorators/defaults are definition-time expressions. Treat
            # annotations conservatively here; future annotations may defer.
            for expression in getattr(node, "decorator_list", ()):
                visit(expression, scope)
            for expression in (*node.args.defaults, *(x for x in node.args.kw_defaults if x)):
                visit(expression, scope)
            arguments = [*node.args.posonlyargs, *node.args.args, *node.args.kwonlyargs]
            if node.args.vararg:
                arguments.append(node.args.vararg)
            if node.args.kwarg:
                arguments.append(node.args.kwarg)
            for argument in arguments:
                if argument.annotation is not None:
                    visit(argument.annotation, scope)
            if getattr(node, "returns", None) is not None:
                visit(node.returns, scope)
            body = [node.body] if isinstance(node, ast.Lambda) else node.body
            for child in body:
                visit(child, "function")
            return
        if isinstance(node, ast.ClassDef):
            for expression in (*node.decorator_list, *node.bases,
                               *(keyword.value for keyword in node.keywords)):
                visit(expression, scope)
            for child in node.body:
                visit(child, "class")
            return
        if isinstance(node, ast.Import):
            edges.update(alias.name for alias in node.names if alias.name in known)
        elif isinstance(node, ast.ImportFrom):
            try:
                target = (importlib.util.resolve_name("." * node.level + (node.module or ""), package)
                          if node.level else node.module or "")
            except ImportError as exc:
                raise ValueError(f"unresolvable relative import in {module}") from exc
            if target in known:
                edges.add(target)
            edges.update(target + "." + alias.name for alias in node.names
                         if target + "." + alias.name in known)
        elif isinstance(node, ast.Call):
            callee = ast.unparse(node.func)
            if callee in DYNAMIC:
                calls.append({"line": node.lineno, "callee": callee, "scope": scope})
        for child in ast.iter_child_nodes(node):
            visit(child, scope)

    visit(tree, "module")
    # Python executes package initializers along an import chain. This is an
    # inventory edge, not evidence that any import actually happened.
    for target in tuple(edges) + (module,):
        parts = target.split(".")
        for length in range(1, len(parts)):
            parent = ".".join(parts[:length])
            if parent in known:
                edges.add(parent)
    edges.discard(module)
    return {"all_syntactic_v6_edges": sorted(edges),
            "dynamic_import_calls": sorted(calls, key=lambda row: (row["line"], row["callee"]))}


def analyze(repo: Path, ref: str = "HEAD") -> dict:
    repo = Path(repo).resolve()
    commit = boundary.git(repo, "rev-parse", "--verify", ref + "^{commit}").decode().strip()
    modules = boundary.committed_modules(repo, commit)
    known = set(modules)
    rows = {}
    for name, (path, source, digest) in sorted(modules.items()):
        if source != boundary.git(repo, "show", BASELINE + ":" + path):
            raise ValueError("accepted V6 source differs from baseline: " + path)
        rows[name] = {"path": path, "sha256": digest,
                      **inspect_source(source, name, path.endswith("/__init__.py"), known)}
    return {"schema": "vixana.r30.import-surface/1", "source_commit": commit,
            "source_tree": boundary.git(repo, "rev-parse", commit + "^{tree}").decode().strip(),
            "module_count": len(rows), "actual_v6_import": False,
            "historical_r17_classification_reused": False,
            "limits": ["All-AST edges include deferred and unreachable imports; they are not a runtime closure.",
                       "Dynamic-call names are syntactic and may miss aliases or reflection.",
                       "No source is imported, constructed or executed; this is not a Science permit."],
            "modules": rows}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo", type=Path, default=Path(__file__).resolve().parents[2])
    parser.add_argument("--ref", default="HEAD")
    args = parser.parse_args()
    print(json.dumps(analyze(args.repo, args.ref), sort_keys=True, indent=2))


if __name__ == "__main__":
    main()
