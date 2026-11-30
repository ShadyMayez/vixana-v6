# v5_agents_v1: a local LLM multi-agent AutoML pipeline against the statistical V6 engines, same machine and budget

RESEARCH_ONLY. Status: DRAFT until the reviewer's ruling is recorded in §12; no counted cell runs before that.
Author: the paper session (`claude/mystifying-herschel-5f8920`). Reviewer: the review session ("Explain how Vixana works
vs AutoGluon"). Owner's standing approval for paper-strengthening runs: 2026-11-22.

## 1. Question

On one laptop (i5-11300H, GTX 1650 4 GB, 16 GB RAM), under the same budget, tables, folds, memory caps and scorer as
the V6 evaluation, how does Vixana V5-Agents, the LLM multi-agent pipeline served by a local ~4B model, compare with
the two statistical V6 engines (G-final, GPU; V5.7.1, CPU) in accuracy, wall time, memory and failures; and what do
its LLM agents add inside the same pipeline?

Names. **V5-Agents** = `backend/brain/v5/v5_pipeline.py` (`V5Pipeline`) with the V4 agents and `OllamaBrain`
(`backend/brain` tree `6554e3e`). **V5-Agents-off** = the same pipeline with `VIXANA_DETERMINISTIC_AGENTS=1`, a switch
already in the code, under which every agent call returns its deterministic fallback without contacting the model.
**G-final** and **V5.7.1** = the frozen V6 engines as evaluated in vs_autogluon_v2.

## 2. Tables, folds, seeds (no new tables)

- The 30 vs_autogluon_v2 tables (S 10, M 10, L 10), folds 0-2, v2's loader, splits and positive-class rule. These
  tables are spent (used in the V6 paper); no new table is drawn. Design tables (corpus_v1 design split) are used only
  for the smoke (§9).
- Seeds: the harness slot-seed rule with the comparator name `VIXANA_AGENTS_V5` (both V5 arms share it).
- 1 h pass: the registered v2 1 h subset (dids 42585, 203, 41972, 48184, 43714, 41187, 42345, 40922, 42821, 43078),
  fold 0 only.

## 3. Systems and configuration

- **V5-Agents**: configured as its own AMLB benchmark driver configured it (`scripts/run_openml_benchmark.py`, the
  per-fold block): benchmark mode, Stage 2 fidelity ladder on, Stage 4 code lab off, `optuna_n_trials` = the
  allocator's base trials per family, `stage2_hpo_max_seconds` = min(15 x trials, max(30, 0.7B)), the driver's P9-c
  confirmation floor computed on the training rows, regression envelope on, timeout policy "benchmark",
  `time_budget_sec` and `deadline_ts` = B from the cell start. If confirmation fails, the best development candidate is
  used, as the driver did. Adapter: `tools/research/agents_v5.py`.
- Differences from the driver, both registered: no 3-hour dataset cap or per-fold reserve (the budget is B), and **no
  rescue**: the driver substituted an "emergency guaranteed fallback" estimator when V5 produced no usable model; here
  such a run has no predictions and fails (§6).
- LLM: Ollama (host service, version and model digests recorded per cell), primary and fallback model `qwen3.5:4b`,
  coder model `qwen2.5-coder:3b-instruct-q4_K_M`. The September 2026 V5 runs used `qwen3:4b-q4_K_M`, which is no longer
  installed; `qwen3.5:4b` is the newest 4B-class model on the machine and fits the 4 GB card. No model is downloaded.
- **V5-Agents-off**: identical except `agents_off` (the switch above). It is the simple baseline that Kapoor et al.
  ask for: the same pipeline, no model calls.
- **G-final, V5.7.1**: not re-run for the comparison; their v2 main-phase receipts (300 s) and v2_budget_3600 receipts
  (1 h) are the reference, paired by task, fold and stratum. The spot check (§5) shows whether they still reproduce.
- Options: `docs/research/v5_agents_v1_options.json` (v2's options verbatim plus the two V5 blocks).

## 4. Harness (as v2, with three registered differences)

Same as vs_autogluon_v2: `final_eval.run_cells`, one cell at a time, prepare in a short-lived subprocess, the child
in a `systemd-run --user --scope` with MemoryMax 6 GiB (S, M) or 8 GiB (L), swap 0, 2 pinned CPUs, wall limit
1,800 s at 300 s (5,400 s at 1 h), memory, disk, GPU-free and power gates, the independent scorer, receipts with the
kill record. Differences:
1. **Network.** The V5 child runs under `pasta` with only loopback port 11434 forwarded to the host Ollama service and
   no other network (checked: Ollama reachable, outside HTTPS unreachable). Other systems keep `unshare --net`.
2. **The LLM server is outside the cell.** Ollama is a host service, so its memory and CPU are not inside the cell's
   cgroup cap or CPU pinning. The adapter samples the service's `memory.current` and the GPU's used memory every 2 s
   and the service's CPU time before and after; these are reported next to the cell's own peak memory. This favours
   V5-Agents (extra memory and unpinned CPU); it is disclosed, not corrected.
3. **Quiet gate.** A cell starts only when the 1-minute load average is at most 2.5 and no compute process holds the
   GPU (another project's job used the card when this study was prepared). Waits are logged.

The V5 arms run on CPUs 0-1 (the GPU-lane CPUs). After each V5 cell the adapter unloads the models (keep_alive 0) so
the next cell's GPU gate sees a free card.

## 5. Order, control spot check, passes

1. **Control spot check** (before any V5 cell): the six fd1b spot cells (per stratum one binary and one
   regression-or-multiclass table, one fold, seed 20261122) re-run for V5.7.1, compared with the v2 main-phase cells.
   Rule: every score within 1e-12 (relative) and the same seed, else stop and report. Three G-final cells (the first
   three spot cells) are re-run as a descriptive check only (GPU results may differ in the last digits); differences
   are reported, not ruled on.
2. **300 s pass**: 30 tables x 3 folds x 2 arms = 180 cells, in a seeded order (seed 20261201): per task and fold the
   two arms in a seeded permutation.
3. **1 h pass**: V5-Agents only, the 10-table subset, fold 0, B = 3,600 s, wall 5,400 s: 10 cells.

An interrupted cell runs once more, logged as a runner fault (v2 rule); a second interruption stops the pass.

## 6. Outcomes and failure rule

Per cell: the independent score, wall time, cgroup peak memory, OOM-kill record, Ollama service peak memory and CPU
seconds, GPU peak memory, the number of agent calls by provenance (`model`, `fallback:<reason>`), the number of HTTP
generations by outcome (`stop`, `length`, timeout, error), LLM seconds and tokens.

A run **fails** if it returns no predictions (any cause, recorded), is killed by the memory cap, or reaches the wall
limit. In addition, as in v2, a run over **1.2B** (360 s at 300 s; 4,320 s at 1 h) fails the time rule; this applies to
every system on either side of a pair (symmetric, as fd1b). A failed run is scored as the other system's score worsened
by 10%; both failing is a tie. A memory kill on a V5 run counts as a failure (not machine-limited): V5 is evaluated as
it behaves on this machine. The G-final machine-limited table (46026, two folds) keeps its v2 status: excluded from
G-final's pairs, and also reported with the counted-as-failure alternative.

**Agent liveness** (from the owner's earlier case study): the share of agent calls answered by the model
(provenance `model`) per run and pooled, with the fallback reasons counted separately.

## 7. Analysis (registered script, committed before the first V5 cell)

Pairs, each per task as the mean over folds, relative difference positive when the first system is better, ties at
|d| <= 1e-12:
- **P1** G-final vs V5-Agents (300 s), **P2** V5.7.1 vs V5-Agents (300 s): wins/losses/ties, median, per stratum,
  two-sided Wilcoxon over tasks, Holm over P1 and P2.
- **P3** V5-Agents vs V5-Agents-off (300 s): same statistics; the question is whether the agents change the result
  (two-sided).
- **Resources**: per system, median, p90 and maximum of wall time and cgroup peak memory; for V5 arms also Ollama peak
  memory, GPU peak memory and LLM seconds; failures by type.
- **1 h**: P1 and P2 on the 10 subset tables, fold 0, counts and median only, **no significance claim**, beside the
  same 10 cells at 300 s.

**Wording.** "G-final beats V5-Agents" (and the same for V5.7.1) only if P1 (P2) passes the V6 beat rule: in each
stratum more wins than losses and a positive median, Holm-corrected p < 0.05, and the V6 engine passes its own v2
time rule. V5.7.1 failed its own time rule in v2 (two runs at 361.3 s), so the word "beats" cannot be used for P2 and
P2 is reported in counts, medians and p only. "The agents add accuracy" or "remove accuracy" only if P3 has p < 0.05 with
the sign of the median; otherwise "no detectable difference at n = 30". Resource statements are descriptive.
"Fails most of the time" is not a registered claim; the failure and liveness rates are reported as measured.

## 8. Predictions (written before any counted cell; not rules)

- V5-Agents' median wall time will be above 1.2B at 300 s, so most of its runs fail the time rule.
- Liveness will be below 50% unless the model answers within the benchmark timeout.
- P3 will show no detectable difference (agents add little to the pipeline's statistical core).
- P1 will favour G-final on most tables.

## 9. Smoke (design tables only; not counted)

`python3.14 -m tools.research.agents_run smoke`: 6 corpus_v1 design tables (S and first M of each type), fold 0, both
V5 arms, 300 s, with a check that predictions do not depend on the placeholder target. Purpose: the adapter works end
to end, the model is called, the card is freed after each cell. Its findings are recorded in §11 before the
registration is committed; a fix found in the smoke is allowed before registration and recorded there.

## 10. Code identity

Runs in the worktree `.local-worktrees/agents-v1` on branch `research/v5-agents-vs-v6`, cut from the v2 code record
`fb50604`. Allowed differences from fb50604: added files, and modifications of `tools/research/final_eval.py`,
`run_fold.py` and `systems.py` (the system entry, its seed name, the pasta wrapper, the GPU-lane CPU set). The
`backend` tree must equal v2's (`2d1d719`), and `backend/brain` `6554e3e`. Every cell records the identity (head, trees,
diff, options hash, Ollama version and model digests); a cell on a dirty or different tree is refused.

## 11. Smoke findings

(to be filled from the smoke receipts before commit)

## 12. Reviewer ruling

(to be filled)
