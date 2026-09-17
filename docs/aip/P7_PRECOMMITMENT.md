# P7 pre-commitment — the blocking critic

**Written BEFORE any implementation.** Committed first.

## Recon

**Q1 — what is already failing that says this?**
`tests/backend/test_stage5_mismatch_audit.py::test_mismatch_auditor_detects_target_leakage`,
in the failing 9. It names **leakage** — one of P7's five rejection classes.

⛔ **It is a BOUNDARY, not a lead.** Stage 5a is on the permanently-agent-free list: *"If an
agent reaches any of these, the governance claim is void."* The one failing test naming P7's
subject sits on a path P7 **must not touch**. Written here explicitly because anyone reading the
failing set later will have the same instinct and needs the prohibition, not the omission.

**Q2 — does a critic exist in parts?** Yes, and one is **already blocking**:

    stage4_code_lab.py:192   ast_ok, ast_reason = validate_code_ast(code_body)
                             if not ast_ok:
                                 cand.status = "ast_rejected"
                                 tree.append(cand); continue     # <- BLOCKS, does not annotate

Other critic-shaped modules (`agent_kernel`, `agent_loop`, `hardcore_controller`) are on the
unreachable chain already filed under AGENT-KERNEL-DELETION-001.

**Q3 — what legitimately satisfies a rejection count, outside tests?** At production settings
almost nothing: the code path's measured invalid rate is **0/8 at temperature 0.0** (P3-b census,
production default), 2/24 at 0.4, 7/24 at 0.8. **A zero rejection count would mean "nothing
invalid arrived", not "the critic is broken" — and counting cannot separate those at any n.**

## Subject — the FOUR classes with no checker

⛔ **NOT validity.** The AST validator covers it, blocking, by construction. Building a critic to
re-check it would be a second implementation of a working guard — the divergence this codebase
produces by default. P6 already showed the agent's contribution *is* validity (0/20 invalid
instances); validity is now covered from two directions.

> **What is NOT covered is whether a VALID proposal is a SOUND one.**

P7's subject: **leakage, overfitting, invalid inference, insufficient evidence.**

## ⛔ Acceptance is a CONTROL, not a census

A census cannot work at a zero natural rate. The acceptance is a discrimination proof:

1. **Per class, separately.** The four are distinct capabilities sharing one verdict field. A
   critic that catches leakage and misses overfitting **passes a pooled test**. Four proofs.
2. ⛔ **Known-invalid fixtures must be invalid for a DERIVABLE reason, never by assertion.** A
   proposal labelled "leaky" because it is called leaky proves nothing. Each fixture's defect
   must be measurable — a feature computed from the target, a statistic fitted across a fold
   boundary — so the FIXTURE'S OWN validity is checkable.
3. ⛔ **THE INVERSE CONTROL IS MANDATORY.** A critic that rejects everything catches every
   planted defect and is worthless. Known-valid proposals must be ADMITTED. The valid arm is
   what makes the invalid arm mean anything — the same reason CONTROL comes first in every attack.

## Constraints

- **Blocking, not annotating.** The verdict removes the candidate from admission, following the
  `stage4_code_lab.py:192` pattern already in the codebase.
- **Routing is settled and not re-litigated:** critic → supervisor,
  `AgentDecision.verifier_result_ids` as REFERENCES, never embedded.
- ⛔ **If P7 compares arms** (critic-on vs critic-off, agent-critic vs rule-based): **equalise on
  SCORED CANDIDATES, not requested proposals** — `P6-EQUAL-BUDGET-COLLAPSE-001`, now in the
  loop's `rules.md`. This is the first package after that rule that could break it.
- **Evidence class inline on every number.** The discrimination proof is GATED (deterministic
  fixtures, mock brain). Any real-model measurement is UNGATED and says so.

## Stop conditions

- If a class's known-invalid fixture cannot be made derivably invalid, **that class is not
  testable and P7 reports it rather than asserting a fixture.**
- If the inverse control fails — valid proposals rejected — the critic is a reject-everything
  guard and the package stops regardless of its catch rate.


---

# ⛔ SUBJECT AMENDED — owner-ruled after Codex refused the original

Codex refused to implement against Stage 4 and was right. Four independent reasons, derived:

- `CodeFeatureCandidate` carries `code_body` + `rationale` and **nothing else** — no evidence
  refs, no claims, no typed provenance. Three of four classes are UNDERIVABLE there.
- P5-c's Pass A/B machinery works on typed `FeatureOperator`; Stage 4 admits **arbitrary
  sandboxed code**. No mapping.
- `Stage4CodeLab` has no supervisor input and emits no `AgentDecision`; the settled
  `verifier_result_ids` route lives in barred `agent_loop.py`.
- **The target is stripped before Stage 4 execution**, so a leakage candidate fails EXECUTION
  rather than being critic-rejected — the one derivable class could not prove admission control.

**SUBJECT IS NOW `FeatureProposal` at the `feature_experiment` admission seam.** All four
classes derivable from fields that already exist:

| class | fields | |
|---|---|---|
| leakage | `formula_or_spec`, `required_columns` | SUPPORTED |
| overfitting | `formula_or_spec`, `validation_requirements` | SUPPORTED |
| invalid inference | `source_references` | SUPPORTED |
| insufficient evidence | `source_references`, `rationale`, `missing_signal` | SUPPORTED |

`formula_or_spec` carries a typed `FeatureOperator` as of `c7c38b0`, so P5-d's fold-locality
machinery is directly reusable. Live path: `v5_pipeline:176,806 → iterative_feature_research:116
→ feature_experiment:128,159`.

**Rejected alternative:** extending `CodeFeatureCandidate` to carry the needed fields. It would
**build the fields specifically so a critic could check them — a guard whose subject was designed
backwards from the guard.** It would pass every discrimination proof and mean nothing.

## ⛔ PATH DISCONTINUITY — recorded, not absorbed

> **P6 measured typed operator instances at the Stage 4 code path. P7 measures feature proposals
> at the `feature_experiment` seam. NEITHER RESULT TRANSFERS TO THE OTHER'S PATH.**

Anyone combining them into "the agent produces valid, sound proposals" is combining two
measurements of two systems.

## ⛔ NEW CONSTRAINT — admission control asserted ON THE SEAM

Codex's refusal named the defect this prevents: *a standalone fixture-only critic could pass all
four discrimination tests while not controlling production admission — the exact annotating
result the contract forbids.*

**The critic's `fail` verdict must be PROVED to remove a proposal from the production admission
path**, by the same shape as Stage 4's `continue`, **asserted on the seam, not on the critic in
isolation.** A critic that rejects correctly in a fixture and annotates in production is the
whole failure mode.
