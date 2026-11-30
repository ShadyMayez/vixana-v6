"""cpu_screen_v1 B1b (post-hoc, outside the ranking; registration docs/research/cpu_screen_v1_b1b_registration.md).

C0 (V5.7.1) and C3k (V5.7.1 + Kumo small CPU lane) on the 9 units where only C3k was cap-killed in B1, fold 0, both
serial on CPUs (1,5), 6 GiB cap, OOMPolicy=continue with the kill record, seeded C0/C3k order per unit. Gate before
each cell: >= 7 GiB available (cap + 1), >= 15 GB disk, AC power and no powersave profile, no cpu_screen lane active.
Code identity per cell against docs/research/cpu_screen_v1_b1b_code.json. One validity retry on swap-out (as v2).

    python3.14 -m tools.research.b1b_run plan | register | run
"""

from __future__ import annotations

import argparse
import hashlib
import json
import shutil
import subprocess
import threading
import time

import numpy as np

from tools.research import cpu_screen_run as cs
from tools.research import final_eval as fe
from tools.research import stacking_cycle

LABEL = "cpu_screen_v1_b1b"
ROOT = fe.REPO / "artifacts" / "research_runs" / LABEL
CODE_RECORD = fe.REPO / "docs" / "research" / "cpu_screen_v1_b1b_code.json"
DIDS = [6, 12, 300, 1468, 1485, 4534, 40499, 46960, 46962]
ORDER_SEED = 20261116
CPU_SET = [1, 5]
CAP_MB = 6144
GATE_GIB = CAP_MB / 1024 + 1.0
ARMS = {"C0": "vixana_core_v5_7_1", "C3k": "vixana_core_v5_7_1k"}


def cells() -> list[dict]:
    ts = {t["did"]: t for t in stacking_cycle.design_tasks()}
    rng = np.random.default_rng(ORDER_SEED)
    out = []
    for did in DIDS:
        for c in rng.permutation(list(ARMS)).tolist():
            out.append({"label": LABEL, "kind": "corpus", "did": did, "fold": 0, "dspec": ts[did]["dspec"],
                        "stratum": cs._band(ts[did]["n"]), "system": ARMS[c], "candidate": c, "unit": f"D:{did}:0",
                        "budget": 300, "memory_mb": CAP_MB, "time_limit": cs.WALL_S, "cap_gib": CAP_MB / 1024,
                        "options_file": str(cs.OPTIONS_FILE), "bundle_extra": {}, "cpu_set": CPU_SET,
                        "kill_record": True, "oom_policy": "continue", "min_disk_gb": cs.MIN_DISK_GB})
    return out


def register() -> None:
    if CODE_RECORD.exists():
        raise SystemExit(f"{CODE_RECORD} exists")
    ident = cs.code_identity()
    if ident["dirty"]:
        raise SystemExit("backend/ or tools/ has uncommitted changes")
    rec = {**ident, "registered": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
           "options_sha256": hashlib.sha256(cs.OPTIONS_FILE.read_bytes()).hexdigest(),
           "order": [f"{c['did']}:{c['candidate']}" for c in cells()],
           "rule": "every B1b cell runs on these backend/ and tools/ trees, clean"}
    CODE_RECORD.write_text(json.dumps(rec, indent=1))
    print(json.dumps(rec))


def _lanes_active() -> bool:
    r = subprocess.run(["systemctl", "--user", "list-units", "--state=active", "--no-legend", "vixana-cpu-screen-lane*"],
                       capture_output=True, text=True).stdout
    return bool(r.strip())


def run() -> None:
    reg = json.loads(CODE_RECORD.read_text())
    env_root, ident_root = ROOT / "cell_env", ROOT / "code_identity"
    env_root.mkdir(parents=True, exist_ok=True)
    ident_root.mkdir(parents=True, exist_ok=True)
    for spec in cells():
        name = f"dev_{spec['did']}_fold0__{spec['system']}.json"
        if (env_root / name).exists():
            continue
        ident = cs.code_identity()
        if ident["dirty"] or ident["trees"] != reg["trees"]:
            print(f"{time.strftime('%H:%M')} STOP: code identity differs: {ident}", flush=True)
            raise SystemExit(4)
        waited = 0
        while True:
            power = fe._power_state(CPU_SET)
            why = cs._power_bad(power) or ("cpu_screen lane active" if _lanes_active() else "")
            if cs._avail_gib() >= GATE_GIB and shutil.disk_usage(fe.REPO).free >= cs.MIN_DISK_GB * 1e9 and not why:
                break
            if waited % 600 == 0:
                print(f"{time.strftime('%H:%M')} waits: {cs._avail_gib():.1f} GiB available (gate {GATE_GIB:.1f}), "
                      f"{why or 'ok'}", flush=True)
            time.sleep(30)
            waited += 30
        (ident_root / name).write_text(json.dumps({**ident, "started": time.strftime("%Y-%m-%dT%H:%M:%S%z")}))
        attempts = []
        for attempt in (1, 2):
            fe._release_parent_memory()
            samples, stop = [], threading.Event()

            def sample() -> None:
                while not stop.is_set():
                    samples.append(cs._avail_gib())
                    stop.wait(2)
            th = threading.Thread(target=sample, daemon=True)
            vm0 = cs._vm_oom_kill()
            th.start()
            try:
                got = fe._one_cell(spec)
            finally:
                stop.set()
                th.join()
            vm1 = cs._vm_oom_kill()
            rec, start, end = got["receipt"], got["start"], got["end"]
            swapped = end.get("pswpout", 0) - start.get("pswpout", 0)
            kill = rec.get("cgroup_kill_record") or {}
            valid = swapped <= cs.SWAP_OUT_MAX_PAGES
            attempts.append({"attempt": attempt, "pswpout_delta": swapped, "valid": valid, "status": rec["status"],
                             "oom_kill": int(kill.get("oom_kill", 0)), "kill_record": kill,
                             "journal_kill": rec.get("journal_kill"), "waited_seconds": waited,
                             "wall_seconds": rec["resources"]["wall_seconds"], "power_at_start": power,
                             "vm_oom_kill_before": vm0, "vm_oom_kill_after": vm1,
                             "min_mem_available_gib": round(min(samples), 2) if samples else None})
            if valid:
                break
        final = attempts[-1]
        verdict = "valid" if final["valid"] else "invalid-swap"
        (env_root / name).write_text(json.dumps({"spec": spec, "attempts": attempts, "verdict": verdict,
                                                 "status": final["status"]}, indent=1, default=str))
        print(f"{time.strftime('%H:%M')} {spec['unit']} {spec['candidate']}: {final['status']} {verdict} "
              f"oom_kill {final['oom_kill']} {final['wall_seconds']:.0f}s", flush=True)
    print(f"{time.strftime('%H:%M')} B1b done", flush=True)


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("cmd", choices=["plan", "register", "run"])
    a = ap.parse_args()
    if a.cmd == "plan":
        for c in cells():
            print(c["unit"], c["candidate"], c["stratum"])
    else:
        {"register": register, "run": run}[a.cmd]()
