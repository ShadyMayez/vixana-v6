"""RESEARCH_ONLY v5_agents_v1 runs (registration docs/research/v5_agents_v1_registration.md).

Runs in its own worktree: the v2 code record fb50604 plus added files (this runner, tools/research/agents_v5.py, the
options file) and three small modified harness files (the system entry, its seed name, and the pasta namespace).

    python3.14 -m tools.research.agents_run options        # writes docs/research/v5_agents_v1_options.json
    python3.14 -m tools.research.agents_run smoke          # design tables only (corpus_v1 design split), not counted
    python3.14 -m tools.research.agents_run plan {300|control|3600}
    python3.14 -m tools.research.agents_run run {300|control|3600}
"""

from __future__ import annotations

import argparse
import hashlib
import json
import subprocess
import time

import numpy as np

from tools.research import final_eval as fe

V2_HEAD = "fb5060400221a88e15a3939792326f7cd85fc0ee"
V2_BACKEND_TREE = "2d1d719d7bde3256a9e41ea77f9f2e8237c15d0a"
BRAIN_TREE = "6554e3e31a6e049d19c40b49fbacc0f2711fe866"
V2_OPTIONS = fe.DOCS / "vs_autogluon_v2_options.json"
OPTIONS_FILE = fe.DOCS / "v5_agents_v1_options.json"
SEED = 20261201
CAP_MB = {"S": 6144, "M": 6144, "L": 8192}
WALL = {300: 1800, 3600: 5400}
ARMS = ["vixana_agents_v5", "vixana_agents_v5@off"]
CHANGED_ALLOWED = {"tools/research/final_eval.py", "tools/research/run_fold.py", "tools/research/systems.py"}
LLM_MODEL = "qwen3.5:4b"
CODER_MODEL = "qwen2.5-coder:3b-instruct-q4_K_M"


def write_options() -> None:
    base = json.loads(V2_OPTIONS.read_text())
    agents = {"llm_model": LLM_MODEL, "llm_fallback_model": LLM_MODEL, "timeout_mode": "benchmark",
              "llm_env": {"VIXANA_AGENT_BRAIN_MODEL": LLM_MODEL, "VIXANA_LOCAL_AGENT_BRAIN_MODEL": LLM_MODEL,
                          "VIXANA_CODER_BRAIN_MODEL": CODER_MODEL, "VIXANA_LOCAL_CODER_BRAIN_MODEL": CODER_MODEL,
                          "VIXANA_ENABLE_OPENROUTER": "0", "VIXANA_ENABLE_ZENMUX": "0"}}
    out = {**base, "_design": "v5_agents_v1: v2's options verbatim (for the control cells) plus the two V5-Agents arms.",
           "vixana_agents_v5": agents, "vixana_agents_v5@off": {**agents, "agents_off": True}}
    OPTIONS_FILE.write_text(json.dumps(out, indent=1))
    print(f"wrote {OPTIONS_FILE}")


def _git(*args: str) -> str:
    return subprocess.run(["git", *args], cwd=fe.REPO, capture_output=True, text=True, check=True).stdout.strip()


def identity() -> dict:
    return {"head": _git("rev-parse", "HEAD"), "v2_head": V2_HEAD,
            "backend_tree": _git("rev-parse", "HEAD:backend"), "brain_tree": _git("rev-parse", "HEAD:backend/brain"),
            "diff_vs_v2": _git("diff", "--name-status", V2_HEAD, "HEAD").splitlines(),
            "dirty": bool(_git("status", "--porcelain", "--", "backend", "tools", "docs/research")),
            "options_sha256": hashlib.sha256(OPTIONS_FILE.read_bytes()).hexdigest(),
            "ollama": _ollama_identity()}


def _ollama_identity() -> dict:
    import urllib.request
    out = {}
    for path in ("version", "tags"):
        try:
            with urllib.request.urlopen(f"http://127.0.0.1:11434/api/{path}", timeout=10) as r:
                out[path] = json.loads(r.read())
        except Exception as exc:  # recorded, the cell's own calls will show the failure
            out[path] = f"unreachable: {exc}"
    if isinstance(out.get("tags"), dict):
        out["models"] = {m["name"]: {"digest": m["digest"], **(m.get("details") or {})}
                         for m in out["tags"].get("models", []) if m["name"] in (LLM_MODEL, CODER_MODEL)}
        out.pop("tags")
    return out


def _check(ident: dict) -> None:
    if ident["dirty"]:
        raise SystemExit("uncommitted changes")
    if ident["backend_tree"] != V2_BACKEND_TREE or ident["brain_tree"] != BRAIN_TREE:
        raise SystemExit("backend tree differs from v2's")
    for line in ident["diff_vs_v2"]:
        status, path = line.split("\t", 1)
        if status != "A" and not (status == "M" and path in CHANGED_ALLOWED):
            raise SystemExit(f"only added files and the three harness files may differ from v2: {line}")


def smoke_specs() -> list[dict]:
    """Design tables only: the first S and the first M corpus_v1 design table of each type (v2_run.design_rows),
    fold 0, both arms, 300 s."""
    from tools.research import v2_run
    rows = v2_run.design_rows()
    pick = [r for g in v2_run.DESIGN_BANDS for r in [x for x in rows if x["group"] == g][:2]]
    return [{"kind": "v2", "did": r["did"], "fold": 0, "system": a, "budget": 300, "memory_mb": CAP_MB[r["stratum"]],
             "time_limit": WALL[300], "cap_gib": CAP_MB[r["stratum"]] / 1024, "options_file": str(OPTIONS_FILE),
             "bundle_extra": {"check_placeholder": True}, "stratum": r["stratum"], "row": r, "min_disk_gb": 15.0}
            for r in pick for a in ARMS]


LOAD_MAX = 2.5  # 1-minute load average allowed before a cell starts (registration: nothing heavy beside a cell)


def _foreign_gpu() -> list[str]:
    out = subprocess.run(["nvidia-smi", "--query-compute-apps=pid,process_name,used_memory", "--format=csv,noheader"],
                         capture_output=True, text=True, timeout=30).stdout.strip()
    return [x for x in out.splitlines() if x.strip()]


def quiet_gate(root, name: str) -> None:
    """Wait until the 1-minute load average is at most LOAD_MAX and no compute process holds the GPU; log the wait."""
    import os
    waited = 0
    while True:
        load, gpu = os.getloadavg()[0], _foreign_gpu()
        if load <= LOAD_MAX and not gpu:
            break
        if waited % 600 == 0:
            print(f"{time.strftime('%H:%M')} waiting before {name}: load {load:.1f}, gpu {gpu}", flush=True)
        time.sleep(30)
        waited += 30
    with (root / "quiet_gate.jsonl").open("a") as fh:
        fh.write(json.dumps({"cell": name, "at": time.strftime("%Y-%m-%dT%H:%M:%S%z"), "waited_s": waited,
                             "load1": round(os.getloadavg()[0], 2)}) + "\n")


V2_RUN = fe.REPO.parents[2] / "vixana-v6-ml-handoff-8698ec" / "artifacts" / "research_runs" / "vs_autogluon_v2_run"
SEED_B = 20261122  # fd1b's spot-check draw, reused unchanged
SUBSET = [42585, 203, 41972, 48184, 43714, 41187, 42345, 40922, 42821, 43078]  # v2_budget_sensitivity_v1 §3
LABELS = {"control300": "v5_agents_v1_control300", "300": "v5_agents_v1_300",
          "control3600": "v5_agents_v1_control3600", "3600": "v5_agents_v1_3600"}
PROJECTION_LIMIT_H = 40.0  # registration §5: projected 300 s pass above this -> stop, owner chooses


def spot_cells() -> list[tuple[int, int, str]]:
    """fd1b §3 unchanged: per stratum one binary and one regression-or-multiclass table, one fold, seed SEED_B."""
    from tools.research import vs_ag_v2
    rng = np.random.default_rng(SEED_B)
    out = []
    for st in ("S", "M", "L"):
        rows = [r for r in vs_ag_v2.v2_rows() if r["stratum"] == st]
        for group in ([r for r in rows if r["metric"] == "roc_auc"], [r for r in rows if r["metric"] != "roc_auc"]):
            r = group[int(rng.integers(len(group)))]
            out.append((r["did"], int(rng.choice(r["split"]["folds"])), st))
    return out


def _spec(r: dict, f: int, system: str, budget: int, extra: dict | None = None) -> dict:
    return {"kind": "v2", "did": r["did"], "fold": f, "system": system, "budget": budget,
            "memory_mb": CAP_MB[r["stratum"]], "time_limit": WALL[budget], "cap_gib": CAP_MB[r["stratum"]] / 1024,
            "options_file": str(OPTIONS_FILE), "bundle_extra": extra or {}, "stratum": r["stratum"], "min_disk_gb": 15.0,
            **({"row": dict(r, split={**r["split"], "folds": [0]})} if budget == 3600 else {})}


def specs(kind: str) -> list[dict]:
    from tools.research import vs_ag_v2
    rows = {r["did"]: r for r in vs_ag_v2.v2_rows()}
    if kind == "control300":  # six V5.7.1 cells (ruled) and the first three as G-final (descriptive)
        sp = spot_cells()
        return [_spec(rows[d], f, "vixana_core_v5_7_1", 300) for d, f, _ in sp] + \
               [_spec(rows[d], f, "vixana_g1_2@final", 300) for d, f, _ in sp[:3]]
    if kind == "control3600":  # reviewer item 2: one S and one L spot cell (the binary ones) before the 1 h pass
        sp = spot_cells()
        return [_spec(rows[d], f, "vixana_core_v5_7_1", 300) for d, f, st in (sp[0], sp[4])]
    if kind == "300":
        rng = np.random.default_rng(SEED)
        return [_spec(r, f, a, 300) for r in rows.values() for f in r["split"]["folds"]
                for a in rng.permutation(ARMS).tolist()]
    if kind == "3600":
        return [_spec(rows[d], 0, "vixana_agents_v5", 3600) for d in SUBSET]
    raise SystemExit(kind)


def plan_hash(kind: str) -> str:
    names = [f"dev_{s['did']}_fold{s['fold']}__{s['system']}@{s['budget']}" for s in specs(kind)]
    return hashlib.sha256(json.dumps(names).encode()).hexdigest()


def spotcheck(kind: str) -> bool:
    """Each V5.7.1 control cell against the v2 main-phase cell: valid, same seed, score within 1e-12 (relative).
    G-final cells are compared and reported, not ruled on."""
    root = fe.REPO / "artifacts" / "research_runs" / LABELS[kind]
    out, bad = [], 0
    for s in specs(kind):
        rec = []
        for base in (root, V2_RUN):
            env = base / "cell_env" / f"dev_{s['did']}_fold{s['fold']}__{s['system']}.json"
            rp = base / f"dev_{s['did']}" / f"fold{s['fold']}" / s["system"] / "receipt.json"
            ok = env.exists() and json.loads(env.read_text())["verdict"] == "valid" and rp.exists()
            j = json.loads(rp.read_text()) if ok else {}
            rec.append({"valid": ok, "seed": j.get("seed"), "score": (j.get("independent_score") or {}).get("value"),
                        "wall": (j.get("resources") or {}).get("wall_seconds")})
        c, v = rec
        same = (c["valid"] and v["valid"] and c["seed"] == v["seed"] and c["score"] is not None and v["score"] is not None
                and abs(c["score"] - v["score"]) <= 1e-12 * max(1.0, abs(v["score"])))
        ruled = s["system"] == "vixana_core_v5_7_1"
        bad += int(ruled and not same)
        out.append({"did": s["did"], "fold": s["fold"], "system": s["system"], "ruled": ruled, "control": c, "v2": v,
                    "identical": same, "abs_diff": None if c["score"] is None or v["score"] is None
                    else abs(c["score"] - v["score"])})
    (root / "spotcheck.json").write_text(json.dumps({"at": time.strftime("%Y-%m-%dT%H:%M:%S%z"), "cells": out,
                                                    "all_ruled_identical": bad == 0}, indent=1))
    print(f"spot check {kind}: {sum(o['identical'] for o in out if o['ruled'])}/{sum(o['ruled'] for o in out)} identical"
          f" (ruled); G-final: {[o['abs_diff'] for o in out if not o['ruled']]}")
    return bad == 0


def _telemetry(root, spec) -> dict:
    p = root / f"dev_{spec['did']}" / f"fold{spec['fold']}" / spec["system"] / "agents_telemetry.json"
    return json.loads(p.read_text()) if p.exists() else {}


def _set_aside(root, spec, name: str, why: str, attempt: int) -> None:
    import shutil
    dest = root / f"{why}_originals" / f"{name[:-5]}_attempt{attempt}"
    dest.mkdir(parents=True, exist_ok=True)
    shutil.move(str(root / "cell_env" / name), str(dest / "cell_env.json"))
    cell = root / f"dev_{spec['did']}" / f"fold{spec['fold']}" / spec["system"]
    if cell.exists():
        shutil.move(str(cell), str(dest / "cell"))


def _projection(root, sp: list[dict]) -> dict | None:
    """Reviewer item c: after 10 completed S/M cells per arm, project the pass from each arm's median S/M wall."""
    done, walls = set(), {a: [] for a in ARMS}
    for s in sp:
        name = f"dev_{s['did']}_fold{s['fold']}__{s['system']}.json"
        rp = root / f"dev_{s['did']}" / f"fold{s['fold']}" / s["system"] / "receipt.json"
        if (root / "cell_env" / name).exists():
            done.add(name)
            if s["stratum"] in ("S", "M") and rp.exists():
                walls[s["system"]].append(json.loads(rp.read_text())["resources"]["wall_seconds"])
    if any(len(w) < 10 for w in walls.values()):
        return None
    med = {a: float(np.median(w)) for a, w in walls.items()}
    left = [s for s in sp if f"dev_{s['did']}_fold{s['fold']}__{s['system']}.json" not in done]
    hours = sum(med[s["system"]] + 60 for s in left) / 3600  # +60 s per cell for prepare, gates and scoring
    return {"median_SM_wall": med, "cells_left": len(left), "projected_hours_left": round(hours, 1),
            "limit_hours": PROJECTION_LIMIT_H}


def run(specs_: list[dict], label: str, counted: bool, kind: str = "") -> None:
    root = fe.REPO / "artifacts" / "research_runs" / label
    (root / "code_identity").mkdir(parents=True, exist_ok=True)
    with (root / "pass_start.jsonl").open("a") as fh:
        fh.write(json.dumps({"at": time.strftime("%Y-%m-%dT%H:%M:%S%z"), "identity": identity(), "kind": kind,
                             "plan_hash": plan_hash(kind) if kind else None}) + "\n")
    projected = (root / "projection.json").exists()
    for spec in specs_:
        name = f"dev_{spec['did']}_fold{spec['fold']}__{spec['system']}.json"
        if (root / "cell_env" / name).exists():
            continue
        if (root / "code_identity" / name).exists():  # v2 rule: an interrupted cell runs once more, logged
            with (root / "restarts.jsonl").open("a") as fh:
                fh.write(json.dumps({"cell": name, "at": time.strftime("%Y-%m-%dT%H:%M:%S%z")}) + "\n")
            if sum(json.loads(x)["cell"] == name for x in (root / "restarts.jsonl").read_text().splitlines()) > 1:
                raise SystemExit(f"{name} was interrupted twice: stop and report")
        for attempt in (1, 2):
            quiet_gate(root, name)
            ident = identity()
            if counted:
                _check(ident)
            (root / "code_identity" / name).write_text(json.dumps({**ident, "started": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
                                                                   "attempt": attempt}))
            fe.run_cells([spec], label)
            tele = _telemetry(root, spec)
            if not tele.get("disturbed"):
                break
            with (root / "disturbed.jsonl").open("a") as fh:  # reviewer item d
                fh.write(json.dumps({"cell": name, "attempt": attempt, "at": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
                                     **{k: tele.get(k) for k in ("foreign_gpu", "foreign_cores_worst_30s")}}) + "\n")
            if attempt == 1:
                _set_aside(root, spec, name, "disturbed", attempt)
        if kind == "300" and not projected:
            pr = _projection(root, specs_)
            if pr:
                projected = True
                (root / "projection.json").write_text(json.dumps({**pr, "at": time.strftime("%Y-%m-%dT%H:%M:%S%z")}, indent=1))
                print(f"projection: {pr}", flush=True)
                if pr["projected_hours_left"] > PROJECTION_LIMIT_H:
                    print("STOP: projection above the registered limit; the owner chooses (stop, subset or run)", flush=True)
                    raise SystemExit(4)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("cmd", choices=["options", "identity", "smoke", "plan", "run", "spotcheck"])
    ap.add_argument("kind", nargs="?", choices=list(LABELS), default="300")
    a = ap.parse_args()
    if a.cmd == "options":
        write_options()
    elif a.cmd == "identity":
        print(json.dumps(identity(), indent=1))
    elif a.cmd == "plan":
        sp = specs(a.kind)
        print(len(sp), "cells; plan sha256", plan_hash(a.kind))
        for x in sp[:12]:
            print(x["did"], x["fold"], x["system"], x["budget"], x["stratum"])
    elif a.cmd == "spotcheck":
        raise SystemExit(0 if spotcheck(a.kind) else 1)
    elif a.cmd == "run":
        if a.kind == "300" and not json.loads((fe.REPO / "artifacts" / "research_runs" / LABELS["control300"]
                                               / "spotcheck.json").read_text())["all_ruled_identical"]:
            raise SystemExit("the control spot check did not pass")
        if a.kind == "3600" and not json.loads((fe.REPO / "artifacts" / "research_runs" / LABELS["control3600"]
                                                / "spotcheck.json").read_text())["all_ruled_identical"]:
            raise SystemExit("the 1 h control spot check did not pass")
        run(specs(a.kind), LABELS[a.kind], counted=True, kind=a.kind)
        if a.kind.startswith("control") and not spotcheck(a.kind):
            raise SystemExit(1)
    else:
        sp = smoke_specs()
        print(len(sp), "smoke cells")
        run(sp, "v5_agents_v1_smoke", counted=False)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
