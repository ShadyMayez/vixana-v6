"""RESEARCH_ONLY v2_budget_sensitivity_v1 (docs/research/v2_budget_sensitivity_v1_registration.md).

Runs in the worktree .local-worktrees/v2-harness: the v2 code record's commit fb50604 with this file as the only
addition. Same harness, engines, options, folds, seeds and caps as v2; only the budget changes (60 s on all 30 tables
x 8 arms; 3600 s on the registered 10-table subset, fold 0, 5 arms). The source of record is the ML branch; the copy in
the v2 worktree is byte-identical (sha in the seal record).

    python3.14 -m tools.research.v2_budget_run plan {pilot|60|3600}
    python3.14 -m tools.research.v2_budget_run identity
    python3.14 -m tools.research.v2_budget_run run {pilot|60|3600}
"""

from __future__ import annotations

import argparse
import hashlib
import json
import subprocess
import time

import numpy as np

from tools.research import final_eval as fe
from tools.research import v2_run, vs_ag_v2

V2_HEAD = "fb5060400221a88e15a3939792326f7cd85fc0ee"
V2_BACKEND_TREE = "2d1d719d7bde3256a9e41ea77f9f2e8237c15d0a"
LABELS = {"pilot": "v2_budget_pilot", "pilot1h": "v2_budget_pilot1h", "60": "v2_budget_60", "3600": "v2_budget_3600"}
BUDGET = {"pilot": 60, "pilot1h": 60, "60": 60, "3600": 3600}
WALL = {"pilot": 1800, "pilot1h": 5400, "60": 1800, "3600": 5400}
SEED_60 = 20261122
SEED_3600 = 20261121
SUBSET = [42585, 203, 41972, 48184, 43714, 41187, 42345, 40922, 42821, 43078]  # registration §3 draw
ARMS_3600 = ["vixana_g1_2@final", "vixana_core_v5_7_1", "autogluon163@raw", "autogluon163gpu@raw", "mljar"]
PILOT_ROWS = [  # dev suite tables (never v2 tables), fold 0, v2's split rule; uncounted
    {"did": 1464, "name": "blood-transfusion", "n": 748, "group": "binary", "stratum": "S", "metric": "roc_auc",
     "positive": "MINORITY", "split": {"k": 5, "folds": [0], "seed": v2_run.ORDER_SEED}},
    {"did": 44959, "name": "concrete_compressive_strength", "n": 1030, "group": "regression", "stratum": "M",
     "metric": "mae", "positive": None, "split": {"k": 10, "folds": [0], "seed": v2_run.ORDER_SEED}},
]


def _git(*args: str) -> str:
    return subprocess.run(["git", *args], cwd=fe.REPO, capture_output=True, text=True, check=True).stdout.strip()


def identity() -> dict:
    return {"head": _git("rev-parse", "HEAD"), "v2_head": V2_HEAD,
            "backend_tree": _git("rev-parse", "HEAD:backend"), "v2_backend_tree": V2_BACKEND_TREE,
            "diff_vs_v2": _git("diff", "--name-status", V2_HEAD, "HEAD").splitlines(),
            "dirty": bool(_git("status", "--porcelain", "--", "backend", "tools")),
            "options_sha256": hashlib.sha256(v2_run.OPTIONS_FILE.read_bytes()).hexdigest()}


def _check(ident: dict) -> None:
    if ident["dirty"]:
        raise SystemExit("backend/ or tools/ has uncommitted changes")
    if ident["backend_tree"] != V2_BACKEND_TREE:
        raise SystemExit("backend tree differs from v2's")
    if any(not line.startswith("A\t") for line in ident["diff_vs_v2"]):
        raise SystemExit(f"only added files are allowed on top of v2: {ident['diff_vs_v2']}")


def specs(kind: str) -> list[dict]:
    v2_run.check_options()
    if kind == "3600":
        rows = [r for r in vs_ag_v2.v2_rows() if r["did"] in SUBSET]
        assert sorted(r["did"] for r in rows) == sorted(SUBSET)
        rows = [dict(r, split={**r["split"], "folds": [0]}) for r in sorted(rows, key=lambda r: SUBSET.index(r["did"]))]
        rng, arms = np.random.default_rng(SEED_3600), ARMS_3600
    elif kind == "60":
        rows, rng, arms = vs_ag_v2.v2_rows(), np.random.default_rng(SEED_60), v2_run.ARMS
    elif kind == "pilot1h":  # review item g: the 1 h wall and caps, a 60 s budget, two arms, one dev table
        rows, rng, arms = PILOT_ROWS[:1], np.random.default_rng(SEED_3600), ["mljar", "autogluon163gpu@raw"]
    else:
        rows, rng, arms = PILOT_ROWS, np.random.default_rng(SEED_60), v2_run.ARMS
    out = []
    for r in rows:
        for f in r["split"]["folds"]:
            for a in rng.permutation(arms).tolist():
                extra = {"h2o_heap_mb": v2_run.H2O_HEAP_MB[r["stratum"]]} if a == "h2o" else {}
                spec = {"kind": "v2", "did": r["did"], "fold": f, "system": a, "budget": BUDGET[kind],
                        "memory_mb": v2_run.CAP_MB[r["stratum"]], "time_limit": WALL[kind],
                        "cap_gib": v2_run.CAP_MB[r["stratum"]] / 1024, "options_file": str(v2_run.OPTIONS_FILE),
                        "bundle_extra": extra, "stratum": r["stratum"]}
                if kind in ("pilot", "pilot1h", "3600"):
                    spec["row"] = r  # the dev rows (pilot) and the fold-0 restriction (3600) travel with the spec
                out.append(spec)
    return out


def _machine() -> dict:
    """Review item d: available RAM, GPU state and power state at the start of a pass."""
    mem = {k: int(v.split()[0]) for k, v in (x.split(":", 1) for x in open("/proc/meminfo")) if k in ("MemTotal", "MemAvailable", "SwapFree")}
    try:
        gpu = subprocess.run(["nvidia-smi", "--query-gpu=name,memory.used,memory.total,utilization.gpu",
                              "--format=csv,noheader"], capture_output=True, text=True, timeout=30).stdout.strip()
    except Exception as exc:  # noqa: BLE001
        gpu = f"unavailable: {exc}"
    try:
        power = fe._power_state([2, 3])
    except Exception as exc:  # noqa: BLE001
        power = f"unavailable: {exc}"
    return {"at": time.strftime("%Y-%m-%dT%H:%M:%S%z"), "meminfo_kb": mem, "gpu": gpu, "power": power}


def run(kind: str) -> None:
    label = LABELS[kind]
    root = fe.REPO / "artifacts" / "research_runs" / label
    (root / "code_identity").mkdir(parents=True, exist_ok=True)
    with (root / "pass_start.jsonl").open("a") as fh:  # one line per (re)start of the pass
        fh.write(json.dumps({**_machine(), "identity": identity()}) + "\n")
    for spec in specs(kind):
        name = f"dev_{spec['did']}_fold{spec['fold']}__{spec['system']}.json"
        if (root / "cell_env" / name).exists():
            continue
        if (root / "code_identity" / name).exists():  # started before, never finished: interrupted (runner fault)
            with (root / "restarts.jsonl").open("a") as fh:
                fh.write(json.dumps({"cell": name, "at": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
                                     "rule": "an interrupted cell runs once more, logged as a runner fault (v2)"}) + "\n")
            prior = sum(json.loads(x)["cell"] == name for x in (root / "restarts.jsonl").read_text().splitlines())
            if prior > 1:
                raise SystemExit(f"{name} was interrupted twice: stop and report")
        ident = identity()
        _check(ident)
        (root / "code_identity" / name).write_text(json.dumps({**ident, "started": time.strftime("%Y-%m-%dT%H:%M:%S%z")}))
        fe.run_cells([spec], label)


ENV_PROBLEM = ("failed to execute", "venvs/", "No module named")  # the void pilot's class: missing links or venvs


def gate(kind: str = "60") -> int:
    """Seal check (reviewer 2026-11-18): a counts-only gate between passes. Pauses (exit 4) if runner faults or
    harness failures exceed 5 of the cells, if any arm has 0 completed cells, or if any cell shows the void pilot's
    new-environment class. Reads verdicts, statuses and error text only; never a score (A8)."""
    root = fe.REPO / "artifacts" / "research_runs" / LABELS[kind]
    recs = [json.loads(p.read_text()) for p in sorted((root / "cell_env").glob("*.json"))]
    arms = sorted({r["system"] for r in recs})
    faults = harness = 0
    completed = {a: 0 for a in arms}
    env_cells = []
    for r in recs:
        last = r["attempts"][-1]
        faults += r["verdict"] == "runner-fault"
        harness += bool((last.get("v2_class") or {}).get("runner_fault"))
        completed[r["system"]] += r["verdict"] == "valid" and last["status"] == "PASS"
        rp = root / f"dev_{r['did']}" / f"fold{r['fold']}" / r["system"] / "receipt.json"
        if rp.exists():
            d = json.loads(rp.read_text())
            text = str(d.get("stderr_tail", "")) + str((d.get("system_output") or {}).get("error", ""))
            if d["status"] != "PASS" and any(k in text for k in ENV_PROBLEM):
                env_cells.append(f"dev_{r['did']}_fold{r['fold']}__{r['system']}")
    expected = len(specs(kind))
    out = {"pass": kind, "at": time.strftime("%Y-%m-%dT%H:%M:%S%z"), "cells_recorded": len(recs), "cells_expected": expected,
           "runner_faults": faults, "harness_failures": harness, "completed_per_arm": completed,
           "new_environment_class": env_cells}
    pause = (len(recs) < expected or faults > 5 or harness > 5 or any(v == 0 for v in completed.values())
             or bool(env_cells))
    out["decision"] = "PAUSE" if pause else "CONTINUE"
    (root / "gate.json").write_text(json.dumps(out, indent=1))
    print(json.dumps(out), flush=True)
    return 4 if pause else 0


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("cmd", choices=["plan", "identity", "run", "gate"])
    ap.add_argument("kind", nargs="?", choices=list(LABELS), default="60")
    a = ap.parse_args()
    if a.cmd == "identity":
        print(json.dumps(identity(), indent=1))
    elif a.cmd == "plan":
        sp = specs(a.kind)
        print(len(sp), "cells")
        for s in sp[:12]:
            print(s["did"], s["fold"], s["system"], s["budget"], s["time_limit"], s["stratum"])
    elif a.cmd == "gate":
        return gate(a.kind)
    else:
        run(a.kind)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
