"""RESEARCH_ONLY V6.0 D0 grid (docs/research/v6_0_d0_registration.md; spec docs/research/vixana_core_v6_0_spec.md §5.2).

D0 measures, on the 58 corpus_v1 design tables (never evaluation tables), what each plan option costs (time, anonymous
memory) and what it changes in accuracy, so the V6 policy's cost and gain models can be fitted (build step 7). Every
cell runs a V6 arm with the policy off and one forced plan (``plan_override``); the plan ``ref`` is the frozen plan.

    python3.14 -m tools.research.v6_grid options     # writes docs/research/v6_0_d0_options.json (once)
    python3.14 -m tools.research.v6_grid plan        # cell counts and order; runs nothing
    python3.14 -m tools.research.v6_grid register    # code identity record (once, clean tree)
    python3.14 -m tools.research.v6_grid smoke       # 2 uncounted cells (label v6_0_d0_smoke)
    python3.14 -m tools.research.v6_grid run         # D0a, one cell at a time; stops on a code change

Cells are final_eval's (kind "corpus": the corpus_v1 seeded 3-fold split), with the kill record, OOMPolicy=continue and
the anon sampler on. No cap-kill retry: a cap kill is a recorded failure; only an invalid attempt (swap, power, gates) is
repeated once, as in every earlier study.
"""
from __future__ import annotations

import argparse
import copy
import hashlib
import json
import subprocess
from pathlib import Path

import numpy as np

from tools.research import final_eval as fe

LABEL, SMOKE_LABEL = "v6_0_d0", "v6_0_d0_smoke2"  # smoke2: after the receipt fixes (§7 items 2-3)
DOCS = fe.REPO / "docs" / "research"
OPTIONS_FILE = DOCS / "v6_0_d0_options.json"
CODE_RECORD = DOCS / "v6_0_d0_code.json"
ORDER_SEED = 20261208
BUDGET_S, WALL_S = 300, 1800
MAIN_CAP_MB = 8192
PRESSURE_CAPS_MB = (3072, 4096, 5120, 6144)
FAMILIES_OFF = ("lightgbm", "catboost", "xgboost", "knn", "mlp", "linear")
ALL_FAMILIES = ("lightgbm", "catboost", "hist_gradient_boosting", "extra_trees", "linear", "xgboost", "knn", "mlp")
CLS_SPLITS = {"split_a": [0.10, 0.70, 0.97], "split_b": [0.15, 0.50, 0.97]}
REG_SPLITS = {"split_a": [0.8], "split_b": [0.6]}
CODE_DIRS = ("backend", "tools")


def _family_off(fam: str) -> dict:
    out = {"members": [f for f in ALL_FAMILIES if f != fam]}
    if fam == "mlp":
        out["drop_priority"] = True
    return out


def plans(line: str, regression: bool) -> dict[str, dict]:
    """The D0 grid of one line and task (spec §5.2): name -> plan_override ({} = the frozen plan)."""
    out: dict[str, dict] = {"ref": {}}
    if line == "cpu" and not regression:
        out["icl_off"] = {"icl": False}
    if line == "gpu":
        out.update(lane_off={"lane_mode": "off"}, alone={"lane_mode": "alone"}, half={"lane_context_rows": "half"})
    out.update({f"off_{f}": _family_off(f) for f in FAMILIES_OFF})
    out.update({k: {"split": v} for k, v in (REG_SPLITS if regression else CLS_SPLITS).items()})
    return out


def _system(line: str, plan: str) -> str:
    return f"v6_0_{line}_off@{plan}"


def options() -> None:
    """One options block per (line, task kind, plan): the engine's v6_0_*_off preset with the plan_override in the
    route blocks. Written once; a different existing file is an error."""
    from backend.vixana_engine.presets import PRESETS
    out = {"_design": "V6.0 D0 grid (tools/research/v6_grid.py): v6_0_cpu_off / v6_0_gpu_off presets with one forced "
                      "plan each (plan_override, policy off); 'ref' = the frozen plan", "framework_budget": BUDGET_S}
    for line, key in (("cpu", "core_v5_7"), ("gpu", "core_g1")):
        for regression in (False, True):
            for name, override in plans(line, regression).items():
                block = copy.deepcopy(PRESETS[f"v6_0_{line}_off"])
                route = "regression" if regression else "classification"
                if override:
                    block[key][route] = {**block[key][route], "plan_override": override}
                sysname = _system(line, name)
                if sysname in out:  # the same plan name for both task kinds: one block, both routes
                    if override:
                        out[sysname][key][route] = block[key][route]
                    continue
                out[sysname] = block
            for pair in _pairs(line, regression):  # additivity: two options forced together
                block = copy.deepcopy(PRESETS[f"v6_0_{line}_off"])
                route = "regression" if regression else "classification"
                sysname = _system(line, pair)
                target = out.setdefault(sysname, block)
                target[key][route] = {**block[key][route], "plan_override": _combined(line, regression, pair)}
    if OPTIONS_FILE.exists() and json.loads(OPTIONS_FILE.read_text()) != out:
        raise SystemExit(f"{OPTIONS_FILE} exists and differs")
    OPTIONS_FILE.write_text(json.dumps(out, indent=1))
    print(OPTIONS_FILE)


def _band(n: int) -> str:
    return "S" if n < 1000 else "M" if n < 10000 else "L"


def tables() -> list[dict]:
    """The 58 corpus_v1 design tables with p (columns) from the manifest."""
    from tools.research import corpus, stacking_cycle
    p = {r["did"]: r.get("p", 0) for r in json.loads(corpus.MANIFEST.read_text())["datasets"]}
    return [{**t, "p": p.get(t["did"], 0)} for t in stacking_cycle.design_tasks()]


def _label_suffix(budget: int, cap_mb: int, part: str) -> str:
    """Where a cell's record and run folder live. Fix 2026-12-16 (secondary-memory 03-problems-found, "D0 record-name
    collision"): final_eval keys a record by (label, table, fold, system) only, so a pressure cell at 3-6 GiB used to
    share its record with the 8 GiB grid cell and the other caps, and every cell after the first was skipped.
    Pressure cells now carry their cap in the label (``_cap3072`` ...), so every registered cell has its own record."""
    return ("" if budget == BUDGET_S else f"_b{budget}") + (f"_cap{cap_mb}" if part == "pressure" else "")


def _spec(t: dict, line: str, plan: str, fold: int, cap_mb: int, budget: int, part: str) -> dict:
    return {"kind": "corpus", "did": t["did"], "dspec": t["dspec"], "fold": fold, "system": _system(line, plan),
            "budget": budget, "memory_mb": cap_mb, "time_limit": WALL_S, "cap_gib": cap_mb / 1024,
            "options_file": str(OPTIONS_FILE), "bundle_extra": {"memory_cap_mb": cap_mb}, "kill_record": True,
            "oom_policy": "continue", "anon_sample": True, "stratum": _band(t["n"]), "part": part,
            "label_suffix": _label_suffix(budget, cap_mb, part)}


def record_key(spec: dict) -> tuple[str, int, int, str]:
    """The key final_eval.run_cells uses to skip a finished cell (label, table, fold, system)."""
    return LABEL + spec.get("label_suffix", ""), spec["did"], spec["fold"], spec["system"]


def specs() -> list[dict]:
    """D0a (registration §2): grid, pressure runs, 60 s copies, additivity pairs; one seeded random order."""
    ts = tables()
    rng = np.random.default_rng(ORDER_SEED)
    out: list[dict] = []
    reg = lambda t: t["group"] == "regression"  # noqa: E731
    # 1. the grid: fold 0, 300 s, 8 GiB, every plan of both lines
    for t in ts:
        for line in ("cpu", "gpu"):
            for name in plans(line, reg(t)):
                out.append(_spec(t, line, name, 0, MAIN_CAP_MB, BUDGET_S, "grid"))
    # 2. pressure runs: policy off (ref) and the cheapest plan per line, caps 3-6 GiB; folds 0-2 on the large and
    #    wide tables, fold 0 on 10 S/M tables (chosen by sha256(did), no hand choice)
    big = [t for t in ts if t["n"] >= 20000 or t["p"] >= 200]
    # reviewer (registration §7, item 1): the S/M tables are drawn from n < 10,000, not large or wide
    small = sorted((t for t in ts if t not in big and t["n"] < 10000),
                   key=lambda t: hashlib.sha256(str(t["did"]).encode()).hexdigest())[:10]
    for cap in PRESSURE_CAPS_MB:
        for line in ("cpu", "gpu"):
            for t, folds in [(t, (0, 1, 2)) for t in big] + [(t, (0,)) for t in small]:
                cheap = "lane_off" if line == "gpu" else ("icl_off" if not reg(t) else None)
                for name in ("ref",) + ((cheap,) if cheap else ()):
                    for f in folds:
                        out.append(_spec(t, line, name, f, cap, BUDGET_S, "pressure"))
    # 3. 60 s copies: ref + 4 ablations on 20 tables per line (sha256 order)
    pick = sorted(ts, key=lambda t: hashlib.sha256(f"60:{t['did']}".encode()).hexdigest())[:20]
    for t in pick:
        for line in ("cpu", "gpu"):
            names = ["ref", "off_lightgbm", "off_mlp", "split_a"] + (["lane_off"] if line == "gpu" else
                                                                     (["icl_off"] if not reg(t) else ["off_knn"]))
            for name in names:
                out.append(_spec(t, line, name, 0, MAIN_CAP_MB, 60, "b60"))
    # 4. additivity: 10 tables x 3 option pairs per line, each pair forced together
    pick = sorted(ts, key=lambda t: hashlib.sha256(f"add:{t['did']}".encode()).hexdigest())[:10]
    for t in pick:
        for line in ("cpu", "gpu"):
            for pair in _pairs(line, reg(t)):
                out.append(_spec(t, line, pair, 0, MAIN_CAP_MB, BUDGET_S, "additivity"))
    order = rng.permutation(len(out)).tolist()
    return [out[i] for i in order]


ADD_PAIRS = {"cpu": [("off_lightgbm", "off_mlp"), ("off_catboost", "split_a"), ("off_knn", "off_linear")],
             "gpu": [("lane_off", "off_mlp"), ("half", "off_catboost"), ("off_lightgbm", "split_b")]}


def _pairs(line: str, regression: bool) -> list[str]:
    return [f"{a}+{b}" for a, b in ADD_PAIRS[line]]


def _combined(line: str, regression: bool, name: str) -> dict:
    """A '+'-joined plan: the two overrides merged (members: the intersection of both allow-lists)."""
    ps = plans(line, regression)
    out: dict = {}
    for part in name.split("+"):
        o = ps[part]
        for k, v in o.items():
            if k == "members" and "members" in out:
                out[k] = [f for f in out[k] if f in v]
            else:
                out[k] = v
    return out


def plan() -> None:
    s = specs()
    from collections import Counter
    print(len(s), "cells;", dict(Counter(x["part"] for x in s)))
    print(dict(Counter(x["system"].split("@")[0] for x in s)))


def _git(*a: str) -> str:
    return subprocess.run(["git", *a], cwd=fe.REPO, capture_output=True, text=True, check=True).stdout.strip()


def identity() -> dict:
    return {"head": _git("rev-parse", "HEAD"), "dirty": bool(_git("status", "--porcelain", "--", *CODE_DIRS)),
            "options_sha256": hashlib.sha256(OPTIONS_FILE.read_bytes()).hexdigest() if OPTIONS_FILE.exists() else None}


def register() -> None:
    ident = identity()
    if ident["dirty"]:
        raise SystemExit("commit first: the code tree is dirty")
    if CODE_RECORD.exists() and json.loads(CODE_RECORD.read_text())["head"] != ident["head"]:
        raise SystemExit(f"{CODE_RECORD} names another commit")
    CODE_RECORD.write_text(json.dumps(ident, indent=1))
    print(CODE_RECORD, ident)


def _run(specs_: list[dict], label: str, check_identity: bool) -> None:
    start = identity()
    if check_identity:
        rec = json.loads(CODE_RECORD.read_text())
        if start["dirty"] or start["head"] != rec["head"] or start["options_sha256"] != rec["options_sha256"]:
            raise SystemExit(f"code identity differs from {CODE_RECORD}: {start}")
    for spec in specs_:
        now = identity()
        if now != start:
            raise SystemExit(f"code changed during the run: {now}")
        fe.run_cells([spec], label + spec.get("label_suffix", ""))


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("cmd", choices=["options", "plan", "register", "smoke", "run"])
    a = ap.parse_args()
    if a.cmd == "options":
        options()
    elif a.cmd == "plan":
        plan()
    elif a.cmd == "register":
        register()
    elif a.cmd == "smoke":  # uncounted: one CPU and one GPU cell on the smallest design table, two plans
        t = min(tables(), key=lambda t: t["n"])
        fe.GATE_GIB = 5.0  # uncounted smoke: a 4 GiB cap and a 5 GiB start gate, so it runs beside the desktop apps
        _run([_spec(t, "cpu", "off_mlp", 0, 4096, BUDGET_S, "smoke"),
              _spec(t, "gpu", "half", 0, 4096, BUDGET_S, "smoke")], SMOKE_LABEL, False)
    elif a.cmd == "run":
        _run(specs(), LABEL, True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
