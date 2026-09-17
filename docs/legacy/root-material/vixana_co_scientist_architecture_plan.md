# Vixana Co-Scientist Architecture Plan

## Executive Summary

This report rebuilds the earlier architecture plan using **Vixana only**. The goal is to adapt the Co-Scientist architecture from the uploaded Nature paper into Vixana as a local-first, machine-learning engineering intelligence system. The Co-Scientist paper is important because it does not describe a normal chatbot or a simple research summarizer. It describes a structured thinking system: a supervisor, specialized agents, asynchronous task execution, persistent context memory, hypothesis tournaments, reflection, ranking, evolution, and meta-review. Vixana should use the same pattern, but the unit of reasoning should not be biomedical research hypotheses. The unit of reasoning should be **machine-learning hypotheses**.

A Vixana hypothesis is not just a model choice. It is a full, testable plan:

```text
hypothesis = data interpretation + validation design + preprocessing + feature engineering + encoding + model family + hyperparameter search + metric strategy + export/trust criteria
```

The old Vixana architecture behaves too much like a linear AutoML loop. It profiles the data, chooses feature processing, tries models, evaluates, and stops. That is not enough. Co-Scientist shows a better pattern: generate many hypotheses, criticize them, rank them through tournaments, evolve the best ones, preserve memory, and use meta-review to improve future agent behavior. For Vixana, this means replacing the old “try another model” loop with a **scientific AutoML reasoning loop**.

The final target is:

> Vixana should behave like a senior machine-learning engineer who can inspect an unfamiliar dataset, form multiple hypotheses about what signal exists, test those hypotheses safely, learn from score jumps, reject weak ideas, deepen promising directions, and explain the final model.

This report provides the new Vixana architecture, agent design, hypothesis lifecycle, scoring system, tournament system, memory system, implementation plan, schemas, UI integration, and Codex implementation guidance.

---

## 1. What the Co-Scientist Paper Actually Teaches Vixana

The Co-Scientist system is valuable for Vixana because it solves a similar class of problem: open-ended search under uncertainty. In science, the search object is a research hypothesis. In Vixana, the search object is an ML pipeline. Both require exploration, critique, ranking, improvement, and validation.

The paper introduces a multi-agent AI system for structured scientific thinking and hypothesis generation. It uses agents that continuously generate, critique, and refine hypotheses while scaling test-time compute. The architecture includes a Supervisor agent, a task execution framework, specialized agents, and context memory. The specialized agents include Generation, Reflection, Ranking, Proximity, Evolution, and Meta-review. These are the core pieces Vixana should adopt.

The critical idea is that intelligence does not come from one perfect agent making one perfect answer. It comes from **many structured attempts** plus **feedback loops**. Co-Scientist improves by spending more test-time compute on generating, debating, ranking, and evolving hypotheses. Vixana can do the same with ML pipelines.

For Vixana, the lesson is:

1. A model pipeline is a hypothesis.
2. A feature engineering plan is a hypothesis.
3. A validation strategy is a hypothesis.
4. A preprocessing strategy is a hypothesis.
5. A metric/threshold strategy is a hypothesis.
6. A custom neural architecture is a hypothesis.
7. Every hypothesis must be reviewed, ranked, tested, and evolved.

The current Vixana system should therefore be upgraded into a **Vixana Co-Scientist Engine**.

---

## 2. The Core Translation: From Scientific Hypotheses to ML Hypotheses

Co-Scientist tries to discover new scientific knowledge. Vixana tries to discover the best model-building path for a dataset. The architecture can be translated directly:

| Co-Scientist Concept | Vixana Equivalent | Meaning in Vixana |
|---|---|---|
| Research goal | ML objective | “Predict this target with 95% accuracy” |
| Scientific hypothesis | Pipeline hypothesis | A full plan for data processing, features, model, metric, and validation |
| Literature search | ML knowledge/search | Search docs, papers, Kaggle patterns, repos, Vixana KB |
| Experimental protocol | Training/evaluation protocol | CV split, leakage rules, metrics, holdout, threshold tuning |
| Lab validation | Validation/testing | Cross-validation, holdout, stress test, trust report |
| Novelty review | Non-redundancy review | Avoid repeating same failed pipeline under a different name |
| Scientific debate | Pipeline debate | Compare two pipelines and defend why one should generalize better |
| Elo tournament | Pipeline tournament | Rank pipelines by validation score, reliability, novelty, and trust |
| Evolution | Pipeline refinement | Combine best ideas and mutate weak parts |
| Meta-review | Meta-learning feedback | Extract patterns from wins/losses and update future search |

The most important change is this: Vixana should stop thinking in terms of “model selection” and start thinking in terms of **hypothesis selection**.

A good Vixana hypothesis should be written like this:

```json
{
  "hypothesis_id": "H-042",
  "claim": "School is high-cardinality and likely contains signal; frequency encoding plus position-normalized athletic features should improve generalization.",
  "data_interpretation": {
    "signal_source": ["School", "Position", "combine metrics", "missingness"],
    "risk": ["high-cardinality overfit", "ID leakage", "target noise"]
  },
  "pipeline_plan": {
    "validation": "StratifiedGroupKFold if entity group exists; otherwise stratified CV",
    "preprocessing": ["drop id-like columns", "missing indicators", "median imputation"],
    "feature_engineering": ["BMI", "speed_score", "explosion_score", "position z-scores"],
    "encoding": ["frequency encode School", "one-hot low cardinality Position_Type"],
    "model": "CatBoostClassifier or HistGradientBoosting fallback",
    "metric": "accuracy with threshold tuning"
  },
  "expected_signal": "improved accuracy and subgroup recall for underrepresented positions",
  "rejection_criteria": "no validation improvement after ablation or signs of leakage"
}
```

---

## 3. New Vixana Agent Architecture

The new architecture should be called:

```text
Vixana Co-Scientist Engine
```

It contains one supervisor and several specialist agents. The agents should be model-agnostic and local-first. The brain can be Qwen, DeepSeek, or any future local model, but the architecture should not depend on one model.

### 3.1 Vixana Supervisor Agent

The Supervisor is the central orchestrator. It does not directly design every model. It assigns work, monitors progress, allocates compute, and decides when to generate, evaluate, rank, evolve, or stop.

Responsibilities:

- Parse the user’s ML objective.
- Convert the objective into a run configuration.
- Create the task queue.
- Decide which agents run next.
- Track current best score vs target.
- Track compute budget.
- Trigger tournament rounds.
- Trigger plateau escalation.
- Trigger custom model lab.
- Write state into persistent memory.
- Prevent false success when target is not met.

The Supervisor should maintain these run states:

```text
INITIALIZING
DATA_UNDERSTANDING
HYPOTHESIS_GENERATION
HYPOTHESIS_REVIEW
TOURNAMENT_RANKING
PIPELINE_EVOLUTION
TRAINING
EVALUATION
PLATEAU_ESCAPE
CUSTOM_MODEL_LAB
TARGET_MET
TARGET_NOT_MET
TRUST_BLOCKED
EXPORT_READY
```

### 3.2 Data Understanding Agent

This is the first scientific observer. It should inspect the raw dataset before preprocessing. It should not jump directly into standard transformations.

Responsibilities:

- Infer task type.
- Inspect target behavior.
- Detect ID-like columns.
- Detect time columns.
- Detect grouped/entity structure.
- Detect missingness patterns.
- Detect high-cardinality categorical columns.
- Detect text-like columns.
- Detect numeric distributions.
- Detect leakage risks.
- Detect whether the target seems too hard, noisy, or corrupted.
- Produce structured clues.

Output:

```json
{
  "task_type": "classification",
  "target_behavior": {},
  "data_pathologies": [],
  "signal_candidates": [],
  "leakage_risks": [],
  "time_series_profile": {},
  "recommended_validation": "stratified_cv",
  "search_needed": true
}
```

### 3.3 Generation Agent: ML Hypothesis Generator

This agent creates candidate ML hypotheses. It should not create only model names. It should create full pipeline plans.

Generation strategies:

1. Knowledge-base-driven generation.
2. Similar-run memory generation.
3. Search-grounded generation.
4. Debate-based generation.
5. Assumption-driven generation.
6. Clue-driven generation.
7. Out-of-box generation.

Example hypotheses:

- “The target may be dominated by position-specific relationships; use position-normalized features.”
- “School is high-cardinality; naive one-hot is weak; test frequency encoding and CatBoost native categoricals.”
- “Missing combine metrics may encode player participation or quality; add missingness indicators and missing-count features.”
- “A high target accuracy may require calibrated threshold tuning rather than default 0.5 classification.”

### 3.4 Reflection Agent: ML Peer Reviewer

This agent reviews each generated hypothesis before expensive training.

It should ask:

- Is this hypothesis plausible for the dataset?
- Does it violate leakage rules?
- Does it match the target metric?
- Does it require unavailable libraries?
- Is validation safe?
- Is this just repeating a failed idea?
- Is this likely to overfit?
- What would prove or reject it?

The Reflection Agent should output:

```json
{
  "hypothesis_id": "H-042",
  "review_status": "pass | revise | reject",
  "strengths": [],
  "risks": [],
  "required_fixes": [],
  "validation_requirements": [],
  "estimated_priority": 0.0
}
```

### 3.5 Ranking Agent: Pipeline Tournament Engine

This is the most important replacement for the old Vixana ranking logic.

The Ranking Agent should not simply sort by raw validation score. It should run pairwise comparisons between hypotheses and update an Elo-like rating.

Ranking criteria:

- Validation score.
- Trustworthiness.
- Leakage risk.
- Reproducibility.
- Simplicity.
- Novelty compared with previous attempts.
- Improvement over baseline.
- Improvement over user benchmark.
- Cost/latency.
- Export portability.

Pairwise debate example:

```text
Hypothesis A: Frequency encoding + HistGradientBoosting.
Hypothesis B: CatBoost native categoricals + missing indicators.

Debate question:
Which hypothesis is more likely to generalize on unseen data, given high-cardinality School and material missingness?
```

The winner receives an Elo update. The tournament should produce:

```json
{
  "leaderboard": [
    {"hypothesis_id": "H-042", "elo": 1530, "score": 0.846, "trust": "candidate"}
  ],
  "debate_summaries": [],
  "ranking_confidence": 0.74
}
```

### 3.6 Proximity Agent: Hypothesis Diversity and Deduplication

The Proximity Agent prevents Vixana from trying the same idea again and again.

It builds a graph of hypotheses based on similarity:

- Same model family.
- Same encoding strategy.
- Same feature family.
- Same validation strategy.
- Same failure pattern.
- Same clue source.

It should cluster hypotheses into regions of the search space:

```text
Cluster A: tree models + frequency encoding
Cluster B: CatBoost native categorical
Cluster C: linear models + target encoding
Cluster D: neural embeddings
Cluster E: time-aware representation
```

If Vixana is stuck, the Proximity Agent should identify unexplored clusters.

### 3.7 Evolution Agent: Hypothesis Improvement Engine

The Evolution Agent creates improved hypotheses from the best current ones.

Evolution strategies:

- Combine two strong hypotheses.
- Replace a weak component in a strong hypothesis.
- Deepen a clue direction.
- Simplify an over-complex pipeline.
- Add missing validation safeguards.
- Add feature family ablation.
- Add calibration or threshold optimization.
- Add ensemble layer if model errors are complementary.
- Translate a classical clue into a neural architecture clue.

Important principle:

> The Evolution Agent should generate a new hypothesis, not overwrite the old one.

This protects good hypotheses from being damaged by bad edits.

### 3.8 Meta-Review Agent: Learning Without Fine-Tuning

The Meta-Review Agent is how Vixana learns during the run without retraining the LLM.

It reads:

- Agent reviews.
- Tournament debates.
- Failed hypotheses.
- Winning hypotheses.
- Score deltas.
- Clue ledger.
- Search results.
- Error analysis.

Then it writes feedback that updates future agent behavior:

```text
Meta-review feedback:
Frequency encoding consistently improves high-cardinality categorical features.
Missingness indicators improved recall for the minority class.
CatBoost was recommended but unavailable; use dependency guard before future ranking.
Avoid default one-hot on School.
Prioritize threshold tuning after probability models.
```

This feedback should be appended to the Generation, Reflection, Ranking, and Evolution prompts in later iterations.

### 3.9 Tool and Research Agent

The Tool and Research Agent should search external sources only using privacy-safe abstract queries. It should not leak raw user data.

Good query:

```text
high-cardinality categorical classification encoding strategies tabular data
```

Bad query:

```text
predict Drafted column from uploaded private train.csv with these exact rows
```

The Research Agent should convert sources into method cards and actionable experiments, not just links.

### 3.10 Custom Model Architect Agent

This agent activates only when standard approaches plateau and there are enough clues to design a custom architecture.

It should use the clue map:

- If high-cardinality encoding works, try categorical embeddings.
- If missingness indicators work, add a missingness branch.
- If group-normalized features work, add group-conditioned layers.
- If time features work, add temporal modules.
- If linear features work but interactions fail, add cross layers or wide-and-deep.

Possible architectures:

- Residual MLP.
- Wide and Deep.
- TabTransformer-style model.
- FT-Transformer-style model.
- DeepFM-style model.
- Multi-tower tabular neural network.
- Time-aware hybrid model.
- Categorical embedding + numeric tower.

---

## 4. Vixana Hypothesis Lifecycle

The new Vixana system should treat every ML plan like a scientific hypothesis.

### 4.1 Hypothesis birth

A hypothesis is created by the Generation Agent from one or more sources:

- Dataset clues.
- Knowledge-base methods.
- User feedback.
- External research.
- Similar historical runs.
- Failed hypothesis lessons.
- Strong score-jump clues.

### 4.2 Hypothesis review

The Reflection Agent reviews it and may reject it before training if it is unsafe, redundant, impossible, or likely leakage.

### 4.3 Hypothesis testing

If it passes review, the Training/Evaluation system tests it under a safe validation policy.

### 4.4 Hypothesis ranking

The Ranking Agent compares it with other hypotheses using an Elo tournament.

### 4.5 Hypothesis evolution

The Evolution Agent creates new hypotheses from winners and useful failures.

### 4.6 Hypothesis retirement

A hypothesis is retired when:

- It fails repeatedly.
- It is dominated by a simpler hypothesis.
- It is too expensive for too little gain.
- It violates trust rules.
- It only works under unsafe validation.

---

## 5. New Scoring System

Vixana should not rank hypotheses only by score. A model with high validation score but leakage risk should lose to a slightly lower but trustworthy model.

Use a composite tournament score:

```text
quality_score = metric_score
              + improvement_bonus
              + clue_bonus
              + novelty_bonus
              - leakage_penalty
              - overfit_penalty
              - complexity_penalty
              - portability_penalty
              - validation_risk_penalty
```

Suggested components:

| Component | Meaning |
|---|---|
| metric_score | Main validation metric, such as accuracy or F1 |
| improvement_bonus | Delta over previous best |
| clue_bonus | Does it deepen a proven clue? |
| novelty_bonus | Does it explore a new region? |
| leakage_penalty | ID/time/target leakage risk |
| overfit_penalty | High train score but weak validation |
| complexity_penalty | Too complex for small gain |
| portability_penalty | Hard to export or reproduce |
| validation_risk_penalty | Weak split or unsafe target encoding |

---

## 6. Clue Ledger as the Vixana Scientific Notebook

The clue ledger is the bridge between Co-Scientist’s research memory and Vixana’s ML engineering process.

Every experiment must record:

```json
{
  "experiment_id": "E-128",
  "hypothesis_id": "H-042",
  "change": "added missingness indicators",
  "previous_score": 0.812,
  "new_score": 0.838,
  "delta": 0.026,
  "delta_level": "useful",
  "interpretation": "missingness carries predictive signal",
  "follow_up": [
    "test missing count per row",
    "test native NaN model",
    "test missingness by position interaction"
  ]
}
```

Delta levels:

| Delta | Meaning | Required Vixana behavior |
|---|---|---|
| < -0.005 | negative | Avoid unless there is a reason |
| -0.005 to 0.003 | neutral | Do not repeat blindly |
| 0.003 to 0.01 | small | Keep as weak clue |
| 0.01 to 0.03 | useful | Generate follow-ups |
| 0.03 to 0.07 | strong | Increase budget in this direction |
| >= 0.07 | breakthrough | Temporarily prioritize this direction |

This makes Vixana curious. It does not just try more models. It asks:

> What did the last improvement teach me?

---

## 7. Vixana Tournament Design

The tournament system should have two layers.

### 7.1 Fast tournament

Used for cheap early tests.

- Short HPO.
- Small CV folds or validation split.
- Quick feature ablation.
- Estimates which hypotheses deserve more budget.

### 7.2 Deep tournament

Used for finalists.

- Strong CV.
- Full HPO.
- Calibration.
- Threshold tuning.
- Error forensics.
- Trust checks.
- Export validation.

The tournament should include both score and debate.

Example match:

```json
{
  "match_id": "M-055",
  "hypothesis_a": "H-042",
  "hypothesis_b": "H-051",
  "metric_a": 0.846,
  "metric_b": 0.839,
  "trust_a": "safe",
  "trust_b": "warning_high_cardinality",
  "debate_winner": "H-042",
  "reason": "H-042 achieved better score with lower leakage risk and clearer ablation support."
}
```

---

## 8. Vixana Search and Research Layer

The search layer should not be a generic web-search add-on. It should support the Generation, Reflection, Evolution, and Meta-Review agents.

### Search purposes

1. Find methods for a detected data pattern.
2. Check if a hypothesis is known or flawed.
3. Discover domain-specific feature engineering.
4. Find model families suited to the task.
5. Find preprocessing strategies for specific pathologies.
6. Find public benchmark approaches.
7. Find alternative libraries when a recommended model is unavailable.

### Search output format

```json
{
  "query": "high cardinality categorical classification target encoding leakage safe",
  "useful_sources": [],
  "rejected_sources": [],
  "method_cards_created": [],
  "new_hypotheses": [],
  "confidence": 0.0
}
```

Search should be judged by whether it creates better experiments, not by how many links it returns.

---

## 9. Implementation Architecture

Recommended backend structure:

```text
backend/
  agents/
    vixana_supervisor.py
    data_understanding_agent.py
    ml_hypothesis_generation_agent.py
    ml_reflection_agent.py
    ml_ranking_tournament_agent.py
    ml_proximity_agent.py
    ml_evolution_agent.py
    ml_meta_review_agent.py
    ml_research_agent.py
    custom_model_architect_agent.py
  hypotheses/
    hypothesis_schema.py
    hypothesis_store.py
    hypothesis_tournament.py
    hypothesis_similarity.py
    hypothesis_evolution.py
  memory/
    context_memory.py
    clue_ledger.py
    run_memory.py
    meta_feedback_store.py
  knowledge_base/
    kb_runtime.py
    kb_retriever.py
    method_cards/
  evaluation/
    safe_validation_policy.py
    metric_alignment.py
    threshold_optimizer.py
    calibration.py
    error_forensics.py
  orchestration/
    async_task_queue.py
    supervisor_scheduler.py
    resource_allocator.py
  reports/
    vixana_scientific_run_report.py
    knowledge_trace_report.py
    tournament_report.py
```

---

## 10. Database Tables

Use SQLite or DuckDB for local persistent memory.

### hypotheses table

```sql
CREATE TABLE hypotheses (
  hypothesis_id TEXT PRIMARY KEY,
  run_id TEXT,
  parent_ids TEXT,
  claim TEXT,
  pipeline_json TEXT,
  status TEXT,
  elo REAL,
  best_score REAL,
  trust_status TEXT,
  created_by_agent TEXT,
  created_at TEXT
);
```

### experiments table

```sql
CREATE TABLE experiments (
  experiment_id TEXT PRIMARY KEY,
  hypothesis_id TEXT,
  run_id TEXT,
  metric_name TEXT,
  metric_value REAL,
  validation_strategy TEXT,
  train_score REAL,
  validation_score REAL,
  score_delta REAL,
  artifact_path TEXT,
  notes TEXT
);
```

### clue_ledger table

```sql
CREATE TABLE clue_ledger (
  clue_id TEXT PRIMARY KEY,
  run_id TEXT,
  source_experiment_id TEXT,
  clue_type TEXT,
  description TEXT,
  delta REAL,
  confidence REAL,
  follow_up_json TEXT,
  status TEXT
);
```

### tournament_matches table

```sql
CREATE TABLE tournament_matches (
  match_id TEXT PRIMARY KEY,
  run_id TEXT,
  hypothesis_a TEXT,
  hypothesis_b TEXT,
  winner TEXT,
  decision_reason TEXT,
  elo_before_json TEXT,
  elo_after_json TEXT,
  created_at TEXT
);
```

---

## 11. New Vixana Run Loop

The new run loop should be:

```text
1. User uploads dataset and target.
2. Supervisor creates run configuration.
3. Data Understanding Agent observes raw dataset.
4. Knowledge Base retrieves relevant method cards.
5. Generation Agent creates initial ML hypotheses.
6. Reflection Agent reviews and filters hypotheses.
7. Evaluation Agent runs quick tests.
8. Ranking Agent updates tournament leaderboard.
9. Proximity Agent checks diversity and redundancy.
10. Evolution Agent creates refined hypotheses.
11. Meta-Review Agent writes feedback into memory.
12. Supervisor reallocates compute based on progress.
13. Repeat until target met, budget exhausted, or trust blocked.
14. Finalist hypotheses enter deep tournament.
15. Best safe model is exported with report.
```

This is the key difference from the old design: Vixana should loop through **hypothesis evolution**, not merely model training.

---

## 12. Plateau Handling Under the Co-Scientist Architecture

When Vixana is stuck below target, the Supervisor should not just call the run complete. It should activate deeper reasoning.

### Stage 1: Normal search

- Data understanding.
- Initial hypotheses.
- Fast tournament.

### Stage 2: Stuck sign

Triggered when:

- Three serious attempts fail.
- Improvement is below threshold.
- Best score is far below target.
- User benchmark is not beaten.

Actions:

- Activate ClueHunter.
- Activate EncodingStrategist.
- Activate MetricStrategist.
- Activate ValidationSkeptic.
- Query knowledge base.
- Generate new representation hypotheses.

### Stage 3: Swarm escalation

Triggered when Stage 2 fails.

Actions:

- Run ErrorForensics.
- Run AblationScientist.
- Run DataQualityInvestigator.
- Run ExternalResearchAgent.
- Generate broader hypothesis space.

### Stage 4: Custom model lab

Triggered when standard models cannot exploit the discovered signal.

Actions:

- Build custom neural architecture from clues.
- Test categorical embeddings.
- Test numeric tower.
- Test missingness tower.
- Test time-aware tower if needed.
- Compare against best classical model.

---

## 13. UI Changes for Vixana

The UI should expose the Co-Scientist-style reasoning process.

### Required UI panels

1. **Hypothesis Tournament**
   - Leaderboard.
   - Elo rating.
   - Current best pipeline.
   - Why it is winning.

2. **Agent Activity**
   - Generation.
   - Reflection.
   - Ranking.
   - Proximity.
   - Evolution.
   - Meta-review.

3. **Clue Ledger**
   - What improved accuracy.
   - What direction Vixana is deepening.

4. **Knowledge Used**
   - Which method cards were retrieved.
   - Which sources influenced experiments.

5. **Target State**
   - Target met.
   - Target not met.
   - Major gap.
   - Plateau escape active.

6. **Trust Status**
   - Safe.
   - Experimental.
   - Blocked.
   - Export ready.

The UI should not say “Run completed successfully” if target is not met. It should say:

```text
Target not met. Vixana is evolving hypotheses and expanding the search.
```

---

## 14. Codex Implementation Prompt

Use this prompt to ask Codex to implement the new architecture.

```text
You are upgrading Vixana into a Co-Scientist-style machine-learning engineering system.

Do not mention Vixana. The project name is Vixana.

Goal:
Replace the old linear AutoML loop with a multi-agent hypothesis engine inspired by the Co-Scientist architecture. In Vixana, the unit of reasoning is an ML hypothesis: a full pipeline plan containing data interpretation, validation, preprocessing, feature engineering, encoding, model family, hyperparameter strategy, metric strategy, and export/trust requirements.

Implement the Vixana Co-Scientist Engine.

Required agents:
1. VixanaSupervisorAgent
2. DataUnderstandingAgent
3. MLHypothesisGenerationAgent
4. MLReflectionAgent
5. MLRankingTournamentAgent
6. MLProximityAgent
7. MLEvolutionAgent
8. MLMetaReviewAgent
9. MLResearchAgent
10. CustomModelArchitectAgent

Core behavior:
- Generate many candidate ML hypotheses.
- Review hypotheses before training.
- Reject unsafe, redundant, leakage-prone, or impossible hypotheses.
- Evaluate approved hypotheses with leakage-safe validation.
- Rank hypotheses with an Elo-style tournament.
- Use pairwise debates to compare pipelines.
- Use a proximity graph to avoid duplicate search.
- Evolve top hypotheses into improved children.
- Store all hypotheses, reviews, rankings, scores, and clues in persistent context memory.
- Use meta-review feedback to improve future agent prompts.
- Use the knowledge base and external research to generate concrete experiments.
- Follow score-jump clues deeper instead of randomly switching models.
- Escalate to stuck sign, swarm escalation, and custom model lab when target is not met.

Acceptance criteria:
- Vixana treats each pipeline as a hypothesis.
- Vixana has a hypothesis lifecycle: generate, review, test, rank, evolve, retire.
- Vixana uses a tournament leaderboard instead of raw score sorting only.
- Vixana has persistent context memory and a clue ledger.
- Vixana can explain why each hypothesis was created, accepted, rejected, ranked, or evolved.
- Vixana does not say success if target is not met.
- Vixana UI shows the Hypothesis Tournament, Agent Activity, Clue Ledger, Knowledge Used, Target State, and Trust Status.
```

---

## 15. Final Recommendation

Vixana should not copy Co-Scientist blindly. It should translate the architecture into the ML engineering domain.

The final design should be:

```text
Co-Scientist for science:
research goal → hypotheses → review → tournament → evolution → research overview

Vixana for ML engineering:
dataset + target → ML hypotheses → safe evaluation → tournament → evolution → trusted model
```

The most important implementation decision is to make **hypothesis evolution** the center of Vixana. Models are not the center. Feature processing is not the center. The center is the hypothesis: a reasoned claim about how to extract signal from a dataset.

If Vixana gets this architecture right, it will stop behaving like lazy AutoML and start behaving like a real machine-learning engineer: curious, skeptical, experimental, evidence-driven, and capable of improving itself with more compute.
