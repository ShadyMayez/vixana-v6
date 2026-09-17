# Repository cleanup — 2026-09-17

## Intent

Create a clean Vixana V6 source repository without model weights, datasets, dependency installations, generated run products, or stale root clutter. Preserve current source changes and durable documentation.

## Migration map

| Previous location | New location | Role | Reference handling |
|---|---|---|---|
| Root architecture/research/handoff files | `docs/legacy/root-material/` | Factory/archive | Filenames preserved together; folder contract marks them historical. |
| Root architecture diagrams | `docs/architecture/diagrams/` | Factory/reference | No live path consumers found. |
| `run_stage_combo.py` | `scripts/run_stage_combo.py` | Tooling | Usage text updated to the new path. |
| `scratch/` scripts | `scripts/experiments/` | Tooling/experimental | Retained as explicitly named experiments. |
| Root packaged/legacy skills | `vixana_skills/packages/`, `vixana_skills/legacy/` | Factory | Consolidated beside the maintained skill library. |
| Generated runs, weights, logs, caches, datasets, environments, vendor clones | Removed locally; covered by `.gitignore` | Product/dead | Reproducible and not shipped as source. |
| Malformed zero-byte root files | Removed | Dead | No content and no live referrers. |

## Source/product rule

Source code, tests, dependency manifests, stable configuration, final evidence, and durable documentation are tracked. Runtime products and machine-local state are ignored. The prior Git database and divergent worktree changes were preserved outside this repository before the fresh-history migration.
