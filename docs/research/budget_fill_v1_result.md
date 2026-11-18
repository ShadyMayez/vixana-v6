# budget_fill_v1 — result (2026-11-18)

Decision made once by `python3.14 -m tools.research.budget_fill_run decide` in the frozen worktree
`.local-worktrees/budget-fill-v1` at 46cedcd (clean apart from the two generated docs), on the amendment-2 rerun
(116 cells, 03:31–06:13). Output: `docs/research/budget_fill_v1_result.json` (sha256 40d498f8…05fa77c3).

## Verdict

**keep = false, ship = false.** The engine stays frozen at V5.7.1. Per §5 ("keep fails"), no engine change ships; the
app explains early finishes instead.

| Check (§4) | Needed | Got | Pass |
|---|---|---|---|
| median gain | > 0 | +0.013% | yes |
| wins vs losses | wins ≥ 2 × losses | 29 vs 17 (tied 11) | **no** |
| worst task | ≥ −1% (−3% under 1,000 rows) | auction_verification −18.6% (MAE), letter −10.8% (log loss) | **no** |
| CF failures | 0 | 1 (steel-plates-fault, invalid-swap) | **no** |
| classification / regression / M+L medians | ≥ 0 | 0.0% (41) / +0.12% (16) / 0.0% (45) | yes |
| CF wall time | median ≤ 315 s, max ≤ 360 s | 258 s / 355 s | yes |

57 tasks decided; 1 cap-limited unit removed for both arms (46939, both arms over the memory cap); 0 unfinished.

## Prediction versus outcome (§3)

All three registered predictions held:
- median near 0 (|median| < 0.1%): +0.013%;
- wins < 2 × losses: 29 < 34;
- CF wall median about 270 s: 258 s (C0 median 153 s).

## Where the losses are

Measured (not imputed) losses beyond −1%: auction_verification −18.6%, letter −10.8%, solar_flare −1.01%.
Measured gains beyond +1%: grid_stability +7.0%, balance-scale +5.4%, segment +4.5%, brazilian_houses +3.8%,
website_phishing +2.8%, cnae-9 +2.0%, kc2 +1.5%, physiochemical_protein +1.3%.

Rows at exactly ±10% / ±9.09% / ±11.1% are the §4 failure penalty, not measurements: three C0 cells (sarcos,
socmob, taiwanese_bankruptcy) and one CF cell (steel-plates-fault) ended `invalid-swap`.

## Noise check (void-run C0, reported separately, never used in `decide`)

Rerun C0 against void-run C0, same frozen code, 52 tasks with both cells valid: median 0.0%, 1 better / 5 worse,
none beyond ±1% (largest letter −0.46%). C0 is close to deterministic, so the −18.6% and −10.8% CF losses are real
effects of fill + focus-off on that fold, not run noise.

## Registration defect: §4 and §5 disagree on a failed C0 cell

The registration says two things about a unit where C0 failed:
- §4: "a failed CF cell … takes C0's score worsened by 10% (and the reverse)", so a failed C0 cell is imputed from CF;
- §5: "C0 fails or is unfinished on a unit: that unit is excluded and reported".

`decide` follows §4 and ran once as coded. The registration text is not edited. Reviewer ruling (2026-11-18): the
verdict does not depend on the clause, so no ruling on which clause wins is needed; any later registration that
reuses the §4 penalty rule must state whether a C0-failed unit is imputed or excluded.

## Sensitivity (does any reading change the verdict?)

- §5 reading, excluding all four invalid-swap tasks (three C0, one CF): wins 26, losses 16 (26 < 32), worst task
  still −18.6%. Keep still fails.
- Treating the CF invalid-swap as an environment event rather than a CF failure: the wins/losses and worst-task checks
  still fail.

No reading of the rule passes keep.

## What this licenses

- Engine: V5.7.1 frozen; `fill_budget` and focus-off are not ported to the app core.
- App: show why a run ends before its budget ("every candidate finished; more time would not change the result").
- Paper: a negative result for "use the whole budget" on CPU — longer search, same accuracy at the median, with
  heavy-tailed losses (auction_verification, letter). Added to `paper_negative_results.md`.
