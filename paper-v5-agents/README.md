# Paper: Multi-Agent LLM AutoML on a 4 GB Consumer GPU

Agent liveness, role ablation and accuracy against statistical AutoML on the AutoML Benchmark. A case study of one
local multi-agent pipeline (called MAP in the paper; `backend/brain/v5` in this repository), built from existing records.

| File | What it is |
|---|---|
| `main.tex`, `main.pdf` | The paper, ICML 2026 template in preprint mode (from the ml-paper-writing skill; `icml2026.sty`, `icml2026.bst`) |
| `figures/make_figures.py` | `teaser.pdf`, `fold_times.pdf` and `tables/per_task.tex`, from `evidence/*.json` |
| `refs/references.bib` | Built by `refs/fetch_bib.py` from arXiv records and the V6 paper's verified entries |
| `EVIDENCE_INVENTORY.md`, `papers/STUDY.md` | What records exist, and how the compared papers are built |
| `evidence/` | Scripts and outputs behind every number (`v6_resources.py` and `receipts_lib.py` served the first draft only) |

No new run was made. A registered head-to-head study (`docs/research/v5_agents_v1_registration.md` on branch
`research/v5-agents-vs-v6`) was withdrawn by the owner before any cell ran.

## Recompute and build

```bash
cd paper-v5-agents/evidence && python3 amlb_parse.py <AMLB paper PDF> && python3 v5_logs.py ~/.codex/Vixana ../../docs/openml_benchmark_real_results.json && python3 v5_vs_amlb.py ../../docs/openml_benchmark_real_results.json amlb_1h.json v5_logs.json && python3 v7_roles.py
```

```bash
python3.14 paper-v5-agents/figures/make_figures.py
```

```bash
podman run --rm -v "$PWD/paper-v5-agents:/paper:Z" -w /paper vixana-tex latexmk -pdf -interaction=nonstopmode main.tex
```

The liveness counts are quoted from the case study (`mayez2026liveness`, Tables 2 to 5); its call logs are not in this
repository. The original V5 run logs are in `~/.codex/Vixana` and are read only.
