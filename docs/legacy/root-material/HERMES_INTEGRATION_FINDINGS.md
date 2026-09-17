# Hermes Integration Findings

## Inspection Summary

- Cloned repo: `/home/shady/agents/hermes-agent`
- Commit inspected: `a5d05cf30e8f5d79689ff8cee3ed806a6ca1c00e`
- Package file: `/home/shady/agents/hermes-agent/pyproject.toml`
- CLI entry point: `[project.scripts] hermes = "hermes_cli.main:main"` in `pyproject.toml`
- Gateway command docs/code: `/home/shady/agents/hermes-agent/hermes_cli/main.py`, `/home/shady/agents/hermes-agent/hermes_cli/gateway.py`
- API server adapter: `/home/shady/agents/hermes-agent/gateway/platforms/api_server.py`
- Env/config loader paths: `/home/shady/agents/hermes-agent/hermes_constants.py`, `/home/shady/agents/hermes-agent/hermes_cli/config.py`, `/home/shady/agents/hermes-agent/hermes_cli/env_loader.py`
- Skill format examples: `/home/shady/agents/hermes-agent/skills/*/*/SKILL.md`

## Install And Run Method

- Official install path is `curl -fsSL https://hermes-agent.nousresearch.com/install.sh | bash`, then `hermes setup`.
- Source repo is a Python package requiring Python `>=3.11,<3.14`.
- CLI command is `hermes`.
- Gateway command is `hermes gateway`.
- Config and data live under `HERMES_HOME`, defaulting to `~/.hermes`.

## API Method

- Hermes has an OpenAI-compatible API server in `gateway/platforms/api_server.py`.
- Useful endpoints include `/health`, `/v1/models`, `/v1/chat/completions`, `/v1/skills`, and `/v1/toolsets`.
- Default API host/port are `127.0.0.1:8642`.
- Required auth is `Authorization: Bearer <API_SERVER_KEY>`.
- Enable with:

```bash
API_SERVER_ENABLED=true
API_SERVER_KEY=change-me-local-dev
hermes gateway
```

## Env Vars Needed

- Hermes side: `API_SERVER_ENABLED=true`, `API_SERVER_KEY=<secret>`, optional `API_SERVER_HOST`, optional `API_SERVER_PORT`.
- Vixana side: `HERMES_ENABLED`, `HERMES_MODE`, `HERMES_API_BASE_URL`, `HERMES_API_KEY`, `HERMES_TIMEOUT_SECONDS`, `HERMES_ALLOW_WRITE`, `HERMES_AGENT_SCOPE`.

## Skill And Memory Notes

- Skills are `SKILL.md` files with YAML front matter and markdown instructions.
- Bundled skills live in the repo `skills/` directory; user skills live under `HERMES_HOME/skills`.
- Hermes config supports external skill directories.
- Memory support is broader than Vixana needs for Phase 1; Vixana should use Hermes through the API only and store Vixana-side proof in `trace.jsonl` and `hermes_reviews.json`.

## Risks

- The Hermes API server can run the agent with terminal and file tools on the Hermes host.
- Hermes suggestions may be useful but are not deterministic validation evidence.
- Hermes outage, timeout, invalid JSON, or auth failure must not fail Vixana runs.
- Hermes must not directly mutate hypotheses, model scores, model objects, exports, registry records, or `BestModelKeeper`.

## Recommended Integration Path

- Use Hermes only as a review-only sidecar in Phase 1.
- Call `/v1/chat/completions` with compact JSON summaries, never raw dataframes.
- Store every Hermes review in `outputs/<run_id>/hermes_reviews.json`.
- Append JSON-safe trace events for availability and each review stage.
- Keep `backend/main.py`, `BestModelKeeper`, `promote_best_result()`, final export, and model registry as the only authority.
