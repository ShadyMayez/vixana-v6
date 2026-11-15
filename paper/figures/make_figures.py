"""Figures for the Vixana paper, drawn only from the registered v2 result
(docs/research/vs_autogluon_v2_result.json, produced by the registered analysis; nothing is recomputed).

    python3 paper/figures/make_figures.py

Writes vector PDFs next to this file. Black and white only, so the figures survive greyscale printing.
"""

from __future__ import annotations

import json
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[1]
RESULT = REPO / "docs" / "research" / "vs_autogluon_v2_result.json"

LABELS = {
    "autogluon163@raw": "AutoGluon\nbest",
    "autogluon163gpu@raw": "AutoGluon\nextreme",
    "flaml280": "FLAML",
    "h2o": "H2O",
    "lightautoml": "LightAutoML",
    "mljar": "MLJAR",
}
ORDER = list(LABELS)
LINE = {"G": "Vixana G-final (GPU)", "CPU": "Vixana V5.7.1 (CPU)"}

plt.rcParams.update({
    "font.family": "serif",
    "font.size": 8.5,
    "axes.linewidth": 0.6,
    "xtick.major.width": 0.6,
    "ytick.major.width": 0.6,
    "pdf.fonttype": 42,
    "axes.spines.top": False,
    "axes.spines.right": False,
})


def pairs() -> dict[tuple[str, str], dict]:
    data = json.loads(RESULT.read_text())
    out = {}
    for p in data["pairs"]:
        if p.get("family") != "primary" and p["system"] in out:
            continue
        out[(p["line"], p["system"])] = p
    return out


def fig_relative(pp: dict) -> None:
    """Per-task relative difference (positive = Vixana better) against each comparator, both lines."""
    fig, ax = plt.subplots(figsize=(6.6, 2.7))
    rng = np.random.default_rng(0)
    for i, sys_ in enumerate(ORDER):
        for j, line in enumerate(("G", "CPU")):
            p = pp.get((line, sys_))
            if p is None:
                continue
            vals = np.array([r["vixana_better"] for r in p["pooled"]["rows"] if r["vixana_better"] is not None])
            x = i + (-0.17 if line == "G" else 0.17) + rng.uniform(-0.07, 0.07, len(vals))
            ax.scatter(x, vals, s=9, linewidths=0.6, facecolors="black" if line == "G" else "white",
                       edgecolors="black", zorder=3, label=LINE[line] if i == 0 else None)
            med = float(np.median(vals))
            c = i + (-0.17 if line == "G" else 0.17)
            ax.plot([c - 0.13, c + 0.13], [med, med], color="black", lw=1.4, zorder=4)
    ax.axhline(0, color="black", lw=0.6, ls=(0, (3, 2)))
    ax.set_yscale("symlog", linthresh=0.01, linscale=0.6)
    lo = min(min(r["vixana_better"] for r in p["pooled"]["rows"] if r["vixana_better"] is not None)
             for p in pp.values())
    ax.set_ylim(min(-1.05, 1.15 * lo), 1.6)
    ticks = [-1, -0.1, -0.01, 0, 0.01, 0.1, 1]
    ax.set_yticks(ticks)
    ax.set_yticklabels(["−100%", "−10%", "−1%", "0", "+1%", "+10%", "+100%"])
    ax.set_xticks(range(len(ORDER)))
    ax.set_xticklabels([LABELS[s] for s in ORDER])
    ax.set_ylabel("Relative difference\n(Vixana better > 0)")
    ax.set_xlim(-0.6, len(ORDER) - 0.4)
    ax.legend(frameon=False, loc="lower center", bbox_to_anchor=(0.5, 1.0), ncol=2, handletextpad=0.3,
              columnspacing=1.5)
    fig.tight_layout()
    fig.savefig(HERE / "relative_difference.pdf")
    plt.close(fig)


def fig_wlt(pp: dict) -> None:
    """Won / tied / lost tasks per comparator for both lines (pooled over the three strata)."""
    fig, axes = plt.subplots(1, 2, figsize=(6.6, 2.15), sharey=True)
    for ax, line in zip(axes, ("G", "CPU")):
        ys = np.arange(len(ORDER))[::-1]
        for y, sys_ in zip(ys, ORDER):
            p = pp[(line, sys_)]["pooled"]
            w, t, l = p["won"], p["tied"], p["lost"]
            ax.barh(y, w, color="black", height=0.62)
            ax.barh(y, t, left=w, color="0.75", height=0.62)
            ax.barh(y, l, left=w + t, color="white", edgecolor="black", linewidth=0.6, height=0.62)
            ax.text(w / 2, y, str(w), color="white", ha="center", va="center", fontsize=7)
            if l:
                ax.text(w + t + l / 2, y, str(l), color="black", ha="center", va="center", fontsize=7)
        ax.set_yticks(ys)
        ax.set_yticklabels([LABELS[s].replace("\n", " ") for s in ORDER])
        ax.set_xlim(0, 30)
        ax.set_title(LINE[line], fontsize=8.5)
        ax.set_xlabel("Tasks")
    from matplotlib.patches import Patch
    fig.legend(handles=[Patch(color="black", label="won"), Patch(color="0.75", label="tied"),
                        Patch(facecolor="white", edgecolor="black", label="lost")],
               frameon=False, loc="lower center", ncol=3, fontsize=7.5, bbox_to_anchor=(0.6, -0.02))
    fig.tight_layout(rect=(0, 0.08, 1, 1))
    fig.savefig(HERE / "won_lost.pdf")
    plt.close(fig)


def main() -> None:
    pp = pairs()
    fig_relative(pp)
    fig_wlt(pp)
    print("figures written to", HERE)


if __name__ == "__main__":
    main()


SHORT = {"vixana_g1_2@final": "G-final", "vixana_core_v5_7_1": "V5.7.1", "autogluon163@raw": "AG best",
         "autogluon163gpu@raw": "AG ext.", "flaml280": "FLAML", "h2o": "H2O", "lightautoml": "LAMA", "mljar": "MLJAR"}


def _fmt(v: float | None) -> str:
    if v is None:
        return "--"
    a = abs(v)
    if a == 0:
        return "0"
    if a >= 1e4 or a < 1e-3:
        m, e = f"{v:.2e}".split("e")
        return f"${m}\\mathrm{{e}}{int(e)}$"
    return f"{v:.4g}"


def per_task_table() -> None:
    """Appendix table: mean score over folds per task and system, from the registered pair rows."""
    data = json.loads(RESULT.read_text())
    clean = {s for s, a in data["accounting"].items() if a.get("failed", 0) == 0}
    penalised: set[tuple[int, str]] = set()  # (task, system) whose shown value includes failure-penalty folds
    for p in data["pairs"]:
        a, b = p["pooled"]["a"], p["pooled"]["b"]
        for r in p["pooled"]["rows"]:
            if r.get("failure_penalty_folds"):
                if a in clean and b not in clean:
                    penalised.add((r["did"], b))
                elif b in clean and a not in clean:
                    penalised.add((r["did"], a))
    for p in data["pairs"]:  # both partners failed somewhere: the penalty is the one not known to fail on this task
        a, b = p["pooled"]["a"], p["pooled"]["b"]
        if a in clean or b in clean:
            continue
        for r in p["pooled"]["rows"]:
            if r.get("failure_penalty_folds") and (r["did"], a) not in penalised:
                penalised.add((r["did"], b))
    scores: dict[int, dict] = {}
    for p in data["pairs"]:
        for r in p["pooled"]["rows"]:
            t = scores.setdefault(r["did"], {"name": r["name"], "stratum": r["stratum"], "metric": r["metric"]})
            for k, v in r.items():
                if k in SHORT and v is not None:
                    t.setdefault(k, v)
    order = {"S": 0, "M": 1, "L": 2}
    rows = sorted(scores.items(), key=lambda kv: (order[kv[1]["stratum"]], kv[1]["name"].lower()))
    cols = list(SHORT)
    metric = {"roc_auc": "AUC$\\uparrow$", "log_loss": "LL$\\downarrow$", "mae": "MAE$\\downarrow$"}
    lines = [
        "\\begin{table}[h]", "\\centering", "\\scriptsize", "\\setlength{\\tabcolsep}{3pt}",
        "\\caption{Mean score over the three folds per task (registered result). AUC: higher is better; log loss (LL)"
        " and MAE: lower is better. Best per row in bold. $\\dagger$: includes failure-penalty folds (the other system's"
        " score worsened by 10\\%, from the first registered pair that contains the task), so the value depends on the"
        " pair. G-final has no score on 46026 (memory cap, machine-limited).}",
        "\\label{tab:pertask}",
        "\\resizebox{\\linewidth}{!}{%", "\\begin{tabular}{@{}lll" + "r" * len(cols) + "@{}}", "\\toprule",
        "Task (OpenML id) & S & Metric & " + " & ".join(SHORT[c] for c in cols) + " \\\\", "\\midrule",
    ]
    for did, t in rows:
        vals = [t.get(c) for c in cols]
        present = [v for v in vals if v is not None]
        best = (max if t["metric"] == "roc_auc" else min)(present) if present else None
        cells = [("\\textbf{" + _fmt(v) + "}") if v is not None and v == best else _fmt(v) for v in vals]
        cells = [c + ("$^\\dagger$" if (did, col) in penalised else "") for c, col in zip(cells, cols)]
        name = t["name"].replace("_", "\\_")
        if len(name) > 26:
            name = name[:24] + "\\ldots"
        lines.append(f"{name} ({did}) & {t['stratum']} & {metric.get(t['metric'], t['metric'])} & " + " & ".join(cells) + " \\\\")
    lines += ["\\bottomrule", "\\end{tabular}}", "\\end{table}"]
    out = HERE.parent / "tables"
    out.mkdir(exist_ok=True)
    (out / "per_task.tex").write_text("\n".join(lines) + "\n")


if __name__ == "__main__":
    per_task_table()
