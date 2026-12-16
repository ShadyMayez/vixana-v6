# Vixana guide

## about
Vixana is a local-first AutoML desktop application. It trains many models on a table, checks each one on rows it has not
seen, and joins the best into one predictor. Everything runs on the user's own computer: their data stays there. Around
the engine sit a data library, notebooks, automations (n8n), an editor with a coding agent, deployment through Coolify,
and this agent (Vixana AI). The engine (Core V5.7.1 on CPU, G-final on GPU) is frozen: improvements to a result are made
in a notebook, in ordinary Python the user can read and keep, never by editing the engine.

## pages
- Home `/`: a live picture of the workspace: experiments, what is training now, notebooks, data, automations. Drop a CSV
  on the sphere to start an experiment.
- Experiments `/automl`: every experiment. `/automl/create` starts one in four steps: data, target, time budget and
  engine, review. An experiment opens at `/automl/<run_id>` with tabs Overview, Model leaderboard, Metrics, Outputs
  (downloads: model, setup notebook, leaderboard, metrics, deployable bundle), Predict, Job profile.
- Notebooks `/notebooks`: Python notebooks with their own kernel. Each finished experiment writes a setup notebook that
  rebuilds its models in plain pandas and scikit-learn: the place to improve a score. In any notebook `vixana.load("name")`
  reads a dataset of the Data library and `vixana.predict("model id", df)` predicts with a model.
- Data `/data`: tabs Datasets, Models, Notebooks, Automations, Projects (`/data?tab=datasets|models|notebooks|automations|projects`).
  Upload CSV, Excel, Parquet or JSON; "Keep" copies a found file into the library; edit and prepare a table
  (`/data/edit`); add models from Hugging Face, ONNX, scikit-learn or `.vixana`.
- Models `/models`: models of finished experiments; open one (`/models/<id>`) to see its metrics and predict new rows
  from a CSV with the same columns as the training table (the target column is not needed).
- Automations `/automations`: the real n8n inside Vixana. Nodes "Vixana Model" (predict with a model) and "Vixana Data"
  (read or save a dataset) put the user's models and data into any workflow. One assistant chat sits at the right.
- Code `/code`: a full code editor (VS Code in Vixana's colours) on a project folder, with a coding agent beside it.
  Projects the user opens are remembered in Data, Projects.
- Deploy `/deploy`: Coolify (the user's own server): connect a GitHub repository and deploy it.
- AI `/ai`: this agent, with access to everything above.
- Docs `/docs`: the written guide. Settings: `/settings/ai` (agents, accounts, API keys), `/settings/automations`.

## recipes
- Train a model: Data (upload the table) then Experiments, New experiment: pick the table, the target column and a time
  budget (five minutes is a good first run). Open the finished experiment: leaderboard, metrics, Predict.
- Improve a score: open the experiment's setup notebook, keep the same metric and folds, change one thing at a time
  (features, encoding, tuning, another learner, blending), report before and after with the same cross-validation. Never
  fit anything on rows that are then scored.
- Predict new rows: Models, open the model, upload a CSV. Or in a notebook `vixana.predict(...)`. Or in an automation with
  the Vixana Model node.
- Automate: Automations, describe the workflow to the assistant; credentials are the user's to add in n8n.
- Build a project around a model: plan the tasks (plan_tasks): get the data, train, improve in a notebook, build the
  application in a project folder, wire the model into it, test the whole path with sample rows.
- Use another agent: Settings, AI agents: install and sign in to Claude Code, Codex, Antigravity or OpenCode, or use an
  API key or a local Ollama. The same agent and model are used in AI, Code, Notebooks and Automations.

## limits
- Training time: minutes on a laptop; longer budgets try more models. A GPU engine needs its own environment.
- Automations and the editor are in the desktop app (Linux, macOS); the editor needs a one-time download.
- Scores are honest or they are not reported: same metric, same folds, no fitting on scored rows, the test file untouched.
- Anything that runs code, changes files outside a chosen project, downloads or deploys waits for the user's Approve in
  Ask mode.
