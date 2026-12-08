import json, re, sys
import numpy as np, pandas as pd
from scipy import stats
H="/home/shady/Vixana-V6-automl/.claude/worktrees/vixana-v6-ml-handoff-8698ec/docs/research/"
rows=json.load(open(H+"vs_autogluon_v2.json"))["tasks"]+json.load(open(H+"vs_autogluon_v2_fill.json"))["tasks"]
C="/home/shady/.cache/openml/org/openml/www/datasets/{0}/dataset_{0}.pq"
out=[]
for r in rows:
    df=pd.read_parquet(C.format(r["did"]))
    y=df[r["target"]]
    yn=pd.to_numeric(y,errors="coerce") if r["group"]=="regression" else pd.Series(pd.factorize(y)[0])
    pos=np.arange(len(df))
    rho_pos=stats.spearmanr(pos,yn,nan_policy="omit").statistic
    flags=[]
    for c in df.columns:
        if c==r["target"]: continue
        s=df[c]
        if not pd.api.types.is_numeric_dtype(s): continue
        nun=s.nunique(dropna=True)
        idlike = nun>=0.95*len(df) and (np.allclose(s.dropna()%1,0))
        mono = s.is_monotonic_increasing or s.is_monotonic_decreasing
        namey = bool(re.search(r"(^|_)(id|idx|index|row|unnamed|no|number)($|_|\b)", str(c).lower()))
        if idlike or mono or namey:
            rho=stats.spearmanr(s,yn,nan_policy="omit").statistic
            flags.append({"col":str(c),"unique_frac":round(nun/len(df),3),"monotonic":bool(mono),"name_hint":namey,"rho_target":None if rho!=rho else round(float(rho),3)})
    out.append({"did":r["did"],"name":r["name"],"stratum":r["stratum"],"group":r["group"],"n":len(df),"rho_rowpos_target":round(float(rho_pos),3),"flags":flags})
    print(r["did"],r["name"][:28],r["stratum"],r["group"][:4],"rho(pos,y)=%.2f"%rho_pos, [(f["col"],f["unique_frac"],f["monotonic"],f["rho_target"]) for f in flags])
json.dump(out,open("index_audit.json","w"),indent=1)
