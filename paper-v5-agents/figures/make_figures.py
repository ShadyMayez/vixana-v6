"""Figures and the per-task table of the paper, from the evidence files only (no number is typed in by hand except
the liveness counts, which are quoted from the case study's Tables 2 and 4 and listed below with their source).

    python3.14 paper-v5-agents/figures/make_figures.py
"""

from __future__ import annotations

import json
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402

HERE = Path(__file__).resolve().parent
EV = HERE.parent / "evidence"
TAB = HERE.parent / "tables"
amlb = json.loads((EV / "v5_vs_amlb_1h.json").read_text())
logs = json.loads((EV / "v5_logs.json").read_text())
v7 = json.loads((EV / "v7_roles.json").read_text())

# Okabe-Ito
BLUE, ORANGE, GREEN, VERM, GREY, SKY = "#0072B2", "#E69F00", "#009E73", "#D55E00", "#999999", "#56B4E9"
plt.rcParams.update({"font.family": "serif", "font.size": 7.5, "axes.titlesize": 8, "axes.labelsize": 7.5,
                     "xtick.labelsize": 7, "ytick.labelsize": 7, "legend.fontsize": 6.8, "axes.linewidth": 0.6,
                     "pdf.fonttype": 42})

# Liveness case study (Mayez 2026, Table 2 p. 6 and Table 4 p. 6-7): model / parse failure / breaker suppression
LIVENESS = {"Run A": (14, 8, 33), "Run B": (13, 6, 26), "Repaired": (2525, 82, 494)}

official = amlb["subsets"]["official_splits"]["tasks"]
clean = set(amlb["subsets"]["official_no_rescue"]["tasks"])
rows = {r["task"]: r for r in amlb["rows"]}


def pub(s: str | None) -> float | None:
    return None if s in (None, "-") else float(s.split("(")[0])


def rel(v5: float, p: float, metric: str) -> float:
    """Relative difference, positive when MAP is better (AUC higher, log loss and RMSE lower)."""
    return (v5 - p) / abs(p) if metric == "roc_auc" else (p - v5) / abs(p)


# ---------------------------------------------------------------- Figure 1: three panels
fig, ax = plt.subplots(1, 3, figsize=(6.75, 3.0), gridspec_kw={"width_ratios": [0.8, 1.3, 0.9]}, layout="constrained")

# (a) call provenance
names = [f"{k}\n(n={sum(v):,})" for k, v in LIVENESS.items()]
share = np.array([[x / sum(v) * 100 for x in v] for v in LIVENESS.values()])
left = np.zeros(len(names))
for j, (lab, col) in enumerate((("model answer", BLUE), ("parse failure", ORANGE), ("suppressed by breaker", VERM))):
    ax[0].barh(names, share[:, j], left=left, color=col, edgecolor="white", linewidth=0.4, label=lab, height=0.6)
    for i in range(len(names)):
        if share[i, j] >= 9:
            ax[0].text(left[i] + share[i, j] / 2, i, f"{share[i, j]:.0f}", ha="center", va="center", fontsize=6.3,
                       color="white")
    left += share[:, j]
ax[0].set_xlim(0, 100)
ax[0].invert_yaxis()
ax[0].set_xlabel("share of structured agent calls (%)")
ax[0].set_title("(a) Agent-call provenance", loc="left")
ax[0].legend(loc="upper center", bbox_to_anchor=(0.4, -0.2), ncol=1, frameon=False, handlelength=0.8,
             handletextpad=0.3, fontsize=6.2)
ax[0].spines[["top", "right"]].set_visible(False)

# (b) per-task relative difference against AutoGluon (best) and an untuned random forest
LO = -100
order = sorted(official, key=lambda t: rel(rows[t]["v5_mean"], pub(rows[t]["AutoGluon(B)"]["published"]), rows[t]["metric"]),
               reverse=True)
y = np.arange(len(order))
for name, col, mk, off, lab in (("AutoGluon(B)", VERM, "o", -0.17, "vs AutoGluon (best quality)"),
                                ("RandomForest", BLUE, "s", 0.17, "vs random forest (untuned)")):
    d = np.array([100 * rel(rows[t]["v5_mean"], pub(rows[t][name]["published"]), rows[t]["metric"]) for t in order])
    inside = d >= LO
    ax[1].scatter(d[inside], y[inside] + off, s=12, color=col, marker=mk, zorder=3, label=lab)
    ax[1].scatter(np.full((~inside).sum(), LO + 2), y[~inside] + off, s=16, color=col, marker="<", zorder=3)
    for yy, dd in zip(y[~inside], d[~inside]):
        ax[1].text(LO + 6, yy + 2.2 * off, f"{dd:,.0f}%", va="center", fontsize=5.6, color=col)
ax[1].axvline(0, color="black", linewidth=0.6)
ax[1].set_yticks(y, [t.replace("_", " ") + ("" if t in clean else " *") for t in order], fontsize=6.2)
ax[1].set_ylim(len(order) - 0.4, -0.6)
ax[1].set_xlim(LO, 55)
ax[1].set_xlabel("relative difference (%), > 0: MAP better")
ax[1].set_title("(b) Accuracy on 15 AMLB tasks (indirect)", loc="left")
ax[1].legend(loc="upper center", bbox_to_anchor=(0.45, -0.2), ncol=1, frameon=False, handletextpad=0.2,
             fontsize=6.2)
ax[1].spines[["top", "right"]].set_visible(False)
ax[1].grid(axis="x", linewidth=0.3, color="#dddddd")

# (c) role ablation on the classification study
c = v7["v7"]
conds = [("full six-role team", "full_team"), ("without framing", "drop_framing"),
         ("without split risk", "drop_data_split_risk"), ("without feature scientist", "drop_feature_scientist"),
         ("without critic", "drop_independent_critic"), ("without strategist", "drop_model_experiment_strategist"),
         ("shortlist, no LLM", "arbitrary_three_shortlist"), ("one agent", "consolidated_single_agent")]
vals = [c[k]["v6_cls"]["mean"] for _, k in conds]
cols = [BLUE] + [SKY] * 5 + [GREEN, GREY]
ax[2].barh([n for n, _ in conds], vals, color=cols, height=0.6)
for i, v in enumerate(vals):
    ax[2].text(v + 0.002, i, f"{v:.3f}", va="center", fontsize=6.2)
ax[2].set_xlim(0.55, 0.685)
ax[2].invert_yaxis()
ax[2].set_xlabel("balanced accuracy")
ax[2].set_title("(c) Role ablation", loc="left")
ax[2].spines[["top", "right"]].set_visible(False)
fig.savefig(HERE / "teaser.pdf")
plt.close(fig)

# ---------------------------------------------------------------- Figure: fold wall times from the logs
secs = [r["seconds"] / 60 for o in logs["tasks"].values() for r in o["rows"]
        if r.get("in_logs") and not r.get("emergency") and r.get("seconds") is not None]
emerg = [r["seconds"] / 60 for o in logs["tasks"].values() for r in o["rows"] if r.get("emergency") and r.get("seconds")]
fig, ax = plt.subplots(figsize=(3.25, 1.95))
bins = np.arange(0, 92, 4)
ax.hist([secs, emerg], bins=bins, stacked=True, color=[BLUE, ORANGE], edgecolor="white", linewidth=0.4,
        label=[f"scored by the pipeline (n={len(secs)})", f"scored by the emergency model (n={len(emerg)})"])
ax.axvline(np.median(secs), color="black", linewidth=0.7, linestyle="--")
ax.text(np.median(secs) + 1, ax.get_ylim()[1] * 0.92, f"median {np.median(secs):.0f} min", fontsize=6.5)
ax.set_xlabel("wall time per fold (min)")
ax.set_ylabel("folds")
ax.legend(frameon=False, loc="lower center", bbox_to_anchor=(0.5, 0.98), fontsize=6.5)
ax.spines[["top", "right"]].set_visible(False)
fig.tight_layout(pad=0.3)
fig.savefig(HERE / "fold_times.pdf")
plt.close(fig)

# ---------------------------------------------------------------- per-task table (15 tasks)
metric_name = {"roc_auc": "AUC $\\uparrow$", "log_loss": "log loss $\\downarrow$", "rmse": "RMSE $\\downarrow$"}


def fmt(x: float, metric: str) -> str:
    return f"{x:.3f}" if metric != "rmse" or abs(x) < 100 else f"{x:,.0f}"


lines = []
for t in sorted(official, key=lambda t: (["roc_auc", "log_loss", "rmse"].index(rows[t]["metric"]), t)):
    r = rows[t]
    em = str(logs["tasks"][t]["emergency_folds"] or "")
    if not em and r["v5_val_zero_folds"]:
        em = f"{r['v5_val_zero_folds']}$^\\dagger$"  # inferred from validation score 0.0, not in the logs
    ag, rf = r["AutoGluon(B)"], r["RandomForest"]
    mark = {"better": "$+$", "worse": "$-$", "tie": "$=$"}
    lines.append(f"{t.replace('_', chr(92) + '_')} & {metric_name[r['metric']]} & {fmt(r['v5_mean'], r['metric'])} "
                 f"({fmt(r['v5_sd'], r['metric'])}) & {ag['published'].split('(')[0]} {mark[ag['v5']]} & "
                 f"{rf['published'].split('(')[0]} {mark[rf['v5']]} & {em} \\\\")
head = ("\\begin{tabular}{@{}llllll@{}}\n\\toprule\nTask & Metric & \\agents{} & AutoGluon & RF & Resc. \\\\\n"
        "\\midrule\n")
(TAB / "per_task.tex").write_text(head + "\n".join(lines) + "\n\\bottomrule\n\\end{tabular}\n")
print(f"teaser.pdf, fold_times.pdf, per_task.tex ({len(lines)} rows); fold median {np.median(secs):.1f} min")
