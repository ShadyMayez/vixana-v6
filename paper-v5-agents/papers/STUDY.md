# LLM agents for AutoML and data science, and multi-agent failures: what the papers claim and how they are built

Written 2026-12-01 for the paper in `paper-v5-agents/`. The PDFs are in `pdf/` and their text extracts in `txt/`; both
are git-ignored (the papers are their authors' work). Every paper was fetched from arXiv by identifier, and its title,
first author and date were checked against the arXiv API record (`arxiv_meta.xml`, `meta2.xml`) before it was read.
Venues are given only where the fetched PDF prints them; otherwise the paper is cited as an arXiv preprint. The AutoML
systems and benchmarks cited in the V6 paper (AutoGluon-Tabular, Auto-sklearn, FLAML, H2O, LightAutoML, AMLB, TabArena
and others) are studied in `paper/automl-papers/STUDY.md` and are reused from `paper/refs/references.bib`.

## 1. The papers

### LLM agents that build ML pipelines

| arXiv | Paper | Venue (as printed) | Backbone and hardware | Evaluation | Headline claim | Numbers we use |
|---|---|---|---|---|---|---|
| 2410.02958 | AutoML-Agent (Trirat, Jeong, Hwang) | ICML 2025 | GPT-4o for all agents; Mixtral-8x7B planner | 14 datasets, 7 task types, 5 runs; success rate and normalised score | Higher success rate than DS-Agent, GPT-3.5/4 and an AutoGluon baseline | Constraint-aware average success rate 87.1%; about 525 s and 0.30 USD per run with GPT-4o (Sec. 4) |
| 2502.13138 | AIDE (Jiang et al.) | arXiv | o1-preview, GPT-4o, Claude 3.5, Llama 3.1 405B | Kaggle, MLE-bench, RE-Bench | Tree search over code beats other scaffolds | MLE-bench valid submissions: o1-preview 82.8%, GPT-4o 54.9%, Llama 3.1 405B 27.3% (its Table 3, from MLE-bench) |
| 2402.17453 | DS-Agent (Guo et al.) | ICML 2024 | GPT-4, GPT-3.5, Mixtral-8x7B | 12 development and 18 deployment tasks | Case-based reasoning over Kaggle insights | one-pass rate of Mixtral-8x7B raised "from a mere 6% to 31%" (deployment stage); 1.60 USD per GPT-4 run |
| 2402.18679 | Data Interpreter (Hong et al.) | arXiv | GPT-4o and others | ML-Benchmark (8 Kaggle sets) and others | Hierarchical graph planning | Comprehensive score 0.95 vs AutoGen 0.86 |
| 2410.20424 | AutoKaggle (Li et al.) | arXiv | GPT-4o, o1-mini | 8 Kaggle tasks | Phase-based multi-agent workflow with unit tests | Valid submission rate 0.85 (abstract); AIDE with GPT-4o 0.58 in its Table 1 |
| 2410.17238 | SELA (Chi et al.) | arXiv preprint | DeepSeek V2.5 | 20 tabular datasets, 3 runs (AutoGluon once) | MCTS over pipeline stages | AutoGluon at default settings: average rank 4.4 against SELA's 4.8, normalised score 53.2 vs 53.3; AIDE 47.1, Data Interpreter 47.4 (its Table 2) |
| 2505.13941 | MLZero (Fang et al.) | arXiv preprint | Claude 3.7 Sonnet; also Llama 3.1 8B | MLE-bench Lite; 25-task multimodal benchmark, 3 runs | Multi-agent system that writes AutoGluon code | Success 92.0% with Claude 3.7; 45.3% with Llama 3.1 8B (Sec. 5) |
| 2411.03562 | Agent K (Grosnit et al.) | arXiv | proprietary/large models | 81 Kaggle competitions | Experiential-learning agent at Kaggle-Master level | Elo-MMR 1694; medal-level results |
| 2305.03403 | CAAFE (Hollmann, Müller, Hutter) | NeurIPS 2023 | GPT-4, GPT-3.5 | 14 tabular datasets with TabPFN | LLM writes feature code from the dataset description | Mean ROC AUC 0.798 to 0.822, improved on 11 of 14 |

### Benchmarks of ML agents

| arXiv | Paper | Venue | Setting | Finding we use |
|---|---|---|---|---|
| 2410.07095 | MLE-bench (Chan et al.) | ICLR 2025 | 75 Kaggle competitions; 24 h per attempt; 36 vCPUs, 440 GB RAM, one 24 GB A10; 3 seeds | Best setup (o1-preview with AIDE) reaches a medal on 16.9%; "All agents often failed to create valid submissions"; full run is 1,800 GPU hours |
| 2310.03302 | MLAgentBench (Huang et al.) | arXiv | 13 ML experimentation tasks | Best agent (Claude v3 Opus) 37.5% average success; some tasks 0 to 25% |
| 2409.07703 | DSBench (Jing et al.) | ICLR 2025 | 466 analysis and 74 modelling tasks | Best agent solves 34.12% of analysis tasks; 34.74% relative performance gap on modelling |

### Why multi-agent systems fail, and how agents are evaluated

| arXiv | Paper | Venue | Finding we use |
|---|---|---|---|
| 2503.13657 | MAST (Cemri et al.) | NeurIPS 2025 D&B | 1,600+ traces from 7 MAS frameworks; failure rates 41% to 86.7%; 14 failure modes in 3 groups (system design, inter-agent misalignment, task verification); gains over single agents or best-of-N "often minimal" |
| 2407.01502 | AI Agents That Matter (Kapoor et al.) | arXiv | Accuracy-only evaluation makes agents "needlessly complex and costly"; simple baselines match complex agents at lower cost; evaluations must be cost-controlled and need proper holdouts |
| 2507.02825 | Agentic Benchmark Checklist (Zhu et al.) | arXiv | Benchmark setup or reward flaws mis-estimate agent performance by up to 100% relative; e.g. a benchmark that counts empty responses as success |
| 2407.01489 | Agentless (Xia et al.) | arXiv (FSE) | A fixed three-phase pipeline without agent control resolved 32.00% of SWE-bench Lite at 0.70 USD, above open-source agents |
| 2311.17371 | Should we be going MAD? (Smit et al.) | ICML 2024 | Multi-agent debate does not reliably beat self-consistency or ensembling of reasoning paths, and is sensitive to its hyperparameters |
| 2310.01798 | LLMs Cannot Self-Correct Reasoning Yet (Huang et al.) | ICLR 2024 | Without external feedback, self-correction does not help and can degrade results; compare at equal inference cost |
| 2402.05120 | More Agents Is All You Need (Li et al.) | TMLR 10/2024 | Counter-evidence: sampling and voting over many agents raises accuracy with ensemble size (Llama2-13B at 15 samples matches Llama2-70B on GSM8K) |
| 2306.08107 | AutoML in the Age of LLMs (Tornede et al.) | arXiv | Survey of the opportunities and risks of combining AutoML and LLMs |

### Cost, small models and reasoning length

| arXiv | Paper | Venue | Finding we use |
|---|---|---|---|
| 2311.16863 | Power Hungry Processing (Luccioni, Jernite, Strubell) | FAccT 2024 | Multi-purpose generative models are orders of magnitude more expensive at inference than task-specific systems |
| 2506.02153 | Small Language Models are the Future of Agentic AI (Belcak et al.) | arXiv | Position: a 7B model is 10 to 30 times cheaper to serve than a 70 to 175B model, and is enough for many agent calls |
| 2412.21187 | Overthinking of o1-like LLMs (Chen et al.) | arXiv | Reasoning models spend excessive tokens on easy problems |
| 2505.09388 | Qwen3 Technical Report | arXiv | Thinking and non-thinking modes in one model, with a thinking budget; the local model family we run |

## 2. How these papers are built

1. **The agent papers report success rates before accuracy.** AutoML-Agent, DS-Agent, AutoKaggle, MLZero and the
   benchmarks all have a first table of "made / valid submission" or "success rate". Accuracy is then reported on the
   runs that succeeded. For our paper this means failure accounting is a first-class result, not a footnote, and a
   failed run must be scored (we keep the V6 rule: the other system's score worsened by 10%).
2. **Backbones are frontier API models on server hardware.** GPT-4o, o1-preview, Claude 3.5/3.7 and DeepSeek V2.5
   carry the results; MLE-bench gives each attempt 24 h, 36 vCPUs, 440 GB RAM and a 24 GB GPU. Where a small or open
   model is tried, results drop sharply (MLZero 92.0% to 45.3% with an 8B model; DS-Agent's Mixtral at 6% before its
   case base; Llama 3.1 405B at 27.3% valid submissions in MLE-bench). No paper we read evaluates a multi-agent AutoML
   system with a ~4B model on a 4 GB consumer GPU, which is the setting of Vixana V5.
3. **Comparisons with classical AutoML are few, loosely budgeted and mixed.** SELA runs AutoGluon once at default settings
   against three LLM-agent runs per dataset: AutoGluon is ahead on average rank (4.4 vs 4.8), SELA on best rank and
   normalised score and on 13 of 20 datasets; AutoML-Agent reports outperforming an AutoGluon baseline under its own
   success-rate scoring. None registers the
   comparison, fixes equal wall-time budgets on the same machine, or counts memory.
4. **Cost is reported as API dollars, not as wall time, memory or energy on the user's machine.** AutoML-Agent
   (0.30 USD, 525 s), DS-Agent (1.60 USD), SELA (0.01 to 0.07 USD), Agentless (0.70 USD). For a local system the
   relevant costs are wall time, peak memory, GPU memory and LLM time, which we measure per run.
5. **The critiques ask for exactly the controls our process has.** Kapoor et al. ask for cost-controlled evaluation,
   proper holdouts and simple baselines; Zhu et al. show that reward and setup flaws inflate agent scores; MAST shows
   that failures come from system design and verification. Our registration fixes budget, machine, folds, scorer and
   failure rule before any run, uses an agents-off arm of the same pipeline as the simple baseline, and records LLM
   call provenance (the liveness measure of the owner's earlier case study).
6. **Structure to follow** (with the V6 paper as the template): abstract with the registered result; introduction
   with what the field does (LLM agents for AutoML), the gap (no registered, budget-matched, same-machine test of a
   local multi-agent system against a statistical one), what we did and the contributions; literature review in the
   three groups above plus classical AutoML; the two architectures; experimental analysis with setting,
   reproducibility, results, failure analysis and limitations; conclusions and outlook.

## 3. What the literature does not settle, and our paper must not claim

- Agents with frontier models on large hardware do reach strong results on some benchmarks (AIDE, Agent K, MLZero);
  our evidence is about a local ~4B model on a laptop and must be worded for that setting only.
- "More agents" can help when the agents are independent samples that are voted (Li et al.); our V5 agents are
  role-specialised and sequential, so this result is not contradicted by ours.
- CAAFE shows an LLM can add useful features on some tables; our test is of a whole multi-agent AutoML pipeline, not
  of LLM feature engineering as such.
