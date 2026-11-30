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
        out["models"] = {m["name"]: m["digest"] for m in out["tags"].get("models", [])
                         if m["name"] in (LLM_MODEL, CODER_MODEL)}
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


def run(specs: list[dict], label: str, counted: bool) -> None:
    root = fe.REPO / "artifacts" / "research_runs" / label
    (root / "code_identity").mkdir(parents=True, exist_ok=True)
    with (root / "pass_start.jsonl").open("a") as fh:
        fh.write(json.dumps({"at": time.strftime("%Y-%m-%dT%H:%M:%S%z"), "identity": identity()}) + "\n")
    for spec in specs:
        name = f"dev_{spec['did']}_fold{spec['fold']}__{spec['system']}.json"
        if (root / "cell_env" / name).exists():
            continue
        quiet_gate(root, name)
        ident = identity()
        if counted:
            _check(ident)
        (root / "code_identity" / name).write_text(json.dumps({**ident, "started": time.strftime("%Y-%m-%dT%H:%M:%S%z")}))
        fe.run_cells([spec], label)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("cmd", choices=["options", "identity", "smoke"])
    a = ap.parse_args()
    if a.cmd == "options":
        write_options()
    elif a.cmd == "identity":
        print(json.dumps(identity(), indent=1))
    else:
        sp = smoke_specs()
        print(len(sp), "smoke cells")
        run(sp, "v5_agents_v1_smoke", counted=False)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
