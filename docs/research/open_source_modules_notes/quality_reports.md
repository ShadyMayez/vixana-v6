# Open-source modules for Vixana quality reports (model quality, data quality, drift), as of 2026-11-07

Method note: version, release date and licence data came from live queries on 2026-11-07. Sources were the PyPI JSON API (`https://pypi.org/pypi/<pkg>/json`) and the GitHub REST API (`repos/<owner>/<repo>`, LICENSE contents, commits, releases). Each row cites the PyPI or GitHub page. Feature claims marked **[unverified this session]** come from prior knowledge of the projects' docs and were not re-fetched. Check them before relying on them.

## Model quality report: which libraries, licences, and what beats SageMaker

### Takeaway
A fully permissive stack can match SageMaker's model report and go well beyond it. Use scikit-learn displays and metrics (BSD-3) as the computational core, with JSON emitted to the React UI. Add MAPIE (BSD-3) for conformal intervals and sets, sklearn calibration plus netcal (Apache-2.0) for calibration/ECE, fairlearn (MIT) for fairness slices, and sliceline (BSD-3) for automatic weak-slice detection. Evidently (Apache-2.0) is the best ready-made preset report but is pandas-only. Avoid deepchecks (AGPL-3.0). Avoid Giskard's tabular scan: v2-only, unmaintained, and v3 is LLM-agent-only. Avoid scikit-plot (dead since 2018) and yellowbrick (no release since 2022).

### Cited Findings
**Licences, releases, activity (live data, 2026-11-07)**
- **scikit-learn**: BSD-3-Clause, v1.9.1 released 2026-09-10, ~68k stars, pushed 2026-11-06. — [PyPI](https://pypi.org/project/scikit-learn/); [GitHub](https://github.com/scikit-learn/scikit-learn)
- **Evidently**: Apache-2.0, v0.7.23 released 2026-09-11 (v0.7.21 2026-03-10, v0.7.20 2026-01-09), ~8.0k stars, pushed 2026-09-29. — [PyPI](https://pypi.org/project/evidently/); [GitHub releases](https://github.com/evidentlyai/evidently/releases)
- **Evidently ClassificationPreset** includes Accuracy, Precision, Recall, F1, ROC AUC and LogLoss. It plots class representation, confusion matrix, class separation quality, probability distribution, ROC curve and PR curve. With feature columns it adds "classification quality by column", which is a per-feature segment view. With `include_tests=True` it generates pass/fail tests against a reference dataset or a dummy baseline. The preset page does not list lift or calibration. — [Evidently docs: Classification preset](https://docs.evidentlyai.com/metrics/preset_classification)
- **Evidently input is pandas only**: its data-definition docs say "Use a pandas.DataFrame" and use `Dataset.from_pandas`. PyPI requires `pandas[parquet]>=1.3.5` with no polars/narwhals dependency. An open GitHub issue, "Narwhals or Ibis support?" (opened 2025-07-26), shows Polars is not native. — [Evidently docs: data definition](https://docs.evidentlyai.com/docs/library/data_definition); [PyPI](https://pypi.org/project/evidently/); [GitHub issue search](https://github.com/evidentlyai/evidently/issues?q=polars)
- **scikit-plot**: MIT, last release v0.3.7 on 2018-08-19, last push 2024-08-20. Effectively abandoned. — [PyPI](https://pypi.org/project/scikit-plot/); [GitHub](https://github.com/reiinakano/scikit-plot)
- **yellowbrick**: Apache-2.0, last release v1.5 on 2022-08-21. Last code commit 2023-07-05; repo pushed 2025-02-19. Stagnant. — [PyPI](https://pypi.org/project/yellowbrick/); [GitHub](https://github.com/DistrictDataLabs/yellowbrick)
- **deepchecks**: licence is **AGPL-3.0-or-later**, with an extra AGPL §7 permission tied to a commercial "ee" sub-library. GitHub reports it as NOASSERTION because of that addendum. Last release v0.19.1 on 2024-12-15. Last commit 2025-11-24. — [LICENSE](https://github.com/deepchecks/deepchecks/blob/main/LICENSE); [PyPI](https://pypi.org/project/deepchecks/)
- **Giskard**: Apache-2.0, v3.0.1 released 2026-10-02 (repo renamed `Giskard-AI/giskard-oss`, pushed 2026-11-02). The README says v3 is "a fresh rewrite designed for dynamic, multi-turn testing of AI agents". It also says "Only the legacy scan for tabular/ML models remains v2-only" and "Giskard v2 remains available but is no longer actively maintained". The v2 automatic tabular scan (performance, bias and robustness detectors) is "not planned for v3". Last v2 release: 2.19.2 on 2026-07-06. — [GitHub README](https://github.com/Giskard-AI/giskard-oss); [PyPI](https://pypi.org/project/giskard/)
- **MAPIE**: BSD-3-Clause, v1.6.0 released 2026-10-19, pushed 2026-11-05, under scikit-learn-contrib. — [PyPI](https://pypi.org/project/mapie/); [GitHub](https://github.com/scikit-learn-contrib/MAPIE)
- **netcal** (calibration-framework): Apache-2.0, v1.4.0 released 2026-04-16, ~381 stars. Small but alive. — [PyPI](https://pypi.org/project/netcal/); [GitHub](https://github.com/EFS-OpenSource/calibration-framework)
- **fairlearn**: MIT, v0.15.0 released 2026-10-12, pushed 2026-10-24. — [PyPI](https://pypi.org/project/fairlearn/); [GitHub](https://github.com/fairlearn/fairlearn)
- **sliceline**: BSD-3-Clause, v0.3.0 released 2026-02-03, pushed 2026-11-06, ~104 stars (DataDome). Small bus factor. — [PyPI](https://pypi.org/project/sliceline/); [GitHub](https://github.com/DataDome/sliceline)
- **skore** (Probabl, the scikit-learn company): MIT, v0.29.1 released 2026-11-01, pushed 2026-11-06. Depends on `narwhals>=2.0.1`, so it is dataframe-agnostic and accepts Polars. `skore.evaluate` returns EstimatorReport, CrossValidationReport or ComparisonReport. These offer `metrics.summarize()`, `metrics.roc()`, `prediction_error()`, `.frame()` tabular export and `.plot()`. The README advertises "built-in methodological warnings". Pre-1.0 means the API is still churning. — [PyPI](https://pypi.org/project/skore/); [GitHub README](https://github.com/probabl-ai/skore); [docs](https://docs.skore.probabl.ai/stable/)

**Capabilities [unverified this session; from project docs]**
- scikit-learn has Display classes: `ConfusionMatrixDisplay`, `RocCurveDisplay`, `PrecisionRecallDisplay`, `DetCurveDisplay`, `CalibrationDisplay` with `calibration_curve`, and `PredictionErrorDisplay`. The underlying arrays (`roc_curve`, `precision_recall_curve`, `confusion_matrix`, `calibration_curve`, `brier_score_loss`, `log_loss`) can be serialised to JSON for React charts. No lift/gain display is built in; it is a short cumulative-gains computation. — [sklearn visualizations](https://scikit-learn.org/stable/visualizations.html)
- MAPIE v1 provides conformal prediction intervals for regression (split/CV+/jackknife+, CQR), prediction sets for classification (LAC/APS/RAPS), conformal risk control, and calibration utilities. — [MAPIE docs](https://mapie.readthedocs.io/)
- netcal provides ECE/MCE/ACE metrics, reliability diagrams, and calibration methods (histogram binning, isotonic, beta, temperature scaling). — [netcal docs](https://efs-opensource.github.io/calibration-framework)
- fairlearn `MetricFrame` computes any sklearn metric disaggregated by sensitive feature, with group differences and ratios. It also offers demographic-parity and equalized-odds metrics. — [fairlearn docs](https://fairlearn.org/)
- sliceline implements the SliceLine algorithm (Sagadeeva and Boehm, SIGMOD 2021). It finds the top-k feature-value conjunctions where model error is significantly higher than average, as a sklearn-style transformer. — [GitHub](https://github.com/DataDome/sliceline)

### Inferences
- **Recommended model-report architecture:** compute every artefact in the Python sidecar with scikit-learn functions, not Display objects. Emit one versioned JSON schema (curves as arrays, confusion matrix, per-class metrics, calibration bins) and render it natively in React (e.g., Recharts/visx). That avoids matplotlib or Plotly HTML blobs and fits a future Tauri shell.
- **"Beats SageMaker" features, all permissively licensed:**
  1. Reliability diagram plus ECE/Brier (sklearn + netcal).
  2. Conformal intervals or prediction sets with empirical coverage (MAPIE). A strong differentiator for a desktop AutoML app, and cheap: split conformal on the existing holdout or OOF predictions.
  3. Automatic weak-slice discovery (sliceline on OOF errors).
  4. Fairness by user-selected sensitive column (fairlearn MetricFrame).
  5. Lift/gain and threshold-vs-metric curves (own ~30 lines of code).
  6. Per-segment metrics, like Evidently's "quality by column".
- Evidently is the fastest route to a polished HTML report if the owner accepts a pandas conversion step (Polars `.to_pandas()`) and Evidently's own rendering. For a custom React UI it is mostly redundant with sklearn plus own JSON. Its value is greater for drift (next section).
- skore is the closest open-source analogue to a "model report object" (MIT, narwhals/Polars-ready, actively developed by the sklearn core team). It is worth tracking or wrapping, but pre-1.0 churn is a maintenance risk.
- Do not ship deepchecks inside a commercial closed-source desktop app: AGPL-3.0 copyleft. The §7 addendum only helps when combined with their commercial ee library.
- Giskard's tabular scan, the only OSS "auto-scan for robustness/slices", is effectively legacy. Rebuild that capability from sliceline plus simple perturbation tests rather than depend on unmaintained v2.

### Gaps
- I did not verify whether Evidently 0.7.x's `Report.json()`/`dict()` schema is stable across minor versions. The presets docs page did not cover export, so this is a risk for a React UI consuming it.
- No independent benchmark found comparing report-generation speed (sklearn vs Evidently vs skore) on ~1M-row holdouts.
- Not checked this session: whether skore's methodological warnings detect train/test leakage specifically.

## Data quality and insights report: which libraries, licences, Polars support and speed

### Takeaway
No single permissive library does everything SageMaker Canvas's report does (missing values, duplicates, outliers, class imbalance, leakage) natively on Polars. Recommended core:
- **skrub TableReport** (BSD-3, native Polars, HTML plus JSON) for the profile/EDA view.
- **Own Polars-native checks** for duplicates, outliers, imbalance, and target/split leakage. These are cheap in Polars.
- **cleanlab Datalab** (now Apache-2.0 since Dec 2025) for label issues, near-duplicates, outliers and non-IID detection.
- Optionally **pandera** (MIT, Polars backend) or **pointblank** (MIT, narwhals) for declarative validation.

ydata-profiling has been renamed fg-data-profiling. It is MIT, pandas/Spark only, and slow on wide or large data. D-Tale is LGPL-2.1. deepchecks is AGPL.

### Cited Findings
**Licences, releases, activity (live data, 2026-11-07)**
- **ydata-profiling → fg-data-profiling**: the project moved to `Data-Centric-AI-Community/fg-data-profiling` (MIT, ~13.8k stars, pushed 2026-11-05). The PyPI package was renamed to `fg-data-profiling`, latest v4.20.0 released 2026-09-11. The old `ydata-profiling` package stopped at 4.18.4 (2026-04-22) and "will no longer get updates". The new package requires `pandas>1.5,<3.0`. The repo describes itself as profiling "for Pandas and Spark DataFrames". A "Feature Request: support for Polars" issue has been open since 2022-10-25, and an "use ibis as single backend" issue since 2024-02-21. — [PyPI fg-data-profiling](https://pypi.org/project/fg-data-profiling/); [PyPI ydata-profiling](https://pypi.org/project/ydata-profiling/); [GitHub](https://github.com/Data-Centric-AI-Community/fg-data-profiling); [README migration note](https://raw.githubusercontent.com/Data-Centric-AI-Community/fg-data-profiling/develop/README.md)
- The new import module name after the rename was unclear in secondary sources. Possibly `data_profiling` or `fg_data_profiling` (**unverified**). — [search summary of PR diff](https://github.com/Data-Centric-AI-Community/fg-data-profiling)
- **skrub**: BSD-3-Clause, v0.11.0 released 2026-10-01, pushed 2026-11-07 (very active, Inria/Probabl). TableReport accepts "pandas or polars Series or DataFrame". Outputs: `html()`, `html_snippet()`, `json()` (plots embedded as SVG), `dict()`, `markdown()`, `write_html()`. Tabs: sample table, per-column stats (mean, missing count, etc.), distribution plots, and column associations. Distributions and associations auto-disable above column-count thresholds (`table_report_plots_threshold`, `table_report_associations_threshold` in `set_config`). Statistics use the full dataframe; `n_rows` only limits the sample shown. `plot_distributions=False` shrinks the JSON. — [skrub TableReport docs](https://skrub-data.org/stable/reference/generated/skrub.TableReport.html); [PyPI](https://pypi.org/project/skrub/)
- **sweetviz**: MIT, v2.3.3 released 2026-04-11, after a long gap with low activity; ~3.1k stars. pandas-based. **[Polars support unverified; assume none]** — [PyPI](https://pypi.org/project/sweetviz/); [GitHub](https://github.com/fbdesignpro/sweetviz)
- **D-Tale**: **LGPL-2.1**, v3.22.0 released 2026-04-01, ~5.2k stars (Man Group). It is a Flask web app, not an embeddable report library. — [PyPI](https://pypi.org/project/dtale/); [GitHub](https://github.com/man-group/dtale)
- **Great Expectations / GX Core**: Apache-2.0, v1.24.1 released 2026-10-22. The repo now lives at `fivetran/great_expectations` (~11.9k stars, pushed 2026-11-06). On 2026-05-13 Fivetran announced it would become steward of the GX open-source community and the GX Core project, which stays open source. GX Cloud went separately to FICO. PyPI shows no polars dependency. — [PyPI](https://pypi.org/project/great-expectations/); [Fivetran press release](https://www.fivetran.com/de/press/fivetran-to-become-steward-of-the-great-expectations-open-source-community-and-gx-core-project); [GX blog update](https://www.greatexpectations.io/blog/an-update-from-great-expectations)
- **pandera**: MIT, v0.35.0 released 2026-10-25, ~4.5k stars (`unionai-oss/pandera`). Has an optional `polars>=1.20.0` extra, i.e. a native Polars backend. — [PyPI](https://pypi.org/project/pandera/); [GitHub](https://github.com/unionai-oss/pandera)
- **pointblank** (Posit): MIT, v1.2.0 released 2026-11-06, pushed 2026-11-07, ~500 stars. Depends on `narwhals>=2.8.0`, with `polars>=1.33` and pandas extras plus a DuckDB extra, so it is dataframe-agnostic and Polars-native. **[Features (validation reports, DataScan profiling, HTML tables) unverified this session]** — [PyPI](https://pypi.org/project/pointblank/); [GitHub](https://github.com/posit-dev/pointblank)
- **dataframely** (QuantCo): BSD-3-Clause per GitHub, v3.1.2 released 2026-09-20. A Polars-native schema/validation library. The PyPI licence field is empty; GitHub reports BSD-3-Clause. — [GitHub](https://github.com/Quantco/dataframely); [PyPI](https://pypi.org/project/dataframely/)
- **whylogs**: Apache-2.0, last release v1.6.4 on 2024-12-03, last push 2025-01-10. WhyLabs was acquired by Apple (EU filing dated 2025-01-24) and announced it was discontinuing operations and open-sourcing its platform. — [PyPI](https://pypi.org/project/whylogs/); [GeekWire](https://www.geekwire.com/2025/founders-at-seattle-startup-whylabs-join-apple-following-under-the-radar-acquisition)
- **cleanlab**: the LICENSE file is now **Apache-2.0**, changed by PR #1263 merged 2025-12-16 (commit "license"). Earlier history: GPL-3 (2021-03), then AGPL-3 (2021-06-06, commit "Change LICENSE to AGPL-3"). First release after the switch: v2.9.0 on 2026-01-13. ~11.7k stars, but the last push was 2026-01-13 (quiet since). A secondary source ties the relicensing to cleanlab's January 2026 acquisition by Handshake (**not verified from a primary source**). Datalab detects label issues, outliers, near/exact duplicates, non-IID and class-imbalance issues for tabular data. — [LICENSE](https://github.com/cleanlab/cleanlab/blob/master/LICENSE); [PR #1263](https://github.com/cleanlab/cleanlab/pull/1263); [PyPI](https://pypi.org/project/cleanlab/); [README](https://github.com/cleanlab/cleanlab); [aiwiki (secondary)](https://aiwiki.ai/wiki/cleanlab)
- **deepchecks data integrity / train-test validation suites**, which include feature-label correlation (leakage), train-test sample mix (contamination) and duplicates, are **AGPL-3.0**; last release 2024-12. — [LICENSE](https://github.com/deepchecks/deepchecks/blob/main/LICENSE)
- **pyjanitor**: MIT, v0.32.75 released 2026-11-04, active. It is a cleaning-verbs library (pandas, with some Polars functions **[unverified]**), not a report generator. — [PyPI](https://pypi.org/project/pyjanitor/)
- **dataprep**: MIT, last release v0.4.5 on 2022-08-04. Abandoned. — [PyPI](https://pypi.org/project/dataprep/)
- **dython**: MIT, v0.7.12 released 2025-12-16 (associations: Cramér's V, Theil's U, correlation ratio). — [PyPI](https://pypi.org/project/dython/)

### Inferences
- **Recommended data-report architecture**: skrub TableReport (Polars in, `dict()`/`json()` out) for profile and associations. Add a Vixana-owned "Canvas-parity" check layer written in Polars expressions:
  - missing-rate per column;
  - exact duplicate rows (`is_duplicated()`);
  - **duplicates across train/test splits** via row hashing (`pl.DataFrame.hash_rows`) and anti-joins;
  - IQR/MAD or IsolationForest outliers;
  - class imbalance ratio;
  - constant and near-constant or ID-like columns;
  - high-cardinality columns;
  - **target leakage screen**: per-feature single-feature model AUC/R² or mutual information with the target, flagging near-perfect predictors and features that are deterministic functions of the target. This mirrors deepchecks' "feature-label correlation" check without the AGPL.
- Add cleanlab Datalab (Apache-2.0, ≥v2.9.0 only; earlier versions are AGPL) for label-error and near-duplicate detection on the AutoML's own OOF probabilities. This is a strong "beats Canvas" feature. Its maintenance has been quiet since Jan 2026, so pin the version.
- ydata-profiling (fg-data-profiling) gives the richest one-click HTML. But it is pandas-only (pandas <3.0), was recently renamed with import churn, and its correlation/interaction sections are known to be slow on wide or large data **[speed claim unverified this session; its docs recommend `minimal=True` for large datasets]**. Use it only optionally, behind a sampled pandas conversion.
- For 1M rows on 15 GB RAM: Polars-native checks plus skrub (Polars input) should be memory-safe. pandas-based tools roughly double memory through conversion. For associations and plots, subsample (e.g., 100k rows), since those are sample-tolerant.
- Avoid D-Tale (LGPL-2.1, plus a separate web server), deepchecks (AGPL), dataprep (dead) and whylogs (company gone).
- GX Core is enterprise pipeline validation. Heavyweight for a desktop app; pandera, pointblank or dataframely fit better and support Polars.

### Gaps
- No reliable published benchmark found for profiling 1M rows with skrub vs fg-data-profiling vs sweetviz. Measure it locally.
- No dedicated, maintained, permissively licensed "leakage detection" library found. Leakage checks will need to be own code; the only packaged suite (deepchecks) is AGPL.
- Not verified: GX Core Polars support status, pointblank's profiling (DataScan) output formats, sweetviz Polars support, and the exact fg-data-profiling import name.

## Drift monitoring for deployed models: Evidently, whylogs, NannyML

### Takeaway
Evidently (Apache-2.0, actively released in 2026) is the safest choice for drift reports (DataDriftPreset, per-column statistical tests, HTML/JSON), via pandas conversion. NannyML (Apache-2.0) has a unique label-free performance estimator (CBPE/DLE), but has had no release since July 2025 after Soda acquired it. whylogs is effectively orphaned after Apple bought WhyLabs.

### Cited Findings
- **Evidently**: Apache-2.0, v0.7.23 released 2026-09-11, regular 2026 releases; pandas input only. — [GitHub releases](https://github.com/evidentlyai/evidently/releases); [docs](https://docs.evidentlyai.com/docs/library/data_definition)
- Evidently docs suggest adding `ValueDrift("target")` to check concept/target drift alongside the classification preset. — [Evidently classification preset](https://docs.evidentlyai.com/metrics/preset_classification)
- **NannyML**: Apache-2.0, last release v0.13.1 on 2025-07-12, last push 2025-07-12. Soda acquired NannyML on 2025-06-09; Soda's CEO said the open-source project "will remain open, maintained, and fully supported". No 2026 release has been observed. NannyML estimates post-deployment performance without labels and detects data drift. — [PyPI](https://pypi.org/project/nannyml/); [GitHub](https://github.com/NannyML/nannyml); [Soda blog](https://soda.io/blog/soda-acquires-nannyml)
- **whylogs**: Apache-2.0, last release 2024-12-03. WhyLabs was acquired by Apple (Jan 2025) and announced it was discontinuing operations and open-sourcing its platform. — [PyPI](https://pypi.org/project/whylogs/); [GeekWire](https://www.geekwire.com/2025/founders-at-seattle-startup-whylabs-join-apple-following-under-the-radar-acquisition)

### Inferences
- For Vixana's later "deployed model" view: use Evidently drift metrics computed in the sidecar and stored as JSON, or own Polars PSI/KS/Jensen-Shannon/Wasserstein, which takes few lines (scipy is BSD).
- NannyML's CBPE (label-free accuracy estimation from calibrated probabilities) is a genuine differentiator. Since it is Apache-2.0, the algorithm could be vendored or reimplemented if the package stalls. This pairs well with Vixana's calibration work: CBPE requires calibrated probabilities.
- Do not adopt whylogs for new work.

### Gaps
- Not verified: Evidently 0.7.x's default drift test choices per column type and size thresholds (the docs page fetched did not cover DataDriftPreset).
- No evidence of NannyML activity in 2026 beyond the Soda statement of intent.
