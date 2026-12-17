# External review (major revision) — 23 comments and their status

Source: annotations in ~/Downloads/Vixana paper review.pdf (extracted 2026-12-03). Status: open / done (text) / pending (runs).

| # | Comment | Resolution | Status |
|---|---|---|---|
| R1 | Headline = GPU+FM vs CPU-only baselines, plus 1.2x time; soften, caveat in abstract | Abstract rewritten around hardware classes and equal budget; final wording after runs | pending (runs) |
| R2 | Code and receipts must be available at submission | Anonymised bundle promised in paper; owner must publish it | open (owner) |
| R3 | Overall: six fatal issues | Rows below | — |
| R4 | Novelty unclear (all parts known, FM third-party) | Contribution restated: no new algorithm; budget-planned local design + equal-budget evaluation separating FM and AutoML | done (text) |
| R5 | "Commercial use" vs PolyForm NC confusing | Plain statement: Vixana NC, components commercial | done (text), round-1 asks to simplify further |
| R6 | Row index can leak label | Audit: 3 tables have a target-correlated ID column (1115, 40601, 46630); results reported without them | done (audit), pending (sensitivity numbers) |
| R7 | 1.2B vs B time advantage | Arms @tb with T = B | pending (runs) |
| R8 | AI second check is not independent | Renamed "automated consistency check", moved to appendix | done (text) |
| R9 | Time rule only for Vixana | One rule for all; overruns reported for all | pending (runs) |
| R10 | 10% penalty arbitrary | Complete case primary; 0/5/10/20% and rank-based sensitivity | done (re-analysis), pending (final) |
| R11 | Holm leaves out AutoGluon | Holm over all pairs, m stated | done (method) |
| R12 | 3 folds, 1 seed, no variance | Folds 3-4 for all systems; seed replicates; bootstrap CIs | pending (runs) |
| R13 | Memory cap makes AG extreme fail | 12 GiB rerun for AG extreme AND G-final on the 5 failing tables | pending (runs) |
| R14 | Ablation changes two switches | Arm G-final@tb_icl = V5.7.1 + GPU lane only | pending (runs) |
| R15 | No FM-alone baseline | kumo_only (lane caps) and kumo_only@full (no caps); V5.7.1 without TabICLv2 | pending (runs) |
| R16 | CD bar without Friedman/Nemenyi | Real Friedman + Nemenyi, per hardware class | done (method), pending (final) |
| R17 | G-final's failure excluded, comparators penalised | One symmetric policy | done (method) |
| R18 | 1e-12 tie rule | 0.1% practical margin (0.5% also reported) | done (method) |
| R19 | 8-10x MAE gains suspicious | Found: targets are exact formulas (munich rent = rentsqm x area; Violent_Crime = sum of 3 columns); results without them | done (audit) |
| R20 | Architecture adds ~nothing; FM drives result | Say so; measured by G-final vs Kumo alone | pending (runs) |
| R21 | Dev history to appendix | Done | done (text) |
| R22 | FM pretraining overlap | Kumo, TabICL, TabICLv2 synthetic-only; TabDPT's 123 real OpenML tables contain none of ours; none in TabArena-v0.1/BeyondArena | done |
| R23 | Conclusion over-claims; "should generalise" | Rewritten; generalisation stated as an untested hypothesis | done (text), round-1 asks for more caveats |
