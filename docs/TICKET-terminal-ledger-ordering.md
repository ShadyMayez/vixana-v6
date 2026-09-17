# TICKET — terminal evaluation is RESERVE-THEN-EVALUATE with no compensation path (open)

**Derived 2026-08-15 while assessing whether the confirmation acceptance run could safely
proceed to terminal. Separate from T-006 — a distinct ordering property, not the same defect.**

## The property

`v5_pipeline.py`:

```
1601   self.terminal_eval_ledger.record_evaluation(key, None, outcome="success")
...
1615   holdout_score, holdout_error = self._evaluate_holdout(result, df_holdout, target_col)
```

**The ledger is marked `success` BEFORE the evaluation runs.** If `_evaluate_holdout` then
raises, the one-shot is spent on an evaluation that produced nothing. There is no compensation
path — nothing un-marks it, and `record_evaluation` refuses any later attempt with the same
`request_key`.

## ⛔ This is DEFENSIBLE, and it should be a stated decision rather than an artifact of line order

Reserve-then-evaluate is the **crash-safe direction**. V-8's `Z-E` required exactly this: *a grant
reserved before a crash cannot be redeemed after recovery*, so a crash between reservation and
completion cannot yield a second outcome. Evaluate-then-record would make a crash mid-evaluation
produce a silent second attempt, which is the worse failure.

**The trade is: one lost one-shot on a failed evaluation, versus a possible second protected
outcome.** The current order chooses correctly.

⛔ **It is ticketed because it is currently implicit.** Left as an artifact of which line comes
first, it reproduces the shape catalogued eight times in
`docs/v6/TICKET-id-column-as-feature.md` — a property the code has, that no record states, that a
later reader could reorder without knowing what they were trading.

## Exposure, bounded

The terminal partition is reached **only on a PASS confirmation outcome**
(`v5_pipeline.py:1594-1597` raises otherwise). So the exposure is bounded to runs that would
otherwise succeed — a failed or inconclusive confirmation never reaches the reservation.

## What would close it

A stated decision recording the trade, and either:
1. accept it as-is with the rationale in the code, or
2. a compensating record — an explicit `outcome="reserved"` that is promoted to `"success"` only
   after the evaluation returns, with recovery treating `"reserved"` as spent.

⛔ Option 2 is **not obviously better**: it reintroduces the question of what a crash between
reservation and promotion means, which is the problem reserve-then-evaluate was solving. Requires
a ruling, not a fix.
