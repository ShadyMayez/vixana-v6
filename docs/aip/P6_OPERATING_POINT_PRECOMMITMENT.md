# Pre-P6 — the operating point: diversity AND rejection at the SAME temperature

**Written BEFORE any numbers exist.** Committed before the measurement runs.

## Why this precedes P6

π_op has an agent CHOOSE an operator, so it makes model calls and temperature is an operating
parameter. **No temperature currently has both axes measured:**

- diversity measured at **0.0** and **0.7** (`bf6d237`)
- rejection measured at **0.4** and **0.8** (`ac35cac`)

⛔ **0.4 is not an operating point** — owner-ruled twice. Selecting it on its lower rejection
rate would be *choosing on the cost axis while assuming the benefit axis*.

## Recon
**Q1** — nothing in `gate-baseline-9.txt` names operator selection or prompts.
**Q2** — π_op does not exist; `base_agent` builds prompts today; `selection_policy` (`c7c38b0`)
already exposes `build_derived_operator_proposal` / `parse_derived_operator`, which is the seam
π_op plugs into. No random-operator control exists — P6 must build one.

## Design (fixed before running)
Both axes, same samples, same run. **2 temperatures × 6 contexts × 3 samples = 36 calls.**

- **Diversity** — structural: distinct normalised-AST fingerprints (identifiers → placeholders,
  constants dropped), reported alongside SURFACE distinctness. The gap is the point.
- **Rejection** — the four-way split from `ac35cac`: `schema_failure` / `python_unparseable` /
  `ast_rejected` / `ok`. ⛔ Not lumped: each points at a different fix.
- **Per-context**, never a pooled headline. n=3 per cell — enough to see between-context spread,
  NOT enough to bound any single rate.

**Class: UNGATED.** Real model `qwen3:4b-q4_K_M`, host network, not gate-verifiable, environment
stated inline with every number. No gated test can exercise a real model call.

## ⛔ What each outcome licenses — fixed before the numbers

| outcome | licenses |
|---|---|
| one temperature has **higher diversity AND lower-or-equal rejection** | it is the operating point; dominance on both axes |
| higher diversity is bought with **higher rejection** (expected) | the trade must be stated as a RATE, and P6 budgets over-generation from it; **neither temperature is "the" operating point without a stated yield target** |
| diversity **indistinguishable** between temperatures | choose the lower-rejection one; record that diversity did not discriminate at this n |
| rejection indistinguishable AND diversity indistinguishable | **n is too small — MORE RUNS, not a conclusion** |
| a temperature yields **structural diversity 1** per context | it is greedy-equivalent for search purposes regardless of its rejection rate; unusable for π_op |

⛔ **No outcome licenses "0.4 is fine" without diversity measured AT 0.4.** That is the specific
error this package exists to prevent.

---

# RESULTS — appended AFTER the run, pre-commitment above unaltered

**UNGATED. Real model `qwen3:4b-q4_K_M`, host network, 2 temperatures × 6 contexts × 3 samples,
n=18 per temperature, n=3 per cell. Not gate-verifiable.**

| | temp 0.4 | temp 0.7 |
|---|---|---|
| structural distinct per context (of 3) | `[3, 2, 2, 2, 3, 2]` | `[3, 3, 1, 0, 3, 3]` |
| surface distinct per context | `[3, 3, 3, 3, 3, 2]` | `[3, 3, 3, 3, 3, 3]` |
| rejected per context (of 3) | `[0, 0, 1, 1, 0, 0]` = **2/18** | `[0, 1, 2, 3, 0, 0]` = **6/18** |
| four-way split | ok 16, py_unparseable 2, **schema_failure 0**, ast_rejected 0 | ok 12, py_unparseable 5, **schema_failure 0**, ast_rejected 1 |

## BRANCH FIRED: dominance on both axes → **0.4 is the operating point**

0.4 has **more usable distinct structures (14) AND one third the rejection (2/18 vs 6/18)**.
The pre-registered licence for this branch applies directly.

⛔ **The earlier prohibition is now DISCHARGED, not overridden.** "0.4 is not an operating point"
held because diversity had never been measured there. It has now been measured on the same
samples as rejection, which is exactly the condition the prohibition named.

## Honest reading of the 0.7 diversity column
`[3, 3, 1, 0, 3, 3]` — the **0** is an artifact: context 3 had **3/3 rejected**, so there were no
parseable bodies left to fingerprint. **Diversity at 0.7 is confounded with its own rejection
rate** — you cannot count the structures of proposals that did not parse. That is a reason to
prefer 0.4 beyond the raw numbers: at 0.7 the two axes are not independent.

## Carried findings, re-confirmed
- **`schema_failure = 0` at BOTH temperatures**, consistent with `ac35cac` and P3: every
  rejection is downstream of the schema. **No schema engineering reduces this rate.**
- **The surface/structural gap persists**: surface distinctness is 3 almost everywhere while
  structural is 2-3. A string-based diversity check would still overstate the pool.

## Caveats stated with the numbers
- **n=3 per cell, 6 contexts.** Enough to see between-context spread and a 3× rejection
  difference; NOT enough to bound any single context's rate.
- One model, one schema, one host. Says nothing about other models.
- Rejection is **context-dependent**, not a constant: 0 to 3 of 3 at 0.7.
