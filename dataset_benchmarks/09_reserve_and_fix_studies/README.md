# 09 — final-evaluation reserve, pre-XL fix studies and other referenced tables

RESEARCH_ONLY_NOT_PRODUCTION_QUALIFIED. Added 2026-11-05. These OpenML tables were in the local cache but missing from
folders 01-08:
- `vs_autogluon_v1.json` reserve_for_fix_checks: 17 tables. 14 of them are the **final evaluation's reserve**:
  24, 60, 312, 470, 1046, 1479, 23380, 23512, 44125, 44145, 45035, 45038, 45039, 45043.
- `gen_v1`, `gen_v2` and `gen_xl`, plus `fix_study_v1` and `fix_study_t9_v1`: the pre-XL fix studies.
- `gpu_unseen_v1` manifest tables that were not run.
- 39 tables named only in docs or tools text, kept to be safe.

`datasets.json` lists each table with the registered files that reference it. `data/` holds hard links to
`~/.cache/openml`, so it uses no extra disk and is not in Git. `fetch.sh` downloads everything again. 28 entries
are metadata only: their parquet was never downloaded.

**Role:** development and evaluation inputs. The reserve tables are UNSEEN evidence in the final evaluation, so
never tune on them.
