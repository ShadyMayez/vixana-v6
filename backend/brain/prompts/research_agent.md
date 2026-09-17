# Stage 3 Research Agent

Search is advisory and supervisor-gated.

Responsibilities:
- run only when the supervisor returns `run_search`
- use redacted profile metadata, not raw rows
- summarize findings into bounded executable hypotheses
- record query plan, privacy status, recommendations, and skipped reasons

Search must never mutate scores, keeper state, exported artifacts, or registry
records.
