# Dataset benchmarks

RESEARCH_ONLY_NOT_PRODUCTION_QUALIFIED. Every benchmark Vixana was developed or tested on: its dataset list, its data (`data/`, hard links to the local OpenML cache, not in Git; `fetch.sh` downloads it again) and a results document generated from the run receipts by `python3 -m tools.research.dataset_benchmarks`.

**Role matters:** results on DEVELOPMENT benchmarks are not evidence (Vixana was tuned on them); claims come only from UNSEEN benchmarks. Where a pre-registered report exists, its numbers are the authority; this generated summary uses one simple rule for every benchmark (failed fold = worst score on that fold).

| Folder | Benchmark | Role | Datasets |
|---|---|---|---|
| [01_dev_v1](01_dev_v1/README.md) | Development suite dev_v1 | DEVELOPMENT — Vixana was designed on these datasets; not evidence | 14 |
| [02_b0_v1](02_b0_v1/README.md) | B0 baseline (credit-g, california, covertype) | DEVELOPMENT — early baseline | 3 |
| [03_corpus_v1](03_corpus_v1/README.md) | corpus_v1 (OpenML CC18 / CTR23 / TabArena tables) | DEVELOPMENT AND CONFIRMATION of V5.1–V5.6 (sealed confirmation, then reference set) | 158 |
| [04_corpus_fe_v1](04_corpus_fe_v1/README.md) | corpus_fe_v1 (12 UCI tables with dates or text) | DEVELOPMENT of V5.7 preparation | 12 |
| [05_beyondarena_v1](05_beyondarena_v1/README.md) | BeyondArena v1 (23 datasets, TabArena team 2026) | UNSEEN — pre-registered for V5.5.1; V5.7 re-run is post-hoc | 23 |
| [06_amlb_unseen_v1](06_amlb_unseen_v1/README.md) | amlb_unseen_v1 (31 AutoML Benchmark tasks) | UNSEEN — main pre-registered CPU benchmark (V5.7) | 31 |
| [07_gpu_unseen_v1](07_gpu_unseen_v1/README.md) | gpu_unseen_v1 / gpu_local_v1 (12 of 29 unseen tasks run) | UNSEEN — first GPU check (G1) | 12 |
| [08_vs_autogluon_v1](08_vs_autogluon_v1/README.md) | vs_autogluon_v1 (70 unseen OpenML tasks, stages S → XL) | UNSEEN — the large staged comparison (running) | 70 |
| [09_reserve_and_fix_studies](09_reserve_and_fix_studies/README.md) | Final-evaluation reserve (14 of 17) + pre-XL fix studies (gen_v1/v2/xl, fix_study) + other referenced tables | UNSEEN (reserve) / DEVELOPMENT (fix studies) | 135 |
