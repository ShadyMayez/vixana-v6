---
name: v0-v8-final-status
description: "The full V-0→V-8 Enhanced Agent-First plan CLOSED 2026-08-19 — what landed at each version, standing ceilings, backlog"
metadata: 
  node_type: memory
  type: project
  originSessionId: f34d1f46-13a5-46e5-804f-380a1dfd3e79
---

The Vixana Enhanced Agent-First V-0→V-8 Execution Plan closed 2026-08-19. Full record
in-repo at `docs/V0-V8-FINAL-STATUS.md` and `docs/v8/V8C-CLOSED.md`. This note is the
durable index; read those files for the complete reasoning behind each line.

## What closed

| | landed | what actually closed |
|---|---|---|
| V-1 agent contracts | `db7bd5a` | `Observation`/`VerifierResult`/`AgentProfile`/`AgentDecision` to §5.1 |
| V-2 EvidenceBundle | `b57b3d1` | the only agent-facing evidence artifact |
| V-3 deterministic loop | `9c4bc70` | zero-generative agent loop, registry to zero |
| V-4 connected slice | `c4b7867`/`9c57936` | six-role agentic dev on a real local model |
| V-5 governed confirmation | `dbe036e` | B-1, first governed verdict |
| V-6 confirmation cohort | `9c57936` | entitlement **consumed**; see [[v6-cohort-result]] |
| V-7 role ablation | `e1fdbfd` | advantage is search, not deliberation; see [[v7-role-ablation]] |
| V-7b deliberation | `2fbe2fb` | helps regression, not classification |
| V-7c novel proposal | this session | see [[v7c-novel-proposal]] |
| V-9 framing grammar | `6017a7c` | cohort closed for framing, no admissible subject |
| V-8b authority hardening | `0b61325` | M-1…M-4 closed; see [[v8b-mint-surface]] |
| V-8c OS isolation | this session | **M-5/M-6/M-7 closed** for the deployed topology; see [[v8c-runtimedirectory-dual-role]] |

## Standing ceilings — load-bearing for any new plan, not resolved by this closure

- **`agent_loop` has no production caller** (`57a8308`). Every V-6…V-9 result is
  evidence about `v6_arms`, none about the loop.
- **V-8c's closure is scoped to one deployment.** Not verified: whether every
  governance mint in the codebase routes through the signer, or whether another path
  exists a future audit would need to find.
- **V-9's null result is scoped to the tested framing grammar** — not a general claim
  no framing can help.
- **V-7c's bound is the 4 buildable families** the harness can construct; 5 more are
  known and unbuildable without code execution, which stays prohibited.

## Backlog, explicitly not folded in

`study_digest` mismatch ticket · S-1 (key creation default not boundary) · S-2
(`sentence_transformers` absent+unobservable) · S-3 (model routing overhead) · T-2
(touchless-holdout log line) · T-3 (Stage 4 CodeLab inert) · 17 untriaged
satisfier-detector candidates.

## The one lesson worth carrying into the next plan

Nine catalogued instances this project already had of *a name/claim/check that looks
like it verifies something and doesn't, quite*. V-8c added two more: a systemd
convenience directive (`RuntimeDirectory=`) silently bundling two independent
behaviors, and an acceptance criterion naming one identity for two properties that
structurally require different ones. **Derive from bytes, never from recall. A green
result on a check that cannot fail is worse than a red one.**
