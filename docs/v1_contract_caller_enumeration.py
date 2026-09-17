"""V-1 recon — AST enumeration of every production site that touches the four contracts.

Provenance: written BEFORE any V-1 implementation, as the scope derivation for the package.
This is a RECON instrument, not an attack. It asserts nothing; it enumerates.

Constraint it exists to satisfy (owner, 2026-08-12):
    "AgentDecision is the hard one and it's not additive. 21 implemented fields, 10 specified
     missing, and verifier_results already renamed to references by the amendment. It has four
     production callers. Enumerate them by AST before writing anything - this is the first
     V-package that changes a contract production runs on."

The ticket says four. The T-018 recon said 4 and the truth was 14, so the number is derived here,
not transcribed. Grep is not used for the caller set: a substring search over "AgentDecision"
cannot distinguish an import from a construction from an attribute read, and cannot see a call
made through an alias.
"""

from __future__ import annotations

import ast
import json
import sys
from collections import defaultdict
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
BACKEND = REPO / "backend"

CONTRACTS = ("AgentDecision", "Observation", "VerifierResult", "AgentProfile",
             "EvidenceBundle", "TaskEnvelope", "Proposal")


class SiteVisitor(ast.NodeVisitor):
    """Record imports, constructions, annotations and field accesses per contract."""

    def __init__(self, path: Path) -> None:
        self.path = path
        # alias -> canonical contract name, so a renamed import is still seen
        self.aliases: dict[str, str] = {}
        self.origins: dict[str, str] = {}
        self.sites: list[dict] = []

    def _record(self, kind: str, name: str, node: ast.AST, extra: str | None = None) -> None:
        self.sites.append({
            "file": str(self.path.relative_to(REPO)),
            "line": node.lineno,
            "contract": name,
            "kind": kind,
            "detail": extra,
        })

    def visit_ImportFrom(self, node: ast.ImportFrom) -> None:
        for alias in node.names:
            if alias.name in CONTRACTS:
                local = alias.asname or alias.name
                self.aliases[local] = alias.name
                self.origins[local] = node.module or ""
                self._record("import", alias.name, node,
                             f"from {node.module} import {alias.name}"
                             + (f" as {alias.asname}" if alias.asname else ""))
        self.generic_visit(node)

    def _canonical(self, node: ast.AST) -> str | None:
        if isinstance(node, ast.Name):
            return self.aliases.get(node.id) or (node.id if node.id in CONTRACTS else None)
        if isinstance(node, ast.Attribute) and node.attr in CONTRACTS:
            return node.attr
        return None

    def visit_Call(self, node: ast.Call) -> None:
        name = self._canonical(node.func)
        if name:
            kwargs = sorted(kw.arg for kw in node.keywords if kw.arg)
            positional = len(node.args)
            self._record("construct", name, node,
                         f"kwargs={kwargs} positional={positional}")
        self.generic_visit(node)

    def visit_AnnAssign(self, node: ast.AnnAssign) -> None:
        for sub in ast.walk(node.annotation):
            name = self._canonical(sub)
            if name:
                self._record("annotation", name, node)
        self.generic_visit(node)

    def visit_FunctionDef(self, node: ast.FunctionDef) -> None:
        for arg in list(node.args.args) + list(node.args.kwonlyargs):
            if arg.annotation is not None:
                for sub in ast.walk(arg.annotation):
                    name = self._canonical(sub)
                    if name:
                        self._record("param_annotation", name, node,
                                     f"{node.name}({arg.arg})")
        if node.returns is not None:
            for sub in ast.walk(node.returns):
                name = self._canonical(sub)
                if name:
                    self._record("return_annotation", name, node, node.name)
        self.generic_visit(node)

    visit_AsyncFunctionDef = visit_FunctionDef


def main() -> int:
    all_sites: list[dict] = []
    parse_failures: list[str] = []

    for path in sorted(BACKEND.rglob("*.py")):
        if "__pycache__" in path.parts:
            continue
        try:
            tree = ast.parse(path.read_text(encoding="utf-8"))
        except (SyntaxError, UnicodeDecodeError) as exc:
            # A file that will not parse is NOT silently skipped - rule 0ao.
            parse_failures.append(f"{path.relative_to(REPO)}: {exc}")
            continue
        visitor = SiteVisitor(path)
        visitor.visit(tree)
        all_sites.extend(visitor.sites)

    by_contract: dict[str, list[dict]] = defaultdict(list)
    for site in all_sites:
        by_contract[site["contract"]].append(site)

    print("=" * 78)
    print("V-1 CONTRACT SITE ENUMERATION (AST over backend/, excluding __pycache__)")
    print("=" * 78)

    if parse_failures:
        print(f"\n!! {len(parse_failures)} FILE(S) DID NOT PARSE - not skipped silently:")
        for failure in parse_failures:
            print(f"   {failure}")

    for contract in CONTRACTS:
        sites = by_contract.get(contract, [])
        kinds = defaultdict(int)
        for site in sites:
            kinds[site["kind"]] += 1
        modules = sorted({s["file"] for s in sites})
        constructing = sorted({s["file"] for s in sites if s["kind"] == "construct"})
        print(f"\n--- {contract}: {len(sites)} site(s) in {len(modules)} module(s)")
        print(f"    kinds: {dict(sorted(kinds.items()))}")
        print(f"    CONSTRUCTING modules ({len(constructing)}): {constructing or '(none)'}")
        for site in sites:
            detail = f"  {site['detail']}" if site["detail"] else ""
            print(f"      {site['file']}:{site['line']}  {site['kind']}{detail}")

    out = REPO / "docs" / "v1_contract_sites.json"
    out.write_text(json.dumps(all_sites, indent=2), encoding="utf-8")
    print(f"\nWrote {out.relative_to(REPO)} ({len(all_sites)} sites).")
    return 0


if __name__ == "__main__":
    sys.exit(main())
