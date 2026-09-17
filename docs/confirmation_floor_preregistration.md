# Pre-registration — the confirmation floor, and what the first verdict run will surface

**Committed BEFORE the criterion is wired and BEFORE any run that can reach a verdict.**

## 1. The floor — derived from baseline structure, not from the observed score

⛔ **I ALREADY KNOW THIS DATASET SCORED 0.8292 ON CONFIRMATION.** Any floor I choose is therefore
contaminated unless it is derived from quantities fixed independently of that score. It is
derived from two:

| input | value | provenance |
|---|---|---|
| raw pre-transform baseline | **0.6809 ± 0.0009** | V5's own `[Feasibility Probe]`, search partition, measured **before** any training (`/tmp/v5_prod.log` line 9) |
| MDE at the confirmation partition size | **0.0664** | `(z_.975 + z_.80)·√(0.25/n)`, n=445, worst-case p=.5 |

```
floor = raw_baseline + MDE = 0.6809 + 0.0664 = 0.7473
```

> **COMMITTED FLOOR: `threshold_value = 0.7473`, `comparison_mode = ABSOLUTE`,
> `direction = MAXIMIZE`, `metric_id` = the task's primary metric.**

**The rule in words:** a finalist must beat the raw, pre-transform baseline by more than the
smallest difference the confirmation partition can resolve. Anything less is inside the noise
the partition was sized for.

### The trivial floor, derived and stated separately

Majority-class accuracy on the label-valid rows is **0.6483** (positive rate 0.6483, n=2781).

⛔ **0.6809 is NOT the trivial floor.** It is "raw features, no feature engineering"; 0.6483 is
"no model at all". The committed floor of 0.7473 clears the trivial floor by 0.0990 and the raw
floor by 0.0664, which is the intended ordering: **beating majority-class is not evidence, and
beating raw features by less than the MDE is not evidence either.**

### ⛔ Yes, this floor will probably be passed. That is not the same as choosing it to be passed.

0.8292 exceeds 0.7473, so a repeat run likely returns PASS. Stated plainly because the objection
is legitimate and the answer must be on the record:

- **every input was fixed independently of the confirmation score** — the raw baseline is a
  pre-training probe, the MDE is a function of partition size alone;
- **the floor discriminates**: a finalist scoring 0.70, or 0.74, would FAIL. The observed margin
  is 0.0819 above the floor — **1.23× the MDE**, not a rounding artefact but not a landslide;
- **a floor nothing could fail is vacuous**; this one fails anything that does not beat raw
  features by a resolvable margin.

## 2. `derivation_method` — a closed enum, ruled now

| value | meaning |
|---|---|
| `test` | hand-authored in a fixture. The only value that has ever existed. |
| `operator_preregistered` | a human committed the floor before the run. **This package.** |
| `agent_proposed` | a framing agent on the governed path proposed it. Package (b). |

⛔ **An unrecognised value is a VALIDATION FAILURE, not a passthrough.** A provenance field that
accepts anything records nothing.

`evidence_ids` is populated on first real use — referencing this document — because **a
provenance field left empty on its first use stays empty.**

## 3. What the first verdict run will surface — predictions

**Q1 — HIGH. Everything downstream of a PASS verdict executes for the first time outside pytest.**
The terminal-partition gate opens on PASS (`s_confirmation → s_terminal_eligible`), a path no
production run has ever taken. P5's precedent applies: I cannot enumerate what is there.

**Q2 — MEDIUM-HIGH. The terminal partition will be reached and must NOT be evaluated without its
own authorization.** `TerminalEvalLedger` enforces one-shot semantics. This is the first
production exercise of that ledger; a defect here is a protected-boundary defect, not a
convenience one.

**Q3 — MEDIUM. `CustodyBoundary.issue_authorization` runs for real.** It requires
`immutable_lineage_digest=compute_artifact_digest(result)`, and the derivation established it is
constitutionally post-result. Its first non-test invocation is a likely surface.

**Q4 — LOW-MEDIUM. The verdict is PASS and the run completes**, producing the first
end-to-end governed study in this project's history. If so, the artifact it emits is the V-4
acceptance shape that has only ever been produced by `v4_run`, never by V5.

**Q5 — UNPREDICTED SURFACE, stated as such.** Same as P5. The unobserved region is smaller than
last time but not small.

## 4. Constraints on the package

**A criterion arriving after `v5_pipeline.py:489` is REFUSED, not ignored.** The manifest hash
makes a post-commitment swap *detectable*; the package must make a late arrival an **explicit
refusal with a reason code**, so the guarantee is enforced rather than inferable from a hash
mismatch someone would have to think to check.

**Acceptance: a production run reaching PASS or FAIL.** Not `INCONCLUSIVE`, not a test. That is
what closes B-1, and it is what unblocks Stage A — the coverage trace can then observe the
downstream-of-PASS boundary that is currently unobservable.
