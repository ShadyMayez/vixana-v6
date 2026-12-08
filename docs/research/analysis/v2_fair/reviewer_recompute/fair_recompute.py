"""Independent recompute of v2_fair_v1 (reviewer). Reads receipts only."""
import json, sys, itertools
from pathlib import Path
import numpy as np
from scipy.stats import wilcoxon, friedmanchisquare
W = Path('/home/shady/Vixana-V6-automl/.claude/worktrees/epic-benz-9f550d/.local-worktrees/v2-fair')
sys.path.insert(0, str(W))
from tools.research import vs_ag_v2
ROWS = vs_ag_v2.v2_rows()
FAIR = W / 'artifacts/research_runs/v2_fair_v1'
V2 = Path('/home/shady/Vixana-V6-automl/.claude/worktrees/vixana-v6-ml-handoff-8698ec/artifacts/research_runs/vs_autogluon_v2_run')
SEEDS = {1: W / 'artifacts/research_runs/v2_fair_v1_seed1', 2: W / 'artifacts/research_runs/v2_fair_v1_seed2'}
NEW = ["vixana_g1_2@tb", "vixana_core_v5_7_1@tb", "vixana_g1_2@tb_icl", "kumo_only", "vixana_core_v5_7_1@tb_noicl", "kumo_only@full"]
COMP = ["autogluon163@raw", "autogluon163gpu@raw", "flaml280", "h2o", "lightautoml", "mljar"]
B = 300.0
G, C = "vixana_g1_2@tb", "vixana_core_v5_7_1@tb"
LEAK = {46723, 46772, 1115, 40601, 46630}

def cell(root, did, f, s):
    e = root / 'cell_env' / f'dev_{did}_fold{f}__{s}.json'
    if not e.exists():
        return None
    j = json.loads(e.read_text())
    rp = root / f'dev_{did}' / f'fold{f}' / s / 'receipt.json'
    r = json.loads(rp.read_text()) if rp.exists() else {}
    st = (j['attempts'][-1] or {}).get('status')
    sc = (r.get('independent_score') or {}).get('value') if (j['verdict'] == 'valid' and r.get('status') == 'PASS') else None
    wall = (r.get('resources') or {}).get('wall_seconds')
    kind = 'ok' if sc is not None else ('machine-limited' if j['verdict'] != 'valid' else 'failed')
    return {'score': sc, 'wall': wall, 'kind': kind, 'verdict': j['verdict'], 'status': st}

def get(did, f, s):
    if s in COMP and f in (0, 1, 2):
        return cell(V2, did, f, s)
    return cell(FAIR, did, f, s)

CACHE = {}
def g(did, f, s):
    k = (did, f, s)
    if k not in CACHE:
        CACHE[k] = get(did, f, s)
    return CACHE[k]

def sc_of(c, timerule):
    if c is None or c['score'] is None:
        return None
    if timerule and c['wall'] is not None and c['wall'] > 1.2 * B:
        return None
    return c['score']

def rel(x, y, hi):
    return ((x - y) / abs(y) if hi else (y - x) / abs(y)) if y else 0.0

def pair_d(a, b, policy='cc', timerule=False, drop=frozenset(), folds=(0, 1, 2, 3, 4)):
    """policy: 'cc' complete case, or imputation fraction (0,.05,.1,.2)."""
    out = {}
    for r in ROWS:
        if r['did'] in drop:
            continue
        hi = r['metric'] == 'roc_auc'
        xs, ys, bad = [], [], False
        for f in folds:
            x, y = sc_of(g(r['did'], f, a), timerule), sc_of(g(r['did'], f, b), timerule)
            if x is None and y is None:
                continue
            if x is None or y is None:
                if policy == 'cc':
                    bad = True; break
                p = policy
                if x is None: x = y * ((1 - p) if hi else (1 + p))
                if y is None: y = x * ((1 - p) if hi else (1 + p))
            xs.append(x); ys.append(y)
        if bad or not xs:
            continue
        out[r['did']] = rel(np.mean(xs), np.mean(ys), hi)
    return out

def stats(d, eq=0.001, boot=True):
    v = np.array(list(d.values()))
    if len(v) == 0:
        return {'n': 0}
    w = int((v > eq).sum()); l = int((v < -eq).sum())
    med = float(np.median(v))
    res = {'n': len(v), 'W': w, 'L': l, 'T': len(v) - w - l, 'W05': int((v > .005).sum()), 'L05': int((v < -.005).sum()),
           'median_pct': round(med * 100, 3)}
    nz = v[v != 0]
    res['p'] = float(wilcoxon(nz).pvalue) if len(nz) > 1 else None
    if boot:
        rng = np.random.default_rng(20261203)
        idx = rng.integers(0, len(v), size=(10000, len(v)))
        meds = np.median(v[idx], axis=1)
        res['ci_pct'] = [round(float(np.percentile(meds, 2.5)) * 100, 3), round(float(np.percentile(meds, 97.5)) * 100, 3)]
    return res

def holm(ps):
    m = len(ps); order = sorted(range(m), key=lambda i: ps[i]); adj = [None] * m; run = 0
    for k, i in enumerate(order):
        run = max(run, min(1.0, (m - k) * ps[i])); adj[i] = run
    return adj

ARMS = NEW + COMP
PAIRS = []
for a in (G, C):
    for b in ARMS:
        if b != a and (b, a) not in PAIRS:
            PAIRS.append((a, b))

if __name__ == '__main__':
    out = {'pairs': {}, 'sens': {}}
    # cell accounting
    acc = {}
    for s in ARMS:
        k = {'ok': 0, 'failed': 0, 'machine-limited': 0, 'missing': 0, 'over_B': 0, 'over_1.2B': 0}
        for r in ROWS:
            for f in range(5):
                c = g(r['did'], f, s)
                if c is None: k['missing'] += 1; continue
                k[c['kind']] += 1
                if c['score'] is not None and c['wall']:
                    k['over_B'] += c['wall'] > B; k['over_1.2B'] += c['wall'] > 1.2 * B
        acc[s] = k
    out['accounting'] = acc
    prim = []
    for a, b in PAIRS:
        st = stats(pair_d(a, b)); prim.append(st.get('p') if st.get('p') is not None else 1.0)
        out['pairs'][f'{a} vs {b}'] = st
    adj = holm(prim)
    for (a, b), h in zip(PAIRS, adj):
        out['pairs'][f'{a} vs {b}']['holm_p'] = h
    out['holm_m'] = len(PAIRS)
    # sensitivity
    for a, b in PAIRS:
        key = f'{a} vs {b}'; s = {}
        for pol in (0.0, 0.05, 0.10, 0.20):
            st = stats(pair_d(a, b, policy=pol), boot=False); s[f'impute{int(pol*100)}'] = {k: st[k] for k in ('n', 'W', 'L', 'T', 'median_pct', 'p')}
        st = stats(pair_d(a, b, timerule=True), boot=False); s['cc_timerule'] = {k: st.get(k) for k in ('n', 'W', 'L', 'T', 'median_pct', 'p')}
        st = stats(pair_d(a, b, drop=frozenset(LEAK))); s['cc_noleak'] = {k: st.get(k) for k in ('n', 'W', 'L', 'T', 'median_pct', 'p', 'ci_pct')}
        # sign flips per table between cc and impute10
        d0 = pair_d(a, b); d10 = pair_d(a, b, policy=0.10); d20 = pair_d(a, b, policy=0.20)
        s['tables_sign_change'] = sorted(t for t in d10 if t in d0 and np.sign(d0[t]) != np.sign(d10[t]) or (t in d20 and t in d0 and np.sign(d0[t]) != np.sign(d20[t])))
        s['tables_only_under_imputation'] = sorted(set(d10) - set(d0))
        out['sens'][key] = s
    json.dump(out, open(sys.argv[1] if len(sys.argv) > 1 else 'fair_out.json', 'w'), indent=1, default=float)
    for k, v in out['pairs'].items():
        print(k, {x: v.get(x) for x in ('n', 'W', 'L', 'T', 'median_pct', 'ci_pct', 'p', 'holm_p')})
