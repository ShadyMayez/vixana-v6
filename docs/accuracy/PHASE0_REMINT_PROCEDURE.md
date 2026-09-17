# Phase 0 receipt — re-mint procedure

**Written DURING execution, not reconstructed afterwards.** A procedure recalled from memory
is missing whatever was done without noticing. This one records where it broke.

First executed 2026-08-25 as a **rehearsal**, on a change that touches no measured result.
Rationale (owner): *a re-mint procedure that has never been run is not a procedure — it is a
document, and documents that have never been executed are exactly what this project keeps
finding unwired.* The first CVE turning into a crisis is what argues for relaxing the guard;
rehearsing while nothing is on fire is what stops that.

---

## 0. Preconditions

- [ ] **Owner ruling recorded**, with the reason. A re-mint without one is a fitted receipt.
- [ ] Gate is at a known baseline (was: 10, `gate-baseline-10.txt`).
- [ ] Working tree otherwise clean, so the re-mint is attributable.
- [ ] `git` needs `-c safe.directory=/srv/vixana` when invoked as `shady`; otherwise
      `build_harness_receipt` raises `AncestryUndeterminable`. **That is not a failure of the
      receipt** — the harness correctly refuses to return a verdict it cannot determine. Set
      `GIT_CONFIG_COUNT=1 GIT_CONFIG_KEY_0=safe.directory GIT_CONFIG_VALUE_0=/srv/vixana`.

## 1. Capture BEFORE — receipt and interpreter identity

`GATE-INTERPRETER-BINDING-001` precondition. The re-mint is the single moment someone is
deliberately changing interpreters, which makes it the likeliest moment for a run to straddle
two. Capture `platform.python_version()`, the realpath of `sys.executable`, and its sha256.

```python
r = build_harness_receipt(repo_root=Path('.'))
# + python_version, sys_executable_realpath, executable_sha256
```

## 2. Make the change

## 3. Capture AFTER, and diff component-by-component

**This is the central assertion, not a pre-check.** Build the receipt again and compare all
nine components individually. Confirm interpreter identity is unchanged across the operation.

### ⛔ This assertion was FALSIFIED on first execution and corrected under ruling

The original stop condition was **"only `code_revision` moves."** It failed: `code_revision`
AND `locked_environment` both moved.

It was not hidden reach. The `claim` field was deliberately placed *inside*
`_locked_environment`'s return so it would be bound — and a field added to `locked_environment`
necessarily changes `locked_environment`. **The stop condition was incompatible with the
design ruling given one turn earlier.** Both parties reasoned about the effect instead of
deriving it.

Work was **halted and reported** rather than the prediction being quietly amended. *A stop
condition that the person about to fail it can revise is not a stop condition.*

**Corrected assertion — strictly stronger, use this one:**

> Exactly two components move: `code_revision`, because the source file changed; and
> `locked_environment`, **whose only delta is the added key** — every other key
> byte-identical, `python_version` unchanged.

It constrains *how* the second component moved rather than merely permitting it to. Prove it
by deleting the new key from the AFTER copy and asserting byte-identity with BEFORE.

**The sentence that makes this safe: the enforced value is untouched — the claim describes
the comparison, it does not alter it.** (`python_version`: `3.12.13` → `3.12.13`.)

Measured on first execution:

```
SAME  budget, candidate_registry, dataset_manifest, feature_schema_and_transforms,
      metric_and_threshold_policy, seeds, split_and_fold_identities
MOVED code_revision          (phase0_harness.py bytes changed)
MOVED locked_environment     (delta == {ADDED: claim}; all other keys byte-identical)
interpreter identity: STABLE
```

## 4. DERIVE the intermediate failure count — do not predict it

Run the focused receipt tests (~10s) instead of a full gate (~24min):

```
./backend/.venv312/bin/python -m pytest tests/backend/test_phase0_harness_receipt.py \
    tests/backend/test_v6_dataset_portability.py -q -p no:randomly
```

First execution: **11 errors, 9 passed**, i.e. intermediate state = baseline 10 failed
**+ 11 errors = 21 items**. The owner's estimate had been 22; deriving it gave 21.
`test_v6_dataset_portability` PASSES here — its earlier failure was the *binding* error
(wrong python), not staleness. **Two different causes produce overlapping-but-different
failure sets; do not reuse a remembered set.**

## 5. RETAIN the superseded receipt, THEN re-mint

```
cp -a docs/accuracy/phase0_harness_receipt.json \
      docs/accuracy/phase0_harness_receipt.superseded-<DATE>.json
```

Copy FIRST. A re-mint that discards its predecessor breaks verification of everything minted
under it — same rule as `gate-baseline-12.superseded.txt` and `-14`.

## 6. Re-mint via `build_harness_receipt` ONLY — never hand-edit

If the tool cannot produce the new receipt, **that is a defect in the tool, not a licence to
write JSON by hand.** Match the existing file's format so the diff shows content, not
reformatting: `json.dumps(receipt, indent=2, sort_keys=True) + "\n"`.

## 7. Verify focused, then gate

First execution: focused → **20 passed**. Then a full gate expecting a return to baseline.

## 8. Record

Update the gate baseline only AFTER the gate runs, with the prediction recorded BEFORE
dispatch. A baseline updated before its gate is a baseline fitted to its result.
