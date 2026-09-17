# CONTRACT E — replay unary transforms, and stop the silent zero-pad

**For antigravity to implement. Claude Code does not edit backend/.**

Unlike Contracts A-C, this one rests on a **fully traced mechanism confirmed by a control run**, not
a hypothesis. Evidence: `ROOT_CAUSE_FOUND_log1p_zero_padding.md`.

## The chain, all five links verified

1. **Fit** — `data_transforms.py:570-585` creates `log1p_{c}` when `abs(skew(c)) > 1.0`:
   ```python
   if abs(s_skew) > 1.0:
       log_name = f"log1p_{c}"
       self.df[log_name] = np.log1p(np.abs(s.values))
   ```
   The column lands in `fitted_feature_names_`.

2. **No replay entry is recorded.** `_capture_fitted_transform_state` records
   `physics_unit_policy`, `dynamic_pairs`, `group_features`, `frequency_features`,
   `target_encoding_features` — and `_generated_dynamic_pairs` only ever appends BINARY ops
   (`div`, `mult`, `ndi`). **Nothing captures unary transforms.**

3. **Replay skips them.** `data_transforms.py:535-536`:
   ```python
   if replay_state is not None:
       for c1, c2, operation in replay_state.get("dynamic_pairs", []):   # binary only
   elif len(num_cols) >= 2:
       # the fit path -- the ONLY place log1p_* is ever created
   ```
   On a holdout transform, `log1p_*` is never created.

4. **Schema padding fills 0.0** — `data_transforms.py:1137-1141`:
   ```python
   for col in self.fitted_feature_names_:
       if col not in res.columns:
           default_val = 1 if "_freq_tier" in col else 0.0
           res[col] = default_val
   ```

5. **The correct fill is then bypassed.** `Layer2PipelineWrapper` holds
   `num_fill_values["log1p_credit_amount"] = 7.668`, but applies it only when the column is
   ABSENT. Step 4 made it present-and-zero.

**Measured effect (seed 42):** `log1p_credit_amount` train mean 7.730 -> holdout mean 0.000,
coefficient -0.707, contributing **+6.97** to the mean logit. Total shift +7.83 against intercept
+1.19 saturates the sigmoid; every holdout row is predicted class 1, giving the observed
`[[0,60],[0,140]]` and holdout 0.7020.

**Control (seed 43):** same bug, different column zeroed, shift only +1.081 -> sigmoid ~0.906 ->
`[[14,46],[2,138]]`, holdout 0.8174. The predicted saturation matches the observed matrix in both.

## Required change

**Part 1 (the trigger) — capture and replay unary transforms.**
- At fit time, record every unary transform actually applied, e.g.
  `state["unary_transforms"] = [{"source": "credit_amount", "op": "log1p", "output": "log1p_credit_amount"}, ...]`.
- In the replay branch, apply each recorded unary transform to the incoming frame using the SAME
  formula as the fit path (`np.log1p(np.abs(values))`), so the holdout column carries real values.
- The skew test must NOT be re-evaluated at replay time. Which features exist is a fit-time
  decision; recomputing it on a different partition is what makes the feature set data-dependent.

**Part 2 (the amplifier) — make the pad safe even when Part 1 is complete.**
- At `data_transforms.py:1137-1141`, when padding a missing fitted column, use the fitted fill
  value (the median already stored in `num_fill_values` / the executor's fit state) instead of a
  bare `0.0`, and log a WARNING naming the column, its fitted mean, and the fill used.
- If a padded column's fitted mean is far from the fill actually applied, that must be a WARNING at
  minimum. A count-based threshold is NOT acceptable here: two columns were sufficient to saturate
  the sigmoid. **Severity is magnitude, not count.**

## Acceptance — the discriminating test is mandatory

**Required test (must FAIL on current code):** fit the executor on a frame containing a
strongly right-skewed numeric column, so `log1p_<col>` is created. Then `transform()` a separate
holdout frame with the same schema and DIFFERENT values. Assert:
- `log1p_<col>` is present in the output, AND
- its values equal `np.log1p(np.abs(holdout[<col>]))` elementwise, AND
- **its mean is NOT 0.0** and is close to the holdout's own computed value.

On current code this fails: the column comes back all zeros. Record the pre-fix measured mean in a
comment so a regression is visible.

**Additional required tests:**
- Padding a genuinely missing column logs a warning and uses the fitted fill, not 0.0.
- A fitted frame with no skewed columns produces no `unary_transforms` entries and still transforms
  cleanly (no crash on the empty case).

**Gate:** full suite failing set must remain exactly the 28 pre-existing items in
`AUDIT_findings_from_antigravity.md`.

## Constraints

- Do NOT re-evaluate skew, or any other data-dependent feature-selection test, during replay.
- Do NOT modify `docs/handoff/`, `scripts/run_openml_benchmark.py`, `scripts/paired_arm_evaluation.py`,
  `scripts/diagnose_layer2_optimism.py`, or the Contract D instrumentation.
- Do not change `_evaluate_holdout`'s signature (this broke three confirmation-gate tests last time).

## Boundary note — measurement-affecting

This changes the holdout feature values for every run in which a unary transform was fitted.
Holdout scores before and after are NOT comparable. Record date and commit. Expect Vixana's
run-to-run sd (currently 0.047 vs an untuned RandomForest's 0.017) to FALL if severity was indeed a
lottery over which column got zeroed — that is the pre-registered prediction, and it is measured
with `scripts/paired_arm_evaluation.py` across seeds 42-46, not on a single seed.
