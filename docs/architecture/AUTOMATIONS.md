# Automations: decision record and plan (Vixana 6.3, desktop app)

> **Superseded on 2026-11-30.** Automations now run on real n8n: see [AUTOMATIONS_N8N.md](AUTOMATIONS_N8N.md). This
> engine's API and scheduler are off in the app (`VIXANA_LEGACY_AUTOMATIONS=1` turns them on for tests).

Status: built, 2026-11-28 (approved by the owner the same day). Scope: the desktop app. Engines stay frozen (CPU V5.7.1, GPU G-final).

## What it is

A workflow builder inside the Studio, the way n8n does it: nodes on a canvas, connections, triggers, run history.
Trained Vixana models are nodes. A workflow can read a CSV or take a webhook call, run one or several models
(chained or side by side), transform and branch between them, and write a file or answer the call, on a
schedule or on demand. Everything runs on this computer, in the app's own backend.

## Decision: build our own engine and editor; do not embed n8n

**n8n's licence.** n8n is fair-code, not open source. Its main repository is under the *Sustainable Use
License 1.0*. Files with `.ee.` in the name are under the separate *n8n Enterprise License*. The Sustainable Use
License allows use only "for your own internal business purposes or for non-commercial or personal use", and
distribution only "free of charge for non-commercial purposes". Copies must keep n8n's notices and terms.
n8n's npm packages (`n8n-workflow` 2.49.6, `n8n-core` 2.49.8) say "SEE LICENSE IN LICENSE.md", so they are
under the same terms. They are not separate permissive packages. (Read 2026-11-28 from the n8n repository's
`LICENSE.md` and the npm registry.)

**The options.**

| Option | Licence | Fit |
|---|---|---|
| Embed n8n (bundled server, its editor in a webview) | Sustainable Use: Vixana could ship it only free and non-commercially, under n8n's terms. It would also block the commercial plans in `vixana_commercial/` | Its editor is n8n's Vue app, so it would look like n8n. It needs a Node runtime of a few hundred MB next to Python, and it would be a second app inside the app, which the owner rejected for notebooks (JupyterLab iframe) |
| Use n8n packages (`n8n-workflow`, `n8n-core`) | The same Sustainable Use terms | They are TypeScript and need Node. Our models and data are in Python, so every model call would cross a process boundary |
| **Our own engine (Python) and editor (React)** | All Vixana code, under PolyForm Noncommercial 1.0.0 like the rest. No new third-party licence | Native look, models called in-process through the same loader the Studio and the CLI use, one runtime |

**Chosen: our own engine and editor.** We copy no n8n code, no n8n node definitions, no n8n assets and no n8n
look. The ideas we share with n8n (nodes, edges, triggers, a run log) are general workflow ideas, not
n8n's expression of them. The canvas is our own SVG and HTML code, not a graph library, so it needs no new
dependency. It draws with the Studio's tokens: black canvas, white type, emphasis by inversion, Outfit,
Instrument Sans and Geist Mono.

## Why desktop only

The Docker server serves the same Studio to several signed-in users. There, workflows would read and write
server files, make outgoing HTTP calls from the server (SSRF), and run schedules on shared CPU. So the
automation API is switched on only when `VIXANA_AUTOMATIONS=1`. The desktop app sets this when it starts the
backend (`desktop/src-tauri/src/backend.rs`). A checkout can set it by hand. When it is off, every
`/api/studio/automations/*` route answers 404 and the Studio hides the page.

## Design

### Engine (`backend/automations/`)

- **Workflow file**: JSON, one per workflow, in `<VIXANA_HOME>/studio/automations/<user>/<id>.json`. It holds
  `{id, name, active, nodes: [{id, type, name, x, y, params}], edges: [{source, port, target}], secret}`.
- **Data between nodes**: a table (pandas DataFrame). One row is one item. A node gets the tables of its
  incoming edges and returns one table per output port (`main`, or `true`/`false` for a condition).
- **Run**: check the graph (known types, no cycles, one trigger), then run each node once all its inputs are
  ready. Independent branches run at the same time (a thread pool of at most 4). Each node's status, time, row
  count, first 20 rows and error go into a run record:
  `<…>/automations/<user>/runs/<workflow>/<run>.json`. The newest 200 runs are kept per workflow. A failing node
  stops the nodes that depend on it. Its other branches still finish.
- **Scheduler**: one backend thread. Every 15 s it checks active workflows with a schedule trigger (every
  N minutes, or daily at a set time) or a folder trigger (a new or changed CSV in a folder). A workflow never
  runs twice at once.
- **Webhook**: `POST /api/studio/automations/hooks/<id>/<secret>` with JSON rows (`{"rows": [...]}`, a list,
  or one object). The guard lets only this path through without a session, and the 32-byte secret is checked in
  constant time. The answer is the table that reaches a *Respond* node, or the last node's table. The backend
  listens only on 127.0.0.1, so only programs on this computer can call it.

### Nodes

| Group | Node | What it does |
|---|---|---|
| Triggers | Manual | Run button (and API) |
| | Schedule | Every N minutes, or daily at HH:MM |
| | Webhook | A local POST with JSON rows |
| | Folder | A new or changed CSV in a folder (the file's rows) |
| Data | Read file | CSV, TSV, Parquet, JSON or Excel from a path (the CLI's reader) |
| | HTTP request | GET or POST a URL; a JSON response becomes rows |
| | Rows | Rows typed into the node (JSON) |
| Transform | Columns | Keep, drop or rename columns |
| | Filter | Keep rows where `column op value` holds |
| | Formula | A new column from an expression on columns (pandas `eval`, no function calls) |
| | Sort and limit | Sort by a column, keep the first N |
| | Merge | Stack two inputs, put their columns side by side (same rows), or join them on a key |
| Logic | Condition | Split rows into *true* and *false* outputs |
| Models | **Vixana model** | Predict with a trained model, see below |
| Output | Write file | CSV, Parquet, JSON or Excel: overwrite or append; `{date}`, `{time}`, `{run}`, `{source}` in the name |
| | HTTP send | POST the rows as JSON to a URL |
| | Respond | The table a webhook call gets back |

### The model node

- **Which model**: an experiment from the Experiments page. Its saved model is
  `outputs/<run>/model/vixana_core_v5_7_model.pkl` (V5.7.1 or G-final). Or a `.vixana` file saved by the CLI.
  The picker lists finished experiments with their dataset, target, metric and score. The default is the best
  experiment, by its own metric, for the chosen target.
- **"Best model of an experiment"**: an experiment keeps one fitted model, the ensemble its engine selected
  from the candidates on the leaderboard. That is the experiment's best model, and the node uses it. The other
  candidates' fold models are not saved, so the node cannot pick a single leaderboard row.
- **Predicting**: `backend.automl.vixana_engines.load_model`, then `model.predict` / `predict_proba`. These are the
  calls the Studio's Predictions page and `vixana predict` make. They replay the fitted state on the new rows and
  never refit. Loaded models stay in a small cache keyed by path and file time. For a G-final model, the GPU
  environment is checked first (`require_predict`), and the GPU worker is released after the run.
- **Output**: the input rows plus `<prefix>prediction` and, for classifiers, `<prefix>p_<class>`. The prefix
  defaults to the node's name, so two model nodes never overwrite each other's columns. Columns the model
  needs but the rows lack are treated as empty, as `vixana predict` does, and are listed in the run record.
- **Chaining**: a later model can use an earlier model's prediction column as a feature only if it was trained
  with that column. Otherwise models in a chain read the same features and add their own columns, and
  Merge and Condition nodes combine them.

### API (`/api/studio/automations`)

`GET /status` · `GET /catalog` (node types and their parameters, which the editor turns into forms) ·
`GET /models` · `GET|POST /` · `GET|PUT|DELETE /{id}` · `POST /{id}/run` · `GET /{id}/runs` ·
`GET /{id}/runs/{run}` · `POST /hooks/{id}/{secret}`.

### Editor (Studio: `/automations`, `/automations/:id`)

- **List**: name, trigger, on or off, last run, runs. *New automation* opens a blank canvas or one of three
  starters: *score a CSV with a model*, *webhook → model → respond*, *two models side by side*.
- **Canvas** (full-bleed, like the notebook editor):
  - Dot grid on the black canvas. Pan by dragging the background, zoom with the wheel.
  - Drag nodes from the node list on the left. Connect by dragging from an output dot to an input.
  - Delete with Backspace or Delete.
  - A node is a rounded card with an icon and its name. When selected it inverts (white on black becomes
    black on white). Model nodes carry the Vixana mark.
  - After a run, each node shows its row count or its error.
- **Inspector** (right): the selected node's parameters. The model picker shows each experiment's target, metric
  and score.
- **Run panel** (bottom): run history, and the selected node's rows from the chosen run.

## Tests

- `tests/backend/test_automations.py`:
  - graph checks;
  - order and parallel branches;
  - every transform;
  - the condition's two outputs;
  - merge;
  - file in and out;
  - when a schedule is due;
  - the webhook secret and the guard bypass, which covers only that path;
  - the API returns 404 when switched off.
- Model node with a real fitted Core V5.7.1 model (small table, short budget). It must give the same
  predictions as calling the model directly, and it must not call `fit`. Two model nodes in one workflow, one
  chained and one in parallel.
- `vixana/src/automations.test.tsx`: the list page, the editor's graph helpers (connect, cycle refusal, delete),
  the inspector form.
- In the running app: the editor in the backend's served Studio, then a real workflow
  (Read file → Vixana model → Write file) on an experiment's model, with the output checked against
  `vixana predict`.

## Release

6.2.0 was prepared but never tagged. The release with automations becomes **6.3.0**: version bump, changelog in
`docs/release/README.md`, and Linux bundles built locally in the `vixana-desktop-build` container. The Windows
installers come only from the `desktop` workflow on GitHub, which needs a push or a tag. Nothing is tagged,
pushed or uploaded without the owner's go.

## 6.5 plan: an n8n-like editor and n8n's core nodes (owner request, 2026-11-28)

Status: built in 6.5.0 (2026-11-28), except Loop over items, HTML extract, Markdown and the Code tool, which are
still to do.

The owner asked for the editor to work like n8n's, and for n8n's nodes, so that users need no other tool. We still
use **no n8n code, node definitions or assets** (licence, above): everything below is Vixana's own implementation of
the same ideas.

**Editor**
- Small square nodes with the name under them. Triggers have a rounded left side. AI Agent nodes are wide, with sub-node
  ports underneath (Chat Model, Memory, Tool); sub-nodes are round.
- A **+** at the end of every free output, and on a connection to insert a step. *Add first step* on an empty canvas.
- Bottom left: fit, zoom in, zoom out, tidy up. Bottom centre: **Execute workflow**. Top: **Editor | Executions**.
- The node list moves to the **right** as a panel opened with **+** or Tab. It has search and categories:
  - AI
  - Action in an app
  - Data transformation
  - Flow
  - Files
  - Core
  - Vixana
  - Triggers
- Double-clicking a node opens its **details**: Input | Parameters + Settings | Output, each with Schema / Table / JSON
  views, and **Execute step** (runs the node and the nodes before it).
- The assistant panel becomes a builder ("What should we build?"), with quick actions. When no agent is ready it
  offers to install and sign in to Antigravity, Claude Code or Codex in place.

**Engine: items and expressions**
- Items stay rows of a table, and a cell may hold a list or an object.
- Any text parameter may contain `{{ … }}` expressions, evaluated per item:
  - `$json.field`, `$json["a b"]` and nested fields;
  - `$now`, `$today`, `$workflow`, `$execution`, `$itemIndex`, and `$('Node').item.json`;
  - safe functions only.
- Node settings: Always output data, Execute once, Retry on fail, On error (stop / continue / error output), Notes.

**Core nodes (Vixana's own)**
- **Triggers:** Manual, Schedule, Webhook, Form, Chat, Folder, Error, Called by another workflow.
- **Flow:** If (conditions with AND/OR), Switch, Filter, Merge, Loop over items, Wait, No operation, Stop and error,
  Execute workflow.
- **Data transformation:**
  - fields and structure: Edit fields (set), Rename keys, Split out, Aggregate, Remove duplicates, Compare datasets;
  - order and size: Sort, Limit, Summarize;
  - values: Date & time, Crypto, XML, HTML extract, Markdown;
  - code: Code (Python).
- **Files:** Read/write files, Convert to file, Extract from file.
- **Core:** HTTP request, Respond to webhook, Send email (SMTP), Execute command, RSS read.
- **AI:** AI Agent and Basic LLM chain, with:
  - Chat model sub-nodes: the assistant's providers.
  - Memory: simple per-session window.
  - Tools: Calculator, HTTP request, Code, **Vixana model**, Wikipedia.
- **Vixana:** Vixana model.

**Not in this round:** app integrations (Slack, Gmail, Google Sheets, Telegram, Notion, …). Each needs its own
account connection (OAuth) and is its own piece of work. They come next, in the order the owner picks. Until then,
HTTP request and webhooks reach any app with an API.
