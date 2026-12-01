# Paper: LLM Agents or Statistical Planning for Local AutoML?

| File | What it is |
|---|---|
| `main.tex`, `main.pdf` | The paper (layout of `paper/main.tex`, the V6 paper) |
| `refs/references.bib` | Built by `refs/fetch_bib.py`: new entries from arXiv's BibTeX export, accepted only if the title matches the arXiv API record (`refs/fetch_report.json`); shared entries copied from the V6 bib |
| `EVIDENCE_INVENTORY.md` | What V5 evidence existed before the paper (step 1) |
| `papers/STUDY.md` | The literature: 24 papers fetched by arXiv id, what they claim, how they are built (PDFs and text git-ignored) |
| `evidence/` | Scripts and their outputs behind every number |

No new run was made for this paper. A registered head-to-head study (`docs/research/v5_agents_v1_registration.md` on
branch `research/v5-agents-vs-v6`) was approved by the reviewer and withdrawn by the owner before any cell ran.

## Recompute the numbers

```bash
python3 paper-v5-agents/evidence/amlb_parse.py <V6 worktree>/paper/automl-papers/pdf/2022_amlb.pdf   # writes amlb_1h.json (run inside evidence/)
python3 paper-v5-agents/evidence/v5_logs.py ~/.codex/Vixana docs/openml_benchmark_real_results.json  # fold provenance, rescues, K-fold tasks, fold times (run inside evidence/)
python3 paper-v5-agents/evidence/v5_vs_amlb.py docs/openml_benchmark_real_results.json amlb_1h.json v5_logs.json   # Table 3 (15 and 12 tasks)
python3 paper-v5-agents/evidence/v7_roles.py                                                          # V-7, V-7b
cd .local-worktrees/agents-v1 && PYTHONPATH=$PWD python3.14 ../../paper-v5-agents/evidence/v6_resources.py   # Table 4 (V6 rows)
```

The liveness numbers (Table 2) are quoted from the owner's manuscript (`~/Downloads/Schema_Valid_Liveness_Shady_Mayez.pdf`,
Tables 2 and 4, Sections 5.1-5.4); its call logs are not in this repository. The V5-Agents durations are from
`docs/benchmark/live_benchmark_tracker.md` (four tasks). V6 accuracy numbers are the registered results of the V6 paper.

## Build

```bash
podman run --rm -v "$PWD/paper-v5-agents:/paper:Z" -w /paper vixana-tex latexmk -pdf -interaction=nonstopmode main.tex
```
