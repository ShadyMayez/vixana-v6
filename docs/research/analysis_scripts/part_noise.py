"""Reviewer note 3: the registered paired-bootstrap noise check (tools.research.vs_ag_losses.noise) on every lost
reserve pair. Reserve tasks take their spec from final_eval.RESERVE (Amendment 6), so vs_ag.specs is pointed at it."""
import json, sys
from pathlib import Path
sys.path.insert(0, "/home/shady/Vixana-V6-automl/.claude/worktrees/vixana-v6-ml-handoff-8698ec")
from tools.research import final_eval as fe, vs_ag, vs_ag_losses as vl  # noqa: E402

res = json.loads(Path(sys.argv[1]).read_text())["item19"]
root = fe.REPO / "artifacts" / "research_runs" / fe.LABEL
_orig_specs = vs_ag.specs
tasks = {t["did"]: t for t in fe.tasks() if t["part"] == sys.argv[3]}
out = []
for p in res["primary"]:
    r = p[sys.argv[3]]
    for row in r["rows"]:
        if row["vixana_better"] >= -1e-12:
            continue
        t = tasks[row["did"]]
        if t["spec"] is not None:
            vs_ag.specs = lambda rows, _s=t["spec"], _d=row["did"]: {_d: _s}
            rr = {"did": row["did"], "metric": row["metric"], "split": {"folds": t["folds"]}}
        else:
            vs_ag.specs = _orig_specs
            rr = {**t["row"], "metric": row["metric"], "split": {"folds": t["folds"]}}
        n = vl.noise(root, rr, r["a"], r["b"])
        out.append({"pair": p["pair"], "did": row["did"], "name": row["name"], "loss_pct": round(100 * row["vixana_better"], 3),
                    "noise": n})
        print(p["pair"][:40], row["did"], row["name"], f"{100*row['vixana_better']:+.2f}%", json.dumps(n), flush=True)
Path(sys.argv[2]).write_text(json.dumps(out, indent=1))
