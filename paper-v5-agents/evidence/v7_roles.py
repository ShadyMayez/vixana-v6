"""V-7 role ablation and V-7b deliberation numbers (docs/v7/*.json), as used in the paper."""
import json
from pathlib import Path
R = Path(__file__).resolve().parents[2]
t = json.loads((R / "docs/v7/v7_contribution_table.json").read_text())
out = {"v7": {r["condition"]: {k: {"mean": v["mean_score"], "delta": v["mean_delta"], "metric": v["metric"]}
                               for k, v in r.get("per_study", {}).items()} for r in t["rows"]}, "seeds": t["seeds"]}
b = json.loads((R / "docs/v7/v7b_deliberation_result.json").read_text())
out["v7b"] = {"candidate_space_size": b["candidate_space_size"], "mean_scores": b["mean_scores"],
              "verdicts": {k: v["verdict"] for k, v in b["verdicts"].items()}}
Path(__file__).with_name("v7_roles.json").write_text(json.dumps(out, indent=1))
print(json.dumps(out, indent=1))
