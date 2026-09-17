---
name: codex-outage-self-implement-override
description: "Owner explicitly reversed the standing Codex-outage ruling on 2026-09-02: after ruling against self-implementation once, then re-asked with all read-only work exhausted, owner chose 'self-implement now' -- Claude Code edits backend/ directly for the remainder of the outage (blocked until Sep 27 2026 11:17 AM). Every package landed under this override carries a weaker warrant (no adversarial third-party implementer) and must say so in its own record."
metadata:
  node_type: memory
  type: project
  originSessionId: 96616875-ed36-49f0-ba94-94358d0971e3
---

# Codex-outage self-implementation override (2026-09-02)

The owner ruled once, explicitly and with extended reasoning, against Claude Code
self-implementing `backend/` during the Codex MCP/CLI outage — citing that self-review
only works when the checking angle changes, not at the moment of authorship, and that
every package landed in a self-implemented window would carry a weaker warrant than
everything around it, permanently.

That ruling was asked again, later the same day, once all reachable read-only work was
exhausted (every §0 recon done, seven dispatch contracts written for Item 4-6 + Competitive
Accuracy Phases A-F, nothing left in the queue that doesn't require either Codex or a
direct `backend/` edit). Given three options (keep waiting / self-implement now / find an
alternate implementer), the owner chose **self-implement now** — an explicit, deliberate
reversal of the earlier ruling, not an oversight.

**Why:** not stated explicitly on the reversal itself; the standing reasoning from the
original ruling (the value of an adversarial third party who "caught things neither of us
could see from the authoring side") still applies in principle — the reversal trades that
property for velocity, consciously, after the cost of waiting became concrete (9 queued
packages, indefinite outage).

**How to apply:** for the remainder of this outage (until Codex is confirmed reachable
again — re-check with a cheap `codex exec --sandbox read-only "..."` probe before resuming
the Codex-dispatch path, do not assume the reset date is exact), Claude Code may edit
`backend/` directly. Mitigate the lost adversarial-review property where possible: prefer
dispatching implementation to a subagent (Agent tool, `general-purpose`, isolated
worktree) so a different context does the writing and this session does the review, rather
than writing and reviewing in the same pass — a weaker substitute than Codex, but not
nothing. **Every package landed under this override must say so explicitly in its own
commit message and precommitment doc** — "implemented without Codex, under an explicit
owner override dated 2026-09-02, during the outage ending ~2026-09-27" — so the record
never quietly implies Codex-level review where none occurred.

This override lapses automatically once Codex is confirmed reachable again — resume the
normal Codex-implements/Claude-reviews split at that point without being asked.

See also [[active-task]], [[p9e-config-ledger-landed]] (the wiring-test lesson that makes
self-review's weak spot concrete).
