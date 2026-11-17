"""kumo_ft_v1 training (plan §4 and §12): full fine-tuning of Kumo-Tabular small on the frozen pool.

    artifacts/venvs/gpu/bin/python -m tools.research.kumo_ft_train --task classification --smoke      # minutes
    artifacts/venvs/gpu/bin/python -m tools.research.kumo_ft_train --task classification --steps 20000

RESEARCH_ONLY: the weights are research-only (owner Q1 (b)). The run never reads v2's or the fresh set's tables: it
reads only the pool manifest's `train` and `validation_select` parts. Never run it beside counted cells.

**Recipe:** NVIDIA's `examples/tabular/finetune.py` (sdm 0.2.1). `model.train()` makes the normal call
differentiable. The training recipe has no target flipping, `ShuffleCategories(shift)` and a standardised regression
target. The losses are cross-entropy, or pinball over 999 levels.

**Additions:**
- many tables, drawn with probability ∝ √rows;
- random context sizes from 256 to 2,048 (log-uniform), capped so that rows × columns ≤ 40,960;
- random feature order and column dropout;
- extra weight on q500;
- L2-SP toward the original weights;
- warm-up, cosine decay and clipping;
- fp16 autocast;
- validation at 1k / 4k / 8k context;
- the checkpoint chosen by 8k validation;
- WiSE-FT α at the end.

**Input format:** as the G-final lane's `_kumo`.
- numeric columns are floats;
- categorical columns are float codes, flagged categorical;
- object columns with more than 200 levels are dropped;
- at most 300 features.

**Outputs** in `artifacts/research_runs/kumo_ft_v1/<task>/`:
- `best.pt` and `final.pt` (inner-module state dicts, the format of Kumo's `classifier.pt` / `regressor.pt`);
- `wise.pt` (the chosen α blend);
- `log.jsonl`;
- `summary.json`.
"""

from __future__ import annotations

import argparse
import copy
import hashlib
import json
import math
import time
from pathlib import Path

import os

import numpy as np

os.environ.setdefault("PYTORCH_CUDA_ALLOC_CONF", "expandable_segments:True")
REPO = Path(__file__).resolve().parents[2]
POOL = REPO / "docs" / "research" / "kumo_ft_v1_pool.json"
CACHE = Path.home() / ".cache" / "openml" / "org" / "openml" / "www" / "datasets"
KUMO = REPO / "artifacts" / "models" / "kumo_tabular_v1.0.1"
OUT = REPO / "artifacts" / "research_runs" / "kumo_ft_v1"
MAX_ROWS_KEPT = 12000      # per table in memory (enough for 8k context + query)
CELL_BUDGET = 40960        # rows x columns per training episode (the 2,048 x 20 probe point, 3.07 GiB)
MAX_FEATURES = 300
QUERY_FRACTION = 0.25
VAL_QUERY = 512
VAL_CONTEXTS = (1000, 4000, 8000)


# ------------------------------------------------------------------ data
def load_table(entry: dict, task: str, rng: np.random.Generator) -> dict | None:
    """One pool table in the lane's numeric form: X float32 [R, D] with NaN, categorical mask, y."""
    import pandas as pd

    df = pd.read_parquet(CACHE / str(entry["did"]) / f"dataset_{entry['did']}.pq")
    target = entry["target"]
    df = df[df[target].notna()]
    if len(df) > MAX_ROWS_KEPT:
        df = df.sample(MAX_ROWS_KEPT, random_state=int(rng.integers(1 << 31)))
    y_raw = df.pop(target)
    cols, cats, mats = [], [], []
    for c in df.columns:
        s = df[c]
        if pd.api.types.is_bool_dtype(s):
            s = s.astype(float)
        if pd.api.types.is_numeric_dtype(s):
            mats.append(s.to_numpy(float))
            cats.append(False)
        else:
            s = s.astype("string")
            if s.nunique() > 200:
                continue  # text or ID
            codes = pd.Categorical(s).codes.astype(float)
            codes[codes < 0] = np.nan
            mats.append(codes)
            cats.append(True)
        cols.append(c)
        if len(cols) >= MAX_FEATURES:
            break
    if not cols:
        return None
    X = np.stack(mats, axis=1).astype(np.float32)
    if task == "classification":
        y = pd.Categorical(y_raw.astype(str)).codes.astype(np.int64)
        if len(np.unique(y)) < 2:
            return None
    else:
        y = pd.to_numeric(y_raw, errors="coerce").to_numpy(float)
        keep = np.isfinite(y)
        X, y = X[keep], y[keep]
    return {"did": entry["did"], "X": X, "y": y, "cat": np.array(cats), "rows": len(y), "kind": entry.get("kind"),
            "classes": int(len(np.unique(y))) if task == "classification" else 0}


def to_tables(X: np.ndarray, y: np.ndarray, cat: np.ndarray, task: str, device: str):
    """Pandas -> sdm TableTensor exactly as the lane's ``_kumo`` does (f0.. names, categorical overrides)."""
    import pandas as pd
    import sdm

    cols = [f"f{j}" for j in range(X.shape[1])]
    df = pd.DataFrame(X, columns=cols).assign(target=y)
    overrides = {cols[j]: "categorical" for j in np.flatnonzero(cat)}
    overrides["target"] = "categorical" if task == "classification" else "numerical"
    st = sdm.infer_stypes(df, overrides=overrides)
    return sdm.TableTensor.from_pandas(df=df, stypes=st, device=device)


def episode(t: dict, rng: np.random.Generator, task: str) -> tuple[np.ndarray, np.ndarray, np.ndarray, int]:
    """Random context + query rows, feature order and column dropout (plan §12, item 4)."""
    d = t["X"].shape[1]
    order = rng.permutation(d)
    p = rng.uniform(0.0, 0.3)
    keep = order[rng.random(d) >= p] if d > 1 else order
    if len(keep) == 0:
        keep = order[:1]
    n = int(math.exp(rng.uniform(math.log(256), math.log(2048))))
    budget = CELL_BUDGET // 8 if task == "classification" and t["classes"] > 10 else CELL_BUDGET  # ECOC: 8 passes
    n = min(n, max(64, budget // max(1, len(keep))), t["rows"])
    idx = rng.choice(t["rows"], size=n, replace=False)
    n_ctx = max(16, int(n * (1 - QUERY_FRACTION)))
    return t["X"][idx][:, keep], t["y"][idx], t["cat"][keep], n_ctx


# ------------------------------------------------------------------ model
def make_model(device: str, task: str):
    import sdm
    import sdm.models.kumo.tabular.model as km

    km.download_checkpoint = lambda repo_id, filename, revision=None, config_filename=None: str(KUMO / filename)
    return sdm.models.KumoTabular(task=task, size="small", device=device)


def train_recipe(model):
    import sdm.processing as sp

    r = model.default_recipe()
    r.target = sp.StypeDispatch(categorical=[sp.AlignCategories(), sp.ShuffleCategories(method="shift")],
                                numerical=sp.Standardize())
    r.output = sp.Identity()
    return r


def inner(model):
    return next(iter(model.models.values()))


def loss_of(out, query_y, task: str, q500_weight: float, scale: float = 1.0):
    import sdm
    import torch
    import torch.nn.functional as F

    if task == "classification":
        logits, y = sdm.evaluation.to_class_indices(out, query_y, missing_score=-torch.inf)
        return F.cross_entropy(logits.float(), y)
    # the output comes back in the target's own units (the recipe inverts Standardize): divide by the episode's spread
    diff = (query_y.numerical - out.numerical).float() / scale
    level = torch.linspace(0.001, 0.999, 999, device=diff.device)
    pinball = torch.maximum(level * diff, (level - 1) * diff).mean()
    return pinball + q500_weight * diff[..., 499].abs().mean()


def evaluate(model, tables: list[dict], task: str, ctx: int, seed: int, device: str) -> dict[int, float]:
    """Per table at context ``ctx``: log loss (classification) or MAE of q500 (regression), original target scale.
    A table needs ctx + VAL_QUERY rows; others are skipped. Same rows for every model (seeded)."""
    import torch

    model.eval()
    out: dict[int, float] = {}
    for t in tables:
        if t["rows"] < ctx + VAL_QUERY:
            continue
        rng = np.random.default_rng(seed + t["did"])
        idx = rng.choice(t["rows"], size=ctx + VAL_QUERY, replace=False)
        X, y = t["X"][idx], t["y"][idx]
        tab = to_tables(X, y, t["cat"], task, device)
        context, query = tab[:ctx], tab[ctx:]
        with torch.no_grad():
            pred = model(x_context=context.drop_columns("target"), y_context=context[:, "target"],
                         x_query=query.drop_columns("target"), num_estimators=4,
                         generator=torch.Generator(device=device).manual_seed(seed + t["did"]))
        df = pred.to_pandas()
        if task == "classification":
            yq = y[ctx:]
            classes = [int(float(c)) for c in df.columns]
            P = np.full((len(yq), int(max(classes + [int(yq.max())])) + 1), 1e-15)
            for j, c in enumerate(classes):
                P[:, c] = np.clip(df.iloc[:, j].to_numpy(float), 1e-15, 1)
            P /= P.sum(axis=1, keepdims=True)
            out[t["did"]] = float(-np.mean(np.log(P[np.arange(len(yq)), yq])))
        else:
            q = df["q500"].to_numpy(float)
            out[t["did"]] = float(np.mean(np.abs(q - y[ctx:])) / (np.std(y) + 1e-12))
        torch.cuda.empty_cache()
    return out


def rel_gain(base: dict[int, float], new: dict[int, float]) -> float:
    """Median relative improvement over the original (positive = better; losses, so lower is better)."""
    g = [(base[k] - new[k]) / max(abs(base[k]), 1e-9) for k in new if k in base]
    return float(np.median(g)) if g else float("nan")


def state_sha(sd: dict) -> str:
    h = hashlib.sha256()
    for k in sorted(sd):
        h.update(k.encode())
        h.update(sd[k].detach().cpu().numpy().tobytes())
    return h.hexdigest()


# ------------------------------------------------------------------ main
def main() -> None:
    import torch

    ap = argparse.ArgumentParser()
    ap.add_argument("--task", choices=("classification", "regression"), required=True)
    ap.add_argument("--steps", type=int, default=20000)
    ap.add_argument("--lr", type=float, default=1e-5)
    ap.add_argument("--warmup", type=int, default=500)
    ap.add_argument("--l2sp", type=float, default=1e-3, help="weight of sum((w - w0)^2), divided by #params")
    ap.add_argument("--q500", type=float, default=1.0)
    ap.add_argument("--val-every", type=int, default=1000)
    ap.add_argument("--seed", type=int, default=20261118)
    ap.add_argument("--smoke", action="store_true", help="50 steps, 3 train and 3 validation tables, 1k context")
    args = ap.parse_args()
    device = "cuda"
    rng = np.random.default_rng(args.seed)
    torch.manual_seed(args.seed)
    pool = json.loads(POOL.read_text())
    want = args.task
    entries = [e for e in pool["entries"] if e["task"] == want]
    tr_e = [e for e in entries if e["part"] == "train"]
    va_e = [e for e in entries if e["part"] == "validation_select"]
    if args.smoke:
        tr_e, va_e = tr_e[:3], sorted(va_e, key=lambda e: -e["rows"])[:3]
        args.steps, args.val_every = 50, 25
    contexts = (1000,) if args.smoke else VAL_CONTEXTS
    out_dir = OUT / (f"smoke_{want}" if args.smoke else want)
    out_dir.mkdir(parents=True, exist_ok=True)
    log = (out_dir / "log.jsonl").open("w")

    def say(rec: dict) -> None:
        rec["t"] = round(time.time(), 1)
        log.write(json.dumps(rec) + "\n")
        log.flush()
        print(json.dumps(rec), flush=True)

    t0 = time.time()
    train = [t for t in (load_table(e, want, rng) for e in tr_e) if t]
    # Above 10 classes Kumo runs 8 ECOC passes per step; with gradients that does not fit 4 GB at useful sizes. They are
    # left out of training (the shared network still learns) and kept in validation (inference fits).
    skipped_ecoc = [t["did"] for t in train if t["classes"] > 10]
    train = [t for t in train if t["classes"] <= 10]
    val = [t for t in (load_table(e, want, np.random.default_rng(args.seed + e["did"])) for e in va_e) if t]
    say({"event": "data", "train_tables": len(train), "val_tables": len(val), "skipped_ecoc": skipped_ecoc,
         "val_8k": sum(t["rows"] >= 8000 + VAL_QUERY for t in val), "seconds": round(time.time() - t0, 1),
         "pool_sha256": hashlib.sha256(POOL.read_bytes()).hexdigest()})
    weights = np.sqrt([t["rows"] for t in train])
    weights /= weights.sum()

    model = make_model(device, want)
    net = inner(model)
    w0 = {k: v.detach().clone() for k, v in net.state_dict().items()}
    n_params = sum(p.numel() for p in net.parameters())
    base = {c: evaluate(model, val, want, c, args.seed, device) for c in contexts}
    say({"event": "baseline", **{f"ctx{c}": {"tables": len(base[c]), "mean": float(np.mean(list(base[c].values())))
                                              if base[c] else None} for c in contexts}})

    recipe = train_recipe(model)
    opt = torch.optim.AdamW(net.parameters(), lr=args.lr, weight_decay=0.0)
    scaler = torch.amp.GradScaler("cuda")
    sched = torch.optim.lr_scheduler.LambdaLR(opt, lambda s: min(1.0, (s + 1) / args.warmup) * 0.5 * (
        1 + math.cos(math.pi * min(1.0, s / max(1, args.steps)))))
    best_ctx = max(c for c in contexts if base[c]) if any(base[c] for c in contexts) else contexts[0]
    best = {"gain": 0.0, "step": 0}
    torch.save(net.state_dict(), out_dir / "best.pt")  # the original is the floor
    running, fails = [], 0
    for step in range(1, args.steps + 1):
        model.train()
        t = train[rng.choice(len(train), p=weights)]
        X, y, cat, n_ctx = episode(t, rng, want)
        try:
            tab = to_tables(X, y, cat, want, device)
            ctx, qry = tab[:n_ctx], tab[n_ctx:]
            opt.zero_grad(set_to_none=True)
            with torch.autocast("cuda", dtype=torch.float16):
                out = model(x_context=ctx.drop_columns("target"), y_context=ctx[:, "target"],
                            x_query=qry.drop_columns("target"), recipe=recipe, num_estimators=1)[0]
                loss = loss_of(out, qry[:, "target"], want, args.q500,
                               scale=float(np.std(y[:n_ctx])) + 1e-9 if want == "regression" else 1.0)
            reg = sum(((p - w0[k]) ** 2).sum() for k, p in net.named_parameters()) / n_params
            total = loss + args.l2sp * reg
            if not torch.isfinite(total):
                raise FloatingPointError("non-finite loss")
            scaler.scale(total).backward()
            scaler.unscale_(opt)
            torch.nn.utils.clip_grad_norm_(net.parameters(), 1.0)
            scaler.step(opt)
            scaler.update()
            sched.step()
            running.append(float(loss.detach()))
        except (torch.OutOfMemoryError, FloatingPointError, RuntimeError) as exc:
            fails += 1
            say({"event": "fail", "step": step, "did": t["did"], "rows": int(len(y)), "cols": int(X.shape[1]),
                 "classes": t.get("classes"), "error": type(exc).__name__})
            opt.zero_grad(set_to_none=True)
            torch.cuda.empty_cache()
            if fails > 0.05 * step + 20:
                say({"event": "abort", "step": step, "fails": fails, "error": str(exc)[:300]})
                raise
            continue
        if step % args.val_every == 0 or step == args.steps:
            cur = {c: evaluate(model, val, want, c, args.seed, device) for c in contexts}
            gains = {f"gain_ctx{c}": rel_gain(base[c], cur[c]) for c in contexts}
            say({"event": "val", "step": step, "train_loss": float(np.mean(running[-args.val_every:])),
                 "fails": fails, "lr": sched.get_last_lr()[0], "peak_gib": round(torch.cuda.max_memory_allocated() / 2**30, 2),
                 **gains})
            g = gains[f"gain_ctx{best_ctx}"]
            if np.isfinite(g) and g > best["gain"]:
                best = {"gain": g, "step": step}
                torch.save(net.state_dict(), out_dir / "best.pt")
    torch.save(net.state_dict(), out_dir / "final.pt")

    # WiSE-FT: blend the best checkpoint with the original, choose alpha on validation-select at the selection context
    best_sd = torch.load(out_dir / "best.pt", map_location=device, weights_only=True)
    wise = {}
    for a in (0.0, 0.25, 0.5, 0.75, 1.0):  # 0.0 = the original: kept when no blend beats it
        net.load_state_dict({k: w0[k] + a * (best_sd[k] - w0[k]) if w0[k].is_floating_point() else best_sd[k]
                             for k in w0})
        wise[a] = rel_gain(base[best_ctx], evaluate(model, val, want, best_ctx, args.seed, device))
    alpha = max(wise, key=lambda a: (wise[a] if np.isfinite(wise[a]) else -1e9))
    chosen = {k: w0[k] + alpha * (best_sd[k] - w0[k]) if w0[k].is_floating_point() else best_sd[k] for k in w0}
    torch.save(chosen, out_dir / "wise.pt")
    summary = {"task": want, "steps": args.steps, "fails": fails, "best": best, "selection_context": best_ctx,
               "wise": {str(k): v for k, v in wise.items()}, "alpha": alpha,
               "sha256": {"original": state_sha(w0), "best": state_sha(best_sd), "wise": state_sha(chosen)},
               "args": vars(args), "minutes": round((time.time() - t0) / 60, 1)}
    (out_dir / "summary.json").write_text(json.dumps(summary, indent=1))
    say({"event": "done", **{k: summary[k] for k in ("best", "alpha", "wise", "minutes")}})


if __name__ == "__main__":
    main()
