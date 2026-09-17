# P9-e — the configuration ledger wired (resource-efficiency Item 2)

## Premise, re-derived from bytes

Confirmed by grep against `tests/backend/`, `backend/`, `docs/`: `ExperimentLedger`
(`backend/accuracy/experiment_ledger.py`) had zero production callers before this
package. `AgentGuidedHPOExecutor._suggestions()` (`backend/brain/v5/stage2_hpo.py:359`)
only deduplicates fingerprints *within a single call* (`seen: set[str]` local to one
`_suggestions()` invocation) — nothing prevents the same specification being proposed and
evaluated again the next time `run()` is called for the same manifest/family, e.g. after a
loop-back or a re-entrant Stage2 call.

`ExperimentLedger` already carries a closed `tier` field (`TIERS = ("screening",
"survivors", "finalists", "hpo")`, validated in `LedgerEntry.__post_init__`). The owner's
instruction to key the ledger on `(spec_hash, fidelity_label)` with a closed label from
the start is satisfied by reusing this existing field rather than inventing a new one —
`tier` already is a closed vocabulary, not a free string. Item 4 (fidelity ladder)
populates real rung semantics onto `TIER_SCHEDULE`; this package does not touch fold
counts or rung promotion, only the label itself.

## Scope

Only the deterministic warm/random suggestion path in `AgentGuidedHPOExecutor.run()` is
wired. The TPE-sampled path (`while study is not None: ...`) already has its own
per-family Optuna-native persistence and fingerprint dedup against the loaded study
(`existing` set, seeded from `study.trials`) — a different mechanism, already handling
re-run dedup for that path, out of scope here. Stated explicitly rather than silently
left unaddressed.

## Design

- `ExperimentLedger.has_been_evaluated(specification, tier) -> LedgerEntry | None` —
  queries by ANY verdict at a given tier (distinct from `assert_not_previously_rejected`,
  which only blocks `verdict == "rejected"`). Raises on an unknown tier rather than
  silently returning `None`, so a vocabulary typo is a hard error, not a false negative.
- `AgentGuidedHPOExecutor.__init__` gains `ledger: ExperimentLedger | None = None`. `None`
  preserves existing behaviour byte-for-byte for every current caller.
- `AgentGuidedHPOExecutor.run()` gains `tier: str = "screening"`, validated against
  `TIERS`. When a ledger is present, suggestions already evaluated at that tier are
  filtered out before the trial loop runs (not merely skipped inside it) — a filtered
  suggestion never reaches `_evaluate`, so it costs zero compute, not reduced compute.
  Filtered suggestions are reported in the return dict as `skipped_ledger_hits`.
- Every trial that completes is recorded into the ledger with `verdict="inconclusive"` —
  Stage2 renders no promotion judgment (that happens downstream, in the phase-15
  promotion protocol this ledger was originally built for), so labelling a raw trial
  "promoted" or "rejected" here would be a false claim of authority this layer doesn't
  have. `fold_digest` is a lightweight `{n_splits, tier}` marker, explicitly weaker than
  the digest-bound OOF vector the resource-efficiency plan's Phase A will eventually
  require — that is a deeper acceptance criterion this package does not claim to meet.

## Closed test list

1. `test_has_been_evaluated_finds_entry_at_same_tier_any_verdict` — a `promoted` and an
   `inconclusive` entry are both found, not just `rejected` ones.
2. `test_has_been_evaluated_ignores_different_tier` — same spec, different tier, is a miss.
3. `test_has_been_evaluated_rejects_unknown_tier` — raises `LedgerError`, does not return
   `None`.
4. `test_stage2_hpo_skips_already_evaluated_suggestions_on_reentry` — the acceptance test.
   Run `AgentGuidedHPOExecutor.run()` twice with a shared `ExperimentLedger` and a
   call-counting `build_pipeline`, same manifest/family/recipe/tier both times. Assert the
   second run's `skipped_ledger_hits` covers every suggestion the first run completed, and
   that `build_pipeline` was called exactly as many times on the second run as there were
   *new* (non-ledger-hit) suggestions — i.e., the re-proposal rate of already-evaluated
   configurations is exactly zero, measured by call count, not inferred from the return
   dict alone.

## Predicted gate outcome

No existing file's behaviour changes for any caller that does not pass `ledger=`
(default `None` short-circuits every new code path via `if self.ledger is not None`).
Predicted: gate's failing set unchanged from the P9-d baseline (9 failed, same names), 4
new tests added and passing, 0 fixed, 0 new failures.

## What each outcome licenses

- **Predicted outcome holds:** land as designed.
- **A currently-passing Stage2 test fails:** the `tier` parameter or the ledger recording
  changed behaviour for a caller that didn't opt in — stop, the "None preserves existing
  behaviour" claim was false, diagnose before amending.
- **The reentry test's second-run call count is nonzero for previously-completed specs:**
  the filter has a bug (fingerprint basis mismatch between `suggestion.fingerprint()` and
  the `specification` dict passed to the ledger) — stop, do not land, fix the mismatch.

## Stop conditions

- Any new failure outside `test_experiment_ledger.py` / `test_stage2_agentic_hpo.py` /
  a new `test_config_ledger_wiring.py`.
- The reentry test passing without `build_pipeline`'s call count actually being asserted
  (would certify the wiring without exercising it — the loop's own Step 5a warning).

## Detection floor

Not applicable — this is a binary mechanism test (a call either happens or it doesn't),
not a statistical comparison.
