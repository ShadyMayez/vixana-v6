# CONTRACT C — Layer-2 stacking must be evaluated with nested CV

**For antigravity to implement. Claude Code does not edit backend/.**
Supersedes Contract B, which must NOT be dispatched as written (reason in section 5).

Read `docs/handoff/FINDING_layer2_stacking_leakage.md` first — it carries the measurement that
falsified the two previous hypotheses and led here.

## 1. The defect

`backend/brain/v5/v5_pipeline.py`

**Construction (~line 1599-1627):**
```python
for c in valid_candidates:
    preds = c["oof_predictions"][r_id]      # Layer-1 OOF prediction for row r_id
    ...
base_arr = np.hstack(cand_oof_list)
meta_X   = np.hstack([raw_arr, base_arr])   # [X_raw || Layer-1 OOF predictions]
```

**Evaluation (~line 1666-1695):**
```python
fold_ids = np.asarray([self.fold_mapping[r_id] for r_id in real_row_ids], dtype=int)
for f_id in unique_folds:
    train_idx = np.where(fold_ids != f_id)[0]
    val_idx   = np.where(fold_ids == f_id)[0]
    model.fit(meta_X[train_idx], meta_y[train_idx])
    preds_va = model.predict_proba(meta_X[val_idx])
l2_score = metric(meta_y, oof_preds_l2)
```

The L2 loop is honest in isolation. It is not honest in context: **`base_arr` is built from Layer-1
OOF predictions generated over the SAME `fold_mapping`**. Row *i*'s Layer-1 meta-feature came from
an L1 model trained on every fold except *i*'s — a training set that **includes L2's validation
fold `f`**. So L2's training features encode information about the labels of the rows it is about
to be scored on.

This is the standard reason stacking requires **nested** cross-validation: Layer-1 OOF generation
must sit INSIDE the Layer-2 evaluation split, not share folds with it.

## 2. Measured consequence

credit-g seed 42, run `openml_bench_1788863925`:

| candidate | val_score | touchless holdout |
|---|---|---|
| flaml (best Layer-1) | 0.7438 (std 0.0249) | — |
| **Layer2_LogisticRegression** (selected) | **0.7644** | **0.7094** |

L2 beats the best base model by 0.021 on a score that is not comparable to it, wins selection
structurally rather than on merit, then loses 0.055 on the leak-free holdout. This reproduces the
val-UP / holdout-DOWN signature recorded in `POSTFIX_creditg_run_result.md`.

## 3. Required change

Make the Layer-2 score an honest estimate of Layer-2 generalisation. Choose ONE and **state which
you chose and why** in your report:

**Option 1 — true nested CV (correct, expensive).** For each outer fold `f`: regenerate Layer-1 OOF
predictions using inner folds drawn only from `data \ f` (refitting the selected L1 configurations,
not re-running HPO), train L2 on those inner-OOF meta-features, and score on `f` using L1 models
that never saw `f`. Cost: one L1 refit per outer fold per candidate.

**Option 2 — disjoint selection slice (cheaper, also correct).** Carve a Layer-2 selection slice out
of the SEARCH partition only, held out of Layer-1 OOF generation entirely. L2 trains on the
remainder and is scored on that slice. **The confirmation and holdout partitions must not be used
for this** — they are reserved and using them would trade one leak for a worse one.

**Whichever is chosen, these are non-negotiable:**
- A Layer-2 score must never be compared against a Layer-1 score computed on a different basis.
  If the two cannot be put on one basis, Layer-2 must not enter the same argmax as Layer-1.
- No change may touch the confirmation or holdout partitions.
- If nesting cannot be performed for a given run (too few rows), Layer-2 must be EXCLUDED from
  selection and a warning logged naming the reason — not scored on the old biased basis.

## 4. Acceptance — the discriminating test is mandatory

The obvious wrong implementation must FAIL this. A test that only asserts "nested code exists"
certifies a vocabulary, not a capability.

**Required test — noise stacking:** construct a synthetic dataset where the Layer-1 candidates'
predictions carry NO signal about the target (e.g. L1 OOF predictions drawn independently of `y`).
- Under the current implementation the Layer-2 CV score is inflated well above chance.
- Under a correct nested implementation it must sit at approximately chance (0.5 AUC), within
  tolerance.
- **Assert the corrected score is near chance, and include a comment recording the pre-fix value
  you measured on that same fixture**, so a future regression is visible.

Additional required tests:
- Layer-2 score on a genuinely predictive fixture is still ABOVE chance (the fix must not simply
  destroy Layer-2).
- When nesting is impossible, Layer-2 is excluded and the warning fires.

Gate: full suite failing set must remain **28 items, byte-for-byte** against the baseline listed in
`docs/handoff/AUDIT_findings_from_antigravity.md`. Do not "fix" any of those 28.

## 5. Why Contract B is superseded

Contract B (one-standard-error selection) would NOT have prevented this. Layer-2's lead over the
best base was 0.021 against SE = 0.0249/sqrt(5) ~ 0.011 — about **1.9 SE**, so it survives a
one-SE filter. Selection discipline cannot repair a comparison between a biased number and an
unbiased one. Fix the basis first; B may still be worth doing afterwards, on merit.

## 6. Boundary note — this invalidates stored scores

**Every Layer-2 `val_score` in every existing run artifact was computed on the leaky basis and is
not comparable to a post-fix score.** After this lands, prior Layer-2 selections cannot be used as
a baseline for anything. Record the change with date and commit. The Layer-1 scores and all
touchless holdout scores are unaffected.

## 7. Out of scope — do not fix here

The degenerate decision threshold (confusion matrix `[[0,60],[0,140]]` on seeds 42 and 46) is a
SEPARATE defect. ROC-AUC is rank-based and seed 42 still scored 0.7094 with every row predicted
class 1, so leakage does not explain it. Leave it; it will be contracted separately once this lands
and the measurement is clean.
