# Validation Checklist

## Unit tests

- Sherlock detects binary classification.
- Sherlock detects regression.
- Sherlock detects time-series structure.
- Sherlock marks leakage suspects.
- Sherlock returns valid JSON schema.
- SearchEngine receives sanitized task summaries only.
- SearchEngine creates phase 1 and phase 2 query sets.
- SearchResultRanker ranks reproducible/local results higher.
- TimeSeriesEngine uses chronological or rolling validation.
- PlateauAwareness triggers after three stagnant rounds.
- HypothesisOrchestrator puts Sherlock hypotheses above generic hypotheses.

## Integration tests

- `/run` starts with Sherlock stage.
- `/status` includes Sherlock messages.
- `/results` includes sherlock_summary, search_recommendations, plateau_escapes, and time_series_profile.
- Report contains Sherlock Understanding section.
- Ollama unavailable path still works.
- External search unavailable path still works.

## Privacy tests

- No raw rows sent to SearchEngine.
- No raw labels sent to SearchEngine.
- No names, emails, phones, addresses, IDs, or sensitive text sent to external search.
- Search query logs contain only abstract summaries.
