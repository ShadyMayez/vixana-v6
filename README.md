<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="brand/logo/wordmark-white-1200.png">
    <img alt="Vixana" src="brand/logo/wordmark-black-1200.png" width="360">
  </picture>
</p>

<p align="center">Local-first AutoML for tabular data. Train a strong model on the laptop where your data already lives.</p>

---

Give Vixana a table and a time budget. It trains gradient-boosted trees, linear models, nearest neighbours and small
neural networks, checks every one on rows it has not seen, stacks and joins the best into one calibrated predictor,
and returns within the budget. With a small NVIDIA GPU (4 GB is enough) it also runs an open-weight tabular
foundation model in a parallel lane. Your data never leaves the machine.

## Results

Pre-registered evaluation on 30 OpenML tables that were never used during development (100 to 90,000 rows), 300 s
budget, one laptop (2 CPU threads, GTX 1650 4 GB):

| Vixana | vs AutoGluon 1.6.3 best | vs AutoGluon extreme (GPU) | FLAML | H2O | LightAutoML | MLJAR |
|---|---|---|---|---|---|---|
| **G-final** (GPU) | 25–3–1, +3.9% | 24–4–1, +9.1% | 24–4–1 | 26–2–1 | 26–2–1 | 25–3–1 |
| **V5.7.1** (CPU only) | 18–11–1, +0.2% (not significant) | 18–11–1 | 22–6–2 | 25–4–1 | 24–6–0 | 20–9–1 |

Won–lost–tied tables and median relative improvement. G-final beats all six under the registered rule. The CPU-only
engine is more accurate than FLAML, H2O, LightAutoML and MLJAR, but it does not beat AutoGluon and missed the
registered time limit by 1.3 s on one table. Full protocol, caveats and per-task scores: [`docs/research/V2_RESULTS.md`](docs/research/V2_RESULTS.md),
the verdict in [`docs/research/vs_autogluon_v2_verdict.md`](docs/research/vs_autogluon_v2_verdict.md), and the
paper in [`paper/`](paper/).

## Use it

| | |
|---|---|
| **Command line** | `vixana login`, then `vixana` for the interactive session or `vixana fit train.csv -t target --time 5m` |
| **Desktop app** | Linux (`.AppImage`, `.deb`, `.rpm`) and Windows (`.msi`, `.exe`) from the `desktop` workflow |
| **Server** | `docker compose up -d` with Google sign-in for your team |
| **Python** | `from backend.vixana_engine import VixanaPredictor` — `fit`, `predict`, `predict_proba`, `save`, `load` |

Install and setup: [`docs/release/README.md`](docs/release/README.md). Google sign-in: [`docs/release/SETUP_GOOGLE_SIGNIN.md`](docs/release/SETUP_GOOGLE_SIGNIN.md).

```bash
ln -s "$PWD/bin/vixana" ~/.local/bin/vixana
vixana doctor
vixana fit train.csv -t churn --time 5m
vixana predict train.vixana new.csv
```

## Engines

Both engines are frozen ([`docs/release/v6.0.0_freeze.json`](docs/release/v6.0.0_freeze.json)) and share all code.

- **V5.7.1** (CPU): screening, bagged cross-validation, a learned portfolio, two-level stacking, greedy ensemble
  selection, temperature calibration, and a TabICLv2 blend for classification.
- **G-final** (GPU): the same pipeline plus Kumo-Tabular in a GPU lane whose out-of-fold predictions compete for
  ensemble weight like any other model.

Every component and pretrained weight in both engines allows commercial use.

## Repository

| Path | Contents |
|---|---|
| `backend/vixana_engine/` | The engine (both frozen configurations) and its predictor API |
| `backend/` | API server, sign-in, notebooks, the Studio's backend |
| `vixana/` | Vixana Studio, the web app (experiments, models, predictions, and notebooks as a convenience feature) |
| `vixana_cli/` | The `vixana` command-line tool |
| `desktop/` | Desktop app (Tauri) for Linux and Windows |
| `deploy/server/` | Server image and compose files |
| `docs/research/` | Registrations, freezes, results and analysis scripts of every evaluation |
| `paper/` | The paper, its figures and its verified bibliography |
| `brand/` | Logo, wordmark and identity guide |
| `website/` | Product website, with the desktop downloads and the command-line install scripts |
| `tests/` | Tests |

Developer notes (environments, test commands, internal architecture): [`docs/development/DEVELOPER_README.md`](docs/development/DEVELOPER_README.md).

## Licence

Vixana is source-available under the [PolyForm Noncommercial License 1.0.0](LICENSE.md). You may use, change
and share it for any noncommercial purpose: personal use, research, study, teaching, and use by charities,
schools and public bodies. Commercial use needs a separate licence from the author. Third-party parts keep their
own licences: the fonts in `brand/fonts/` are under the SIL Open Font License, and the pretrained models the
engines download (TabICLv2, Kumo-Tabular) are under their publishers' terms (see the paper's licence appendix).
