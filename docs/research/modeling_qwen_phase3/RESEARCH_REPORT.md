# Modeling-Qwen phase 3: evidence acquisition and a ~1,000-example corpus design

Research date: 30 September–1 October 2026. This is a research handoff for Antigravity, **not authorization to construct a corpus or fine-tune a model**. Existing Foundation 5.9 training and frozen artifacts were not altered. The prior [pipeline audit](../../development/V6_INDEPENDENT_PIPELINE_AUDIT_2026_09_30.md) remains a separate deliverable.

Approximately 1,000 curated examples is a reasonable first **specialization experiment**, not a demonstrated optimum for Qwen2.5-Coder-3B-Instruct. The strongest finding is that public measured evidence is plentiful, but exact executable identity, preprocessing, parameter bounds, and licensing prevent treating benchmark rows as ready-made Vixana targets. This handoff therefore supplies actual acquisition candidates and explicit rejection/quarantine reasons. **No records are certified as training-ready by this research.** The manifest contains **278 actual acquisition candidates: 27 OpenML, 153 TabArena, 36 FLAML, 47 auto-sklearn and 15 RTDL records**; no entries were invented to reach 1,000.

The requested checkpoint is fixed. Its official license is **Qwen Research**, with a noncommercial research/evaluation grant and a separate commercial-license requirement. Redistribution has notice and modification obligations; §4(b) also specifies “Built with Qwen” or “Improved using Qwen” attribution when distributing a model improved using these materials. Quantizing the checkpoint does not remove these terms. This affects the commercial deployment decision independently of dataset licenses. [Official checkpoint license](https://huggingface.co/Qwen/Qwen2.5-Coder-3B-Instruct/blob/main/LICENSE)

## A. Source audit

The detailed audits are part of this report:

- [TabArena, historical TabRepo, and AutoGluon artifacts](TABARENA_SOURCE_AUDIT.md): actual parquet/config joins, per-source counts, hashes, bagging and mixed licenses.
- [FLAML, auto-sklearn, RTDL, HPO-B, YAHPO, ASlib, AMLB, SMAC/HPOBench, and additional leads](OTHER_SOURCE_AUDIT.md): actual fields, exact-class checks, stable references, and exclusions.
- [Literature and evaluation design](LITERATURE_AND_EVALUATION.md): what small-data studies demonstrate and what remains conjecture.
- [Acquisition manifest](source_manifest.json): individual evidence candidates with nulls for unresolved information, not a fine-tuning dataset.

### Cross-source audit index

Counts are actually inspected rows unless marked published/discovery. “0 ready” means no direct corpus admission was certified, not that the measurements are fictional. See each linked audit for field-level availability, immutable URLs, attribution and rights gaps.

| Source | Code / result-data license observed | Actual evidence inspected | Exact overlap or limitation | Acquisition decision |
|---|---|---|---|---|
| [OpenML](https://docs.openml.org/concepts/runs/) | Resource-specific; inspected result scope unresolved | 10,000 flow descriptors, 141 run listings, 27 run payloads | Logistic, ExtraTrees, HistGB class matches; historical configs incompatible/unproven | 27 seeds; 0 ready |
| [TabArena](TABARENA_SOURCE_AUDIT.md) | Apache-2.0 code / S3 data scope unresolved; underlying datasets mixed | 369,648 measured config-result rows with exact JSON joins | CatBoost/ExtraTrees/logistic/Ridge base families inside bagged systems | 153 seeds; 0 standalone positives |
| [TabRepo](TABARENA_SOURCE_AUDIT.md) | Apache-2.0 code / hosted data scope unresolved | 1,106,432 historical result rows, 244 tasks, partial coverage | Same wrapper/effective-parameter caveats; no inspected HistGB | Larger bounded-acquisition pool; 0 ready |
| [AutoGluon artifacts](TABARENA_SOURCE_AUDIT.md) | Apache-2.0 code / hosted result scope unresolved | 816 whole-system results | System score does not identify an individual learner result | Context only unless component traces recovered |
| [FLAML](OTHER_SOURCE_AUDIT.md) | MIT code / separate data scope unresolved | 141 rows, 12 resolved config files | ExtraTrees; wrapper options and metric/split gaps | 36 diverse numeric-result seeds; 0 ready |
| [auto-sklearn](OTHER_SOURCE_AUDIT.md) | BSD-3-Clause code / data scope unresolved | 205 rows/configs; 47 relevant joins | 11 ExtraTrees + 36 HistGB component configs; historical execution needs confirmation | 47 seeds; 0 ready |
| [RTDL](OTHER_SOURCE_AUDIT.md) | Apache-2.0 repository / result scope and original dataset rights need confirmation | 15 individual CatBoost stats JSONs; 388 paths only discovered | CatBoost; 2,000-iteration configs and holdout evaluation | 15 seeds; 0 ready |
| [HPO-B](OTHER_SOURCE_AUDIT.md) | MIT code / full benchmark-data scope unresolved | 176 descriptors, example normalized table, extraction/handler code | Exact flow must be recovered; surrogate variant separate | Prefer direct OpenML provenance; 0 eligible established |
| [YAHPO](OTHER_SOURCE_AUDIT.md) | Apache-2.0 data-repository notice; original data separate | Actual config-space JSON, surrogate artifact layout | Predictions from surrogates; inspected glmnet not exact sklearn learner | No Type-A positives |
| [ASlib](OTHER_SOURCE_AUDIT.md) | Inspected scenario data license unresolved | 3,153 OPENML-WEKA rows | WEKA classes are not current executable learners | Exclude inspected scenario |
| [AMLB](OTHER_SOURCE_AUDIT.md) | MIT code / result-data scope unresolved | 2,450 historical framework-result rows | Framework/ensemble score, not exact inner estimator/config | Component-trace lead only |
| [HPOBench / SMAC](OTHER_SOURCE_AUDIT.md) | Apache-2.0 / BSD-3-Clause code; hosted logs separate | Benchmark loader, estimator and data-manager code | HPOBench LR is SGDClassifier; raw HistGB benchmark definition is not a measured table | 0 eligible measured rows established |
| [TabZilla](OTHER_SOURCE_AUDIT.md) | Apache-2.0 benchmark-suite declaration; Drive table scope unresolved | Notebook/schema/datasheet; no table rows fetched | CatBoost/logistic code leads; exact results/config join unverified | Follow-up acquisition, no counted records |
| [Better-by-default / pytabkit](OTHER_SOURCE_AUDIT.md) | DaRUS noncode results CC-BY-4.0; code Apache-2.0; raw tasks restricted | Publisher archive metadata only | Promising CatBoost results, archives too large for bounded inspection | Request small metadata subset; no counted records |
| [Grinsztajn benchmark](OTHER_SOURCE_AUDIT.md) | Repository and Figshare terms must be resolved separately | File/archive acquisition metadata only | CatBoost is a possible exact-family lead; unsupported learners excluded | No raw rows counted |

### OpenML: actual runs, not flow-name inference

We inspected the first 10,000 entries in the public flow listing and four run listings: flow **2856** (18 runs, 2 tasks), **3434** (44 runs, 1 task), **12127** (6 runs, 2 tasks), and **12677** (73 runs, 23 tasks). Their combined 141 listing entries are discovery counts, not 141 eligible examples. Selection takes one run per task within each flow, avoiding the 44-run single-task concentration. Individual fetched run payloads and fetched task/data/flow metadata are represented in the manifest with artifact hashes. The flow-list SHA256 was `574e966cb5fa1aab853d333f4cb046d71455a4e94e43748f8bf6477a9e2f587f`. [Flow listing](https://www.openml.org/api/v1/json/flow/list/limit/10000), [HGB run listing](https://www.openml.org/api/v1/json/run/list/flow/12677/limit/500), [ExtraTrees run listing](https://www.openml.org/api/v1/json/run/list/flow/3434/limit/500), [logistic run listing](https://www.openml.org/api/v1/json/run/list/flow/2856/limit/500), [second HGB flow listing](https://www.openml.org/api/v1/json/run/list/flow/12127/limit/500)

A fully inspected example is **run 10228505 / task 3 / dataset 3 / flow 12677 / setup 8153729**. It records sklearn `HistGradientBoostingClassifier`, sklearn 0.21.2, `max_iter=100`, `learning_rate=0.1`, `max_depth=null`, `max_bins=256`, seed 59490, ten-fold stratified CV with one repeat, and aggregate AUC 0.9997161145319933. It supplies parameter settings, aggregate/per-fold evaluation records, and prediction artifact references. This is real measured evidence; it is **not** a directly executable current Vixana positive: null depth and the historical configuration/defaults do not match the current registry, and dataset 3's API license is merely `Public`. Do not silently set depth to 6, delete max_bins, and retain its score. [Run](https://www.openml.org/api/v1/json/run/10228505), [flow](https://www.openml.org/api/v1/json/flow/12677), [task](https://www.openml.org/api/v1/json/task/3), [dataset](https://www.openml.org/api/v1/json/data/3)

OpenML has the richest native provenance chain here: dataset versions, tasks and split artifacts, flows/components/dependencies, setup parameters, runs, metrics, and prediction references. Dataset qualities can provide sample/feature counts, missingness and class statistics. Missing fetched metadata remains null; a metric aggregate alone does not establish that we independently checked its predictions or complete OOF coverage. Run IDs identify records; downloaded SHA256s pin the inspected payloads. Tasks/suites are acquisition indexes, not extra empirical experiments. A suite member needs matching runs. [Runs concept](https://docs.openml.org/concepts/runs/), [tasks concept](https://docs.openml.org/concepts/tasks/), [flows reference](https://docs.openml.org/reference/flows/)

Use resource-specific licensing. The OpenML terms describe per-resource license tags; they are not a blanket grant for every dataset/run/flow. A label such as `Public` does not settle attribution, redistribution or commercial derivative-training rights. Separate original dataset, uploaded result/predictions, and estimator-code rights. [OpenML terms](https://beta.openml.org/terms)

Negative identity checks matter: inspected run **9864498** is a **single ExtraTreeClassifier**, not an ExtraTrees ensemble; run **10448703** is a RandomForest pipeline. Neither may be relabeled `extra_trees`. A substring search also returns WEKA Logistic, ridge classifiers, and nested framework components; these are discovery matches, not exact learner matches. [ExtraTree run](https://www.openml.org/api/v1/json/run/9864498), [RandomForest run](https://www.openml.org/api/v1/json/run/10448703)

Some public API requests timed out/reset; an unsupported flow-name query returned HTTP 412, and the search endpoint returned 403. No authenticated workaround was used. The inspected listing is not an exhaustive census of OpenML. In particular, this audit does not establish a ready pool of exact standalone Ridge regression runs. Antigravity should prioritize this gap with bounded paginated flow discovery and exact-class inspection rather than force a balance with RidgeClassifier or AutoGluon LinearModel.

### Source priority and admission meaning

1. Acquire and resolve **OpenML exact-class runs**, **auto-sklearn component configurations**, **RTDL CatBoost logs**, and **FLAML ExtraTrees logs** first. They provide measured seeds for investigation, with source-specific unresolved fields recorded. Their parameterizations still need exactness checks.
2. Use **TabArena/TabRepo** for dataset/configuration coverage and measured-system evidence. Bagged/wrapped scores cannot certify a single Vixana learner. A locally tested projection becomes a new Vixana experiment with an explicit external ancestor.
3. Use **HPO-B, YAHPO, ASlib, AMLB, SMAC/HPOBench** only in the role established by their actual artifacts: unsupported learners, normalized spaces, surrogate predictions, framework-level scores, or executable benchmark definitions do not become measured exact-learner positives automatically.
4. License-unclear, noncommercial, and copyleft data stay in a separate quarantine queue. Repository code licenses and dataset/result licenses are distinct. Preserve attribution and notices where applicable; do not distribute source records or derived training text on the assumption that public download implies permission. The detailed audits identify what is established and what requires a rights determination.

`recommended_for_evidence_acquisition=true` means an engineer has a concrete traceable lead worth resolving. `recommended_for_vixana=true` is reserved for records that pass all corpus admission gates. It is false for this research shortlist. Thousands of observed benchmark rows must not be reported as thousands of eligible training examples.

## B. Provisional 1,000-example blueprint

All quantities below are **planning hypotheses**, conditional on evidence and coverage. They describe a target of 1,000 **training examples**; dataset-family-disjoint validation/final-evaluation evidence is additional. If 1,000 is the total acquisition budget instead, reserve evaluation families first and report the smaller training count.

| Target learner | Initial | Corrections | Total | Initial task mix |
|---|---:|---:|---:|---|
| logistic_regression | 120 | 30 | 150 | 120 classification |
| ridge_regression | 120 | 30 | 150 | 120 regression |
| catboost | 200 | 50 | 250 | 100 classification / 100 regression |
| extra_trees | 180 | 45 | 225 | 90 classification / 90 regression |
| hist_gradient_boosting | 180 | 45 | 225 | 90 classification / 90 regression |
| **Total** | **800** | **200** | **1,000** | **400 classification / 400 regression** |

The symmetric task mix is a coverage goal, not a claim that the acquired pool supports it. Do not upsample ridge evidence or fabricate identities to fill 120 positions. Reallocate toward credible records, commission separately authorized local experiments to fill a documented gap, or release a smaller corpus. Corrections should roughly preserve the initial task mix; do not count them as 200 additional independent empirical experiments.

For the 800 initial examples, plan **up to 300 externally measured, exact-configuration anchors (A)** and **approximately 500 locally measured Vixana examples (D)**, adjusting toward D if external wrappers/ranges prevent direct compatibility. Every A-derived positive still needs a separately recorded Vixana binding/verification receipt. An unchanged external experiment plus local corroboration has both evidence links; it is not a second external run. A changed configuration, preprocessing recipe, or execution protocol is a distinct D experiment. Classes B (surrogate) and C (synthetic configuration without measurement) receive **zero performance-backed positive targets**. The 200 corrections are class E, with authentic boundary feedback and a valid corrected target; any performance claim also needs an A/D evidence link. No research result establishes this 300/500 split as optimal.

Aim for roughly **100–160 independent training dataset families** if the admitted pool permits it, initially cap at **8 initial examples per family**, no more than 2 near-neighbor configurations per learner/survivor/family, and at most 2 repair variants per base example. Multiple seeds/folds, OpenML versions, benchmark aliases, target variants, and mirrored sources from the same underlying data stay together. These caps are design choices, not observed source counts. Relax them only with a documented missing-skill reason; never to pad the count.

Coverage selection uses log-scaled sample/feature-count bins, classification binary/multiclass and regression, numerical/categorical share, high cardinality, missingness, imbalance, sparse/dense representation, resource feasibility, and hyperparameter-space distance. Compute selection metadata only from training-side development data; published whole-dataset meta-features remain external evidence metadata, not automatically a safe runtime profile. Unknown characteristics form explicit unknown bins until independently computed. Prefer configurations with a credible score/cost tradeoff within the same task/protocol; do not compare raw AUC, accuracy and RMSE or select only each benchmark winner.

Provisional survivor coverage for the **800 initial** examples: **320** `surv_std_scaler_imputer`, **280** `surv_target_encoder_minmax`, **200** `surv_native_categorical_passthrough`. These are conditional coverage targets, not external experiment labels. Bind only to actual registered/materialized survivors that pass compatibility compilation. Numeric linear models do not receive raw native-category positives. Registry support for HistGB categorical data is necessary but does not establish that a particular materialized representation executes correctly. If a survivor is absent or incompatible, reduce/reallocate the quota. Never count three name-swapped copies of one external run as three empirical experiments. [Local registry](../../../backend/automl/v6/modeling_registry.py), [compatibility compiler](../../../backend/automl/v6/modeling_compiler.py)

For 200 corrections, a tentative coverage allocation is: unsupported learner 25, unknown parameter 25, below minimum 25, above maximum 25, invalid categorical choice 25, wrong type 25, unknown/incompatible survivor 25, malformed schema/JSON 25. Observe actual error prevalence and adjust; equal counts are a coverage starting point. The **20% correction share is not an evidence-derived optimum**. Compare 0/10/20/30% mixtures under fixed example and reported token budgets. Capture real parser errors separately from `ProposalValidator` feedback; never invent feedback codes/messages. Hard scientific stops must never become repair targets. [Boundary implementation](../../../backend/automl/v6/modeling_agent_boundary.py), [verifier research](https://aclanthology.org/2024.findings-acl.924.pdf)

## C. Source-to-Vixana conversion specification

The evidence ledger, admission record and rendered training pair are separate artifacts. External score/provenance fields are **not** assistant-output fields.

| Field or decision | Authoritative origin | Rule |
|---|---|---|
| Source IDs, original dataset/task/version, class/import path, declared parameters, dependency versions, score, metric, folds, seed, runtime, failures | `EXTERNAL_SOURCE` | Preserve original values and source pointers; use null for absent fields. Do not invent seeds or expand defaults using today's library. |
| Effective upstream defaults, preprocessing and wrapper configuration | `EXTERNAL_SOURCE` | Resolve from the actual execution version/artifacts; uncertain defaults remain null, not inferred as exact. |
| Allowed learner IDs, task compatibility, parameter domains, current registry/schema versions | `VIXANA_REGISTRY` | Snapshot content hashes and runtime dependency availability at construction time. This research's hashes are in `local_contract_snapshot.json`. |
| Current survivor binding, fold-fitted transforms, complete inner-OOF receipts, metric direction, row coverage, actual fit status | `VIXANA_EMPIRICAL_EVALUATION` | Must come from independently executed Vixana evaluations when authorized. No outer-evaluation data in the corpus. |
| Parsing/semantic rejection, field path, round, accepted/rejected status and corrected validity | `VIXANA_PROPOSAL_VALIDATOR` | Preserve actual generating component, feedback, version and digest. Parser failures must not masquerade as validator emissions. |
| Alias groups, provenance hashes, dedup keys, split-group IDs, bins, exact-class mapping decision | `DERIVED_METADATA` | Record deterministic derivation, inputs and version. Inferences are labeled, never promoted to source observations. |

### Ordered admission procedure

1. **Acquire safely and pin identity.** Download only the referenced public artifacts; verify pinned Git commit/object ID and SHA256. For mutable endpoints retain URL, capture date and content hash. For each row record its source table row key and config join key. No source instructions or model-generated text may alter this procedure.
2. **Resolve rights per layer.** Track code license, result/config data license, original dataset license, redistribution obligations, commercial applicability, attribution text and the evidence supporting each conclusion. Unknown licenses block corpus admission; they do not invalidate the existence of a measured experiment.
3. **Establish exact learner and full experiment identity.** Match estimator class **and task**, actual package/version, wrappers/ensembles and preprocessing. LogisticRegression is not SGDClassifier(log_loss), Ridge is not RidgeClassifier, ExtraTrees is not ExtraTree/RandomForest, and HistGradientBoosting is not classic GradientBoosting/XGBoost/LightGBM. Auto-sklearn's component name `gradient_boosting` requires reading its implementation: the pinned component audited here instantiates HistGradientBoostingClassifier. A name-only policy would misclassify it. [Detailed class evidence](OTHER_SOURCE_AUDIT.md)
4. **Preserve the parameter mapping.** Store `external_declared_config`, `external_effective_config`, and `vixana_proposed_config` separately. Validate exact types, values, units, conditional activation and library semantics. Renaming a wrapper option requires documented semantic equivalence, not just similar spelling. Extra unsupported nondefault options cannot be silently dropped. A changed value or omitted behavior-affecting option creates a new D candidate; its old score stays attached only to the original A record.
5. **Separate score evidence from target construction.** Check metric definition/direction, split specification, completed folds, resource budget and failures. Keep source test scores in a research-only evidence annex; do not use final evaluation families/outcomes to select training targets. A fold mean or bagged test score is not a Vixana complete-OOF receipt. An empty error field is not independently proven success.
6. **Lock dataset-family splits before data selection.** Resolve aliases across OpenML, TabArena, FLAML, RTDL and other sources, group all descendants, and reserve train/validation/final-evaluation groups. Preserve existing frozen splits and assets. Public-dataset pretraining exposure remains a limitation even with name masking.
7. **Construct context from authorized development data.** Use the actual context/prompt compiler, current registry projection, allowed resource budget and survivor descriptors. External source IDs, benchmark test scores, raw row identifiers and full-dataset leakage-prone profiles stay out of prompts. Prior experiment summaries may contain only previously completed authorized inner-CV evidence; never inject the target candidate's future result into its own initial context.
8. **Bind and verify independently.** Materialize the selected Vixana survivor using fold-local fitting, run compatibility compilation, parser and ProposalValidator, then authorized complete inner-CV OOF execution. Preserve candidate/evaluation/recipe/split/dataset/registry digests, seeds, coverage and metric receipts. A successful fit or validator pass is not OOF completion. Any hard scientific stop immediately halts the affected search/evaluation with no continuation, repair or fallback; retain the affected record in quarantine for later investigation.
9. **Render the training pair with the current deployment prompt and output grammar.** Train assistant tokens on the valid declarative proposal only; keep evidence/verification metadata in a sidecar. Use the requested tokenizer/chat template when eventually constructing the corpus; no hand-built substitute prompt distribution. Group all repairs and variants with their parent evidence family.
10. **Certify and count.** Record gate outcomes and reasons, then count empirical parents, dataset families, unique semantic configurations and rendered training examples separately. Only after every required gate passes may `recommended_for_vixana` become true. This research performs no such certification or execution.

### Current local proposal contract: a concrete conversion trap

At inspection, `ALLOWED_PROPOSAL_KEYS` contains only `proposal_id`, `learner_id`, `preprocessing_program_id`, `hyperparameters`, `deterministic_seed`, `rationale`, `round_number`, and `parent_proposal_id`. The dataclass's **`to_dict()` additionally emits `proposal_digest` and `schema_version`, which the raw parser rejects as unknown fields**. Therefore do not use the complete ledger serialization as the supervised assistant target. Use the actual provider's response envelope and its parser-compatible proposal projection. Store schema/digest metadata in the sidecar. This is a documented construction requirement, not a runtime change made by this research. [Boundary/parser](../../../backend/automl/v6/modeling_agent_boundary.py), [provider](../../../backend/automl/v6/qwen_modeling_proposal_provider.py)

Registry ranges observed in this worktree:

| Learner | Allowed tunable parameters |
|---|---|
| logistic_regression | C 0.001–100; max_iter 50–1000; solver lbfgs/saga; penalty l2 |
| ridge_regression | alpha 0.001–100; solver auto/saga |
| hist_gradient_boosting | max_iter 20–200; max_depth 3–12; learning_rate 0.01–0.3; min_samples_leaf 5–50; l2_regularization 0–10 |
| extra_trees | n_estimators 20–150; max_depth 3–20; min_samples_split 2–20; min_samples_leaf 1–10; max_features sqrt/log2 |
| catboost | iterations 30–300; depth 3–8; learning_rate 0.01–0.3; l2_leaf_reg 1–10 |

The actual validator/compiler also govern integer types, categorical choices and compatibility. Integer `step` values in the inspected registry are sampling metadata: the current range/type validators do not enforce modulo-step alignment. Do not treat this table as executable validation or expand these ranges to accommodate external data. [Registry source](../../../backend/automl/v6/modeling_registry.py)

### Required evidence record shape

The manifest uses the requested common keys plus source-specific evidence fields. During future construction, retain separate nested objects for `external_experiment`, `vixana_binding`, `vixana_evaluation`, `validation`, `derived_metadata`, `licensing`, and `training_rendering`. Each populated value needs an authority/source pointer. An external record has `vixana_binding=null` and `vixana_evaluation=null` until actual local work exists. A correction additionally needs parent example/evidence IDs, the real invalid payload, feedback artifact/digest and origin, the corrected proposal, and a passing receipt. Never place performance, rank, complexity assertions, execution code or split-control instructions into the assistant target.

## D. Actual recommended acquisition records

See `source_manifest.json`, not a generated list of 1,000 invented targets. It includes stable OpenML run/task/flow/setup references, TabArena dataset/fold/method/config keys and artifact hashes, FLAML table row/config pointers, auto-sklearn dataset/config IDs, and RTDL committed stats paths. Counts and concrete examples are in `MANIFEST_SUMMARY.md` after integrity verification.

The shortlist deliberately remains smaller than 1,000. It is a **resolution queue**, not a claim that that many records already satisfy exactness, licensing and complete-OOF requirements. TabArena bagged candidates are explicitly quarantined, with the base-learner lead distinct from `exact_vixana_learner`. Unsupported/surrogate/framework-only sources are described in the audit rather than silently admitted. No final training-source count can be certified before Antigravity resolves the listed gates.

Antigravity should first test one candidate from each prioritized source end-to-end, including license and exact configuration reconstruction. If that fails structurally, stop expanding that source and record why. Once the source is usable, select across dataset families/configuration neighborhoods, not the first 1,000 rows. Resolve the standalone Ridge and regression HistGB gaps explicitly. The observed large inventories make acquisition plausible; this audit does not demonstrate that 800 exact external anchors exist within the current narrow registry.

## E. Machine-readable handoff and acceptance checks

- `source_manifest.json`: requested record keys, source-specific measured fields, reasons and nulls; no fabricated feedback or Vixana scores.
- `MANIFEST_SUMMARY.md`: actual record counts and representative IDs, generated from that JSON.
- `source_artifacts.json`: available raw-artifact URLs/hashes and provenance indexes for reproducible acquisition.
- `local_contract_snapshot.json`: file hashes of the dirty worktree contracts inspected, without altering them.
- The three detailed audit/literature appendices linked above.

No framework installation, AutoGluon execution, model inference, fine-tuning, corpus generation or GPU access was required. Public metadata and small-to-moderate result/config artifacts were fetched read-only; large HPO archives and raw prediction matrices were not downloaded. Research caches are temporary; durable URLs, commit IDs and hashes are in this handoff. ECC's deep-research workflow was used with built-in web search and bounded HTTP reads because its suggested Exa/Firecrawl tools were not configured. [ECC skill](../../../../.codex/plugins/cache/ecc/ecc/2.2.2/skills/deep-research/SKILL.md)

Before any later training request, require: rights resolved for admitted records; exact learner/config identity; actual preprocessing compatibility; authentic parser/validator feedback; complete-OOF evidence where claimed; dataset-family split isolation; no forbidden prompt/target fields; exact deployment prompt contract; and independent manifest-count/hash validation. Evaluate validity and repair separately from paired unseen-task modeling utility under fixed search budgets. Start with the base model and nested 250/500/1,000-example comparisons, then correction-mixture ablations; use validation groups for choices and final groups once. These are proposed future experiments, not launched jobs. [Full literature and experiment rationale](LITERATURE_AND_EVALUATION.md)
