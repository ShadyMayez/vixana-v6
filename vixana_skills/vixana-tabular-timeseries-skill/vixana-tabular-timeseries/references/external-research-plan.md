# Local-Safe External Research Plan

## Privacy Rules

Never search with raw rows, target values, IDs, names, emails, exact file contents, private text, or customer-specific values.

Use only:

- abstract task type;
- data modality;
- frequency and horizon;
- public domain terms;
- general pathologies such as intermittent demand, high cardinality, sparse events, irregular sampling, severe imbalance, long horizon, multiple seasonality.

## Search Triggers

Search when:

- validation score plateaus;
- the task is unfamiliar or unusual;
- time-series structure is complex;
- multiple seasonality or hierarchy exists;
- intermittent demand exists;
- dataset is too small for normal training;
- pretrained/foundation models may help;
- leakage-safe validation collapses previous score;
- domain-specific algorithms may exist.

## Search Sources

- Library docs: sktime, statsmodels, pandas, Darts, Nixtla, tsfresh, scikit-learn.
- Research: arXiv, Papers With Code, official papers.
- Implementations: GitHub only when repo is maintained and reproducible.
- Models: Hugging Face for local-compatible pretrained models.
- Kaggle: notebooks/datasets for feature engineering inspiration, not blind copying.

## Query Templates

- `tabular time series forecasting [domain] lag rolling features lightgbm`
- `intermittent demand forecasting croston lightgbm features`
- `time aware classification leakage validation delayed labels`
- `panel forecasting global model [domain] mlforecast lightgbm`
- `irregular time series feature extraction classification tsfresh`
- `multiple seasonality forecasting tbats mstl prophet`
- `purged cross validation financial machine learning time series labels`
- `pretrained time series forecasting model local huggingface [frequency]`

## Result Ranking

Score by:

- task match;
- data shape match;
- frequency/horizon match;
- reproducibility;
- local feasibility;
- code/model availability;
- source quality;
- license;
- recency;
- expected lift versus current Vixana registry.

## Output

Return actionable hypotheses, not just links. Each recommendation must specify:

- method;
- why it fits;
- implementation route;
- dependency risk;
- validation requirement;
- local feasibility.
