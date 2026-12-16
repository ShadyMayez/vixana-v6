"""V6.0 enhancement equivalence (T1 / T2a style): with every enhancement option off, this branch's engine gives
bitwise the same result as the engine D0 runs (commit ``BASE_COMMIT``, the research-v6 worktree's HEAD), so the
finished D0 cells stay valid.

The oracle is the base commit's ``backend/vixana_engine`` materialised from git (``git archive``) into a temporary
package ``vxbase``; nothing is run from the research-v6 worktree. Each D0 CPU option block
(``docs/research/v6_0_d0_options.json``: the reference plan, the family-off plans, the splits and their pairs) runs
through ``compat.run_bundle("v6_0_cpu_off", ...)`` in both packages on small synthetic tables, with no time budget
(so no wall-clock decision can differ) and one thread. CPU TabICL is switched off (its checkpoint is not in this
worktree) and receipts are not written; the GPU blocks need the GPU and are not run here (the lane code is untouched
by the enhancements). Compared: eval predictions (exact), ensemble weights, candidate scores and statuses, notes,
and the config record. RESEARCH_ONLY_NOT_PRODUCTION_QUALIFIED.
"""
from __future__ import annotations

import copy
import importlib
import json
import shutil
import subprocess
import sys
from pathlib import Path

import numpy as np
import pytest

from tests.vixana_engine.test_parity import _table

ROOT = Path(__file__).resolve().parents[2]
BASE_COMMIT = "5b00251"
D0 = json.loads((ROOT / "docs/research/v6_0_d0_options.json").read_text())
CPU_BLOCKS = sorted(k for k in D0 if k.startswith("v6_0_cpu_off@"))
QUICK = ["v6_0_cpu_off@ref", "v6_0_cpu_off@off_mlp", "v6_0_cpu_off@split_b", "v6_0_cpu_off@off_lightgbm+off_mlp"]


@pytest.fixture(scope="module")
def base():
    """The base commit's engine as the package ``vxbase`` (relative imports only, so it imports stand-alone)."""
    tmp = Path(subprocess.run(["mktemp", "-d"], capture_output=True, text=True, check=True).stdout.strip())
    archive = subprocess.run(["git", "archive", BASE_COMMIT, "backend/vixana_engine"], cwd=ROOT, capture_output=True,
                             check=True).stdout
    subprocess.run(["tar", "-x", "-C", str(tmp)], input=archive, check=True)
    shutil.move(str(tmp / "backend/vixana_engine"), str(tmp / "vxbase"))
    sys.path.insert(0, str(tmp))
    try:
        yield importlib.import_module("vxbase.compat")
    finally:
        sys.path.remove(str(tmp))
        for name in [m for m in sys.modules if m == "vxbase" or m.startswith("vxbase.")]:
            del sys.modules[name]
        shutil.rmtree(tmp, ignore_errors=True)


def _block(key: str) -> dict:
    block = copy.deepcopy(D0[key])
    for routes in block.values():
        for route, opts in routes.items():
            if route in ("classification", "regression"):
                opts["receipts"] = False
                if route == "classification":
                    opts["icl"] = False
    return block


def _bundle(key: str, kind: str, n: int) -> dict:
    table = _table(kind, n, seed=n + len(kind))
    return {**table, **_block(key), "framework_budget_seconds": None, "threads": 1}


def _same(a: dict, b: dict) -> None:
    pa, pb = np.asarray(a["predictions"], dtype=float), np.asarray(b["predictions"], dtype=float)
    assert pa.shape == pb.shape and np.array_equal(pa, pb), float(np.abs(pa - pb).max())
    for key in ("ensemble_weights", "notes", "config", "route", "status", "best_single", "temperature"):
        if key in a or key in b:
            assert a.get(key) == b.get(key), key
    ca = [(c["learner"], c["status"], c["score"], c["failure"]) for c in a.get("candidates", [])]
    cb = [(c["learner"], c["status"], c["score"], c["failure"]) for c in b.get("candidates", [])]
    assert ca == cb


def _check(base, key: str, kind: str, n: int) -> None:
    from backend.vixana_engine.compat import run_bundle
    a = base.run_bundle("v6_0_cpu_off", _bundle(key, kind, n))
    b = run_bundle("v6_0_cpu_off", _bundle(key, kind, n))
    try:
        _same(a, b)
    except AssertionError:
        # A1 control (as T1): if the base engine differs from itself, the case is not repeatable (XFAIL, never a
        # pass); otherwise the difference is this branch's and the test fails.
        a2 = base.run_bundle("v6_0_cpu_off", _bundle(key, kind, n))
        if not np.array_equal(np.asarray(a["predictions"], float), np.asarray(a2["predictions"], float)):
            pytest.xfail("A1: the base engine is not repeatable on this case")
        raise


@pytest.mark.parametrize("kind,n", [("binary", 300), ("multiclass", 300), ("regression", 300)])
@pytest.mark.parametrize("key", QUICK)
def test_enhancements_off_equal_base_engine(base, key, kind, n):
    _check(base, key, kind, n)


@pytest.mark.slow
@pytest.mark.parametrize("kind,n", [("binary", 300), ("multiclass", 300), ("regression", 300), ("binary", 120)])
@pytest.mark.parametrize("key", [k for k in CPU_BLOCKS if k not in QUICK])
def test_enhancements_off_equal_base_engine_all_blocks(base, key, kind, n):
    _check(base, key, kind, n)


def test_config_record_unchanged_at_defaults(base):
    """The new fields are V6 fields: left out of the record at their defaults, so a record equals the base's."""
    from backend.vixana_engine.compat import run_bundle
    from backend.vixana_engine.config import ENHANCEMENT_FIELDS, V6_FIELDS
    assert set(ENHANCEMENT_FIELDS) <= set(V6_FIELDS)
    a = base.run_bundle("v6_0_cpu_off", _bundle("v6_0_cpu_off@ref", "binary", 120))
    b = run_bundle("v6_0_cpu_off", _bundle("v6_0_cpu_off@ref", "binary", 120))
    assert a["config"] == b["config"] and not set(b["config"]) & set(ENHANCEMENT_FIELDS)


def test_option_on_changes_the_run(base):
    """Control: the comparison can see a difference (an enhancement option on changes the candidates)."""
    from backend.vixana_engine.compat import run_bundle
    bundle = _bundle("v6_0_cpu_off@ref", "binary", 300)
    bundle["core_v5_7"]["classification"]["oafe_member"] = True
    b = run_bundle("v6_0_cpu_off", bundle)
    assert "lightgbm~oafe" in [c["learner"] for c in b["candidates"]]
    assert b["config"].get("oafe_member") is True
