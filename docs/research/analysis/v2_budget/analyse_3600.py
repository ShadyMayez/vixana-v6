"""1 h pass of v2_budget_sensitivity_v1 (registration §3-§4): the 10 drawn tasks, fold 0, beside the v2 300 s cells
of the same tasks and fold. v2_analysis.py unchanged; only BUDGET, the task list and the fold list are set.
No p-value is reported (registration §4: no significance claim at 1 h)."""
import copy, importlib.util, json, sys
from pathlib import Path
REPO = Path('/home/shady/Vixana-V6-automl/.claude/worktrees/vixana-v6-ml-handoff-8698ec'); sys.path.insert(0, str(REPO))
spec = importlib.util.spec_from_file_location('v2a', REPO / 'docs/research/analysis/v2_analysis.py')
m = importlib.util.module_from_spec(spec); spec.loader.exec_module(m)
from tools.research import vs_ag_v2
DIDS = [42585, 203, 41972, 48184, 43714, 41187, 42345, 40922, 42821, 43078]  # registration §3 draw
COMPS = {"AutoGluon best (CPU)": "autogluon163@raw", "AutoGluon extreme (GPU)": "autogluon163gpu@raw", "MLJAR 1.3.2": "mljar"}
rows = []
for r in vs_ag_v2.v2_rows():
    if r["did"] in DIDS:
        r = copy.deepcopy(r); r["split"]["folds"] = [0]; rows.append(r)
assert sorted(r["did"] for r in rows) == sorted(DIDS)
ROOTS = {3600: Path('/home/shady/Vixana-V6-automl/.local-worktrees/v2-harness/artifacts/research_runs/v2_budget_3600'),
         300: REPO / 'artifacts/research_runs/vs_autogluon_v2_run'}
out = {}
for b, root in ROOTS.items():
    m.BUDGET = b
    res = {"pairs": [], "accounting": m.accounting(root, rows)}
    for line, v in m.FINALS.items():
        for title, comp in COMPS.items():
            p = m.pair(root, rows, v, comp, None, False)
            p.pop("wilcoxon_p"); p.pop("wilcoxon_n")
            res["pairs"].append({"line": line, "vs": title, **p})
    out[b] = res
Path(sys.argv[1]).write_text(json.dumps(out, indent=1, default=str))
for b in (300, 3600):
    print('== budget', b)
    for p in out[b]['pairs']:
        print(f"{p['line']:3} vs {p['vs']:24} W{p['won']:>2} L{p['lost']:>2} T{p['tied']:>2} med {p['median']*100:+.2f}% "
              f"n={p['tasks']} fails={p['failures']} by_penalty={p['tasks_decided_by_failure_penalty']} lim={p['limited_tasks']} unfinished={p['unfinished']}")
    for s, a in out[b]['accounting'].items():
        if s in ('vixana_g1_2@final', 'vixana_core_v5_7_1', 'autogluon163@raw', 'autogluon163gpu@raw', 'mljar'):
            print('  ', s, {k: a.get(k) for k in ('cells', 'failed', 'machine_limited', 'runner_fault', 'time_rule_pass')},
                  a.get('wall') and {k: round(v, 1) for k, v in a['wall'].items()})
