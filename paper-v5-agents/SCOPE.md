# Scope: D, multi-agent paper (work/d-multi-agent-paper)

- **What:** a skeptical-reviewer pass on `paper-v5-agents/main.tex`, then fixes that existing results support.
- **Why:** the paper's headline "four of six roles added nothing" and "the strategist changed both studies" go beyond what its own source file says.
- **Test:** every changed number is recomputed from `docs/v7/v7_contribution_table.json` or from the paper's own tables; the sign test is computed with exact binomial arithmetic; brace balance checked. A LaTeX build was not possible here (no `booktabs.sty`).
- **Risk:** low. Text edits only; no new numbers except the derived sign-test p-value (0.0018); no new citations.
- **Files:** `paper-v5-agents/main.tex`, `paper-v5-agents/REVIEW_D_round1.md`, this file.
- **Not in scope:** the agents-off study (needs RAM and a registration), compiling the PDF.
