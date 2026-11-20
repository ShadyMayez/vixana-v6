"""Descriptive figures A (average rank) and B (score against wall time), rules in
docs/research/v2_descriptive_figures_rule.md (committed 0ba94e1 before this script). Post hoc, descriptive."""
import json, sys
from pathlib import Path
import numpy as np
from scipy.stats import rankdata
REPO = Path(__file__).resolve().parents[3]; sys.path.insert(0, str(REPO))
from tools.research import vs_ag_v2
H = Path('/home/shady/Vixana-V6-automl/.local-worktrees/v2-harness/artifacts/research_runs')
ROOT = {60: H / 'v2_budget_60', 300: REPO / 'artifacts/research_runs/vs_autogluon_v2_run', 3600: H / 'v2_budget_3600'}
SYS = {"vixana_g1_2@final": "G-final", "vixana_core_v5_7_1": "V5.7.1", "autogluon163@raw": "AutoGluon best",
       "autogluon163gpu@raw": "AutoGluon extreme", "flaml280": "FLAML", "h2o": "H2O", "lightautoml": "LightAutoML",
       "mljar": "MLJAR"}
VIX = {"vixana_g1_2@final", "vixana_core_v5_7_1"}
SUB5 = ["vixana_g1_2@final", "vixana_core_v5_7_1", "autogluon163@raw", "autogluon163gpu@raw", "mljar"]
DIDS10 = [42585, 203, 41972, 48184, 43714, 41187, 42345, 40922, 42821, 43078]
ROWS = vs_ag_v2.v2_rows()


def cell(b, did, f, s):
    """(score or None, wall or None, ok_for_rank) from cell_env + receipt."""
    root = ROOT[b]
    rec = root / 'cell_env' / f'dev_{did}_fold{f}__{s}.json'
    j = json.loads(rec.read_text())
    rp = root / f'dev_{did}' / f'fold{f}' / s / 'receipt.json'
    if j['verdict'] != 'valid' or not rp.exists():
        return None, None, False
    d = json.loads(rp.read_text())
    w = d['resources']['wall_seconds']
    if d['status'] != 'PASS':
        return None, w, False
    sc = d['independent_score']['value']
    over = s in VIX and w > 1.2 * b
    return sc, w, not over


def fig_a():
    systems = list(SYS)
    per_task, complete = {s: [] for s in systems}, []
    for r in ROWS:
        hi = r['metric'] == 'roc_auc'
        fold_ranks, all_ok = [], True
        for f in r['split']['folds']:
            vals = []
            for s in systems:
                sc, w, ok = cell(300, r['did'], f, s)
                all_ok &= ok and sc is not None
                vals.append((-sc if hi else sc) if ok and sc is not None else np.inf)  # failures rank last
            fold_ranks.append(rankdata(vals, method='average'))
        m = np.mean(fold_ranks, axis=0)
        for s, v in zip(systems, m):
            per_task[s].append(v)
        if all_ok:
            complete.append({s: v for s, v in zip(systems, m)})
    out = {"tasks": len(ROWS), "mean_rank": {SYS[s]: float(np.mean(per_task[s])) for s in systems},
           "complete_tasks": len(complete),
           "mean_rank_failures_excluded": {SYS[s]: float(np.mean([c[s] for c in complete])) for s in systems}}
    for key, n in (("cd", len(ROWS)), ("cd_failures_excluded", len(complete))):
        out[key] = 3.031 * np.sqrt(8 * 9 / (6 * n))
    return out


def fig_b_panel(budgets, systems, rows, folds_override=None):
    pts = {}
    norm = {(s, b): [] for s in systems for b in budgets}
    walls = {(s, b): [] for s in systems for b in budgets}
    for r in rows:
        hi = r['metric'] == 'roc_auc'
        folds = folds_override or r['split']['folds']
        raw = {}
        for s in systems:
            for b in budgets:
                v = []
                for f in folds:
                    sc, w, _ = cell(b, r['did'], f, s)
                    if w is not None:
                        walls[(s, b)].append(w)
                    v.append(sc)
                raw[(s, b)] = v
        flat = [x for v in raw.values() for x in v if x is not None]
        best, worst = (max(flat), min(flat)) if hi else (min(flat), max(flat))
        span = (best - worst) if best != worst else None
        for k, v in raw.items():
            fs = [0.0 if x is None else (1.0 if span is None else (x - worst) / span) for x in v]
            norm[k].append(float(np.mean(fs)))
    for (s, b) in norm:
        pts[f"{SYS[s]}|{b}"] = {"score": float(np.mean(norm[(s, b)])), "median_wall": float(np.median(walls[(s, b)])),
                                "runs_with_wall": len(walls[(s, b)])}
    return pts


if __name__ == '__main__':
    res = {"rule": "docs/research/v2_descriptive_figures_rule.md (0ba94e1)", "A": fig_a(),
           "B_a": fig_b_panel([60, 300], list(SYS), ROWS),
           "B_b": fig_b_panel([300, 3600], SUB5, [r for r in ROWS if r['did'] in DIDS10], [0])}
    Path(sys.argv[1]).write_text(json.dumps(res, indent=1))
    print(json.dumps(res["A"], indent=1))
    for k in ("B_a", "B_b"):
        for n, p in sorted(res[k].items()):
            print(k, f"{n:24} score {p['score']:.3f} wall {p['median_wall']:8.1f} n={p['runs_with_wall']}")
