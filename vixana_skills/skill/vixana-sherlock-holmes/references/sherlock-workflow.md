# Sherlock Workflow

## Mission

Sherlock is Vixana's first reasoning layer. It should decide what the data means before any processing is applied.

Normal AutoML asks: which model should I try next?

Vixana with Sherlock asks: what is this data trying to tell me, and am I solving the right problem?

## Pipeline order

1. `SherlockAgent.observe(df, target_col)`
2. `SherlockAgent.reason(clues)`
3. `SearchEngine.search()` only if needed and privacy-safe
4. `TimeSeriesEngine.plan()` if time dependence exists
5. `SkillInjector.match()` using Sherlock deductions
6. `HypothesisOrchestrator.generate()` with Sherlock hypotheses first
7. `FeatureEngineer.transform()` using chosen hypothesis
8. `HPOSearcher.optimize()`
9. `TrainingEngine.train()`
10. `PlateauAwareness.evaluate()` after every attempt
11. `QualityEvaluator.evaluate()`
12. `ReportWriter.write()` with Sherlock summary
13. `MemoryRecorder.record()` deductions, results, and escapes

## SherlockAgent responsibilities

Collect clues without an LLM first:

- rows, columns, memory size
- target dtype, cardinality, distribution, skew, imbalance
- numeric/categorical/datetime/text-like columns
- high-cardinality columns
- missingness rates and correlated missingness
- outliers, skewness, kurtosis
- target correlations
- multicollinearity
- duplicate rows and near-duplicate columns
- leakage suspects
- time-series signals
- nonlinear and interaction clues
- possible clusters

Then reason over these clues and return structured JSON.

## Search rules

Search is not for raw data. Search is for abstract problem knowledge.

Allowed search inputs:

- abstract task description
- data modality, such as tabular, text, image, time series, mixed
- target type and metric
- challenge, such as imbalance, high cardinality, sparse text, intermittent demand
- rough dataset scale, such as small, medium, large

Forbidden search inputs:

- raw rows
- raw target values
- private identifiers
- names, emails, phone numbers, addresses
- full file contents
- sensitive text fragments

## Plateau awareness

A plateau means the current hypothesis family is not producing useful learning.

Trigger plateau escape when:

- three rounds improve less than 0.005 absolute score
- ten attempts remain below 0.65
- twenty hypotheses are tried without reaching the target
- training loss improves but validation score does not
- multiple similar model families give nearly identical poor scores

Escapes include:

- rethink feature representation
- switch model family
- reframe as anomaly detection
- check target definition
- check leakage
- use unsupervised structure discovery
- trigger external search
- switch to time-aware framing if time exists
- use text embeddings if text-like columns exist

## Report sections

Every Vixana report should include:

1. Sherlock Understanding
2. Data Pathologies
3. Hidden Signals
4. Risk and Leakage Notes
5. Search Findings, if any
6. Time-Series Reasoning, if any
7. Plateau Escapes, if any
8. Final Chosen Pipeline
