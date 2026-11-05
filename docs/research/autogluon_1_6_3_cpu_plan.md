# AutoGluon 1.6.3 architecture → CPU plan (planning only, 2026-11-01)

RESEARCH_ONLY. Owner: "check how the arch of 1.6.3 is built … look at the GPU part and see if we can do it
on CPU … if V5.4 wins make it V5.4-experiment, if it fails make it V5.5 … now just think and plan, not
implement or test." Source read: `autogluon.{tabular,core,features}` 1.6.3 wheels (read only, not installed).

## What 1.6.3 actually does

| Preset | Hardware | Models | Stacking | Other |
|---|---|---|---|---|
| `best_quality` (our comparator) | CPU | `zeroshot` = the 2023 portfolio, as in 1.4.0 (a few extra RF/XT configs at the end) | 1 level (auto) | unchanged in substance → our 1.4.0 results largely carry over |
| `best_quality_v150` (new, CPU) | CPU | 50 configs: CatBoost 1, LightGBM 14, **LightGBM + TabPrep 14**, NN_TORCH 11, FastAI 10 | **none** | 8-fold bagging with a different seed per fold; **model-count early stopping** scaled by data size (4 models at 100 rows, 8 at 500, 15 at 2,500, 40 at 10,000, 100 at 100,000) |
| `extreme` (GPU) | GPU | **TabICLv2** (≤ 100k rows), **TabDPT-Turbo** (≤ 100k), **Nori-30M** (≤ 10k, regression), LightGBM with heavy TabPrep; CatBoost and RealMLP only ≥ 50k rows | none | ensemble size 40 |

**TabPrep** (CPU feature engineering per model): arithmetic interaction features (`/ * - +` over randomly
chosen numeric pairs/triples, up to 2,000 new columns), categorical interaction features, out-of-fold target
encoding, group-by aggregates, random-subset compression, Spearman feature selection. Used as a *separate*
LightGBM model next to plain LightGBM, not instead of it.

**Direction of AutoGluon itself:** stacking is dropped in the new presets; the gains come from (1) in-context
foundation models on small and medium data, (2) automatic feature engineering for boosted trees, (3) wide,
diverse, bagged portfolios with an ensemble-size cap that shrinks on small data.

## What we can do on CPU

| ID | Idea | Download? | Expected effect | Risk |
|---|---|---|---|---|
| P1 | **LightGBM + TabPrep-lite** as an extra candidate: arithmetic pair features (ratio, product, difference, sum) on the top numeric columns by a cheap importance, categorical pair interactions, OOF target encoding for categoricals; fit per CV fold. | No | Relational datasets where trees struggle: jungle_chess (piece coordinates), kin8nm/pumadyn (physics), fps_benchmark (ratios), naval. | Feature explosion and time; capped (e.g. ≤ 200 new columns) and screened like other candidates. |
| P2 | **Size-scaled model cap** (AutoGluon's patience curve): limit how many candidates enter ensemble selection on small data. | No | Less ensemble-selection overfitting on small sets (car, red_wine). | Low. |
| P3 | **Different seed per fold** in bagging. | No | Small diversity gain for free. | None. |
| P4 | **CPU in-context foundation model** (TabICLv2; alternatives Mitra or TabDPT) for n ≤ ~5,000 training rows, classification first, with fewer internal ensemble members on CPU and a projected-time guard. | **Yes** (pretrained weights, once; runs offline afterwards) | Largest single lever on small data (TabArena): exactly the multiclass datasets we lose (vowel 990, car 1.7k, semeion 1.6k, mfeat-* 2k, optdigits 5.6k rows). | Conflicts with the standing rule "no downloaded pretrained models" (set for TabPFN) → **needs owner approval**. CPU cost O(n²) in rows; licence per model must be checked (TabICL: permissive per its repo; Mitra: Apache-2.0; TabDPT-Turbo: AutoGluon calls it commercial-free; TabPFN: excluded). |

Not planned: TabPFN (owner rule, non-commercial licence); GPU-only paths; copying AutoGluon's portfolio files
(we keep learning our own from the design split).

## Order of work (after the V5.4 decision)

- **V5.4 wins** → `v5_4_experiment` = frozen V5.4 + P1 + P2 + P3 (no download), tested on the 26 reference
  datasets at 120 s and 300 s against AutoGluon 1.4.0; P4 only after owner approval.
- **V5.4 fails** → **V5.5** = V5.4 + the fixes its failure analysis shows + P1–P3; P4 as an approved option.

Each idea is pre-registered before its first result, as before.

## Owner decision (2026-11-01): P4 allowed if the licence permits commercial use

"Allow, if licence OK". Checked: TabICL code is BSD-3-Clause (soda-inria/tabicl; its `forecast` module is
Apache-2.0, derived from TabPFN-TS and not needed); the TabICL checkpoint page on Hugging Face
(`jingang/TabICL`) lists BSD-3-Clause. Both permit commercial use. The exact TabICLv2 checkpoint's licence is
re-checked at implementation time before any download. TabPFN stays excluded. Weights are downloaded once
into an ignored cache and used offline; CPU only.
