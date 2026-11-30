# fd1c: one more single arm on the v2 main tables (registration, 2026-11-22)

Status: descriptive, the same shape as fd1b (`fd1b_registration_DRAFT.md`, commit 0fcf2cd); it decides nothing. This
file is committed before fd1c's first cell. Reviewer ruling 2026-11-22: GO with conditions 1-6 (below).

## Arm
`vixana_core_v5_7_1@noportfolio`: each learner's default configuration only (no meta-learned portfolio). The fd1 option
entry; no new options. Chosen on design grounds: the learned portfolio is Vixana's one learned component. Disclosure:
on fd1 it was 4/9/4, median -0.01% (it leaned worse, like noens). The choice was made before any fd1b arm score was
read; none has been read.

## Order and harness
One arm, v2 manifest order, folds 0, 1, 2 (90 cells). Kind "v2" cells, the fd1 options file, caps 6 GiB S/M and 8 GiB
L, wall limit 1800 s, the same gates (fd1b §4). Runs after fd1b ends, serial, under systemd:
`fd1c_run run v2control && fd1c_run spotcheck && fd1c_run run v2portfolio`. Nothing else on CPUs 2-3.

## Spot check
The six fd1b SEED_B cells (S 965 f0, 1115 f1; M 48184 f2, 42367 f1; L 40922 f0, 46026 f1) are re-run under the label
`fd1c_control_v2` and compared with v2 by the same rule (same seed, both valid, scores within 1e-12 relative); any
difference stops the chain. fd1b's spot check (6/6 at 1e-12, 01:28) is the earlier evidence; this one is taken right
before fd1c's arm.

## By reference to fd1b
§3 identity and environment drift (kernel 7.2.15 -> 7.3.3; Python packages identical; system libraries not compared;
the spot check is the only evidence across the change), the comparator cells (90 valid; 42125 folds 0 and 2 at
361.3 s), §5 failure rule and symmetric time rule with the raw-score sensitivity row, §6 report (arm vs v2 V5.7.1,
W/L/T, median, beyond ±1%, largest, walls, by stratum, failures, tables decided by the penalty), §10 records.

## Time
Projected about 2.2 h (noportfolio walls 0.66x control on fd1). After the first 10 L cells the arm total is projected
from receipts; if it would not finish by about 12:00, the run is stopped at that point and the unfinished part is
reported as not run, never as a partial table. No L cell is dropped.

## Code and records
- New file `tools/research/fd1c_run.py` (added; imports fd_run, sets two pass kinds under its own labels; fd_run.py
  and every tracked file unchanged). sha256 dd513686be97786d91a5c6c76adcd48d01d8f36e453c2a625252157caaa249f9. It is
  added and committed on `research/fd1-runs` only after fd1b ends, so the running tree is not touched.
- Plan hashes (sha256 of json.dumps(specs, sort_keys=True)): v2control 6 cells
  390b1fb7c1ba86e411cf77d5ec8824217c636dfd76b73f70b765aee94d20fc6b (the same cells as fd1b); v2portfolio 90 cells
  5200bd06b28bd66252a64e119672af35cfeea29ca384272986b399c4930f9e9a.
- Run branch commit: recorded at start in fd1c_ablation_v2/pass_start.jsonl and sent to the reviewer.
- Owner approval, exact words in chat, 2026-11-22 01:10 EET (relayed to the reviewer, who cannot see the chat): "I
  approve. You can do yes. [...] And from now on, if you find something you can test or run, or if you need more
  tables, different kind of running or anything that be needed to make the paper more stronger, like autoclone paper
  and others, you can do it without asking me to go ahead. I approve, but only if the evidence support the claim of
  making the paper and the tool approved and better." Reviewer GO (manifest check) the same night.
- Nothing goes into the paper until the reviewer has recomputed fd1b and fd1c from receipts.
