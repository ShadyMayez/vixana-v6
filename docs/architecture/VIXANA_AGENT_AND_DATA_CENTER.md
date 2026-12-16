# Vixana Agent and Data Center (plan, 2026-12-16)

Status: phase 1 of the agent is built (this change); the rest is planned below. Requested by the owner on 2026-12-16.
Scope: the desktop app (Studio). The engine stays frozen.

## What the owner asked for

1. **Data Center** that is more accessible and more capable than "S3 on AWS": more than a file list.
2. **One agent, a harness.** Any open-source harness the user already has (Claude Code, Codex, Antigravity, OpenCode,
   Ollama) works inside Vixana with its own interface, like an extension in VS Code, plus Vixana's own abilities: data,
   automations, models, projects, notebooks. The same agent in the AI page, Code, Notebooks and Automations.
3. **Project building.** "Build a medical project": agents with tasks. One finds and downloads the data into the Data
   Center, one trains in the Vixana engine and improves the notebook, one builds the front end, back end and logic, and
   in the end the model is wired into the application.
4. **Skills** (agent search, Superpowers, ECC, Matt Pocock's, Karpathy's, Graphify, test and design skills, diagrams).
5. **Memory** (Claude Mem or an Obsidian vault) that belongs to Vixana, and **knowledge**: the agent knows what Vixana is,
   how to use every page, can send the user to a page, and can build things for them.

## What already exists (v6.5.0, checked 2026-12-16)

| Need | Already there |
|---|---|
| Harnesses | `backend/assistant/agents.py`, `providers.py`, `setup.py`: Claude Code, Codex, Antigravity and OpenCode run as the user's own programs (stream-json, `exec --json`, ACP), API providers and Ollama through Vixana's own loop. Install and sign-in rows in the UI (`AgentRow`). |
| Vixana's tools for harnesses | One tool set (`tools.py`, `workspace_ops.py`, `studio_ops.py`) reaches the built-in loop directly and CLI/ACP agents through Vixana's MCP server. Contexts: notebook, automation, code, studio. |
| Unified page | `vixana/src/pages/Ai.tsx` (the `studio` kind): experiments, data, models, notebooks, deploy, automations, code, attachments, skills and plugins discovered in the workspace. |

## What is missing

| Gap | Phase |
|---|---|
| The agent knows nothing about Vixana itself (no guide, cannot send the user to a page) | **1 (built)** |
| No memory that survives a chat | **1 (built)** |
| Skills are only listed in the UI; no agent can read one (API-provider agents never see them) | **1 (built)** |
| The notebook, automation and code panels do not share the page agent's abilities | **1 (built)**: the guide, memory, skills, page navigation and task board are in every context |
| No task board, no sub-agents | 1: task board (built). 2: delegation to role agents |
| No way for the agent to find and add data | 2 |
| Skill packs not installed | 2 |
| Data Center | 3 |
| Wiring a trained model into a generated application | 4 |

## Phase 1 (built): the Vixana Agent core

Tools in **every** context (`backend/assistant/agent_core.py`):

- `vixana_guide(topic)`: the bundled guide (`backend/assistant/knowledge/vixana_guide.md`), by topic: what Vixana is, each page,
  common recipes ("train a model", "predict", "automate", "build a project"), limits. The agent calls it before it answers
  a "how do I" question and never guesses a route.
- `navigate_to(route)`: sends the user's window to a page (checked against the list of real routes). The panel shows it and
  navigates.
- `memory_save`, `memory_search`, `memory_list`: notes in `<VIXANA_HOME>/agent-memory/*.md` (Markdown with a front matter,
  `[[wikilinks]]`, so the folder opens as an Obsidian vault). A different folder (an Obsidian vault) can be set in
  `assistant/settings.json` (`memory_dir`). Notes are the user's, not secrets: the agent is told never to store keys.
- `skills_list`, `skill_read`: skills found in `~/.claude/skills`, `~/.agents/skills`, `<VIXANA_HOME>/skills`, the open
  project and the app's own repo. Reading one returns its `SKILL.md`, so even an API-provider agent can follow it. CLI
  agents (Claude Code, Codex) also load their own skills as usual.
- `plan_tasks(tasks)`: the task board of a chat (title, role, status), kept with the thread; shown as a tool card.

A common preamble (the Vixana Agent's identity and these habits) is put in front of every context's prompt.

## Phase 2: project building with role agents

- `delegate(role, task)`: runs a sub-run in the same chat with a role prompt and the tools that role needs:
  **data scout** (search Hugging Face and OpenML, which need no key, preview, download into the Data Center; asks before any
  download), **trainer** (start an experiment, open the notebook, improve it honestly), **builder** (front end, back end, logic in a
  project folder), **wiring** (connect the trained model to the app through the Vixana Model node or `vixana.predict`),
  **reviewer** (tests, a final check against the user's request).
- A project recipe ("medical project") is a plan the agent writes with `plan_tasks`, then works through; the user sees the board
  and can stop any task. Every run tool stays behind Ask mode unless the user chose Auto.
- Skill packs: an install list (Superpowers, ECC, Matt Pocock's skills, Karpathy's, Graphify, impeccable, ...) that clones
  each pack into `<VIXANA_HOME>/skills` on the user's click, after the repository address is verified. No third-party code is
  bundled or fetched without that click.

## Phase 3: Data Center (own session)

Not a file list: buckets (collections), folders, objects with tags and notes, **versions** with a diff of columns and rows,
**search** across names, tags and column names, usage by type, quality profile on upload (types, missing, duplicates),
sharing a read-only link on this computer, lifecycle rules (clear experiment copies after N days), events (a new object
starts an automation or an experiment), access (which agents may read), bulk actions, drag and drop. Backend:
`backend/library`, front end: `vixana/src/pages/Data.tsx`.

## Phase 4: application wiring

The builder agent writes a small service around `vixana.predict` or the registered model's batch endpoint and tests the
end-to-end path with the user's sample rows.

## Decisions for the owner

- Memory default: Vixana's own folder (Obsidian-compatible). Switch to a real vault or Claude Mem by setting its folder.
- Skill packs install only on the user's click.
