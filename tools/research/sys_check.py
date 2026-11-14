"""RESEARCH_ONLY system-level checks of the pre-XL fixes (``docs/research/pre_xl_fix_plan.md``, step 2): the new
version vs the prior version, same seeds, 300 s, 2 CPUs, on the dev + fresh tables where the fix fires (the screen
table lists written into the plan).

- ``screen`` set: fold 0 of the dev suite's seeded 5-fold split, full training part (T11 and T9 tables);
- ``gen_v2`` set: the small_dev protocol (seeded 5-fold, folds 0-1, training cut to 250 and 800 rows, test whole).

    python3 -m tools.research.sys_check run --set screen --systems vixana_core_v5_7_1 vixana_core_v5_8@et --part 0/3
    python3 -m tools.research.sys_check report --set screen --new vixana_core_v5_8@et --tables t11
"""

from __future__ import annotations

import argparse
from pathlib import Path
import json

import numpy as np

from tools.research.datasets import REPO
from tools.research.dev_suite import DEV_DATASETS, folds, run

LABEL = "pre_xl_sys_check"
OPTIONS = REPO / "docs" / "research" / "vs_autogluon_recheck_options.json"
# gen_v1 46266, 47247 and 42164 were removed on 11-04 (reviewer ruling): copies of seen tables under gen_v1's own
# pre-registered family rule (strengthened check, gen_suite._copy_of).
INVALID = {"gen:46266", "gen:47247", "gen:42164", "gen:41938", "gen:47284", "gen:564"}  # 41938: copy_audit_v2 (shares 145 columns with 43071)
TABLES = {  # pre_xl_fix_plan.md, screen lists (fixed when the screens started)
    "t11": "dev:44957 dev:44959 dev:46931 dev:44964 dev:44979 gen:46131 gen:46726 gen:46663 gen:46266 gen:41938 "
           "gen:46731 gen:564 gen:503 gen:47284 gen:46168 gen:46946 gen:46747 gen:46735 gen:43359 gen:41022 "
           "gen:43462 gen:47247 gen:42164 gen:42495 gen:46748 gen:47345 gen:46613",
    "t9": "dev:1464 dev:1067 dev:1489 dev:23 dev:188 dev:1497 dev:44957 dev:44959 dev:46931 dev:44979 gen:46131 "
          "gen:46726 gen:46663 gen:46731 gen:564 gen:503 gen:46168 gen:46946 gen:46747 gen:42530 gen:46735 gen:43359 "
          "gen:43607 gen:41022 gen:43462 gen:47247 gen:42164 gen:42495 gen:46748 gen:47345 gen:46758",
}


def _specs(names: list[str]) -> tuple[list[int], dict]:
    gen = {t["did"]: t for f in ("gen_v1", "gen_v2", "gen_xl") for t in
           json.loads((REPO / "docs" / "research" / f"{f}.json").read_text())["tasks"]}
    ids, specs = [], {}
    for x in names:
        src, did = x.split(":")
        did = int(did)
        ids.append(did)
        if src == "gen":
            specs[did] = (gen[did]["metric"], None)
    return ids, specs


def tables(which: str) -> list[str]:
    if which in ("gen_v2", "gen_xl"):
        return [f"gen:{t['did']}" for t in json.loads((REPO / "docs" / "research" / f"{which}.json").read_text())["tasks"]]
    seen, out = set(INVALID), []
    for key in which.split("+"):
        for x in TABLES[key].split():
            if x not in seen:
                seen.add(x)
                out.append(x)
    return out


XL_ORDER_SEED, MEM_NEED_KB = 20261108, (12 + 1) * 1024 * 1024


def xl_order(names: list[str], systems: list[str] | None = None) -> list[tuple[str, str]]:
    """gen_xl cells in run order (reviewer ruling): table by table, the arms a-d in a seeded permutation per table so
    drift in machine state does not line up with one arm. Written into pre_xl_fix_plan.md before any counted cell.
    Other systems (the G-final engineering smoke, 11-05) run table by table in the order given."""
    if systems and not all(s.startswith("vixana_t12@") for s in systems):
        return [(x, s) for x in names for s in systems]
    rng = np.random.default_rng(XL_ORDER_SEED)
    return [(x, f"vixana_t12@{arm}") for x in names for arm in rng.permutation(list("abcd"))]


def _meminfo() -> dict:
    info = {}
    for line in open("/proc/meminfo"):
        k, v = line.split(":", 1)
        info[k] = int(v.split()[0])
    vm = {}
    for line in open("/proc/vmstat"):
        k, v = line.split()
        if k in ("pswpin", "pswpout"):
            vm[k] = int(v)
    rss = next(int(l.split()[1]) for l in open("/proc/self/status") if l.startswith("VmRSS:"))
    return {"mem_available_kb": info["MemAvailable"], "swap_used_kb": info["SwapTotal"] - info["SwapFree"],
            "parent_rss_kb": rss, **vm}


def _release_parent_memory() -> None:
    """Reviewer 11-05: the parent kept ~1 GB of earlier tables, taken off the gate for every later cell. Collect and
    hand freed heap pages back to the OS between cells (never mid-cell)."""
    import ctypes
    import gc
    gc.collect()
    try:
        ctypes.CDLL("libc.so.6").malloc_trim(0)
    except OSError:
        pass


SWAP_OUT_MAX_PAGES = 65_536  # 256 MiB of 4 KiB pages
STALE_TMP_HOURS = 6


def _clean_tmp() -> list[str]:
    """Owner instruction (2026-11-05, "keep checking so you always have space"): /tmp is RAM-backed here. Before each
    cell, remove stale leftovers only: /tmp/tmp* and /tmp/pip-unpack-* owned by this user, older than
    STALE_TMP_HOURS, with no open file (lsof). Returns what was removed, for the cell's record."""
    import glob
    import os
    import shutil
    import subprocess
    import time
    removed = []
    for path in glob.glob("/tmp/tmp*") + glob.glob("/tmp/pip-unpack-*"):
        try:
            st = os.lstat(path)
            newest = st.st_mtime  # newest mtime anywhere in the tree (a deep writer leaves the top dir's mtime old)
            if os.path.isdir(path) and not os.path.islink(path):
                for root, dirs, files in os.walk(path):
                    for name in dirs + files:
                        try:
                            newest = max(newest, os.lstat(os.path.join(root, name)).st_mtime)
                        except OSError:
                            pass
            if st.st_uid != os.getuid() or time.time() - newest < STALE_TMP_HOURS * 3600:
                continue
            busy = subprocess.run(["lsof", "+D", path] if os.path.isdir(path) else ["lsof", path],
                                  capture_output=True, text=True).stdout.strip()
            if busy:
                continue
            shutil.rmtree(path) if os.path.isdir(path) and not os.path.islink(path) else os.remove(path)
            removed.append(path)
        except OSError:
            continue
    return removed


def run_xl(a, names: list[str], label: str) -> None:
    """Serial gen_xl cells (reviewer rulings): wait until MemAvailable >= the gate (``--mem-gate-gib``; 13 GiB as first
    registered, or G from the plan) before each cell; record MemAvailable, swap used and swap counters at its start and
    end. A cell is valid only if it swapped out at most 256 MiB and its child's peak RSS stayed below MemAvailable at
    its start; an invalid cell is moved aside and re-run once, and if invalid again is recorded as
    machine-memory-limited (not a loss for that arm, not a win for the others)."""
    import shutil
    import time
    out_root = REPO / "artifacts" / "research_runs" / label
    env_root = out_root / "cell_env"
    env_root.mkdir(parents=True, exist_ok=True)
    opts = json.loads(a.options.read_text())
    gate = int(a.mem_gate_gib * 1024 * 1024)
    for x, system in xl_order(names, a.systems):
        did = int(x.split(":")[1])
        cell = out_root / f"dev_{did}" / "fold0" / system
        record = env_root / f"dev_{did}__{system}.json"
        if record.exists():
            continue
        attempts = []
        for attempt in (1, 2):
            _release_parent_memory()
            waited, cleaned = 0, _clean_tmp()
            while _meminfo()["mem_available_kb"] < gate:
                cleaned += _clean_tmp() if waited % 600 == 0 and waited else []
                time.sleep(30)
                waited += 30
            start = _meminfo()
            ids, specs = _specs([x])
            run([system], label, ids, opts, a.cpus, a.cpu_offset, a.memory_mb, a.time_limit, specs=specs,
                split_fn=lambda data: _drop_missing(folds(data)[:1], data))
            end = _meminfo()
            rec = json.loads((cell / "receipt.json").read_text())
            peak = int(rec["resources"].get("child_peak_rss_bytes") or 0)
            swapped = end.get("pswpout", 0) - start.get("pswpout", 0)
            valid = swapped <= SWAP_OUT_MAX_PAGES and peak < start["mem_available_kb"] * 1024
            attempts.append({"attempt": attempt, "waited_seconds": waited, "tmp_removed": cleaned, "start": start, "end": end,
                             "pswpout_delta": swapped, "child_peak_rss_bytes": peak, "valid": valid,
                             "status": rec["status"]})
            if valid:
                break
            shutil.move(str(cell), str(out_root / f"invalid_dev_{did}_{system}_attempt{attempt}"))
        verdict = "valid" if attempts[-1]["valid"] else "machine-memory-limited"
        record.write_text(json.dumps({"gate_gib": a.mem_gate_gib, "verdict": verdict, "attempts": attempts}, indent=1))


def _drop_missing(split: list, data: dict) -> list:
    import math
    bad = {i for i, v in enumerate(data["targets"]) if v is None or (isinstance(v, float) and math.isnan(v))}
    return split if not bad else [(np.asarray([i for i in tr if i not in bad]), np.asarray([i for i in te if i not in bad]))
                                  for tr, te in split]


def main() -> int:
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    r = sub.add_parser("run")
    r.add_argument("--set", choices=["screen", "gen_v2", "gen_xl"], required=True)
    r.add_argument("--options", type=Path, default=OPTIONS)
    r.add_argument("--mem-gate-gib", type=float, default=13.0)
    r.add_argument("--tables", default="t11+t9")
    r.add_argument("--only", nargs="*", default=None, help="run only these table ids, e.g. gen:43359")
    r.add_argument("--systems", nargs="+", required=True)
    r.add_argument("--part", default="0/1")
    r.add_argument("--label", default=None, help="run folder name (default pre_xl_sys_check_<set>)")
    r.add_argument("--cpus", type=int, default=2)
    r.add_argument("--cpu-offset", type=int, default=2)
    r.add_argument("--memory-mb", type=int, default=6144)
    r.add_argument("--time-limit", type=int, default=900)
    p = sub.add_parser("report")
    p.add_argument("--set", choices=["screen", "gen_v2", "gen_xl"], required=True)
    p.add_argument("--tables", default="t11")
    p.add_argument("--new", required=True)
    p.add_argument("--old", default="vixana_core_v5_7_1")
    a = ap.parse_args()
    names = tables(a.set if a.set in ("gen_v2", "gen_xl") else a.tables)
    label = getattr(a, "label", None) or f"{LABEL}_{a.set}"
    if a.cmd == "run":
        if a.set == "gen_xl":
            run_xl(a, [x for x in names if not a.only or x in a.only], label)
            return 0
        i, n = map(int, a.part.split("/"))
        if a.only:
            names = [x for x in names if x in a.only]
        ids, specs = _specs(names[i::n])
        if a.set == "gen_v2":
            from tools.research.small_dev import splits
            split_fn = lambda data: splits(data, (250, 800))
        else:
            split_fn = lambda data: folds(data)[:1]
        base_split = split_fn

        def split_fn(data, base_split=base_split):  # rows without a target are dropped (as in the screens)
            import math
            bad = {i for i, v in enumerate(data["targets"]) if v is None or (isinstance(v, float) and math.isnan(v))}
            if not bad:
                return base_split(data)
            return [(np.asarray([i for i in tr if i not in bad]), np.asarray([i for i in te if i not in bad]))
                    for tr, te in base_split(data)]
        fires = {"@et": TABLES["t11"].split(), "@fe": TABLES["t9"].split()}  # a flag runs only where it fires
        for x, did in zip(names[i::n], ids):
            systems = [s for s in a.systems if not any(s.endswith(k) and x not in v for k, v in fires.items())]
            run(systems, label, [did], json.loads(a.options.read_text()), a.cpus, a.cpu_offset, a.memory_mb,
                a.time_limit, specs=specs, split_fn=split_fn)
        return 0
    root = REPO / "artifacts" / "research_runs" / label
    rel, rows = [], []
    for x in names:
        did = int(x.split(":")[1])
        cuts = {"screen": {"all": [0]}, "gen_xl": {"all": [0]}, "gen_v2": {"250": [0, 1], "800": [2, 3]}}[a.set]
        for cut, fs in cuts.items():
            sc = {}
            for s in (a.new, a.old):
                vals = []
                for f in fs:
                    rec = root / f"dev_{did}" / f"fold{f}" / s / "receipt.json"
                    if rec.exists():
                        d = json.loads(rec.read_text())
                        vals.append(d["independent_score"]["value"] if d["status"] == "PASS" else None)
                sc[s] = vals
            if len(sc[a.new]) < len(fs) or len(sc[a.old]) < len(fs):
                print(x, cut, "not finished")
                continue
            flag = {"@et": "et", "@fe": "fe"}.get(a.new[a.new.find("@"):]) if "@" in a.new else None
            if flag:  # a table where the flag did not fire is identical by construction: not counted
                out = json.loads((root / f"dev_{did}" / f"fold{fs[0]}" / a.new / "receipt.json").read_text())
                route = str((out.get("system_output") or {}).get("route", ""))
                if not route.startswith("v5_8(") or flag not in route[5:route.find(")")].split(","):
                    print(f"{x:12} cut {cut:4} flag did not fire (route {route[:40]}) - not counted")
                    continue
            metric = json.loads((root / f"dev_{did}" / f"fold{fs[0]}" / a.old / "receipt.json").read_text())["task"]["metric_id"]
            if None in sc[a.new]:
                v = -1.0  # a failed run counts as a loss
            else:
                b, c = np.mean(sc[a.old]), np.mean(sc[a.new])
                v = (c - b) / abs(b) if metric == "roc_auc" else (b - c) / abs(b)
            rows.append({"table": x, "cut": cut, "metric": metric, "rel": v})
            print(f"{x:12} cut {cut:4} {metric:8} {v * 100:+.2f}%")
    for cut in sorted({r["cut"] for r in rows}):
        v = np.array([r["rel"] for r in rows if r["cut"] == cut])
        if len(v):
            print(f"SUMMARY {a.new} vs {a.old} cut {cut}: tables {len(v)} won {(v > 1e-12).sum()} lost "
                  f"{(v < -1e-12).sum()} median {np.median(v) * 100:+.2f}% worst {v.min() * 100:+.2f}%")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
