"""vs_autogluon_v1 final evaluation: analysis-time rules that live outside the running final_eval.py.

RESEARCH_ONLY_NOT_PRODUCTION_QUALIFIED. Kept out of the evaluation worktree while vixana-final runs (reviewer item 2:
no file is added under backend/ or tools/ there). Moves to tools/research/ after the run.

1. Item 19 (preregistration): attempt counting. Every attempt of a cell counts in time order: attempts of a dead runner
   (`interrupted_*` folders, and `invalid_*_attempt*` folders not explained by the cell's record, recursing into
   nested folders) come first, then the attempts in the cell_env record. Only the first 2 count: an OK attempt among
   them is used, otherwise the cell is machine-limited. A third attempt is ignored even if valid.
2. Overlap sensitivity (`engine_work_overlap_sensitivity.md` sha f4c59351..., §4): a cell is flagged when engine-work
   CPU inside the cell's window exceeds 5% of one core averaged over the cell's wall time. Sources: the activity
   sampler (vixana-engine-* units), the registered §2 table, and -- disclosed after registration, reported as a
   separate variant -- unconfined Claude/helper Bash commands taken from the session transcripts at up to one full
   core over their wall window (upper bound).
3. Library identity (reviewer item 3): versions, platform and source sha256 identical per arm in every cell; git
   metadata (head, dirty count) reported apart, because a commit during the run changes it without changing code.

`check` reads only cell records, folders, journal and sampler: no scores. `analyze` runs final_eval.analyze() under
each rule set and writes one JSON; run it only after the reserve (or the whole evaluation) has finished.
"""
from __future__ import annotations

import json
import re
import subprocess
import sys
from datetime import datetime
from pathlib import Path

REPO = Path("/home/shady/Vixana-V6-automl/.claude/worktrees/vixana-v6-ml-handoff-8698ec")
sys.path.insert(0, str(REPO))
from tools.research import final_eval as fe  # noqa: E402  (read-only import of the frozen runner)

ROOT = REPO / "artifacts" / "research_runs" / fe.LABEL
HERE = Path(__file__).resolve().parent
SAMPLES = Path("/home/shady/vixana-engine-work/activity/cpu_samples.tsv")
FLAG_SHARE = 0.05  # §4.3: > 5% of one core averaged over the cell's wall time

# §2 of the registration: engine work before the sampler existed (EET 11-05; CPU seconds from the user journal)
REGISTERED = [("20:49:07", "20:49:53", 75.4), ("20:49:56", "20:49:59", 2.85), ("20:51:18", "20:51:26", 4.74),
              ("20:51:49", "20:54:01", 9.84)]
UNCONFINED_SCRIPTS = ("20:30:00", "20:49:00", 20 * 2.0)  # §4.2: "2 s each"; 20 scripts assumed (upper bound)


def _epoch(hms: str) -> float:
    return datetime.fromisoformat(f"2026-11-05T{hms}").timestamp()


# ---------------------------------------------------------------- 1. item 19
# Correction 2 (reviewer ruling 11-06 ~13:30, option A): final_eval.AG_SKIP also matches AutoGluon 1.6.3's warning-only
# line ("Warning: Potentially not enough memory to safely train model. Estimated ..."), after which the model trains.
# A memory skip is only the NotEnoughMemoryError branch (abstract_model.py:3226): "Warning: Not enough memory to safely
# train model. Estimated to require X GB out of Y GB available memory". The cap comparison and the GPU OOM rule are
# unchanged. Each attempt is re-classified from its own log.
REAL_SKIP = re.compile(r"Warning: Not enough memory to safely train model\. Estimated to require ([\d.]+) GB "
                       r"out of ([\d.]+) GB available memory")


def _attempt_dir(did: int, fold: int, system: str, k: int, n_attempts: int, ok_orig: list[bool]) -> Path:
    """Folder of record attempt k (1-based). final_eval moves every attempt it judged not OK to
    invalid_dev_<did>_fold<f>_<system>_attempt<k>; the kept attempt stays in dev_<did>/fold<f>/<system>."""
    moved = ROOT / f"invalid_dev_{did}_fold{fold}_{system}_attempt{k}"
    if not ok_orig[k - 1]:
        if (moved / system).is_dir():
            raise SystemExit(f"nested attempt folder {moved}: dead-runner nesting not handled for corrected AG rule")
        return moved
    return ROOT / f"dev_{did}" / f"fold{fold}" / system


def _corrected_ok(did: int, fold: int, system: str, a: dict, cell_dir: Path) -> tuple[bool, dict | None]:
    if not system.startswith("autogluon"):
        return _ok(a), None
    log = cell_dir / "autogluon_log.txt"
    text = log.read_text(errors="ignore") if log.exists() else ""
    cap = fe.CAP_GIB["XL" if any(t["did"] == did and t["part"] == "XL" for t in fe.tasks()) else "reserve"]
    skips = [{"required_gb": float(x), "available_gb": float(y)} for x, y in REAL_SKIP.findall(text)]
    agm = a.get("autogluon_memory") or {}
    # Correction 3 (reviewer, 11-06): AutoGluon skips when required > 90% of available. A skip limits the cell only if
    # it would not have happened at the registered cap: available < cap AND required <= 0.9 x cap. Larger requirements
    # are AutoGluon's own skip at the registered cap (the model is absent on the reference machine too).
    for x in skips:
        x["own_skip_at_cap"] = x["required_gb"] > 0.9 * cap
    limited = (bool(agm.get("gpu_oom")) and bool(agm.get("gpu_card_busy_at_start"))) or \
        any(x["available_gb"] < cap and not x["own_skip_at_cap"] for x in skips)
    return bool(a["valid"]) and not limited and not a.get("disk_error"), \
        {"real_skips": skips, "warning_only_lines": len(fe.AG_SKIP.findall(text)) - len(skips), "limited": limited,
         "log": str(log.relative_to(ROOT)) if log.exists() else None}


def _ok(a: dict) -> bool:
    return bool(a["valid"]) and not a.get("autogluon_memory_skip") and not a.get("disk_error")


def _attempt_dirs(path: Path, system: str) -> int:
    """An invalid folder is one attempt, plus one per cell folder moved inside it later (item 19.3)."""
    nested = path / system
    return 1 + (_attempt_dirs(nested, system) if nested.is_dir() else 0)


def item19(did: int, fold: int, system: str) -> dict:
    rec_p = ROOT / "cell_env" / f"dev_{did}_fold{fold}__{system}.json"
    interrupted = sorted(ROOT.glob(f"interrupted_dev_{did}_fold{fold}_{system}_*"))
    invalid = sorted(p for p in ROOT.glob(f"invalid_dev_{did}_fold{fold}_{system}_attempt*") if
                     re.fullmatch(rf"invalid_dev_{did}_fold{fold}_{re.escape(system)}_attempt\d+", p.name))
    if not rec_p.exists():
        return {"state": "unfinished", "interrupted": len(interrupted)}
    rec = json.loads(rec_p.read_text())
    orig = [_ok(a) for a in rec["attempts"]]
    folders = sum(_attempt_dirs(p, system) for p in invalid)
    dead = len(interrupted) + max(0, folders - orig.count(False))  # attempts of a dead runner precede the record
    dirs = [_attempt_dir(did, fold, system, k + 1, len(orig), orig) for k in range(len(orig))]
    corr = [_corrected_ok(did, fold, system, a, d) for a, d in zip(rec["attempts"], dirs)]
    record = [c[0] for c in corr]
    seq = [False] * dead + record
    counted = seq[:2]
    verdict = "valid" if any(counted) else "machine-limited"
    used = None
    if verdict == "valid":
        used = dirs[seq.index(True) - dead]
    cause = ("ok" if verdict == "valid" else
             "third attempt ignored" if any(seq[2:]) else "two failed attempts")
    false_skip = [k for k in range(len(orig) - 1) if not orig[k] and record[k]]  # judged bad, re-run, but OK
    wasted_s = sum(float(json.loads((dirs[k + 1] / "receipt.json").read_text())["resources"]["wall_seconds"])
                   for k in false_skip if (dirs[k + 1] / "receipt.json").exists())
    return {"state": "done", "record_verdict": rec["verdict"], "verdict": verdict, "sequence": seq, "dead_runner": dead,
            "cause": cause, "differs_from_record": (verdict == "valid") != (rec["verdict"] == "valid"),
            "used_dir": str(used.relative_to(ROOT)) if used else None,
            "ag_reclass": [c[1] for c in corr], "rerun_after_false_skip": bool(false_skip),
            "wasted_rerun_seconds": round(wasted_s, 1), "used_attempt": (seq.index(True) - dead + 1) if used else None}


# ---------------------------------------------------------------- 2. overlap
def _journal_stop(unit: str) -> tuple[float, float] | None:
    """(stop epoch, wall seconds) from the journal's 'Consumed ... over <wall>' line of a scope."""
    out = subprocess.run(["journalctl", "--user", "-u", unit, "-o", "json", "--no-pager"], capture_output=True, text=True).stdout
    for line in out.splitlines():
        e = json.loads(line)
        m = re.search(r"over (?:(\d+)min )?([\d.]+)s wall", e.get("MESSAGE", ""))
        if m:
            return int(e["__REALTIME_TIMESTAMP"]) / 1e6, int(m.group(1) or 0) * 60 + float(m.group(2))
    return None


def cell_window(did: int, fold: int, system: str, used_attempt: int | None = None) -> tuple[float, float] | None:
    rec = json.loads((ROOT / "cell_env" / f"dev_{did}_fold{fold}__{system}.json").read_text())
    k = (used_attempt or len(rec["attempts"])) - 1  # the attempt item 19 uses (else the last one)
    unit = (rec["attempts"][k].get("scope") or {}).get("unit")
    if not unit:
        return None
    start = float(unit.rsplit("-", 1)[1])
    j = _journal_stop(unit + ".scope")
    if j:
        return start, j[0]
    rows = [float(r.split("\t")[0]) for r in SAMPLES.read_text().splitlines() if f"\t{unit}.scope\t" in r]
    return (start, max(rows) + 15) if rows else None


def _intervals(include_unconfined: bool) -> list[tuple[float, float, float]]:
    """(start, end, cpu_seconds) of engine work, CPU spread uniformly over each interval."""
    iv = [(_epoch(a), _epoch(b), c) for a, b, c in REGISTERED]
    a, b, c = UNCONFINED_SCRIPTS
    iv.append((_epoch(a), _epoch(b), c))
    last: dict[str, tuple[float, float]] = {}
    if SAMPLES.exists():
        for line in SAMPLES.read_text().splitlines():
            t, unit, usec = line.split("\t")
            if not unit.startswith("vixana-engine-"):
                continue
            t, s = float(t), float(usec) / 1e6
            if unit in last:
                t0, s0 = last[unit]
                iv.append((t0, t, max(0.0, s - s0)))
            last[unit] = (t, s)
    if include_unconfined:
        for r in json.loads((HERE / "unconfined_windows.json").read_text()):
            if not r["background_launch"]:
                iv.append((r["start"], r["end"], r["end"] - r["start"]))  # upper bound: one full core
    return iv


def overlap(window: tuple[float, float], iv: list[tuple[float, float, float]]) -> float:
    s, e = window
    cpu = 0.0
    for a, b, c in iv:
        lo, hi = max(a, s), min(b, e)
        if hi > lo:
            cpu += c * (hi - lo) / max(b - a, 1e-9)
    return cpu


# ---------------------------------------------------------------- 3. library identity
def env_identity() -> dict:
    by_arm: dict[str, dict] = {}
    for p in sorted(ROOT.glob("dev_*/fold*/*/receipt.json")):
        sysname = p.parent.name
        env = json.loads(p.read_text()).get("environment") or {}
        key = json.dumps({k: env.get(k) for k in ("versions", "platform", "source_sha256")}, sort_keys=True)
        meta = (env.get("git_head"), env.get("git_dirty_paths"))
        a = by_arm.setdefault(sysname, {"variants": {}, "git": {}})
        a["variants"].setdefault(key, []).append(f"{p.parent.parent.parent.name}/{p.parent.parent.name}")
        a["git"].setdefault(f"{meta[0]} dirty={meta[1]}", 0)
        a["git"][f"{meta[0]} dirty={meta[1]}"] += 1
    return {s: {"identical": len(v["variants"]) == 1, "n_variants": len(v["variants"]),
                "cells_per_variant": [len(x) for x in v["variants"].values()], "git_metadata": v["git"]}
            for s, v in by_arm.items()}


# ---------------------------------------------------------------- driver
def all_cells():
    for t in fe.tasks():
        for f in t["folds"]:
            for s in fe.SYSTEMS:
                yield t["part"], t["did"], f, s


def check() -> dict:
    rows, iv_m, iv_u = [], _intervals(False), _intervals(True)
    for part, did, f, s in all_cells():
        r = item19(did, f, s)
        if r["state"] != "done":
            continue
        w = cell_window(did, f, s, r.get("used_attempt"))
        cm, cu = (overlap(w, iv_m), overlap(w, iv_u)) if w else (None, None)
        wall = (w[1] - w[0]) if w else None
        rows.append({"part": part, "did": did, "fold": f, "system": s, **r,
                     "window": [round(w[0]), round(w[1])] if w else None,
                     "engine_cpu_s": round(cm, 2) if cm is not None else None,
                     "engine_plus_unconfined_cpu_s": round(cu, 2) if cu is not None else None,
                     "flag_registered": bool(w and cm > FLAG_SHARE * wall),
                     "flag_with_unconfined": bool(w and cu > FLAG_SHARE * wall),
                     "window_missing": w is None})
    return {"cells": rows, "env_identity": env_identity(),
            "summary": {"done": len(rows), "item19_changed": sum(r["differs_from_record"] for r in rows),
                        "flag_registered": sum(r["flag_registered"] for r in rows),
                        "flag_with_unconfined": sum(r["flag_with_unconfined"] for r in rows),
                        "window_missing": sum(r["window_missing"] for r in rows),
                        "limited_after_correction": sum(r["verdict"] != "valid" for r in rows),
                        "limited_in_records": sum(r["record_verdict"] != "valid" for r in rows),
                        "false_skip_reruns": sum(r["rerun_after_false_skip"] for r in rows),
                        "wasted_rerun_seconds": round(sum(r["wasted_rerun_seconds"] for r in rows), 1),
                        "xl_limited_tasks_after_correction": sorted({r["did"] for r in rows
                                                                     if r["part"] == "XL" and r["verdict"] != "valid"})}}


def _xl_stop_rule(res: dict) -> None:
    """Correction 4 (reviewer, 11-07): Amendment 7 item 6 makes "> 2/10 XL tasks machine-limited" part of the XL rule.
    final_eval.analyze reports the XL rule on decidable tasks only (PASS/FAIL) and lets one_regime pass on it. Relabel
    XL as NOT DECIDABLE wherever the pair's stop rule fires; one_regime is then not established. The reserve+XL
    Wilcoxon stays as descriptive only."""
    for g in ("primary", "secondary"):
        for p in res[g]:
            for part in ("XL", "pooled"):
                if p[part].get("xl_not_decidable"):
                    p[part]["rule"] = "NOT DECIDABLE" if part == "XL" else p[part]["rule"] + " (XL not decidable)"
    for b, o in zip(res["beats"], res["one_regime"]):
        if b["xl_not_decidable"]:
            b["stage_gates"]["XL"] = "NOT DECIDABLE"
            o["xl_rule"], o["passes"] = "NOT DECIDABLE", False
            o["agrees_with_headline"] = True
            o["interpretation"] = ("not established: XL not decidable (> 2/10 machine-limited); the reserve+XL Wilcoxon "
                                   "is descriptive only")


def analyze() -> dict:
    chk = check()
    eff = {(r["did"], r["fold"], r["system"]): r for r in chk["cells"]}
    original = fe._cell

    def make(exclude_key: str | None):
        def _cell(root, did, f, system):
            r = eff.get((did, f, system))
            if not (root / "cell_env" / f"dev_{did}_fold{f}__{system}.json").exists() or r is None:
                return None
            if r["verdict"] != "valid" or (exclude_key and r[exclude_key]):
                return (None, "excluded" if r["verdict"] == "valid" else "machine-memory-limited")
            d = json.loads((ROOT / r["used_dir"] / "receipt.json").read_text())  # the attempt item 19 uses
            return (d["independent_score"]["value"] if d["status"] == "PASS" else None), "valid"
        return _cell

    original_pair = fe.pair

    def make_pair(exclude_key: str | None):
        """Reviewer correction (11-05 ~22:15): final_eval.pair counts every non-"valid" fold as memory-limited, so an
        overlap exclusion would be reported as machine-limited and could flip xl_not_decidable. Re-tally: limited =
        folds where either cell is machine-limited (item 19); excluded = the other non-valid folds; xl_not_decidable
        from machine-limited XL tasks only."""
        def pair(a, b, part, completed_only=False):
            r = original_pair(a, b, part, completed_only)
            lim, exc = [], []
            for t in fe.tasks():
                if (part and t["part"] != part) or t["did"] in r["unfinished"]:
                    continue
                nl = ne = 0
                for f in t["folds"]:
                    ra, rb = eff.get((t["did"], f, a)), eff.get((t["did"], f, b))
                    if ra is None or rb is None:
                        continue
                    if ra["verdict"] != "valid" or rb["verdict"] != "valid":
                        nl += 1
                    elif exclude_key and (ra[exclude_key] or rb[exclude_key]):
                        ne += 1
                if nl:
                    lim.append({"did": t["did"], "folds_limited": nl})
                if ne:
                    exc.append({"did": t["did"], "folds_excluded_for_overlap": ne})
            xl_ids = {t["did"] for t in fe.tasks() if t["part"] == "XL"}
            xl_lim_tasks = {x["did"] for x in lim if x["did"] in xl_ids
                            and x["folds_limited"] == len(next(t for t in fe.tasks() if t["did"] == x["did"])["folds"])}
            r["memory_limited"], r["excluded_for_overlap"] = lim, exc
            r["xl_not_decidable"] = sum(1 for x in lim if x["did"] in xl_ids) > 2
            r["xl_fully_limited_tasks"] = sorted(xl_lim_tasks)
            return r
        return pair

    out = {"check": chk["summary"], "env_identity": chk["env_identity"]}
    for name, key in (("item19", None), ("item19_minus_registered_flags", "flag_registered"),
                      ("item19_minus_flags_with_unconfined", "flag_with_unconfined")):
        fe._cell, fe.pair = make(key), make_pair(key)
        try:
            out[name] = fe.analyze(write=False)
        finally:
            fe._cell, fe.pair = original, original_pair
        _xl_stop_rule(out[name])
    beats = {k: [b["beats"] for b in out[k]["beats"]] for k in ("item19", "item19_minus_registered_flags",
                                                                  "item19_minus_flags_with_unconfined")}
    out["sensitivity_interpretation"] = (
        "robust to concurrent engineering activity" if beats["item19"] == beats["item19_minus_registered_flags"]
        else "the headline verdict does not hold without the flagged cells; both reported in the same sentence")
    out["beats_by_variant"] = beats
    return out


if __name__ == "__main__":
    mode = sys.argv[1] if len(sys.argv) > 1 else "check"
    res = check() if mode == "check" else analyze()
    dest = Path(sys.argv[2]) if len(sys.argv) > 2 else HERE / f"final_eval_post_{mode}.json"
    dest.write_text(json.dumps(res, indent=1, default=str))
    print(json.dumps(res.get("summary") or res.get("check"), indent=1))
