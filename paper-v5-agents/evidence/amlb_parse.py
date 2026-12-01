"""Parse AMLB (Gijsbers et al., JMLR 2024) 1 h result tables 4-5, 8-9, 12-13 (pdftotext -raw pages 38-39, 42-43, 46-47)."""
import json, re, sys
VAL = re.compile(r'^(-|\d[\d.e+]*\([\d.e+]+\))$')
def parse(page):
    import subprocess
    pdf = sys.argv[1] if len(sys.argv) > 1 else 'paper/automl-papers/pdf/2022_amlb.pdf'
    lines = subprocess.run(['pdftotext', '-f', str(page), '-l', str(page), '-raw', pdf, '-'], capture_output=True,
                           text=True, check=True).stdout.splitlines()
    head = next(l for l in lines if l.startswith('framework')).split()[1:]
    rows, cur = {}, None
    for l in lines:
        t = l.split()
        if t and t[0].isdigit() and len(t[0]) >= 1 and len(t) > 2 and not VAL.match(t[1]):
            cur = int(t[0]); rows[cur] = {"name": t[1], "vals": []}; t = t[2:]
        elif cur is None:
            continue
        for x in t:
            if VAL.match(x):
                rows[cur]["vals"].append(x)
            elif x.isdigit():
                rows[cur].setdefault("fails", {})[len(rows[cur]["vals"])] = int(x)  # fail count precedes its value
    out = {}
    for tid, r in rows.items():
        if len(r["vals"]) == len(head):
            out[tid] = {"name": r["name"], **dict(zip(head, r["vals"])), "fails": r.get("fails", {})}
    return out
res = {}
for pages, kind in (((38, 39), "binary"), ((42, 43), "multiclass"), ((46, 47), "regression")):
    for p in pages:
        for tid, r in parse(p).items():
            res.setdefault(kind, {}).setdefault(tid, {}).update(r)
json.dump(res, open('amlb_1h.json', 'w'), indent=1)
print({k: len(v) for k, v in res.items()})
