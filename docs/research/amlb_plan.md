# AutoML Benchmark (AMLB) run — plan (2026-11-01, not started)

RESEARCH_ONLY. Owner: "run on the AutoML Benchmark against AutoGluon 1.6.3 (CPU), H2O, LightAutoML, MLJAR and
FLAML, with 1 h budgets and 10 folds, after all finishes." Starts only after B0, the V5.5.1 check and the V5.6
test are done.

## What the standard run is

The AutoML Benchmark (openml/automlbenchmark) runs each framework on OpenML suites **271** (71 classification
tasks) and **269** (33 regression tasks), **10 folds**, **1 h per fold**, on 8 vCPU / 32 GB machines
(AWS m5.2xlarge), one framework per machine. The tool installs each framework in its own environment and
already supports AutoGluon, H2OAutoML, LightAutoML, MLJAR-supervised and FLAML; Vixana would need a small
framework adapter (`frameworks/Vixana/`).

## Compute

| Scope | Fold-hours per system | 6 systems | On this laptop (1 run at a time, 8 cores) |
|---|---|---|---|
| Full: 104 tasks × 10 folds × 1 h | 1,040 | 6,240 | ≈ 260 days |
| 104 tasks × 3 folds × 1 h | 312 | 1,872 | ≈ 78 days |
| 30 tasks × 3 folds × 1 h | 90 | 540 | ≈ 22 days |

This machine also has 15 GB RAM (the standard is 32 GB) and one 4 GB GPU, so several AMLB tasks would run out
of memory, and results would not be comparable to published AMLB numbers.

## Options

1. **Cloud, full standard run (recommended for any public claim).** 104 tasks × 10 folds × 1 h on
   m5.2xlarge, 6 systems ≈ 6,240 instance-hours (roughly USD 2,400 on demand, less with spot instances).
   Needs the owner's cloud account and budget. Matches how the field reports results.
2. **Cloud, Vixana + AutoGluon 1.6.3 only**, compared with AMLB's published results for H2O, LightAutoML,
   MLJAR and FLAML (published runs use older versions and their own hardware) ≈ 2,080 instance-hours.
3. **Local, reduced.** 30 AMLB tasks that are **not** in corpus_v1 (unseen during development), ≤ 100,000 rows,
   3 folds, 1 h, 6 systems, one at a time: about 3 weeks of continuous use of this laptop; 15 GB RAM
   instead of 32 GB. Indicative only.

## Points that hold for every option

- **Contamination:** many AMLB classification tasks are also in OpenML-CC18, which corpus_v1 drew from;
  tasks Vixana was developed on must be reported separately or excluded.
- **GPU:** V5.6 may use the GPU; the standard AMLB setup is CPU-only. Vixana should run CPU-only in the AMLB
  run, or the GPU use must be reported next to every result.
- **Versions:** AutoGluon 1.6.3 `best_quality` (CPU) and the latest stable H2O, LightAutoML, MLJAR, FLAML;
  each installed by the benchmark tool in its own environment, versions recorded.
- Disk: about 27 GB free here; each framework environment takes 1–5 GB plus the datasets.

## Owner decision (2026-11-01): deferred

"We cannot do this now, report it for later." Next instead: AutoGluon 1.6.3 vs V5.5.1 on corpus_v1, and
V5.6 against the V5.5 benchmark results.
