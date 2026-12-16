# Vixana 6.0

Vixana trains machine-learning models on tables. The engines are frozen (`v6.0.0_freeze.json`):

| Engine | Name | Runs on |
|---|---|---|
| `cpu` (default) | Vixana Core V5.7.1 | any computer |
| `gpu` | Vixana G-final | NVIDIA GPU with the GPU environment (`~/.local/share/vixana/venvs/gpu`, `…/models`) |

You can use Vixana in three ways, and all three sign in with a Google account
(see [SETUP_GOOGLE_SIGNIN.md](SETUP_GOOGLE_SIGNIN.md)).

The website has a Vixana account. `vixana login` signs in through the website, the way Claude Code does; see
[ACCOUNTS.md](ACCOUNTS.md).

## Desktop app (Linux, Windows)

The Studio runs in its own window, and training runs on this computer.

- **Install:** Linux `.AppImage`, `.deb` or `.rpm`; Windows `.msi` or `-setup.exe`. Installers come from the
  `desktop` GitHub workflow, which runs on a `v*` tag or by hand.
- **First start:** the app creates its Python environment and installs the engine. This takes a few minutes and
  needs internet once. Later starts take seconds.
- **Sign in:** **Sign in with Google** opens your browser, and you come back to the app signed in.
- **Logs:** `~/.local/share/vixana/logs/desktop-backend.log` (Windows: `%LOCALAPPDATA%\Vixana\logs`).
- **Development run (from a checkout):**

  ```bash
  cd vixana && npm run build && cd ../desktop && npm install && npx tauri dev
  ```

  Building on Linux needs the WebKitGTK dev packages. Without root, use the container:
  `podman build -t vixana-desktop-build -f desktop/Containerfile.linux-build desktop`.

## Command line (`vixana`)

```bash
ln -s "$PWD/bin/vixana" ~/.local/bin/vixana
vixana login                 # Google in the browser (--device over SSH, --server URL for a Vixana server)
vixana                       # interactive session: /fit, /predict, /models, /engine, /help …
vixana fit train.csv -t churn --time 10m
vixana predict train.vixana new.csv
```

- **Interactive session:** `vixana` with no command opens it, like Claude Code. Commands work with or without
  the slash. Tab completes commands and file names, and history is kept.
- **Sign-in:** release builds (`VIXANA_RELEASE=1`) ask you to sign in before training (`VIXANA_REQUIRE_LOGIN=0`
  turns this off). A checkout asks only when `VIXANA_REQUIRE_LOGIN=1`.

## Server (Docker)

```bash
cp deploy/server/.env.example deploy/server/.env      # Google web client, allowed accounts, public URL
docker compose up -d --build                           # http://localhost:8765
docker compose --profile https up -d --build           # with Caddy and automatic HTTPS
```

- **What runs:** one container (`deploy/server/Dockerfile`) holds the Studio and the API (`python -m backend.serve`).
  Every API call needs a Google session (`VIXANA_AUTH_MODE=google`).
- **Data:** users, sessions, jobs and models live in the `vixana-data` volume.
- **TabICL weights:** copy them to `/data/models/tabicl/` in that volume.
- **Health check:** `GET /healthz`.
- **CLI:** `vixana login --server https://…` signs the CLI in to the server, then `vixana jobs` lists the server's jobs.

## Notebooks

The Studio's notebooks are a convenience for exploring data and models next to experiments; no accuracy or
benchmark claim depends on them. Each notebook runs its own Python kernel on the machine running the backend (at most
4 at once; `VIXANA_MAX_KERNELS`), with the signed-in user's rights there. Only the Studio's own pages may open a
kernel connection. Rich cell output (HTML, SVG) is sanitised and shown in a sandboxed frame with no access to the
Studio's session. Not yet available: code completion, object inspection, a variable viewer and interactive widgets.

## Automations (desktop app)

Automations run on **n8n**, the workflow tool, built into Vixana as one app
([plan and licence](../architecture/AUTOMATIONS_N8N.md)):

- **Nothing to install:** on its first start Vixana sets n8n up by itself in the background (the official `n8n`
  package, 2.49.9, from npm; Node.js 24 when the computer has none; about 7 minutes and 2.7 GB, once), like the
  engine. Then n8n starts with Vixana and stops with it.
- **One app:**
  - n8n's editor shows inside the Vixana window, with Vixana's fonts and colours.
  - n8n's own sidebar, account menu and settings menu are hidden. Vixana's tabs (Workflows, Templates), its Assistant button and
    **Settings › Automations** take their place.
  - There is one user, you: Vixana signs n8n in for you.
- **Everything n8n has:** its 445 built-in nodes and 127 AI nodes, triggers, credentials and executions.
- **Vixana's nodes:**
  - **Vixana Model** predicts with a model from the Data section, trained here or uploaded.
  - **Vixana Data** reads or saves a dataset.
- **One assistant, n8n's own,** on the Assistant tab and in the editor.
  - It runs on the account you choose in **Settings › Automations**: Antigravity, Claude Code, Codex, OpenCode, or an
    API key (an API key is fastest).
  - It knows Vixana: your models and datasets, the Vixana nodes, and Vixana's tools to look at them.
  - It builds, runs and checks workflows.
  - Its code sandbox (n8n's builder needs one) runs on this computer, isolated with bubblewrap on Linux. No Docker or
    other account is needed.
- **Beside the editor:** the assistant opens in a panel next to the workflow and knows which workflow is open.
- **Always running (Settings › Automations):** closing the window leaves Vixana's engine and n8n running, like a chat
  app, so active automations continue; the next start reuses them. "Start in the background when I log in" brings them
  back after a restart (`vixana-desktop --background`). On a server, `python -m backend.serve` keeps running anyway.
- **Measured here:** a published webhook workflow with a Vixana model answered in about 27 ms (median). The assistant
  on Antigravity answered a question about a workflow in about 54 s.
- **Desktop only:** on only when `VIXANA_AUTOMATIONS=1`, which the desktop app sets. n8n listens on 127.0.0.1 only;
  webhooks and forms answer at `/n8n/webhook/…` and `/n8n/form/…` on the app's address.

## Data (Data section)

- **Datasets:**
  - Upload CSV, Excel, Parquet or JSON.
  - Each experiment's training data and the prediction files are found and listed too. **Keep** copies one into the
    library; the originals are never moved.
  - On each dataset: preview with column types, Train on it, Open in a notebook, download, delete.
- **Models:** the ones you trained, and ones you add from anywhere:
  - a Hugging Face model id or downloaded folder;
  - ONNX;
  - scikit-learn (you confirm you trust the file, because these files can run code);
  - `.vixana`.

  ONNX and Hugging Face support install in the app when first needed.
- **Everywhere:**
  - In a notebook: `vixana.load("name")`, `vixana.save(df, "name")`, `vixana.models()`, `vixana.predict(id, df)`.
  - In automations: the Vixana Model and Vixana Data nodes.
- **Notebooks:** **Upload notebook** takes an `.ipynb` from Kaggle, Colab, GitHub or your computer.

## 6.6.0 (2026-12-16)

The installers of 6.5.0 were built before the last Studio changes, so 6.6.0 carries them too.

- **Home is a live picture of the workspace:** a neural sphere with light running along its paths, and instrument panels
  for runs, notebooks, scores, data, engines and automations. Drop a table on it to start an experiment.
- **One AI workspace** (the **AI** page) with the full Studio behind it: experiments, data, models, notebooks, automations,
  code and Deploy.
- **The desktop app:** one window only (a second launch brings the first to the front), Quit from the tray really quits,
  and the Live signal and wave monitor follow what is training.
- **The Vixana Agent.** The same agent works in AI, Code, notebooks and automations, whichever program does the thinking
  (Claude Code, Codex, Antigravity, OpenCode, a local Ollama, or an API key):
  - it knows Vixana (a bundled guide) and can open a page for you;
  - it remembers: notes kept as Markdown files that open as an Obsidian vault (one folder, changeable);
  - it reads skills from your agent folders and from **skill packs** you install in Settings, AI agents (Superpowers, ECC,
    Matt Pocock's, Karpathy's, Graphify, Impeccable, or any GitHub address); a pack is downloaded only when you press Install;
  - it keeps a task board for multi-step goals.
- **Building a project with role agents** (needs an API provider or Ollama; agent programs use their own sub-agents):
  a data scout finds public data on the Hugging Face Hub and adds it to your library, a trainer starts experiments and
  improves the notebook, a builder writes the app in your project folder, a wiring agent connects the model to it, and a
  reviewer checks everything. Every download, experiment, command and deployment waits for your Approve.
- Release tooling: `scripts/release_version.py` keeps the version the same in every file
  ([how to release](RELEASING.md)).

## 6.5.0 (2026-12-14)

6.2.0, 6.3.0 and 6.4.0 were prepared but never tagged, so 6.5.0 carries their changes too.

- **Automations run on real n8n, built into Vixana:**
  - It is set up by itself on the first start.
  - It is shown with Vixana's look and Vixana's own tabs and settings, with one user.
  - It has Vixana Model and Vixana Data nodes.
  - There is one assistant, n8n's own, running on your Antigravity, Claude Code or Codex account or an API key, and
    knowing your models and data. This replaces Vixana's own workflow engine and editor from 6.3, which never shipped. That engine is off
  and its scheduler does not start.
- **A fair AutoML comparison** (owner: "Make it fair, make it right"):
  - "Best" appears only when the top system's lead is beyond noise. A paired bootstrap over the held-out rows checks
    it; a 95% interval of the gap that includes zero means "tied". Otherwise the top row says "Top score, not a clear
    win".
  - Each system's gap to the top score, with its interval, is shown, together with its own validation score on the
    training rows, marked as optimistic.
  - Train time is measured inside each system's own process for every system.
  - The 0.5 cut-off behind accuracy, balanced accuracy and F1 is stated.
  - The Metrics tab says why its cross-validation differs from the held-out comparison.
  - Every system's held-out predictions are saved in `holdout_predictions.csv`, so anyone can recheck the scores.
- **The Data section** keeps datasets and models, including models uploaded from anywhere (Hugging Face, ONNX,
  scikit-learn), and makes them usable in notebooks and automations.
- **Notebooks** can be uploaded, and every notebook has `vixana` for the Data section.
- **Notebooks keep Vixana's assistant**, with its "What should we work on?" screen and its agent button to install and
  sign in to Antigravity, Claude Code or Codex.

### Also in 6.5.0 (prepared as 6.4.0)

- **The assistant (desktop app).** An AI agent you chat with, beside every notebook and in the automation editor
  ([plan and decisions](../architecture/ASSISTANT.md)).
  - In a notebook it reads the cells and their outputs, writes and runs code in the notebook's own Python, and
    reports scores honestly: the notebook's own cross-validation and metric, before → after, with the noise.
  - In the automation editor it picks the model you asked for, adds, connects and sets up the steps, test-runs them
    and fixes what fails.
  - Agents: **Antigravity**, **Claude Code**, **Codex** and **OpenCode** with your own account. Install and sign in
    from *Settings › AI agents*, using each vendor's own installer and sign-in. Or a model through an API key:
    Anthropic, OpenRouter, OpenAI, xAI Grok, Groq, Google Gemini, Ollama on this computer, or any OpenAI-compatible
    address. Keys stay on this computer.
  - *Ask* mode (the default) waits for your Allow before code or a workflow runs; *Auto* does not ask.
  - Vixana's tools reach the agents through Vixana's own MCP server, for agents run by the app. The ACP protocol is
    used for Antigravity and OpenCode.
- **Automation steps have coloured icons** by kind (files green, web calls indigo, webhooks pink, …), as in other
  workflow tools; the cards stay black and white.
- **A new look.** A soft-black frame (no pure black) with each page in a rounded light panel, and a redesigned Home:
  the decorative shapes are gone. A dark panel is still in the account menu.

### Also in 6.5.0 (prepared as 6.3.0)

- **Automations (desktop app).** An n8n-style workflow builder inside the app, in the Studio's own style. Your
  trained models are steps: one after another, or side by side. Triggers can be a schedule, a folder of incoming
  CSVs, or a local webhook. Each run keeps every step's rows, time and errors. Starters: score a file, webhook →
  model → answer, two models side by side. Built on our own engine, not on n8n, whose licence (Sustainable Use,
  fair-code) does not fit Vixana.
- **Fixes:**
  - The server now runs the API's start-up and shut-down steps. Before, notebook kernels were not stopped
    when the backend shut down, because the API is mounted under `/api` and never got those events.
  - The desktop log is no longer filled with LightGBM `eval_set` deprecation warnings (the engine is unchanged)
    or MLflow's hint for coding agents.
  - The desktop backend keeps the same port between starts when it can.
  - Tauri's generated permission files are ignored by git.
  - A CLI test that failed depending on test order now passes.

## 6.2.0 (prepared 2026-11-18, not released; included in 6.3.0)

- **Compare with other AutoML systems.** AutoGluon, H2O, FLAML, LightAutoML and MLJAR install on demand, from the
  Studio's comparison page or `vixana compare`, and run on the same table and budget as Vixana.
- **The results notebook rebuilds the model in plain code.** It repeats the preparation in pandas and refits the
  blend's plain members (scikit-learn, LightGBM, CatBoost) with their exact settings, then shows that score beside
  Vixana's. Members that are not plain library models are listed and left out.
- **Early finishes are explained.** A run that ends well inside its time budget now says so: every candidate model
  finished, and more time would not change the result. Making the engine fill the whole budget was tested on 57
  tables and rejected (`docs/research/budget_fill_v1_result.md`), so the CPU engine is still Core V5.7.1.
- **A friendlier look** for the Studio and the website.
- **Fix:** clean checkouts and builds now include the engine's packaged portfolio file.

## 6.1.1 (2026-11-16)

- **Notebooks run.** 6.1.0's installed app lacked the WebSocket library, so a notebook never connected to Python and
  no cell could run.
- **The results notebook reproduces the scores.**
  - Every experiment saves its out-of-fold predictions (`oof_predictions.csv`).
  - The notebook loads the trained model from its own folder and predicts with it.
  - It recomputes the reported out-of-fold and test scores with scikit-learn, ending with a check that they match.
  - It no longer retrains or points at a developer's folders.
- **A redesigned notebook editor in the Jupyter way**:
  - `In` / `Out` prompts;
  - a Jupyter toolbar with a cell-type switch;
  - a Python 3 status circle;
  - muted syntax colours;
  - tinted errors.
- **Your experiments are kept in your Vixana folder** (`~/.local/share/vixana/studio`; `%LOCALAPPDATA%\Vixana\studio`;
  the Docker server's `/data` volume), not inside the program folder, which may be read-only and is replaced on
  updates.
- **Fixes**:
  - after an update the Studio could show its old page;
  - after a restart a finished experiment's log, target, dataset, budget and duration were blank;
  - consistent page names (Experiments, Predictions).

## 6.1.0 (2026-11-15)

- **Vixana account**: sign in on the website. `vixana login` links the terminal to that account through the website
  ([ACCOUNTS.md](ACCOUNTS.md)).
- **Desktop app, fixes**:
  - Sign in with Google works (6.0.0 refused it: "Command google_sign_in not allowed by ACL").
  - The Linux AppImage starts its Python (6.0.0 failed on first start because its launcher sets `PYTHONHOME`).
  - Your Google profile picture shows.
  - The account row is no longer cut off.
- **Desktop app, new**:
  - Its own slim title bar: move, minimize, maximize, close.
  - A rounded app icon.
  - Content centred when the window is large.
  - A **Docs** page explaining how to use Vixana and how a run works.
- **Unchanged**: the engines (frozen, `v6.0.0_freeze.json`).

## 6.0.1 (command line only, 2026-11-15)

- `vixana login` signs in through the website and links the terminal to your Vixana account, the way Claude Code does.
  See [ACCOUNTS.md](ACCOUNTS.md).
- `vixana login --google` keeps the direct Google sign-in.
- `whoami` shows the Vixana account and renews its token once a day; `logout` also ends the session on the server.
- The desktop app and the engines are unchanged. Release v6.0.1 carries the same 6.0.0 installers.

## Not in 6.0

- The CLI cannot send training jobs to a server yet; `fit` runs locally. Use the Studio on the server instead.
- Installers are not code-signed. Windows SmartScreen and some Linux desktops will warn.
- The Windows installer is checked on Windows by CI (install, first start, the command-line installer), not by hand; the Linux bundles were built and the app was started and checked on Fedora.
- The desktop app's GPU engine uses the GPU environment if it is installed; the app does not install it.
