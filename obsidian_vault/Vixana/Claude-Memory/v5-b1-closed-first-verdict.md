---
name: v5-b1-closed-first-verdict
description: B-1 closed at dbe036e — the governed path produced its first real confirmation verdict (PASS 0.8292 vs floor 0.7473), terminal declined and unspent
metadata:
  type: project
---

**B-1 CLOSED 2026-08-18, commit `dbe036e`.** The first time V5's governed path has
produced a confirmation **verdict** rather than `INCONCLUSIVE`.

## V5 acceptance run

```
status               COMPLETED          <- the completion signal
passed_line_230      True
wall_seconds         2331.6
confirmation         PASS   0.8292  vs committed floor 0.7473
failure receipt      ABSENT
```

Evidence: `.claude/codex-artifacts/v5_acceptance/` (gitignored, durable).
⛔ `/tmp` was cleared **three times** during this work and destroyed evidence twice.
Nothing that must survive goes there any more.

⛔ **COMPLETED *and* no failure receipt together mean PASS. Either alone does not.**
An earlier truncated run had no failure receipt because it never reached
confirmation; reading that as PASS would have manufactured a verdict from a
half-finished run.

## Terminal evaluation: explicitly declined, one-shot unspent

`s_confirmation → s_terminal_eligible` reached; **`s_terminal_eval` 0 occurrences**.
Eligibility is real and recorded; only the evaluation was declined, so
`record_evaluation` never fired. Reason written into the run artifacts so the
ledger's untouched state is **attributable rather than inferred**.

⛔ First draft of the stop set a config key **nothing read** — it would have logged
"declined" while proceeding to terminal anyway. *A stop that depends on nothing
going wrong is not a stop.*

## Gate

`14 failed / 844 passed / 3 skipped / 2 deselected` in 1375.24s.
**Failing test IDs byte-identical to the baseline** — `delta_ids.txt` 0 bytes.

⛔ The naive diff was NON-empty and that was a false alarm: the baseline was
captured with `-q`, the diagnostic ran `-vv`, which appends ` - <reason>` to each
FAILED line. **The FAILED line is a proxy for test identity, and a format change
altered the proxy without altering the reality.** Strip the suffix before
comparing.

## Codex sandbox incident — UNRESOLVED, not a deadlock claim

A gate run inside Codex's nested `bwrap` sandbox **stalled at 58%** for 2.5 hours:
32 Python threads in `futex_do_wait`, 0.0% CPU, no subprocess children, log frozen
at 577 bytes. `SIGINT` on the tree cleared it; no escalation needed. Snapshots
preserved in `.claude/codex-artifacts/gate/`.

The same suite then ran **clean on the idle host in 22:55**. So it is **not** a
hanging test.

⛔ **Recorded as UNRESOLVED sandbox behaviour. Do not claim a root cause from one
occurrence** — n=1 stalled inside the sandbox, n=1 clean outside it.

Also corrected: I earlier concluded "Codex reaps its detached children." **That was
wrong.** This stalled process was Codex-launched and survived 2.5 hours after its
session ended. The one reaping I saw was a dispatch dying with a dropped
connection, not a general property.

## What B-1 was

A **judge with no producer** — [[agent-loop-unused-ceiling]]'s shape one layer in.
The consumer was complete and reachable; nothing constructed the value, so
`criterion_ref` was always `None` and `CONFIRMATION_UNCOMPUTABLE` was the only
reachable outcome.

The floor (`0.7473 = raw 0.6809 + MDE 0.0664`) was pre-registered at `30ee519`
**before the producer existed**, from inputs fixed independently of the observed
score. `derivation_method` is now a closed enum
`{test, operator_preregistered, agent_proposed}` — an unrecognised value is a
validation failure, because *a provenance field that accepts anything records
nothing*.

## Standing

**No protected entitlement consumed. V-6 protected confirmation NOT started.**
Terminal evaluation remains reserve-then-evaluate with no compensation path
(`docs/TICKET-terminal-ledger-ordering.md`) and gets its own turn.

See [[v9-framing-closed]], [[v8-authority-boundary]], [[v6-cohort-result]].
