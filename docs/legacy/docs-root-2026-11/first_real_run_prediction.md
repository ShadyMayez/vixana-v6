# Pre-registration — what the first real run past line 230 will surface

**Committed BEFORE the init tool is written and BEFORE any run.** Same discipline as `390fd71`.

I flagged that the first run outside a fixture would surface something the fixtures have been
papering over. That flag is only worth anything if the expectation is recorded first — otherwise
whatever happens gets absorbed as "expected".

## The prediction

**P1 — HIGH confidence. Confirmation will fail against `target_metric`, not against a
preregistered floor.**

`fcbfaf3`'s own message records this as a known defect:

> *"Confirmation compares against `self.target_metric` where BL21-CLAUSE-17 requires a
> preregistered absolute-floor contract — the retired accuracy-target thinking sitting inside the
> governance layer, where a well-generalising pipeline at 74% is terminated for missing a number
> the project refuses to promise. Ticketed T-018 with T-016."*

The drivers pass `target_metric=0.90`. V-6's confirmation measured balanced accuracy **0.6240**
on this dataset's classification task. **I expect `ConfirmationFailedError`**, a signed
`ConfirmationFailureReceipt`, and the terminal audit correctly gated off.

⛔ **If that happens it is NOT a failure of the run.** It is the pipeline working, reaching the
governance layer, and being terminated by a threshold the project has already ruled wrong. It
would be the **first execution of T-018's defect outside a test.**

**P2 — MEDIUM. The trusted-keys registry will be exercised for verification for the first time
outside a fixture,** and `derive_evaluator_key_id(pub) == key_id` will be checked against a
registry written by the new init tool rather than by a test. A mismatch in how the init tool
derives the id is the most likely single point of breakage in the package itself.

**P3 — MEDIUM. Runtime will be long enough to matter.** Ollama in the S1↔S2↔S3 loop over 3,477
rows with HPO. If it exceeds a few hours the run needs checkpointing before it is repeatable —
the same lesson as the three killed V-9 runs.

**P4 — LOW-MEDIUM. The `Id` column reaches every model** (`TICKET-id-column-as-feature`,
DEMONSTRATED). Already known; listed so that observing it is not mistaken for a new finding.

**P5 — UNPREDICTED SURFACE, stated as such.** The trace showed the run terminating at callable 3
of 1009 definitions. **Essentially the whole pipeline is unobserved from a live run.** I cannot
enumerate what else will break, and I am not going to pretend a list is complete.

## What each outcome licenses

| outcome | reading |
|---|---|
| P1 occurs | T-018 confirmed live; the package still CLOSES — acceptance is execution past line 230, not a successful study |
| P1 does not occur | either the threshold was met (surprising, and worth its own look) or confirmation was not reached — a different finding |
| P2 occurs | a defect in the init tool, fixed inside this package |
| nothing surfaces | the flag was wrong. **Informative, and recorded as such.** |

⛔ **Acceptance does not require the study to succeed.** It requires
`V5Pipeline.run()` to execute past `v5_pipeline.py:230` under an operator configuration with no
pytest involved. A run that reaches confirmation and is terminated by T-018 has passed line 230
by roughly the entire pipeline.
