#!/usr/bin/env python3
"""STANDING DETECTOR — what legitimately satisfies this, outside tests?

⛔ THE INVERSE OF THE DECLARATION-VS-REALITY DETECTOR, AND IT CATCHES WHAT THAT ONE
CANNOT. The seven catalogued instances are A CLAIM WITH NO REALITY BEHIND IT — a
name, status, docstring or label asserting something the code does not do. This
detector finds the opposite shape:

    A MECHANISM WITH NO LEGITIMATE COUNTERPART.
    The guard is real. The thing that satisfies it exists only in tests.

Same family, opposite direction. Searching for "a claim with no backing" finds
neither A-0b nor B-1, which is why this exists as its own instrument.

Three findings were produced by asking this question by hand, none by the
diagnostic's stage structure:

  A-0b  a GUARD whose satisfier was never built
        (VIXANA_GOVERNANCE_* set only by conftest and attack instruments)
  B-1   a JUDGE whose criterion has no producer
        (confirmation_criterion supplied only by test_v5_pipeline.py)
  S-2   a FALLBACK with no signal
        (embedder degradation observable only in stdout)

The mechanical form: for every requirement, enumerate its satisfiers and classify
each as PRODUCTION, TEST FIXTURE, or ATTACK INSTRUMENT.
**Test-fixture-only is the finding.**

Run:
  /home/shady/Vixana/backend/.venv312/bin/python docs/standing_satisfier_detector.py
"""
from __future__ import annotations

import ast
import collections
import pathlib
import re
import sys

REPO = pathlib.Path(__file__).resolve().parent.parent


def classify(path: str) -> str:
    if path.startswith("tests/"):
        return "TEST_FIXTURE"
    if "attack" in pathlib.Path(path).name or path.startswith("docs/"):
        return "ATTACK_INSTRUMENT"
    return "PRODUCTION"


def _py_files():
    for base in ("backend", "tests", "docs"):
        for f in (REPO / base).rglob("*.py"):
            if ".venv" in str(f):
                continue
            yield f, str(f.relative_to(REPO))


# ── axis 1: environment variables ────────────────────────────────────────
def _string_constants(tree) -> dict[str, str]:
    """Module-level NAME = "LITERAL" bindings.

    ⛔ WITHOUT THIS THE DETECTOR MISSES ITS OWN FOUNDING CASE. `signer.py` reads
    `os.environ.get(KEY_PATH_ENV)`, not `os.environ.get("VIXANA_...")`. A
    literal-only rule is defeated by one level of indirection, which is exactly the
    proxy-vs-reality mistake this detector exists to catch — committed inside the
    detector.
    """
    out = {}
    for node in tree.body:
        if isinstance(node, ast.Assign) and isinstance(node.value, ast.Constant) \
                and isinstance(node.value.value, str):
            for t in node.targets:
                if isinstance(t, ast.Name):
                    out[t.id] = node.value.value
    return out


def environment_axis():
    required: dict[str, set[str]] = collections.defaultdict(set)
    satisfied: dict[str, set[str]] = collections.defaultdict(set)
    for f, rel in _py_files():
        try:
            src = f.read_text(encoding="utf-8", errors="ignore")
            tree = ast.parse(src)
        except SyntaxError:
            continue
        consts = _string_constants(tree)
        for node in ast.walk(tree):
            # os.environ.get(NAME) / os.environ[NAME]  -> a READ (requirement)
            if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute):
                if node.func.attr in ("get", "setdefault") and node.args:
                    arg = node.args[0]
                    name = None
                    if isinstance(arg, ast.Constant) and isinstance(arg.value, str):
                        name = arg.value
                    elif isinstance(arg, ast.Name):
                        name = consts.get(arg.id)      # resolved indirection
                    if name and name.isupper() and "environ" in ast.dump(node.func.value)[:200]:
                        (satisfied if node.func.attr == "setdefault" else required)[name].add(rel)
                # monkeypatch.setenv(NAME, ...) -> a SATISFIER
                if node.func.attr == "setenv" and node.args:
                    if isinstance(node.args[0], ast.Constant) and isinstance(node.args[0].value, str):
                        satisfied[node.args[0].value].add(rel)
                    elif isinstance(node.args[0], ast.Name):
                        satisfied[f"<via {node.args[0].id}>"].add(rel)
            # os.environ[NAME] = ...  -> a SATISFIER
            if isinstance(node, ast.Assign):
                for target in node.targets:
                    if (isinstance(target, ast.Subscript) and "environ" in ast.dump(target.value)[:200]
                            and isinstance(target.slice, ast.Constant)
                            and isinstance(target.slice.value, str)):
                        satisfied[target.slice.value].add(rel)
            if isinstance(node, ast.Subscript) and "environ" in ast.dump(node.value)[:200]:
                if isinstance(node.slice, ast.Constant) and isinstance(node.slice.value, str):
                    required[node.slice.value].add(rel)
    # dict-literal setters, e.g. conftest's {"NAME": path}
    for f, rel in _py_files():
        src = f.read_text(encoding="utf-8", errors="ignore")
        if "environ" not in src:
            continue
        for name in re.findall(r'"([A-Z][A-Z0-9_]{4,})"\s*:', src):
            satisfied[name].add(rel)
    return required, satisfied


# ── axis 2: config keys ──────────────────────────────────────────────────
def config_axis():
    """`self.config.get("key")` is a requirement; a dict literal key is a satisfier."""
    required: dict[str, set[str]] = collections.defaultdict(set)
    satisfied: dict[str, set[str]] = collections.defaultdict(set)
    for f, rel in _py_files():
        try:
            tree = ast.parse(f.read_text(encoding="utf-8", errors="ignore"))
        except SyntaxError:
            continue
        for node in ast.walk(tree):
            if (isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute)
                    and node.func.attr == "get" and node.args
                    and isinstance(node.args[0], ast.Constant)
                    and isinstance(node.args[0].value, str)):
                base = ast.dump(node.func.value)[:120]
                if "config" in base.lower():
                    required[node.args[0].value].add(rel)
            # ⛔ A PASS-THROUGH IS NOT A SATISFIER. `confirmation_criterion=
            # self.config.get("confirmation_criterion")` forwards the same key; counting
            # it as production supply is what hid B-1 from the first version.
            def _passthrough(value, name: str) -> bool:
                """⛔ A SATISFIER SUPPLIES A VALUE. FORWARDING THE SAME NAME DOES NOT.

                Two forms, and the second hid B-1 from the second version too:
                  cfg.get("x")   -> forwards the same key
                  x=x            -> forwards a parameter of the same name
                `build_manifest(..., confirmation_criterion=confirmation_criterion)`
                is the latter: it moves the value along without ever originating one.
                """
                if isinstance(value, ast.Name) and value.id == name:
                    return True
                if isinstance(value, ast.Attribute) and value.attr == name:
                    return True
                return (isinstance(value, ast.Call) and isinstance(value.func, ast.Attribute)
                        and value.func.attr == "get" and value.args
                        and isinstance(value.args[0], ast.Constant)
                        and value.args[0].value == name)
            if isinstance(node, ast.Dict):
                for key, val in zip(node.keys, node.values):
                    if isinstance(key, ast.Constant) and isinstance(key.value, str) \
                            and not _passthrough(val, key.value):
                        satisfied[key.value].add(rel)
            if isinstance(node, ast.keyword) and node.arg and not _passthrough(node.value, node.arg):
                satisfied[node.arg].add(rel)
    return required, satisfied


def report(title, required, satisfied, ignore_unsatisfied=False):
    findings = []
    for name, readers in sorted(required.items()):
        setters = satisfied.get(name, set())
        kinds = {classify(p) for p in setters}
        prod_readers = {p for p in readers if classify(p) == "PRODUCTION"}
        if not prod_readers:
            continue                       # only tests require it: not a finding
        if not setters:
            if not ignore_unsatisfied:
                findings.append((name, "NO_SATISFIER_ANYWHERE", readers, setters))
        elif "PRODUCTION" not in kinds:
            findings.append((name, "SATISFIED_ONLY_BY_" + "_AND_".join(sorted(kinds)),
                             readers, setters))
    print(f"\n{'='*78}\n{title}\n{'='*78}")
    if not findings:
        print("  no requirement is satisfied exclusively outside production")
    for name, verdict, readers, setters in findings:
        print(f"\n  ⛔ {name}")
        print(f"     verdict : {verdict}")
        print(f"     required by (production): "
              f"{sorted(p for p in readers if classify(p)=='PRODUCTION')[:3]}")
        print(f"     satisfied by            : {sorted(setters)[:4] or 'NOTHING'}")
    return findings


# ⛔ CONTROL. A detector that cannot find the findings it was built from is
# unfalsifiable coverage. The first version missed BOTH and would have shipped as
# "standing" on the strength of unrelated hits.
CONTROL_CASES = {
    "VIXANA_GOVERNANCE_SIGNING_KEY_PATH": "A-0b: a guard whose satisfier was never built",
    "confirmation_criterion": "B-1: a judge whose criterion has no producer",
}


if __name__ == "__main__":
    env_req, env_sat = environment_axis()
    cfg_req, cfg_sat = config_axis()
    a = report("AXIS 1 — environment variables", env_req, env_sat)
    b = report("AXIS 2 — config keys", cfg_req, cfg_sat, ignore_unsatisfied=True)
    found = {name for name, *_ in a + b}
    print(f"\n{'='*78}\nCONTROL — does it find what it was built from?\n{'='*78}")
    missed = []
    for case, why in CONTROL_CASES.items():
        hit = case in found
        print(f"  [{'found ' if hit else 'MISSED'}] {case}  — {why}")
        if not hit:
            missed.append(case)
    if missed:
        print(f"\n  ⛔ CONTROL FAILED: {missed}. The detector is NOT standing.")
    print(f"\n{'-'*78}")
    print(f"  {len(a)+len(b)} requirement(s) satisfied only outside production")
    print("  ⛔ A requirement whose only satisfiers are tests or attack instruments is")
    print("     a mechanism with no legitimate counterpart. That is the finding.")
    print("=" * 78)
    sys.exit(0)
