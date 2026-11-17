"""RESEARCH_ONLY budget_fill_v1 runner (registration docs/research/budget_fill_v1_registration.md).

Owner request 2026-11-17: the app's engine should use the time it is given, but ship only if that is better (the
cpu_screen keep rule). C0 = frozen V5.7.1 (final_eval_options.json); CF = the same options plus P1 budget filling
(fill_budget, fill_end 0.85, fill_max_repeats 20) and focus off, run through the engine's best_cpu arm.

    python3.14 -m tools.research.budget_fill_run options    # writes docs/research/budget_fill_v1_options.json
    python3.14 -m tools.research.budget_fill_run plan       # units, lanes, cell order; runs nothing
    python3.14 -m tools.research.budget_fill_run register   # code identity record (once, clean tree)
    python3.14 -m tools.research.budget_fill_run launch     # the start gate, then the 3 lane units
    python3.14 -m tools.research.budget_fill_run lane N     # runs lane N (0, 1, 2); started by launch
    python3.14 -m tools.research.budget_fill_run decide     # the registered rule -> budget_fill_v1_result.json

Cells, lanes, gates, cap, kill record and the swap retry are cpu_screen_v1's (tools/research/cpu_screen_run.py),
on the 58 corpus_v1 design tables, fold 0, as its stage B1.
"""
from __future__ import annotations

import argparse
import json
import shutil
import subprocess
import sys
import time
from pathlib import Path

import numpy as np

from tools.research import final_eval as fe

LABEL = "budget_fill_v1"
ROOT = fe.REPO / "artifacts" / "research_runs" / LABEL
DOCS = fe.REPO / "docs" / "research"
OPTIONS_FILE = DOCS / "budget_fill_v1_options.json"
CODE_RECORD = DOCS / "budget_fill_v1_code.json"
RESULT_FILE = DOCS / "budget_fill_v1_result.json"
ORDER_SEED = 20261117
LANES = [[1, 5], [2, 6], [3, 7]]
CAP_MB = 3584
WALL_S = 1800
START_GATE_GIB = 10.5
CELL_GATE_GIB = CAP_MB / 1024 + 1.0
MIN_DISK_GB = 15.0
SWAP_OUT_MAX_PAGES = 256
CODE_DIRS = ("backend", "tools")
ARMS = {"C0": "vixana_core_v5_7_1", "CF": "vixana_fill_cpu"}
FILL_LEVERS = {"fill_budget": True, "fill_end": 0.85, "fill_max_repeats": 20, "focus": False}


def options() -> None:
    """C0 exactly as in final_eval_options.json; CF = the engine's best_cpu preset (equal to C0's block) with
    FILL_LEVERS on both routes. Written once; a different existing file is an error."""
    import copy
    from backend.vixana_engine.presets import PRESETS
    final = json.loads(fe.OPTIONS.read_text())
    cf = copy.deepcopy(PRESETS["best_cpu"])
    for route in ("classification", "regression"):
        cf["core_v5_7"][route] = {**cf["core_v5_7"][route], **FILL_LEVERS}
    out = {"_design": "budget_fill_v1: C0 = final_eval_options.json vixana_core_v5_7_1; CF = engine preset best_cpu + "
                      "P1 budget filling and focus off (FILL_LEVERS in tools/research/budget_fill_run.py)",
           "framework_budget": final["framework_budget"], ARMS["C0"]: final[ARMS["C0"]], ARMS["CF"]: cf}
    if OPTIONS_FILE.exists() and json.loads(OPTIONS_FILE.read_text()) != out:
        raise SystemExit(f"{OPTIONS_FILE} exists and differs")
    OPTIONS_FILE.write_text(json.dumps(out, indent=1))
    print(OPTIONS_FILE)


def _band(n: int) -> str:
    return "S" if n < 1000 else "M" if n < 10000 else "L"


def units() -> list[list[dict]]:
    """Per lane, its units in run order; each unit = the 2 cell specs in run order: the 58 corpus_v1 design tables,
    fold 0 (cpu_screen_v1 stage B1's set)."""
    from tools.research import stacking_cycle
    us = [("D", t, 0) for t in stacking_cycle.design_tasks()]
    rng = np.random.default_rng(ORDER_SEED)
    order = rng.permutation(len(us)).tolist()
    lanes: list[list[dict]] = [[] for _ in LANES]
    for i, ui in enumerate(order):
        part, r, f = us[ui]
        cand = rng.permutation(list(ARMS)).tolist()
        lane = i % len(LANES)
        base = {"fold": f, "budget": 300, "memory_mb": CAP_MB, "time_limit": WALL_S, "cap_gib": CAP_MB / 1024,
                "options_file": str(OPTIONS_FILE), "bundle_extra": {}, "cpu_set": LANES[lane], "lane": lane,
                "part": part, "unit": f"{part}:{r['did']}:{f}"}
        if part == "F":
            base.update({"kind": "v2", "did": r["did"], "stratum": r["stratum"], "row": r})
        else:
            base.update({"kind": "corpus", "did": r["did"], "stratum": _band(r["n"]), "dspec": r["dspec"]})
        lanes[lane].append([{**base, "system": ARMS[k], "candidate": k} for k in cand])
    return lanes


def _git(*a: str) -> str:
    return subprocess.run(["git", *a], cwd=fe.REPO, capture_output=True, text=True, check=True).stdout.strip()


def code_identity() -> dict:
    return {"head": _git("rev-parse", "HEAD"), "trees": {d: _git("rev-parse", f"HEAD:{d}") for d in CODE_DIRS},
            "dirty": bool(_git("status", "--porcelain", "--", *CODE_DIRS))}


def register() -> None:
    if CODE_RECORD.exists():
        raise SystemExit(f"{CODE_RECORD} exists")
    ident = code_identity()
    if ident["dirty"]:
        raise SystemExit("backend/ or tools/ has uncommitted changes")
    if not OPTIONS_FILE.exists():
        raise SystemExit("write the options first")
    import hashlib
    reg_doc = DOCS / "budget_fill_v1_registration.md"
    rec = {**ident, "registered": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
           "options_sha256": hashlib.sha256(OPTIONS_FILE.read_bytes()).hexdigest(),
           "registration_sha256": hashlib.sha256(reg_doc.read_bytes()).hexdigest(),
           "rule": "every budget_fill_v1 cell runs on these backend/ and tools/ trees, clean"}
    CODE_RECORD.write_text(json.dumps(rec, indent=1))
    print(json.dumps(rec))


def _avail_gib() -> float:
    return fe._meminfo()["mem_available_kb"] / 1024 / 1024


LAUNCH_FILE = ROOT / "launch.json"


def _vm_oom_kill() -> int:
    for line in Path("/proc/vmstat").read_text().splitlines():
        if line.startswith("oom_kill "):
            return int(line.split()[1])
    return -1


def _global_ooms(since: str) -> list[str]:
    """Kernel OOM kills that were not cgroup-limited (a global OOM, which can take a desktop process)."""
    out = subprocess.run(["journalctl", "-k", "--no-pager", "-o", "short-iso", "--since", since],
                         capture_output=True, text=True).stdout
    return [l for l in out.splitlines() if "oom-kill:" in l and "constraint=CONSTRAINT_NONE" in l]


def _power_bad(ps: dict) -> str:
    if ps.get("ac_online") != "1":
        return "not on AC"
    if "powersave" in (ps.get("tuned") or "") or "power-saver" in (ps.get("platform_profile") or "") \
            or ps.get("platform_profile") == "low-power":
        return "powersave profile"
    return ""


def launch() -> None:
    """The one start-gate check, then the three lanes start together (as cpu_screen_v1)."""
    waited = 0
    while _avail_gib() < START_GATE_GIB:
        if waited % 600 == 0:
            print(f"{time.strftime('%H:%M')} launch waits: {_avail_gib():.1f} GiB available (needs {START_GATE_GIB:.0f})",
                  flush=True)
        time.sleep(15)
        waited += 15
    ROOT.mkdir(parents=True, exist_ok=True)
    LAUNCH_FILE.write_text(json.dumps({"launched": time.strftime("%Y-%m-%d %H:%M:%S"), "avail_gib": _avail_gib(),
                                       "vm_oom_kill": _vm_oom_kill(), "waited_seconds": waited}))
    for n in range(len(LANES)):
        log = ROOT.parent / f"{LABEL}_lane{n}.log"
        subprocess.run(["systemd-run", "--user", f"--unit=vixana-budget-fill-lane{n}", f"--working-directory={fe.REPO}",
                        "-E", f"PYTHONPATH={fe.REPO}", "-p", f"StandardOutput=append:{log}",
                        "-p", f"StandardError=append:{log}", sys.executable, "-m", "tools.research.budget_fill_run",
                        "lane", str(n)], check=True)
    print(f"{time.strftime('%H:%M')} launched 3 lanes at {_avail_gib():.1f} GiB available", flush=True)


def _stop_all(reason: str) -> None:
    print(f"{time.strftime('%H:%M')} STOP ALL LANES: {reason}", flush=True)
    (ROOT / "STOPPED.txt").write_text(f"{time.strftime('%Y-%m-%d %H:%M:%S')} {reason}\n")
    for n in range(len(LANES)):
        subprocess.run(["systemctl", "--user", "stop", "--no-block", f"vixana-budget-fill-lane{n}"], capture_output=True)


def lane(n: int) -> None:
    reg = json.loads(CODE_RECORD.read_text())
    env_root, ident_root = ROOT / "cell_env", ROOT / "code_identity"
    env_root.mkdir(parents=True, exist_ok=True)
    ident_root.mkdir(parents=True, exist_ok=True)
    for cells in units()[n]:
        for spec in cells:
            spec = {**spec, "label": LABEL, "min_disk_gb": MIN_DISK_GB}
            name = f"dev_{spec['did']}_fold{spec['fold']}__{spec['system']}.json"
            if (env_root / name).exists():
                continue
            ident = code_identity()
            if ident["dirty"] or ident["trees"] != reg["trees"]:
                print(f"{time.strftime('%H:%M')} STOP lane {n}: code identity differs: {ident}", flush=True)
                raise SystemExit(4)
            launched = json.loads(LAUNCH_FILE.read_text())["launched"]
            g = _global_ooms(launched)
            if g:
                _stop_all(f"global OOM kill since launch: {g[-1][:200]}")
                raise SystemExit(5)
            gate = CELL_GATE_GIB  # reviewer fix 1: the 11 GiB check is the launcher's only
            waited = 0
            while True:
                power = fe._power_state(spec["cpu_set"])
                why = _power_bad(power)
                if _avail_gib() >= gate and shutil.disk_usage(fe.REPO).free >= MIN_DISK_GB * 1e9 and not why:
                    break
                if waited % 600 == 0:
                    print(f"{time.strftime('%H:%M')} lane {n} waits: {_avail_gib():.1f} GiB available (gate {gate:.1f}), "
                          f"disk {shutil.disk_usage(fe.REPO).free / 1e9:.0f} GB, power {why or 'ok'}", flush=True)
                time.sleep(30)
                waited += 30
            (ident_root / name).write_text(json.dumps({**ident, "started": time.strftime("%Y-%m-%dT%H:%M:%S%z")}))
            attempts = []
            for attempt in (1, 2):
                fe._release_parent_memory()
                import threading
                samples, stop = [], threading.Event()

                def sample() -> None:
                    while not stop.is_set():
                        samples.append(_avail_gib())
                        stop.wait(2)
                th = threading.Thread(target=sample, daemon=True)
                vm0 = _vm_oom_kill()
                th.start()
                try:
                    got = fe._one_cell(spec)
                finally:
                    stop.set()
                    th.join()
                vm1 = _vm_oom_kill()
                rec, start, end = got["receipt"], got["start"], got["end"]
                swapped = end.get("pswpout", 0) - start.get("pswpout", 0)
                kill = rec.get("cgroup_kill_record") or {}
                cap_kill = bool(kill.get("oom_kill", 0) >= 1 and rec["status"] != "PASS")
                valid = swapped <= SWAP_OUT_MAX_PAGES
                attempts.append({"attempt": attempt, "pswpout_delta": swapped, "valid": valid, "status": rec["status"],
                                 "cap_kill": cap_kill, "oom_kill_scored": bool(kill.get("oom_kill", 0) >= 1 and rec["status"] == "PASS"),
                                 "kill_record": kill, "waited_seconds": waited,
                                 "wall_seconds": rec["resources"]["wall_seconds"], "power_at_start": power,
                                 "vm_oom_kill_before": vm0, "vm_oom_kill_after": vm1,
                                 "min_mem_available_gib": round(min(samples), 2) if samples else None})
                if valid:
                    break
            final = attempts[-1]
            verdict = "cap-limited" if final["cap_kill"] else ("valid" if final["valid"] else "invalid-swap")
            (env_root / name).write_text(json.dumps({"spec": {k: v for k, v in spec.items() if k != "row"},
                                                     "attempts": attempts, "verdict": verdict,
                                                     "status": final["status"]}, indent=1, default=str))
            print(f"{time.strftime('%H:%M')} lane {n} {spec['unit']} {spec['candidate']}: {final['status']} {verdict} "
                  f"{final['wall_seconds']:.0f}s", flush=True)
    print(f"{time.strftime('%H:%M')} lane {n} done", flush=True)


def plan() -> None:
    ls = units()
    for i, l in enumerate(ls):
        print(f"lane {i} cpus {LANES[i]}: {len(l)} units, {sum(len(u) for u in l)} cells; first: "
              + ", ".join(u[0]["unit"] + "[" + "/".join(c["candidate"] for c in u) + "]" for u in l[:3]))
    print("total cells", sum(len(u) for l in ls for u in l))



def decide() -> dict:
    """The registered rule (budget_fill_v1_registration.md §4). Per task (fold 0): a failed or over-1.2x-budget CF cell
    takes C0's score worsened by 10% (and the reverse); a cap-limited unit is removed for both. Relative gain vs C0
    (positive = CF better). Keep: median > 0, wins >= 2 x losses, no task below -1% (-3% under 1,000 rows), 0 CF
    failures, median >= 0 within classification, regression and M+L (groups under 5 tasks: untested). Ship also needs
    CF's wall time median <= 1.05 x budget and max <= 1.2 x budget."""
    from tools.research import stacking_cycle
    budget = json.loads(OPTIONS_FILE.read_text())["framework_budget"]
    rows, fails, limited, unfinished = [], {"C0": 0, "CF": 0}, [], []
    walls = {"C0": [], "CF": []}
    for t in stacking_cycle.design_tasks():
        did, hi = t["did"], t["dspec"][0] == "roc_auc"
        got, vs = {}, {}
        for k, system in ARMS.items():
            c = fe._cell(ROOT, did, 0, system)
            env = ROOT / "cell_env" / f"dev_{did}_fold0__{system}.json"
            verdict = json.loads(env.read_text())["verdict"] if env.exists() else None
            p = ROOT / f"dev_{did}" / "fold0" / system / "receipt.json"
            w = ((json.loads(p.read_text()).get("resources") or {}).get("wall_seconds")) if p.exists() else None
            if w is not None:
                walls[k].append(w)
            vs[k] = verdict
            got[k] = None if c is None else c[0]
            if got[k] is not None and w is not None and w > 1.2 * budget:
                got[k] = None
        if None in vs.values():
            unfinished.append(did)
            continue
        if "cap-limited" in vs.values():
            limited.append(did)
            continue
        x, y = got["CF"], got["C0"]
        if x is None and y is None:
            continue
        if x is None:
            fails["CF"] += 1
            x = y * (0.9 if hi else 1.1)
        if y is None:
            fails["C0"] += 1
            y = x * (0.9 if hi else 1.1)
        d = ((x - y) / abs(y) if hi else (y - x) / abs(y)) if y else 0.0
        rows.append({"did": did, "name": t["name"], "n": t["n"], "metric": t["dspec"][0],
                     "type": stacking_cycle._ttype(t["group"]), "band": _band(t["n"]), "CF": x, "C0": y, "gain": d})
    g = np.asarray([r["gain"] for r in rows])
    won, lost = int((g > 1e-12).sum()), int((g < -1e-12).sum())
    worst_ok = all(r["gain"] >= (-0.03 if r["n"] < 1000 else -0.01) for r in rows)

    def group(sel):
        v = [r["gain"] for r in rows if sel(r)]
        return {"tasks": len(v), "median": float(np.median(v)) if v else None,
                "tested": len(v) >= 5, "ok": (len(v) < 5) or float(np.median(v)) >= 0}
    groups = {"classification": group(lambda r: r["type"] != "regression"),
              "regression": group(lambda r: r["type"] == "regression"),
              "M+L": group(lambda r: r["band"] in ("M", "L"))}
    med = float(np.median(g)) if len(g) else float("nan")
    keep = bool(len(g)) and med > 0 and won >= 2 * lost and worst_ok and fails["CF"] == 0 and \
        all(v["ok"] for v in groups.values())
    wf = walls["CF"]
    time_ok = bool(wf) and float(np.median(wf)) <= 1.05 * budget and max(wf) <= 1.2 * budget
    out = {"label": LABEL, "budget_s": budget, "tasks": len(rows), "won": won, "lost": lost,
           "tied": len(rows) - won - lost, "median_gain": med, "mean_gain": float(np.mean(g)) if len(g) else None,
           "worst": min(rows, key=lambda r: r["gain"]) if rows else None, "worst_ok": worst_ok, "failures": fails,
           "groups": groups, "cap_limited": limited, "unfinished": unfinished,
           "wall_CF": {"median": float(np.median(wf)) if wf else None, "max": max(wf) if wf else None},
           "wall_C0": {"median": float(np.median(walls["C0"])) if walls["C0"] else None},
           "keep": keep, "time_ok": time_ok, "ship": keep and time_ok and not unfinished, "rows": rows}
    RESULT_FILE.write_text(json.dumps(out, indent=1))
    print(json.dumps({k: v for k, v in out.items() if k != "rows"}, indent=1))
    return out

if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("cmd", choices=["options", "plan", "register", "launch", "lane", "decide"])
    ap.add_argument("n", nargs="?", type=int)
    a = ap.parse_args()
    if a.cmd == "lane":
        lane(a.n)
    else:
        {"options": options, "plan": plan, "register": register, "launch": launch, "decide": decide}[a.cmd]()
    sys.exit(0)
