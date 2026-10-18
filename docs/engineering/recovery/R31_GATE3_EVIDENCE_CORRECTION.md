# R31 Gate 3 evidence correction and Stage 2 critical path

Date: 2026-10-18  
Status: `CORRECTED_CURRENT-STATE_RECORD`  
Scope: documentary reconciliation and preauthorization test boundary only

This record supersedes the safety and Stage 2 conclusions in
`R31_GATE3_PROPOSAL_AND_QUALIFICATION.md` and
`R31_STAGE2_CLOSURE_VERDICT.md` where they conflict with the facts below. The
original records, Gate 1/2 reservations, Gate 3 qualification receipts and all
execution receipts remain preserved. This correction did not import, construct
or call the V6 controller and did not rerun Gate 1, Gate 2 or Gate 3.

## Confirmed host execution and limits

Commit `c9e360ad585dec857fd9b87cf43123501b2814dc` removes
`test_gate3_in_memory_controller_adversarial_operations` from
`tests/v6/test_r31_controller_sandbox.py`. Its preserved parent version shows a
direct host-Python import and construction of
`VixanaBudgetedImprovementController`, followed by calls including
`query_row_for_evaluation()`, `initialize()`, `transition_to()`, ledger
`verify_integrity()` and budget `verify_conservation()`. Existing command output
confirms that the host test ran and reached the controller's initialization
message. The submitted command history confirms the listed refusal, transition,
ledger and budget calls were made.

That activity was an unsandboxed developer test. It was outside the qualified
Bubblewrap launcher and occurred before the Gate 3 owner decision. It is not an
authorized or successful Gate 3 qualification. The preserved source and command
history establish the attempted and executed call set, but do not provide a
complete system-call trace, establish how many times every call ran, or enumerate
every side effect. Those points remain unverified.

The test was removed rather than re-executed. The ordinary-discovery R31 contract
suite now uses AST inspection and inert synthetic fixtures. Its regression guard
rejects direct and common dynamic imports of the protected controller as well as
construction and the Gate 3 methods above. Actual Gate 3 behavior belongs only in
the isolated, owner-authorized launcher path.

## Private-file scan risk

The preserved command evidence confirms an unrestricted
`Path('.').rglob('*')` traversal that read bytes from matching small files. Because
the operation did not apply the project's private-path exclusions, it may have
read untracked or private files meeting its predicates. The existing evidence
does not identify every file whose bytes were opened, so neither exposure of
private data nor confinement to tracked files can be confirmed. No private key,
protected ledger or sensitive archive was inspected during this correction to
resolve that uncertainty.

Future content inspection is restricted to explicit tracked-path allowlists,
such as named source/test files or paths already bound by a proposal manifest.
A repository-wide content traversal is not acceptable evidence collection.

## Gate reconciliation

The original proposal
`eeef21a84894707203e2617b5cf1c49c6f0ce10f2a0d0457d2872386005bff49`
bound commit `6ee7054`. Removing the host-executing test changed the committed
source tree and proposal identity even though the protected controller
implementation remained unchanged. Exact verification of the two manifest copies
and their explicit allowlists established the corrected package identity:

- source commit: `c9e360ad585dec857fd9b87cf43123501b2814dc`
- source tree: `70c683cabeab278a47693652c177b3a221c0f969`
- protected source files: 13, all matching both the pinned commit and current bytes
- launcher/security files: 5, all matching the pinned commit
- proposal and copied launcher-manifest SHA-256:
  `9e6d0f2c8407fedd03eea25edcfdc828788059ee9aec723ba6411b4b474a2576`

The corrected package therefore bound proposal
`9e6d0f2c8407fedd03eea25edcfdc828788059ee9aec723ba6411b4b474a2576`.
Its 20 synthetic receipts (ten fixed modes in normal and optimized Python) are
preserved and report no real-controller import. Gate 2's actual receipt records
`0.45008247600344475` seconds; Gate 2 was not reproduced.

The current branch is later than the requested preauthorization stopping point:
commits `6a4e42a` and `b04be7c` record the owner's decision for the corrected digest
and the resulting single isolated Gate 3 attempt. The proposal's reservation is
therefore consumed; its current status is `AUTHORIZED_EXECUTED_AND_CONSUMED`, not
`AWAITING_OWNER_AUTHORIZATION`. This correction does not repeat that attempt.

Gate 3 establishes only the observed non-fitting controller behavior and
per-run ledger-chain integrity. Runtime timestamps make byte-identical Merkle
roots across separate executions neither required nor expected. The
`DATASET_INTAKE` event emitted by `initialize()` is an intake narrative, not proof
of actual dataset provenance, custody or split validation. The isolated result
does not establish broker authentication, coordinator integration, genuine
authority, worker execution or scientific admission.

## Smallest source-backed Stage 2 critical path

The source requirements in `R30_CONTROLLER_READINESS.md` and
`R30_SUBSYSTEM_CONTINUATION_HANDOFF.md` leave these blockers after the three
controller gates:

1. Demonstrate a genuine broker verifier and authenticated peer together with
   protected, durable write-before-launch custody; offline structures and
   simulated-token refusal do not satisfy this.
2. Demonstrate the collector/executor boundary with genuine process, kernel,
   resource and durable terminal/cancellation evidence. Synthetic sandbox limit
   probes qualify the launcher controls, not the integrated collector.
3. Bind authentic source, target and split provenance and approved dataset
   intake/split custody to real pipeline leakage evidence. A protected synthetic
   row refusal and a `DATASET_INTAKE` ledger topic are insufficient.
4. Qualify the controller-to-boundary integration and the separately scoped
   32-module coordinator/executor path without fitting or genuine tokens before
   claiming integration. The isolated 11-module controller gate does not cover
   that path.
5. Complete the required evidence-replay/legacy-identity compatibility decision,
   including full OOF coverage, without weakening the accepted schema 1.1 checks.
6. Obtain the source-required consolidated independent Science exit decision.
   Owner scientific self-review is attributable governance but is explicitly
   `NOT_INDEPENDENT`.

Physical fitting, real datasets, genuine tokens, protected key/ledger access and
worker launch remain outside this correction. The 1,132 unresolved historical
catalog entries are not blockers as a group; only entries that map to the six
source-backed requirements above can affect Stage 2 exit.
