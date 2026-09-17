# Competitive Accuracy Plan, Phase F — agents vs strengthened baseline

Dispatch contract, written during the Codex outage (see [[P9G]]). §0 recon for this phase
done this session (previously not started).

## §0 recon, derived from bytes and standing memory

Phase F's premise is "measure agents against the baseline Phases A-E produce" — it is
therefore **structurally blocked on A-E landing**, not just sequenced after them by plan
order. There is no strengthened baseline to measure against until at least one of A/C/E
lands a real capability change (B and D are verification-only per this session's recon,
they don't strengthen anything new).

**Standing ceiling that governs this phase's design, already in the record
([[agent-loop-unused-ceiling]]):** `agent_loop` has NO production caller; every prior
V-6..V-9 agent-vs-baseline result ran on `v6_arms`, not `agent_loop`, and `v4_run` is
incompatible at the role seam. Any Phase F evaluation harness MUST target `v6_arms` (the
actually-called path) unless a separate package has since connected `agent_loop` to
production — re-derive this from bytes at dispatch time, do not assume the ceiling still
holds without checking, since Phase F may land well after this session.

**Standing ceiling on agent-layer reliability
([[r0-realignment]] / T-067 in [[tickets]]):** approximately 1 in 3 agent calls returned a
fallback, undetectable in artifacts, as of the last measurement. Any Phase F comparison
must either re-measure this figure fresh or explicitly caveat results with it — an
agent-vs-baseline comparison run on a degraded agent layer without disclosure repeats the
exact defect [[v7-role-ablation]] and [[v7b-deliberation]] already carry a warning about.

## Scope (provisional — cannot fully close until A/C/E land)

1. Re-run the existing `v6_arms` agent-vs-baseline harness (the one used for
   [[v6-arm-capability]], [[v7-role-ablation]], [[v7b-deliberation]]) against whichever of
   Phases A/C/E have landed by dispatch time, producing a fresh baseline score.
2. Re-derive the agent-layer fallback rate fresh (do not reuse the stale "1 in 3" figure
   silently) before reporting any agent-vs-baseline comparison.
3. Report: does the agent layer's advantage (if any, per [[v7-role-ablation]]'s finding
   that it was search-structure, not deliberation) survive against a strengthened
   non-agent baseline, or does it close.

## Closed test list

Cannot be fully closed until Phases A/C/E's actual landed scope is known — a closed test
list against an unlanded baseline would be re-spelling a guess as a commitment. This
contract's own closed item is:

1. `test_phase_f_blocked_until_at_least_one_strengthening_phase_lands` — a structural
   check (not a pytest gate item, a dispatch-order assertion) that Phase F's dispatch is
   refused if none of A/C/E have a landed commit at dispatch time.

## Stop conditions

Do not dispatch Phase F's actual measurement work until at least one of Phases A, C, E has
landed. Do not reuse a stale fallback-rate or agent-loop-caller assumption without
re-deriving it fresh — both are named standing ceilings, not settled facts.
