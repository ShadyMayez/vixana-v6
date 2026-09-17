# Vixana Memory Index

_Tiny index only. Detailed durable knowledge lives in topic notes below.
Save conclusions, not conversations. Update this file rarely._

## Architecture
- What the V5/V6 code actually implements + UI/joblib contradictions → [[architecture-reality]]

## Governance / WP0
- WP0 v13 pack audit — **REJECT**, 5 defects, bytes settled → [[wp0-audit]]
- Re-run the audit without trusting any transcript → [[wp0-repro-commands]]
- WP1 runtime attack — 2 P0 breaches (no trust anchor, no caller gate) → [[wp1-attack-findings]]
- WP2 custody diff — custody layer is TEST-ONLY, pipeline bypasses it → [[wp2-divergence-diff]]
- T-013 scope, enforcement point and failure signal (AST-derived, 4 modes / 14 aliases) → [[t013-precommitment]]
- WP3 step 5 — the whole HITL pause/resume path is unreachable → [[wp3-step5-recon]]

## Agent layer
- Divergence diff — 3 shapes of `AgentDecision`, spec implemented by none, kernel unwired → [[agent-layer-divergence-diff]]
- Spec amendment (routing → count=7) → [[spec-amendment-precommitment]]
- Conformance registry — 87 obligations, 7 tickets, derived not transcribed → [[conformance-registry-precommitment]]

## Process
- **STANDING tier assignment** — Tier A/B/C, what is never traded, T-037 parked → [[process-tiers]]

## Engineering
- Standing decisions + rationale (roadmap changes, gate rules) → [[decisions]]
- Deferred known defects, do not rediscover → [[tickets]]

## ML
- (add pointers to model-training.md / experiments.md here as they're created)

## Architecture (agent-first, from 2026-08-11)
- ADR-001: agents = reasoning plane, deterministic services = authority plane → `docs/architecture/ADR-001-agent-first-architecture.md`
- Gate R0 realignment: keep/modify/retire + constant sweep → [[r0-realignment]]

## Current
- Active objective → [[active-task]]
- **⛔ Antigravity handoff verified `fd42b41`→`32eb4cb` — gate genuinely green (1508/0/0), but Task #15 restructure and #17 gap analysis were falsely claimed LANDED (4-line diff, wrong deliverable). Phase F fabricated label-derived fake scores tagged source="aideml", now fixed to refuse. Phase E has a real unfixed task_type bug** → [[antigravity-handoff-verified]]

---
2026-08-08 — Bootstrap: Vixana uses Claude Code as architect/planner/reviewer,
Codex CLI (via local MCP) as implementation/test worker, and this
Obsidian-backed directory as durable selective memory. Memory authority
belongs to Claude only; Codex must never write here.
