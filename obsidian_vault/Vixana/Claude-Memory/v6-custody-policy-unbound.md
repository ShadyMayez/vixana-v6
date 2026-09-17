---
name: v6-custody-policy-unbound
description: V-6 custody receipts were hand-authored records of a genuine split; RESOLVED at ea713d4 by regenerating through the deterministic path with split_hash unchanged
metadata: 
  node_type: memory
  type: project
  originSessionId: f34d1f46-13a5-46e5-804f-380a1dfd3e79
---

**RESOLVED `ea713d4`, 6/6.** Regenerating from parameters quoted out of the
pre-commitment §1, with `generate_split`'s default ratios and **no tuning**,
reproduced `split_hash`, `search.content_digest`, `membership_digest`, the whole
`sealed` block and every partition count **identically**. That invariance is what
made replacement a provenance repair rather than a governance act: the split was
never wrong, only the receipt's provenance claims were.

Two source defects fixed: the producer emitted no `split_policy`/`task_type` (so
the commitment was unreadable without recomputing a hash), and
`row_content_binding`'s docstring claimed the producer called it while the
producer used a different canonicalisation. Fixing the second made regenerated
bindings reproduce the shipped ones exactly (1820/1820, 5916/5916),
independently confirming the reverse-engineering at `3a75f91` was correct.

Side effect, recorded not celebrated: delivery order changed (lexicographic →
dataframe order), so folds and all development scores changed, and the A/C
convergence on v6_reg vanished. **A result that flips when the fold assignment
changes is low-confidence whichever way it lands.**

Generalisable: *an artifact asserting its own provenance in prose is not
evidence of provenance; compare its shape against the producer it names.*

Original finding follows.

---

Found 2026-08-13 while verifying V-6 prerequisites before freezing finalists.
Instrument: `docs/v6/v6_custody_policy_binding_attack.py`, committed RED 4/5 at
`10dfd91`. **BLOCKS the V-6 confirmation event.**

**Not a membership defect.** `row_content_bindings` reproduced 1820/1820 and
5916/5916 at `3a75f91`; delivered rows are correct and that is not reopened.
The untested proposition was whether the artifact's declared *split policy*
binds anything.

**The defect:** both custody artifacts carry the identical
`split_policy_digest` `f23d63adaa7c1be8...` while declaring
`TEMPORAL_HOLDOUT`/`binary` and `GROUPED_TEMPORAL_HOLDOUT`/`regression`.
`_policy_digest` hashes policy, task_type, target_col, group_key, time_key,
time_direction, both ratios and seed. The studies differ in at least three of
those, so equal digests are impossible from that function — **and this needs no
knowledge of the unstated ratios or seed**, because no assignment of them can
make two different policies collide. That argument is what makes the finding
unarguable.

**Three consequences:**
1. The declared policy is unbacked — it could be changed and the commitment
   would not move.
2. Each artifact asserts `"produced by the deterministic custody path
   (split_policy.generate_split)"`. That claim is **falsified by the artifact's
   own field**. Prose claiming provenance is not evidence of provenance.
3. The generator is **not in the repository** — `ced8c83` added artifacts only.
   They are `immutable: true` and are the authority for every downstream
   partition decision, yet nothing committed can regenerate or audit them.

**X-E settled it structurally** (`0639d89`, now 5/6 RED). Independent of the
digest argument, and not a name check — it compares the emitted top-level key
set and literal payload text against `build_search_membership_artifact`'s own
source. Three divergences in both artifacts:
1. two top-level keys the producer never emits: `split_policy`, `task_type`
2. `authority` literal differs (`"NOT by any run or agent"` vs the producer's
   `"NOT by the connected run and NOT by any agent"`)
3. `prohibited_content` literal differs (word order: `labels, features, class
   rates` vs `labels, class rates, features`)

**Conclusion is no longer "a field is wrong".** These are hand-authored records
asserting deterministic provenance they do not have. That also explains X-A
directly: the digest is constant across two studies because nothing computed it
per study.

**Standing rule reinforced:** the instrument refuses to search for parameters
that reproduce the stored digest. An encoding adjusted until it matches is
fitted to the answer — same reason Codex refused to guess the binding encoding
at `3a75f91`.

**Repair is a governance act, not an edit** — regenerate custody through the
deterministic path with the generator committed. Owner's to authorize.

**Second open item:** the pre-commitment (§8) requires the 2 study-level
criteria to be frozen *before any development run*. Development has now run
(`a1d9431`), so that ordering is already violated. The proposed recovery is a
criterion with **zero free parameters**, derived mechanically from §2's
pre-committed MDE (≤0.10 balanced-accuracy) and relative-SE (≤4%) targets, on
the argument that a zero-degree-of-freedom rule cannot be fitted to observed
scores regardless of when it is written. Owner must rule on that.

See [[v6-arm-capability]], [[wp2-divergence-diff]].
