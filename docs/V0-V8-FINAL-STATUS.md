# Vixana Enhanced Agent-First V-0→V-8 — final status

## Closed

| | landed | what actually closed |
|---|---|---|
| **V-1** agent contracts | `db7bd5a` | `Observation`, `VerifierResult`, `AgentProfile`, `AgentDecision` to §5.1; registry 59→14 |
| **V-2** EvidenceBundle | `b57b3d1` | the only agent-facing evidence artifact |
| **V-3** deterministic loop | `9c4bc70` | zero-generative agent loop; registry reaches zero |
| **V-4** connected slice | `c4b7867`/`9c57936` | six-role agentic dev on a real local model — **but see ceiling, below** |
| **V-5** governed confirmation | `dbe036e` | B-1: first governed verdict, operator-preregistered criterion, PASS 0.8292 vs floor 0.7473 |
| **V-6** confirmation cohort | `9c57936` | atomic cohort, entitlement **consumed**; custody regenerated, split genuine; four arms real (not stubs) |
| **V-7** role ablation | `e1fdbfd` | six-role team's advantage is **search, not deliberation** — an arbitrary 3-candidate shortlist matches it, 6/6 verified |
| **V-7b** deliberation | `2fbe2fb` | helps on regression, **not** on classification — first positive evidence, scoped |
| **V-7c** novel proposal | this session | a real local model proposes candidates outside the frozen list, 7/7 + supplemental provenance (N7-X); bounded to 4 buildable families |
| **V-9** framing grammar | `6017a7c` | cohort **closed for framing** — no admissible subject found; 5 design defects caught pre-publication |
| **V-8b** authority hardening | `0b61325` | M-1…M-4 closed: authority provisioned + attributable, 14 minters migrated |
| **V-8c** OS isolation | this session | **M-5/M-6/M-7 closed** for the deployed topology — separate uid (`vixana-custody`), separate process (systemd), multi-vantage verified against the live host |

## Standing ceilings — not closed, not backlog, load-bearing to remember

**`agent_loop` has no production caller** (`57a8308`). Every V-6…V-9 result ran on
`v6_arms`; none of it is evidence about the loop. `v4_run` is incompatible at the role
seam. This ceiling predates V-8c and V-8c does not touch it — anything claiming
end-to-end agent-loop behavior in production needs this closed first.

**V-8c closes M-5/M-6/M-7 for one deployment, not the architecture in general.** The
signer now runs as `vixana-custody`, a genuinely different uid and process, verified via
`SO_PEERCRED` and direct read attempts — not asserted from having built the
infrastructure. What is **not** verified: whether every governance mint in the codebase
is routed through this signer, or whether some other path still exists that a future
audit would need to find. The claim is scoped to what was tested.

**V-9's null result is scoped to the tested grammar**, not a general claim that no
framing can ever help. The cohort closed because no admissible subject existed for the
specific grammar and studies tested.

**V-7c's novel-proposal bound is the buildable-family limit**, stated in its own
frozen attack: 4 families the harness can construct, 5 more the registry knows and
cannot build without code execution, which stays prohibited.

## Backlog — explicitly deferred, not forgotten

`study_digest` mismatch ticket · S-1 (key creation is a default, not a boundary) · S-2
(`sentence_transformers` absent and unobservable) · S-3 (model routing overhead) · T-2
(auditor-facing "touchless holdout" log line) · T-3 (Stage 4 CodeLab inert) · 17
untriaged satisfier-detector candidates.

## The recurring lesson across this entire arc

Nine catalogued instances of the same shape — a name, a claim, a check that *looks*
like it verifies something and doesn't, quite: a transform name vs. its materialised
target, a hardcoded path standing in for a run, a config key nothing reads, a check
whose own derivation could never succeed on any input it was given. V-8c added a tenth
and eleventh: `RuntimeDirectory=` doing two things at once where only one was intended,
and an acceptance criterion naming one identity for two properties that structurally
require different ones. The pattern holds: **derive from bytes, never from recall; a
green result on a check that cannot fail is worse than a red one.**

---

*This closes the current plan. Full gate held at baseline throughout — 14 failed / 899
passed / 3 skipped, the same 14 named failures at every landing this session. All
frozen instruments verified byte-identical at every landing. No V-6 rerun, no new
cohort, no protected data, at any point.*
