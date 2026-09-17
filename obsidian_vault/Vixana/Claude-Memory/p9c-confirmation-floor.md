---
name: p9c-confirmation-floor
description: "P9-c LANDED (ce06fda, e05e109) -- confirmation criteria registered for all 7 binary cohort datasets under corrected variance+metric formulas; 7-dataset batch relaunched and running"
metadata: 
  node_type: memory
  type: project
  originSessionId: 0c4fb49c-b592-44cc-93c2-e979627a259c
---

**Landed `ce06fda` in `/srv/vixana` (branch `claude/quirky-wiles-0f77d6`)**, gate byte-identical to
`gate-baseline-9.txt` (9/9, 0 new/fixed). Codex has been unavailable since this session (usage
limit until 2026-09-27); the owner explicitly authorized Claude to implement `backend/` changes
directly for the remainder of this arc, overriding the normal architect/implementer split in
`CLAUDE.md` — this override is standing for this arc, not a one-off.

**Root cause, derived from bytes**: `p9_pipeline_benchmark_harness.py`'s `_default_pipeline_factory`
never set `config["confirmation_criterion"]`, so `governance_thresholds.criterion_ref` was `null`
on every fold — exactly [[b-1... see below]] predicted for any caller that skips registration.
Fixed by wiring a per-dataset `ConfirmationCriterion` (via generalized
`backend/governance/operator_criterion.py::build_operator_criterion`) and by catching
`ConfirmationFailedError` per fold in `run_measurement` (new `backend/accuracy/p9_confirmation_floor.py`
derives the floor). A non-PASS confirmation is now first-class per-fold data, not a crash.

**Two defects found while deriving the floors for the 7 non-multiclass cohort datasets — NEITHER
FIXED, NO CRITERION REGISTERED, NO BATCH RELAUNCHED, pending owner ruling:**

1. **MDE formula bug**: `MDE(n) = (1.96+0.84)*sqrt(0.25/n)` assumes worst-case `p=0.5` variance
   regardless of where the actual baseline sits. Correct near 0.5, systematically too large near a
   boundary. Two datasets (**wilt**, **kr-vs-kp**) already have raw baselines at 0.94–0.98, so
   `baseline + MDE` exceeds **1.0** — a floor no result can ever pass, mathematically, not a
   property of those datasets' agent performance. Needs a variance term keyed to the actual
   baseline (e.g. `p·(1-p)`), not a fixed worst-case constant.

2. **Metric mismatch, inherited from bank-marketing's own original B-1 registration**: 5 of 7
   datasets are imbalanced enough that `MetricPolicy.for_target(...).primary` resolves to
   `balanced_accuracy`, but the floor's raw-baseline probe (`_run_feasibility_probe`'s exact
   recipe, duplicated in `p9_confirmation_floor.py`) uses plain `accuracy_score` unconditionally.
   Bank-marketing's own 0.7473/0.8292 registration likely had this same gap and it went unnoticed
   because it still happened to PASS. Visible at scale for the first time here.

Derived floor table (raw baseline, confirmation_n, MDE, floor, imbalance ratio) is in the
2026-09-01 session report; not re-copied here. See `docs/aip/P9C_CONFIRMATION_FLOOR_PRECOMMITMENT.md`
in the repo for the full derivation and closed test list.

**Also found, not fixed (separate, lower-severity)**: `tests/backend/test_gated_web_research.py::
test_hard_dataset_triggers_browser_agent` makes a real non-mocked outbound HTTPS connection during
`Stage1DataCouncil.run()` (comet.com's IP block; `comet_ml` isn't installed, almost certainly
CatBoost's own telemetry ping escaping the T-074 network guard on a different call path than the
one T-074 covered). Self-terminating (~20-25min), not infinite. The "GATED" suite is not fully
hermetic for this one test.

**How to apply**: before registering any P9 confirmation criterion or relaunching the cohort
batch, both defects above must be resolved by explicit ruling — do not silently cap/exclude/switch
metrics. [[v5-b1-closed-first-verdict]] is the origin of the floor formula and derivation_method
enum this all builds on.

**UPDATE 2026-09-01, second commit `e05e109`**: both floor defects were owner-ruled and fixed.
(1) MDE variance now uses `p*(1-p)` at the observed baseline, not worst-case `0.25` — recomputed
for all 7 datasets, not just the 2 that broke visibly. (2) The probe now scores under whatever
`MetricPolicy.for_target` resolves (`accuracy` or `balanced_accuracy`) instead of always plain
accuracy; for balanced_accuracy the MDE variance is
`0.25*(sens*(1-sens)/n_pos + spec*(1-spec)/n_neg)`, minority-class-driven. Also fixed the same
mismatch one level up: the trivial (majority-class) floor is now stated under the same metric too
(a constant predictor's balanced_accuracy is always exactly 0.5, never the class rate). **Owner
ruling: "not a precedent question... an error that survived because it happened to pass once is
still an error"** — bank-marketing's own original B-1 registration (0.7473) inherited this same
metric mismatch and is now understood as flawed too, not grandfathered.

**Before/after, all seven datasets** (old = worst-case-variance, accuracy-only; new = corrected):

| dataset | metric_id | old floor | new floor | old basis |
|---|---|---|---|---|
| bank-marketing | balanced_accuracy | 0.9105 | **0.5777** | accuracy, worst-case var |
| phishing-websites | accuracy | 0.9794 | **0.9546** | accuracy, worst-case var |
| wilt | balanced_accuracy | 1.0320 (impossible) | **0.9025** | accuracy, worst-case var |
| kr-vs-kp | accuracy | 1.0112 (impossible) | **0.9743** | accuracy, worst-case var |
| kc1 | balanced_accuracy | 0.8468 | **0.5997** | accuracy, worst-case var |
| credit-g | balanced_accuracy | 0.8542 | **0.7059** | accuracy, worst-case var |
| blood-transfusion | balanced_accuracy | 0.8804 | **0.7416** | accuracy, worst-case var |

All seven now `floor_within_metric_range` and `clears_trivial_floor` true.

**wilt is the proof the metric fix was real, not cosmetic.** Its accuracy-scale baseline was
0.9757 (near-ceiling, raw features already near-perfectly separate the classes). Its true
balanced_accuracy baseline is **0.7817** — because wilt is 17.8:1 imbalanced and the minority
class recall (sensitivity 0.565) is far below the majority-class recall (specificity 0.999).
The MDE moved from **0.056 → 0.121** in lockstep: not from n (confirmation_n=617 either way)
but because the balanced-accuracy variance term is
`0.25*(sens*(1-sens)/n_pos + spec*(1-spec)/n_neg)`, and **n_pos (minority count in the
confirmation partition) is 33, not 617.** A dataset that looked nearly solved under the wrong
metric turned out genuinely hard under the right one, driven by a 33-row minority class rather
than by the partition size overall — exactly the mechanism the correction was supposed to
surface, and it did.

Gate stayed byte-identical to baseline across both commits. The 7-dataset binary batch
(car/cmc/steel-plates-fault still excluded, multi-class scope still unresolved) was relaunched
with these registered criteria — completion tracked via
`docs/aip/results/cohort_batch/summary.json`'s existence, not process liveness (a prior `setsid`
launch was lost when its tracking task got killed).

**Separately, T-074 (thought closed by Package 1's CatBoost-params fix) was found REOPENED**: a
live outbound connection resolving to comet.com's IP block was observed mid-suite on 2+ full gate
runs this session. Two direct falsification attempts (bare CatBoost.fit(), and the specific test
suspected from log position) both came back negative — exact culprit still unisolated. See
tickets.md addendum 2026-09-01 for the next diagnostic step.

## Batch execution — three defects found relaunching, only one fixed, session ended before the rest

The relaunched 7-dataset batch was killed twice more (2026-09-01), never producing `summary.json`
for more than one dataset. Three separate, derived (not hypothesized) findings:

**1. `Product space too large to allocate arrays!` on bank-marketing — standalone, deterministic,
NOT memory-pressure-related.** Reproduced in complete process isolation at only 1.28GB RSS
(no other dataset running, fresh process). Same error both times it ran. Likely an HPO
parameter-grid/search-space size bug (unconfirmed which stage). Not fixed — real defect on the
critical path, since bank-marketing is the only dataset that can close the P9 comparison itself.

**2. Within-dataset OOM — cross-dataset accumulation is RULED OUT.** phishing-websites reached
11.24GB anon-rss and was kernel-OOM-killed (`journalctl -k`, PID 3324294, 21:27:09) running
*alone*, in a fresh process with no bank-marketing state carried over. The one-process-per-dataset
isolation I built specifically to test the cross-dataset-accumulation hypothesis disproved it:
whatever balloons to ~11GB happens *within* a single dataset's real pipeline run (real agentic
search, Stage3/4 candidate generation), independent of what ran before it. Matches both original
whole-batch OOMs too: PID 778888 died at 11.78GB anon-rss, PID 1842967 at 10.73GB — same ~11GB
ceiling three times now, different datasets, different elapsed times (3h12m vs 5h25m vs isolated).
Not fixed. Needs its own investigation (likely a real memory leak in agentic feature/model search,
not a P9-harness defect).

**⛔ 3. FULL SEVERITY — systemd scope teardown kills detached jobs, invalidating the launch method
every long-running job in this project has used.** `setsid`+`nohup`+`disown` detaches a process
from the shell SESSION but **not from the systemd/cgroup SCOPE** it was spawned under
(`app-io.github.aaddrick.claude-desktop-debian-*.scope`). Derived directly from `journalctl -k`:
when the OOM-killer kills one process in that scope, the kernel log shows the orchestrator process
listed as a candidate with a trivial 247KB RSS — **never a memory target** — yet
`systemd[...]: app-io.github.aaddrick.claude-desktop-debian-2668434.scope: Failed with result
'oom-kill'` immediately follows, and the orchestrator (PID 2689604, otherwise healthy, doing
nothing but `subprocess.Popen`+polling) is gone by the next check. **The scope-failure, not memory
use, is what killed it.** A sibling's OOM is fatal to every process sharing its scope regardless of
that process's own footprint. This is why one-process-per-dataset isolation did not save the
orchestrator, and why the earlier belief ("detach with setsid, poll for the completion artifact,
not process liveness") was an incomplete fix — the *watcher* pattern was right, but the *launch*
pattern still shares fate with anything else in the same scope.

**Not yet fixed.** Two candidate directions, neither implemented: (a) `resource.setrlimit(RLIMIT_AS,
...)` inside each risky child so Python raises `MemoryError` and exits cleanly well below the
kernel's OOM threshold, never triggering the scope-failure path at all; (b) `systemd-run --scope`
(or equivalent) to give each dataset's subprocess its own cgroup scope, so a kill there can't
cascade to siblings. **This finding is not scoped to P9** — it applies to every `setsid`+`nohup`
background job launched this session and probably every prior one in this project's history that
used the same pattern; several multi-hour "lost to a reboot" incidents earlier in this project may
actually have been this mechanism, misattributed.

**Control test result: inconclusive, not negative.** A bare `sleep 14400` launched the identical
way exited cleanly on its own 4-hour timer *before* the OOM event occurred (~20:15 vs OOM at
21:27) — it never actually got exposed to the collateral-kill mechanism. Absence of the control's
own death that day is not evidence the launch method is safe.

**Session ended here.** Next session entry point: [[active-task]].
