---
name: v6-arm-capability
description: "V-6's four arms were all inert; the capability instrument that caught it, and the two name-keyed defects found while fixing them"
metadata: 
  node_type: memory
  type: project
  originSessionId: f34d1f46-13a5-46e5-804f-380a1dfd3e79
---

V-6 arms LANDED at `a1d9431` (branch `claude/quirky-wiles-0f77d6`).

**All four arms were non-functional, not three.** A/B/C were
`DummyClassifier(strategy="prior")` fitted and predicted on the same rows,
scoring exactly 0.5. Arm D was found inert by the new instrument: FLAML rejects
`"balanced_accuracy"` as a built-in metric, so every trial recorded
`val_loss=inf`, no estimator trained, `predict()` returned `None`.

**Why the earlier finding missed D:** "Arm D is FLAML 2.6.0, verified not
stubbed" verified *the package*, not *the run*. A dependency being real is a
different proposition from a model being fitted. Generalises beyond V-6.

**Why fairness 9/9 missed A/B/C:** fairness checked budgets, identity delivery
and protected access. No check asked whether an arm *does anything*. A stub
satisfies every fairness condition while measuring nothing. Fairness and
capability are two propositions and must never be combined into one score.

**The decisive check is K-G (step 7b):** inject a feature that determines the
target; a learner's out-of-fold score must move materially, a constant
predictor's cannot, because it never reads a feature. This is the only check
that survives an implementation being renamed, reconfigured, or handed a real
model class it does not use. Reinstating the shipped stub turns K-B, K-F and
K-G red — verified, not assumed.

**Two name-keyed defects found while implementing** (both [[t059-name-keyed]]
family):
1. `/no_think` is a prompt token this Ollama version ignores — `think` is an
   API parameter. The model burned its whole `num_predict` on thinking tokens
   and returned an empty response.
2. Six agent roles that vary only the role *label* in an identical prompt are
   one role billed six times. At temperature 0 all six nominated the same
   candidate and arm C's fitted artefact came out identical to arm B's. The
   remit must differ, not the name.

**Recorded convergence, deliberately not engineered away:** on v6_reg arms A
and C produce the identical fitted artefact. On that study the cohort compares
three distinct systems, not four. Tuning C until it diverged would be fitting
the arm to the answer.

State: capability 8/8, fairness 9/9, isolated scorer 12/12, vocabulary 8/8,
gate 14 failed / 844 passed (baseline-identical). No finalist frozen, no
protected data read, entitlement intact. See [[v4-resume-locators]] and
[[architecture-reality]].
