# CEILING — `agent_loop` has no production caller, and it bounds every result

**Derived 2026-08-14 by AST import analysis over `backend/**/*.py`. Owner-ruled the same day.**

## The fact

`backend/brain/v5/agent_loop.py` is imported by no production module. Search for
`run_agent_loop` / `agent_loop.` outside its own file returns nothing under `backend/`.

Every experiment that produced a result ran on `backend/brain/v5/v6_arms.py` or a descendant:

| package | governed-path imports | what it actually uses |
|---|---|---|
| V-6 arms | **NONE** | `split_policy`, `v4_gateway`, `ollama_brain` |
| V-6 confirmation | **NONE** | — |
| V-6 confirmation scorer | **NONE** | `v6_arms`, `split_policy` |
| V-7 ablation | **NONE** | `v6_arms` |
| V-7b deliberation | **NONE** | `v6_arms` |
| V-9 framing | **NONE** | — |

They are governed **at the custody and gateway layer** and bypass the **reasoning plane**
entirely.

## ⛔ The ceiling this places on every result

> **V-6, V-7, V-7b and V-9 are sound for the harness they ran on. NONE of them is evidence about
> the agent loop.**
>
> Every finding about "deliberation" is a finding about `v6_arms`, which selects from lists and
> **has no proposal channel.**

This does not invalidate V-7b's 1.58×-over-dispersion result. **It bounds what that result was
measuring:** adaptive selection within a closed candidate set, on a harness that cannot express
a proposal.

## Why it matters for what is untested

V-9 closed with: *nothing has yet tested whether an agent can propose something the harness did
not contain.* That cannot be tested on a harness with no proposal channel. **If the loop can
host a study, V-9's dead end may be a harness limitation rather than a data limitation** — a
materially different conclusion from the one currently on record.

## The pattern

This is the 0as pattern at architecture scale, and the largest instance the project has
produced: a fully conformant, zero-gap contract set plus a deterministic loop, with **no site
that exercises it**. It is why V-6 through V-9 could all succeed while the loop sat inert.

⛔ **NOT concluded here:** that the contracts are documentation. That is the question the
recon answers, not its premise.
