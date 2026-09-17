---
name: v4-resume-locators
description: "Where V-4 physically lives, the host-side Ollama verification, and why 3 of the 9 recorded hashes legitimately moved"
metadata: 
  node_type: memory
  type: project
  originSessionId: d7caab38-a5c2-4020-a249-326ec8925646
---

# V-4 resume locators — read BEFORE re-verifying anything

Written 2026-08-12 23:5x by a **second** session that was told to resume V-4, found it already
in flight, and stood down by owner ruling. **No commits, no edits, nothing touched.**

## ⛔ V-4 IS NOT ON `main` — it is on a branch, in a specific worktree
```
branch   claude/quirky-wiles-0f77d6
worktree /home/shady/Vixana/.claude/worktrees/quirky-wiles-0f77d6
tip      c1770f7  feat(v4): stage 1+2 checkpoint — 14 authoritative target_metric uses removed
```
`main` and every other worktree sit at `ab23409`, the **merge-base** — V-0…V-3 only, zero V-4.
A fresh session spawned into a new worktree sees NO `docs/v4/`, NO `v4_gateway.py`, and the
recorded commits look absent. **They are not absent; they are on another branch.**
[[v4-connected-slice]] records commit hashes but never records the branch. That gap cost this
session its whole opening stretch. Check `git branch -a --contains <hash>` first.

## ✅ OLLAMA IS REACHABLE FROM THE HOST — settled, stop re-litigating
`curl 127.0.0.1:11434/api/tags` → **HTTP 200** from the host shell. Both configured models present:
```
qwen3:4b-q4_K_M    2620788260  2bfd38a7daaf4b10
phi4-mini:latest   2491876774  78fad5d182a7c330
```
(also qwen2.5-coder:7b / :7b-instruct-q4_K_M, qwen3-coder:latest, deepseek-r1:14b)

> ⛔ Codex's sandbox denies loopback. That is a **TOOLING limit of the sandbox**, never model
> unavailability, and never a licence for mock-green. The host can reach the models; the run
> must be driven from the host. This is now verified by observation, not inference.

## ✅ THE 3 MOVED HASHES ARE NOT A DEFECT — do not panic-halt on them
[[v4-connected-slice]] carries a 9-file md5 block labelled "verify before touching anything".
Verified against `c1770f7`: **6 MATCH, 3 MOVED**. All three movements are the *expected effect of
`c1770f7` itself* — the commit that removed the 14 authoritative uses:

| file | verdict |
|---|---|
| `v4_gateway.py`, `v4_run.py`, `stage3_advanced_lab.py`, `workflow_supervisor.py`, `training_engine.py`, `memory_manager.py` | MATCH |
| `v5_pipeline.py` → `05db627c1c57d369e63ee94f5f632816` | moved — site of the removals |
| `stage2_model_council.py` → `7cd534687141a467dde7952380c37cdf` | moved — site of the removals |
| `docs/v4/v4_target_metric_classification.json` → `04704d6fb7a8578f1235536699944771` | moved — **regenerated**, which was prescribed action #3 |

The block was a snapshot of **uncommitted** state; `c1770f7` is that state advanced by exactly the
work the note ordered. The note's recorded `3b8dd8b8…` for the classification **appears at no
commit in the range** — it was an uncommitted intermediate, never committed. Committed lineage is
`af4a4ce7` → `04704d6f`.

## ✅ THE LICENSING ARTIFACT RECONCILES — 80 → 65, exactly as ruled
`docs/v4/v4_target_metric_classification.json`, `schema_version 1.2.0`, self-labelled
*"reviewer-owned evidence; Codex must not edit this file"*:

| commit | `total_references` | `distinct_file_line` |
|---|---|---|
| `408b046` (pre-deletion) | **80** | **64** |
| `c1770f7` (post-deletion) | **65** | **51** |

80/64 match the note's independently verified figures. 65 lands **exactly** on the owner-required
derivation `80 − 14 prohibited − 1 collateral DISPLAY = 65`. The artifact is coherent across the
deletion. It carries `authority_note` (authority lives in the CALLEE) and `guard_note`
(T-018 lesson: a Compare against a LITERAL is a sentinel/normalisation, not a gate) — the two
traps the note warned about are encoded **in the artifact**, not merely in prose.

> Instrument caution: the artifact's row key is **`sites`**, not `references`/`rows`. A reader
> keyed on the wrong name reports `rows=0` and silently concludes "empty artifact". That is the
> 0-NAME family again — the third recorded instance.

## ⛔ WHY THIS SESSION STOPPED — concurrent writer, owner-ruled
A **live** Claude session was driving V-4 in the quirky-wiles worktree, with its Codex
implementation worker active:
```
PID  882308  claude (stream-json)      cwd=quirky-wiles   etime 4h05m
PID  882351   └─ codex mcp-server                         etime 4h05m
PID 1262406      └─ codex-code-mode-host  started 23:49:50  — AFTER c1770f7 (23:40:43)
```
V-4's entire discipline is byte-level attributability — verify from bytes, freeze attacks
byte-identically, hash-check before touching. **None of that survives a second writer.** You
cannot honour "verify from bytes" while another process mutates the bytes underneath you.
Owner ruled: let the in-flight session finish; this one stands down.

> **General rule, worth keeping past V-4:** before resuming long-running governed work in a
> worktree, check for a live session holding it — `ls -l /proc/*/cwd | grep <worktree>`.
> Two agents on one governed branch produce precisely the unattributable state the governance exists
> to prevent. Ownership of an in-flight package is an **owner decision**, not an agent's.

Related: [[v4-connected-slice]] · [[process-tiers]] · [[decisions]]
