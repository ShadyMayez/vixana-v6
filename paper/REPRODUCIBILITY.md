# Reproducibility record: registrations before first cells

Each row gives the commit that registered the rule (and the code, where separate) and the time of the first counted
cell. The first-cell times come from the earliest `cell_env` record (or the training log) in the run folder. All
times are local (+0200), 2026-11.

| Experiment | Rule registered | Code registered | First counted cell | Paper section |
|---|---|---|---|---|
| vs_autogluon_v2 (main evaluation, 300 s) | 5757b5e, 11-10 07:57 (registration and draw code); amendments to fb50604 | fb50604, 11-12 07:34 (`vs_autogluon_v2_code.json`) | 11-12 07:39 | Evaluation |
| compressed cycle (+1% median, 10 of 14 wins) | 5757b5e, 11-10 07:57 (v2 registration §3); plan from 3687d46 | 7d300cd 11-10 11:03 (levers); 8fd0f8a 11-10 11:14 (code record) | 11-10 11:14:42 | What did not work |
| stacking cycle, round 1 | 429ca64, 11-11 05:01 (lever spec and keep rule) | 283e59c 11-11 05:48 (code record; key fix e1f6dba 05:49) | 11-11 05:55 | What did not work |
| cpu_screen_v1 (B1) | 98c4064 11-14 14:16, amended 01c9702 14:17 | d54fcfa 11-14 15:22 (code identity) | 11-14 18:04 | What did not work |
| cpu_screen_v1 B1 correction | post-hoc, marked so (`cpu_screen_v1_b1_correction.md`); first result file c778ff8 kept unchanged | — | — | Reproducibility |
| budget_fill_v1 | 46cedcd 11-17 11:44 (registration, options, runner) | 46cedcd (frozen worktree `.local-worktrees/budget-fill-v1`) | void run 11-17; registered rerun 11-18 03:39 | What did not work |
| kumo_ft_v1 | 6ed9cc0 11-17 17:56 | 4d28286 (frozen worktree) | 11-17 17:59:58 (training log, first event) | What did not work |
| fresh_source_v1 | draft only; stop rule not met (91a4ebc) | — | no cells | What did not work |
| fresh_descriptive_v1 | 838148c 11-18 (registered); A10 9a81dda, owner d8b942c; ablation arms 949ab91 11-18 13:51 | draw code 895af81, 2861a16, 7d4f815; run branch `research/fd1-runs` 8169ba8; runner identity in `pass_start.jsonl` 11-20 14:23:52; seal record written late, after the run started (registration §14, f140518 11-20 15:19) | 11-20 15:08 | Evaluation (descriptive) |
| fd1b (ablation at size: noens, nostack on the 30 main tables; descriptive) | 0fcf2cd 11-22 01:13 (registration incl. reviewer additions and symmetric time rule; owner go 01:10) | run branch `research/fd1-runs` 2b80160 11-22 01:12 (`fd_run.py` sha256 8e9bc05b…); plan hashes in the registration §10 | 11-22 01:14:35 (control spot check; 6/6 at 1e-12, 01:28); arms 01:29:03 | Component ablation (at size) |
| fd1c (ablation at size: noportfolio; descriptive) | 3039e1a 11-22 03:16, owner quote a293582 03:17 | added `fd1c_run.py` (sha256 dd513686…) committed after fd1b ended, 4a4cb05 11-22 07:51 | 11-22 07:52:40 (control spot check; 6/6 at 1e-12, 08:04); arm 08:04:09 | Component ablation (at size) |
| v2_budget_sensitivity_v1 (60 s, 1 h) | 09dd6f2 11-18 + review amendments bdafbf7 | `research/v2-harness-runs` 9acd0ec (driver only, on fb50604); gate 3090ef6; seal 22f8db5, 48bcdf7, 0f39367 | 11-18 14:40 | Evaluation (budget) |

Every option of the two frozen configurations, as evaluated, is in `docs/research/vs_autogluon_v2_options.json` (sha256 `d4a732344b40a49ba5bffcd5deaa853aebf96b7d46d79e25feed0bdef76db43b`, last changed in ca2fa7d); the fresh_descriptive_v1, fd1b and fd1c runs use `docs/research/fresh_descriptive_v1_options.json`, which contains those blocks verbatim plus the ablation arms. The paper states the main options in its system section; this file is the complete list.

Earlier development experiments (2026-10 and 11-01 to 11-09) are summarised in the paper's development section. Their
registrations are under `docs/research/` and `docs/legacy/`.
