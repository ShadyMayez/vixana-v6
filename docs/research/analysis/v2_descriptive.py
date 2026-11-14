"""Descriptive add-ons the reviewer asked for (11-14): by task type, tie tolerance, per-task outcomes.
Reads the registered result JSON only; nothing here changes the registered verdict."""
import json, sys
from statistics import median
from scipy.stats import wilcoxon

d = json.load(open(sys.argv[1] if len(sys.argv) > 1 else "docs/research/vs_autogluon_v2_result.json"))
TYPE = {"roc_auc": "binary", "log_loss": "multiclass"}
out = {"by_type": [], "tie_tolerance": [], "per_task": {}}
for p in d["pairs"]:
    rows = p["pooled"]["rows"]
    key = f"{p['line']} vs {p['system']}"
    for t in ("regression", "binary", "multiclass"):
        r = [x["vixana_better"] for x in rows if TYPE.get(x["metric"], "regression") == t]
        if r:
            out["by_type"].append({"pair": key, "type": t, "tasks": len(r), "won": sum(v > 1e-12 for v in r),
                                   "lost": sum(v < -1e-12 for v in r), "median": median(r)})
    for tol in (1e-12, 1e-3, 1e-2):
        r = [x["vixana_better"] for x in rows]
        nt = [v for v in r if abs(v) > tol]
        pv = wilcoxon(nt).pvalue if len(nt) >= 2 else None
        strata = {}
        for s in ("S", "M", "L"):
            rs = [x["vixana_better"] for x in rows if x["stratum"] == s]
            w, l = sum(v > tol for v in rs), sum(v < -tol for v in rs)
            strata[s] = "PASS" if w > l and median(rs) > 0 else "FAIL"
        out["tie_tolerance"].append({"pair": key, "tol": tol, "won": sum(v > tol for v in r),
                                     "lost": sum(v < -tol for v in r), "tied": sum(abs(v) <= tol for v in r),
                                     "wilcoxon_p": pv, "n": len(nt), "strata": strata})
    for x in rows:
        out["per_task"].setdefault(x["did"], {"name": x["name"], "stratum": x["stratum"], "metric": x["metric"]})[key] = x["vixana_better"]
json.dump(out, open(sys.argv[2] if len(sys.argv) > 2 else "docs/research/vs_autogluon_v2_descriptive.json", "w"), indent=1)
for b in out["by_type"]:
    print("TYPE", b["pair"], b["type"], b["tasks"], b["won"], b["lost"], f"{b['median']*100:+.2f}%")
for b in out["tie_tolerance"]:
    if b["tol"] > 1e-12:
        print("TOL", b["pair"], b["tol"], b["won"], b["lost"], b["tied"], b["wilcoxon_p"] and f"{b['wilcoxon_p']:.2g}", b["strata"])
