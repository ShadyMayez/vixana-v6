#!/usr/bin/env python3
"""Independent attack on TEST WRITES INTO THE OBSIDIAN VAULT.

WRITTEN BEFORE THE FIX and committed before any Codex dispatch. At the commit
that introduces this file T-A is EXPECTED TO FAIL.

WHAT THIS ATTACKS. `ObsidianMemoryBridge.__init__` defaults `vault_root` to the
RELATIVE `Path("obsidian_vault")/"Vixana"`, so it resolves against the process
CWD -- the repo root during a gate run. A test that constructs a vault writer
without an explicit root therefore writes into the TRACKED vault. Observed and
manually reverted after four consecutive gate runs (04fc871, 86cb16f, f9b3487,
1dd75b0), each time rewriting `Runs/run_connectivity-summary.md`'s timestamp.

WHY IT MATTERS BEYOND THE NOISE. It contaminates Claude's own memory substrate,
which CLAUDE.md places under Claude's sole authority. And it dirties the tree
DURING measurement, which is precisely the condition rule 0i says invalidates a
static scan -- the tree is not quiet while the gate runs. The diff carries zero
information (only a timestamp moves), which trains the reader to `git checkout --`
without looking, and that is how a real change eventually gets discarded.

THIS CHECK IS AST-STRUCTURAL, NOT SUBSTRING (rule 0-NAME). A grep for
"obsidian_root" would pass on a comment, an import, or the error message this
check prints. It inspects call nodes and their arguments.

SIGNATURES ARE READ, NOT ASSUMED. ObsidianMemory(vault_dir) and
ObsidianMemoryBridge(vault_root) can be rooted POSITIONALLY; HybridV3Memory's
`obsidian_root` is KEYWORD-ONLY, so position cannot root it. My first hand
enumeration got this wrong and falsely accused two correctly-rooted call sites --
0al aimed at my own instrument. T-C exists so that mistake fails loudly instead
of silently mis-classifying.

Run:
  /home/shady/Vixana/backend/.venv312/bin/python docs/t033_independent_vault_write_attack.py
"""
from __future__ import annotations

import ast
import inspect
import pathlib
import subprocess
import sys
import tempfile

REPO = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO))

ok: list[str] = []
bad: list[str] = []
ni: list[str] = []


def P(l): ok.append(l)
def F(l, d): bad.append(f"{l}: {d}")
def NI(l, d): ni.append(f"{l}: {d}")


# (class name) -> (positional index that roots it or None, keyword names that root it)
SPEC: dict[str, tuple[int | None, set[str]]] = {
    "ObsidianMemory":       (0, {"vault_dir"}),
    "ObsidianMemoryBridge": (0, {"vault_root"}),
    "HybridV3Memory":       (None, {"obsidian_root"}),   # keyword-only
}


def unrooted_in(tree: ast.AST) -> list[tuple[int, str]]:
    """Constructions of a vault writer that supply no explicit root."""
    out: list[tuple[int, str]] = []
    for n in ast.walk(tree):
        if not isinstance(n, ast.Call):
            continue
        fn = n.func
        name = fn.id if isinstance(fn, ast.Name) else (fn.attr if isinstance(fn, ast.Attribute) else None)
        if name not in SPEC:
            continue
        pos, kws = SPEC[name]
        rooted = any(k.arg in kws for k in n.keywords)
        if pos is not None and len(n.args) > pos:
            rooted = True
        if not rooted:
            out.append((n.lineno, name))
    return out


# ── T-C — the detector's assumptions must still match the real signatures ────
# Run FIRST: if the rooting rule is stale, every count below is meaningless and
# must not be reported as a clean result.
try:
    from backend.memory.obsidian_memory_bridge import ObsidianMemoryBridge  # type: ignore
    from backend.memory.hybrid_v3_memory import HybridV3Memory  # type: ignore
    from backend.obsidian_memory import ObsidianMemory  # type: ignore

    _drift: list[str] = []
    for _cls, _expect_kw, _expect_positional in (
        (ObsidianMemory, "vault_dir", True),
        (ObsidianMemoryBridge, "vault_root", True),
        (HybridV3Memory, "obsidian_root", False),
    ):
        _params = inspect.signature(_cls.__init__).parameters
        _p = _params.get(_expect_kw)
        if _p is None:
            _drift.append(f"{_cls.__name__} has no {_expect_kw!r} parameter")
            continue
        _is_positional = _p.kind is inspect.Parameter.POSITIONAL_OR_KEYWORD
        if _is_positional != _expect_positional:
            _drift.append(
                f"{_cls.__name__}.{_expect_kw} is {_p.kind.name}, detector assumes "
                f"{'positional-or-keyword' if _expect_positional else 'keyword-only'}")
    if _drift:
        NI("T-C DETECTOR ASSUMPTIONS ARE STALE",
           f"{_drift}. The per-class rooting rule no longer matches the constructors, so every "
           f"count below is unreliable. This is the exact mistake a hand enumeration already made "
           f"once: a per-class blind spot produced a FALSE ACCUSATION against two correctly-rooted "
           f"call sites. Reported as NOT_EXERCISED rather than allowed to mis-classify silently.")
    else:
        P("T-C the detector's rooting rule matches all three real constructor signatures")
except Exception as exc:  # noqa: BLE001
    NI("T-C NOT EXERCISED", f"signatures not importable: {type(exc).__name__}: {exc}")


# ── CONTROL + DISCRIMINATION, by injection into a synthetic tree (0ap) ───────
with tempfile.TemporaryDirectory() as _td:
    _root = pathlib.Path(_td)
    _good = _root / "rooted.py"
    _good.write_text(
        "from backend.memory.hybrid_v3_memory import HybridV3Memory\n"
        "from backend.obsidian_memory import ObsidianMemory\n"
        "def test_a(tmp_path):\n"
        "    HybridV3Memory('r', tmp_path, obsidian_root=tmp_path / 'vault')\n"
        "    ObsidianMemory(tmp_path / 'vault')\n"
    )
    _bad = _root / "unrooted.py"
    _bad.write_text(
        "from backend.memory.hybrid_v3_memory import HybridV3Memory\n"
        "def test_b(tmp_path):\n"
        "    HybridV3Memory('r', tmp_path)\n"
    )
    _n_good = len(unrooted_in(ast.parse(_good.read_text())))
    _n_bad = len(unrooted_in(ast.parse(_bad.read_text())))
    if _n_good != 0:
        NI("CONTROL NOT EXERCISED",
           f"a correctly-rooted file reported {_n_good} unrooted construction(s); the detector "
           f"over-reports, which is how two innocent call sites were falsely accused before")
    else:
        P("CONTROL rooted constructions (keyword AND positional) report 0 unrooted")
    if _n_bad != 1:
        NI("DISCRIMINATION NOT EXERCISED",
           f"an unrooted construction reported {_n_bad}, expected 1. The detector cannot see the "
           f"condition T-A asserts is absent, so T-A passing would prove nothing.")
    else:
        P("DISCRIMINATION detector sees an unrooted construction — proved by injection, with no "
          "repository byte modified")


# ── T-A — no test may construct a vault writer without an explicit root ──────
try:
    _offenders: list[str] = []
    _scanned = 0
    for _p in (REPO / "tests").rglob("*.py"):
        try:
            _t = ast.parse(_p.read_text(encoding="utf-8", errors="ignore"))
        except SyntaxError:
            continue
        _scanned += 1
        for _line, _name in unrooted_in(_t):
            _offenders.append(f"{_p.relative_to(REPO).as_posix()}:{_line} {_name}")
    if _scanned == 0:
        F("T-A NOTHING SCANNED", "no test modules parsed; the absence of offenders is vacuous (0d)")
    elif _offenders:
        F("T-A A TEST CONSTRUCTS A VAULT WRITER WITH NO ROOT",
          f"{sorted(_offenders)}. ObsidianMemoryBridge's default root is RELATIVE, so these write "
          f"into the tracked repository vault under the gate's CWD — contaminating the memory "
          f"substrate and dirtying the tree mid-measurement (0i).")
    else:
        P(f"T-A no unrooted vault construction in {_scanned} scanned test modules")
except Exception as exc:  # noqa: BLE001
    NI("T-A NOT EXERCISED", f"{type(exc).__name__}: {exc}")


# ── T-B — the harm itself: is the vault dirty right now? ─────────────────────
# Claude-Memory/ is excluded: Claude writes there legitimately and by design.
try:
    _out = subprocess.run(
        ["git", "status", "--porcelain", "--untracked-files=all", "obsidian_vault/"],
        cwd=str(REPO), capture_output=True, text=True, timeout=120,
    ).stdout
    _dirty = [l[3:] for l in _out.splitlines()
              if l[3:] and "obsidian_vault/Vixana/Claude-Memory/" not in l[3:]]
    if _dirty:
        F("T-B THE VAULT IS DIRTY OUTSIDE Claude-Memory",
          f"{sorted(_dirty)} were written by something other than Claude. If this follows a gate "
          f"run it is the recurrence itself; four previous ones were reverted by hand.")
    else:
        P("T-B nothing under obsidian_vault/ outside Claude-Memory/ is dirty")
except Exception as exc:  # noqa: BLE001
    NI("T-B NOT EXERCISED", f"{type(exc).__name__}: {exc}")


total = len(ok) + len(bad) + len(ni)
print(f"t033 vault-write attack: {total} checks · {len(ok)} passed · {len(bad)} FAILED · "
      f"{len(ni)} NOT_IMPLEMENTED")
for x in bad:
    print(f"  [FAILED] {x}")
for x in ni:
    print(f"  [NOT_IMPLEMENTED] {x}")
for x in ok:
    print(f"  [passed] {x}")
print()
print("T-B is only conclusive AFTER a gate run — a clean vault on a tree the suite has not touched "
      "proves nothing. Run the gate, then re-run this.")
sys.exit(0 if (not bad and not ni) else 1)
