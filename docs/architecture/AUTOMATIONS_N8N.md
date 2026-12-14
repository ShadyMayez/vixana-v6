# Automations on real n8n (plan, 2026-11-30)

Status: approved by the owner on 2026-11-30, built in 6.5.0 (2026-12-01). It replaces the decision in
[AUTOMATIONS.md](AUTOMATIONS.md) to build our own engine.

## Why

The owner tested the 6.5 editor (our own engine and editor, about 50 nodes) and asked for n8n as it is:

- all of n8n's nodes;
- n8n's own node settings;
- Vixana's style;
- Vixana's trained models as nodes.

n8n 2.49.9 has **445 built-in nodes** (`n8n-nodes-base`) and **127 AI nodes** (`@n8n/n8n-nodes-langchain`). The AI nodes
include chat models for OpenAI, Anthropic, DeepSeek, Gemini, Groq, xAI Grok, OpenRouter, Mistral, Ollama, Bedrock,
Azure and others, plus memories, vector stores and tools. Rebuilding that by hand is not realistic and would always
differ. So we run n8n itself and add to it, without changing it.

## Licence (the trade-off)

- n8n is under the **Sustainable Use License 1.0** (npm: "SEE LICENSE IN LICENSE.md"). Use is allowed for your own
  internal business purposes, or for non-commercial or personal use. Distribution is allowed only free of charge for
  non-commercial purposes. n8n's notices must stay. Files with `.ee.` in the name (enterprise features) are under a
  separate licence, and we do not use them.
- **How we keep Vixana clean:**
  - Vixana's installers do **not** include n8n.
  - In the app, the user presses **Install n8n**. The app then installs the official `n8n` package from npm into the
    user's own Vixana folder, the same way the app installs Claude Code or Codex today.
  - Vixana only adds its own nodes and a stylesheet. All Vixana code stays under Vixana's licence.
- **What it costs:**
  - Automations then depend on n8n's terms. Fine for people who use it for themselves or inside their own company.
  - If Vixana is later **sold**, or offered as a hosted service whose automations are n8n, n8n's terms may forbid it
    without a deal with n8n. That touches the commercial plans in `vixana_commercial/`.
  - Get legal advice before any commercial launch. (This is not legal advice.)
- Vixana never uses the n8n name or logo as its own. The About box says "Automations powered by n8n (Sustainable Use
  License)".

## How it works

1. **Install** (*Settings › Automations*, or the first visit to Automations): one button, **Install n8n**.
   - The app gets Node 24 if this computer has none: the official Node build, into Vixana's folder.
   - Then `npm install n8n@2.49.9` into `<VIXANA_HOME>/studio/n8n/`, a pinned version that the app updates deliberately.
   - Measured: about 2.7 GB of disk (2,248 npm packages) and about 7 minutes, once.
2. **Run:** the desktop backend starts n8n as a child process when you open Automations, and stops it when the app
   closes.
   - It listens only on 127.0.0.1, and its data stays in `<VIXANA_HOME>/n8n/`.
   - Telemetry and personalisation prompts are off.
   - Active workflows keep running while Vixana is open, as now.
3. **Sign-in:** n8n needs an owner account. Vixana creates it on first start, with a random local password kept in
   Vixana's folder (readable only by you), and signs you in. You never see an n8n login page.
4. **Inside Vixana's window:** the Automations page shows n8n's editor in the app frame, with the Vixana rail on the
   left.
   - Vixana serves n8n through its own address and adds **one stylesheet**, built on n8n's CSS colour variables, plus
     Vixana's fonts. That covers the soft-black frame, the light panel, Vixana's type and our accents.
   - n8n's canvas, node list, node details (Input | Parameters + Settings | Output), executions and credentials are
     n8n's own, unchanged.
5. **Vixana nodes** (our own package, `n8n-nodes-vixana`, loaded from `N8N_CUSTOM_EXTENSIONS`):
   - **Vixana Model:** predicts with a model from the Data hub, per item or for all items. It never refits. Sources:
     - your trained Vixana models;
     - uploaded `.vixana` files;
     - uploaded **ONNX**, **scikit-learn** (joblib) and **Hugging Face** models (a downloaded folder or a model id;
       transformers is installed on first use).
   - **Vixana Model Tool:** the same, as a tool for n8n's AI Agent.
   - **Vixana Dataset:** reads a dataset from the Data hub (CSV, Excel, Parquet, JSON), or saves items as one.
   - The nodes call Vixana's local backend with a per-session token. The models run in Vixana's Python, through the
     same loader the Studio and the command line use.
6. **The assistant** stays in the Automations page. It builds and tests n8n workflows through n8n's own public API,
   with a local API key Vixana creates.
7. **Our 6.5 engine and editor** come out of the app once this works. 6.5.0 was never released, so no user has
   workflows in it. The code stays in git history.

## Data hub additions (with [DATA_HUB.md](DATA_HUB.md))

- **Upload any model:**
  - Hugging Face, as a downloaded folder (`config.json` + weights) or a model id that Vixana downloads for you;
  - ONNX;
  - scikit-learn (joblib or pickle);
  - `.vixana`.

  Each one gets a card with its task, inputs and size, and can be used in automations (Vixana Model node) and in
  notebooks (`vixana.model("name")`).

  Pickle files can run code when they are opened, so the app asks before it opens one, and only for files you added
  yourself.
- **Upload notebooks:** an `.ipynb` from Kaggle, Colab or GitHub goes into Notebooks and opens there. The notebook's
  own `pip install` lines run in the notebook's Python, after you agree.

## Order of work

1. Install and run: Node 24 and n8n on demand, the child process, the owner account, the proxy and the stylesheet.
2. `n8n-nodes-vixana`: Vixana Model, Vixana Model Tool and Vixana Dataset, with tests against a real n8n.
3. Data hub: the library, model uploads (Vixana, ONNX, scikit-learn, Hugging Face), notebook uploads, the tabs.
4. The assistant on n8n's API. Remove our editor from the app.
5. Tests and a browser check. Rebuild and reinstall the local app.

## As built (2026-12-01)

- `backend/n8n/runtime.py`: install (Node check, npm), start/stop, the owner account, sign-in.
  - n8n serves at its own root; `N8N_PATH=/n8n/` only tells its pages where they are seen.
  - Ready means `/healthz/readiness`, after its database migrations.
  - Its task-runner port is a free one, not the fixed 5679.
  - On Linux, n8n gets SIGTERM when the backend goes away (`PR_SET_PDEATHSIG`, from the thread that waits on it).
- `backend/n8n/proxy.py`: `/n8n/*` to n8n, with the `/n8n` prefix stripped, streamed. It adds the stylesheet
  `vixana/public/n8n-theme.css` (versioned by file time) and a light-theme default. Webhooks and forms are public.
  Other paths need a Vixana session, or the `vixana_n8n` cookie the app's window gets.
- `n8n-nodes-vixana/`: Vixana Model and Vixana Data, plain JavaScript loaded with `N8N_CUSTOM_EXTENSIONS`. They call
  `/api/studio/library/node/*` with a per-start token.
- `backend/library/`: the Data library (datasets, models, predict) and its API.
- `backend/n8n/client.py`: the assistant's way into n8n.
  - It uses the public API with a local API key for workflows and executions.
  - It uses the owner session for the node catalogue.
- The old engine (`backend/automations/`): its API and scheduler are off unless `VIXANA_LEGACY_AUTOMATIONS=1`. Its
  model loading (`ModelBox`) is what the library uses.

## One app (2026-12-01, owner: "no install, no second app, one assistant")

- **No Install button:** at backend start (desktop), `N8n.auto()` installs n8n when missing, then starts it.
  `VIXANA_N8N_AUTOSTART=0` turns this off (tests).
- **One app:**
  - `n8n-theme.css` hides n8n's `#sidebar`, which holds its main menu, its account menu and its settings menu.
  - Vixana's Automations tabs (Overview, Assistant, Templates) and `Settings › Automations` open n8n's pages instead.
  - n8n's single owner account takes the Vixana user's name (`N8n.set_user`).
- **One assistant, n8n's own** ("instance AI"), configured by environment when Vixana starts n8n:
  - The model: `N8N_INSTANCE_AI_MODEL=openai/vixana`, with `N8N_INSTANCE_AI_MODEL_URL` set to Vixana's bridge
    (`backend/assistant/bridge.py`, `/api/studio/n8n/bridge/v1`).
    - The bridge sends each request to the agent chosen in Settings › Automations (`automation_agent`), with Vixana's
      context first: the Vixana nodes and the user's models and datasets.
    - An API key is passed through, streamed. An agent program answers a JSON envelope: text plus tool calls.
    - `/responses` answers 404, so n8n uses Chat Completions.
  - Vixana's tools: `N8N_INSTANCE_AI_MCP_SERVERS=vixana=…/api/studio/n8n/mcp/<per-start key>`
    (`backend/n8n/vixana_mcp.py`).
  - The code sandbox n8n's workflow builder requires: `N8N_INSTANCE_AI_SANDBOX_PROVIDER=n8n-sandbox`, with
    `N8N_SANDBOX_SERVICE_URL` set to Vixana's own implementation of n8n's sandbox protocol (`backend/n8n/sandbox.py`).
    - A sandbox is a folder, mounted as `/home/user` by bubblewrap on Linux.
    - Only that folder is writable. `/usr` and Node are mounted read-only; the network is on.
    - Without bwrap, commands are not isolated, and the status says so.
  - n8n's assistant page waits for "setup complete", which in n8n also needs web search. The proxy reports it as done
    (`/rest/module-settings`), because the model and the sandbox are provided.
  - Settings set through the environment show as "Found in server configuration" in n8n's settings: they are
    Vixana's.
- **Verified (2026-12-01):** n8n's assistant, on Antigravity through the bridge, built and verified "Predict Customer
  Plan": Manual Trigger, then Vixana Data (customers.csv), then Vixana Model (uploaded scikit-learn model). It reported
  "Verification succeeded end-to-end with no mocks". It took several minutes on Antigravity.
- Vixana's own assistant panel stays for notebooks only.
