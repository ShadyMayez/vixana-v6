---
name: process-tiers
description: STANDING tier assignment for packages — stop applying maximum instrument to minimum stakes. Owner ruling 2026-08-11.
metadata: 
  node_type: memory
  type: feedback
  originSessionId: 526b711b-3d17-49af-9d1e-238b12316268
---

# Process tiers — standing assignment (owner ruling, 2026-08-11)

Handoff §10: *pace slow, quality high; **running the remaining packages leaner is the lever
available**.* We were not pulling it.

## The diagnosis — ticket count is NOT what is slow
1. **The gate is ~20 minutes and we ran it once per ticket.** Five runs this session ≈ **100 minutes
   of waiting**, and **every one returned the byte-identical failing set** (`5d439c07`).
2. **The instruments are now elaborate enough to generate their own defect stream.** Every package
   this session included catching a bug in my own check — T-B's co-occurrence match, the detector
   that reported 8 unrooted by mishandling positional roots. **That is the process working, and it
   is also self-inflicted work that scales with instrument complexity, not with risk.**

**Worked example of the imbalance:** T-033 was a **two-line test-side fixture fix** and it consumed a
pre-commitment, an attack with CONTROL and DISCRIMINATION by synthetic-tree injection, a class
enumeration, a Codex dispatch and a 20-minute gate. Right process for a governance guarantee.
**Enormous overhead for a wrong default argument in a test.**

> **The lever is NOT "check less." It is: stop applying maximum instrument to minimum stakes** —
> §8.1's H0–H4 reasoning-budget idea, applied to our own process instead of to the agents.

## Tier A — full loop, unchanged. Nothing here gets faster.
**Trigger:** touches a **governance guarantee, a ceiling, a spec, or produces a claim.**
Full loop: recon → class enumeration → pre-commitment → attack red → dispatch → re-derive → gate.
- `wp3` **T-L** half of **T-039** — it backs a ceiling the owner accepted.
- **T-018** — the last generality blocker; opens as a **planning turn, not a work order**.

## Tier B — batched
**Trigger:** test-side or fixture changes that **cannot alter production behaviour** and **fail
closed**.
**ONE pre-commitment, ONE attack, ONE dispatch, ONE gate run — for the whole batch.**
- **T-038** (V5 control over-constrains; fails closed)
- the **`t032` half of T-039** (two substring predicates)
- **T-034**'s fixes *if the sweep turns up anything small*

## Tier C — ticketed, NOT worked until something blocks on them
**T-019** (UI renders cancelled/paused as "running") · **T-022** (`brain_v2_stage` precedence) ·
**T-036** (does the desktop feature exist) · **T-017** (rebuild protected partitions on resume) ·
**T-040** (4 production vault constructions).

**T-040 specifically:** verified no writes to the global vault in six hours,
`hybrid_v3_pipeline` is **retired and gated** (T-013), and whether the product writes there is a
**design question**. Not urgent, **not on the path to a study running end to end**.

> ⛔ **Tier C does not quietly promote itself.** Moving anything out of Tier C is an **owner ruling**,
> not a consequence of noticing it again. Re-encountering a Tier C item during other work is
> expected and is **not** evidence it became urgent.

## ⛔ T-037 — RULED: PARKED (no planning turn)
The 9 attack files not being in the gate is **real**. But §8.4 makes the **runtime conformance
check** the load-bearing mechanism under agent-first — that is what keeps spec and runtime honest
while agents churn things. **Wiring ~218 assertions into a 20-minute gate before the kernel exists
optimises the wrong thing.** Revisit **when the kernel lands and the churn starts**.

## ⛔ What is NOT traded for speed
- **The ceilings, verbatim.** `VIXANA_ALLOW_UNGOVERNED` is a **default, not a boundary**. Clause 27's
  machinery is **unreachable, not merely unread**. **Three of four pipelines have no confirmation
  path.**
- **Claude does not implement what it verifies.** Rules **0ap / 0aq** stand unchanged.
- Attacks before implementation, CONTROL first, `NOT_EXERCISED` is a failure, verify from bytes.

**What IS traded:** instrument elaboration on low-stakes work, and gate runs spent confirming a
failing set already known byte-for-byte.

## Revised sequence
1. **T-039 `wp3` T-L** — Tier A, on its own.
2. **One Tier B batch** — `t032`'s two predicates + T-038 + T-034's sweep detector and any small
   findings. **One gate for all of it.**
3. **T-018** — planning turn.
4. The agent kernel.

Related: [[active-task]] · [[decisions]] 0ap/0aq · [[tickets]]
