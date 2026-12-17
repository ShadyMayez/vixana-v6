"""Reviewer recompute: v2_fair_v1 with kumo_v1 reruns in place (receipts only)."""
import json, sys
from pathlib import Path
import fair_recompute as fr
KUMO = Path('/home/shady/Vixana-V6-automl/.local-worktrees/v2-fair-kumo/artifacts/research_runs/v2_fair_v1_kumo')
_orig = fr.get
REPL = []
def get(did, f, s):
    if s in ('kumo_only', 'kumo_only@full') and (KUMO / 'cell_env' / f'dev_{did}_fold{f}__{s}.json').exists():
        c = fr.cell(KUMO, did, f, s); REPL.append((did, f, s, c['kind'])); return c
    return _orig(did, f, s)
fr.get = get
if __name__ == '__main__':
    sys.argv = [sys.argv[0], sys.argv[1]]
    exec(open(fr.__file__).read().split("if __name__ == '__main__':")[1].replace('\n    ', '\n'), fr.__dict__)
    print('replaced', len(REPL), {k: sum(1 for r in REPL if r[3] == k) for k in ('ok', 'failed', 'machine-limited')})
