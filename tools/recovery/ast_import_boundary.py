#!/usr/bin/env python3
"""Import-free potential-eager V6 graph over a committed Git tree.

Adapted from the R27/R28 boundary analyzers. This is a conservative static
inventory, never authorization to import, construct, or run an engine module.
"""
from __future__ import annotations

import argparse
import ast
from collections import deque
import hashlib
import importlib.util
import json
from pathlib import Path
import subprocess


PREFIX = "backend.automl.v6"
SOURCE_PREFIX = "backend/automl/v6/"
ROOTS = ("decision_trace", "scientific_integrity",
         "bounded_improvement_controller", "deterministic_coordinator",
         "modeling_search", "modeling_executor", "stage2_execution_contract")
HAZARD_NAMES = {PREFIX + ".trial_authority", PREFIX + ".modeling_search",
                PREFIX + ".modeling_executor"}


def git(repo: Path, *args: str) -> bytes:
    return subprocess.check_output(["git", "-C", str(repo), *args])


def module_name(path: str) -> str:
    if not path.startswith(SOURCE_PREFIX) or not path.endswith(".py"):
        raise ValueError("outside V6 Python source: " + path)
    stem = path[:-3].replace("/", ".")
    return stem[:-9] if stem.endswith(".__init__") else stem


def committed_modules(repo: Path, ref: str) -> dict[str, tuple[str, bytes, str]]:
    """Read exact regular Git blobs; no Python source module is imported."""
    raw = git(repo, "ls-tree", "-rz", "--full-tree", ref, "--", "backend/automl/v6")
    result = {}
    for record in filter(None, raw.split(b"\0")):
        header, name = record.split(b"\t", 1)
        mode, kind, blob = header.split(b" ")
        path = name.decode("utf-8", "surrogateescape")
        if not path.endswith(".py"):
            continue
        if kind != b"blob" or mode not in (b"100644", b"100755"):
            raise ValueError("non-regular V6 source in Git: " + path)
        name = module_name(path)
        if name in result:
            raise ValueError("duplicate V6 module: " + name)
        source = git(repo, "cat-file", "blob", blob.decode())
        result[name] = (path, source, hashlib.sha256(source).hexdigest())
    if PREFIX not in result:
        raise ValueError("V6 package initializer absent")
    return result


def eager_nodes(statements):
    """Include top-level branches and class bodies, but defer function bodies."""
    for statement in statements:
        if isinstance(statement, (ast.FunctionDef, ast.AsyncFunctionDef)):
            continue
        yield statement
        if isinstance(statement, ast.ClassDef):
            yield from eager_nodes(statement.body)
        elif isinstance(statement, (ast.If, ast.For, ast.AsyncFor, ast.While)):
            yield from eager_nodes(statement.body)
            yield from eager_nodes(statement.orelse)
        elif isinstance(statement, (ast.Try, ast.TryStar)):
            yield from eager_nodes(statement.body)
            for handler in statement.handlers:
                yield from eager_nodes(handler.body)
            yield from eager_nodes(statement.orelse)
            yield from eager_nodes(statement.finalbody)
        elif isinstance(statement, (ast.With, ast.AsyncWith)):
            yield from eager_nodes(statement.body)
        elif isinstance(statement, ast.Match):
            for case in statement.cases:
                yield from eager_nodes(case.body)


def dependencies(module: str, tree: ast.Module, known: set[str]) -> list[str]:
    found = set()
    package = module if module == PREFIX else module.rpartition(".")[0]
    for node in eager_nodes(tree.body):
        if isinstance(node, ast.Import):
            found.update(alias.name for alias in node.names if alias.name in known)
        elif isinstance(node, ast.ImportFrom):
            try:
                base = (importlib.util.resolve_name("." * node.level + (node.module or ""), package)
                        if node.level else node.module or "")
            except ImportError as exc:
                raise ValueError("unresolvable relative import in " + module) from exc
            if base in known:
                found.add(base)
            found.update(base + "." + alias.name for alias in node.names
                         if base + "." + alias.name in known)
    if module != PREFIX:
        found.add(PREFIX)
    return sorted(found - {module})


def closure(root: str, graph: dict[str, list[str]]) -> dict[str, str | None]:
    parent: dict[str, str | None] = {root: None}
    pending = deque([root])
    while pending:
        node = pending.popleft()
        for child in graph[node]:
            if child not in parent:
                parent[child] = node
                pending.append(child)
    return parent


def evaluated_calls(tree: ast.Module) -> list[dict[str, object]]:
    """Report calls evaluated at import, including decorators and defaults."""
    calls = []

    def visit(node):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.Lambda)):
            expressions = [*node.args.defaults, *(x for x in node.args.kw_defaults if x)]
            if not isinstance(node, ast.Lambda):
                expressions += node.decorator_list
            for expression in expressions:
                visit(expression)
            return
        if isinstance(node, ast.Call):
            calls.append({"line": node.lineno, "callee": ast.unparse(node.func)})
        for child in ast.iter_child_nodes(node):
            visit(child)

    visit(tree)
    return calls


def ledger_checks(tree: ast.Module) -> dict[str, bool]:
    ledger = next((n for n in tree.body if isinstance(n, ast.ClassDef)
                   and n.name == "DecisionLedger"), None)
    if ledger is None:
        raise ValueError("DecisionLedger class missing")
    methods = {n.name: n for n in ledger.body if isinstance(n, ast.FunctionDef)}
    initializer, record = methods["__init__"], methods["record"]
    defaults = dict(zip([arg.arg for arg in initializer.args.args][-len(initializer.args.defaults):],
                        initializer.args.defaults))
    sink = defaults.get("sink_path")
    guarded = any(isinstance(n, ast.If) and "_sink_path is not None" in ast.unparse(n.test)
                  and any(isinstance(child, ast.Call) and isinstance(child.func, ast.Attribute)
                          and child.func.attr == "_persist_event_line"
                          for statement in n.body for child in ast.walk(statement))
                  for n in ast.walk(record))
    return {"default_sink_is_none": isinstance(sink, ast.Constant) and sink.value is None,
            "record_persistence_has_sink_guard": guarded}


def analyze(repo: Path, ref: str = "HEAD") -> dict[str, object]:
    resolved = git(repo, "rev-parse", "--verify", ref + "^{commit}").decode().strip()
    tree_id = git(repo, "rev-parse", "--verify", resolved + "^{tree}").decode().strip()
    modules = committed_modules(repo, resolved)
    known = set(modules)
    trees = {name: ast.parse(source, filename=path)
             for name, (path, source, _) in modules.items()}
    graph = {name: dependencies(name, tree, known) for name, tree in trees.items()}
    roots = {}
    for short_name in ROOTS:
        name = PREFIX + "." + short_name
        if name not in graph:
            continue
        reached = closure(name, graph)
        roots[short_name] = {"potential_eager_modules": len(reached),
                             "hazard_named_modules": sorted(reached.keys() & HAZARD_NAMES),
                             "modules": sorted(reached)}
    ledger_name = PREFIX + ".decision_trace"
    return {"schema": "vixana.r30.committed-ast-boundary/1",
            "commit": resolved, "tree": tree_id,
            "module_count": len(modules),
            "source_sha256": {name: row[2] for name, row in sorted(modules.items())},
            "roots": roots,
            "decision_ledger": ledger_checks(trees[ledger_name]) if ledger_name in trees else None,
            "import_time_calls": {name: evaluated_calls(trees[name]) for name in
                                  (PREFIX + ".trial_authority",
                                   PREFIX + ".bounded_improvement_controller") if name in trees},
            "actual_import_performed": False,
            "limitation": "AST potential-eager graph excludes dynamic imports and function-local imports; no runtime authority"}


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--repo", type=Path, default=Path(__file__).resolve().parents[2])
    parser.add_argument("--ref", default="HEAD")
    args = parser.parse_args()
    print(json.dumps(analyze(args.repo, args.ref), indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
