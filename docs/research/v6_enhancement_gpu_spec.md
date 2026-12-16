# G6.0 GPU enhancements: spec (lever 3 members, lever 8 lane wiring), not built (2026-12-16)

Task rule: GPU pieces are built only if they can be written and unit-tested without the GPU. What could be
(the CPU half of lever 8) is built in `backend/vixana_engine/lanes/views.py` with `tests/vixana_engine/test_v6_views.py`.
The rest needs the GPU (and for lever 3 checkpoints that are not on this machine), so it is specified here and stops.

## Lever 8: budget-aware Kumo views, lane wiring

**Labels.** A lane member `kumo:<size>@e<N>-<scaling>[-sq]` (`views.parse_label`) is one view. The plain `kumo:<size>`
label is unchanged, so every existing arm and D0 cell keeps its label and its code path.

**Worker** (`lanes/gpu.py`, `worker` → `member_oof` → `predict_stepdown` → `fm_predict`):
1. `fm_predict` splits the label with `views.parse_label`; for a view it calls `views.apply_view(view, Xc, Xp, cat_idx)`
   (fitted on the context rows only, so on each fold's training rows) and passes `estimators=view.estimators` to
   `_kumo`. The plain label takes today's branch byte for byte.
2. A new payload key `views: {"base": "kumo:small", "seconds_per_estimator": s, "max_views": 12}` (absent = off) makes
   the worker expand the base member into `views.plan_views(lane_seconds_left, s, max_views)` view members, run them one
   after another on the same folds (out-of-fold on the core's folds, test from all training rows, as every lane
   member), and post each view's predictions.
3. `seconds_per_estimator` comes from the first view's measured time (the 4-estimator, no-scaling view runs first);
   the plan is recomputed after it with the measured value.

**Core side** (`lanes/gpu.py` `GpuLane.collect` → both cores' lane-collect block): views either (a) join as separate
lane members (the core's Caruana and level 2 then weigh them like any member), or (b) are first combined by
`views.aggregate` on the OOF rows into one member `kumo:<size>@views`. The scan's evidence is for (b) (greedy over
views on full OOF predictions); (a) needs no new code beyond the labels. Registered choice: (b), with (a) as the
fallback when fewer than `views.MIN_VIEWS` views finish.

**Memory and time.** Views run one at a time, so peak GPU memory is one Kumo prediction (today's step-down on OOM
applies per view). Lane time: the views share `gpu_share` of the budget; a view that cannot finish before the lane
deadline is skipped with a note, as members are today.

**Tests that need the GPU** (to write and run when the GPU is free and D0 does not run):
- T-L8a: with `views` absent, `best_gpu` / `v6_0_gpu_off` equal G-final@tb within 1e-6 (the T2a GPU case).
- T-L8b: a two-view run on a 1,000-row table completes; each view's OOF rows match the core's folds; `views.aggregate`
  weights sum to 1; the combined member reaches the ensemble.
- T-L8c: OOM step-down on a view halves its context and retries, as for a plain member.

## Lever 3: Mitra-v2 and TabDPT-Turbo in the lane

**Not built**: no checkpoint for either is in `artifacts/models/` (`kumo_tabular_v1.0.1`, `nori_30m`, `tabdpt`,
`tabicl` only), the loaders cannot be run without CUDA here, and the technique scan demoted lever 3 behind levers 8-9
(six modern FMs nearly redundant, Q-statistic 0.961; arXiv 2605.18696).

**To build (when owner and reviewer schedule it):**
1. Checkpoints: Mitra-v2 (AutoGluon, Apache-2.0 per the 2026-11-03 survey) and the TabDPT-Turbo checkpoint
   (Apache-2.0 per the survey). Download once into `artifacts/models/mitra_v2/` and `artifacts/models/tabdpt_turbo/`,
   read each checkpoint's own LICENSE / model card before use, pin both SHA-256 in the G6 freeze record.
2. Members `mitra` and `tabdpt:turbo` in `fm_predict` (new branches; existing branches untouched), with
   `LICENSES` entries, the same context subsampling, `CHUNK` prediction and OOM step-down as `tabdpt`.
3. Lane order: Kumo first (today's member), then views (lever 8) if on, then lever 3 members while lane time is left.
4. The 4 GB fit check is a profiling step (version plan, lever 3): one uncounted profile cell per member on the
   largest design table before any counted cell.
5. Tests: T-L8a equivalence with the new members off; a completion test per member on a 1,000-row table; the D0
   extension adds forced-option cells `g6 + mitra`, `g6 + tabdpt:turbo` only if the reviewer adds lever 3 back.
