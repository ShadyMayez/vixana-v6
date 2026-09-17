# SPEC (designed, NOT queued to run yet) — agents-on vs agents-off ablation

**Status: DO NOT RUN until Contract A and Contract B are landed and verified.**
Running it now would be confounded by the same defects that make the current numbers
uninterpretable, and would answer nothing cleanly.

## Question

Does the LLM agent layer contribute anything once (a) the unconditional family blacklist is fixed
and (b) finalist selection stops being argmax on a noisy point estimate?

This is the real open question. "Does Vixana beat a baseline" is currently answered NO on credit-g,
but that answer is contaminated by two mechanical defects that have nothing to do with the agents.

## Design

Paired, on identical production partitions, seeds 42-46 (extend as seeds accumulate).

- **Arm A (agents live):** pipeline as shipped, LLM councils active.
- **Arm B (deterministic fallback):** identical pipeline with the LLM councils replaced by their
  deterministic fallback paths. Everything else held identical — same splitter, same seed, same
  model portfolio, same HPO budget, same feature plan grammar.
- **Reference arms (already measured):** untuned RandomForest 0.8091 sd 0.0173; AMLB's published
  RandomForest 0.801(0.038).

**Equalise on SCORED CANDIDATES, not on requested trials.** If the two arms reject candidates at
different rates, equal budgets are not equal evaluations, and the comparison silently favours
whichever arm rejects less. State the achieved counts inline with the result.

## Pre-registered analysis

- **Primary:** paired mean difference in holdout ROC-AUC, Arm A minus Arm B, with the MDE stated.
  At n=5 the paired MDE was 0.026-0.060 depending on arm variance; if the observed effect is below
  it, the registered conclusion is "below detection floor", NOT "agents add nothing".
- **Secondary (pre-registered, not consolation):** run-to-run sd per arm. If agents raise variance
  without raising the mean, that is a finding in itself.
- **Sign test** alongside the magnitude test. They disagreed before (5/5 direction at p=0.031 while
  the magnitude test could not decide); report both, never just the favourable one.

## Stop conditions

- If Arm B cannot be run with the councils genuinely disabled — i.e. the "deterministic fallback"
  still calls a model — the ablation is invalid and must not be reported. Verify by execution
  trace, not by reading the config flag.
- If either arm's finalist family distribution is dominated by the fallback learner, Contract A did
  not fully land; stop and re-open it.

## Cost

10 pipeline runs at roughly 35-40 min each = about 6 hours. Queue after Contract B verification.
