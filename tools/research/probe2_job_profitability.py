"""RESEARCH_ONLY probe 2 (CPU plan, phase 0): why V5.7.1 loses on Job_Profitability (OpenML 44311) in v2.
Reads the v2 receipts and the registered splits; v2 itself is spent, this is a loss case study only."""
import json
from pathlib import Path

import numpy as np

from tools.research import vs_ag, vs_ag_v2
from tools.research.dev_suite import load_dev

DID, ROOT = 44311, Path("artifacts/research_runs/vs_autogluon_v2_run/dev_44311")
SYS = ["vixana_core_v5_7_1", "vixana_g1_2@final", "autogluon163@raw", "flaml280", "mljar", "h2o", "lightautoml"]
row = next(r for r in vs_ag_v2.v2_rows() if r["did"] == DID)
data = load_dev(DID, vs_ag.specs([row])[DID])
splits = vs_ag.make_splits([row])(data)
print("data keys", list(data.keys()))

y = np.asarray(data["targets"], float)
res = {"target": {"n": len(y), "min": y.min(), "max": y.max(), "mean": y.mean(), "median": float(np.median(y)),
                  "share_negative": float((y < 0).mean()), "share_zero": float((y == 0).mean()),
                  "p01": float(np.quantile(y, .01)), "p99": float(np.quantile(y, .99)),
                  "skew": float(((y - y.mean()) ** 3).mean() / y.std() ** 3)},
       "features": {k: ("text/cat" if any(isinstance(v, str) for v in vals[:200]) else "num") for k, vals in data["features"].items()},
       "folds": {}}
for f in (0, 1, 2):
    tr, te = splits[f]
    ytr, yte = y[tr], y[te]
    fr = {"train_max_abs": float(np.abs(ytr).max()), "test_max_abs": float(np.abs(yte).max()),
          "test_rows_beyond_train_range": int(((yte > ytr.max()) | (yte < ytr.min())).sum()),
          "median_baseline_mae": float(np.abs(yte - np.median(ytr)).mean()), "systems": {}}
    order = np.argsort(-np.abs(yte - np.median(ytr)))
    for s in SYS:
        p = json.loads((ROOT / f"fold{f}" / s / "predictions.json").read_text())
        m = dict(zip(map(int, p["row_ids"]), np.asarray(p["predictions"], float).ravel()))
        pred = np.array([m[int(i)] for i in te])
        err = np.abs(pred - yte)
        top = np.sort(err)[::-1]
        fr["systems"][s] = {"mae": float(err.mean()), "share_from_top1pct_rows": float(top[:max(1, len(top) // 100)].sum() / err.sum()),
                            "mae_without_top10_target_rows": float(np.delete(err, order[:10]).mean()),
                            "pred_range": [float(pred.min()), float(pred.max())]}
    c = json.loads((ROOT / f"fold{f}" / "vixana_core_v5_7_1" / "child_output.json").read_text())
    fr["v5_7_1_weights"] = c["ensemble_weights"]
    fr["v5_7_1_log_target"] = c["config"].get("log_target")
    fr["v5_7_1_best_single"] = c["best_single"]
    res["folds"][f] = fr
Path("artifacts/research_runs/cpu_probe2").mkdir(parents=True, exist_ok=True)
Path("artifacts/research_runs/cpu_probe2/job_profitability.json").write_text(json.dumps(res, indent=1, default=float))
print(json.dumps(res["target"], default=float)); print(res["features"])
for f, fr in res["folds"].items():
    print(f, {k: v for k, v in fr.items() if k != "systems"})
    for s, v in fr["systems"].items():
        print("   ", s, {k: (round(x, 4) if isinstance(x, float) else x) for k, x in v.items()})

F = data["features"]
print("target name:", data["target"])
def arr(k):
    return np.array([np.nan if v is None else v for v in F[k]], float)
for a, b in [("Jobs_Gross_Margin", "Jobs_Total"), ("Jobs_Gross_Margin", "Jobs_Subtotal"), ("Income", "Jobs_Total"),
             ("Jobs_Total_Costs", "Jobs_Total")]:
    with np.errstate(all="ignore"):
        r = arr(a) / arr(b)
    ok = np.isfinite(r)
    print(a, "/", b, "exact share", float(np.mean(np.abs(r[ok] - y[ok]) < 1e-3)), "ok rows", int(ok.sum()))
with np.errstate(all="ignore"):
    m = arr("Jobs_Gross_Margin"); t = arr("Jobs_Total")
print("rows Jobs_Total==0:", int((t == 0).sum()), " target where total==0:", np.unique(y[t == 0])[:5])
