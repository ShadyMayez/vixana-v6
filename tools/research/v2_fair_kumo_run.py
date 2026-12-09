"""RESEARCH_ONLY amendment kumo_v1 to v2_fair_v1 (docs/research/v2_fair_v1_kumo_amendment.md; owner 2026-12-04 and
2026-12-08 "Run it before D0").

Reruns ONLY the Kumo-Tabular-alone cells of v2_fair_v1 that produced no valid prediction (failed or
machine-memory-limited), with ``fm_stepdown: "process"`` (tools/research/fm_only.py): each attempt in a fresh process,
every CUDA out-of-memory class halves the context, and a cell-memory watchdog at 85% of the cap halves it too. Same
tables, folds, seeds, arms, caps, budget, wall limit and validity rules as v2_fair_v1; results go to a separate label,
v2_fair_v1_kumo, and the original cells stay as they are.

Controls first (reviewer, amendment §7 item 2): 10 cells that were valid in v2_fair_v1, 5 per arm, chosen by sha256, are
rerun with the option on into label v2_fair_v1_kumo_control. Each must reproduce its original prediction to a largest
absolute difference of at most 1e-6 (0 expected); if any does not, the run stops before the first rerun cell and nothing
of this amendment is used.

    python3.14 -m tools.research.v2_fair_kumo_run plan     # lists the controls and the cells, from the v2_fair_v1 records
    python3.14 -m tools.research.v2_fair_kumo_run run
"""

from __future__ import annotations

import argparse
import hashlib
import json
import time

import numpy as np

from tools.research import final_eval as fe
from tools.research import v2_fair_run as vf

LABEL, CONTROL_LABEL = "v2_fair_v1_kumo", "v2_fair_v1_kumo_control"
CONTROLS_PER_ARM, CONTROL_TOL = 5, 1e-6
ARMS = ("kumo_only", "kumo_only@full")
SOURCE = fe.REPO / "artifacts" / "research_runs" / vf.LABEL
EXTRA = {"fm_stepdown": "process"}


def _ok(did: int, f: int, arm: str) -> bool:
    env = SOURCE / "cell_env" / f"dev_{did}_fold{f}__{arm}.json"
    rec = SOURCE / f"dev_{did}" / f"fold{f}" / arm / "receipt.json"
    if not env.exists():
        raise SystemExit(f"missing v2_fair_v1 record {env.name}")
    j = json.loads(env.read_text())
    r = json.loads(rec.read_text()) if rec.exists() else {}
    return j["verdict"] == "valid" and r.get("status") == "PASS"


def specs() -> list[dict]:
    out = []
    for r in vf._rows([0, 1, 2, 3, 4]):
        for f in range(5):
            for arm in ARMS:
                if not _ok(r["did"], f, arm):
                    out.append(vf._spec(r, f, arm, extra=EXTRA))
    return out


def controls() -> list[dict]:
    out = []
    for arm in ARMS:
        valid = [(r, f) for r in vf._rows([0, 1, 2, 3, 4]) for f in range(5) if _ok(r["did"], f, arm)]
        valid.sort(key=lambda x: hashlib.sha256(f"kumo_v1_control:{x[0]['did']}:{x[1]}:{arm}".encode()).hexdigest())
        out += [vf._spec(r, f, arm, extra=EXTRA) for r, f in valid[:CONTROLS_PER_ARM]]
    return out


def _predictions(root, spec: dict) -> np.ndarray | None:
    path = root / f"dev_{spec['did']}" / f"fold{spec['fold']}" / spec["system"] / "child_output.json"
    if not path.exists():
        return None
    pred = json.loads(path.read_text()).get("predictions")
    return None if pred is None else np.asarray(pred, dtype=float)


def check_controls() -> list[dict]:
    rows = []
    for spec in controls():
        a = _predictions(SOURCE, spec)
        b = _predictions(fe.REPO / "artifacts" / "research_runs" / CONTROL_LABEL, spec)
        diff = None if a is None or b is None or a.shape != b.shape else float(np.abs(a - b).max())
        rows.append({"did": spec["did"], "fold": spec["fold"], "system": spec["system"], "max_abs_diff": diff,
                     "pass": diff is not None and diff <= CONTROL_TOL})
    return rows


def _run_label(specs_: list[dict], label: str, ident: dict) -> None:
    for spec in specs_:
        root = fe.REPO / "artifacts" / "research_runs" / label
        name = f"dev_{spec['did']}_fold{spec['fold']}__{spec['system']}.json"
        if (root / "cell_env" / name).exists():
            continue
        now = vf.identity()
        if now["head"] != ident["head"] or now["dirty"]:
            raise SystemExit(f"code changed during the run: {now}")
        (root / "code_identity").mkdir(parents=True, exist_ok=True)
        (root / "code_identity" / name).write_text(json.dumps({**now, "amendment": "kumo_v1",
                                                                 "started": time.strftime("%Y-%m-%dT%H:%M:%S%z")}))
        fe.run_cells([spec], label)


def run() -> None:
    ident = vf.identity()
    vf._check(ident)
    _run_label(controls(), CONTROL_LABEL, ident)
    result = check_controls()
    out = fe.REPO / "artifacts" / "research_runs" / CONTROL_LABEL / "controls.json"
    out.write_text(json.dumps({"tolerance": CONTROL_TOL, "rows": result}, indent=1))
    for r in result:
        print("control", r, flush=True)
    if not all(r["pass"] for r in result):
        raise SystemExit("a control did not reproduce its v2_fair_v1 prediction: amendment kumo_v1 stops, nothing is used")
    _run_label(specs(), LABEL, ident)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("cmd", choices=["plan", "run"])
    a = ap.parse_args()
    if a.cmd == "plan":
        for x in controls():
            print("control", x["did"], x["fold"], x["system"], x["memory_mb"], x["bundle_extra"])
        s = specs()
        for x in s:
            print(x["did"], x["fold"], x["system"], x["memory_mb"], x["bundle_extra"])
        print(len(s), "cells")
    else:
        run()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
