"""RESEARCH_ONLY loss review for vs_autogluon_v1 (owner rule 2026-11-04: after every stage, look at every task
AutoGluon won, find why, and fix it for the next stage, even when the gate passes).

    python3 -m tools.research.vs_ag_losses --stage S   # writes docs/research/vs_autogluon_v1_losses_S.md

Reads the stage gate file and the run receipts. For every task lost in any pair it lists the per-fold scores of all
four systems, Vixana's wall time, cross-validated ensemble score, best single model and top ensemble weights, and
AutoGluon's wall time and final ensemble weights (from its log). A stage table of wall times shows how much of the
budget each system used. Diagnosis and fixes are written by hand under the ``MARK`` heading, which re-generation keeps.
"""

from __future__ import annotations

import argparse
import json
import re

import numpy as np

from tools.research.datasets import REPO
from tools.research.vs_ag import _rows

SYSTEMS = ("vixana_g1_1", "vixana_core_v5_7_1", "autogluon163", "autogluon163gpu")  # S/M; L/XL: see _systems
MARK = "## Diagnosis and fixes (hand-written, kept on re-generation)"
SHORT = {"vixana_g1_1": "G1.1", "vixana_core_v5_7_1": "V5.7.1", "vixana_g1_2": "G1.2", "vixana_core_v5_7_3": "V5.7.3",
         "autogluon163": "AG best", "autogluon163gpu": "AG extreme"}


def _systems(stage: str) -> tuple:
    from tools.research.vs_ag import VERSIONS
    gpu, _, cpu, _ = VERSIONS[stage]
    return (gpu, cpu, "autogluon163", "autogluon163gpu")


def _cell(root, did, i, s):
    d = root / f"dev_{did}" / f"fold{i}" / s
    if not (d / "receipt.json").exists():
        return None
    rec = json.loads((d / "receipt.json").read_text())
    out = {"score": (rec.get("independent_score") or {}).get("value"), "status": rec["status"]}
    try:
        c = json.loads((d / "child_output.json").read_text())
    except (OSError, ValueError):
        c = {}
    out["wall"] = c.get("wall_seconds")
    if s.startswith("vixana"):
        w = sorted((c.get("ensemble_weights") or {}).items(), key=lambda kv: -kv[1])
        out["cv"] = c.get("ensemble_selection_score")
        out["best_single"] = c.get("best_single")
        out["weights"] = ", ".join(f"{k} {v:.2f}" for k, v in w[:4])
        out["route"] = c.get("route")
    else:
        log = d / "autogluon_log.txt"
        txt = log.read_text(errors="replace") if log.exists() else ""
        m = re.findall(r"Ensemble Weights: (\{.*?\})", txt)
        out["weights"] = m[-1] if m else ""
        out["n_models"] = (c.get("config") or {}).get("n_models")
    return out


def noise(root, r: dict, a: str, b: str, draws: int = 2000, seed: int = 0) -> dict | None:
    """Paired bootstrap of the test rows (resampled within each fold, both systems on the same draw): the 95%
    interval of a's relative advantage over b (fold-mean metric, the gate's direction) and the share of draws a is
    ahead. A loss whose interval covers 0 is inside the test-set noise of the task."""
    from sklearn.metrics import log_loss, mean_absolute_error, roc_auc_score

    from tools.research.dev_suite import load_dev
    from tools.research.vs_ag import specs
    data = load_dev(r["did"], specs([r])[r["did"]])
    regression, order = data["task_type"] == "REGRESSION", data["class_order"]
    folds = []
    for i in range(len(r["split"]["folds"])):
        preds = []
        for s in (a, b):
            f = root / f"dev_{r['did']}" / f"fold{i}" / s / "predictions.json"
            if not f.exists():
                return None
            preds.append(json.loads(f.read_text()))
        ids = [int(x) for x in preds[0]["row_ids"]]
        y = np.asarray([data["targets"][j] for j in ids], dtype=float) if regression else \
            np.asarray([order.index(str(data["targets"][j])) for j in ids])
        folds.append((y, *[np.asarray(p_["predictions"], dtype=float) for p_ in preds]))

    def m(y, p):
        if r["metric"] == "mae":
            return mean_absolute_error(y, p.ravel())
        if r["metric"] == "roc_auc":
            return roc_auc_score(y, p[:, 1]) if len(np.unique(y)) == 2 else np.nan
        return log_loss(y, np.clip(p, 1e-15, 1), labels=list(range(len(order))))
    hi = r["metric"] == "roc_auc"
    rng = np.random.default_rng(seed)
    rel = []
    for _ in range(draws):
        xa, xb = [], []
        for y, pa, pb in folds:
            j = rng.integers(0, len(y), len(y))
            xa.append(m(y[j], pa[j]))
            xb.append(m(y[j], pb[j]))
        x, z = np.nanmean(xa), np.nanmean(xb)
        rel.append((x - z) / abs(z) if hi else (z - x) / abs(z))
    rel = np.asarray(rel)
    return {"lo": float(np.quantile(rel, 0.025)), "hi": float(np.quantile(rel, 0.975)), "ahead": float((rel > 0).mean())}


def main(stage: str, label: str = "vs_autogluon_v1") -> int:
    SYSTEMS = _systems(stage)
    root = REPO / "artifacts" / "research_runs" / label
    g = json.loads((REPO / "docs" / "research" / f"vs_autogluon_v1_gate_{stage}.json").read_text())
    tasks = {r["did"]: r for r in _rows(stage)}
    lost = {}
    for p in g["pairs"]:
        for r in p["rows"]:
            if r["vixana_better"] < -1e-12:
                lost.setdefault(r["did"], []).append((p["pair"], r["vixana_better"]))
    lines = [f"# vs_autogluon_v1 — Stage {stage} loss review", "",
             "RESEARCH_ONLY_NOT_PRODUCTION_QUALIFIED. Generated by `python3 -m tools.research.vs_ag_losses --stage "
             f"{stage}` from the gate file and the receipts. Stage {stage} tasks count as seen from this review on: "
             "they are never used to choose or check a fix.", "", "## Budget used (seconds, median over all runs)", "",
             "| System | Median wall | Max wall |", "|---|---|---|"]
    for s in SYSTEMS:
        walls = [c["wall"] for did, r in tasks.items() for i in range(len(r["split"]["folds"]))
                 if (c := _cell(root, did, i, s)) and c.get("wall")]
        if walls:
            lines.append(f"| {SHORT[s]} | {np.median(walls):.0f} | {max(walls):.0f} |")
    lines += ["", "## Lost tasks", ""]
    for did, pairs in sorted(lost.items(), key=lambda kv: min(v for _, v in kv[1])):
        r = tasks[did]
        lines += [f"### {r['name']} (OpenML {did}, {r['group']}, {r['metric']}, {r['n']} rows × "
                  f"{r['p']} features)", ""]
        for pair, v in pairs:
            a, b = next((p["a"], p["b"]) for p in g["pairs"] if p["pair"] == pair)
            nz = noise(root, r, a, b)
            lines.append(f"- lost: {pair} ({v * 100:+.2f}%)" + (
                f"; bootstrap 95% interval {nz['lo'] * 100:+.1f}% to {nz['hi'] * 100:+.1f}%, Vixana ahead in "
                f"{nz['ahead'] * 100:.0f}% of draws" + (" — **inside noise**" if nz["lo"] < 0 < nz["hi"] else
                                                        " — **real**") if nz else ""))
        lines += ["", "| Fold | " + " | ".join(SHORT[s] for s in SYSTEMS) + " |", "|---" * (len(SYSTEMS) + 1) + "|"]
        cells = {s: [_cell(root, did, i, s) for i in range(len(r["split"]["folds"]))] for s in SYSTEMS}
        for i in range(len(r["split"]["folds"])):
            lines.append(f"| {i} | " + " | ".join(
                f"{c['score']:.4f} ({c['wall']:.0f} s)" if c and c.get("score") is not None and c.get("wall") else "–"
                for c in (cells[s][i] for s in SYSTEMS)) + " |")
        lines.append("")
        for s in SYSTEMS:
            for i, c in enumerate(cells[s]):
                if not c:
                    continue
                if s.startswith("vixana"):
                    lines.append(f"- {SHORT[s]} fold {i}: CV {c['cv']:.4f}, best single `{c['best_single']}`, "
                                 f"weights {c['weights']}" if c.get("cv") is not None else f"- {SHORT[s]} fold {i}: –")
                else:
                    lines.append(f"- {SHORT[s]} fold {i}: {c.get('n_models')} models, ensemble {c['weights']}")
        lines.append("")
    out = REPO / "docs" / "research" / f"vs_autogluon_v1_losses_{stage}.md"
    kept = out.read_text().split(MARK, 1)[1] if out.exists() and MARK in out.read_text() else "\n\n(to be written)\n"
    out.write_text("\n".join(lines) + "\n" + MARK + kept)
    print(out, len(lost), "lost tasks")
    return 0


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--stage", required=True, choices=["S", "M", "L", "XL"])
    raise SystemExit(main(ap.parse_args().stage))
