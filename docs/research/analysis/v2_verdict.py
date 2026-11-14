"""Render docs/research/vs_autogluon_v2_verdict.md from the registered result and the descriptive add-ons."""
import hashlib, json
from pathlib import Path

R = Path("docs/research/vs_autogluon_v2_result.json"); D = Path("docs/research/vs_autogluon_v2_descriptive.json")
A = Path("docs/research/analysis/v2_analysis.py")
d, x = json.loads(R.read_text()), json.loads(D.read_text())
sha = lambda p: hashlib.sha256(p.read_bytes()).hexdigest()
NM = {"autogluon163@raw": "AutoGluon 1.6.3 best_quality", "autogluon163gpu@raw": "AutoGluon 1.6.3 extreme_quality",
      "flaml280": "FLAML 2.8.0", "h2o": "H2O 3.46.0.12", "lightautoml": "LightAutoML 0.4.2", "mljar": "MLJAR 1.3.2 (Compete)"}
SH = {"autogluon163@raw": "AG best", "autogluon163gpu@raw": "AG ext", "flaml280": "FLAML", "h2o": "H2O",
      "lightautoml": "LAMA", "mljar": "MLJAR"}
fp = lambda p: f"{p:.2g}"


def claim(p):
    po = p["pooled"]
    n_tasks = po["tasks"]
    holm = " (Holm-corrected across the four added systems)" if p["family"] == "secondary" else ""
    return (f"- On {n_tasks} of 30 OpenML tables never used in Vixana's development (100 to 100,000 rows), at a 300 s "
            f"budget with 2 CPUs and a 4 GB GPU, Vixana G-final won {po['won']}, lost {po['lost']} and tied {po['tied']} "
            f"against {NM[p['system']]} (median relative difference {po['median']*100:+.2f}%, Wilcoxon p = "
            f"{fp(p['claim_p_used'])}{holm}, n = {po['wilcoxon_n']}).")


G = [p for p in d["pairs"] if p["line"] == "G"]; C = [p for p in d["pairs"] if p["line"] == "CPU"]
by = {(b["pair"], b["type"]): b for b in x["by_type"]}
tt = [b for b in x["tie_tolerance"] if b["tol"] == 1e-3]

lines = []
lines.append("| Pair | regression (16) | binary (7) | multiclass |\n|---|---|---|---|")
for p in d["pairs"]:
    k = f"{p['line']} vs {p['system']}"
    cells = []
    for t in ("regression", "binary", "multiclass"):
        b = by.get((k, t))
        cells.append(f"{b['won']}/{b['lost']} of {b['tasks']}, {b['median']*100:+.2f}%" if b else "—")
    lines.append(f"| {p['line']} vs {SH[p['system']]} | " + " | ".join(cells) + " |")
by_type = "\n".join(lines)

lines = ["| Pair | registered W/L/T, p | tie tol 1e-3: W/L/T | p (uncorrected) | strata |", "|---|---|---|---|---|"]
for p, b in zip(d["pairs"], tt):
    po = p["pooled"]
    lines.append(f"| {p['line']} vs {SH[p['system']]} | {po['won']}/{po['lost']}/{po['tied']}, {fp(p['claim_p_used'])} | "
                 f"{b['won']}/{b['lost']}/{b['tied']} | {fp(b['wilcoxon_p'])} | "
                 + " ".join(f"{s} {v}" for s, v in b["strata"].items()) + " |")
tie = "\n".join(lines)

keys = [f"{p['line']} vs {p['system']}" for p in d["pairs"]]
hdr = ["Task", "Str.", "Metric"] + [f"G vs {SH[p['system']]}" for p in G] + [f"CPU vs {SH[p['system']]}" for p in C]
lines = ["| " + " | ".join(hdr) + " |", "|" + "---|" * len(hdr)]
order = {"S": 0, "M": 1, "L": 2}
for did, t in sorted(x["per_task"].items(), key=lambda kv: (order[kv[1]["stratum"]], kv[1]["name"])):
    def c(k):
        v = t.get(k)
        if v is None:
            return "excl."
        return ("W " if v > 1e-12 else "L " if v < -1e-12 else "T ") + f"{v*100:+.2f}%"
    lines.append(f"| {t['name']} ({did}) | {t['stratum']} | {t['metric']} | " + " | ".join(c(k) for k in keys) + " |")
per_task = "\n".join(lines)

md = f"""# vs_autogluon_v2: verdict (registered wording; reviewer ruling 2026-11-14)

RESEARCH_ONLY_NOT_PRODUCTION_QUALIFIED.

| File | sha256 |
|---|---|
| `{R}` | `{sha(R)}` |
| `{D}` | `{sha(D)}` |
| `{A}` (registered analysis) | `{sha(A)}` |

Run: `artifacts/research_runs/vs_autogluon_v2_run`, 720/720 cells (8 systems × 30 tasks × 3 folds). Every cell's
identity record shows backend 2d1d719d, tools 6414580b, backend/automl 265377f6, dirty false. Zero runner faults; kill
record present on every cell. Reviewer (session "Explain how Vixana works vs AutoGluon") recomputed all 12 pairs
independently from the cell receipts and matched W/L/T, medians and p exactly: **CONFIRMED**.

## Verdict

- **G-final (GPU line) beats all five systems** — AutoGluon 1.6.3 best_quality and extreme_quality, FLAML 2.8.0,
  H2O 3.46.0.12, LightAutoML 0.4.2, MLJAR 1.3.2 — on tables up to 100k rows, under the registered rule (§5, Amendment 4
  and addenda 1–4): every stratum passes, every p < 0.001, time rule passed.
- **V5.7.1 (CPU line) does not beat any system.** Against both AutoGluon presets it fails stratum M (5/5, median
  −1.27% vs best) and the overall test (p 0.21 / 0.51). Against FLAML, H2O, LightAutoML and MLJAR it passes every
  statistical rule (strata all pass; Holm p 0.011 / 0.00004 / 0.009 / 0.041) and **fails only the time rule** (max
  cell 361.32 s on 42125 folds 0 and 2, limit 360 s, missed by 1.3 s). These are reported with the time note; they
  are not passes.

## Claim wording (filled from the result file)

{chr(10).join(claim(p) for p in G)}

## Statements that go with the claim

1. **29 of 30 tables.** 46026 (Stylized_Meta_Album, 16,000 rows) is excluded from every G pair: G-final hit the 8 GiB
   cap on folds 0 and 1 (oom_kill 2 each, both attempts); fold 2 scored with oom_kill 1. This is a failure of the
   final on 1 of 30 tables (no memory guard) and is named as one. Sensitivity (reviewer): counting 46026 as a G
   failure instead, every G pair still passes (vs best 25/4/1, +3.04%, p 0.0006; vs extreme 24/5/1, +7.32%, p 0.0015;
   vs MLJAR +1.87%, p 0.0004).
2. **OOMPolicy=continue.** 6 G cells had oom_kill ≥ 1 and 4 still scored (45913 × 3, 46026 fold 2). Their scores
   equal the other systems' (45913: all systems at log loss ≈ ln 11 = 2.398; 46026: all ≈ 0), so no pair changes,
   but under the v1 regime they would have been failures.
3. **Two tables carry no signal** (45913, 46026): differences of 1e-4 or less decide win and loss there. The 1e-3
   tie result is reported beside the registered one (Table B).
4. **The G lead is by task type** (Table A): large on regression and multiclass, a tie on binary AUC (vs best
   +0.15%, vs extreme +0.03%). The sealed set is 16 regression, 7 binary, 7 multiclass (Amendment 1); that is where
   the margin comes from.
5. **Thin margins.** The S stratum vs extreme is 6 wins, 3 losses, median +0.14%: it passes the rule narrowly.
6. **Time rule.** G max 358.77 s passes by 1.2 s; CPU max 361.32 s fails by 1.3 s. Same mechanism, opposite sides
   of the line.
7. **Hardware.** G-final uses the GPU lane; best_quality, FLAML, H2O, LightAutoML and MLJAR ran on CPU (§10 item 6).
   The same-hardware comparison is extreme_quality.
8. **AutoGluon extreme failed on 5 tables** (15 cells: 42821, 45913, 46026, 46288, 47287). Its logs show TabICLv2
   either taking the whole 300 s budget or failing its memory estimate (13–17 GB needed, about 10 GB available):
   AutoGluon's own behaviour on this laptop. 4 tasks are decided by the failure penalty; on the 25 tasks it
   completed, every stratum still passes.
9. **Multiplicity.** The registration corrects across the four secondary pairs only (Holm). The four primary pairs
   (two lines × best, extreme) are uncorrected; G's p values (0.00015, 0.00058) survive a ×4 correction.
10. **Registered statements (§5, §11), unchanged.** No large-table claim (> 100k rows). Foundation-model pretraining
    overlap with the drawn tables is unknown. Python/kernel differ from v1. One laptop; AutoGluon extreme is designed
    for large GPUs. AutoGluon's default portfolio was meta-learned on OpenML data (could favour AutoGluon, never
    Vixana). 10 tasks per stratum gives low power. The new versions were built after the reserve and its loss review
    were seen. The v1 final evaluation concluded "not established" because XL was undecidable; v2 does not alter
    that — it covers tables up to 100k rows only.

**Procedure.** No re-run, no rule change, no tuning on v2's losses. Every loss becomes a case study for a later
version, which cannot use v2 as its fresh test (§11 item 9).

## Table A — descriptive by task type (wins/losses of tasks, median relative difference)

{by_type}

## Table B — tie tolerance (descriptive; registered tolerance is 1e-12)

{tie}

## Table C — every task, every pair (relative difference, positive = Vixana better; W/L/T)

{per_task}

Full scores per system: `docs/research/V2_RESULTS.md` Table 4.
"""
Path("docs/research/vs_autogluon_v2_verdict.md").write_text(md)
print("ok")
