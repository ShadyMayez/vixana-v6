import json, numpy as np
import fair_recompute as F
SA = ["vixana_g1_2@tb", "vixana_core_v5_7_1@tb", "autogluon163@raw"]
def seedcell(seed, did, s):
    if seed == 0: return F.g(did, 0, s)
    return F.cell(F.SEEDS[seed], did, 0, s)
out = {'seed': {}, 'fold_sd': {}, 'p3': {}}
# per-system relative seed SD (score), fold-0
for s in SA:
    rs = []; excl = []
    for r in F.ROWS:
        v = [seedcell(k, r['did'], s) for k in (0, 1, 2)]
        if any(c is None or c['score'] is None for c in v):
            excl.append((r['did'], [None if c is None else c['kind'] for c in v])); continue
        x = np.array([c['score'] for c in v]); rs.append(float(np.std(x, ddof=1) / abs(np.mean(x)) * 100))
    out['seed'][s] = {'n': len(rs), 'median_rel_sd_pct': round(float(np.median(rs)), 4), 'max_rel_sd_pct': round(float(max(rs)), 3), 'zero_sd_tables': int(sum(1 for v in rs if v == 0)), 'excluded': excl}
# seed spread of the pair d (fold 0) vs fold spread of d
def dfold(a, b, did, f, hi, getter):
    x, y = getter(a), getter(b)
    if x is None or y is None or x['score'] is None or y['score'] is None: return None
    return F.rel(x['score'], y['score'], hi)
for a, b in (("vixana_g1_2@tb", "autogluon163@raw"), ("vixana_core_v5_7_1@tb", "autogluon163@raw"), ("vixana_g1_2@tb", "vixana_core_v5_7_1@tb")):
    seed_sd, fold_sd = [], []
    for r in F.ROWS:
        hi = r['metric'] == 'roc_auc'
        ds = [dfold(a, b, r['did'], 0, hi, lambda s, k=k: seedcell(k, r['did'], s)) for k in (0, 1, 2)]
        if all(d is not None for d in ds): seed_sd.append(np.std(ds, ddof=1) * 100)
        df = [dfold(a, b, r['did'], f, hi, lambda s, f=f: F.g(r['did'], f, s)) for f in range(5)]
        if all(d is not None for d in df): fold_sd.append(np.std(df, ddof=1) * 100)
    out['fold_sd'][f'{a} vs {b}'] = {'seed_sd_of_d_median_pp': round(float(np.median(seed_sd)), 3), 'n_seed': len(seed_sd),
                                    'fold_sd_of_d_median_pp': round(float(np.median(fold_sd)), 3), 'n_fold': len(fold_sd)}
# p3
P3T = [42821, 45913, 46026, 46288, 47287]
for s in ("autogluon163gpu@cap12", "vixana_g1_2@tb_cap12"):
    d = {}
    for t in P3T:
        d[t] = [F.cell(F.FAIR, t, f, s)['kind'] for f in range(5)]
    out['p3'][s] = d
# G-final@tb_cap12 vs G-final@tb at normal cap, same tables, and vs AG extreme (raw and cap12)
rows = {r['did']: r for r in F.ROWS}
cmp = {}
for t in P3T:
    hi = rows[t]['metric'] == 'roc_auc'
    a = [F.sc_of(F.cell(F.FAIR, t, f, "vixana_g1_2@tb_cap12"), False) for f in range(5)]
    b = [F.sc_of(F.g(t, f, "vixana_g1_2@tb"), False) for f in range(5)]
    pairs = [(x, y) for x, y in zip(a, b) if x is not None and y is not None]
    cmp[t] = {'cap12_scored': sum(x is not None for x in a), 'normal_scored': sum(x is not None for x in b),
              'd_cap12_vs_normal_pct': round(F.rel(np.mean([p[0] for p in pairs]), np.mean([p[1] for p in pairs]), hi) * 100, 4) if pairs else None,
              'walls_cap12': [round(F.cell(F.FAIR, t, f, "vixana_g1_2@tb_cap12")['wall'] or 0) for f in range(5)]}
out['p3']['gfinal_cap12_vs_normal'] = cmp
json.dump(out, open('fair_seeds_p3.json', 'w'), indent=1, default=str)
print(json.dumps(out, indent=1, default=str)[:4000])
