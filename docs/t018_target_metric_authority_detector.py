#!/usr/bin/env python3
"""T-018 — syntax-aware enumeration of every `target_metric` site.

The V-0 preflight forbids trusting the previously reported count of four. This
detector derives the class by AST, not by grep, and classifies each site by the
only question that matters for T-018:

    does this occurrence decide something, or does it merely carry a number?

A site is AUTHORITY-BEARING when the name appears as an operand of a `Compare`
node, or as the second argument of a threshold-shaped call. Those are the sites
where `target_metric` is acting as an acceptance criterion. Everything else is
plumbing: parameters, defaults, attribute stores, kwargs, string keys.

DEFAULT sites -- a parameter with a numeric default, or an attribute assigned a
numeric constant -- are reported separately, because a hardcoded entry-point
value is what makes the criterion non-preregistered even where the comparison
itself is legitimate.

Run:  backend/.venv312/bin/python docs/t018_target_metric_authority_detector.py
Exit: 0 always. This is a detector, not a gate. Its product is an enumeration.
"""

from __future__ import annotations

import ast
import sys
from dataclasses import dataclass, field
from pathlib import Path

NAME = "target_metric"

# Callables whose contract is "is this score good enough" -- a `target_metric`
# flowing into one of these is deciding, even though no Compare node is present.
THRESHOLD_CALLS = {
    "is_target_met_with_confidence",
}

REPO = Path(__file__).resolve().parent.parent


@dataclass
class Site:
    path: str
    line: int
    col: int
    kind: str
    detail: str
    source: str


@dataclass
class Scan:
    sites: list[Site] = field(default_factory=list)
    unparsable: list[tuple[str, str]] = field(default_factory=list)


def _seg(text: str, node: ast.AST) -> str:
    try:
        return ast.get_source_segment(text, node) or ""
    except Exception:  # pragma: no cover - defensive
        return ""


def _is_target(node: ast.AST) -> bool:
    """True when this expression names `target_metric`, bare or as an attribute."""
    if isinstance(node, ast.Name):
        return node.id == NAME
    if isinstance(node, ast.Attribute):
        return node.attr == NAME
    return False


def _const_number(node: ast.AST | None) -> str | None:
    if isinstance(node, ast.Constant) and isinstance(node.value, (int, float)):
        return repr(node.value)
    return None


class Visitor(ast.NodeVisitor):
    def __init__(self, rel: str, text: str, scan: Scan) -> None:
        self.rel = rel
        self.text = text
        self.scan = scan
        # Nodes already claimed by a higher-precedence classification, so a
        # single occurrence is never counted twice.
        self.claimed: set[int] = set()

    def add(self, node: ast.AST, kind: str, detail: str, ctx: ast.AST | None = None) -> None:
        self.claimed.add(id(node))
        self.scan.sites.append(
            Site(
                path=self.rel,
                line=getattr(node, "lineno", 0),
                col=getattr(node, "col_offset", 0),
                kind=kind,
                detail=detail,
                source=_seg(self.text, ctx if ctx is not None else node).strip()[:160],
            )
        )

    # --- authority-bearing -------------------------------------------------

    def visit_Compare(self, node: ast.Compare) -> None:
        ops = "".join(type(o).__name__ for o in node.ops)
        operands = [node.left, *node.comparators]
        # A comparison of `target_metric` against a numeric LITERAL is a guard on
        # the carrier itself -- unit normalisation (`> 1.0`) or a disabled
        # sentinel (`> 0`). It decides nothing about a model. Counting those as
        # acceptance predicates inflates the class; they are reported apart.
        others_all_literal = all(
            _const_number(o) is not None for o in operands if not _is_target(o)
        )
        for operand in operands:
            if not _is_target(operand):
                continue
            kind = "GUARD_COMPARE" if others_all_literal else "AUTHORITY_COMPARE"
            self.add(operand, kind, ops, node)
        self.generic_visit(node)

    def visit_Call(self, node: ast.Call) -> None:
        fname = node.func.attr if isinstance(node.func, ast.Attribute) else getattr(node.func, "id", "")
        if fname in THRESHOLD_CALLS:
            for arg in node.args:
                if _is_target(arg):
                    self.add(arg, "AUTHORITY_CALL", fname, node)
        for kw in node.keywords:
            if kw.arg == NAME and id(kw.value) not in self.claimed:
                self.add(kw.value, "KWARG", fname or "<call>", node)
        self.generic_visit(node)

    # --- defaults and plumbing --------------------------------------------

    def _params(self, node: ast.FunctionDef | ast.AsyncFunctionDef) -> None:
        a = node.args
        positional = [*a.posonlyargs, *a.args]
        pads = [None] * (len(positional) - len(a.defaults)) + list(a.defaults)
        for arg, default in zip(positional, pads):
            if arg.arg != NAME:
                continue
            lit = _const_number(default)
            self.add(
                arg,
                "PARAM_DEFAULT" if lit is not None else "PARAM",
                f"{node.name}(): default={lit}" if lit is not None else f"{node.name}(): no default",
            )
        for arg, default in zip(a.kwonlyargs, a.kw_defaults):
            if arg.arg != NAME:
                continue
            lit = _const_number(default)
            self.add(
                arg,
                "PARAM_DEFAULT" if lit is not None else "PARAM",
                f"{node.name}(): default={lit}" if lit is not None else f"{node.name}(): no default",
            )

    def visit_FunctionDef(self, node: ast.FunctionDef) -> None:
        self._params(node)
        self.generic_visit(node)

    def visit_AsyncFunctionDef(self, node: ast.AsyncFunctionDef) -> None:
        self._params(node)
        self.generic_visit(node)

    def visit_Assign(self, node: ast.Assign) -> None:
        for tgt in node.targets:
            if _is_target(tgt):
                lit = _const_number(node.value)
                self.add(
                    tgt,
                    "ASSIGN_CONST" if lit is not None else "ASSIGN",
                    f"= {lit}" if lit is not None else "= <expr>",
                    node,
                )
        self.generic_visit(node)

    def visit_Constant(self, node: ast.Constant) -> None:
        if isinstance(node.value, str) and node.value == NAME:
            self.add(node, "STR_KEY", "string literal")

    def generic_visit(self, node: ast.AST) -> None:
        # Any remaining bare reference is a read -- classified last so the
        # specific kinds above win.
        for child in ast.iter_child_nodes(node):
            if _is_target(child) and id(child) not in self.claimed:
                if isinstance(child, ast.Attribute) or isinstance(child, ast.Name):
                    if isinstance(getattr(child, "ctx", None), ast.Load):
                        self.add(child, "READ", "value read")
        super().generic_visit(node)


def scan_tree(root: Path, rel_prefix: str) -> Scan:
    scan = Scan()
    for path in sorted(root.rglob("*.py")):
        if any(part in {".venv312", ".venv", "__pycache__", "node_modules"} for part in path.parts):
            continue
        rel = str(path.relative_to(REPO))
        text = path.read_text(encoding="utf-8", errors="replace")
        if NAME not in text:
            continue
        try:
            tree = ast.parse(text, filename=rel)
        except SyntaxError as exc:
            scan.unparsable.append((rel, str(exc)))
            continue
        Visitor(rel, text, scan).visit(tree)
    return scan


def main() -> int:
    scan = scan_tree(REPO / "backend", "backend")

    by_kind: dict[str, list[Site]] = {}
    for site in scan.sites:
        by_kind.setdefault(site.kind, []).append(site)

    print(f"T-018 target_metric enumeration -- root: backend/  name: {NAME}")
    print(f"total sites: {len(scan.sites)}  files: {len({s.path for s in scan.sites})}")
    if scan.unparsable:
        print(f"UNPARSABLE: {len(scan.unparsable)}")
        for rel, err in scan.unparsable:
            print(f"  {rel}: {err}")
    print()

    for kind in sorted(by_kind):
        sites = by_kind[kind]
        print(f"== {kind}  ({len(sites)}) ==")
        for s in sorted(sites, key=lambda x: (x.path, x.line)):
            print(f"  {s.path}:{s.line}  [{s.detail}]")
            if s.source:
                print(f"      {s.source}")
        print()

    authority = [s for s in scan.sites if s.kind.startswith("AUTHORITY")]
    defaults = [s for s in scan.sites if s.kind in {"PARAM_DEFAULT", "ASSIGN_CONST"}]
    print(f"AUTHORITY-BEARING: {len(authority)}")
    print(f"HARDCODED DEFAULTS: {len(defaults)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
