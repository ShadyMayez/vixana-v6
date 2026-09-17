#!/usr/bin/env python3
"""Independent attack on the gate's COVERAGE BOUNDARY.

WRITTEN BEFORE THE FIX and committed before any Codex dispatch, so the
implementation cannot be shaped by knowing what is checked. At the commit that
introduces this file T-A is EXPECTED TO FAIL.

WHAT THIS ATTACKS. `pytest.ini` sets `testpaths = tests`, so the documented
invocation is `pytest tests/`. That invocation ABORTS AT COLLECTION (exit 2)
because `tests/desktop/test_openhands_core.py` imports `openhands_engine`, which
has never existed in this repo -- the test was committed in 6230d3d referencing
a module that was never committed. Collection abort is a WHOLE-RUN failure, not
a per-file skip: pytest executes nothing. So every recorded gate result in this
project comes from `pytest tests/backend`, and the number 839 has never included
`tests/desktop`.

That is rule 0 at the level of the gate itself: "the gate is clean" has been
satisfiable while an entire test directory never executed, and the gate's true
scope lived in MEMORY rather than in pytest.ini.

THE FIX MUST MAKE THE OMISSION COUNTABLE, NOT SILENT. `--ignore=tests/desktop`
or a `collect_ignore` in conftest would turn a visible error into an invisible
exclusion and make it permanent. T-C fails either.

DISCRIMINATION IS PROVED BY INJECTION, NOT BY MUTATION (rule 0ap). The detector
is exercised against a SYNTHETIC tree built in a temp directory -- one healthy
module (CONTROL) and one module importing a nonexistent package (DISCRIMINATION).
No repository byte is modified to prove this check works.

Run:
  /home/shady/Vixana/backend/.venv312/bin/python docs/t031_independent_gate_coverage_attack.py
"""
from __future__ import annotations

import pathlib
import re
import subprocess
import sys
import tempfile

REPO = pathlib.Path(__file__).resolve().parent.parent
PY = REPO / "backend/.venv312/bin/python"

ok: list[str] = []
bad: list[str] = []
ni: list[str] = []


def P(l): ok.append(l)
def F(l, d): bad.append(f"{l}: {d}")
def NI(l, d): ni.append(f"{l}: {d}")


def collect(target: str, *extra: str, cwd: pathlib.Path = REPO) -> tuple[int, str]:
    """Run pytest --collect-only against a target. Returns (exit_code, output)."""
    proc = subprocess.run(
        [str(PY), "-m", "pytest", target, "-q", "--collect-only", *extra],
        cwd=str(cwd), capture_output=True, text=True, timeout=600,
    )
    return proc.returncode, proc.stdout + proc.stderr


def error_modules(output: str) -> list[str]:
    """The modules pytest reported as uncollectible."""
    return sorted(set(re.findall(r"^ERROR (\S+)", output, re.M)))


def collected_count(output: str) -> int | None:
    """The number pytest collected. None if it never said."""
    # pytest says "1 test collected" but "854 tests collected" -- a regex fixed on
    # the plural silently returns None for the single-test case, which is exactly
    # the synthetic CONTROL tree. Match both.
    m = re.search(r"(\d+)\s*/\s*\d+ tests? collected", output)
    if m:
        return int(m.group(1))
    m = re.search(r"^(\d+) tests? collected", output, re.M)
    return int(m.group(1)) if m else None


# ── CONTROL + DISCRIMINATION, both by injection into a synthetic tree ────────
# The detector must report 0 errors on a healthy tree and exactly 1 on a broken
# one. Without the healthy case, a detector that always reports 0 would pass
# T-A vacuously. Without the broken case, a detector that cannot see an error at
# all would also pass T-A vacuously. Both directions are required (0ab), and
# neither touches the repository.
with tempfile.TemporaryDirectory() as _td:
    _root = pathlib.Path(_td)
    (_root / "pytest.ini").write_text("[pytest]\n")

    _good = _root / "good"
    _good.mkdir()
    (_good / "test_healthy.py").write_text("def test_ok():\n    assert True\n")

    _rc_good, _out_good = collect("good", cwd=_root)
    _errs_good = error_modules(_out_good)
    if _rc_good != 0 or _errs_good:
        NI("CONTROL NOT EXERCISED",
           f"a healthy synthetic tree did not collect cleanly (rc={_rc_good}, errors={_errs_good}); "
           f"the detector itself is unreliable, so nothing below can be trusted")
    elif collected_count(_out_good) != 1:
        NI("CONTROL NOT EXERCISED",
           f"healthy tree collected {collected_count(_out_good)} tests, expected 1")
    else:
        P("CONTROL a healthy tree collects cleanly: 0 errors, 1 test")

    _bad_dir = _root / "broken"
    _bad_dir.mkdir()
    (_bad_dir / "test_missing_dep.py").write_text(
        "import __t031_module_that_does_not_exist__  # noqa: F401\n\n"
        "def test_never_runs():\n    assert True\n"
    )
    _rc_bad, _out_bad = collect("broken", "--continue-on-collection-errors", cwd=_root)
    _errs_bad = error_modules(_out_bad)
    if len(_errs_bad) != 1:
        NI("DISCRIMINATION NOT EXERCISED",
           f"a module importing a nonexistent package produced {len(_errs_bad)} reported errors "
           f"({_errs_bad}), expected exactly 1. The detector cannot see the condition T-A asserts "
           f"is absent, so T-A passing would prove nothing.")
    else:
        P(f"DISCRIMINATION detector sees an uncollectible module ({_errs_bad[0]}) — "
          f"proved by injection into a temp tree, with no repository byte modified")


# ── T-A — the documented invocation must not abort ───────────────────────────
try:
    _rc, _out = collect("tests/")
    _errs = error_modules(_out)
    if _errs:
        F("T-A `pytest tests/` ABORTS AT COLLECTION",
          f"uncollectible module(s): {_errs}. Collection abort is a whole-run failure -- pytest "
          f"executes NOTHING -- so the documented invocation yields zero test results, and every "
          f"recorded gate number in this project silently comes from a narrower scope.")
    elif _rc != 0:
        F("T-A `pytest tests/` collection exits non-zero",
          f"rc={_rc} with no ERROR lines; something is wrong that this check cannot name.")
    else:
        P("T-A `pytest tests/` collects with 0 errors — the documented invocation is the gate")
except Exception as exc:  # noqa: BLE001
    NI("T-A NOT EXERCISED", f"{type(exc).__name__}: {exc}")


# ── T-B — the coverage boundary is a NUMBER, not a belief ────────────────────
# Assert the count itself (0k), so a directory that silently contributes nothing
# is visible rather than assumed. This is the check that would have caught the
# original finding: tests/ and tests/backend collecting the SAME number is the
# tell that tests/desktop contributes zero.
try:
    _rc_all, _out_all = collect("tests/", "--continue-on-collection-errors")
    _rc_be, _out_be = collect("tests/backend")
    _n_all = collected_count(_out_all)
    _n_be = collected_count(_out_be)
    if _n_all is None or _n_be is None:
        NI("T-B NOT EXERCISED",
           f"could not read a collected count (tests/={_n_all}, tests/backend={_n_be})")
    elif _n_all == 0 or _n_be == 0:
        # 0d: an empty side makes the comparison meaningless.
        F("T-B A SIDE IS EMPTY",
          f"tests/={_n_all}, tests/backend={_n_be}. Comparing against an empty collection would "
          f"read as agreement.")
    elif _n_all < _n_be:
        F("T-B THE WIDER SCOPE COLLECTS FEWER TESTS",
          f"tests/ collects {_n_all} but tests/backend collects {_n_be}. The superset cannot be "
          f"smaller; a module is being dropped.")
    else:
        _delta = _n_all - _n_be
        P(f"T-B coverage boundary is explicit: tests/ collects {_n_all}, tests/backend {_n_be} "
          f"(delta {_delta}). Any non-backend directory contributing tests is now counted.")
except Exception as exc:  # noqa: BLE001
    NI("T-B NOT EXERCISED", f"{type(exc).__name__}: {exc}")


# ── T-C — the omission must be COUNTABLE, never silent ───────────────────────
# --ignore / collect_ignore convert a visible error into an invisible exclusion.
# The whole point of this package is that the boundary can be read off the
# summary line rather than recalled from memory.
try:
    _silencers: list[str] = []
    _ini = (REPO / "pytest.ini").read_text(encoding="utf-8")
    for _pat in ("--ignore", "collect_ignore", "norecursedirs"):
        if _pat in _ini:
            _silencers.append(f"pytest.ini:{_pat}")
    for _cf in list((REPO / "tests").rglob("conftest.py")) + [REPO / "conftest.py"]:
        if not _cf.exists():
            continue
        _txt = _cf.read_text(encoding="utf-8", errors="ignore")
        for _pat in ("collect_ignore", "--ignore"):
            if _pat in _txt:
                _silencers.append(f"{_cf.relative_to(REPO).as_posix()}:{_pat}")
    if _silencers:
        F("T-C THE OMISSION WAS SILENCED, NOT RECORDED",
          f"{sorted(set(_silencers))} exclude a path from collection without it appearing in the "
          f"summary line. That makes the gap permanent and unreadable -- the exact failure this "
          f"package exists to correct. Use an explicit importorskip so the skip is COUNTED.")
    else:
        P("T-C no --ignore / collect_ignore / norecursedirs silencer; any exclusion must announce "
          "itself as a counted skip")
except Exception as exc:  # noqa: BLE001
    NI("T-C NOT EXERCISED", f"{type(exc).__name__}: {exc}")


total = len(ok) + len(bad) + len(ni)
print(f"t031 gate-coverage attack: {total} checks · {len(ok)} passed · {len(bad)} FAILED · "
      f"{len(ni)} NOT_IMPLEMENTED")
for x in bad:
    print(f"  [FAILED] {x}")
for x in ni:
    print(f"  [NOT_IMPLEMENTED] {x}")
for x in ok:
    print(f"  [passed] {x}")
print()
print("NOT_IMPLEMENTED is not a pass. At the commit that introduces this file T-A is EXPECTED to "
      "fail: that is the discrimination proof against reality, and CONTROL/DISCRIMINATION above "
      "prove the detector works without mutating a single repository byte.")
sys.exit(0 if (not bad and not ni) else 1)
