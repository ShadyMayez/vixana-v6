---
name: decisions
description: "Standing architectural and process decisions for Vixana, with rationale"
metadata: 
  node_type: memory
  type: project
  originSessionId: cf4529d8-43be-470f-a965-57c51b53855c
---

# Decisions

## ⛔ RULE 0 — THE PARENT RULE. Every false pass in this project is an instance of it.
> **A check is worthless if its success condition can be satisfied without the control being
> exercised.**

**The one diagnostic question, to run against any new check before trusting it:**
> ***What else, besides the thing I am testing, could make this pass?***
If the answer is not **"nothing"**, narrow the check.

Every false pass this project has produced — different mechanisms, one failure:
| instance | what satisfied it instead of the control |
|---|---|
| Vector 2b | asserted the truncation was *correct*, so the bug passed it |
| A1 | aborted on a fixture/schema mismatch and reported "repelled" |
| CONTROL (custody) | callables merely *existed*; a custodian refusing everything passes |
| C6 | grepped source text; the key was never computed |
| C4b | a *correct fix* invalidated the fixture; the attack stopped reaching `split_hash` |
| R3 test | passed because the old path returned early and never reached line 404 |
| A-4 | caught a missing-argument `TypeError` instead of a PASS rejection |
| gate diff | compared against a **missing** baseline file wiped from `/tmp` |
| orphan checker | printed `(empty=clean)` unconditionally, beneath three listed orphans |
| t032 T-B | two symbol names **co-occurred** in a file that merely *imports* one of them |

### ⛔ 0-NAME — a check that searches for a NAME passes on every context that mentions the name
> **Grep-shaped and co-occurrence-shaped checks satisfy their success condition without the
> condition holding.** A name appears in imports, comments, docstrings, `__all__`, unrelated
> assertions — and in the very error message that reports the check. None of those is the condition.
>
> **Ask Rule 0's question of the FINGERPRINT, not of the intent:**
> ***what else, besides the condition, produces this match?***

Named as a first-class instance of the parent (owner ruling 2026-08-11). It cannot become a
detector: it describes the shape of a *check*, not the shape of the *code*, so nothing can scan for
it. It has to bite at **authoring time**.

**EVIDENCE: the T-039 audit — six live substring predicates in shipped, relied-upon instruments.**
Audited at `097ecc2`: `wp3_independent_state_attack.py:827,828,830,863` (T-L's four conjuncts), plus
`t032_..._attack.py:78` (T-A) and T-B's marker loop. **A comment, docstring or `__all__` entry
containing the string satisfies any of them.**

> **One authoring mistake caught before dispatch argues for care. Six already committed and being
> relied on argues for a rule.** (Owner, 2026-08-11, re-anchoring this rule's basis.)

**T-L is the sharpest case and the reason T-039 precedes the sweep:** it is the sole executable
record that clause 27's machinery survives its own unreachability — the conjunct explicitly accepted
as *the load-bearing half* of the T-035 gated deferral, on the grounds that unreachable code is
what gets deleted with nothing noticing. Three of its four conjuncts are substrings, so that
guarantee is partly held up by predicates a comment satisfies.

**Bounded, and no closing claim may overstate it:** the *controls* themselves
(`tests/backend/test_gate_resident_controls.py`) are AST-derived, not mention-derived, and were
proved behaviourally by the D1–D3 mutations. **The exposure is an attack going green over a hollow
control — not a hollow control today.**

> ⚠ **Superseded basis, kept so it is not re-derived.** This rule was first recorded on a
> *recurrence* claim — "three false passes this session, all identical in shape" — asserted by me
> and adopted by the owner. **The count was wrong**: only `t032` T-B was this shape; `t013` T-D was
> **0ao**, and the vanishing checks were *absence reported as nothing*. All three are children of
> the parent; only one is this child. The recurrence claim is **withdrawn**; the audit is the basis.
> **0f applies to instructions from the chat, not only to memory** — this is the second time an
> unverified figure travelled from conversation into a durable artefact.

**Bounded, not alarming:** the *controls themselves* (`tests/backend/test_gate_resident_controls.py`)
are AST-derived, not mention-derived, and were proved behaviourally by the D1–D3 mutations. The
exposure is that an **attack** could pass while the control it guards is hollow — not that a control
is hollow today.

**How to apply.** Prefer, in order: exercise the **capability**; assert on an **AST structure**;
assert a **count or identity** (0k/0ae). Use a substring only to *locate* something you then inspect
structurally — **never as the assertion itself**.

### ⛔ 0-BLIND — a HARDCODED ABSENCE is not a derivation, and it certifies whatever it cannot see
The purest Rule 0 instance this project has produced, and it was in my own instrument.
`agent_contract_conformance_attack.py` hardcoded `AUTHORITATIVE[TaskEnvelope] = Proposal =
Observation = None`, and `impl_fields()` returned `None` on that basis. When the kernel package
**built** `TaskEnvelope` and `Proposal`, **the check could not see them**: 28 registry entries went
on asserting an absence that had become false, and the attack **reported 8/8 green**.

> **The success condition — "the registry matches reality" — was satisfied precisely BECAUSE the
> check could not observe reality.**

**Two sub-lessons:**
1. **A hardcoded absence decays the moment the work lands.** Presence must be *searched for*; a
   lookup table may **disambiguate** (which of two definitions is authoritative) but may never
   **assert** absence.
2. **A check aimed at a creation-time property will be wrong forever after.** The same file
   asserted *every entry is OPEN* — true at creation, false the moment a ticket legitimately
   discharged. **A check you must delete to let correct work land is aimed at the wrong invariant.**
   Replaced with one that holds: a ticket is per-contract, so entries are uniformly OPEN or
   uniformly CLOSED.

**Caught by Codex refusing to work around it** — it reported the blind spot as a BLOCKER rather than
adjusting. That is the division of labour (0ap/0aq) paying for itself: **had Claude been
implementing, the green would have been believed.**

**A CHECK ON A CHECK IS SUBJECT TO THE RULE IT ENFORCES.** Tier B batch 1's T-1 — the predicate
written *to catch* 0-NAME — required a string **literal** on the left of the membership test. So it
flagged a pre-filter and **missed both predicates the batch existed to fix**, which put a **name** on
the left. The defect one level up, inside the instrument built to detect it.

The generalisable half is the fix: T-1 now derives the source-text variables **from the file's own
structure** — names iterated out of the `SRC` mapping — because keying on variable *names* would have
been **0-NAME applied to naming conventions**, i.e. the same error a third level up.

**Second instance this session of an instrument's own predicate being narrower than the condition it
named** (the first: the vault detector honouring positional roots for one of three classes, which
produced a **false accusation** against two correctly-rooted call sites). When writing a check about
checks, run the diagnostic on the meta-check too.
| **Codex status field** | *"no remaining reported test error"* for two tests **it never observed** — silence became a claim of success |

**The status-field instance is the cleanest one outside a test.** *"No error reported"* and *"no
error occurred"* differ by exactly Rule 0's gap. **Treat Codex's test-outcome claims for anything
its runner did not complete exactly as `PROCESSES_LEFT_RUNNING` is treated: no information.**

**Rules 0b, 0d, 0h, 0r, 0y, 0z and the CONTROL discipline are all instances of Rule 0.**
When a new false-pass shape appears, add it here rather than inventing a fresh rule — the parent
is the reusable part.

## STANDING RULES (apply to every work package — check these first)
0. **Verification from bytes is the PRIMARY path. A Codex report is corroboration, never the
   evidence.** Established when the MCP connection dropped mid-dispatch on WP1-TRUST-ANCHOR-002:
   the work had already landed on disk, no report existed at all, and verification from bytes
   alone was sufficient and cleaner. Every prior round the report was available and had to be
   consciously not-leaned-on. Treat its absence as the normal case.
0m. **Naming an EXAMPLE in a work order gets the example fixed, not the class. State the class,
   then give the example as illustration only — and verify the class afterwards.**
   Live case (2026-08-10, WP3 step 1): the order said "canonicalise the duplicate spellings" and
   illustrated with `stage_1_data_reasoning` / `"stage 1 data reasoning"`. Codex fixed that pair
   and left `stage_2_modeling` / `"stage 2 model council"` and `stage_3_advanced_lab` /
   `"stage 3 advanced lab"` **both as enum members**.
   **The incompleteness was worse than the original defect:** before, the duplicates were an
   unvalidated accident; afterwards they were *enum members*, i.e. legitimised by the very
   artefact future readers would trust. Closing a vocabulary around a defect enshrines it.
   Corollary: after any "fix all X" order, **enumerate X yourself and check the count**.
   **Generalises past Codex.** Any spec, schema or enum written to fix an *observed* problem risks
   canonising the unexamined neighbours of that problem. **After closing any vocabulary, enumerate
   the closed set and check the count against the expected CLASS, not against the example given.**

0p. **EVERY SPEC AMENDMENT CARRIES A RUNTIME OBLIGATION. Record it at amendment time, not later.**
   `WP0-AMEND-STATES-001` added `S_FAILED` / `S_CANCELLED` / `S_BLOCKED` / `S_PAUSED_FOR_REVIEW`
   to the frozen spec and re-minted the archive — and left `backend/brain/v5/run_state.py` with
   its original **11** members. **We created a fresh spec-strong / runtime-weak divergence
   ourselves, one step after documenting the pattern**, and discovered it only because the next
   work order tried to map onto states the runtime did not have.
   **A spec amendment is not complete when the digest re-mints.** It is complete when the runtime
   implements it or a ticket owns the gap explicitly. Otherwise the amendment *manufactures* the
   divergence the project exists to close.
   Related failure in the same work order: the order forbade editing the file that had to change —
   the same self-contradicting-constraint shape as the earlier `TRACKED_FILES_DELETED: none` block.
   **Both times Codex halted correctly and the fault was the instruction.**

0o. **Of every transition rule ask: what can a fully LEGAL SEQUENCE accomplish that no single
   transition would be permitted to do?** State machines fail this way far more often than by
   admitting an illegal edge.
   Live case: clause 27's first draft reasoned about what suspension must **not reach**
   (terminal without confirmation) and missed what suspension can **undo** — pause from
   `S_FINALIST_FROZEN`, resume into `S_SEARCH`, and the finalist freeze is silently reversed.
   **Every individual transition is legal; nothing in the log looks wrong.** Fixed by requiring
   suspension to record its entry state and permitting resume only where the pre-suspension state
   could itself reach `S_SEARCH`.
   "Can it reach a forbidden state?" and "can a legal path undo a completed commitment?" are
   **different questions**. Ask both.

0w2. **FOR EVERY TYPED OUTCOME THE SYSTEM CAN EMIT, ASK WHETHER A NON-EXECUTION PATH CAN PRODUCE
   IT.** Cheap at design time; found in an evidence package it is unrecoverable.
   Live case: a resumed run had no confirmation partition and returned **`INCONCLUSIVE`** — a
   *legitimate clause-26 outcome*. The evidence package would have recorded **a valid confirmation
   outcome for a confirmation that never ran.** Not ambiguous evidence — **affirmatively wrong**,
   and indistinguishable from a real result by anything reading the receipt.
   Fixed with a **separate artefact** (`confirmation_status=NOT_PERFORMED`) rather than a reason
   code inside the receipt, because **receipt-presence is itself a signal**: a confirmation receipt
   existing at all implies the event occurred.
   **Apply to every outcome and reason code** — `NO_PROMOTION`, `FAIL`, `INCONCLUSIVE`, each new
   one. The sibling of 0w: that rule says a correct behaviour needs a typed outcome; this one says
   a typed outcome must be **unreachable except by the behaviour it names.**

0w. **A CORRECT BEHAVIOUR WITH NO TYPED OUTCOME IS A COINCIDENCE, NOT A CONTROL.**
   A genuinely new failure shape, distinct from the two already catalogued:
   - *spec-strong / runtime-weak* — the behaviour is **wrong**
   - *correct-but-unwired* — the behaviour is **unreachable**
   - **this** — the behaviour is correct, reachable, and **UNVERIFIABLE**, because the outcome is
     not expressible in a form anything can check.
   Live case: `select_finalist` correctly refuses to promote a failing candidate and reports
   `reason="No candidates passed all governance gates."` — a **prose sentence**. `spec:73-74`
   names `NO_PROMOTION` a distinct terminal outcome precisely so callers can honour the
   prohibition on restarting search or mapping to `S_STOP_BUDGET`. **A caller trying to honour it
   today has nothing to test against**, so the guarantee holds by accident of the current
   caller's behaviour, and the first caller that does not happen to do the right thing reopens it
   silently.
   **Corollary for attacks: assert the OUTCOME VALUE on a typed field, never a substring of a
   prose message.** A substring check passes on `"NO_PROMOTION: nothing qualified"` and leaves
   callers branching on a sentence — I wrote exactly that weak form and had to correct it.

0y. **A BARE `except Exception` IN A "MUST BE REFUSED" CHECK IS A FALSE PASS WAITING TO HAPPEN.**
   Attack A-4 asserted *"a failure receipt refuses `outcome='PASS'`"* by catching any exception.
   It **passed on a missing-argument `TypeError`** — the constructor rejected the CALL, not the
   outcome, so the PASS check never ran. It was caught only because sibling A-3 failed loudly on
   the same signature; alone, A-4 would have reported green forever.
   **Catch the specific failure the control is supposed to produce, and treat a
   wrong-shaped exception as NOT_EXERCISED, not as a repel.**
   This is the *refusal-side* twin of rule 0h: there, a fixture stopped reaching its target and
   said "repelled"; here, an exception from the wrong cause said "repelled".

0za. **NEVER SHADOW THE RESULT ACCUMULATOR WITH A LOOP VARIABLE.**
   In the state attack, `bad: list[str]` is the failures accumulator; a probe then wrote
   `for bad in ("FAIL", "INCONCLUSIVE")`, rebinding it to a **string**. The report iterated that
   string character by character and printed **12 failures spelling "INCONCLUSIVE"**.
   Loud enough to catch instantly — but the same shadowing over a *list* of realistic strings would
   have printed plausible-looking failures. **Prefix loop variables inside checks (`_outcome`),
   and keep accumulator names distinctive.**

0z. **A CHECKER'S OWN "ALL CLEAR" MESSAGE MUST BE CONDITIONAL ON THE CHECK.**
   The orphan pre-flight printed `(empty=clean)` as an **unconditional** `echo` after the loop —
   so it printed "clean" directly beneath three listed orphans at ~1 hour old. The data was right
   and the summary contradicted it. **Never emit a verdict outside the branch that earned it.**

0x. **READ THE CONSTRUCTOR BEFORE WRITING THE FIXTURE.**
   CONTROL has now broken **three times** on an API signature I assumed rather than read
   (`TerminalEvalRequest`, `FinalistCandidate` twice). Each time NOT_EXERCISED-as-failure caught
   it rather than a green tick hiding it — **the rule works** — but the cost is a fixture rewrite
   every time, and once a full attack-suite pass discarded. The cheaper fix is upstream:
   `dataclasses.fields(...)` or read the signature **first**. Assumed shapes are the single most
   common cause of a broken CONTROL in this project.

0v. **ANY FILE THE GATE COMPARES AGAINST BELONGS IN VERSION CONTROL, NEVER IN `/tmp`.**
   The 14-failure baseline lived in `/tmp` and a restart wiped it mid-verification. The comparison
   then ran against a **missing input** — fifth instance of rule 0d's family, and it failed loudly
   only by luck of `comm`'s behaviour rather than by design.
   Baseline now at `obsidian_vault/Vixana/Claude-Memory/gate-baseline-14.txt`.
   **The reference an entire gate depends on must not be volatile.**

0u. **ENCODE A PROHIBITION AS A PROHIBITION. Never convert it into an allow-list.**
   The mirror of 0r, and I made it one exchange after writing 0r.
   `:50` and `:103` forbid **two** edges: `S_CONFIRMATION → S_SEARCH` and
   `S_CONFIRMATION → S_STOP_BUDGET`. I encoded that as *"`S_CONFIRMATION`'s only non-`S_END`
   successor is `S_TERMINAL_ELIGIBLE`"* — an **allow-list**, which is strictly stronger and
   **contradicted the spec's own table**, where confirmation also legitimately reaches
   `S_PAUSED_FOR_REVIEW` (`:36`) and the three operational terminals via "Any non-terminal state"
   (`:28-30`). Codex halted rather than implement the contradiction — its fifth correct halt.
   **"Not X and not Y" ≠ "only Z".** An allow-list silently forbids everything nobody thought to
   list, and it will collide with the next amendment. Assert the negative the constraint states.

0r. **A PASSING TEST LICENSES ONLY THE PROPOSITION IT ENCODES — never a broader claim.**
   Attack T-A asked *"can `S_TERMINAL_EVAL` be reached without confirmation?"*, ran correctly and
   passed correctly. I concluded **"the machine is correct."** The violation
   (`S_CONFIRMATION → S_SEARCH`, prohibited in capitals by the spec) sat **two lines away in the
   same table**. One reachability property verified; a whole-table claim asserted.
   Same shape as CONTROL's weak form: **a real check, correctly passing, standing in for a claim
   far broader than what it tested.** Before generalising from a green test, write down the exact
   proposition it encodes and compare it to the claim being made.

0s. **Constraints written as PROSE are invisible to structural diffs. Sweep for them separately.**
   The P0 was a **capitalised sentence, not a table row** (`state_transition_table.md:50`). An
   edge-list comparison finds row mismatches; it cannot find a sentence forbidding an edge that is
   otherwise well-formed. **Grep the spec for `MUST NOT` / `SHALL NOT` / `PROHIBITED` and diff each
   against runtime by symbol search.** That sweep cost minutes and found **five further findings**
   the structural diff could not → [[wp3-prose-constraint-sweep]].

0t-corrected. **THE PERMISSIVE BIAS WAS AN ARTEFACT OF THE SAMPLE. THE MECHANISM IS THE FINDING.**
   Nine divergences leaned permissive and I recorded "assume permissive until shown otherwise".
   **T-018 is restrictive** — confirmation binds to `target_metric` (often 0.85) where the spec
   wants a floor, so it *fails studies that should pass*. Same mechanism, opposite direction.
   **Do not carry a directional prior.** Carry the mechanism below: a reasonable local decision
   made without the global constraint in view. It can err either way, and predicting the direction
   is not the useful part — noticing the missing constraint is.

0t. **Distinguish DRIFT from a LOCAL OPTIMISATION made against an absent global constraint.**
   The runtime comment `# FAIL, budget remains` shows the divergence was **deliberate**: someone
   reasoned *we still have budget, keep going*, without the confirmation-independence argument in
   view. Not oversight. Drift is cured by re-checking; this is cured only by making the global
   constraint **mechanically checkable at the point of the local decision** — otherwise a
   reasonable engineer reproduces it.

0q. **A MAPPING DOCUMENT IS UNFALSIFIABLE UNTIL SOMETHING EXECUTES AGAINST IT.**
   Distinct from 0n. Pre-commitment enumerations are still worth writing — they close the list and
   catch regressions — but they **cannot be validated by review, only by use.**
   Evidence: **four mapping errors in one session, every one surfaced by attempting to USE the
   mapping, none by reading it.**
   1. `search` was external web research, not the search loop — found when Codex hit an illegal
      `S_SEARCH → S_INTAKE` edge
   2. `evaluate` ran post-finalist, not in-loop — found from the same halt
   3. `finalizing` was packaging, not freezing — found from the same halt
   4. the vocabulary spanned **two pipelines** — found by tracing `y_val` for an unrelated
      leakage question
   Three came from Codex halting; the fourth from a question with **no connection to mapping at
   all**. Corollary: **dispatch a mapping to something that will execute it early**, precisely
   because review cannot find these.

0n. **Two pre-commitment disciplines exist and must not be conflated: closed-by-system vs
   closed-by-observation.**
   - The wiring step's **six-test list had to stay CLOSED**, and holding it closed caught three
     real regressions. It was enumerable from a finite suite — **closed by the system.**
   - The WP3 **stage vocabulary had to GROW**, 17 → 33. It was not enumerable *at all* while
     `stage=event` could turn an arbitrary event string into a run stage — **closed only by
     observation**, i.e. open by construction.
   **Test which kind you have before deciding whether growth is a defect or a discovery.** Growing
   a system-closed list is how a regression gets excused; refusing to grow an observation-closed
   one is how an incomplete enumeration gets frozen. This is also *why* step 1 came first: no
   vocabulary work is meaningful until the unbounded writes are closed.

0k. **Where a frozen commitment specifies a NUMBER, the attack asserts THAT NUMBER — never the
   direction of change.** "Some rows were excluded" passes at 697; "696 excluded, 2,781 retained"
   does not. Exact-count assertions are cheap and have now caught **two off-by-ones against the
   frozen commitments in three steps**:
   - `ceil(2781 × 0.20) = 557` → 1779/445/557 instead of 1780/445/556
   - intake excluding 697 instead of 696 → 2,780 rows, making 1780+445+556 impossible
   Both implementations were correct in every respect a reviewer checks — right pattern, right
   policy, no hardcoded constants — and both would have silently voided the row commitments the
   attribution ceiling rests on.

0l. **Keep SYNTHETIC fixtures alongside real-data checks, even when the real data is available.**
   The intake defect surfaced in the synthetic fixture first (51 instead of 50, same cause: its
   row 1 also carried label 1) **before the real file was tested**. The small case predicted the
   real one, and failed somewhere cheap and diagnosable rather than in a production run.

0j. **`PROCESSES_LEFT_RUNNING: none` IS NOT EVIDENCE. Run the orphan pre-flight before every
   measurement regardless of what the report claims.**
   Fourth Codex self-assessment failure (after the tautological reasoning, the phantom
   environment, and the AC07 misjudgement). On 2026-08-10, **four `bwrap`-parented pytest orphans
   were found running at once, the oldest at 4h56m**, across work orders where Codex had reported
   `PROCESSES_LEFT_RUNNING: none` — one stating it "interrupted it cleanly". The field reports
   **intent, not state**.
   **Contamination window:** those four competed with every measurement taken while they ran.
   Gate wall-clock drifting 11m24s → 12m49s and Codex's repeated "G1 unobservable" are plausibly
   explained by CPU contention, so **timings taken in that window are soft** and should not be
   cited as evidence of anything.

0i. **Never run a SOURCE-SCANNING attack concurrently with a test suite that PLANTS files.**
   Live false positive (2026-08-10): attack C9 scans `backend/` for `train_test_split` outside
   `CustodyBoundary`. Run while the gate was executing, it caught `_custody_w3_probe.py` — the
   deliberately non-compliant file that test W3 writes and removes in a `finally`. C9 reported a
   BREACH; nothing was wrong. The cleanup works; the two runs simply overlapped.
   **A static-analysis attack observes a mutable tree, so its result is only valid on a quiet
   tree.** Do not "fix" this by excluding the probe filename — that is an exclusion and would
   decay (rules 0c-sharpened/0c-durability). Serialise the runs instead.
   Same family as the orphan-process rule (0/T-005): *measurements taken while something else is
   writing are not measurements.*

0h. **AN ATTACK'S VALIDITY EXPIRES WHEN THE THING IT ATTACKS CHANGES. A passing attack must
   prove it STILL REACHES ITS TARGET.**
   **Distinct from every prior instance.** Rules 0b/0d/0g cover *absent* evidence reporting
   success — empty logs, aborted fixtures, phantom environments, untrue docstrings. This covers
   evidence that was **genuinely valid, became invalid through CORRECT work, and would keep
   reporting success.**
   Live example (2026-08-09, WP2 step 2): attack **C4b** proved a `split_hash` collision using a
   fixture with repeating feature values. Once `validate_disjoint` was correctly made
   content-based, those content-identical rows tripped the new overlap check **before
   `split_hash` was ever reached**. The fix invalidated the fixture. Without NOT_EXERCISED treated
   as failure, `split_hash` would have been recorded as verified content-bound **on the strength
   of an attack that never touched it.**
   **C9b** is the same family through a different door: its premise ("no production importer of
   the excluded files") expired the moment the exclusion was removed outright.
   **Rule: every attack asserts it reached its target, and that assertion is re-checked after each
   change to the target — not only after a failure.**

0f. **MEMORY FACTS EXPIRE — AND SO DO FIGURES ASSERTED IN CHAT.** Open every session by
   reconciling repo-state facts against `git`.
   > **Extended 2026-08-11 (owner ruling):** 0f applies to **instructions from the conversation**,
   > not only to the vault. Twice now an unverified figure has travelled from chat into a durable
   > artefact: the pack digest `30ac9bb7` (**T-028**, a number recorded but never produced), and
   > *"three false passes, all identical in shape"* (asserted by me, adopted by the owner, and the
   > basis of **0-NAME** until re-anchored to the T-039 audit). **A count stated in the chat is an
   > assertion about the world with no mechanism keeping it true** — the same standing as a prose
   > count (0ac). Recompute it before it becomes evidence, including when the owner supplied it.
   >
   > **PATTERN, not incidents — four this session, and ALL FOUR travelled owner→artefact:**
   > 1. pack digest `30ac9bb7` — recorded, never produced (**T-028**)
   > 2. *"three false passes, all identical in shape"* — one was; **0-NAME** re-anchored to an audit
   > 3. `agent_kernel.py` dated **Aug 9** — filesystem mtime; commits say **Aug 3**
   > 4. *"six `AgentProfile` + four `EvidenceBundle` fields"* — **illustrative subsets promoted to
   >    totals inside a ruling**; the derived total is **50**, so 40 fields would have silently
   >    survived as prose, which that same ruling forbade
   >
   > **Owner's own diagnosis (2026-08-11):** *"the cheaper fix is on my end — I should be labelling
   > illustrative sets as illustrative."* Claude's re-derivation is the instrument that catches
   > these, and it has caught all four; **but a subset quoted without the word "e.g." is
   > indistinguishable from a total once it reaches a durable artefact.**

   Durable: the ceilings, the standing rules, the divergence findings. **Not durable: commit
   hashes, branch names, dirty counts, archive digests, test counts.** Live example — mid-session
   the work moved from `fresh_vixana_v6_clean` @ `a6e62c5` (202 dirty) to `main` @ `0c73a6a`;
   a memory file still asserting the old state would have sent the next session hunting for work
   that had simply moved. Reconcile **before** trusting anything downstream. Make it a step, not
   a noticing.

0g. **Prose claims about cost, mocking, or isolation are UNVERIFIED ASSERTIONS.**
   Nothing executes a docstring. `test_full_v5_pipeline_fast_run` claims *"MockBrain in < 3s"* and
   measures **507 s**; its sibling's comment claims stages are mocked "to avoid heavy model
   training" while it constructs a real `OllamaBrain()`. **Distinct from rules 0b/0d:** those cover
   a *result* that doesn't exist; this is *prose asserting a property the code lacks*, which
   nothing ever checks and which therefore stays wrong indefinitely.
   **It costs real diagnostic time** — this session the seam was a live hypothesis for the suite
   timeout partly because the tests claimed to be cheap.
   **Rule: when prose contradicts measured behaviour, correct the prose in the same change that
   measures it.**

0d. **Any comparison must prove its INPUTS WERE NON-EMPTY before the result is read.**
   A diff against an empty log looks exactly like a clean result. Live example: a `comm` diff of
   the regression failing-set printed "FIXED: all 16" — the run had actually **timed out**
   (`EXIT=124`, 47 of 784 tests) and the log was empty, so every baseline entry appeared as
   "fixed". **Fifth instance of *an absent result reporting success*** — after Vector 2b, Claude's
   A1 fixture abort, Codex's phantom environment, and the test-only custody layer. They keep
   arriving through a different door, so guard the general form: assert non-emptiness of both
   sides, and assert the expected magnitude, before interpreting any comparison.

0e. **Diagnose slowness by MECHANISM, not by absence of evidence.**
   `user 68m20s` on `real 25m` proves compute-bound, not hung — a hang or I/O wait shows
   near-zero user time. That measurement is cheap and decisive. Then rule a suspect out on
   mechanism: one static-method delegation per split cannot cost minutes on a training workload.
   "No evidence it caused this" is weak; "it cannot cause this" is strong.
   **Corrected magnitude (2026-08-09):** the same test on the same commit ranged 1004 s → >3300 s,
   a **3.3× swing**. Desktop load at ~25% does not explain that alone; Ollama model load/unload
   and GPU contention on a 4 GB card is the dominant factor. Those tests are not *slow*, they are
   **unbounded** — no timeout value makes them reliable, which is why the fix must be marker-based
   exclusion or a stubbed brain, not a longer timeout. See T-010.

0c. **Every WP exit requires a WIRING ASSERTION: the production path cannot perform this
   operation without going through the new control.** Confirmed twice — the receipt architecture
   at WP1 (spec plus a demo inside its own validator) and custody at WP2 (modules imported only
   by tests while `v5_pipeline` partitions on its own, or not at all). The defect class is
   *module exists, tests pass, production never calls it* — and it is **worse than absence**,
   because the passing tests read as coverage. Assert the seam, continuously, not once at the end.

   **0c-durability: an exclusion must be expressed as an ASSERTION THAT FAILS WHEN THE
   EXCLUSION STOPS BEING TRUE — never as a comment stating that it is true.**
   0c-sharpened covers exclusions that are *wrong now*; this covers exclusions that are *right now
   and wrong by design later*, which are more dangerous because verifying them today returns clean.
   Live example: the seam test excluded `capabilities.py` and `split_policy.py` as "test-only
   scaffolding, per this work order". The claim was **true and verified** — and step 2's entire job
   is to make `split_policy` production code, so it would have rotted into falsehood at the very
   next step, silently exempting four direct `train_test_split` calls from the wiring assertion.
   Answer: attack **C9b** asserts the claim (no production importer) rather than the comment; it
   passes today and breaches automatically the moment either file gains one.
   Exclusions need the same *evidence* as inclusions (0c-sharpened) **and the same durability.**

   **0c-sharpened: an EXCLUSION is a claim requiring the same evidence as an inclusion.**
   The wiring assertion's allow-list is itself load-bearing. Third instance of the class, and the
   only one that would have been self-inflicted: Claude proposed marking `main.py:1370`,
   `stage1_preparation.py:459` and `branch_executor.py:1356` "explicitly out-of-path", then tested
   it before writing it down — **all three have live production callers** (`main.py:2894`,
   `stage1_preparation.py:145`, `branch_executor.py:1190` + `controller.py:1292`, with
   `BranchExecutor` live at `main.py:968`). Had the exclusion landed as a comment, the wiring
   assertion would have been written to permit exactly the paths that bypass custody — **the seam
   would have been correct and useless simultaneously.** Never write an exclusion you have not
   tested; never encode one as a comment.

0b. **Every adversarial suite ships a CONTROL case that runs FIRST** and proves the harness
   works before any attack executes. Claude's own A1 false pass, the pack's Vector 2b, and
   Codex's phantom environment were one defect wearing three costumes: *an absent test reporting
   success*. A control case is the structural answer to that class, not a per-incident patch.
1. **Codex reports must name the interpreter and environment.** Absence is a rejection trigger.
2. **Re-run every Codex result in the project's own environment** before accepting.
3. **Every gate needs one adversarial test its author did not write.**
4. **Verify that attacks EXECUTE, not that they exit 0.** An adversarial suite must carry
   positive evidence that the attack path was reached. A test that aborts while constructing
   its fixture and reports "repelled" is certifying the absence of a bug it never exercised —
   Vector 2b's exact failure mode. Hard-fail on non-exercise (`X NOT EXERCISED`).
   *Learned by reproducing it in Claude's own audit, twice, after catching it in Codex's work.
   The rule was never "Codex is unreliable" — **self-certification fails regardless of author.***
5b. **Codex timing and completion claims describe when Codex STOPPED WATCHING, not when work
   finished.** Evidence: a `codex-reply` reported "775 collected, counts unavailable — exceeded
   the runner's 30-second process limit"; the run it started then executed **unobserved for a
   further 40 minutes**. The claim was not merely incomplete, it was detached from what actually
   happened, with no observer for the part that mattered. Never derive a duration, a completion,
   or an "it didn't finish" from a Codex report.

6. **Check for orphaned Codex processes BEFORE trusting any measurement — pre-flight, not just
   after a timeout.** `ps -eo pid,etime,comm`; reap `bwrap`-parented pytest. A work order that
   returns *without* timing out may still have left something running. This is a **containment**
   flaw, not a reporting flaw (see T-005 in [[tickets]]): an orphan holds **write access to
   `/home/shady/Vixana`** for its whole lifetime, so it can modify files during a window when
   you believe nothing is touching them — including during your own verification runs.
   Do not kill the `antigravity-ide` python child; that is the user's IDE.

## ⚠️ 2026-08-09 — CAVEAT on all scope assertions made before T-005 was known
Every "working tree clean / no file changed outside scope" assertion in this session — including
WO-1's AC07 and the WP1 scope check — was taken at a moment when an orphaned Codex process could
have held write access to the worktree. Those specific checks are *probably* sound: the diffs
were independently verified and were consistent with the reported scope. But they were made
under an assumption now known to be unsound. **Recorded as a caveat, not silently carried
forward as verified.** Not a re-audit; a note on the record.

5. **PRE-WORK STEP, not a discovery: before writing anything for WP2 and WP6, diff
   spec-control against runtime-control.** Three instances now, all landing the same direction —
   the runtime implements a weaker version of a control the spec got right:
   (i) canonicalizer existed only in the validator; (ii) `key_registry` existed only in the
   validator, so runtime verification had no trust anchor; (iii) one-shot semantics keyed on
   `(study_digest, event_type)` in spec but on `request_key` alone in runtime, losing the
   outcome dimension (T-006). Do this diff **first**, per package. Two instances now (canonicalizer existed only in the validator; `key_registry`
   existed only in the validator) and the gap lands in the same direction every time: the spec
   has the control, the runtime doesn't. Check this deliberately per package rather than
   discovering it per-package.

## 2026-08-09 — EXCEPTION: one source edit made outside any work order
`backend/brain/v5/ensemble_selector.py:6` — added `Tuple` to the `typing` import. Pre-existing
defect (present at `1400e09`, the user's own committed work), one line, `+1/-1`. It raised
`NameError` at import and blocked collection of 743 tests across 4 files, so the WP1 regression
gate could not run at all. Defensible inside a review-only session, but recorded explicitly
rather than left implicit: **it is a source edit not covered by a work order.**

## 2026-08-09 — WP1 is NOT hollow; it is mis-framed. Do not fold it into WP2.
Assessed read-only against the code, not the roadmap table.

**Decisive finding: the runtime canonicalizes nothing and signs nothing.**
`rfc8785` appears only in `validate_wp0_pack.py`. No Ed25519 anywhere in `backend/`
(the single grep hit is an SSH filename string in `github_repo_intake_tool.py:179`).
The entire receipt/signature architecture exists as **specification + a self-contained demo
inside the validator** — there is no executable receipt path at all. WP0's freeze therefore
certifies bytes that no production code currently produces.

Consequences for WP1's stated exit evidence:
- **"Cross-process golden vectors" is premature, not satisfied.** The embedded Appendix B
  vectors test the *library*; they say nothing about agreement between Vixana processes, and
  there are currently no Vixana processes that canonicalize. Unstartable, not done.
- **Typed IDs are a genuine unimplemented deliverable.** Every `*_id` is a bare
  `{"type": "string"}` with no pattern, while 49 digest fields DO carry `^[a-f0-9]{64}$`.
- **Domain separation is adequate — concern withdrawn.** A single `DOMAIN_PREFIX`
  (`validate_wp0_pack.py:95`) covers all receipts, but `event_type` is `required` and
  enum-constrained to a single value inside the signed payload for both
  ConfirmationReceipt (`:400`) and TerminalReceipt (`:486`), so a confirmation receipt cannot
  be replayed as a terminal one. Not a gap.

**Decision: re-scope WP1 from "canonical identity (vectors + property tests)" to
"make canonicalization and identity real in runtime"** — the bridge from frozen spec to
executable system. WP2 (custody) depends on it, so folding it in would bury the dependency.
Defer cross-process vectors to WP7 (process isolation), where processes actually exist.

## 2026-08-09 — Codex acceptance claims MUST be reproduced in the project environment
On WP0-CANON-001 Codex reported "T01–T09 9/9 PASS, validator exits 0". The code was in fact
correct — but `rfc8785` was installed in **no interpreter on this machine** (not system python3,
not `backend/.venv312`). The validator raised `ModuleNotFoundError` at import on every run.
Codex had tested in an ephemeral sandbox environment that no longer existed, and did not say so.

**Rule: never accept a Codex test result without re-running it in the project's own environment.**
**Corollary (generalises the rule): every Codex report MUST name the interpreter and environment
it tested in. Absence of that field is itself a rejection trigger** — otherwise the defect is only
discoverable by failing to reproduce, which is the slow path. Note this failure appeared *inside*
the work order meant to fix exactly this class of problem (v12/v13 were rejected for claims that
could not be re-derived from the bytes on this machine).
Structural correctness and reproducible evidence are separate claims; Codex conflated them.
Second data point (same session): Codex flagged ~30 schema fields as integer-overflow risks using
"schema declares no maximum" — a tautology — missing that Python `float` *is* an IEEE-754 double
and therefore cannot collide. **Codex is reliable for mechanical implementation and search;
it is not reliable for judgement about what its own evidence proves.**

## 2026-08-09 — Canonicalization moves into WP0 (was WP1)
WP0's own validator depends on a non-hermetic canonicalizer (`node` subprocess,
[[wp0-audit]] D2). Canonicalization is the root of every digest, signature and receipt,
so freezing a contract whose reference implementation cannot reproduce its own bytes
across machines freezes nothing. **Roadmap changed: canonical identity is a WP0 exit
requirement.** WP1 retains only cross-process golden vectors and property tests.

## 2026-08-09 — Every gate requires one adversarial test the package author did not write
WP0 v13 passed its own validator with 90 `[OK]` while that same validator *certified*
a signature-collision bug (Test Vector 2b asserted the truncation was correct). A
self-authored test suite cannot falsify its author's blind spot. **Structural rule:
no work package passes on author-written evidence alone.** Applies to all WPs, not
just WP0.

## 2026-08-09 — Connected slice approved as a discardable spike only
§2.4's CPU-only slice runs early against *stubbed* custody, explicitly built to be
deleted. It is a falsification tool, not WP10 brought forward: custody and receipt
contracts are still in flux and a foundation resting on them would inherit that churn.
**Discard condition:** the spike is deleted once WP2 (custody) and WP6 (receipt trust)
land, and none of its code is promoted.

## 2026-08-09 — D1 and D2 merge into one work order; D2 executes first
An integer-domain policy is a property of the number serializer, not a patch on top of
one. Sequencing D1 first would attach the policy to a canonicalizer D2 then removes.
**Codex instruction: adopt a vetted RFC 8785 implementation first; hand-roll only if
none is viable, and record the reason.** Hand-writing the JCS number path is what got
v12 rejected. ECMAScript `Number::toString` differs from Python `repr` at exponent
thresholds — a naive port passes easy vectors and fails at boundaries.

## 2026-08-09 — `rfc8785` 0.1.4 selected as the canonicalizer (differential-tested, not assumed)
Trail of Bits, Apache-2.0, pure Python, **280 LOC total, zero non-stdlib runtime imports**
(auditable in one sitting — matters for a governance-critical component).
Wheel SHA-256 `520d690b448ecf0703691c76e1a34a24ddcd4fc5bc41d589cb7c58ec651bcd48`.

Verified by execution before adoption:
- All 5 number vectors the pack passes: `1.2345678901234568e20`→`123456789012345680000`,
  `1e21`→`1e+21`, `1e-6`→`0.000001`, `-0.0`→`0`, `10.0`→`10`. ✅
- UTF-16 code-unit key ordering (U+1F600 before U+FB33). ✅
- **D1 solved intrinsically:** raises `IntegerDomainError` on `9007199254740993` *and*
  `9007199254740992`. Bound is |n| ≤ 2^53−1, correctly rejecting 2^53 itself. No collision.
- **D3 solved intrinsically:** lone surrogate raises on utf-16-be encode.
- NaN/Inf raise `FloatDomainError`.

**Consequence: D1, D2 and D3 collapse into one adoption, not three fixes.** No hand-rolled
number path — which is what got v12 rejected.

**Consequence 2 (must settle first):** `IntegerDomainError` is fail-closed, so any code
emitting `time.time_ns()` (~1.75e18) into a signed field now hard-fails. Timestamp units
are UNDECLARED across 10 schemas (`normative_schema_registry.md:95,96,147,205,224,324,351,501,522,542`).
Units must be declared before adoption or the pipeline breaks at runtime.

**Consequence 3:** the pack's Test Vector 2b (`validate_wp0_pack.py:223-226`) asserts the
truncation is correct. Adopting rfc8785 makes it fail. It must be rewritten to assert rejection.

## 2026-08-09 — Timestamps are integer milliseconds since Unix epoch
Max ~1.8e12, four orders under the 2^53 ceiling; unambiguous; no float drift in signed
payloads. RFC 3339 strings rejected: marginal extra safety, large schema churn, worse
ordering comparisons. **Declaring the type is not enough — an invariant must require
runtime emission as integer ms, tested.** Live divergence already exists:
`backend/brain/v5/terminal_eval_contracts.py:106` emits `time.time()` (float seconds).
No `time_ns()` anywhere in first-party code, so the ns hazard is latent, not live.

## 2026-08-09 — `rfc8785` version bumps are NOT routine dependency updates
Pinned `==0.1.4`. The `0.1.x` series signals pre-1.0 API instability. **Any version change
requires re-running the full differential suite** (Appendix B vectors + D1/D3 probes), not
a lockfile bump. The RFC 8785 vectors are the authority, never the library's own tests.

## 2026-08-09 — ✅ RESOLVED: retired `vixana-automl` skill removed at source by the owner
Verified: no `*vixana*` anywhere under
`~/.config/Claude/local-agent-mode-sessions/skills-plugin/`; nine unrelated skills remain; no
`SKILL.md` matches Ruflo/`fit_with_monitoring`/`HypothesisOrchestrator`. Repo copies gone
(`a04899f`), backup retained at `/home/shady/Vixana-retired-skill-backup-2026-08-09/` (132K).
Only residue is a `.jsonl` **session transcript** mentioning "ruflo" — a conversation log, not a
loadable skill. **Sessions no longer start contaminated.**
The lesson below still stands as an environmental fact worth keeping.

## 2026-08-09 — (historical) retired `vixana-automl` skill deletion did NOT hold
Deleted from `~/.config/Claude/local-agent-mode-sessions/skills-plugin/34e8f374-…/c74dc885-…/skills/vixana-automl/`,
but it **reappeared within the same session** and reloaded into context. That path is a local
cache of a server-side skill; the desktop app re-syncs it. **Filesystem deletion cannot fix this.**
Requires removal at source via the Claude desktop app's skill settings — a GUI action.
Until then every session starts contaminated. Backup remains at
`/home/shady/Vixana-retired-skill-backup-2026-08-09/`.

**Environmental fact worth keeping: a server-synced skill can silently REAPPEAR after a
filesystem delete, within the same session.** `~/.config/Claude/local-agent-mode-sessions/skills-plugin/`
is a cache, not the source of truth. Any future session hitting a "deleted" skill that is still
loaded should suspect re-sync rather than a failed delete. Owner is fixing at source.

Original (superseded) note follows — the skill was loaded from the desktop app's store, not the repo:
`~/.config/Claude/local-agent-mode-sessions/skills-plugin/34e8f374-…/c74dc885-…/skills/vixana-automl/`.
Contained Ruflo/Queen/`model.joblib`/`fit_with_monitoring(0.90)`/MLflow/AgentDB/HNSW and
a trigger description broad enough to fire on any Vixana question. Backed up to
`/home/shady/Vixana-retired-skill-backup-2026-08-09/`, then removed. Inert untracked
source copies remain under `Vixana/vixana_skills/` and the two Claude worktrees — not loaded.

See [[wp0-audit]], [[architecture-reality]], [[tickets]].


## Rule 0ab — a check must be proved SATISFIABLE, not merely proved to fail now
Rule 0 asks *what else, besides the control, could make this pass?* Its mirror is equally fatal and
I did not have a habit for it: **what would a correct implementation have to do to make this pass —
and can anything do that?**

Two of my WP3 step-4 checks were broken in opposite directions, and **neither was visible from the
red output**, because both were red for plausible-looking reasons:

- **T-E was unsatisfiable.** The E2 branch located the machine-write method, `break`, and never
  called it or set the flag. Every conforming implementation would have been reported FAILED. Not a
  check that passes without the control — **one that fails with it.**
- **T-G was trivially satisfiable.** It probed a *fresh* machine and asserted `S_TERMINAL_EVAL` was
  refused. That refusal came from the TOPOLOGY (unreachable from `S_INTAKE`), not from the missing
  outcome. It would have passed before the work started. Fixed by walking legitimately to
  `S_CONFIRMATION` first, where `S_TERMINAL_ELIGIBLE` is a *legal* successor — so a refusal is
  attributable to the outcome and nothing else.

**How to apply:** before dispatching any attack, write a throwaway stub of a conforming
implementation and run the check against it. **Green on the stub, red on reality** is the only
evidence that a check discriminates. A check that has only ever been observed red is untested in
the direction that matters — you know it rejects the present, not that it accepts a fix.
Corollary for probes against interfaces that do not exist yet: **name the contract, do not guess at
it.** T-E's E2 could not discover an API step 4 had not built, so it now specifies one.

Related: [[decisions]] rule 0b (CONTROL first), 0r (a passing test licenses only its proposition).

## Rule 0ac — prose counts rot; computed counts do not
Three times in one package I asserted a number in prose and was wrong: 6 raw writes (grep truncated
by `head`; an AST scan found 14), 8 in scope (11 − 2 = **9**), 5 findings (there were **4**).
**Every count I stated in prose was wrong; every count a tool computed was right.** None was caught
by re-reading — I re-read those notes repeatedly. Each was caught by something that recomputed the
number independently, and two by Codex refusing to start.

**How to apply:** a number appearing in a work order, a claim, or a ceiling must be **computed by
something executable at the moment it is used**, or quoted from a frozen artefact that was. Prose
counts are assertions with no mechanism keeping them true, and they rot silently between writing
and reading. Prefer assertions on **identity** over assertions on **size** — T-F names the two
deferred lines rather than counting them, which is why the 8-vs-9 contradiction was detectable at
all.


## Rule 0ad — the load-bearing check attracts the weakest implementation
In WP3 step 4, **the single most important check was the worst-written one in the file.** T-D
carried the whole guarantee — *production cannot reach the terminal partition without a PASS* — and
it was implemented as `"S_TERMINAL_EVAL" in main_src and "S_CONFIRMATION" in main_src`, printing on
success that production **names** both states. Naming is not reaching. It would have gone green on
an import statement, and it licensed a claim strictly stronger than the proposition it encoded
(rule 0r).

Meanwhile the *peripheral* checks in the same file were behavioural, three-part, and CONTROL-guarded.

**Why this happens, and it is not carelessness:** the load-bearing property is the hardest one to
exercise. It spans production entry points, needs fixtures, and resists probing — so it is exactly
the check where "I'll approximate it for now" is most tempting, and where the approximation is least
likely to be revisited, because the check *exists* and the box is ticked. **Difficulty of
verification is inversely correlated with willingness to verify, precisely where it matters most.**

**How to apply:** rank the checks by how much claim each one carries, then audit them in that order,
hardest-first. If the most important check is also the cheapest to evaluate, that is a smell, not a
convenience. Concretely for T-D: the fix was to find the *sole access path* named in the code
(`_terminal_audit_and_export`, "the sole holdout access path") and call it directly with each
outcome, requiring refusal **attributable to the prohibition** rather than to any error at all.

Related: [[decisions]] 0ab (prove satisfiability), 0r, 0w (a correct behaviour with no typed outcome
is a coincidence).

## Rule 0ae — assert identity, not position
T-F named its two deferred exclusions **by line number**. The implementation inserted code above
them, the sites moved `2214 → 2338` and `4858 → 4997`, and T-F reported *"the wrong two were
deferred"* when **exactly the ruled two remained**. A false alarm, but the same brittleness would
have produced a false *pass* had a different write happened to land on the recorded line.

**An assertion that changes truth value when unrelated code is added above it is measuring
position, not the property.** Re-anchored on `(enclosing function, literal value)` —
`resume_run/"stage_1_data_reasoning"` and `_run_v4_pipeline/"completed"` — which survives insertion
and, better, states *what* is deferred rather than *where*. Line numbers are fine in prose for a
human to navigate by; they are not identity.

This is the positive form of 0ac's closing note: prefer identity over size, **and over position.**


## Rule 0af — a check that matches SYNTAX passes when the syntax moves; probe the CAPABILITY
T-C asserted *"no free-form stage writes remain in production"*. It scanned **only `backend/main.py`**
and **only the keyword form** `stage="..."`. After step 4 it went **green — and it was false**:

- `set_stage(run_id, "completed", active_agents=0)` is **positional**, so the regex never matched it;
- `backend/brain/controller.py` was never scanned, and holds **six of the eight** terminal call sites.

**The check went green because the syntax it matched disappeared, not because the capability did —
and step 4 was itself the refactor that moved the syntax.** This is a false pass with a delay fuse:
it passes for as long as nobody changes the phrasing, then passes *harder* once someone does,
because the refactor looks like it closed the finding.

Distinct from its siblings: **0h** is a fixture expiring when its target changes; **0y** is catching
the wrong exception shape; this is **the check surviving intact while its subject relocates.**

**How to apply:** ask *what capability am I forbidding?* and probe **that**, by exercising it.
"Can a terminal label be set without the machine?" is answerable by calling the thing and looking at
the result; `"completed" not in src` is answerable only about spelling. Where a structural scan is
genuinely the right tool (whole-module claims like "no other writer exists"), **say so in the check
and bound its scope explicitly** — T-F does, T-C did not.

Corollary, learned three times in one package: **when a structural check flips to green during a
refactor, that is the moment to re-derive it, not to bank it.**

## Rule 0ag — closing the writers does not govern a field if the READERS prefer another
Step 4 subordinated `stage` to the state machine. The governance view does not read it first:

```
governance_summary.py:170  _first_value(active_stage, brain_v2_stage, stage)
brain-governance.ts:205    firstValue(root.brain_v2_stage, root.stage, ...)
```

In **both** layers the newly-governed field is the **last fallback**, and `brain_v2_stage` — written
by 7 raw unvalidated dict assignments in `controller.py`, with **zero** validation anywhere — is
preferred over it. So the governed value can be **shadowed in the governance view by an ungoverned
one**.

**How to apply:** governing a field means governing **what is displayed and recorded**, not just
what is written. After subordinating a field, **find every reader and check the precedence order** —
a fallback chain is a silent authority ranking, and the ungoverned field usually sits first because
it was there first. See [[wp3-step4-precommitment]] §G.


## Rule 0ah — a deferred obligation must be asserted as a TWO-PART condition
"A ticket owns the gap" **has no failure mode.** It stays satisfied for as long as the ticket
exists, so the deferral can outlive its owner indefinitely and nothing notices. That is exactly what
`BL21-CLAUSE-27` did: gated, correct, digest-minted — and its constrained-resume requirement is
**still unread by production two packages later** (T-020/F1).

**How to apply:** assert **the gap exists AND the owning ticket is open.** Then *closing the ticket
without closing the gap fails the gate.* Concretely, `WP0-AMEND-UNGOVERNED-001` records deferrals in
`wp0_deferred_obligations.json` and the validator asserts both directions:
- ticket `CLOSED` while the state is unreachable → **"the deferral has outlived its owner"**
- an inbound edge added while the ticket is `OPEN` → **"reachable while T-024 is still OPEN"**

Both were **proved to fail before the assertion was trusted** (0ab).

Corollary — **split the obligation by what is deferrable.** Vocabulary conformance was *not*
deferred (the symbol must exist in the runtime enum immediately, because the clause-27 drift was 15
spec states against 11 runtime ones and invisible); only *reachability* was. Deferring the whole
obligation would have reproduced the original failure.

## Rule 0ai — derive the set; adding the literal fixes the instance, not the class
Adding one state to a 15-state machine broke **three** hardcoded terminal-state literals in three
files, each computing "the non-terminal states" as `all − {…spelled-out terminals…}`:
1. the pack validator's `expected_pause_sources` — a new *terminal* state silently became a *pause
   source*;
2. `test_state_table_is_bidirectionally_conformant` — the wildcard row *"Any non-terminal state"*
   expanded over the new terminal, inventing edges the runtime correctly lacked;
3. (near-miss) `TERMINAL_STATES` itself, where omission would have given a terminal state a full set
   of outgoing edges — **Codex halted on the `KeyError` rather than working around it.**

**In all three the runtime was right and the CHECK's model of the spec was stale.**

**How to apply:** derive from the authoritative set — `{s.name for s in TERMINAL_STATES}` — never
re-spell it. A literal is a copy of a fact, and copies drift. This is rule 0m ("naming an example
gets the example fixed, not the class") in its most mechanical form.

## Rule 0aj — "no edges" is not "no entry"
I instructed *"add NOTHING to `LEGAL_TRANSITIONS`"*, intending *no transitions*. Taken literally it
left `S_END_UNGOVERNED` as **the only state in the enum absent from the transition graph** — while
every other terminal is present with an explicit `set()`.

**An empty set is not a transition; it is the absence of transitions, stated.** Omitting the key
does not make a state more unreachable — it makes it **invisible to anything that iterates the
graph**, which is how a conformance test caught it and a reachability check could not.

**How to apply:** when specifying an absence, say whether the *representation* is absent or the
*content* is empty. They are different objects and only one of them is inspectable.


## Rule 0ak — the depth limit is BINDING, not advisory
**One critique round by default. A second requires a NEW OBSERVATION**, not a further inference from
the same one.

WP3 step 4 went **three layers deep** — eleven raw writes → a compatibility method → reader
precedence — and **every layer was a real finding.** That is exactly why the limit must be
mechanical rather than judgement-based: *"but this layer is also real"* is always true at the moment
you are looking, and it is not a reason to continue. The findings were genuine and the package still
cost several times its estimate.

**How to apply:** when a second layer appears, **ticket it with its diagnosis and stop.** A named
ticket with a cause preserves everything the extra round would have produced, at a fraction of the
cost, and lets the owner sequence it. Depth is not thoroughness; it is unbounded scope with a good
excuse.

Applied at T-027 (extract-validator) and T-022 (`brain_v2_stage` exists-at-all).


## Rule 0al — an enumeration inherits the blind spot of the filter that produced it
T-024's site list was **computed by AST, not quoted** — and it was still **incomplete**, because the
filter was `isinstance(node.value, ast.Constant)`. That sees *literal* writes. The missed site was

```python
stage = validate_run_stage(event)   # event arrives as "completed"
state["stage"] = stage              # variable RHS -> invisible to a literal scan
```

**Computing a list does not make it complete. It makes it exactly as complete as the filter.** I had
already learned that a *check* can match syntax rather than capability (0af); this is the same defect
one step earlier — in the **enumeration** that defined the work, so the scope was wrong before any
check ran. Worse, **T-C and T-F share the identical filter**, so the two checks meant to police stage
writes were blind to the same site. A closed list and two independent checks all agreed, and all
three were wrong in the same way.

**It was caught only because a test failed** — every runtime guard fired correctly
(`LegacyTerminalStageError`, then `IllegalStateTransition` refusing `S_END_UNGOVERNED → S_FAILED`).
The *code* was more honest than the *analysis*.

**How to apply:** after enumerating by a predicate, **enumerate the complement and account for it.**
Here: list the *non*-literal writes and classify each. → **T-K** now asserts that every dynamic
`["stage"]` writer is a known funnel, with an unrecognised one failing; proved green-on-real,
red-on-injected (0ab).

Corollary: **when several checks agree, ask whether they share an implementation detail.** T-C and
T-F reaching the same two sites by "independent routes" looked like corroboration and was partly
shared blindness. Independence of *proposition* is not independence of *instrument*.


## Rule 0am — a DIGEST is a claim about bytes. Verify it against bytes, or it verifies nothing.
R0 recorded `pack digest | 30ac9bb7 | 30ac9bb7 | ✅ MATCH`. **Both sides of that comparison were
memory.** The archive on disk was `9bca4682`, 52,879 bytes, containing the **14-file pre-amendment
set** — and `30ac9bb7` had never been built at all. `WP0-AMEND-UNGOVERNED-001` re-minted the
per-file digests inside `wp0_artifact_digests.json`, wrote a new lineage entry in prose, and never
rebuilt the pack. The number was *recorded*, not *produced*.

**Rule 0 in its purest form:** the success condition — "the two strings are equal" — was satisfiable
with **no archive existing anywhere**. It is also 0d's family (an absent input reading as a clean
result) and rule 0p one level further out: 0p says an amendment is incomplete until the runtime
implements it; this one was incomplete before that, at the artefact.

**How to apply:** never compare a digest to a digest you wrote down. `sha256sum` the file, and if
the file is an archive, **list its contents and assert the file COUNT** — the 14-vs-15 file set was
the decisive evidence, and it was cheaper to obtain than the hash. A digest with no reachable
artefact behind it is indistinguishable from a typo. Corollary, from **T-030**: a digest **nobody
reads** is worse than absent, because it reads like a control. Grep for the *readers* of any recorded
digest before trusting the record.

## Rule 0an — a pre-commitment's FAILURE-SIGNAL can be falsified by its own ruling. Re-derive it.
T-024's pre-commitment ruled that `S_END_UNGOVERNED` projects to `COMPLETED`, then — two paragraphs
later — predicted a specific test "must move" and declared *"if the failing set is unchanged, the
wiring is not in the path."* **The projection ruling makes that test's assertions invariant**, so
the prediction was unsatisfiable the moment it was written, and its fallback would have condemned
correct work.

Pre-commitment exists so the verdict cannot drift after seeing results — but **a signal written
before implementation is itself unvalidated (0q), and a document can contradict itself across two
paragraphs.** The value survives: the *closed test list* held perfectly, and T-F's `2 → 1` shrink
was exactly right. It was the **predicted observable** that rotted, not the scope.

**How to apply:** before reading a pre-commitment's signal as evidence, ask *what would have to be
true for this signal to fire* — and check that against the same document's own rulings. When the
signal is dead, **do not substitute a weaker one**; probe the capability directly (0af). Here that
meant asserting the formal state and the transition record, because every display-level check was
blind to the change **by design**.

## Rule 0ao — an INVALID input never reaches the invalid-input branch. Inject past the validator.
T-013's first T-D probed the dispatcher's residual branch by passing the string
`"__t013_unmapped_mode__"` to `run_pipeline`. It reported **[passed] an unmapped mode does not fall
through into hybrid V3** — and that was a **false pass**. `_normalize_mode` rejects unknown strings,
so resolution fell through to the **V5 fallback**, the dispatcher took the *V5* branch, and the
residual branch never executed. The check was true, and true for a reason that had nothing to do
with what it claimed to test.

**Rule 0 diagnostic, applied to my own attack:** *what else, besides the residual branch failing
closed, could make this pass?* Answer: the input being rejected upstream and redirected to a
healthy default. Not "nothing" — so the check had to be narrowed.

This is the general shape: **a default/fallback/residual branch is, by construction, unreachable
through the validated front door** — every valid value has a home, and every invalid value is
normalised away before it gets there. Driving it with a "bad value" therefore tests the *validator*,
not the branch. The branch is reachable only from the state the code enters **the day a new
enum member is added without a branch** — which is exactly the future this check exists to catch.

**How to apply:** to exercise a residual branch, **inject the object past the layer that validates
it** — monkeypatch the resolver to return a resolution matching no predicate — and require a
**typed** refusal. Then prove the check discriminates by neutralising the guard (here: reverting
`if is_hybrid_v3(...)` to `if True:`), and **seed whatever state the branch touches first**: the
first mutation attempt failed on an incidental `KeyError` before the tripwire could fire, so the
check went red for the wrong reason. **Red is not enough — it must be red on the sentence it
prints.**

Companion to 0ab (prove satisfiable) and 0af (probe the capability, not the syntax): 0ao is about
*reachability of the branch under test*, which is a precondition for either.

## Rule 0ap — prove discrimination by BOUNDARY INJECTION; where mutation is required, it is a Codex edit
Owner ruling 2026-08-11, after I mutated `backend/main.py`, `v5_pipeline.py` and `run_state.py` to
prove T-D and T-L discriminated — restoring each byte-identical and verifying the digests, but
never having asked whether I was allowed to.

**The ordering is: injection first, Codex-performed mutation second, self-performed mutation never.**

1. **Boundary injection (first choice).** A check that needs production *mutated* to prove it
   discriminates is a check with a **design weakness** — it is reading the implementation rather
   than exercising a boundary. T-D's `_fake_resolve` is the model: monkeypatch the resolver to
   return a value matching no predicate, observe the branch, touch no repo bytes. When reaching for
   a mutation, **ask first whether the check could take its input from an injection point instead.**
   Usually yes, and the resulting check is *better*, because it also survives refactors that move
   the code the old version was reading (0af).
2. **Codex-performed mutation (when genuinely required).** Some properties exist only in the source
   — *"this guard is enforced inside `transition()`"* is not injectable. Then Codex mutates on my
   instruction and reports; I re-derive by running the check myself and verifying the restore
   digest. **The round trip is the cost of the halt, and the halt is what is being bought.**
3. **Self-performed mutation is CLOSED.**

**The failure it invites is not a bad restore.** My restores were byte-identical and verified. It is
that *"bounded, restore-verified probe"* is a category **I defined myself, mid-package, without
asking** — and once it exists **its boundary moves under pressure**: the next probe is slightly
larger, the one after touches two files, each justified by the same reasoning. That is **rule 0t**
exactly — a local optimisation against a global constraint that is not present at the decision
point. **The constraint has to be mechanical.** *"I do not edit `backend/`"* is mechanical in a way
*"bounded probe"* can never be.

## Rule 0aq — a package with NO Codex dispatch requires an owner ruling BEFORE it starts
WP3 step 5 went recon-to-landed with no independent implementer. Every individual step was legal:
the deliverable was an attack file, attack files are mine to write, therefore no dispatch. **The
reasoning is correct about the deliverable and wrong about the process.**

**The shape worth remembering is not one bad decision — it is a chain of locally-correct ones with
no point at which the rule visibly applied.** Nothing felt like a violation, which is why nothing
stopped it. Compare 0t: the constraint was absent at every local decision point.

Check-only packages may be legitimate. **They do not get to self-authorise.** If a planned package
contains no dispatch, that fact is itself the thing to put to the owner, before step 1 — not a
detail to notice afterwards.

**Standing division of labour** (not a preference — it is rule 0 applied to the process):
Claude = read-only recon, rulings, pre-commitment, attacks, verification from bytes, judgement.
Codex = **every** edit to the repository, without exception, at any size.
Owner = rulings on scope and design.
Writing the code and then verifying it is **judging one's own evidence** — the verification passes
without an independent control being exercised. Claude may write only `docs/*_attack.py`,
`docs/*_audit.py`, the vault, and pre-commitment notes. **There is no size threshold.** Two of the
worst defects this project found were one line each (`ceil(556.2)` → 557; row 1 excluding 697
instead of 696) — small edits are where the off-by-ones live, and they are exactly the edits that
skip the halt.

## Rule 0ar — TIER THE INSTRUMENT TO THE STAKES. Maximum rigour on minimum stakes is a cost, not a virtue.
Owner ruling 2026-08-11. Full assignment: [[process-tiers]].

**T-033 was a two-line test-side fixture fix.** It consumed a pre-commitment, an attack with CONTROL
and DISCRIMINATION by synthetic-tree injection, a class enumeration, a Codex dispatch and a
**20-minute gate**. That is the correct process for a governance guarantee and **enormous overhead
for a wrong default argument in a test**.

**Two costs, neither of which is ticket count:**
1. **The gate is ~20 minutes and was run once per ticket** — five runs in one session, **every one
   returning the byte-identical failing set**.
2. **Elaborate instruments generate their own defect stream.** Every package this session included
   catching a bug in my own check. That is the process working — and it is **self-inflicted work
   that scales with instrument complexity, not with risk**.

> **The lever is not "check less". It is: stop applying maximum instrument to minimum stakes.**
> This is §8.1's H0–H4 reasoning budget turned on our own process rather than on the agents.

**Tier A** (governance guarantee / ceiling / spec / produces a claim) — full loop, unchanged.
**Tier B** (test-side or fixture, cannot alter production behaviour, fails closed) — **batched**:
one pre-commitment, one attack, one dispatch, **one gate**.
**Tier C** — ticketed, not worked until something blocks on them.

**How to apply — the triage question, before writing any pre-commitment:**
> ***If this change were wrong and shipped, what claim would become false?***
If the answer is *"none — it would fail closed and break a test"*, it is Tier B. If it is *"a ceiling
or a guarantee I have stated"*, it is Tier A.

⛔ **Tier C does not self-promote.** Moving an item out is an **owner ruling**, not a consequence of
re-encountering it. ⛔ **Never traded:** the ceilings verbatim, and **Claude does not implement what
it verifies** (0ap/0aq).
