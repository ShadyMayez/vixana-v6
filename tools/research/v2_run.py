"""RESEARCH_ONLY vs_autogluon_v2 run (registration §10 Amendment 3 and §11 Amendment 4).

The frozen finals (G-final, CPU V5.7.1) and six comparators on the 30 sealed tasks, folds 0-2, 300 s, 2 CPUs, one
cell at a time through ``final_eval.run_cells`` (kind "v2").

    python3.14 -m tools.research.v2_run options --mljar-mode Compete   # writes docs/research/vs_autogluon_v2_options.json
    python3.14 -m tools.research.v2_run plan [--smoke]                 # lists the cells, runs nothing
    python3.14 -m tools.research.v2_run register                       # v2 code record (once)
    python3.14 -m tools.research.v2_run run                            # all cells, only on the registered clean code
    python3.14 -m tools.research.v2_run smoke                          # Amendment 3 item 4: 2 design tables per type
"""

from __future__ import annotations

import argparse
import json
import subprocess
import time

import numpy as np

from tools.research import final_eval as fe
from tools.research import vs_ag_v2

LABEL = "vs_autogluon_v2_run"
OPTIONS_FILE = fe.DOCS / "vs_autogluon_v2_options.json"
CODE_RECORD = fe.DOCS / "vs_autogluon_v2_code.json"
CODE_DIRS = ("backend", "tools")
ORDER_SEED = 20261111  # registration §4: a seeded order per task and fold over the arms that run
ARMS = ["vixana_g1_2@final", "vixana_core_v5_7_1", "autogluon163@raw", "autogluon163gpu@raw",
        "flaml280", "h2o", "lightautoml", "mljar"]
GPU_ARMS = {"vixana_g1_2@final", "autogluon163gpu@raw"}
CAP_MB = {"S": 6144, "M": 6144, "L": 8192}  # §4: 6 GiB in S and M, 8 GiB in L
H2O_HEAP_MB = {"S": 4096, "M": 4096, "L": 5376}  # §10 reviewer (c): about two thirds of the cell cap
WALL_S = 1800


def write_options(mljar_mode: str) -> None:
    """Amendment 4 item 6: the two final blocks and the AutoGluon raw-strings blocks are copied verbatim from
    final_eval_options.json (diffed in ``check_options``); the four added systems use their runner defaults."""
    if mljar_mode not in ("Compete", "Perform"):
        raise SystemExit("mljar mode must be Compete or Perform (registered after the design-table check)")
    final = json.loads(fe.OPTIONS.read_text())
    out = {"_design": "vs_autogluon_v2 (registration §10-§11). Finals and AutoGluon blocks copied verbatim from "
                      "final_eval_options.json; per-stratum extras (H2O heap) are added by v2_run.specs.",
           "framework_budget": final["framework_budget"],
           **{k: final[k] for k in ("vixana_g1_2@final", "vixana_core_v5_7_1", "autogluon163@raw", "autogluon163gpu@raw")},
           "flaml280": {}, "h2o": {}, "lightautoml": {"lama_raw_strings": True}, "mljar": {"mljar_mode": mljar_mode}}
    OPTIONS_FILE.write_text(json.dumps(out, indent=1))
    print(f"wrote {OPTIONS_FILE}")


def check_options() -> None:
    final, v2 = json.loads(fe.OPTIONS.read_text()), json.loads(OPTIONS_FILE.read_text())
    for k in ("vixana_g1_2@final", "vixana_core_v5_7_1", "autogluon163@raw", "autogluon163gpu@raw", "framework_budget"):
        if final[k] != v2[k]:
            raise SystemExit(f"options block {k} differs from final_eval_options.json")
    if v2["framework_budget"] != 300:
        raise SystemExit("budget is not 300 s")


def specs(rows: list[dict] | None = None, arms: list[str] | None = None) -> list[dict]:
    """Per task (manifest order) and fold, the arms in a seeded permutation (seed 20261111)."""
    rng = np.random.default_rng(ORDER_SEED)
    rows = rows if rows is not None else vs_ag_v2.v2_rows()
    out = []
    for r in rows:
        for f in r["split"]["folds"]:
            order = rng.permutation(arms or ARMS).tolist()
            for a in order:
                extra = {"h2o_heap_mb": H2O_HEAP_MB[r["stratum"]]} if a == "h2o" else {}
                out.append({"kind": "v2", "did": r["did"], "fold": f, "system": a, "budget": vs_ag_v2.BUDGET_S,
                            "memory_mb": CAP_MB[r["stratum"]], "time_limit": WALL_S,
                            "cap_gib": CAP_MB[r["stratum"]] / 1024, "options_file": str(OPTIONS_FILE),
                            "bundle_extra": extra, "stratum": r["stratum"]})
    return out


# Design-table checks (registration §10: MLJAR mode; item 4: smoke). Never the sealed tables: corpus_v1 design split only.
DESIGN_BANDS = {"binary": ("S", "M", "M", "L"), "multiclass": ("S", "M", "M", "L"), "regression": ("S", "M", "M", "L")}


def _band(n: int) -> str:
    return "S" if n < 1000 else "M" if n < 10000 else "L"


def design_rows() -> list[dict]:
    """12 corpus_v1 design tables (4 per type: bands S, M, M, L); within a band the table with the smallest
    sha256(did) is taken, so no table is chosen by hand. n <= 100,000. Fold 0 only, v2's seeded split rule."""
    import hashlib
    pool = [r for r in json.loads((fe.DOCS / "corpus_v1.json").read_text())["datasets"]
            if r.get("split") == "design" and not r["excluded"] and r["n"] <= 100_000]
    out = []
    for group, bands in DESIGN_BANDS.items():
        taken: set[int] = set()
        for b in bands:
            cand = sorted((r for r in pool if r["group"] == group and _band(r["n"]) == b and r["did"] not in taken),
                          key=lambda r: hashlib.sha256(str(r["did"]).encode()).hexdigest())
            r = cand[0]
            taken.add(r["did"])
            out.append({"did": r["did"], "name": r["name"], "n": r["n"], "p": r["p"], "group": group, "stratum": b,
                        "metric": {"binary": "roc_auc", "multiclass": "log_loss", "regression": "mae"}[group],
                        "positive": "MINORITY" if group == "binary" else None,
                        "split": {"k": 5 if b == "S" else 10, "folds": [0], "seed": ORDER_SEED}})
    return out


def check_specs(kind: str) -> list[dict]:
    """'mljar': Compete and Perform on the 12 tables; 'smoke': flaml280, h2o, lightautoml on the 6 smoke tables (the
    S and first M table of each type), plus one cell of each of the two finals and the two AutoGluon arms on the first
    smoke table of the type binary; MLJAR's smoke cells are its mode-check cells in the chosen mode."""
    rows = design_rows()
    if kind == "mljar":
        base = [dict(s, system=f"mljar@{m}", bundle_extra={"mljar_mode": m}) for m in ("Compete", "Perform")
                for s in specs(rows, ["mljar"])]
    else:
        smoke = [r for g in DESIGN_BANDS for r in [x for x in rows if x["group"] == g][:2]]
        base = specs(smoke, ["flaml280", "h2o", "lightautoml"])
        base += specs(smoke[:1], ["vixana_g1_2@final", "vixana_core_v5_7_1", "autogluon163@raw", "autogluon163gpu@raw"])
    by_did = {r["did"]: r for r in rows}
    return [dict(s, row=by_did[s["did"]], min_disk_gb=15.0) for s in base]


def _git(*args: str) -> str:
    return subprocess.run(["git", *args], cwd=fe.REPO, capture_output=True, text=True, check=True).stdout.strip()


def code_identity() -> dict:
    return {"head": _git("rev-parse", "HEAD"), "trees": {d: _git("rev-parse", f"HEAD:{d}") for d in CODE_DIRS},
            "backend_automl_tree": _git("rev-parse", "HEAD:backend/automl"),
            "dirty": bool(_git("status", "--porcelain", "--", *CODE_DIRS))}


def register() -> None:
    if CODE_RECORD.exists():
        raise SystemExit(f"{CODE_RECORD} exists: the v2 code is registered once")
    ident = code_identity()
    if ident["dirty"]:
        raise SystemExit("backend/ or tools/ has uncommitted changes")
    check_options()
    CODE_RECORD.write_text(json.dumps({**ident, "registered": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
                                       "rule": "every v2 cell runs on these backend/ and tools/ trees, clean"}, indent=1))
    print(json.dumps(ident))


def run(label: str = LABEL, cell_specs: list[dict] | None = None, record: bool = True) -> None:
    reg = json.loads(CODE_RECORD.read_text()) if record else None
    root = fe.REPO / "artifacts" / "research_runs" / label
    ident_root = root / "code_identity"
    ident_root.mkdir(parents=True, exist_ok=True)
    for spec in (cell_specs if cell_specs is not None else specs()):
        name = f"dev_{spec['did']}_fold{spec['fold']}__{spec['system']}.json"
        if (root / "cell_env" / name).exists():
            continue
        ident = code_identity()
        if record and (ident["dirty"] or ident["trees"] != reg["trees"]):
            raise SystemExit(f"code identity differs from the registered code: {ident}")
        (ident_root / name).write_text(json.dumps({**ident, "started": time.strftime("%Y-%m-%dT%H:%M:%S%z")}))
        fe.run_cells([spec], label)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("cmd", choices=["options", "plan", "register", "run", "check", "design", "mljar-check", "smoke"])
    ap.add_argument("--mljar-mode", default=None)
    a = ap.parse_args()
    if a.cmd == "options":
        write_options(a.mljar_mode or "")
    elif a.cmd == "check":
        check_options()
    elif a.cmd == "plan":
        sp = specs()
        print(len(sp), "cells; first 10:")
        for s in sp[:10]:
            print(s["did"], s["fold"], s["system"], s["stratum"], s["bundle_extra"])
    elif a.cmd == "design":
        for r in design_rows():
            print(r["did"], r["name"], r["n"], r["group"], r["stratum"])
    elif a.cmd in ("mljar-check", "smoke"):
        k = "mljar" if a.cmd == "mljar-check" else "smoke"
        cs = check_specs(k)
        print(len(cs), "cells")
        run(f"vs_autogluon_v2_{k}", cs, record=False)
    elif a.cmd == "register":
        register()
    else:
        run()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
