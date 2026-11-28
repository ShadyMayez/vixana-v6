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

Workflows that run on this computer, with trained models as steps
([decision record and design](../architecture/AUTOMATIONS.md)). Open **Automations** in the desktop app:

- **Building:** press **+** (or Tab) and pick a step from the list on the right; it connects itself. Double-click
  a step for its details: Input | Parameters and Settings | Output.
- **Triggers:** Manual, Schedule, Webhook, Folder, Form, Chat, Error, and Called by another workflow.
- **Steps:** about 50 of Vixana's own, in the groups AI, Vixana, Data transformation, Flow, Files and Core, with
  `{{ }}` expressions in their parameters.
- **Model steps:** they predict with an experiment's saved model and never refit.
- **Running on its own:** an automation that is switched on runs while the app is open.
- **Webhook addresses:** they stay the same between starts, because the backend keeps port 47321 when it is free
  (`VIXANA_DESKTOP_PORT`).
- **Where things are kept:** workflows and their runs are in `<VIXANA_HOME>/studio/automations/`.
- **Desktop only:** the feature is on only when `VIXANA_AUTOMATIONS=1`, which the desktop app sets. The Docker
  server keeps it off.

## 6.5.0 (not released yet)

6.2.0, 6.3.0 and 6.4.0 were prepared but never tagged, so 6.5.0 carries their changes too.

- **The automation editor works like n8n's**, in Vixana's own style and with our own code
  ([plan](../architecture/AUTOMATIONS.md)).
  - Small square steps with the name under them; triggers have a rounded left side. AI Agent steps are wide, with
    Chat Model, Memory and Tool ports underneath; those sub-steps are round.
  - A **+** after every free output and on every connection. *Add first step* on an empty canvas. Fit, zoom and
    tidy up at the bottom left, **Execute workflow** at the bottom centre, **Editor | Executions** at the top.
  - The step list is on the **right**, with search and the groups AI, Vixana, Action in an app, Data
    transformation, Flow, Files and Core.
  - Double-clicking a step opens its details: what came in, its parameters and settings, and what went out, each as
    Schema, Table or JSON. Drag an input field into a parameter to make an expression. **Execute step** runs it
    and the steps before it.
  - Logs at the bottom; a chat window for workflows that start with a Chat trigger.
- **New steps (Vixana's own):**
  - **Flow:** If, Switch, Filter, Merge, Wait, No operation, Stop and error, Execute workflow.
  - **Data transformation:** Edit fields, Rename keys, Split out, Aggregate, Summarize, Sort, Limit, Remove
    duplicates, Compare datasets, Date & time, Crypto, XML, Code (Python).
  - **Files:** Convert to file, Extract from file.
  - **Core:** HTTP request, Send email (SMTP), Execute command, RSS read.
  - **AI:** AI Agent and Basic LLM chain, with chat models, a memory, and tools (Calculator, HTTP request,
    Wikipedia, Vixana model, another workflow).
  - **Triggers:** Form, Chat, Error, Called by another workflow.
  - Every step has settings: Always output data, Execute once, Retry on fail, On error (stop, continue, or an error
    output), and Notes.
  - Credentials (SMTP, bearer token, header, basic) are kept on this computer and readable only by your user.
- **The assistant panel is a builder:** "What should we build?" with quick actions. From its agent button you install
  Antigravity, Claude Code or Codex and sign in with your own account, without leaving the editor.
- **Not yet:** app integrations (Slack, Gmail, Google Sheets, …); Loop over items, HTML extract, Markdown, and a Code
  tool for the AI Agent. Until then, HTTP request and webhooks reach any app with an API.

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
