# Antigravity Prompts

## Main build prompt

```text
Implement the Vixana Sherlock Holmes intelligence layer.

Create backend agents:
- backend/agents/sherlock_agent.py
- backend/agents/search_engine.py
- backend/agents/plateau_awareness.py
- backend/agents/timeseries_engine.py
- backend/agents/knowledge_registry.py

Create prompts:
- backend/prompts/sherlock_system_prompt.md
- backend/prompts/search_query_prompt.md
- backend/prompts/search_synthesis_prompt.md
- backend/prompts/plateau_escape_prompt.md
- backend/prompts/timeseries_reasoning_prompt.md

Create registries:
- backend/registries/processing_registry.yaml
- backend/registries/model_registry.yaml
- backend/registries/timeseries_registry.yaml
- backend/registries/search_sources.yaml
- backend/registries/plateau_strategies.yaml

Sherlock must run before DataProfiler, FeatureEngineer, HypothesisOrchestrator, HPO, and TrainingEngine. All outputs must be JSON-compatible. Use Ollama/Qwen3 when available, but provide rule-based fallback. Never send raw data to external search. Use chronological validation for time-series data. Trigger plateau escape if score improvement is less than 0.005 for three rounds or if twenty hypotheses fail.
```

## Hardening prompt

```text
Harden the Sherlock layer.

1. Replace free-form LLM output with strict Pydantic models.
2. Add fallback rule-based reasoning if Ollama is offline.
3. Add privacy guardrails so SearchEngine never receives raw rows, labels, IDs, emails, names, or sensitive text.
4. Add a SearchResultRanker with relevance, source quality, reproducibility, local feasibility, recency, and code/model availability scoring.
5. Cache search results in SQLite.
6. Add memory tables: sherlock_deductions, external_research_results, plateau_events.
7. Make HypothesisOrchestrator consume Sherlock output before generic hypotheses.
8. Make TimeSeriesEngine force chronological or rolling validation.
9. Add tests proving random split is never used for detected time series.
10. Add tests proving external search does not receive private raw data.
11. Add report sections: Sherlock Understanding, Search Findings, Plateau Escapes, Time-Series Reasoning.
12. Add UI messages for SherlockAgent, SearchEngine, TimeSeriesEngine, and PlateauAwareness.
```
