# Data preparation, VS Code and one-click deploy (plan, 2026-12-11)

Status: plan, waiting for the owner's approval. Nothing here is built.

Build order: 1 Data preparation, 2 Deploy, 3 VS Code. Each ends with tests and a rebuilt app, so it can be used
before the next one starts.

## 1. Data preparation

**Data editor** (Data › Datasets › Edit): a spreadsheet view of any dataset.
- Edit cells; delete or filter rows; add, rename, remove or change the type of columns; fill missing values; remove
  duplicates; sort; computed columns; undo and redo.
- Every change is recorded as a **step** in a "recipe". The original file is never overwritten: **Save** makes a new
  version of the dataset.
- Large files are paged, so the window stays light.

**Vixana Data Preparation node** in Automations:
- Applies a saved recipe, or steps set on the node itself (filter rows, keep or drop columns, fill, dedupe, sort).
- Works on items from any node, so new data is cleaned the same way every run.
- The node's panel links to the Data editor. n8n's own panel is not changed.

Editing training data changes nothing in a model already trained: train again on the new version. The engines stay as
they are.

## 2. Deploy with Coolify

**Once:** Settings › Deploy: the Coolify address and an API token (typed by the user, kept on this computer).

**Then:** a **Deploy** button on a project: pick the GitHub repository and branch, pick the server, press Deploy.
- No Dockerfile or Docker Compose needed: Coolify's Nixpacks build pack detects the project. One that has a
  Dockerfile or Compose file uses it.
- No GitHub App to install: a public repository is used directly; a private one gets a read-only deploy key, added
  with the user's own `gh` sign-in. A GitHub App already set up in Coolify can be picked instead.
- Vixana shows the build log, the status and the address, and offers Redeploy.
- A **Vixana Deploy** node does the same inside automations.

Coolify must already be installed on the VPS. Installing it needs root on the server, which stays with the user.

## 3. VS Code ("Code" section)

- VS Code in the Vixana window (code-server, downloaded on first use, running only while it is used). Extensions come
  from Open VSX, where **Claude Code** (`Anthropic.claude-code`) and **Codex** (`openai.chatgpt`) are published; the
  user signs in with their own accounts. code-server is not Microsoft's VS Code, so extensions only on Microsoft's
  marketplace (Copilot, Pylance) are not available.
- **Plugged in:**
  - Vixana's tools reach the coding agents (MCP): models, datasets, workflows (read, create, change, run, see errors).
  - Each workflow can be kept as a file in the project (`automations/*.json`), so it is versioned in GitHub.
  - **Connect GitHub** on a workflow adds the repository webhook with the user's `gh` sign-in.
- **A limit:** GitHub cannot reach a laptop. A GitHub webhook needs the automation on a server (part 2 can put n8n
  there) or a tunnel.

Alternative to code-server: use the VS Code already installed, with a small Vixana extension. Much lighter, keeps
existing extensions and sign-ins, but it opens in its own window.

## Facts checked (2026-12-11)

- Coolify's API (`openapi.json`, v4.x branch): create applications from a public repository, a GitHub App or a deploy
  key (with `instant_deploy`), `POST /deploy`, deployment status, servers and projects.
- Open VSX lists both extensions, from verified publishers.
- code-server's latest release: v4.150.0, about 220 MB to download on Linux.
