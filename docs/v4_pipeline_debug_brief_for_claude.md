# V4 Pipeline Debug Brief For Claude

Last updated: 2026-07-10

## Goal

Help debug why Vixana V4 plateaus around `~0.795` on the NFL combine dataset, why it does not appear to re-enter stage 1, and why stage 3 finishes quickly instead of looping intelligently for more accuracy.

This brief is intentionally honest about the current control flow. It is meant to help with architectural diagnosis, not to defend the current behavior.

## Dataset Context

- Primary dataset in discussion: `/home/shady/Vixana/test/nada test/train.csv`
- Shape observed in prior runs: about `2,781` rows after intake repair and `16` raw columns before broader feature engineering.
- Task: binary classification
- Current observed ceiling in V4 runs: roughly `0.79` to `0.80`
- User target: `0.85+`

## Short Reality Summary

The current V4 pipeline is not a multi-stage looping system in the way the UI language suggests.

- Stage 1 is a one-pass reasoning/intake/setup phase.
- Stage 2 is the only real execution loop.
- “Stage 3” in V4 is mostly the judge / awareness / export transition, not a deep advanced retry lab.
- Heavy retries are mostly injected back into the stage-2 experiment queue through escalation, not executed by a distinct stage-3 loop engine.
- There is an explicit evidence-based early stop that can terminate the heavy tail once V4 believes the run has plateaued under trusted CV.

So if the run seems to “not go back to stage 1” and “finish stage 3 too fast,” that is mostly because the current V4 architecture does not really support those two behaviors yet.

## Where The Loop Actually Lives

The main V4 experiment loop is in:

- `backend/brain/v4/v4_pipeline.py`

Relevant section:

- `while round_num < self._loop_round_limit(state):`
- inside Phase 3, around lines `474+`

The actual flow is:

1. Stage 1 reasoning/data intake
2. Baselines
3. Stage 2 experiment queue loop
4. Judge
5. Awareness artifacts / stage-3 planning metadata
6. Finalization

The loop body:

- pops one experiment from `state.experiment_queue`
- runs it
- analyzes the result
- adapts by proposing new experiments
- may trigger escalation if stuck
- may replenish a “goal loop” queue with a few extra templates

This means V4 is a queue-driven experiment loop, not a recursive full-pipeline loop.

## Why It Does Not Go Back To Stage 1

The stage label is derived from current round and is effectively one-way:

- `backend/brain/v4/v4_pipeline.py`
- `_build_selector_profile(...)`

Current logic:

- `selector_profile["stage"] = "stage_1_data_reasoning" if state.current_round == 0 else "stage_2_modeling"`

That means:

- stage 1 only exists before the first experimental round
- once `current_round > 0`, the runtime always reasons as stage 2
- there is no true “return to stage 1 and rebuild the worldview” path

There is some queue replenishment:

- `_maybe_replenish_goal_loop_queue(...)`

But that only adds more templates into the experiment queue. It does not re-run stage-1-style data reasoning, feature-family selection, or task reframing.

## Why Stage 3 Feels Too Fast

In V4, stage 3 is not a real long-running advanced lab loop right now.

At the end of the main loop, V4 does:

- judge best model
- build awareness board
- build team consensus
- build stage-3 action plan metadata
- build coding-agent metadata

Important code:

- `backend/brain/v4/v4_pipeline.py`
- `build_stage3_action_plan(board, consensus)`
- `_awareness_runtime_context(...)`

Critical architectural clue:

- `_awareness_runtime_context(...)` currently emits:
  - `"can_execute_stage3": False`

So V4 is literally telling its awareness layer that stage 3 cannot execute as an active lab.

This means the current stage-3 action plan is mostly descriptive/governance evidence, not an active smarter retry engine.

## Why Heavy Search Stops Early

There is an explicit plateau stop:

- `backend/brain/v4/v4_pipeline.py`
- `_should_stop_for_evidence_plateau(...)`

This can stop the heavy tail when all of the following are roughly true:

- run already reached round `>= 10`
- dataset is not too large
- raw best score is already around `>= 0.79`
- target gap is still `> 0.05`
- trusted HPO/CV evidence is strong enough
- heavy pending families still remain
- on sports-combine data, at least one domain-first branch already proved competitive enough

When triggered, it writes the stop reason:

- `"Stopped the heavy tail after a CV-backed plateau; remaining candidates are unlikely to close the target gap efficiently."`

This is a major reason the system can stop around `0.795` instead of continuing with many more heavy attempts.

## Why Accuracy Stays Around 0.79 To 0.80

There are two separate possibilities and both may be true:

### 1. Architectural ceiling

V4 is currently conservative:

- short goal-loop replenishment
- limited escalation
- evidence plateau stop
- no true stage-3 executor
- no real stage-1 re-entry

This means the search may be ending before richer domain iteration happens.

### 2. Data ceiling

This task may genuinely be hard with combine-only features.

Prior outside reasoning already suggested:

- raw combine measurables alone may naturally top out around `0.80` to `0.82`
- richer scouting / production / injury / tape / recruiting signals may be required for `0.85+`

So even a stronger loop may not hit `0.85` without new features.

## Specific Architectural Gaps

### Gap 1: Stage 1 is not reusable

Current behavior:

- Stage 1 runs once
- there is no mechanism to re-open task framing after plateau
- no second-pass feature-family redesign with knowledge learned from failures

What is missing:

- a “stage-1b” or “re-reasoning” pass after plateau
- re-ranking based on subgroup errors, branch-family performance, and failed hypotheses

### Gap 2: Stage 3 is advisory, not operational

Current behavior:

- stage-3 plan exists as a status artifact
- awareness can describe what should happen
- but execution still lives in stage-2 queue injection

What is missing:

- an actual stage-3 executor loop with budgets, retries, branch memory, and stop rules
- selective actions like:
  - stronger HPO retry
  - position-normalized feature retry
  - subgroup error retry
  - compact ensemble retry
  - physics/math branch retry

### Gap 3: Plateau logic is smarter than the search space

Current behavior:

- plateau stop is fairly disciplined
- but the domain-first follow-up space is still narrow

What is missing:

- a larger NFL-combine-specific hypothesis catalog
- position-grouped validation experiments
- targeted feature family retries based on subgroup misses

### Gap 4: UI language oversells stage boundaries

Current behavior:

- UI labels suggest distinct stages with active deeper work
- V4 actually does most work inside one stage-2 loop

Effect:

- user expects stage 3 to keep thinking/training
- runtime mostly judges and wraps up

## Best Hypotheses For Why V4 Is Not Reaching 0.85

### H1. The architecture currently stops the heavy tail too early for this dataset

Evidence:

- `_should_stop_for_evidence_plateau(...)` stops expensive pending families once trusted CV looks “good enough”
- current best is around the exact stop zone (`~0.79-0.80`)

### H2. There is no true stage-3 retry engine in V4 yet

Evidence:

- `can_execute_stage3` is currently `False`
- stage-3 action plan is built, but not executed as an iterative lab

### H3. Stage 1 cannot learn from stage-2/3 failures because it never re-runs

Evidence:

- stage determination is one-way after round 0
- no “loop back to reasoning” path exists

### H4. Sports-combine domain work exists, but is still too shallow

Evidence:

- physics/math and domain-first branches exist
- but there is still no richer position-specific iterative branch family search after plateau

### H5. The data may truly not support 0.85 without richer features

Evidence:

- prior reasoning from public work suggests combine-only prediction may often land around `0.80`

## Concrete Questions To Answer In The Next Debug Pass

1. Should V4 be allowed to re-enter a reasoning pass after plateau?
2. Should stage 3 become a real executor instead of only a planning/export layer?
3. Is the evidence plateau stop too aggressive for sports-combine datasets?
4. Should combine-domain runs get a larger protected retry budget before plateau stop can fire?
5. Should subgroup-aware and position-aware retries be considered mandatory before stopping?
6. Is `0.85` actually realistic on this dataset without adding non-combine features?

## Recommended Fix Directions

### Direction A: Add stage-1 re-entry

Add a bounded “reason again with evidence” step after plateau:

- summarize best/failed branches
- summarize subgroup error patterns
- summarize which domain families helped
- rerun template selection with that evidence

### Direction B: Make stage 3 executable

Turn stage 3 into a real loop with:

- action budget
- retry budget
- stage-3 memory of attempted actions
- blocked repeated actions
- evidence threshold for each action type

### Direction C: Relax plateau stop for combine domain

For `sports_combine_signals=True`, do not allow heavy-tail stop until:

- at least one position-relative retry completed
- at least one missingness-strategy retry completed
- at least one subgroup-targeted retry completed

### Direction D: Add a smarter domain retry family

Examples:

- position-bucket calibration retry
- position x missingness interaction retry
- subgroup error slice retry
- position-relative composite-only branch
- limited ensemble over trusted domain branches only

## Exact Code Anchors

Main V4 loop:

- `backend/brain/v4/v4_pipeline.py`
- around Phase 3, `while round_num < self._loop_round_limit(state):`

Goal-loop queue replenishment:

- `backend/brain/v4/v4_pipeline.py`
- `_maybe_replenish_goal_loop_queue(...)`

Round-budget extension:

- `backend/brain/v4/v4_pipeline.py`
- `_grant_goal_round_extensions(...)`
- `_maybe_extend_for_pending_safe_moves(...)`

Early heavy-tail stop:

- `backend/brain/v4/v4_pipeline.py`
- `_should_stop_for_evidence_plateau(...)`

Stage label logic:

- `backend/brain/v4/v4_pipeline.py`
- `_build_selector_profile(...)`

Stage-3 planning without execution:

- `backend/brain/v4/v4_pipeline.py`
- `build_stage3_action_plan(board, consensus)`
- `_awareness_runtime_context(...)`

Critical flag showing the gap:

- `_awareness_runtime_context(...)`
- `"can_execute_stage3": False`

## Direct Ask To Claude

Please treat this as a V4 architecture debug task, not a generic ML optimization task.

Focus on:

1. whether V4 currently has a real stage-3 executor
2. whether stage 1 can ever be re-entered after plateau
3. whether `_should_stop_for_evidence_plateau(...)` is too aggressive for the NFL combine dataset
4. what the minimum clean architectural changes are to make V4:
   - loop back more intelligently
   - use stage 3 as a real advanced lab
   - keep deterministic execution authoritative
   - remain bounded and auditable

Please assume:

- V4 stays primary
- LLMs remain advisory
- deterministic execution remains the source of truth
- the user wants more real search depth, not fake UI progress
- the user cares about getting beyond `~0.795` if the data truly allows it
