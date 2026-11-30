"""cpu_screen_v1 B1b analysis (descriptive only, post-hoc, no keep decision). Registered before the first B1b cell.

    python3.14 docs/research/analysis/cpu_screen_b1b_analysis.py --out docs/research/cpu_screen_v1_b1b_result.json

Per unit: C3k vs C0 relative gain (registered sign convention of cpu_screen_analysis.rel), whether the Kumo lane fired
(a gpu~ member in the ensemble weights), its weight, memory.peak and serial wall time of each arm, oom_kill and victim
roles. Summary: won/lost/tied over units where both scored, non-tied median. Wall times are recorded as input to the
serial time check. A C3k cell that died at 6 GiB is reported as a result.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
import cpu_screen_analysis as A  # noqa: E402

ROOT = A.REPO / "artifacts/research_runs/cpu_screen_v1_b1b"
DIDS = [6, 12, 300, 1468, 1485, 4534, 40499, 46960, 46962]
ARMS = {"C0": "vixana_core_v5_7_1", "C3k": "vixana_core_v5_7_1k"}


def arm(did: int, system: str) -> dict:
    env = json.loads((ROOT / "cell_env" / f"dev_{did}_fold0__{system}.json").read_text())
    last = env["attempts"][-1]
    rec = json.loads((ROOT / f"dev_{did}" / "fold0" / system / "receipt.json").read_text())
    w = (rec.get("system_output") or {}).get("ensemble_weights") or {}
    lane = {k: v for k, v in w.items() if k.startswith("gpu~")}
    return {"verdict": env["verdict"], "status": rec["status"],
            "score": (rec.get("independent_score") or {}).get("value") if rec["status"] == "PASS" else None,
            "wall": rec["resources"]["wall_seconds"], "memory_peak_bytes": (last.get("kill_record") or {}).get("memory_peak_bytes"),
            "oom_kill": last.get("oom_kill", 0),
            "victims": [(v.get("role"), v.get("anon_rss_kb")) for v in (last.get("journal_kill") or {}).get("victims", [])],
            "lane_fired": bool(lane), "lane_weight": next(iter(lane.values()), None)}


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", required=True)
    a = ap.parse_args()
    ts = {t["did"]: t for t in A.tasks(DIDS)}
    rows = []
    for did in DIDS:
        c0, ck = arm(did, ARMS["C0"]), arm(did, ARMS["C3k"])
        both = c0["score"] is not None and ck["score"] is not None and c0["verdict"] == ck["verdict"] == "valid"
        rows.append({"did": did, "name": ts[did]["name"], "n": ts[did]["n"], "metric": ts[did]["metric"], "C0": c0,
                     "C3k": ck, "rel": A.rel(ck["score"], c0["score"], ts[did]["metric"]) if both else None})
    r = np.array([x["rel"] for x in rows if x["rel"] is not None])
    nz = r[np.abs(r) > A.EPS]
    res = {"note": "post-hoc, outside the ranking, descriptive only", "rows": rows,
           "units_scored_both": int(len(r)), "won": int((r > A.EPS).sum()), "lost": int((r < -A.EPS).sum()),
           "tied": int((np.abs(r) <= A.EPS).sum()), "nontied_median": float(np.median(nz)) if len(nz) else None,
           "lane_fired": sum(x["C3k"]["lane_fired"] for x in rows),
           "c3k_died": [x["did"] for x in rows if x["C3k"]["score"] is None],
           "wall_seconds": {x["did"]: {"C0": x["C0"]["wall"], "C3k": x["C3k"]["wall"]} for x in rows}}
    Path(a.out).write_text(json.dumps(res, indent=1, default=float))
    for x in rows:
        print(x["did"], x["name"], x["n"], "rel", None if x["rel"] is None else round(x["rel"], 4),
              "fired", x["C3k"]["lane_fired"], "w", x["C3k"]["lane_weight"],
              "peak GB", [round((x[k]["memory_peak_bytes"] or 0) / 1e9, 2) for k in ("C0", "C3k")],
              "wall", [round(x[k]["wall"]) for k in ("C0", "C3k")], "oom", [x[k]["oom_kill"] for k in ("C0", "C3k")],
              x["C3k"]["victims"])
    print({k: res[k] for k in ("units_scored_both", "won", "lost", "tied", "nontied_median", "lane_fired", "c3k_died")})


if __name__ == "__main__":
    main()
