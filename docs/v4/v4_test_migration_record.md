# V-4 — authorised test contract migration

Owner-ruled 2026-08-13. **This is a contract migration, not weakening.** Each test's independent
purpose is preserved; only its obsolete premise is replaced. No production behaviour changes to
satisfy an old assertion; no test is deleted, softened to an existence check, and
`gate-baseline-14.txt` is untouched.

⛔ **No protected evaluation or confirmation is authorised by this migration.**

---

## 1. `test_workflow_supervisor_and_broker.py::test_target_achievement_triggers_stop_success`

| | |
|---|---|
| **obsolete premise** | an observed score reaching an aspirational `target_metric` emits `STOP_SUCCESS` — the docstring says so verbatim: *"Verify that reaching target metric in Stage 2 emits STOP_SUCCESS"* |
| **independent property retained** | the supervisor emits a **finite, typed** loop decision from a stage report |
| **new falsifiable proposition** | development stops **only** through the committed completion policy — `BUDGET_EXHAUSTED`, `TIMED_OUT`, `CANCELLED`, `CAMPAIGN_COMPLETED`, or evidence-backed patience — and **no stop implies confirmation** |
| **predicted mutation** | restore a `val_score >= target_metric → STOP_SUCCESS` branch → the test must fail |

## 2–3. `test_v5_browser_activation.py` ×2 (`test_stage2_run_reaches_browser_then_trains_anchor`, `test_stage3_run_reaches_browser_before_neural_training`)

| | |
|---|---|
| **obsolete premise** | `assert result["status"] == "TARGET_MET"` (lines 122, 179). **`TARGET_MET` is legal only for an authorised receipt-backed confirmation event, which these tests do not perform.** |
| **independent property retained** | browser research **activates** at the right point, and the run returns a **structured result** — the anchor trains after activation in stage 2; activation precedes neural training in stage 3 |
| **new falsifiable proposition** | activation occurs on **observed diagnostic evidence**, and the status equals the **exact development outcome derived from the scenario** — never a confirmation-shaped token |
| **predicted mutation** | make activation unconditional, or return `TARGET_MET` → the test must fail |

## 4. `test_v5_pipeline.py::test_s3_judge_agent_structured_contract_and_audit`

| | |
|---|---|
| **obsolete premise** | the judge rejects because `score < target_metric` |
| **independent property retained** | the judge's **structured contract** (schema), its **audit** behaviour, and that it **can reject** — a judge that only ever approves is vacuous |
| **new falsifiable proposition** | rejection is driven by a **real policy violation or insufficient observed OOF evidence** (incomplete row coverage, non-finite score or uncertainty); approval requires complete evidence |
| **predicted mutation** | make the judge approve unconditionally → the test must fail |

## 5. `test_memory_retrieval.py::test_aggregate_memories`

| | |
|---|---|
| **obsolete premise** | fixtures assert a **successful historical confirmation** from a bare `holdout_confirmed: True` with **no confirmation receipt** |
| **independent property retained** | memory **aggregation** across runs — rows are stored, read back, and summarised correctly |
| **new falsifiable proposition** | aggregation carries `confirmation_status = "NOT_EVALUATED"` / `None`, **plus a NEGATIVE assertion that an unreceipted legacy boolean cannot become authoritative confirmation** |
| **predicted mutation** | let a bare legacy `holdout_confirmed: True` surface as confirmed → the negative assertion must fail |

> This is the ruling from `v5_pipeline.py:1718` applied to the memory layer: **legacy persisted
> booleans are unattributable.** Making this test green by restoring the old behaviour would
> reintroduce precisely the unverified confirmation authority V-4 removed — which is why Codex
> refused it and reported blocked-on-contract rather than patching.
