"""V5-Agents (docs/openml_benchmark_real_results.json, mean of 10 holdout folds) against the AMLB 1 h published means.
Ties at the published precision: V5's mean is rounded to the same number of significant digits as the published value."""
import json, math, sys
v5 = json.load(open(sys.argv[1]))
amlb = json.load(open(sys.argv[2] if len(sys.argv) > 2 else 'amlb_1h.json'))
def mean_of(s):
    if s == '-': return None
    return float(s.split('(')[0])
def sig(s):
    m = s.split('(')[0]
    if 'e' in m:
        return len(m.split('e')[0].replace('.', '').lstrip('0'))
    d = m.replace('.', '').lstrip('0')
    return len(d) if '.' in m and m.startswith('0') else len(m.replace('.', ''))
def rnd(x, ref):
    if 'e' not in ref.split('(')[0] and '.' in ref.split('(')[0]:
        return round(x, len(ref.split('(')[0].split('.')[1]))
    n = sig(ref)
    return float(f"{x:.{n}g}")
cols = ['AutoGluon(B)', 'AutoGluon(HQ)', 'flaml', 'H2OAutoML', 'lightautoml', 'MLJAR(B)', 'RandomForest', 'TunedRandomForest*', 'constantpredictor']
tally = {c: [0, 0, 0] for c in cols}
rows = []
for t in v5:
    kind = t['task_type']; tid = str(t['openml_task_id'])
    a = amlb[kind].get(tid)
    if a is None:
        print('missing', t['name'], tid); continue
    sc = [s for s in t['scores'] if s is not None]
    m = sum(sc) / len(sc)
    hi = t['primary_metric'] == 'roc_auc'
    row = {'task': t['name'], 'tid': tid, 'metric': t['primary_metric'], 'v5_mean': m, 'folds': len(sc)}
    for c in cols:
        ref = a.get(c)
        if ref is None or mean_of(ref) is None:
            row[c] = None; continue
        v, p = rnd(m, ref), mean_of(ref)
        better = (v > p) if hi else (v < p)
        worse = (v < p) if hi else (v > p)
        k = 0 if better else (1 if worse else 2)
        tally[c][k] += 1
        row[c] = {'published': ref, 'v5_rounded': v, 'v5': ['better', 'worse', 'tie'][k]}
    import statistics
    sd = statistics.stdev(sc)
    pub_sd = float(a['AutoGluon(B)'].split('(')[1].rstrip(')'))
    row.update({'v5_sd': sd, 'agb_sd': pub_sd, 'v5_sd_larger': sd > pub_sd,
                'v5_val_zero_folds': sum(1 for v in (t.get('val_scores') or []) if v == 0.0)})
    rows.append(row)
sd_larger = sum(r['v5_sd_larger'] for r in rows)
json.dump({'rows': rows, 'tally_better_worse_tie': tally, 'v5_fold_sd_larger_than_autogluon_b': sd_larger,
           'tasks': len(rows)}, open('v5_vs_amlb_1h.json', 'w'), indent=1)
print('V5 fold sd larger than AutoGluon(B) published sd on', sd_larger, 'of', len(rows))
for c, (b, w, ti) in tally.items():
    print(f'{c:20s} V5 better {b:2d}  worse {w:2d}  tie {ti:2d}')
for r in rows:
    print(r['task'], round(r['v5_mean'], 4), r['AutoGluon(B)']['published'], r['AutoGluon(B)']['v5'])


# Pairable subsets (reviewer, 2026-12-01): only tasks run on AMLB's official OpenML folds can be set beside the AMLB
# means; the sensitivity subset also drops every task with a fold rescued by the driver's emergency estimator (logs) or
# carrying its signature in the result file (validation score 0.0).
if len(sys.argv) > 3:
    logs = json.load(open(sys.argv[3]))["tasks"]
    def subset_tally(names):
        t = {c: [0, 0, 0] for c in cols}
        for r in rows:
            if r['task'] in names:
                for c in cols:
                    if r[c]:
                        t[c][['better', 'worse', 'tie'].index(r[c]['v5'])] += 1
        return t
    official = [n for n, o in logs.items() if o['official_splits']]
    clean = [n for n in official if logs[n]['emergency_folds'] == 0
             and not next(r for r in rows if r['task'] == n)['v5_val_zero_folds']]
    subsets = {"official_splits": {"tasks": official, "tally": subset_tally(official)},
               "official_no_rescue": {"tasks": clean, "tally": subset_tally(clean)}}
    d = json.load(open('v5_vs_amlb_1h.json')); d["subsets"] = subsets
    json.dump(d, open('v5_vs_amlb_1h.json', 'w'), indent=1)
    for k, v in subsets.items():
        print(k, len(v["tasks"]), {c: tuple(x) for c, x in v["tally"].items()})
