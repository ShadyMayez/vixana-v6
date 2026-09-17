# T-070 — `GroupStatTransformer` generality: pre-commitment

**Written BEFORE any change. Owner-ruled package; P8 stays open behind it.**

## The design question was NOT escalated because it is derivable

The owner's constraint: *"derive whether the path should run at all... If the answer isn't
derivable from the spec, bring it rather than picking one."* It is derivable, from three
independent places:

**Master plan §7.4 (Stage 1 Feature Scientist) — the governing rule, quoted:**
> **Rule:** The proposal can be dataset-specific in its selected columns, but the method and
> transform definition must be general.

**§7.4 Purpose:** *"Propose **bounded** semantic and statistical feature hypotheses that can
transfer across datasets."*

**Start Here brief:** *"Do not hardcode ... columns ... into static prompts or engine logic.
Dataset-specific values belong in a committed study manifest."*

**§7.3** names *"position-based leakage"* as a dataset-specific mistake the system must prevent —
while `GroupStatTransformer.__init__` defaults `group_col="Position"`.

## ⛔ ONE root cause produces BOTH defects

The transform **decides its own columns by name-scanning `X.columns`** instead of receiving them
from the proposal:

    height_col = next((c for c in X.columns if "height" in c.lower()), None)   # :1065
    weight_col = next((c for c in X.columns if "weight" in c.lower()), None)   # :1066
    if height_col and weight_col:
        for col in self.feature_cols_:                                          # <- ALL of them
            if pd.api.types.is_numeric_dtype(X[col]): ...Ridge().fit(...)

> **Because it guesses its inputs, it must guess by NAME (dataset-specific). Because it has no
> proposal telling it which columns matter, it takes EVERY numeric column (unbounded).**
> Capping the column count would fix the symptom and leave the coupling; removing the substring
> gate alone would leave the unbounded loop. They are the same defect seen from two sides.

**The domain leakage is not one line, it is the class:**

| site | dataset-specific artifact |
|---|---|
| `__init__` | `group_col: str = "Position"` |
| docstring | *"composite **RAS** indices"* — Relative Athletic Score, a draft-scouting metric |
| `:1063` comment | *"faster than expected for size"* — a scouting concept |
| `:1065-66`, `:1158-59` | `"height"` / `"weight"` substring gates (4 sites, all in this file) |

## The mechanism already exists and is being bypassed

`FeatureProposal` (`context_packet.py`) already carries **`required_columns`**, and §7.4 specifies
`FeatureCandidate` records with *"required columns by semantic role"*. **The transform ignores the
typed proposal and scans instead.** The fix connects existing infrastructure rather than building
new.

## Scope — what this package does and does not do

**DOES:** make the transform definition general — columns supplied explicitly, no name-matching,
no domain defaults; bound the residual-model loop by construction (it operates on the columns it
is given).

**DOES NOT:** cap or truncate a feature count as a fix; touch the circuit breaker (owner-barred);
touch T-069 (ships separately, no dependency); attempt P8's yield measurement.

## Pre-registered acceptance

1. **No name-based column selection remains** in `data_transforms.py` — asserted by an AST/source
   check, not a grep for the strings (0-NAME: a comment containing `"height"` must not satisfy it).
2. **`group_col` has no dataset-specific default.**
3. **The residual loop's input set comes from an explicit parameter**, so its size is a function of
   the caller, not of `X`'s width.
4. **Discrimination proof:** a dataset whose columns are renamed (`Height_cm` -> `col_a`, etc.)
   must produce the **same** transform behaviour when the same columns are passed explicitly, and
   the **current** code must produce different behaviour on it. Renaming changing the result is the
   defect; the proof must show the change is gone.
5. **Gate: 9 failed, zero new, zero fixed**, `status != runner_error`, digest stable.

## Pre-registered branches

| outcome | licenses | does NOT license |
|---|---|---|
| Transform generalised, gate 9, rename-invariance proved | T-070 closed; proceed to T-069 | any claim that Stage 4 yield is now measurable — that is P8's question |
| Gate shows NEW failures naming this transform | tests encode the dataset-specific behaviour; **report which**, because that makes the coupling a specified behaviour and needs a ruling | silently updating those tests |
| ⛔ Removing the path changes production scores | the transform was contributing signal on THIS dataset; a general replacement is a separate design question | keeping the coupling because it scores well — §7.4 is not conditional on accuracy |
| No caller supplies the columns | the proposal->transform wiring is the real gap; **that is P5-c/P5-d's subject**, and T-070 stops at the seam | building a new proposal path inside T-070 |

## Stated limits (0al)

- This does not make the engine dataset-general. It removes **one** class of coupling in **one**
  file. T-012 (custodian hardcoding 1780/445/556) remains open and is the same class.
- The rename-invariance proof tests the transform, not the pipeline.
- Whether Pass B's residual idea is a GOOD feature-engineering strategy is **not** settled here —
  only that its current form violates §7.4. A bounded, proposal-driven version may still be
  worthless, and that is a measurement question, not this package's.


---

# ⛔ OWNER RULING — SPLIT: general method, dataset adapter

Branch 2 fired: the dataset-specific behaviour is **specified by tests, by name** —
`Sprint_40yd_hw_residual` (`test_schema_extensions.py:88`), `Sprint_40yd_z_by_Position`
(`test_accuracy_upgrades.py:45`), 7 files. **Second collision with the same test:** the block was
deleted once on 2026-08-09, reverted at `f9d8918`, repaired at `8eb8884`, because the premise "a
feature family that has never once executed" was false. It executes; that is now measured
(2,173 fits). The measurement sharpens the conflict, it does not resolve it — hence the ruling.

**Ruled:** generalise the transform DEFINITION; move `height`/`weight`/`Position` **selection**
into dataset-specific configuration, per the Start Here brief (*"dataset-specific values belong in
a committed study manifest"*). Tests keep asserting the NBA names, but drive them **through
configuration, not through engine name-matching**.

**Consequence for the generated suffix:** `_hw_residual` is itself dataset-specific naming, so the
suffix becomes a supplied parameter. Engine general; name from config. A test asserting
`Sprint_40yd_hw_residual` then passes because it CONFIGURED that, not because the engine guessed.

**This is the discrimination that matters:** after the change, renaming the dataset's columns must
change nothing when the same columns are passed explicitly — and must break the CURRENT code.
