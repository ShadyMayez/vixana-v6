# Vixana Competitive Gap Decision Memo

Date: 2026-06-06

## Decision

Vixana should prioritize the missing production lifecycle before adding more model families.

The system already has a strong local-first research loop: profiling, Sherlock-style diagnosis, leakage/target guards, physics/math knowledge, HPO, custom neural fallback, reports, artifacts, and run memory. The biggest competitive gap is not "more algorithms" first. It is making a trained model safely usable, comparable, monitored, explainable, versioned, and repeatable after the run finishes.

Recommended direction: keep Vixana's local-private agentic identity, but add the production and governance spine that mature AutoML platforms already have.

## Current Vixana Baseline

Observed from the repo and project docs:

| Area | Current Vixana capability |
| --- | --- |
| Core identity | Local-first multi-agent AutoML desktop/backend system |
| Data focus | Mostly local tabular CSV workflows, with time-series support emerging |
| Agent loop | Profiling, feature engineering, hypothesis orchestration, HPO/search, training, quality evaluation, reporting, memory |
| Reliability guards | Target validation, leakage checks, model availability checks, plateau/stuck awareness, swarm escalation |
| Scientific skills | Physics/math knowledge integration, domain feature creation, source/method cards |
| Neural fallback | Custom neural network path exists for stuck/plateau situations |
| Explainability | Reports, SHAP summary/trust checks, validation metrics, training curves, confusion matrix artifacts |
| Export | Portable model bundle and scripts/artifacts are generated |
| Memory | SQLite/local run memory and knowledge queries |

## Main Competitive Gaps

### P0 - Build First

| Gap | Why it matters | Competitors showing this | Vixana action |
| --- | --- | --- | --- |
| Live deployment layer | Users need to serve models, not only train them | DataRobot one-click API endpoints and monitoring; H2O scoring pipelines; AutoGluon deployment helpers | Add local FastAPI model-serving endpoint, batch scoring endpoint, health route, and simple UI launch button |
| Model registry and versions | Users need to know which model is approved, current, replaced, or rollback-safe | DataRobot Registry; Siemens/RapidMiner Hub; Dataiku MLOps | Add local registry table with model version, dataset hash, metrics, status, approval notes, artifact paths |
| Monitoring and drift | Accuracy can decay after deployment | DataRobot Console; Dataiku drift/retrain; H2O monitoring/logging | Add prediction logging, input drift checks, target drift when labels arrive, alerts, and scheduled re-evaluation |
| Run comparison UI | Users need to compare attempts across loops and experiments | DataRobot Workbench; Dataiku model comparison; AutoGluon leaderboard | Add cross-run leaderboard with metric, target, dataset hash, selected model, feature set, duration, failure reason |
| Locked final test set | Prevents validation overfitting and inflated confidence | Azure AutoML supports separate test data for final recommended models | Add optional final test upload/split that is never used during search |

### P1 - Next Layer

| Gap | Why it matters | Competitors showing this | Vixana action |
| --- | --- | --- | --- |
| Fairness, what-if, and stress tests | Trust needs more than SHAP | Dataiku fairness, what-if, stress testing | Add fairness slices, counterfactual/what-if probes, stress tests for missingness/outliers/distribution shifts |
| Advanced forecasting | Time-series users expect mature forecasting primitives | Azure forecasting with holidays, rolling-origin CV, lags, rolling windows, Auto-ARIMA, Prophet, DNN learners | Expand Vixana time-series with grouped forecasting, calendar features, rolling-origin CV, exogenous variables, baselines |
| Broader problem types | Many AutoML platforms cover more than tabular classification/regression | Google Vertex AutoML, Azure AutoML, AutoGluon, PyCaret | Add clustering, anomaly detection, multilabel, text classification, image classification later |
| Cost/resource-aware search | Prevents loops getting stuck at low accuracy or wasting compute | FLAML cost-effective tuning with constraints and early stopping | Make search explicitly budget-aware by model cost, dataset size, fold cost, and expected gain |
| Advanced AutoML primitives | Strong systems squeeze extra performance from mature tricks | AutoGluon weighted ensembles, refit_full, distillation, pseudolabeling, failure reports, learning curves | Add OOF predictions, weighted ensembles, final refit, optional distillation, model-failure dashboard |
| Data connectors | CSV-only workflows limit adoption | RapidMiner, Dataiku, AWS, Azure, Google managed data sources | Add Postgres, SQLite, Parquet, S3-compatible storage, and folder datasets |
| Visual workflow and agentic notebook | Users need editable pipelines, not only generated artifacts | Zerve agentic notebooks/canvas; RapidMiner visual workflow | Add editable pipeline graph and notebook-style run cells |
| Collaboration/security/RBAC | Team use needs permissions and audit | RapidMiner security/governance; Dataiku enterprise workflows | Add local users, roles, audit log, shared run spaces, optional encryption |

### P2 - Later, But Valuable

| Gap | Why it matters | Competitors showing this | Vixana action |
| --- | --- | --- | --- |
| Skill/plugin marketplace | Custom extensions need versioning and discoverability | H2O custom recipes; PyCaret integrations | Turn Vixana skills into versioned installable packages with metadata and compatibility checks |
| BI and semantic layer integration | Business users live in dashboards | PyCaret BI integrations; Wren-style GenBI tools | Add export/connectors for Power BI/Tableau-compatible outputs and semantic metric definitions |
| Cloud or cluster execution | Local-first is a strength, but big jobs need scale | Dataiku Spark/Kubernetes; Vertex/SageMaker/Azure managed compute | Keep local default, add optional remote worker protocol |
| App templates | Non-ML users want a usable app around the model | DataRobot no-code app templates | Add small generated apps for classification, regression, scoring review, and forecast dashboards |
| Conversational reports | Reports should be queryable after generation | Zerve conversational reports; Wren AI-style BI agents | Add chat over run artifacts, dataset profile, metrics, model card, and generated notebook |

## Platform Notes

| Platform | Features worth learning from | Current Vixana gap |
| --- | --- | --- |
| DataRobot | Full lifecycle platform, Workbench, Registry, Console monitoring, one-click deployments, compliance docs, no-code apps | Vixana has run artifacts but lacks registry, deployed endpoint lifecycle, monitoring console, app templates |
| H2O Driverless AI | Automatic feature engineering, validation/tuning/selection/deployment, MLI, AutoDoc, Python/Java scoring artifacts, custom recipes, GPU/multi-GPU | Vixana has local artifacts and reports but needs stronger production scoring, AutoDoc-style compliance, custom recipe distribution, GPU planning |
| Dataiku | No-code to code workflows, explainability, fairness, what-if, stress tests, MLOps deployment/monitor/retrain, Spark/Kubernetes scale | Vixana needs fairness/what-if/stress, scheduled retrain, visual workflows, scale-out |
| Siemens/RapidMiner AI Studio | Visual workflows, notebooks, data connectors, Hub for share/deploy/monitor/govern, cloud/on-prem/hybrid | Vixana needs visual pipeline builder, broader connectors, shared asset hub, governance |
| Google Vertex AutoML | Managed image/tabular/forecasting workflow from dataset to inference and interpretation | Vixana is not yet multimodal or managed-cloud deployable |
| AWS SageMaker Autopilot/Canvas | No-code UI plus API, tabular/text/image/time-series/LLM fine-tuning paths | Vixana needs broader modalities and a cleaner no-code path |
| Azure AutoML | Code-first or no-code, logs/metrics, serialized pipelines, CV/NLP/forecasting, test-set support, forecasting features | Vixana needs locked final test set, advanced forecasting, broader task support |
| AutoGluon | Strong leaderboard, multimodal predictors, time-series predictor, weighted ensembles, refit_full, distillation, pseudolabeling, deployment utilities | Vixana should borrow mature leaderboard/ensemble/refit/deployment patterns |
| PyCaret | Low-code end-to-end workflows, saved reproducible pipelines, BI integrations, classification/regression/time-series/clustering/anomaly | Vixana needs low-code recipes, BI exports, clustering/anomaly |
| FLAML | Cost-effective tuning, constraints, early stopping, resource-aware search | Vixana should make budget/gain tradeoffs explicit to avoid low-accuracy loops |
| Zerve | Agentic notebooks, data discovery, conversational reports, deployment/scheduling canvas | Vixana needs editable agentic workspace and scheduled jobs |

## What Vixana Should Not Copy Blindly

| Avoid | Reason |
| --- | --- |
| Cloud-first lock-in | Vixana's local-first privacy is a core differentiator |
| Enterprise bloat before reliability | Governance matters, but the first version should be small and local |
| Broad multimodal before tabular stability | Fix loops, deployment, comparison, and monitoring first |
| Black-box automation | Vixana's Sherlock/clue/agent reasoning is a strength; preserve visibility |
| Upload-heavy workflows | Keep data local by default and make remote execution optional |

## Recommended Roadmap

### Phase 1 - Production Spine

Target: make every successful run usable and comparable.

1. Add a local model registry with model versions, dataset hashes, metrics, artifact paths, approval state, and notes.
2. Add one-click local serving with `/predict`, `/batch_predict`, `/health`, `/metadata`, and `/explain` routes.
3. Add cross-run leaderboard and run comparison UI.
4. Add optional locked final test set support.
5. Add explicit failure/plateau reason summaries into the run report and leaderboard.

### Phase 2 - Trust and Maintenance

Target: make deployed models safe to keep using.

1. Add prediction logging and drift monitoring.
2. Add scheduled batch scoring and scheduled re-evaluation/retraining.
3. Add fairness slices, what-if probes, and stress tests.
4. Add model card/compliance report output.
5. Add advanced forecasting features: grouped series, calendar effects, rolling-origin CV, lags, rolling windows, baselines.

### Phase 3 - Workspace and Expansion

Target: make Vixana feel like a full workbench.

1. Add visual pipeline/workflow editor.
2. Add agentic notebook cells that can rerun parts of a pipeline.
3. Add text/image tasks after tabular production lifecycle is reliable.
4. Add installable skill/plugin packages.
5. Add optional remote worker execution while keeping local-first as default.

## Concrete Backlog Items

| Priority | Item | Acceptance check |
| --- | --- | --- |
| P0 | `model_registry` table | A completed run creates or updates a versioned registry record |
| P0 | Local serving process | A selected model can be served and queried through `/predict` |
| P0 | Batch scoring | A CSV can be scored with schema validation and output predictions |
| P0 | Cross-run leaderboard | UI/API lists runs by metric, model, status, dataset hash, and target |
| P0 | Final test set | Search never reads the locked test set until final evaluation |
| P1 | Drift monitor | New prediction batches produce drift status against training profile |
| P1 | Fairness/stress report | Report includes protected/slice metrics and robustness checks |
| P1 | Forecasting upgrade | Time-series run supports rolling-origin CV, lags, calendar features |
| P1 | Advanced ensembles | Final run can build weighted ensemble from OOF predictions |
| P2 | Workflow editor | User can inspect/edit/re-run pipeline steps visually |
| P2 | Skill package format | A skill has version, dependencies, compatibility, tests, and docs |

## Differentiators To Protect

| Differentiator | Why it matters |
| --- | --- |
| Local-first privacy | Many users want AutoML without uploading private data |
| Stop-sign/stuck response | Vixana can be positioned as an AutoML system that notices when it is failing |
| Sherlock/clue reasoning | Makes the system explain why it tried something |
| Physics/math knowledge | Gives domain-aware feature creation beyond generic AutoML |
| Portable artifacts | Keeps users independent from hosted platforms |
| Agent swarm escalation | Gives the product a distinctive identity if it becomes reliable and visible |

## Source Links

- [DataRobot orientation docs](https://docs.datarobot.com/en/docs/get-started/day0/orientation.html)
- [H2O Driverless AI user guide](https://docs.h2o.ai/driverless-ai/latest-stable/docs/userguide/index.html)
- [Dataiku machine learning product page](https://www.dataiku.com/product/machine-learning/)
- [Siemens/RapidMiner AI Studio product page](https://altair.com/altair-ai-studio)
- [Google Vertex AI AutoML training overview](https://docs.cloud.google.com/vertex-ai/docs/training/automl-training-overview)
- [AWS SageMaker Autopilot documentation](https://docs.aws.amazon.com/sagemaker/latest/dg/autopilot-automate-model-development.html)
- [Azure automated ML overview](https://learn.microsoft.com/en-us/azure/machine-learning/concept-automated-ml?view=azureml-api-2)
- [AutoGluon documentation](https://auto.gluon.ai/stable/index.html)
- [PyCaret documentation](https://pycaret.gitbook.io/docs)
- [FLAML documentation](https://microsoft.github.io/FLAML/)
- [Zerve homepage](https://www.zerve.ai/)
