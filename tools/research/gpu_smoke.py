"""RESEARCH_ONLY GPU smoke test: does each commercial-clean tabular foundation model load from a local checkpoint,
fit in the GTX 1650's 4 GB, and predict sensibly? Not a benchmark (sklearn toy/synthetic data, one split).

    python gpu_smoke.py REPO MODEL[:SIZE] OUT.jsonl
"""
import json
import sys
import time
import traceback
import warnings

import numpy as np
import torch
from sklearn.datasets import load_breast_cancer, load_diabetes, load_digits, make_classification, make_friedman1
from sklearn.metrics import log_loss, mean_absolute_error, roc_auc_score
from sklearn.model_selection import train_test_split

warnings.filterwarnings("ignore")
REPO, SPEC, OUT = sys.argv[1], sys.argv[2], sys.argv[3]
MODELS = f"{REPO}/artifacts/models"
name, _, size = SPEC.partition(":")


def datasets():
    x, y = load_breast_cancer(return_X_y=True)
    yield "breast_cancer", "binary", *train_test_split(x, y, test_size=0.25, random_state=0, stratify=y)
    x, y = load_digits(return_X_y=True)
    yield "digits", "multiclass", *train_test_split(x, y, test_size=0.25, random_state=0, stratify=y)
    x, y = load_diabetes(return_X_y=True)
    yield "diabetes", "regression", *train_test_split(x, y, test_size=0.25, random_state=0)
    x, y = make_classification(12000, 50, n_informative=20, n_classes=3, random_state=0)
    yield "syn_cls_10k", "multiclass", *train_test_split(x, y, test_size=2000, random_state=0, stratify=y)
    x, y = make_friedman1(12000, 30, noise=1.0, random_state=0)
    yield "syn_reg_10k", "regression", *train_test_split(x, y, test_size=2000, random_state=0)


def kumo(task, xtr, ytr, xte):
    import pandas as pd
    import sdm
    import sdm.models.kumo.tabular.model as km
    km.download_checkpoint = lambda repo_id, filename, revision=None, config_filename=None: \
        f"{MODELS}/kumo_tabular_v1.0.1/{filename}"
    cls = task != "regression"
    tr = pd.DataFrame(xtr, columns=[f"f{i}" for i in range(xtr.shape[1])]).assign(target=ytr)
    te = pd.DataFrame(xte, columns=[f"f{i}" for i in range(xte.shape[1])])
    st = sdm.infer_stypes(tr, overrides={"target": "categorical" if cls else "numerical"})
    ttr = sdm.TableTensor.from_pandas(df=tr, stypes=st, device="cuda")
    tte = sdm.TableTensor.from_pandas(df=te, stypes={k: v for k, v in st.items() if k != "target"}, device="cuda")
    m = sdm.models.KumoTabular(task="classification" if cls else "regression", size=size, device="cuda")
    m.fit(x=ttr.drop_columns("target"), y=ttr[:, "target"], num_estimators=4)
    out = pd.concat([m.predict(tte[i:i + 500]).to_pandas() for i in range(0, len(te), 500)], ignore_index=True)
    m.clear()  # queries in chunks of 500: on Turing, attention is not memory-efficient
    if cls:
        labels = np.unique(ytr)
        return out[[c for c in sorted(out.columns, key=lambda c: float(c))]].to_numpy()[:, : len(labels)]
    return out["q500"].to_numpy()


def tabicl(task, xtr, ytr, xte):
    from tabicl import TabICLClassifier, TabICLRegressor
    if task == "regression":
        m = TabICLRegressor(model_path=f"{MODELS}/tabicl/tabicl-regressor-v2-20260212.ckpt",
                            allow_auto_download=False, device="cuda")
        return m.fit(xtr, ytr).predict(xte)
    m = TabICLClassifier(model_path=f"{MODELS}/tabicl/tabicl-classifier-v2-20260212.ckpt",
                         allow_auto_download=False, device="cuda")
    return m.fit(xtr, ytr).predict_proba(xte)


def tabdpt(task, xtr, ytr, xte):
    from tabdpt import TabDPTClassifier, TabDPTRegressor
    kw = dict(device="cuda", use_flash=False, compile=False, verbose=False,
              model_weight_path=f"{MODELS}/tabdpt/tabdpt1_3.safetensors")
    m = (TabDPTRegressor if task == "regression" else TabDPTClassifier)(**kw)
    m.fit(xtr, ytr)  # fit() returns None
    return m.predict(xte) if task == "regression" else m.predict_proba(xte)


def nori(task, xtr, ytr, xte):
    if task != "regression":
        return None  # regression-only model
    from synthefy_nori import NoriRegressor
    return NoriRegressor(model_path=f"{MODELS}/nori_30m/nori.pt", device="cuda", memory_policy="max_context").fit(xtr, ytr).predict(xte)


def lightgbm(task, xtr, ytr, xte):
    from lightgbm import LGBMClassifier, LGBMRegressor
    if task == "regression":
        return LGBMRegressor(verbose=-1, random_state=0).fit(xtr, ytr).predict(xte)
    return LGBMClassifier(verbose=-1, random_state=0).fit(xtr, ytr).predict_proba(xte)


def score(task, y, p):
    if task == "binary":
        return "roc_auc", float(roc_auc_score(y, p[:, 1]))
    if task == "multiclass":
        p = np.clip(p, 1e-15, 1)
        return "log_loss", float(log_loss(y, p / p.sum(1, keepdims=True), labels=np.unique(y)))
    return "mae", float(mean_absolute_error(y, p))


fn = {"kumo": kumo, "tabicl": tabicl, "tabdpt": tabdpt, "nori": nori, "lightgbm": lightgbm}[name]
for ds, task, xtr, xte, ytr, yte in datasets():
    rec = {"model": SPEC, "dataset": ds, "task": task, "n_train": len(xtr), "n_features": xtr.shape[1]}
    torch.cuda.empty_cache()
    torch.cuda.reset_peak_memory_stats()
    t0 = time.time()
    try:
        p = fn(task, xtr.astype(np.float32), ytr, xte.astype(np.float32))
        if p is None:
            continue
        rec["metric"], rec["score"] = score(task, yte, np.asarray(p))
        rec["status"] = "PASS"
    except Exception as e:  # smoke test: record the failure (OOM etc.) and go on
        rec["status"] = "FAIL"
        rec["error"] = f"{type(e).__name__}: {str(e)[:300]}"
        rec["trace"] = traceback.format_exc()[-1500:]
    rec["seconds"] = round(time.time() - t0, 1)
    rec["peak_vram_mb"] = round(torch.cuda.max_memory_allocated() / 2**20)
    with open(OUT, "a") as f:
        f.write(json.dumps(rec) + "\n")
    print(json.dumps({k: v for k, v in rec.items() if k != "trace"}), flush=True)
