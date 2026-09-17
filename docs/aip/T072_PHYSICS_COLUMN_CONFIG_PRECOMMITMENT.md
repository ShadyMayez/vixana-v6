# T-072 — physics composite features take columns from config, not from spelling

**Written BEFORE any `backend/` edit.**

## What this closes

T-072 (`tickets.md`): two §7.4 violations in `backend/brain/v5/data_transforms.py`,
deliberately left out of T-070's package —

- **Site 1** (`engineer_features_global`, "Composite Physical Power & Domain Ratios" block,
  ~lines 566-594): builds `col_map` from every DataFrame column normalized
  (`lower().replace(" ","").replace("_","")`), then does `col_map.get("height")`,
  `col_map.get("weight")`, `col_map.get("40yd")`, `col_map.get("vertical")`,
  `col_map.get("broad")`, `col_map.get("bench")` (plus aliases) to find six inputs for three
  composite formulas (`composite_explosiveness_index`, `composite_momentum_index`,
  `composite_strength_density`).
- **Site 2** (`_capture_fitted_transform_state`, ~line 739): does `token in name` substring
  search over `fit_input.columns` for `"height"` and `"weight"` to populate
  `physics_unit_policy` (a unit-scale heuristic: inches vs. cm, pounds vs. kg).

Both are the same class T-070 fixed in `GroupStatTransformer`: **engine behaviour
conditioned on how a dataset spells its columns**, master plan §7.4 — "the proposal can be
dataset-specific in its selected columns, but the method and transform definition must be
general." Left alone at T-070's close specifically so T-070's acceptance check would not
falsely report this file clean (`tickets.md` T-072 entry).

## Scope note (derived, not a ruling)

The ticket names two lines literally (`:570-571`, the `h_col`/`w_col` lookups). The same
`col_map` dict in the same `try` block also derives `yd_col`, `vert_col`, `broad_col`,
`bench_col` by the identical mechanism, feeding the same three formulas. Fixing only
`h_col`/`w_col` while leaving the other four lines in the same block substring-matched
would be an incoherent partial fix — same defect, same block, same three lines down. This
package fixes the whole block (all six lookups), not only the two the ticket happened to
quote. This is a derivation, not a scope enlargement in the §6 trigger-9 sense: it is the
same file, same defect class, same six-line block, not new files or new mechanisms.

## Q1 — what already fails that names this

Nothing. `grep` across `tests/` for `composite_explosiveness`, `composite_momentum`,
`composite_strength`, `physics_unit_policy`, `physics_columns` returns zero hits. No test
currently specifies either site's behaviour. Consistent with the ticket's own note: "left
alone rather than widening a package after its gate."

## Q2 — what already exists in parts

`build_feature_pipeline()` (~line 1288) already reads **flat, unvalidated plan keys** —
`plan.get("group_col")`, `plan.get("residual_predictor_cols")`, `plan.get(
"residual_target_cols")`, `plan.get("residual_suffix")` — to configure `GroupStatTransformer`
per T-070. None of these four keys exist in `PlanSchemaV2` (`plan_schema.py`) and none are
in the Stage-1 agent's `response_schema` prompt (`stage1_data_council.py`) — they are
config surface T-070 created and left for a future producer, unwired to the agent, exactly
per the ticket-hygiene rule ("log it at the moment of creation with a deadline and a
pre-stated finding"). This package's fix reuses that exact shape: a new flat, unvalidated
plan key, `plan.get("physics_columns")`, read the same way in the same file. It does
**not** wire `PlanSchemaV2` or the Stage-1 prompt — same unwired-config precedent as
`group_col`, logged here at creation: **if no later package wires an agent-facing producer
for `physics_columns`, the composite-feature and unit-policy paths simply never fire in a
live agent run, and that is the finding, not an oversight.**

`plan.physics_signature` (PlanSchemaV2, `add_physics_features`'s companion field) is a
**different** mechanism — the agent already fills it with formula text
(`{'bmi': 'weight / (height**2)'}`), consumed by `physics_math_kb.py:build_physics_features`,
which does its **own**, separate, substring-based column lookup
(`cols = {c.lower(): c for c in df.columns}`) — out of scope here; that file and pathway
are not named by T-072 and are not touched by this package.

## Q3 — what legitimately satisfies "general, not spelling-conditioned"

A composite formula computed from caller-named columns, where the caller identifies the
columns by *role* (`"height"`, `"weight"`, `"sprint_40yd"`, `"vertical"`, `"broad"`,
`"bench"`) via an explicit plan-supplied map, and the engine does not scan `df.columns` for
name matches at all. No test fixture or production path currently satisfies this — the
composite formulas are real code but every path to them today guesses.

## Fix shape

Add one flat plan key: `physics_columns: dict[str, str]` (role → actual column name), read
via `self.plan.get("physics_columns") or {}`.

**Amendment, made after the first dispatch was gated (below):** role key for the 40-yard
input is `sprint_time`, not `sprint_40yd`. `tests/backend/test_no_hardcoded_columns.py`
(pre-existing, `backend/brain/v5/` domain-agnosticism audit) forbids the literal string
`sprint_40yd` anywhere in that directory's source, and my first-choice role name collided
with it byte-for-byte. Not a defect in the fix's logic — a naming collision in my own
contract, derived and fixed rather than escalated (the guard's premise did not turn out
false; my chosen literal happened to match a forbidden one).

- **Site 1**: replace `col_map` normalization/lookup with direct
  `physics_columns.get("height")`, etc., each guarded by `col and col in self.df.columns`
  (mirrors `group_col in available_cols` in the T-070 site). No column-name scanning of
  `self.df` remains for this block.
- **Site 2**: replace the `token in name` substring search with
  `physics_columns.get(token)` (same `physics_columns` plan key), guarded by
  `source and source in fit_input.columns`. No column-name scanning of `fit_input` remains
  for this block.
- The three composite formulas and the two unit-policy thresholds (10, 50) are unchanged —
  method stays general, only selection moves to config, matching the T-070 SPLIT ruling
  verbatim.

## Closed test list

New file `tests/backend/test_data_transforms_physics_columns.py`, four tests:

1. `test_composite_features_absent_without_config` — df has columns literally named
   `Height`, `Weight`, `40yd`, `Vertical`, `Broad`, `Bench` (would satisfy the OLD
   normalized-match guess). `plan={}` (no `physics_columns`). **After the fix**: none of
   `composite_explosiveness_index`, `composite_momentum_index`, `composite_strength_density`
   appear. Before the fix: this assertion fails (they DO appear) — this is the RED proof.
2. `test_composite_features_present_from_config` — same df, differently-named columns that
   would NOT satisfy the old normalized match (`Ht_cm`, `Wt_kg`, `Sprint40`, `VertJump`,
   `BroadJ`, `BenchR`), `plan={"physics_columns": {"height": "Ht_cm", "weight": "Wt_kg",
   "sprint_40yd": "Sprint40", "vertical": "VertJump", "broad": "BroadJ", "bench":
   "BenchR"}}`. All three composite columns appear, numerically correct against the known
   formula. Before the fix: fails (none appear, since the old code cannot find them by
   guessing).
3. `test_unit_policy_absent_without_config` — `fit_input` has `Height`/`Weight` columns
   (would satisfy the old substring match), `plan={}`. **After the fix**:
   `physics_unit_policy` is `{}`. Before the fix: fails (non-empty).
4. `test_unit_policy_present_from_config` — differently-named columns
   (`Ht_cm`/`Wt_kg`), `plan={"physics_columns": {"height": "Ht_cm", "weight": "Wt_kg"}}`.
   `physics_unit_policy` has both keys, boolean values matching the >10 / >50 thresholds
   applied to the configured columns. Before the fix: fails (empty, since old code cannot
   find them by substring).

Existing suite: full gate (`pytest tests`) must show **no new failures** — nothing else
reads `col_map`, `h_col`, `w_col`, etc. by those names outside this block (confirmed by
`grep -n "col_map\b" backend/brain/v5/data_transforms.py` returning only this one block's
5 lines, and no other module imports these locals — they are function-local).

## Predicted gate outcome

Derived from a focused run of the 4 new tests before dispatch (control failures at current
HEAD), then the full gate after the fix lands:

- Focused run at current HEAD (before fix): tests 1 and 3 (the "absent without config"
  pair) **fail** — old code finds the columns by guessing and produces the features/policy
  anyway. Tests 2 and 4 (the "present from config" pair) **fail** — old code cannot find
  differently-spelled columns even with `physics_columns` supplied, since it never reads
  that key. All four failing is the correct RED, for the stated reason (guessing present,
  config absent), not for an unrelated reason (e.g. import error, fixture typo) — verified
  by reading the failure messages, not just the pass/fail count.
- Full gate after fix: 4 new tests green, 0 new failures elsewhere, failing count unchanged
  from the current baseline outside those 4.

## What each outcome licenses

| outcome | licenses | does NOT license |
|---|---|---|
| all 4 new tests RED at current HEAD, for the stated reason | proceed to dispatch | — |
| any of the 4 RED for a different reason (import/fixture error) | fix the test, re-attack | dispatching a contract against a broken proof |
| gate after fix: 4 green, 0 new failures | land | claims about `physics_math_kb.py`'s separate lookup, or about whether any agent ever populates `physics_columns` in production |
| gate after fix: new failures elsewhere | stop, do not land; the block's locals leaked into another path I didn't find by grep | amending the prediction |

## Stop conditions

- Any of the 4 attack tests RED for a reason other than "old code guesses / can't read
  config" halts the package before dispatch.
- Any gate failure outside the 4 new tests after the fix halts before landing.
- Codex reporting the `col_map` locals are referenced elsewhere in the file (contradicting
  my grep) halts before landing — derive the disagreement from bytes, per loop rules.

## Evidence class

**GATED.** Both sites are pure pandas/dict transforms, no model call, no network,
reproducible via `pytest`, digest-bound at gate time.
