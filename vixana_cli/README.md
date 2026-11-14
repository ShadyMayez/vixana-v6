# vixana — Vixana in your terminal

`vixana` trains and uses Vixana from any terminal: your laptop, or a server over SSH. Everything runs locally and
your data never leaves the machine. It is a thin layer over the two frozen v2 engines, through the same
`backend/automl/vixana_engines.py` the Studio app uses, and adds no modelling of its own:

| `--engine` | Engine | Runs |
|---|---|---|
| `cpu` (default) | Core V5.7.1 | in this Python |
| `gpu` | G-final | in the GPU environment (a worker process); falls back to V5.7.1's routes where its guards say so |

`VIXANA_ENGINE` sets the default. `doctor`, `info` and `version` show the engine. `predict`, `evaluate` and `info`
take either kind of model file; a G-final model predicts in the GPU environment (`info` works without it), and the
worker is stopped when the command ends.

**GPU environment.** `VIXANA_GPU_PYTHON` (the GPU venv's python: torch with CUDA, Kumo-Tabular) and
`VIXANA_MODELS_DIR` (Kumo / TabICL weights). When they are not set and `~/.local/share/vixana/venvs/gpu` or
`~/.local/share/vixana/models` exist, the CLI uses those. `--engine gpu` refuses to start when the venv or weights
are missing, CUDA is not visible, or another process is using the GPU; `doctor` shows why. Ctrl-C during a GPU fit
stops the worker.

> Research build — `RESEARCH_ONLY_NOT_PRODUCTION_QUALIFIED`.

## Install

The CLI runs from a checkout of this repository with Python 3.10+ and the backend's dependencies
(pandas, numpy, scikit-learn, lightgbm, catboost, xgboost, cloudpickle, rich; torch + tabicl for TabICL).

```bash
ln -s "$PWD/bin/vixana" ~/.local/bin/vixana
```

```bash
vixana doctor
```

`bin/vixana` sets `PYTHONPATH` to the repository root and runs `python3 -m vixana_cli` with the first of `python3`,
`python3.14`, `python3.13`, `python3.12` that has pandas and rich; set `VIXANA_PYTHON` to choose (for example a
virtualenv's `python`).

**TabICL checkpoint** (`tabicl-classifier-v2-20260212.ckpt`, BSD-3-Clause). The first file found is used, and
`fit` and `doctor` accept it only if its sha256 matches the freeze record:
1. `VIXANA_TABICL_CHECKPOINT` (the file, or its folder);
2. `artifacts/models/tabicl/` in the checkout (or next to a release build);
3. `$VIXANA_MODELS_DIR/tabicl/`;
4. `~/.local/share/vixana/models/tabicl/` (`$VIXANA_HOME/models/tabicl/` when `VIXANA_HOME` is set).

Without one, classification trains without TabICL (different from the frozen V5.7.1), and `doctor` says where it
looked.

## Usage

```bash
vixana fit train.csv -t churn --time 10m           # writes train.vixana in the current folder
```

```bash
vixana predict train.vixana new_rows.csv --proba   # writes new_rows.predictions.csv
```

```bash
vixana evaluate train.vixana holdout.csv           # holdout.csv must contain the target column
```

```bash
vixana info train.vixana
```

| Command | What it does |
|---|---|
| `vixana` | logo and short help |
| `vixana fit DATA -t COL [--engine cpu\|gpu] [--time 5m] [--task auto\|classification\|regression] [--threads N] [--seed 42] [-o MODEL] [-f] [--json]` | train, show out-of-fold metrics and the leaderboard, save a `.vixana` file (default `<data stem>.vixana`; `-f` overwrites) |
| `vixana predict MODEL DATA [-o OUT] [--proba] [--json]` | a `prediction` column, plus `p_<class>` columns with `--proba`; extra columns (the target too) are ignored; default `<data stem>.predictions.csv` |
| `vixana evaluate MODEL DATA [--json]` | metrics on rows that have the target |
| `vixana info MODEL [--all] [--json]` | summary, out-of-fold metrics, leaderboard (`--all`: every candidate) |
| `vixana doctor [--json]` | Python, CPUs, RAM, library versions, engines (and the GPU), TabICL checkpoint (sha256), freeze consistency |
| `vixana version [--json]` | version information |

- **Data formats:** csv (`,` `;` tab or `|` sniffed), tsv, txt, parquet/pq, feather, json, jsonl, xlsx/xls. Output
  format follows the extension (csv by default).
- **Time budget:** `300`, `90s`, `5m`, `1.5h`, `1h30m`. The engine may run a little past it while it finishes.
- **Threads:** default `VIXANA_CORE_THREADS`, else half the CPUs up to 4.
- **Scripting:** the UI goes to stderr; `--json` prints only JSON on stdout (errors as `{"error": "..."}`).
  Exit codes: 0 ok, 1 error, 2 usage, 130 interrupted. `--debug` shows tracebacks and library warnings.
- **Over SSH:** run long fits in `tmux`/`screen`, or `nohup vixana fit … --json > fit.json 2> fit.log &`.
  Without a TTY the logo becomes one line and the spinner turns into timestamped progress lines. `NO_COLOR=1`
  turns colour off.
- **Model files** are Python pickles: only open `.vixana` files you or your team made.

## Code layout

| File | Role |
|---|---|
| `cli.py` | argparse commands and rich output |
| `engine.py` | the only place the engine is imported (lazily); change it to upgrade the engine |
| `data.py` | table reading/writing by extension, time-budget parsing |
| `banner.py` | the ANSI Shadow logo with the cyan → violet gradient, and its fallback |
| `release.py` | release mode: on/off, and scrubbing internal paths from messages |
| `model_io.py`, `_xgb_noop.py` | saving models without engine code or internal paths, and the file audit |

Tests: `tests/test_vixana_cli.py` (includes a 20-second fit → predict → evaluate → info round trip).

## Release build (no source shipped)

Users of a release get a native binary, not this repository. Nothing below has been compiled yet: the build is
heavy (CPU, several GiB of RAM, Nuitka downloads), so run it on a quiet machine.

| File | Role |
|---|---|
| `packaging/build_release.sh [--standalone\|--onefile]` | Nuitka compile of `packaging/vixana.py` (the CLI, `vixana_core_v5_7`, `app_core_v5_7` and the frozen cores) into `dist/release/vixana`; refuses to start below 12 GiB free RAM / 15 GiB free disk; strips docstrings; then runs the checker and a `version`/`doctor` smoke |
| `packaging/runtime_data.py` | writes the JSON the binary embeds: only the values the engine reads from the four frozen records (no research notes, source paths, hashes or competitor settings), checked equal to the originals |
| `packaging/check_release.py --dist DIR` / `--image IMG` | fails on any `.py`/`.pyc` from this repo, any Vixana content in Python files, or repo path strings (checkout path, home folder, worktrees, `backend/automl/…py`) in any file or in the image metadata |
| `packaging/Dockerfile.release` | `debian:bookworm-slim` plus the binary only; built with `dist/release` as the context, so the repository never enters the build |

```bash
packaging/build_release.sh --standalone
```

```bash
docker build -f packaging/Dockerfile.release -t vixana:release dist/release
```

```bash
python3 packaging/check_release.py --image vixana:release
```

Build on a system whose glibc is no newer than the image's (Debian 12): for example inside a
`python:3.12-slim-bookworm` container with the engine's dependencies and Nuitka. Use a Python version Nuitka
supports.

**Release mode.** The release binary sets `VIXANA_RELEASE=1` (any Nuitka-compiled CLI is in release mode too):
`--debug` is disabled and hidden, errors show no tracebacks and no internal paths, `--json` output drops internal
paths, and `doctor` shows versions and checks only. From the repo, `VIXANA_RELEASE=1 bin/vixana …` shows the same.

**Model files.** `vixana fit` saves through `vixana_cli/model_io.py`, not the engine's cloudpickle `save`, so a
`.vixana` file holds weights, settings and engine *names*, never engine *code*:
- the engine's three local objects are saved by name: the TabM network is rebuilt at load by the frozen
  `_tabm_net` plus its weights, XGBoost's training-only time-cap callback becomes a no-op callback, and the
  RealMLP clip function is taken again from the frozen `_robust_pre`;
- any other function or class that would be stored by value makes the save refuse with an error;
- absolute paths are stripped from the reporting strings (notes, candidate messages, prep report, metadata);
- the written file is audited (no by-value code constructors, no checkout path, no engine source paths) before it
  replaces the target.

G-final files hold the fitted model's bytes as written by the GPU worker (plain cloudpickle); `fit` re-saves those
bytes through the same rules inside the GPU environment (`python -m vixana_cli.model_io repickle`), and the audit
also reads pickles nested inside the file.

Predictions are identical before and after save → load (tested on binary, multiclass and regression models, and on
TabM / XGBoost / RealMLP objects from both engine modules). Model files still need `vixana_cli` to load, and they are
pickles: only open model files you trust.

## Honest limits

- A compiled binary on the customer's machine stops casual access to the code (no `.py` files, no docstrings,
  no tracebacks), **not** a determined reverse engineer: native code can be disassembled, and any key inside the
  binary can be extracted.
- The strongest protection is server mode: the engine runs on our machine and only predictions leave it.
- The licence/EULA must forbid reverse engineering, decompiling and extracting model files' contents.

## Next steps

- **Run the release build** on a quiet machine, then `check_release.py` on the folder and the image.
- **Studio app and GPU worker saves.** The app's output writer (`backend/automl/vixana_core_v5_7_outputs.py`: `model.save` and a
  `cloudpickle.dump` of the deployable) and `backend/automl/gpu_worker.py` (`model.save`) still store code by value;
  switch them to `vixana_cli.model_io.save_object` before
  Studio-made models are shared.
- **Optional model-file encryption** on top of `model_io`, only if wanted: obfuscation, not real security.
- **Licence keys.** Signed, offline-verifiable licence files (Ed25519 public key in the binary; customer, seats,
  expiry, feature flags) checked at start-up, so it keeps working on air-gapped servers.
- **Server / API mode.** `vixana serve MODEL` exposing a local HTTP prediction endpoint (and a job queue for fits)
  for teams on a shared server, still with data kept on that server.
- **Engine upgrade.** After the next freeze, point `engine.py` at the frozen XL engine and bump the version.
