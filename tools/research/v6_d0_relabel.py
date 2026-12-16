"""RESEARCH_ONLY: move D0 records that ran at a pressure cap into their cap label (fix 2026-12-16).

Before the record-name fix, a pressure cell (3-6 GiB) and the 8 GiB grid cell of the same (table, fold, system) wrote
to the same record under ``v6_0_d0``; whichever came first in the seeded order ran, the rest were skipped. Each record
is still one real cell at the cap its receipt states (``isolation.cgroup_memory_max_mb``). This moves every record
whose cap is not the main cap to ``v6_0_d0_cap<cap>`` (record json and run folder), so the runner skips exactly the
cells that really ran and runs the rest. Moves only, never deletes; writes a manifest.

    python3.14 -m tools.research.v6_d0_relabel            # dry run: prints the plan
    python3.14 -m tools.research.v6_d0_relabel --apply    # moves, writes docs/research/v6_0_d0_relabel.json
"""
from __future__ import annotations

import argparse
import json
import shutil
from collections import Counter
from pathlib import Path

from tools.research import final_eval as fe
from tools.research import v6_grid as g

RUNS = fe.REPO / "artifacts" / "research_runs"
MANIFEST = g.DOCS / "v6_0_d0_relabel.json"


def _parse(name: str) -> tuple[int, int, str]:
    head, system = name[:-5].split("__", 1)  # dev_<did>_fold<f>
    did, fold = head[4:].split("_fold")
    return int(did), int(fold), system


def plan_moves() -> list[dict]:
    first_cap: dict[tuple[str, int, int, str], int] = {}  # old key -> cap of the first spec in run order
    for s in g.specs():
        old = (g.LABEL + ("" if s["budget"] == g.BUDGET_S else f"_b{s['budget']}"), s["did"], s["fold"], s["system"])
        first_cap.setdefault(old, s["memory_mb"])
    moves = []
    for label in (g.LABEL, f"{g.LABEL}_b60"):
        env = RUNS / label / "cell_env"
        for rec in sorted(env.glob("*.json")) if env.exists() else ():
            did, fold, system = _parse(rec.name)
            run = RUNS / label / f"dev_{did}" / f"fold{fold}" / system
            receipt = run / "receipt.json"
            cap, source = None, "receipt"
            if receipt.exists():
                cap = json.loads(receipt.read_text()).get("isolation", {}).get("cgroup_memory_max_mb")
            if cap is None:
                cap, source = first_cap.get((label, did, fold, system)), "first spec in run order (no receipt)"
            if cap is None or cap == g.MAIN_CAP_MB:
                continue
            dest = label + f"_cap{cap}"
            moves.append({"record": str(rec.relative_to(RUNS)), "run": str(run.relative_to(RUNS)) if run.exists() else None,
                          "to_label": dest, "cap_mb": cap, "cap_source": source,
                          "verdict": json.loads(rec.read_text()).get("verdict")})
    return moves


def apply(moves: list[dict]) -> None:
    for m in moves:
        src = RUNS / m["record"]
        dst = RUNS / m["to_label"] / "cell_env" / src.name
        if dst.exists():
            raise SystemExit(f"target exists, nothing moved after this point: {dst}")
        dst.parent.mkdir(parents=True, exist_ok=True)
        if m["run"]:
            rsrc = RUNS / m["run"]
            rdst = RUNS / m["to_label"] / Path(m["run"]).relative_to(Path(m["run"]).parts[0])
            rdst.parent.mkdir(parents=True, exist_ok=True)
            shutil.move(str(rsrc), str(rdst))
        shutil.move(str(src), str(dst))
    MANIFEST.write_text(json.dumps(moves, indent=1))


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--apply", action="store_true")
    moves = plan_moves()
    print(len(moves), "records to move;", dict(Counter(m["to_label"] for m in moves)),
          dict(Counter(m["cap_source"] for m in moves)))
    if ap.parse_args().apply:
        apply(moves)
        print("moved; manifest", MANIFEST)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
