"""RESEARCH_ONLY cpu_screen_v1 runner (registration docs/research/cpu_screen_v1_registration.md).

    python3.14 -m tools.research.cpu_screen_run options    # writes docs/research/cpu_screen_v1_options.json
    python3.14 -m tools.research.cpu_screen_run plan       # units, lanes, cell order; runs nothing
    python3.14 -m tools.research.cpu_screen_run register   # code identity record (once, clean tree)
    python3.14 -m tools.research.cpu_screen_run launch     # the only 11 GiB check; then starts the 3 lane units
    python3.14 -m tools.research.cpu_screen_run lane N     # runs lane N (0, 1, 2); started by launch

Unit = (task, fold). Units are permuted with seed 20261114 and dealt to the 3 lanes round-robin; within a unit the four
candidates run back to back in a seeded order on the unit's lane. Reviewer fixes (2026-11-14): ``launch`` is the only
11 GiB check; inside a lane every cell, the first included, waits for >= cap + 1 GiB available and disk >= 15 GB, and
for AC power with no powersave profile (power state recorded per cell, no retry rule). Per cell: cgroup cap 3.5 GiB
with OOMPolicy=continue and the kill record, code identity check, receipt, one validity retry on swap-out (as v2),
/proc/vmstat oom_kill and the minimum MemAvailable (2 s samples) recorded; a global OOM kill (kernel
``constraint=CONSTRAINT_NONE``) since launch stops all three lanes.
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

from tools.research import cpu_screen
from tools.research import final_eval as fe

LABEL = "cpu_screen_v1"
ROOT = fe.REPO / "artifacts" / "research_runs" / LABEL
DOCS = fe.REPO / "docs" / "research"
CANDIDATES = DOCS / "cpu_screen_v1_candidates.json"
OPTIONS_FILE = DOCS / "cpu_screen_v1_options.json"
CODE_RECORD = DOCS / "cpu_screen_v1_code.json"
ORDER_SEED = 20261114
LANES = [[1, 5], [2, 6], [3, 7]]
CAP_MB = 3584
WALL_S = 1800
START_GATE_GIB = 10.5  # owner amendment 2026-11-14 (registration §8)
CELL_GATE_GIB = CAP_MB / 1024 + 1.0
MIN_DISK_GB = 15.0
SWAP_OUT_MAX_PAGES = 256
CODE_DIRS = ("backend", "tools")
ARMS = {"C0": "vixana_core_v5_7_1", "C1": "vixana_core_v5_7_5", "C2": "vixana_core_v5_8", "C3k": "vixana_core_v5_7_1k"}


def options() -> None:
    c = json.loads(CANDIDATES.read_text())["candidates"]
    out = {"_source": f"{CANDIDATES.name} (frozen candidates)", "framework_budget": 300,
           **{ARMS[k]: c[k]["options"] for k in ARMS}}
    if OPTIONS_FILE.exists() and json.loads(OPTIONS_FILE.read_text()) != out:
        raise SystemExit(f"{OPTIONS_FILE} exists and differs")
    OPTIONS_FILE.write_text(json.dumps(out, indent=1))
    print(OPTIONS_FILE)


def _band(n: int) -> str:
    return "S" if n < 1000 else "M" if n < 10000 else "L"


def units() -> list[list[dict]]:
    """Per lane, its units in run order; each unit = the 4 cell specs in run order. Stage B1 (Amendment A as ruled):
    the 58 corpus_v1 design tables, fold 0."""
    from tools.research import stacking_cycle
    # Stage B1 (reviewer ruling 2026-11-14): all 58 design tables, fold 0. B2 (C* vs C0 only) is built separately.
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
    rec = {**ident, "registered": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
           "options_sha256": hashlib.sha256(OPTIONS_FILE.read_bytes()).hexdigest(),
           "candidates_sha256": hashlib.sha256(CANDIDATES.read_bytes()).hexdigest(),
           "manifest_sha256": cpu_screen.v2.seal(cpu_screen.MANIFEST),
           "fill_sha256": cpu_screen.v2.seal(cpu_screen.FILL_MANIFEST) if cpu_screen.FILL_MANIFEST.exists() else None,
           "rule": "every cpu_screen_v1 cell runs on these backend/ and tools/ trees, clean"}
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
    """Registration §3 (reviewer fix 1): the one 11 GiB check, then the three lanes start together."""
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
        subprocess.run(["systemd-run", "--user", f"--unit=vixana-cpu-screen-lane{n}", f"--working-directory={fe.REPO}",
                        "-E", f"PYTHONPATH={fe.REPO}", "-p", f"StandardOutput=append:{log}",
                        "-p", f"StandardError=append:{log}", sys.executable, "-m", "tools.research.cpu_screen_run",
                        "lane", str(n)], check=True)
    print(f"{time.strftime('%H:%M')} launched 3 lanes at {_avail_gib():.1f} GiB available", flush=True)


def _stop_all(reason: str) -> None:
    print(f"{time.strftime('%H:%M')} STOP ALL LANES: {reason}", flush=True)
    (ROOT / "STOPPED.txt").write_text(f"{time.strftime('%Y-%m-%d %H:%M:%S')} {reason}\n")
    for n in range(len(LANES)):
        subprocess.run(["systemctl", "--user", "stop", "--no-block", f"vixana-cpu-screen-lane{n}"], capture_output=True)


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


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("cmd", choices=["options", "plan", "register", "launch", "lane"])
    ap.add_argument("n", nargs="?", type=int)
    a = ap.parse_args()
    if a.cmd == "lane":
        lane(a.n)
    else:
        {"options": options, "plan": plan, "register": register, "launch": launch}[a.cmd]()
    sys.exit(0)
