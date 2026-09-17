# Search and Privacy

## Search purpose

The search layer helps Vixana find standard solutions, pretrained models, papers, notebooks, repos, and similar public tasks before wasting local compute.

## Two-phase search

### Phase 1: general feasibility

Ask whether the problem is already well-known.

Examples:

- tabular fraud detection severe class imbalance best models
- high cardinality categorical classification CatBoost target encoding
- time series demand forecasting intermittent demand LightGBM lag features
- small dataset medical classification class imbalance methods

### Phase 2: specialized search

Run when the task is novel, accuracy is low, or plateau escape requests external knowledge.

Search for:

- Hugging Face pretrained models
- Kaggle notebooks and competitions
- GitHub implementations
- arXiv papers
- Papers With Code tasks and benchmarks

## Privacy guardrail

Do not send raw data externally. SearchEngine should accept only a sanitized task summary.

Sanitization checklist:

- Remove exact IDs.
- Remove names, emails, addresses, phone numbers.
- Remove raw feature values.
- Remove raw labels and target values.
- Generalize sensitive feature names if needed.
- Preserve only abstract ML information.

## Ranking criteria

Score each search result using:

- relevance to task
- source quality
- reproducibility
- local feasibility
- code availability
- pretrained model availability
- license clarity
- recency
- dependency complexity
- expected lift

## Source priorities

1. Papers With Code: benchmarked methods and code availability.
2. Hugging Face: pretrained models, especially text, image, audio, and time-series foundation models.
3. GitHub: implementation quality, stars, recent commits, license.
4. Kaggle: practical notebooks and similar datasets.
5. arXiv: novel research methods.
6. General web: only when primary sources are insufficient.
