"""Repository-derived coverage for forbidden owner-home paths in production."""
from __future__ import annotations

import ast
from dataclasses import dataclass
import os
from pathlib import Path
from typing import Iterable


FORBIDDEN_PREFIX = "/home/shady"  # phase0-path-policy: allowed-security-guard
ALLOW_GUARD_MARKER = "phase0-path-policy: allowed-security-guard"
_SOURCE_SUFFIXES = {".py", ".js", ".jsx", ".ts", ".tsx", ".mjs", ".cjs", ".sh"}
_EXCLUDED_TREE_NAMES = {
    ".agents",
    ".claude",
    ".git",
    "__pycache__",
    ".pytest_cache",
    ".vixana_sessions",
    "docs",
    "external_research",
    "fixtures",
    "generated",
    "mlruns",
    "node_modules",
    "obsidian_vault",
    "outputs",
    "runs",
    "scratch",
    "temp_sim_run",
    "test",
    "tests",
    "vendor",
    "vendor-reference",
}
_FROZEN_EVIDENCE_MARKER = "⛔ FROZEN SNAPSHOT — DO NOT EDIT, DO NOT TIDY, DO NOT DELETE."


@dataclass(frozen=True)
class PathFinding:
    path: str
    line: int
    text: str


@dataclass(frozen=True)
class ActivePathScan:
    discovered_sources: tuple[str, ...]
    excluded_sources: dict[str, str]
    findings: tuple[PathFinding, ...]


def _is_excluded_tree(name: str) -> bool:
    return (
        name in _EXCLUDED_TREE_NAMES
        or name.startswith(".venv")
        or name.startswith("catboost_")
    )


def _is_test_source(path: Path) -> bool:
    name = path.name.lower()
    return (
        name.startswith("test_")
        or ".test." in name
        or ".spec." in name
        or name.endswith("_test.py")
    )


def _is_source_candidate(path: Path) -> bool:
    return path.suffix.lower() in _SOURCE_SUFFIXES or path.name.startswith("Dockerfile")


def discover_production_sources(repo_root: str | Path) -> tuple[Path, ...]:
    """Derive active source candidates from architecture roots and source types.

    The repository is the authority: all supported source types and container build
    files are walked without a registration list. Tests (including colocated test
    modules), docs, fixtures, scratch, generated/vendor content, virtual environments,
    caches, and runtime output trees are explicit non-production classes.
    """

    root = Path(repo_root).resolve()
    sources: list[Path] = []
    for current, directories, files in os.walk(root, followlinks=False):
        directories[:] = sorted(name for name in directories if not _is_excluded_tree(name))
        base = Path(current)
        for name in sorted(files):
            path = base / name
            if _is_source_candidate(path) and not _is_test_source(path):
                sources.append(path)
    return tuple(sorted(set(path.resolve() for path in sources)))


def _module_name(repo_root: Path, path: Path) -> str | None:
    try:
        relative = path.relative_to(repo_root)
    except ValueError:
        return None
    if relative.suffix != ".py":
        return None
    parts = list(relative.with_suffix("").parts)
    if parts[-1] == "__init__":
        parts.pop()
    return ".".join(parts)


def _parsed_module(path: Path) -> ast.Module | None:
    if path.suffix != ".py":
        return None
    try:
        return ast.parse(path.read_text(encoding="utf-8"))
    except (OSError, SyntaxError, UnicodeDecodeError):
        return None


def _imported_modules(tree: ast.Module | None) -> set[str]:
    imported: set[str] = set()
    if tree is None:
        return imported
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            imported.update(alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module:
            imported.add(node.module)
            imported.update(f"{node.module}.{alias.name}" for alias in node.names)
    return imported


def _frozen_evidence_exclusions(repo_root: Path, sources: Iterable[Path]) -> dict[Path, str]:
    parsed = {path: _parsed_module(path) for path in sources if path.suffix == ".py"}
    imports = {
        imported
        for tree in parsed.values()
        for imported in _imported_modules(tree)
    }
    excluded: dict[Path, str] = {}
    for path, tree in parsed.items():
        docstring = ast.get_docstring(tree, clean=False) if tree is not None else None
        if not isinstance(docstring, str) or not docstring.startswith(_FROZEN_EVIDENCE_MARKER):
            continue
        module = _module_name(repo_root, path)
        if module and module not in imports:
            excluded[path] = (
                "immutable executable evidence snapshot with the frozen marker and no production importer"
            )
    return excluded


def scan_active_production_paths(repo_root: str | Path) -> ActivePathScan:
    root = Path(repo_root).resolve()
    sources = discover_production_sources(root)
    exclusions = _frozen_evidence_exclusions(root, sources)
    findings: list[PathFinding] = []
    for path in sources:
        if path in exclusions:
            continue
        try:
            lines = path.read_text(encoding="utf-8").splitlines()
        except (OSError, UnicodeDecodeError) as exc:
            findings.append(
                PathFinding(str(path.relative_to(root)), 0, f"UNREADABLE_ACTIVE_SOURCE:{type(exc).__name__}")
            )
            continue
        for line_number, line in enumerate(lines, 1):
            if FORBIDDEN_PREFIX in line and ALLOW_GUARD_MARKER not in line:
                findings.append(
                    PathFinding(
                        path=str(path.relative_to(root)),
                        line=line_number,
                        text=line.strip()[:240],
                    )
                )
    return ActivePathScan(
        discovered_sources=tuple(str(path.relative_to(root)) for path in sources),
        excluded_sources={str(path.relative_to(root)): reason for path, reason in exclusions.items()},
        findings=tuple(findings),
    )
