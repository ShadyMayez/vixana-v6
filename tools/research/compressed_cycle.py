"""Compressed accuracy cycle (docs/research/compressed_cycle_plan.md), RESEARCH_ONLY_NOT_PRODUCTION_QUALIFIED.

Amendment 1.1 reproducibility control. Both frozen arms are re-run on fold 0 of the 14 reserve tasks (28 cells) with
the unchanged final-evaluation runner (``final_eval.run_cells``: same gates, scopes, validity and AutoGluon-free
specs). If every score matches its final-evaluation receipt to within 1e-12, the receipts are the baseline. Otherwise
the full frozen baseline is re-run beside the new versions.

    python3.14 -m tools.research.compressed_cycle control    # run the 28 cells (serial, resumable)
    python3.14 -m tools.research.compressed_cycle compare    # compare with the final-evaluation receipts
"""
from __future__ import annotations

import json
import sys

from tools.research import final_eval as fe

CONTROL_LABEL = "compressed_cycle_control"
FROZEN = ("vixana_g1_2@final", "vixana_core_v5_7_1")
TOL = 1e-12


def control_specs() -> list[dict]:
    return [s for s in fe.final_specs() if s["kind"] == "reserve" and s["fold"] == 0 and s["system"] in FROZEN]


def _receipt(label: str, spec: dict) -> dict | None:
    p = fe.REPO / "artifacts" / "research_runs" / label / f"dev_{spec['did']}" / "fold0" / spec["system"] / "receipt.json"
    return json.loads(p.read_text()) if p.exists() else None


def compare() -> dict:
    rows, out = [], {"tolerance": TOL}
    for spec in control_specs():
        rec = fe.REPO / "artifacts" / "research_runs" / CONTROL_LABEL / "cell_env" / f"dev_{spec['did']}_fold0__{spec['system']}.json"
        verdict = json.loads(rec.read_text())["verdict"] if rec.exists() else "missing"
        old, new = _receipt(fe.LABEL, spec), _receipt(CONTROL_LABEL, spec)
        a = (old or {}).get("independent_score", {}).get("value") if old and old.get("status") == "PASS" else None
        b = (new or {}).get("independent_score", {}).get("value") if new and new.get("status") == "PASS" else None
        same_preds = None
        if old and new:
            po = (fe.REPO / "artifacts" / "research_runs" / fe.LABEL / f"dev_{spec['did']}" / "fold0" / spec["system"] / "predictions.json")
            pn = (fe.REPO / "artifacts" / "research_runs" / CONTROL_LABEL / f"dev_{spec['did']}" / "fold0" / spec["system"] / "predictions.json")
            if po.exists() and pn.exists():
                same_preds = json.loads(po.read_text())["predictions"] == json.loads(pn.read_text())["predictions"]
        match = a is not None and b is not None and abs(a - b) <= TOL  # route/members are checked in summary
        rows.append({"did": spec["did"], "system": spec["system"], "control_verdict": verdict, "final_score": a,
                     "control_score": b, "abs_diff": None if a is None or b is None else abs(a - b),
                     "score_match": match, "predictions_identical": same_preds,
                     "final_wall_s": ((old or {}).get("resources") or {}).get("wall_seconds"),
                     "control_wall_s": ((new or {}).get("resources") or {}).get("wall_seconds"),
                     "same_members": None if not (old and new) else
                     sorted(((old.get("system_output") or {}).get("ensemble_weights") or {}).items()) ==
                     sorted(((new.get("system_output") or {}).get("ensemble_weights") or {}).items()),
                     "final_route": ((old or {}).get("system_output") or {}).get("route"),
                     "control_route": ((new or {}).get("system_output") or {}).get("route")})
    out["rows"] = rows
    done = [r for r in rows if r["control_verdict"] != "missing"]
    out["summary"] = {"cells": len(rows), "done": len(done), "valid": sum(r["control_verdict"] == "valid" for r in done),
                      "score_match": sum(r["score_match"] for r in done),
                      "predictions_identical": sum(bool(r["predictions_identical"]) for r in done),
                      "same_route": sum(r["final_route"] == r["control_route"] for r in done),
                      "same_members": sum(bool(r["same_members"]) for r in done),
                      # Amendment 2: any difference in score (> 1e-12), route or members -> full interleaved baseline
                      "baseline_reusable": len(done) == len(rows) and all(
                          r["score_match"] and r["final_route"] == r["control_route"] and r["same_members"] for r in done)}
    return out


def main() -> int:
    cmd = sys.argv[1] if len(sys.argv) > 1 else "compare"
    if cmd == "control":
        fe.run_cells(control_specs(), CONTROL_LABEL)
        return 0
    res = compare()
    dest = fe.DOCS / "compressed_cycle_control.json"
    dest.write_text(json.dumps(res, indent=1, default=str))
    print(json.dumps(res["summary"], indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
