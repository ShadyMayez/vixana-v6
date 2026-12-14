import importlib.util, json, sys
from pathlib import Path
REPO=Path('/home/shady/Vixana-V6-automl/.claude/worktrees/vixana-v6-ml-handoff-8698ec'); sys.path.insert(0,str(REPO))
spec=importlib.util.spec_from_file_location('v2a', REPO/'docs/research/analysis/v2_analysis.py'); m=importlib.util.module_from_spec(spec); spec.loader.exec_module(m)
from tools.research import vs_ag_v2
rows=vs_ag_v2.v2_rows()
out={}
for b,root in ((60,'/home/shady/Vixana-V6-automl/.local-worktrees/v2-harness/artifacts/research_runs/v2_budget_60'),(300,str(REPO/'artifacts/research_runs/vs_autogluon_v2_run'))):
    m.BUDGET=b; out[b]=m.evaluate(Path(root), rows)
Path(sys.argv[1]).write_text(json.dumps(out, indent=1, default=str))
for b in (60,300):
    print('== budget',b,'complete',out[b]['complete'],'all5',out[b]['all_five_systems'])
    for p in out[b]['pairs']:
        q=p['pooled']; print(f"{p['line']:3} vs {p['vs']:22} W{q['won']:>2} L{q['lost']:>2} T{q['tied']:>2} med {q['median']*100:+.2f}% p={q['wilcoxon_p'] and round(q['wilcoxon_p'],4)} strata={[p['strata'][s]['won'].__str__()+'/'+p['strata'][s]['lost'].__str__() for s in 'SML']} lim={q['limited_tasks']} fails={q['failures']} beats={p['beats']}")
    for s,a in out[b]['accounting'].items():
        print('  ',s, {k:a.get(k) for k in ('cells','failed','machine_limited','runner_fault','time_rule_failures','time_rule_pass')}, a.get('wall') and {k:round(v,1) for k,v in a['wall'].items()})
