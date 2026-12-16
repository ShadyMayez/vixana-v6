"""RESEARCH_ONLY v2_fair_v1: the experiments the external paper review asked for (docs/research/v2_fair_v1_registration.md).

Runs on the v2 code record's backend tree (fb50604, unchanged); tools/ adds this driver, fm_only.py and three
registration lines (the kumo_only system, its interpreter, and the new GPU arm names). Same harness, tables, splits,
caps, gates and scorer as vs_autogluon_v2.

Arms (options in docs/research/v2_fair_v1_options.json):
  vixana_g1_2@tb         G-final with the internal limit T = B (soft_budget_factor 1.0)            [R7, R9]
  vixana_core_v5_7_1@tb  V5.7.1 with T = B                                                          [R7, R9]
  vixana_g1_2@tb_icl     G-final@tb with the CPU TabICLv2 blend on = V5.7.1@tb plus the GPU lane only  [R14]
  kumo_only              Kumo-Tabular alone, as the lane runs it, whole budget                       [R15]
  vixana_core_v5_7_1@tb_noicl  V5.7.1@tb without the CPU TabICLv2 blend (FM-free CPU pipeline)       [R15, round-1 review]
  autogluon163gpu@cap12  AutoGluon extreme, unchanged options, 11.5 GiB cap (owner 12-07; was 12), on its failing tables     [R13]
  vixana_g1_2@tb_cap12   G-final@tb at the same 11.5 GiB cap on the same tables (symmetric cap)          [R13, R17]
  kumo_only@full         Kumo-Tabular alone without the lane's caps (all rows as context, all columns) [R15, round-1 M2/M3]
  comparators            the six v2 comparators, unchanged, on folds 3 and 4                         [R12]

Phases (run in this order; each skips cells already recorded):
  p1  folds 0-2, the six new Vixana/FM arms                       30 x 3 x 6 = 540
  p3  both GPU arms at 11.5 GiB (was 12), AG extreme's 5 failing tables, folds 0-4   5 x 5 x 2 = 50
  p2  folds 3-4, the six new arms and the six comparators        30 x 2 x 12 = 720
  p4  seed replicates: fold 0, G-final@tb, V5.7.1@tb, AG best, replicates 1 and 2   180

    python3.14 -m tools.research.v2_fair_run options
    python3.14 -m tools.research.v2_fair_run plan {p1|p2|p3|p4}
    python3.14 -m tools.research.v2_fair_run identity
    python3.14 -m tools.research.v2_fair_run run {p1|p2|p3|p4|all}
"""

from __future__ import annotations

import argparse
import copy
import hashlib
import json
import subprocess
import time

import numpy as np

from tools.research import final_eval as fe
from tools.research import v2_run, vs_ag_v2

V2_HEAD = "fb5060400221a88e15a3939792326f7cd85fc0ee"
V2_BACKEND_TREE = "2d1d719d7bde3256a9e41ea77f9f2e8237c15d0a"
OPTIONS_FILE = fe.DOCS / "v2_fair_v1_options.json"
LABEL = "v2_fair_v1"
SEED = 20261203
NEW_ARMS = ["vixana_g1_2@tb", "vixana_core_v5_7_1@tb", "vixana_g1_2@tb_icl", "kumo_only", "vixana_core_v5_7_1@tb_noicl", "kumo_only@full"]
COMPARATORS = ["autogluon163@raw", "autogluon163gpu@raw", "flaml280", "h2o", "lightautoml", "mljar"]
AG_EXTREME_FAILED = [42821, 45913, 46026, 46288, 47287]  # from the v2 receipts (15 runs, 5 tables); checked at plan time
# Owner 2026-12-07: the machine cannot provide 12 GiB, so p3 runs at an 11.5 GiB cap (arm names keep 'cap12').
# Owner 2026-12-08: the start gate is 11 GiB MemAvailable (was cap + 0.5 GiB = 12 GiB). The validity rule is unchanged: a
# cell whose peak exceeds what was free at its start is machine-memory-limited and excluded, never a loss.
CAP12_MB, CAP12_GATE_KB = 11776, 11 * 1024 * 1024
SEED_ARMS, SEED_REPLICATES = ["vixana_g1_2@tb", "vixana_core_v5_7_1@tb", "autogluon163@raw"], (1, 2)
V2_ROOT = "/home/shady/Vixana-V6-automl/.claude/worktrees/vixana-v6-ml-handoff-8698ec/artifacts/research_runs/vs_autogluon_v2_run"


def _git(*args: str) -> str:
    return subprocess.run(["git", *args], cwd=fe.REPO, capture_output=True, text=True, check=True).stdout.strip()


def write_options() -> None:
    v2 = json.loads(v2_run.OPTIONS_FILE.read_text())
    g, c = copy.deepcopy(v2["vixana_g1_2@final"]), copy.deepcopy(v2["vixana_core_v5_7_1"])
    for block, key in ((g, "core_g1"), (c, "core_v5_7")):
        for route in ("regression", "classification"):
            assert block[key][route]["soft_budget_factor"] == 1.2
            block[key][route]["soft_budget_factor"] = 1.0
    gi = copy.deepcopy(g)
    gi["core_g1"]["classification"]["icl"] = True
    cn = copy.deepcopy(c)
    cn["core_v5_7"]["classification"]["icl"] = False
    out = {"_design": "v2_fair_v1: v2 option blocks copied; @tb sets soft_budget_factor 1.0 (T = B); @tb_icl also sets "
                      "classification icl true; kumo_only reads core_g1 prep and gpu blocks of vixana_g1_2@tb",
           "framework_budget": v2["framework_budget"],
           "vixana_g1_2@tb": g, "vixana_core_v5_7_1@tb": c, "vixana_g1_2@tb_icl": gi, "kumo_only": copy.deepcopy(g), "vixana_core_v5_7_1@tb_noicl": cn, "kumo_only@full": {**copy.deepcopy(g), "fm_full": True},
           **{k: v2[k] for k in COMPARATORS}, "autogluon163gpu@cap12": v2["autogluon163gpu@raw"], "vixana_g1_2@tb_cap12": copy.deepcopy(g)}
    OPTIONS_FILE.write_text(json.dumps(out, indent=1))
    print("wrote", OPTIONS_FILE, hashlib.sha256(OPTIONS_FILE.read_bytes()).hexdigest())


def identity() -> dict:
    return {"head": _git("rev-parse", "HEAD"), "v2_head": V2_HEAD, "backend_tree": _git("rev-parse", "HEAD:backend"),
            "v2_backend_tree": V2_BACKEND_TREE,
            "diff_vs_v2": _git("diff", "--name-status", V2_HEAD, "HEAD").splitlines(),
            "dirty": bool(_git("status", "--porcelain", "--", "backend", "tools")),
            "options_sha256": hashlib.sha256(OPTIONS_FILE.read_bytes()).hexdigest()}


def _check(ident: dict) -> None:
    if ident["dirty"]:
        raise SystemExit("backend/ or tools/ has uncommitted changes")
    if ident["backend_tree"] != V2_BACKEND_TREE:
        raise SystemExit("backend tree differs from v2's")
    bad = [l for l in ident["diff_vs_v2"] if not l.split("\t")[-1].startswith(("tools/research/", "docs/research/"))]
    if bad:
        raise SystemExit(f"changes outside tools/research and docs/research: {bad}")


def _rows(folds: list[int]) -> list[dict]:
    return [dict(r, split={**r["split"], "folds": [0, 1, 2, 3, 4]}, _folds=folds) for r in vs_ag_v2.v2_rows()]


def _spec(r: dict, f: int, arm: str, **kw) -> dict:
    extra = {"h2o_heap_mb": v2_run.H2O_HEAP_MB[r["stratum"]]} if arm == "h2o" else {}
    row = {k: v for k, v in r.items() if k != "_folds"}
    return {"kind": "v2", "did": r["did"], "fold": f, "system": arm, "budget": vs_ag_v2.BUDGET_S,
            "memory_mb": kw.get("memory_mb", v2_run.CAP_MB[r["stratum"]]), "time_limit": v2_run.WALL_S,
            "cap_gib": kw.get("memory_mb", v2_run.CAP_MB[r["stratum"]]) / 1024, "options_file": str(OPTIONS_FILE),
            "bundle_extra": {**extra, **kw.get("extra", {})}, "stratum": r["stratum"], "row": row,
            "min_disk_gb": 15.0}


def ag_extreme_failed() -> list[int]:
    """Tables where autogluon163gpu@raw has a v2 cell without a score (read from the v2 receipts)."""
    from pathlib import Path
    root, out = Path(V2_ROOT), set()
    for r in vs_ag_v2.v2_rows():
        for f in (0, 1, 2):
            rp = root / f"dev_{r['did']}" / f"fold{f}" / "autogluon163gpu@raw" / "receipt.json"
            if not rp.exists() or json.loads(rp.read_text())["status"] != "PASS":
                out.add(r["did"])
    return sorted(out)


def specs(phase: str) -> list[tuple[str, dict]]:
    """(label, spec) in a seeded order per table and fold."""
    rng = np.random.default_rng(SEED + {"p1": 1, "p2": 2, "p3": 3, "p4": 4}[phase])
    out = []
    if phase in ("p1", "p2"):
        folds, arms = ((0, 1, 2), NEW_ARMS) if phase == "p1" else ((3, 4), NEW_ARMS + COMPARATORS)
        for r in _rows(list(folds)):
            for f in folds:
                out += [(LABEL, _spec(r, f, a)) for a in rng.permutation(arms).tolist()]
    elif phase == "p3":
        failed = ag_extreme_failed()
        if failed != AG_EXTREME_FAILED:
            raise SystemExit(f"failed-table list differs from the registered one: {failed}")
        for r in _rows([0, 1, 2, 3, 4]):
            if r["did"] in failed:
                for f in range(5):  # the same 12 GiB cap for both GPU-class arms on these tables (round-1 review M4)
                    out += [(LABEL, _spec(r, f, a, memory_mb=CAP12_MB))
                            for a in rng.permutation(["autogluon163gpu@cap12", "vixana_g1_2@tb_cap12"]).tolist()]
    else:
        for rep in SEED_REPLICATES:
            for r in _rows([0]):
                for a in rng.permutation(SEED_ARMS).tolist():
                    from tools.research.run_fold import COMPARATOR_NAMES, derive_slot_seed
                    from tools.research.dev_suite import DEV_SEED_RULE
                    base = a.split("@")[0]
                    seed = derive_slot_seed(DEV_SEED_RULE, r["did"], COMPARATOR_NAMES.get(base, base.upper()), rep, 0, 42)
                    out.append((f"{LABEL}_seed{rep}", _spec(r, 0, a, extra={"seed": seed})))
    return out


def _wait_memory(kb: int) -> None:
    while fe._meminfo()["mem_available_kb"] < kb:
        print(time.strftime("%H:%M"), "waiting for 11 GiB free memory (11.5 GiB cell cap)", flush=True)
        time.sleep(60)


SMOKE_ARMS = ["kumo_only", "kumo_only@full", "vixana_core_v5_7_1@tb_noicl", "vixana_g1_2@tb"]


def smoke() -> None:
    """Uncounted: the new arms on two design tables (never v2 tables), fold 0, label v2_fair_smoke. Stops on any
    runner fault so a broken arm never reaches a counted cell."""
    rows = v2_run.design_rows()
    picks = [next(r for r in rows if r["group"] == "multiclass" and r["stratum"] == "M"),
             next(r for r in rows if r["group"] == "regression" and r["stratum"] == "L")]
    for r in picks:
        for a in SMOKE_ARMS:
            spec = {**_spec(dict(r, _folds=[0]), 0, a), "row": r}
            fe.run_cells([spec], f"{LABEL}_smoke")
    bad = []
    root = fe.REPO / "artifacts" / "research_runs" / f"{LABEL}_smoke"
    for r in picks:
        for a in SMOKE_ARMS:
            rp = root / f"dev_{r['did']}" / "fold0" / a / "receipt.json"
            st = json.loads(rp.read_text())["status"] if rp.exists() else "missing"
            print("smoke", r["did"], a, st, flush=True)
            bad += [] if st == "PASS" else [(r["did"], a, st)]
    if bad:
        raise SystemExit(f"smoke failed: {bad}")


def run(phase: str) -> None:
    ident = identity()
    _check(ident)
    for label, spec in specs(phase):
        root = fe.REPO / "artifacts" / "research_runs" / label
        name = f"dev_{spec['did']}_fold{spec['fold']}__{spec['system']}.json"
        if (root / "cell_env" / name).exists():
            continue
        now = identity()
        if now["head"] != ident["head"] or now["dirty"]:
            raise SystemExit(f"code changed during the run: {now}")
        (root / "code_identity").mkdir(parents=True, exist_ok=True)
        (root / "code_identity" / name).write_text(json.dumps({**now, "phase": phase,
                                                                 "started": time.strftime("%Y-%m-%dT%H:%M:%S%z")}))
        if spec["memory_mb"] > 8192:
            _wait_memory(CAP12_GATE_KB)
        fe.run_cells([spec], label)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("cmd", choices=["options", "plan", "identity", "run", "smoke"])
    ap.add_argument("phase", nargs="?", default="p1")
    a = ap.parse_args()
    if a.cmd == "options":
        write_options()
    elif a.cmd == "identity":
        print(json.dumps(identity(), indent=1))
    elif a.cmd == "smoke":
        smoke()
    elif a.cmd == "plan":
        sp = specs(a.phase)
        print(len(sp), "cells")
        for lab, s in sp[:12]:
            print(lab, s["did"], s["fold"], s["system"], s["memory_mb"], s["bundle_extra"])
    else:
        for p in (["p1", "p3", "p2", "p4"] if a.phase == "all" else [a.phase]):
            run(p)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
