"""RESEARCH_ONLY probe 1 (CPU plan, phase 0): fit+predict wall time of tabular foundation models on CPU.

Synthetic data (sklearn make_classification / make_regression), context = 80% of n rows, predict = 20% (one OOF
fold of a 5-fold core); the 5-fold OOF projection is 5x that plus one test-set predict. Run under taskset on the
lane's CPU pair. Models: tabicl (TabICLv2 classifier / regressor, local checkpoints, n_estimators=1 as in the frozen
_icl_predict) and kumo (Kumo-Tabular small, CUDA hidden). One JSON line per config on stdout."""
import argparse, json, os, signal, sys, time
from pathlib import Path

import numpy as np

REPO = Path(__file__).resolve().parents[2]
MODELS = REPO / "artifacts" / "models"


def data(n, d, task, seed=0):
    from sklearn.datasets import make_classification, make_regression
    if task == "regression":
        X, y = make_regression(n_samples=n, n_features=d, n_informative=max(2, d // 2), noise=10, random_state=seed)
    else:
        X, y = make_classification(n_samples=n, n_features=d, n_informative=max(2, d // 2), n_classes=3,
                                   random_state=seed)
    cut = int(0.8 * n)
    return X[:cut], y[:cut], X[cut:]


def tabicl(task, Xc, yc, Xp, threads):
    import pandas as pd, torch
    torch.set_num_threads(threads)
    if task == "regression":
        from tabicl import TabICLRegressor as M
        ck = MODELS / "tabicl" / "tabicl-regressor-v2-20260212.ckpt"
    else:
        from tabicl import TabICLClassifier as M
        ck = MODELS / "tabicl" / "tabicl-classifier-v2-20260212.ckpt"
    m = M(n_estimators=1, device="cpu", model_path=str(ck), allow_auto_download=False, random_state=0)
    m.fit(pd.DataFrame(Xc), yc)
    return m.predict(pd.DataFrame(Xp)) if task == "regression" else m.predict_proba(pd.DataFrame(Xp))


ESTIMATORS = 1


def kumo(task, Xc, yc, Xp, threads):
    import pandas as pd, torch, sdm
    import sdm.models.kumo.tabular.model as km
    torch.set_num_threads(threads)
    kd = MODELS / "kumo_tabular_v1.0.1"
    km.download_checkpoint = lambda repo_id, filename, revision=None, config_filename=None: str(kd / filename)
    cols = [f"f{j}" for j in range(Xc.shape[1])]
    tr = pd.DataFrame(Xc, columns=cols).assign(target=yc)
    te = pd.DataFrame(Xp, columns=cols)
    st = sdm.infer_stypes(tr, overrides={"target": "numerical" if task == "regression" else "categorical"})
    ttr = sdm.TableTensor.from_pandas(df=tr, stypes=st, device="cpu")
    tte = sdm.TableTensor.from_pandas(df=te, stypes={c: s for c, s in st.items() if c != "target"}, device="cpu")
    m = sdm.models.KumoTabular(task="regression" if task == "regression" else "classification", size="small",
                               device="cpu")
    m.fit(x=ttr.drop_columns("target"), y=ttr[:, "target"], num_estimators=ESTIMATORS)
    return m.predict(tte).to_pandas()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--model", choices=["tabicl", "kumo"], required=True)
    ap.add_argument("--rows", default="1000,3000,6000,10000")
    ap.add_argument("--cols", default="10,40")
    ap.add_argument("--tasks", default="classification,regression")
    ap.add_argument("--threads", type=int, default=2)
    ap.add_argument("--estimators", type=int, default=1, help="Kumo num_estimators (the G1 lane uses 4)")
    ap.add_argument("--cap", type=float, default=300.0, help="per-config wall cap (s); larger rows skipped after a hit")
    a = ap.parse_args()
    global ESTIMATORS
    ESTIMATORS = a.estimators
    fn = tabicl if a.model == "tabicl" else kumo

    def alarm(*_):
        raise TimeoutError
    signal.signal(signal.SIGALRM, alarm)
    for task in a.tasks.split(","):
        for d in map(int, a.cols.split(",")):
            hit = False
            for n in map(int, a.rows.split(",")):
                rec = {"model": a.model, "estimators": a.estimators, "task": task, "rows": n, "cols": d, "threads": a.threads,
                       "affinity": sorted(os.sched_getaffinity(0))}
                if hit:
                    rec["status"] = "skipped_after_cap"
                else:
                    Xc, yc, Xp = data(n, d, task)
                    t = time.perf_counter()
                    signal.alarm(int(a.cap))
                    try:
                        fn(task, Xc, yc, Xp, a.threads)
                        rec["status"], rec["fold_seconds"] = "ok", round(time.perf_counter() - t, 2)
                        rec["oof5_projection_seconds"] = round(rec["fold_seconds"] * 6, 1)
                    except TimeoutError:
                        rec["status"], hit = f"over_cap_{a.cap:g}s", True
                    except Exception as e:  # noqa: BLE001 - a probe records the failure
                        rec["status"] = f"error: {type(e).__name__}: {str(e)[:200]}"
                    finally:
                        signal.alarm(0)
                print(json.dumps(rec), flush=True)


if __name__ == "__main__":
    sys.exit(main())
