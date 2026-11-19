import importlib.util, json, sys, collections
from pathlib import Path
REPO=Path('/home/shady/Vixana-V6-automl/.claude/worktrees/vixana-v6-ml-handoff-8698ec'); sys.path.insert(0,str(REPO))
spec=importlib.util.spec_from_file_location('v2a', REPO/'docs/research/analysis/v2_analysis.py'); m=importlib.util.module_from_spec(spec); spec.loader.exec_module(m)
from tools.research import vs_ag_v2
rows=vs_ag_v2.v2_rows(); root=Path('/home/shady/Vixana-V6-automl/.local-worktrees/v2-harness/artifacts/research_runs/v2_budget_60')
m.BUDGET=60
res=json.load(open(sys.argv[1]))['60']
for p in res['pairs']:
    if p['vs'].startswith('best') : print(p['line'],'vs AG best: tasks decided by failure penalty', p['pooled']['tasks_decided_by_failure_penalty'])
# where the time-rule failures are
for s in m.FINALS.values():
    c=collections.Counter(); walls=collections.defaultdict(list)
    for r in rows:
        for f in r['split']['folds']:
            x=m.load_cell(root,r['did'],f,s,True)
            if x.get('time_rule_failure'): c[r['stratum']]+=1
    print(s,'time-rule failures by stratum',dict(c))
# descriptive only, NOT registered: time rule off
m.BUDGET=10**9
d=m.evaluate(root,rows)
print('-- descriptive, time rule off (not registered) --')
for p in d['pairs']:
    q=p['pooled']; print(f"{p['line']:3} vs {p['vs']:22} W{q['won']:>2} L{q['lost']:>2} T{q['tied']:>2} med {q['median']*100:+.2f}%")
