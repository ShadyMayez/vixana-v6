import json, numpy as np
from scipy.stats import friedmanchisquare, rankdata
import fair_recompute as F
CPU = ["vixana_core_v5_7_1@tb", "vixana_core_v5_7_1@tb_noicl", "autogluon163@raw", "flaml280", "h2o", "lightautoml", "mljar"]
GPU = ["vixana_g1_2@tb", "autogluon163gpu@raw", "kumo_only", "kumo_only@full"]
Q = {4: 2.569, 7: 2.949, 8: 3.031}
def table_scores(systems, mode):
    rows = []
    for r in F.ROWS:
        hi = r['metric'] == 'roc_auc'; vals = []; ok = True
        for s in systems:
            sc = [F.sc_of(F.g(r['did'], f, s), False) for f in range(5)]
            if any(x is None for x in sc):
                if mode == 'cc': ok = False; break
                vals.append(None)
            else:
                m = float(np.mean(sc)); vals.append(m if hi else -m)
        if not ok: continue
        rows.append(vals)
    R = []
    for vals in rows:
        worst = (min(v for v in vals if v is not None) - 1) if any(v is not None for v in vals) else 0.0
        v2 = [worst if v is None else v for v in vals]  # failure ranked last (ties among failed)
        R.append(rankdata([-x for x in v2]))
    R = np.array(R); return R
out = {}
for name, sy in (('CPU', CPU), ('GPU', GPU)):
    for mode in ('cc', 'failure_last'):
        R = table_scores(sy, mode); N, k = R.shape
        chi = friedmanchisquare(*[R[:, i] for i in range(k)])
        cd = Q[k] * np.sqrt(k * (k + 1) / (6 * N))
        out[f'{name}_{mode}'] = {'N': N, 'k': k, 'chi2': round(float(chi.statistic), 2), 'p': float(chi.pvalue), 'CD': round(float(cd), 3),
                                 'mean_rank': {s: round(float(x), 3) for s, x in zip(sy, R.mean(0))}}
        print(name, mode, out[f'{name}_{mode}'])
json.dump(out, open('fair_ranks.json', 'w'), indent=1)
