# v5_agents_v1: a local LLM multi-agent AutoML pipeline against the statistical V6 engines, same machine and budget

RESEARCH_ONLY. **Status: WITHDRAWN BY THE OWNER, NOT RUN (2026-12-01; §13).** No counted or smoke cell ran. Earlier status: DRAFT (revision 2, after the reviewer's ruling of 2026-12-01, "approved in principle, not yet for
counted cells"). No counted cell runs before the reviewer's GO and the owner's answers in §13.
Author: the paper session (`claude/mystifying-herschel-5f8920`). Reviewer: the review session ("Explain how Vixana works
vs AutoGluon").

## 1. Question

On one laptop (i5-11300H, GTX 1650 4 GB, 16 GB RAM), under the same budget, tables, folds, memory caps and scorer as
the V6 evaluation, how does Vixana V5-Agents, the LLM multi-agent pipeline served by a local 4B-class model, compare
with the two statistical V6 engines (G-final, GPU; V5.7.1, CPU) in accuracy, wall time, memory and failures; and what
do its LLM agents add inside the same pipeline? Results are reported as measured; the study makes only the claims
listed in §7 (reviewer item i).

Names. **V5-Agents** = `backend/brain/v5/v5_pipeline.py` (`V5Pipeline`) with the V4 agents and `OllamaBrain`
(`backend/brain` tree `6554e3e`). **V5-Agents-off** = the same pipeline with `VIXANA_DETERMINISTIC_AGENTS=1`, a switch
already in the code, under which every agent call returns its deterministic fallback without contacting the model.
**G-final** and **V5.7.1** = the frozen V6 engines as evaluated in vs_autogluon_v2.

## 2. Tables, folds, seeds (no new tables)

- The 30 vs_autogluon_v2 tables (S 10, M 10, L 10), folds 0-2, v2's loader, splits and positive-class rule. These
  tables are spent (used in the V6 paper); no new table is drawn.
- Seeds: the harness slot-seed rule with the comparator name `VIXANA_AGENTS_V5` (both V5 arms share it).
- 1 h pass: the registered v2 1 h subset (dids 42585, 203, 41972, 48184, 43714, 41187, 42345, 40922, 42821, 43078),
  fold 0 only.
- Smoke: six corpus_v1 design tables (dids 54, 1049, 1063, 40984, 44958, 44994; `v2_run.design_rows`, the S and first M
  table of each type), fold 0. Checked against the v2 manifest (`vs_ag_v2.v2_rows()`, which reads
  `vs_autogluon_v2.json` and `vs_autogluon_v2_fill.json`): none of the six is among the 30 v2 tables (reviewer item j).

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
- LLM: the host Ollama service (0.40.3), primary and fallback model `qwen3.5:4b` (digest d8b0f5e9..., Q4_K_M, 4.2B),
  coder model `qwen2.5-coder:3b-instruct-q4_K_M` (digest f72c60ca..., Q4_K_M). **This is not the model of the September
  2026 V5 runs (`qwen3:4b-q4_K_M`, no longer installed; nothing is downloaded), so the paper says "the V5 pipeline with a
  local 4B-class model", never "V5 as published or evaluated" (reviewer item 1).** Each cell records the Ollama version,
  model digests and quantisation (code identity), and per HTTP generation the model, thinking flag, temperature,
  context size (`num_ctx`), output limit (`num_predict`) and `done_reason`, so a thinking model that exhausts its limit
  shows as `length`.
- **V5-Agents-off**: identical except `agents_off`. It is the simple baseline: the same pipeline without model calls.
- **G-final, V5.7.1**: not re-run for the comparison; their v2 main-phase receipts (300 s) and v2_budget_3600 receipts
  (1 h) are the reference, paired by task, fold and stratum, as fd1b did (reviewer item 2). The spot checks (§5) show
  whether they still reproduce on the modified harness.
- Options: `docs/research/v5_agents_v1_options.json` (v2's options verbatim plus the two V5 blocks).

## 4. Harness (as v2, with three registered differences)

Same as vs_autogluon_v2: `final_eval.run_cells`, one cell at a time, prepare in a short-lived subprocess, the child in a
`systemd-run --user --scope` with MemoryMax 6 GiB (S, M) or 8 GiB (L), swap 0, 2 pinned CPUs, wall limit 1,800 s at
300 s (5,400 s at 1 h), the memory, disk, GPU-free and power gates, the independent scorer, receipts with the kill
record. **Power profile** (reviewer, revision 2 item 1): the passes run under the profile of the v2 and fd1 receipts they
are paired with, tuned `balanced`, `no_turbo` 0, AC online, recorded in every cell's power record; the owner restores it
for the passes (§13); nothing starts under `powersave`. If the owner chooses another profile, the V6 spot-check cells
are re-run under it and every comparison with the v2 receipts is labelled "different power profile". Differences:
1. **Network.** The V5 child runs under `pasta` with only loopback port 11434 forwarded to the host Ollama service and
   no other network (checked: Ollama reachable, outside HTTPS unreachable). Other systems keep `unshare --net`.
2. **The LLM server is outside the cell.** Ollama is a host service, so its memory and CPU are not inside the cell's
   cgroup cap or CPU pinning. The adapter samples the service's `memory.current` and the GPU's used memory every 2 s
   and the service's CPU time before and after; these are reported next to the cell's own peak memory. This favours
   V5-Agents (extra memory and unpinned CPU); it is disclosed, not corrected.
3. **Quiet gate and disturbed cells** (reviewer item d). A cell starts only when the 1-minute load average is at most
   2.5 and no compute process holds the GPU; waits are logged (`quiet_gate.jsonl`). During a V5 cell the adapter samples
   every 2 s the compute processes on the GPU and the **foreign** CPU use: everything on the machine except the cell's own
   cgroup and the Ollama service (system busy time from `/proc/stat` minus the cell cgroup's and `ollama.service`'s
   `cpu.stat` usage; an idle desktop measured about 1 core). Ollama's own CPU time is not foreign; it is reported
   separately per cell (§6). A cell is
   **disturbed** if a compute process other than Ollama's appears on the GPU, or if foreign CPU use averages more than
   2.0 cores over any 30 s window. A disturbed cell is set aside (`disturbed_originals/`, never deleted) and rerun once;
   if the second attempt is also disturbed it is kept and counted with its outcome, and listed. Nothing else heavy runs
   on the machine during a pass (owner's answer recorded in §13).

The V5 arms run on CPUs 0-1 (the GPU-lane CPUs). After each V5 cell the adapter unloads the models (keep_alive 0) so the
next cell's GPU gate sees a free card.

## 5. Order, spot checks, passes, cost and stop rule

1. **Control spot check before the 300 s pass** (`agents_run run control300`), on the modified harness: the six fd1b
   spot cells (965/0, 1115/1, 48184/2, 42367/1, 40922/0, 46026/1; seed 20261122) re-run for V5.7.1 and compared with the
   v2 main-phase cells. Rule: valid, same seed, every score within 1e-12 (relative), else the pass does not start
   (reviewer items f, g: this is also the check that the three harness edits leave the V6 path unchanged). The first
   three cells are also re-run for G-final, descriptively (GPU results may differ in the last digits); differences are
   reported, not ruled on.
2. **300 s pass**: 30 tables x 3 folds x 2 arms = 180 cells, per task and fold the two arms in a seeded permutation
   (seed 20261201). Plan sha256 `2ba5b2fe13893b19...` (`agents_run plan 300`).
3. **Control spot check before the 1 h pass** (`control3600`): V5.7.1 on 965/0 (S) and 40922/0 (L), same rule.
4. **1 h pass**: V5-Agents only, the 10-table subset, fold 0, B = 3,600 s, wall 5,400 s: 10 cells.

**Cost.** Upper bound: 180 x 1,800 s = 90 h at 300 s and 10 x 5,400 s = 15 h at 1 h. Expected (to be replaced by the
smoke's measured walls in §11): about 30 h at 300 s if V5 runs stop near 1.2B. **Stop rule** (reviewer item c): after
the first 10 S or M cells of each arm the runner projects the rest of the 300 s pass from each arm's median S/M wall plus
60 s per cell (`projection.json`); above **40 h** it stops (exit 4) and the owner chooses: stop, a subset, or run. What
is cut first is the 1 h pass, never a 300 s cell; no cell is dropped to fit a budget.

An interrupted cell runs once more, logged as a runner fault (v2 rule); a second interruption stops the pass.

## 6. Outcomes and failure rule

Per cell: the independent score, wall time, cgroup peak memory, OOM-kill record, Ollama service peak memory and CPU
seconds, GPU peak memory, the number of agent calls by provenance (`model`, `fallback:<reason>`), the number of HTTP
generations by outcome (`stop`, `length`, timeout, error), LLM seconds and tokens, and the disturbance record.

A run **fails** if it returns no predictions (any cause, recorded), is killed by the memory cap, or reaches the wall
limit. In addition, as in v2, a run over **1.2B** (360 s at 300 s; 4,320 s at 1 h) fails the time rule; this applies to
every system on either side of a pair (symmetric, as fd1b). A failed run is scored as the other system's score worsened
by 10%; both failing is a tie. A memory kill on a V5 run counts as a failure (not machine-limited). The G-final
machine-limited table (46026, two folds) keeps its v2 status: excluded from G-final's pairs, and also reported with the
cells counted as failures.

**Host LLM faults** (reviewer item e). An Ollama connection error, timeout or HTTP error on an agent call is what V5's
own fallback handles: the call is counted as a fallback (provenance `fallback:<reason>`) and the run continues. If the
Ollama service is down for a whole run so that no call reaches the model and the run still returns predictions, it is
scored as returned and listed (its liveness is 0). A run that returns no predictions is a failure whatever the cause. No
cell is excluded for a host fault except by the v2 interrupted-cell rule (one rerun, logged).

**Agent liveness** (from the owner's earlier case study): the share of agent calls answered by the model (provenance
`model`) per run and pooled, with the fallback reasons counted separately.

## 7. Analysis and the claim list

Script `docs/research/analysis/v5_agents_v1_analysis.py` (sha256 recorded in §10 at commit; it reproduces the V6
paper's descriptive G-final vs V5.7.1 row, 19/7/3, +0.49%, p = 0.003, from the v2 receipts). Pairs, per task the mean
over folds, relative difference positive when the first system is better, ties at |d| <= 1e-12:
- **P1** G-final vs V5-Agents, **P2** V5.7.1 vs V5-Agents (300 s): wins/losses/ties, median, per stratum, two-sided
  Wilcoxon over non-tied tasks, Holm over P1 and P2.
- **P3** V5-Agents vs V5-Agents-off (300 s): same statistics, two-sided.
- **Two rows for every pair** (reviewer items a, b): the **main row** (symmetric time rule and failure imputation, §6)
  and the **sensitivity row** (every run that returned predictions keeps its real score, no time rule, a fold where
  either side has no score is dropped, a task with no fold left is dropped). Also reported: the number of tables decided
  by the penalty, and every V5 run's raw score even when it is over 1.2B.
- **Resources**: per system, median, p90 and maximum of wall time and cgroup peak memory, runs over 1.2B; for V5 arms
  also Ollama peak memory, Ollama CPU seconds, GPU peak memory, LLM seconds; failures by type.
- **1 h**: P1 and P2 on the 10 subset tables, fold 0, both rows, counts and median only, **no significance claim**,
  beside the same 10 cells at 300 s.

**Registered claims (the only ones the paper may make from this study):**
1. "G-final beats V5-Agents at 300 s on these tables and this machine" only if P1 passes the V6 beat rule in the main
   row (every stratum more wins than losses and positive median, Holm p < 0.05, G-final's own v2 time rule) **and** the
   sensitivity row has the same sign with a non-zero median. If the rows disagree in sign: "depends on the time rule".
2. P2 is reported in counts, medians and p only; "beats" cannot be used (V5.7.1 failed its own time rule in v2).
3. "The LLM agents add (or remove) accuracy within the V5 pipeline" only if P3 has p < 0.05 in the main row and the
   sensitivity row has the same sign and a non-zero median; otherwise "no detectable difference at n = 30". With the
   limitation that LLM sampling is stochastic and each cell ran once, so there is no run-to-run noise estimate for V5
   (unlike V5.7.1, whose scores reproduce to 1e-12).
4. Resource, failure and liveness figures are descriptive ("as measured"). "Fails most of the time" is not a claim; the
   failure and liveness rates are stated as numbers.

## 8. Predictions (written before any counted cell; not rules)

- V5-Agents' median wall time will be above 1.2B at 300 s, so most of its runs fail the time rule.
- Liveness will be below 50% unless the model answers within the benchmark timeout.
- P3 will show no detectable difference.
- P1 will favour G-final on most tables in both rows.

## 9. Smoke (design tables only; not counted)

`agents_run smoke`: the six design tables of §2, fold 0, both V5 arms, 300 s, with a check that predictions do not
depend on the placeholder target. Purpose: the adapter works end to end, the model is called, the card is freed after
each cell, and the walls give the cost estimate of §5. Findings go to §11 before commit; a fix found in the smoke is
recorded there and the adapter hash is re-recorded in §10.

## 10. Code identity

Worktree `.local-worktrees/agents-v1`, branch `research/v5-agents-vs-v6`, cut from the v2 code record `fb50604`.
Allowed differences: added files, and three modified harness files whose full diff is
`docs/research/v5_agents_v1_harness_diff.patch` (70 lines): `final_eval.py` (the two V5 arms in the GPU-lane CPU set;
the pasta branch for `NEEDS_OLLAMA`), `run_fold.py` (`NEEDS_OLLAMA`, `OLLAMA_NS`, the seed name `VIXANA_AGENTS_V5`),
`systems.py` (the `vixana_agents_v5` entry). None of these lines is reached by another system; the control spot check
(§5) runs V5.7.1 through the modified harness and must reproduce v2 to 1e-12. The runner refuses a cell unless the
`backend` tree is v2's `2d1d719d7bde3256a9e41ea77f9f2e8237c15d0a`, `backend/brain` is `6554e3e31a6e049d19c40b49fbacc0f2711fe866`,
and the worktree is clean. File hashes (sha256, first 16) at this revision; final values are recorded at commit:

| File | sha256 | v2 (fb50604) |
|---|---|---|
| tools/research/final_eval.py | 324f964951b97b7c | c47456ecb5d32b7a |
| tools/research/run_fold.py | fbb76aa0f3a65864 | 38ddbd58cc465103 |
| tools/research/systems.py | ace375d94c0ae433 | 58070abbfd114850 |
| tools/research/agents_v5.py | (at commit) | added |
| tools/research/agents_run.py | (at commit) | added |
| docs/research/analysis/v5_agents_v1_analysis.py | (at commit) | added |

## 11. Smoke findings

(pending: the smoke cell passed the quiet gate at 2026-12-01 03:14 and waits at the harness power gate; the machine is
in tuned `powersave` with turbo off, and only the owner changes the power profile.)

## 12. Reviewer ruling

2026-12-01, revision 1: approved in principle, not for counted cells; items 1-3 and a-j addressed in revision 2.
2026-12-01, revision 2 (9b6916b): APPROVED for registration; NO GO for counted cells until the power profile (§4), the
foreign-CPU definition (§4) and §11, §13 are done; then the reviewer checks hashes, plans and the spot check and gives GO.

## 13. Owner

Relayed verbatim by the parent session (local_4718f3e1), asked on 2026-12-01:
1. On approving about 30-40 h of V5-vs-V6 runs: "no need for mathmatical approval the old results of v5 and the non
   effecincy of it is enouch". The study is therefore **withdrawn and not run**. The paper is built on the existing V5
   records, the owner's liveness case study, the recomputed V6 results and the literature, and says plainly that no new
   head-to-head run was made.
2. On pausing other jobs: "make it run when the resourses are avilablle".
3. On the power profile: "I'll switch it (Recommended)".
The owner's original request (2026-11-30T21:53:18Z) is quoted in the paper session's notes.

What ran: nothing counted. The smoke unit was stopped at 2026-12-01 ~04:20 while it waited at the power gate; it had
produced no cell. The adapter, runner, analysis script and this registration stay committed as a design that can be run
later under its own registration.
