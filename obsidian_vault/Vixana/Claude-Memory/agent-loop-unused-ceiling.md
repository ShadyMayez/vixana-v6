---
name: agent-loop-unused-ceiling
description: agent_loop has no production caller — every V-6..V-9 result ran on v6_arms, bounding all of them; and v4_run cannot be re-expressed as a loop driver because the tool seam is role-blind
metadata:
  type: project
---

**Derived 2026-08-14 by AST import analysis. Recon at `57a8308`, ceiling at `0dc1ed5`.**

## The ceiling on every result this project has produced

`backend/brain/v5/agent_loop.py` **has no production caller.** Every experiment that produced a
result ran on `v6_arms.py` or a descendant, all with **zero governed-path imports** — governed
at the custody and gateway layer, bypassing the reasoning plane entirely.

> **V-6, V-7, V-7b and V-9 are sound for the harness they ran on. NONE is evidence about the
> agent loop.** Every "deliberation" finding is a finding about `v6_arms`, which selects from
> lists and has no proposal channel.

This does not invalidate [[v7b-deliberation]]'s 1.58× — **it bounds what it measured**: adaptive
selection within a closed candidate set.

This is the **0as pattern at architecture scale** — the largest instance the project has
produced, and why V-6→V-9 all succeeded while the loop sat inert.

## Why v4_run cannot simply be re-expressed as a loop driver

**The tool seam is role-blind.** `tool_runner: Callable[[TaskEnvelope, Proposal], list[dict]]`
cannot carry a role; `v4_gateway.call_tool` authorizes on role and `v4_run` makes 15 calls across
7 roles. That is a signature change, not plumbing.

**And the cardinality mismatch is a false-ceiling generator** — the finding underneath the
finding. If one injected callable performs all 15 gateway calls internally, C-2's "all 15 tools
exercised through the canonical gateway" becomes true of *the injected function*, not the
governed path: loop is a pass-through, gate still green, governance moved where the gate cannot
see it. **That is what a bridge-first approach would have built**, which is why recon before
design earned its keep here.

## Ruling: option (b)

Teach `v4_run` to source its proposal from `brain.reason` while keeping its own gateway calls.
No loop signature change; `v4_run` stays the governed path so C-2..C-7 keep measuring what they
measure. Constraints: proposal **typed and validated before any gateway call** (a free-form dict
reaching `call_tool` routes around authorization), and the agent supplies **content only** —
never role, tool selection, or custody. *A proposal channel is not an authority channel.*

## Two more instances of the recurring shape

- **6th** — `TICKET-arm-d-nondeterminism` header said OPEN for a day after option C landed.
- **7th** — `agent_loop.py:440` docstring says *"through a single gateway"*; the module has zero
  gateway tokens. Found inside the recon investigating that module.

## Also on the record: a correction I declined to make

I reported the "59 → 14" figure as the plan's and stale. **It is in neither.** Not in the plan
(which explicitly forbids forced targets), and where it does live — two instruments — both are
already SUPERSEDED with named successors and were correct when written. Editing them would have
breached the 2026-08-12 standing rule against rewriting frozen checks. **The error was my
characterisation, not the artifact**; recorded at `0dc1ed5`. Second time this session that
declining an instruction was correct.

See [[v9-framing-closed]], [[v8-authority-boundary]], [[v6-cohort-result]].
