"""RESEARCH_ONLY fresh_descriptive_v1 runs (registration docs/research/fresh_descriptive_v1_registration_DRAFT.md: §4,
A2, A6, §11, §11a). Runs in its own worktree: the v2 code record fb50604 plus the fd1 data branch in final_eval.prepare,
tools/research/fresh_descriptive.py, this file, the manifest and the options file (all added except final_eval.py).

    python3.14 -m tools.research.fd_run options              # writes docs/research/fresh_descriptive_v1_options.json
    python3.14 -m tools.research.fd_run plan {300|60|ablation}
    python3.14 -m tools.research.fd_run run {300|60|ablation}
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

V2_HEAD = "fb5060400221a88e15a3939792326f7cd85fc0ee"
V2_BACKEND_TREE = "2d1d719d7bde3256a9e41ea77f9f2e8237c15d0a"
V2_OPTIONS = fe.DOCS / "vs_autogluon_v2_options.json"
OPTIONS_FILE = fe.DOCS / "fresh_descriptive_v1_options.json"
SEED = 20261120
CAP_MB = {"S": 6144, "M": 6144, "L": 8192}
H2O_HEAP_MB = {"S": 4096, "M": 4096, "L": 5376}
WALL_S = 1800
ARMS_300 = ["vixana_g1_2@final", "vixana_core_v5_7_1", "autogluon163@raw", "autogluon163gpu@raw",
            "flaml280", "h2o", "lightautoml", "mljar"]
ARMS_60 = ["vixana_g1_2@final", "vixana_core_v5_7_1", "autogluon163@raw"]  # A6
ABLATION = ["vixana_core_v5_7_1@nostack", "vixana_core_v5_7_1@noens", "vixana_core_v5_7_1@noscreen",
            "vixana_core_v5_7_1@noportfolio", "vixana_core_v5_7_1@control"]  # §11, §11a
PASSES = {"300": (ARMS_300, 300, "fresh_descriptive_v1_300"), "60": (ARMS_60, 60, "fresh_descriptive_v1_60"),
          "ablation": (ABLATION, 300, "fresh_descriptive_v1_ablation")}
CHANGED_ALLOWED = {"tools/research/final_eval.py"}  # the fd1 data branch, nothing else modified


def write_options() -> None:
    """v2's options file verbatim, plus the §11 ablation arms (one switch each) and the §11a control (identical)."""
    base = json.loads(V2_OPTIONS.read_text())
    core = base["vixana_core_v5_7_1"]

    def arm(change) -> dict:
        o = copy.deepcopy(core)
        change(o["core_v5_7"]["classification"], o["core_v5_7"]["regression"])
        return o

    def nostack(c, r):
        c["l2"], c["stack"], r["stack"] = False, False, False

    def noens(c, r):
        c["ensemble_rounds"], r["ensemble_rounds"] = 1, 1

    def noscreen(c, r):
        c["screen"], r["screen"] = False, False

    def noportfolio(c, r):
        for d in (c, r):
            d.pop("portfolio_file", None)
            d.pop("lodo", None)

    out = {**base, "_design": "fresh_descriptive_v1 (registration §4, §11, §11a): v2's options verbatim plus the four "
                              "V5.7.1 ablation arms (one switch each) and the control (identical to V5.7.1).",
           "vixana_core_v5_7_1@nostack": arm(nostack), "vixana_core_v5_7_1@noens": arm(noens),
           "vixana_core_v5_7_1@noscreen": arm(noscreen), "vixana_core_v5_7_1@noportfolio": arm(noportfolio),
           "vixana_core_v5_7_1@control": copy.deepcopy(core)}
    OPTIONS_FILE.write_text(json.dumps(out, indent=1))
    print(f"wrote {OPTIONS_FILE}")


def check_options() -> None:
    v2, mine = json.loads(V2_OPTIONS.read_text()), json.loads(OPTIONS_FILE.read_text())
    for k, v in v2.items():
        if k != "_design" and mine[k] != v:
            raise SystemExit(f"options block {k} differs from v2's")
    if mine["vixana_core_v5_7_1@control"] != v2["vixana_core_v5_7_1"]:
        raise SystemExit("control differs from V5.7.1")


def _git(*args: str) -> str:
    return subprocess.run(["git", *args], cwd=fe.REPO, capture_output=True, text=True, check=True).stdout.strip()


def identity() -> dict:
    return {"head": _git("rev-parse", "HEAD"), "v2_head": V2_HEAD,
            "backend_tree": _git("rev-parse", "HEAD:backend"), "v2_backend_tree": V2_BACKEND_TREE,
            "diff_vs_v2": _git("diff", "--name-status", V2_HEAD, "HEAD").splitlines(),
            "dirty": bool(_git("status", "--porcelain", "--", "backend", "tools", "docs/research")),
            "options_sha256": hashlib.sha256(OPTIONS_FILE.read_bytes()).hexdigest()}


def _check(ident: dict) -> None:
    if ident["dirty"]:
        raise SystemExit("uncommitted changes")
    if ident["backend_tree"] != V2_BACKEND_TREE:
        raise SystemExit("backend tree differs from v2's")
    for line in ident["diff_vs_v2"]:
        status, path = line.split("\t", 1)
        if status != "A" and not (status == "M" and path in CHANGED_ALLOWED):
            raise SystemExit(f"only added files (and the fd1 branch) are allowed on top of v2: {line}")


def specs(kind: str) -> list[dict]:
    from tools.research import fresh_descriptive as fd
    check_options()
    arms, budget, _ = PASSES[kind]
    rng = np.random.default_rng(SEED)
    out = []
    for r in fd.rows():
        for f in r["split"]["folds"]:
            for a in rng.permutation(arms).tolist():
                extra = {"h2o_heap_mb": H2O_HEAP_MB[r["stratum"]]} if a == "h2o" else {}
                out.append({"kind": "fd1", "did": r["did"], "fold": f, "system": a, "budget": budget,
                            "memory_mb": CAP_MB[r["stratum"]], "time_limit": WALL_S,
                            "cap_gib": CAP_MB[r["stratum"]] / 1024, "options_file": str(OPTIONS_FILE),
                            "bundle_extra": extra, "stratum": r["stratum"]})
    return out


def _machine() -> dict:
    mem = {k: int(v.split()[0]) for k, v in (x.split(":", 1) for x in open("/proc/meminfo"))
           if k in ("MemTotal", "MemAvailable", "SwapFree")}
    gpu = subprocess.run(["nvidia-smi", "--query-gpu=name,memory.used,memory.total,utilization.gpu",
                          "--format=csv,noheader"], capture_output=True, text=True, timeout=30).stdout.strip()
    return {"at": time.strftime("%Y-%m-%dT%H:%M:%S%z"), "meminfo_kb": mem, "gpu": gpu, "power": fe._power_state([2, 3])}


def run(kind: str) -> None:
    label = PASSES[kind][2]
    root = fe.REPO / "artifacts" / "research_runs" / label
    (root / "code_identity").mkdir(parents=True, exist_ok=True)
    with (root / "pass_start.jsonl").open("a") as fh:
        fh.write(json.dumps({**_machine(), "identity": identity()}) + "\n")
    for spec in specs(kind):
        name = f"dev_{spec['did']}_fold{spec['fold']}__{spec['system']}.json"
        if (root / "cell_env" / name).exists():
            continue
        if (root / "code_identity" / name).exists():
            with (root / "restarts.jsonl").open("a") as fh:
                fh.write(json.dumps({"cell": name, "at": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
                                     "rule": "an interrupted cell runs once more, logged as a runner fault (v2)"}) + "\n")
            if sum(json.loads(x)["cell"] == name for x in (root / "restarts.jsonl").read_text().splitlines()) > 1:
                raise SystemExit(f"{name} was interrupted twice: stop and report")
        ident = identity()
        _check(ident)
        (root / "code_identity" / name).write_text(json.dumps({**ident, "started": time.strftime("%Y-%m-%dT%H:%M:%S%z")}))
        fe.run_cells([spec], label)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("cmd", choices=["options", "plan", "identity", "run"])
    ap.add_argument("kind", nargs="?", choices=list(PASSES), default="300")
    a = ap.parse_args()
    if a.cmd == "options":
        write_options()
    elif a.cmd == "identity":
        print(json.dumps(identity(), indent=1))
    elif a.cmd == "plan":
        sp = specs(a.kind)
        print(len(sp), "cells")
        for s in sp[:10]:
            print(s["did"], s["fold"], s["system"], s["budget"], s["stratum"])
    else:
        run(a.kind)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
