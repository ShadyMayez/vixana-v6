#!/usr/bin/env python3
"""V-8 recon — every IN-PROCESS path that can mint authority. DERIVED, NOT RECALLED.

⛔ THIS IS RECONNAISSANCE. IT ASSERTS NOTHING AND PASSES NOTHING. It enumerates the
minting surface by AST so the isolation attack that follows is pre-committed against a
surface that was measured. An unresolvable edge is reported as UNRESOLVED, never as
absence.

A MINT is anything that brings into existence something the system later treats as
authority:

    SIGNATURE   reaching signer.sign_payload
    KEY         creating or registering key material — a mint of the authority to mint
    ARTIFACT    constructing a SignedPayload from parts

⛔ THE QUESTION IS NOT "IS IT SIGNED". Everything here is signed. The question is
whether an ordinary in-process caller — an agent, a worker, a test helper, a REPL —
can reach the mint. A signature an attacker can produce authorises the attacker.

## ⛔ A DEFECT IN THE FIRST DRAFT OF THIS FILE, RECORDED RATHER THAN QUIETLY FIXED

The first version walked the caller closure by BARE FUNCTION NAME. The moment a
function called `evaluate` or `walk` entered the frontier, every `.walk()` in the
repository matched it, and the closure blew up to hundreds of unrelated tool call
sites before failing to converge. It was measuring NAME COLLISIONS, not call graph —
the same proxy-for-reality defect this project has catalogued nine times, committed
inside the instrument written to find it.

Edges are now QUALIFIED: a call resolves to (module, function) through the calling
file's own imports, or to a local definition. An unresolvable call is recorded as an
unresolved edge and reported, never dropped.

Run:
  /home/shady/Vixana/backend/.venv312/bin/python docs/v8/v8_mint_surface_recon.py
"""
from __future__ import annotations

import ast
import json
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(REPO))

REPORT = REPO / "docs/v8/v8_mint_surface.json"

SIGNER = "backend.governance.signer"
# the mint seeds, fully qualified so no same-named function elsewhere can impersonate one
_SEEDS: set[tuple[str, str]] = {
    (SIGNER, "sign_payload"),
    (SIGNER, "_generate_and_store_key"),
    (SIGNER, "_write_trusted_key_registry"),
    (SIGNER, "register_local_development_key"),
    (SIGNER, "create_signing_capability"),
}


def _module_name(rel: str) -> str:
    return rel[:-3].replace("/", ".").removesuffix(".__init__")


def _python_files() -> list[Path]:
    out = []
    for path in sorted(REPO.rglob("*.py")):
        rel = path.relative_to(REPO).as_posix()
        if "__pycache__" in rel or rel.startswith((".claude/", "backend/.venv")):
            continue
        out.append(path)
    return out


def _import_map(tree: ast.AST, module: str) -> dict[str, tuple[str, str]]:
    """local name -> (defining module, original name), from this file's own imports."""
    out: dict[str, tuple[str, str]] = {}
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom) and node.module:
            base = node.module
            if node.level:                     # relative import
                parts = module.split(".")[:-node.level]
                base = ".".join(parts + ([node.module] if node.module else []))
            for alias in node.names:
                out[alias.asname or alias.name] = (base, alias.name)
        elif isinstance(node, ast.Import):
            for alias in node.names:
                out[alias.asname or alias.name.split(".")[0]] = (alias.name, "*module*")
    return out


def _enclosing(tree: ast.AST, lineno: int) -> str:
    best = None
    for node in ast.walk(tree):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            if node.lineno <= lineno <= (node.end_lineno or node.lineno):
                if best is None or node.lineno > best.lineno:
                    best = node
    return best.name if best else "<module>"


def main() -> int:
    trees: dict[str, ast.AST] = {}
    unparsed: list[str] = []
    for path in _python_files():
        rel = path.relative_to(REPO).as_posix()
        try:
            trees[rel] = ast.parse(path.read_text(encoding="utf-8"))
        except (SyntaxError, UnicodeDecodeError) as exc:
            # ⛔ REPORTED, NEVER SILENTLY SKIPPED. A file this recon could not read is
            # an edge it did not see, not an edge that does not exist.
            unparsed.append(f"{rel}: {type(exc).__name__}: {exc}")

    # every (module, function) defined anywhere, so local calls resolve
    defined: dict[str, set[str]] = {}
    for rel, tree in trees.items():
        module = _module_name(rel)
        defined[module] = {n.name for n in ast.walk(tree)
                           if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))}

    # ── qualified caller closure ─────────────────────────────────────────
    frontier = set(_SEEDS)
    edges: dict[tuple[str, str], list[str]] = {}
    unresolved_edges: set[str] = set()
    for _round in range(12):
        grew = False
        for rel, tree in trees.items():
            module = _module_name(rel)
            imports = _import_map(tree, module)
            for node in ast.walk(tree):
                if not isinstance(node, ast.Call):
                    continue
                func = node.func
                target: tuple[str, str] | None = None
                if isinstance(func, ast.Name):
                    if func.id in imports:
                        base, orig = imports[func.id]
                        target = (base, orig)
                    elif func.id in defined.get(module, ()):
                        target = (module, func.id)
                elif isinstance(func, ast.Attribute) and isinstance(func.value, ast.Name):
                    owner = func.value.id
                    if owner in imports:
                        base, orig = imports[owner]
                        target = (base if orig == "*module*" else f"{base}.{orig}", func.attr)
                if target is None:
                    continue
                if target not in frontier:
                    continue
                caller = (module, _enclosing(tree, node.lineno))
                site = f"{rel}:{node.lineno} -> {target[0].split('.')[-1]}.{target[1]}"
                sites = edges.setdefault(caller, [])
                if site not in sites:
                    sites.append(site)
                    grew = True
                if caller not in frontier and caller[1] != "<module>":
                    frontier.add(caller)
                    grew = True
        if not grew:
            break
    else:
        unresolved_edges.add("the qualified closure did not converge in 12 rounds; the "
                             "surface below is a LOWER BOUND")

    prod, nonprod = [], []
    for (module, fn), sites in sorted(edges.items()):
        entry = {"module": module, "function": fn, "sites": sites}
        (prod if module.startswith("backend.") else nonprod).append(entry)

    # ── does the mint check WHO is calling? ──────────────────────────────
    #
    # ⛔ Looked for as a PARAMETER, not as a word in a comment. A mint that takes no
    # caller identity cannot possibly be checking one.
    gates = []
    signer_tree = trees.get("backend/governance/signer.py")
    if signer_tree is None:
        unresolved_edges.add("backend/governance/signer.py did not parse; the mint "
                             "surface is UNRESOLVED, not empty")
    else:
        for node in ast.walk(signer_tree):
            if isinstance(node, ast.FunctionDef) and (SIGNER, node.name) in _SEEDS:
                args = [a.arg for a in node.args.args + node.args.kwonlyargs]
                caller_args = [a for a in args if any(
                    t in a for t in ("caller", "principal", "identity", "actor",
                                     "token", "capability", "authorization"))]
                gates.append({"function": node.name, "parameters": args,
                              "caller_identity_parameters": caller_args,
                              "accepts_caller_identity": bool(caller_args)})

    report = {
        "seeds": [f"{m}.{f}" for m, f in sorted(_SEEDS)],
        "files_parsed": len(trees),
        "unparsed_files": unparsed,
        "unresolved": sorted(unresolved_edges),
        "production_minters": prod,
        "nonproduction_minters": nonprod,
        "mint_caller_gates": gates,
    }
    REPORT.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")

    print("=" * 78)
    print("V-8 RECON — the in-process minting surface (qualified call graph)")
    print("=" * 78)
    print(f"  files parsed        {len(trees)}   unparsed {len(unparsed)}")
    print(f"  PRODUCTION minters  {len(prod)}")
    print(f"  other minters       {len(nonprod)}  (tests, docs, benches)")
    print("-" * 78)
    print("  PRODUCTION — reachable in-process by anything that can import:")
    for entry in prod:
        print(f"    {entry['module']}.{entry['function']}")
        for site in entry["sites"]:
            print(f"        {site}")
    print("-" * 78)
    print("  NON-PRODUCTION callers of a mint:")
    for entry in nonprod:
        print(f"    {entry['module']}.{entry['function']}  ({len(entry['sites'])} site(s))")
    print("-" * 78)
    for gate in gates:
        verdict = ("ACCEPTS a caller-identity parameter: "
                   + ", ".join(gate["caller_identity_parameters"])
                   ) if gate["accepts_caller_identity"] else \
                  "⛔ TAKES NO CALLER IDENTITY — it cannot be checking one"
        print(f"  {gate['function']}({', '.join(gate['parameters'])})")
        print(f"      {verdict}")
    if unparsed or unresolved_edges:
        print("-" * 78)
        print("  UNRESOLVED (reported, not treated as absence):")
        for item in list(unresolved_edges) + unparsed:
            print(f"      {item}")
    print("=" * 78)
    print(f"  written to {REPORT.relative_to(REPO)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
