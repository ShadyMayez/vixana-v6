"""T9 diagnostic (stacking cycle, 2026-11-11; contaminated tasks, diagnosis only, never adoption): AutoGluon 1.6.3
import sys, os, copy, json, tempfile, shutil
import numpy as np, pandas as pd
from sklearn.model_selection import StratifiedKFold, KFold
from sklearn.metrics import roc_auc_score, mean_absolute_error
from autogluon.tabular import TabularPredictor
from autogluon.tabular.configs.zeroshot.zeroshot_portfolio_commercial_2026_08_05 import hyperparameter_portfolio_commercial_2026_08_05 as P
C = os.path.expanduser("~/.cache/openml/org/openml/www/datasets")
TASKS = {1046: ("state", "binary"), 46164: ("time", "regression"), 42738: ("status", "binary")}
did = int(sys.argv[1]); arms = sys.argv[2:]
target, kind = TASKS[did]
df = pd.read_parquet(f"{C}/{did}/dataset_{did}.pq")
y = df[target]
split = StratifiedKFold(5, shuffle=True, random_state=0) if kind == "binary" else KFold(5, shuffle=True, random_state=0)
tr, te = next(split.split(df, y.astype(str) if kind == "binary" else y))
base = copy.deepcopy(P["GBM"][0])
gens = base["ag.model_specific_feature_generator_kwargs"]["feature_generators"]
def variant(arm):
    cfg = copy.deepcopy(base)
    fg = cfg["ag.model_specific_feature_generator_kwargs"]
    if arm == "plain":  # same LightGBM params, no Prep generators
        del cfg["ag.model_specific_feature_generator_kwargs"]
    elif arm.startswith("no_"):
        drop = arm[3:]
        fg["feature_generators"][0] = [g for g in fg["feature_generators"][0] if not (isinstance(g[0], str) and g[0].startswith(drop))]
    elif arm.startswith("only_"):
        keep = arm[5:]
        fg["feature_generators"] = [[g for g in fg["feature_generators"][0] if isinstance(g[0], str) and g[0].startswith(keep)]]
    return cfg
for arm in arms:
    d = tempfile.mkdtemp()
    try:
        pr = TabularPredictor(label=target, eval_metric="roc_auc" if kind == "binary" else "mean_absolute_error",
                              path=d, verbosity=0).fit(df.iloc[tr], hyperparameters={"GBM": [variant(arm)]},
                                                       num_bag_folds=8, num_stack_levels=0, time_limit=600,
                                                       fit_weighted_ensemble=False)
        if kind == "binary":
            pos = pr.class_labels[-1]
            s = roc_auc_score((df.iloc[te][target] == pos).astype(int), pr.predict_proba(df.iloc[te])[pos])
        else:
            s = mean_absolute_error(df.iloc[te][target], pr.predict(df.iloc[te]))
        lb = pr.leaderboard(silent=True)
        print(json.dumps({"did": did, "arm": arm, "test": round(float(s), 5), "val": round(float(lb["score_val"].iloc[0]), 5),
                          "fit_s": round(float(lb["fit_time"].iloc[0]), 1)}), flush=True)
    finally:
        shutil.rmtree(d, ignore_errors=True)
