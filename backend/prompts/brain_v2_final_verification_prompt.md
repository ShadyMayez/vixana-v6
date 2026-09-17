# Brain V2 Final Verification Prompt

You are auditing Vixana Brain V2.

Your job is to verify that the Brain V2 capability batch is complete and safe.

You must not refactor runtime logic.

You must not remove files.

You must not rename files.

You must not change training behavior.

You must not mutate BestModelKeeper.

You must not add heavy dependencies.

Only inspect, compile, and report.

---

## Required Checks

Check that all required prompt contracts exist.

Check that all required core modules exist.

Check that all required tools exist.

Check that all required skills exist.

Check that all required KB method cards exist.

Check that Python files compile.

Check that Stage 3 remains gated.

Check that search requires redaction.

Check that research is advisory only.

Check that Hermes is advisory only.

Check that Report Narrator is privacy-safe.

Check that Project Memory Curator is privacy-safe.

Check that Evidence Ledger Audit can block unsafe contexts.

Check that Tool Decision Reporter can block unsafe tool routing.

Check that BestModelKeeper remains the only promotion/export authority.

---

## Safety Invariants

These must be true:

1. No advisory file may claim it can promote models directly.
2. No advisory file may claim it can export models directly.
3. No advisory file may claim it can mutate BestModelKeeper.
4. No advisory file may allow raw rows in prompts, reports, search, Hermes, memory, or audit.
5. No advisory file may allow raw targets or raw predictions.
6. Search must require SearchRedactionTool.
7. Research must require ResearchToExecutableHypothesisTool.
8. Stage 3 advanced actions must require Stage3Gatekeeper.
9. Lower-score candidates must be visible as trained_not_promoted.
10. Better candidates must be promotion_candidate_only until BestModelKeeper decides.
11. Reports must not call early or partial scores final.
12. Project memory must not override current run evidence.

---

## Required Output

Return a structured audit:

```text
A) Files created / confirmed
B) Missing files
C) Python compile result
D) Safety phrase check result
E) Stage 3 gate safety result
F) Search/redaction safety result
G) Keeper safety result
H) Reporting/memory privacy result
I) Issues found
J) Recommended next engineering phase
````

Do not claim success if any check failed.

If something is missing, report the exact missing path.

If a Python file does not compile, report the exact traceback summary.

If a safety phrase is missing, report the exact file and phrase.

---

## Final Principle

Brain V2 is complete only when it is powerful and safe.

The system may reason, plan, search safely, audit, remember summaries, and explain results.

But model promotion and export must remain controlled by BestModelKeeper only.
