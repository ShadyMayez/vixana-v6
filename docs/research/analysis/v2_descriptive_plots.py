"""Draws figures A and B from v2_descriptive_figures.json (rules: docs/research/v2_descriptive_figures_rule.md)."""
import json, sys
from pathlib import Path
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
R = json.loads(Path(sys.argv[1]).read_text()); OUT = Path(sys.argv[2])
plt.rcParams.update({"font.size": 8, "axes.spines.top": False, "axes.spines.right": False})
VIX = {"G-final", "V5.7.1"}

# Figure A: two rows, all tasks and failures excluded
fig, axes = plt.subplots(2, 1, figsize=(5.5, 3.4), sharex=True)
for ax, key, cdk, n in ((axes[0], "mean_rank", "cd", R["A"]["tasks"]),
                        (axes[1], "mean_rank_failures_excluded", "cd_failures_excluded", R["A"]["complete_tasks"])):
    ranks = R["A"][key]
    items = sorted(ranks.items(), key=lambda kv: kv[1])
    ax.set_xlim(1, 8); ax.set_ylim(-1.5, 1.5); ax.set_yticks([])
    ax.spines["left"].set_visible(False)
    ax.hlines(0, 1, 8, color="0.6", lw=0.8)
    for i, (name, r) in enumerate(items):
        up = i % 2 == 0
        y = (0.35 + 0.5 * ((i // 2) % 2)) * (1 if up else -1)
        ax.plot([r], [0], "o", color="black" if name in VIX else "0.45", ms=4)
        ax.plot([r, r], [0, y], color="0.7", lw=0.6)
        ax.text(r, y, f"{name} {r:.2f}", ha="center", va="bottom" if up else "top", fontsize=6.5,
                fontweight="bold" if name in VIX else "normal")
    cd = R["A"][cdk]
    ax.plot([5.5, 5.5 + cd], [1.25, 1.25], color="black", lw=1.2)
    ax.text(5.5, 1.35, f"CD {cd:.2f} (plotting convention, no test)", va="bottom", fontsize=6)
    ax.set_title(("All 30 tables; failed or over-time runs rank last" if key == "mean_rank" else
                  f"Failures excluded: {n} tables where every run is valid"), fontsize=7.5, loc="left")
axes[1].set_xlabel("average rank at 300 s (1 = best)")
fig.tight_layout(); fig.savefig(OUT / "rank_diagram.pdf"); plt.close(fig)

# Figure B: two separate panels, never joined
fig, axes = plt.subplots(1, 2, figsize=(6.6, 2.6))
for ax, key, budgets, title in ((axes[0], "B_a", ("60", "300"), "(a) 30 tables, 3 folds, 8 systems"),
                                (axes[1], "B_b", ("300", "3600"), "(b) 10 tables, fold 0, 5 systems")):
    pts = R[key]
    names = sorted({k.split("|")[0] for k in pts})
    for name in names:
        p = [pts[f"{name}|{b}"] for b in budgets]
        col = "black" if name in VIX else "0.5"
        ax.plot([q["median_wall"] for q in p], [q["score"] for q in p], "-", color=col, lw=0.8)
        ax.plot([p[0]["median_wall"]], [p[0]["score"]], "o", mfc="white", mec=col, ms=4)
        ax.plot([p[1]["median_wall"]], [p[1]["score"]], "o", color=col, ms=4)
        dy = {"FLAML": 4, "H2O": -6, "MLJAR": 2, "AutoGluon extreme": -7}.get(name, 2)
        ax.annotate(name, (p[1]["median_wall"], p[1]["score"]), xytext=(3, dy), textcoords="offset points",
                    fontsize=6, fontweight="bold" if name in VIX else "normal")
    ax.set_xscale("log")
    from matplotlib.ticker import FixedLocator, NullFormatter, FuncFormatter
    ticks = [30, 60, 120, 300, 600, 1200, 3600]
    ax.xaxis.set_major_locator(FixedLocator(ticks)); ax.xaxis.set_minor_formatter(NullFormatter())
    ax.xaxis.set_major_formatter(FuncFormatter(lambda v, _: f"{int(v)}"))
    ax.set_title(title, fontsize=7.5, loc="left")
    ax.set_xlabel("median wall time per run (s, log)")
    lo, hi = budgets
    ax.text(0.98, 0.02, f"open: {lo} s budget, filled: {hi} s budget", transform=ax.transAxes, fontsize=6, ha="right")
axes[0].set_ylabel("mean normalised score (0 worst, 1 best)")
fig.suptitle("Different table sets: the panels are not comparable with each other", fontsize=7)
fig.tight_layout(); fig.savefig(OUT / "score_time.pdf"); plt.close(fig)
print("written")
