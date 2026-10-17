#!/usr/bin/env python3
"""Static accepted-Git import graph; never imports VIXANA modules."""

from __future__ import annotations

import argparse
import ast
import hashlib
import json
from pathlib import Path
import subprocess
import sys

COMMIT = "185f2add38055e91b4c76854456d249ce28a5e58"
TREE = "7fc4cc3461e41761e0b9ed0e7762d7d58ac155ab"
PREFIX = "backend.automl.v6"


def git(repo: Path, *args: str) -> bytes:
    return subprocess.run(["git", "-C", str(repo), *args],
                          check=True, capture_output=True).stdout


class Imports(ast.NodeVisitor):
    def __init__(self, module: str):
        self.module = module
        self.refs: list[tuple[str, bool, int]] = []
        self.dynamic: list[int] = []
        self.deferred = False

    def visit_FunctionDef(self, node: ast.FunctionDef) -> None:
        old = self.deferred
        self.deferred = True
        self.generic_visit(node)
        self.deferred = old

    visit_AsyncFunctionDef = visit_FunctionDef

    def visit_Import(self, node: ast.Import) -> None:
        self.refs.extend((alias.name, self.deferred, node.lineno) for alias in node.names)

    def visit_ImportFrom(self, node: ast.ImportFrom) -> None:
        if node.level:
            parent = self.module.rsplit(".", 1)[0]
            parts = parent.split(".")
            base = ".".join(parts[:len(parts) - node.level + 1])
            root = base + ("." + node.module if node.module else "")
        else:
            root = node.module or ""
        self.refs.append((root, self.deferred, node.lineno))
        for alias in node.names:
            self.refs.append((root + "." + alias.name, self.deferred, node.lineno))

    def visit_Call(self, node: ast.Call) -> None:
        if isinstance(node.func, ast.Name) and node.func.id == "__import__":
            self.dynamic.append(node.lineno)
        elif isinstance(node.func, ast.Attribute) and node.func.attr in ("import_module", "find_spec"):
            self.dynamic.append(node.lineno)
        self.generic_visit(node)


def analyze(repo: Path, entrypoint: str) -> dict[str, object]:
    if git(repo, "rev-parse", COMMIT + "^{tree}").decode().strip() != TREE:
        raise ValueError("accepted Git tree mismatch")
    paths = {}
    for item in git(repo, "ls-tree", "-r", "-z", COMMIT, "--", "backend/automl/v6").split(b"\0"):
        if not item:
            continue
        meta, path = item.split(b"\t", 1)
        rel = path.decode()
        if not rel.endswith(".py"):
            continue
        name = rel.removesuffix(".py").replace("/", ".")
        if name.endswith(".__init__"):
            name = name.removesuffix(".__init__")
        paths[name] = (rel, meta.decode().split()[2])
    if entrypoint not in paths:
        raise ValueError("entrypoint absent from accepted tree")
    pending = [PREFIX, entrypoint]
    scanned: dict[str, dict[str, object]] = {}
    external: set[str] = set()
    deferred_external: set[str] = set()
    while pending:
        module = pending.pop()
        if module in scanned:
            continue
        path, blob = paths[module]
        raw = git(repo, "cat-file", "blob", blob)
        source = ast.parse(raw, filename=path)
        visitor = Imports(module + ".__init__" if path.endswith("/__init__.py") else module)
        visitor.visit(source)
        local = []
        for target, deferred, line in visitor.refs:
            if target in paths:
                local.append({"module": target, "deferred": deferred, "line": line})
                if not deferred:
                    pending.append(target)
            elif not target.startswith(PREFIX) and target:
                root = target.split(".")[0]
                if root not in sys.stdlib_module_names and root != "__future__":
                    (deferred_external if deferred else external).add(root)
        scanned[module] = {"path": path, "blob": blob,
                           "sha256": hashlib.sha256(raw).hexdigest(),
                           "local_imports": local,
                           "dynamic_import_lines": visitor.dynamic}
    return {"schema": "vixana.r21.accepted-static-import-closure/1",
            "commit": COMMIT, "tree": TREE, "entrypoint": entrypoint,
            "module_count": len(scanned), "modules": scanned,
            "eager_external_import_roots": sorted(external),
            "deferred_external_import_roots": sorted(deferred_external),
            "dynamic_import_sites": sum(len(v["dynamic_import_lines"]) for v in scanned.values()),
            "vixana_modules_imported": 0,
            "qualification": "STATIC_GRAPH_ONLY_DYNAMIC_AND_OPTIONAL_IMPORTS_UNRESOLVED"}


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--repo", type=Path, required=True)
    p.add_argument("--entrypoint", default="backend.automl.v6.stage2_execution_contract")
    args = p.parse_args()
    print(json.dumps(analyze(args.repo, args.entrypoint), sort_keys=True, indent=2))
