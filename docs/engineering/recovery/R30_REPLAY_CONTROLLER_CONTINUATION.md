# R30 archival replay and minimal controller proposal

The implemented boundary is offline JSON evidence diagnostics. No controller,
coordinator, empirical-evidence, trial-authority or worker module was imported.
The architecture/review skills were applied against the owner's explicit C/D
scope: retain accepted R29 semantics, distinguish historical identity from
scientific admission, and prepare three separately authorized future gates.

## Implemented replay capability

`tools/recovery/historical_replay.py` adapts REC-0045's historical digest
projection without importing its execution dependencies. It accepts explicit
schema 1.0 and 1.1 JSON records, refuses missing/extra fields and nonfinite or
non-JSON values, and verifies the historical evidence digest. Its nested array
hashing deliberately retains Python JSON spacing, escaping and numeric spelling;
changing `1.0` to `1` changes this archival identity even though the values score
equally. It does not insert current schema defaults into historical records.

The historical digest excludes **train_row_ids, val_row_ids, worker_receipt,
artifact_path and metric_discrepancy**. The row-hash strings are included but
are not checked against row lists by the digest property. This is true of both
the reviewed D3 source and accepted R29 source. The audit explicitly reports
these unbound fields and computes a separate complete-payload digest to detect
changes in the supplied record. Neither hash is a signature or trust anchor.
No scientific source change is made or proposed implicitly by this finding.

The numerical diagnostic additionally verifies both row hashes against their
raw lists. Static inspection of current deterministic_coordinator.py lines
2170–2171 and the D3 coordinator companion confirmed the original rule is
`sha256(json.dumps(list(rows), sort_keys=True).encode("utf-8"))`, with default
spacing and ASCII escaping. This rule is retained exactly; canonical JSON is
not substituted. The matching catalog source REC-0042 was then separately
rehashed at its original archive path (SHA-256
`f8aceff1200e167af4a27399a2379da26c7e9f855006dbdf7b5ac5f4a133c943`). Only this
row-identity behavior is reviewed/adapted; its coordinator execution remains
unresolved. The digest-only audit deliberately still reports unbound raw lists,
while the stricter numeric recheck refuses a mismatched row hash.

`recheck_archived_fold` connects that identity audit to accepted current
`metric_contract.validate_metric_input` and `independent_score`. It requires
caller-supplied expected row order and targets, completed/nonfailed status,
unique rows, exact historical train/validation row hashes, no train/validation
overlap, finite metric claims and nonnegative
discrepancy/tolerance. It compares worker, independent and stored discrepancy
claims to current arithmetic. Target comparison retains exact JSON primitive types;
`false`, `0` and `0.0` cannot substitute for one another in externally supplied
identity, even though Python numeric equality would conflate them. Malformed
identity/scalar types and canonicalization failures raise HistoricalEvidenceError.
Mismatches return an explicitly unsuccessful
diagnostic, preserving the original record. Invalid scientific inputs refuse.
Schema 1.0 classification requires explicit external class order, reported as
`external_unqualified`; schema 1.1 declared order cannot be substituted.

These diagnostics do not establish authentic execution, full OOF completeness,
receipt authority, approved external class metadata, split
custody, candidate ranking or schema 1.1 admission. `current_admission` remains
false even for successful numerical rechecks. An authentic origin and approved
migration decision remain necessary before using an archive in current science.

Twenty-two tests (32 subtests) pass in normal and optimized Python, including fixed
historical identity, nested numeric representation, bound tampering, unbound
field changes, leakage/target substitution, legacy classes, current class order,
hash-valid invalid probabilities, and finite/direction guards. A fresh process
runs the real diagnostic with only eight inert V6 modules allowed; it rejects
all other V6 imports. Optimized mode emits pytest's expected assertion warning.

## Reviewed original sources

All six initially selected original archive members were read in place and rehashed; no
archive source was executed or extracted as an import workaround. All remain
partially unresolved:

- REC-0042: exact historical row-list hashing adapted as a validation check;
  coordinator/runtime behavior remains unqualified.
- REC-0045: digest projection adapted here, diagnostic array replay recovered
  through current pure arithmetic. Full empirical replay/ledger and runtime
  provenance qualification remain open.
- REC-1091 / REC-2346: old defect demonstrations use extracted executable AST.
  Existing R29 metric regression tests already cover corrected arithmetic.
  SearchBudget lifecycle, controller ranking and coordinator ordering still
  require real-module gates; no duplicate copied controller is created.
- REC-2347: existing 17 numerical assertions remain. The legacy numeric
  diagnostics here do not recover coordinator exception translation or its
  runtime record defaults and replay adapters.
- REC-2349 / REC-2350: existing static default/mixed-version assertions remain.
  Runtime cache reuse, evidence verification, candidate ordering and version
  propagation remain gated. Absence of metric version still denotes legacy
  behavior in those runtime records; the new diagnostic does not alter them.

## Exact smallest proposed controller operation — NOT EXECUTED

The next meaningful observation is real constructor initialization followed by
one `initialize()` transition, zero-budget refusal, protected-row refusal and
an explicit halt in an in-memory decision chain. It does **not** call
`propose_initial_frontier`, `evaluate_candidates`, `verify_evidence`,
`update_incumbent`, `run_simulated_loop` or the coordinator. Numerical recheck
above is a separately executed pure capability, not evidence that these real
controller methods ran.

Science and owner approval must name each gate and bind the source manifest
below plus the runner/interpreter/dependency hashes. A hash change invalidates
the proposal until reviewed. The three gates require independent fresh
processes; Gate 2 includes Gate 1, Gate 3 includes both, but an earlier approval
does not automatically authorize the later gate.

### Gate 1: real import only

Import exactly `backend.automl.v6.bounded_improvement_controller` with its pinned
potential-eager closure below. The only nonstandard top-level dependency found
in that closure is `rfc8785`; interpreter standard-library imports include
`fcntl`, `threading`, `secrets`, `os`, `pathlib`, `hmac` and `uuid`. Pin the
actual supplied rfc8785 files/version and interpreter identity before approval;
no unspecified installed package directory should be exposed. This pass does
not claim their runtime closure is already qualified.

The source creates enum/dataclass definitions, constants and
`GLOBAL_TRIAL_AUTHORITY = _LazyLegacyTrialAuthority()`. That initializer creates
only a thread lock and `_instance=None`; **any first delegated attribute access**
can construct `SyntheticTrialAuthority` with the durable default ledger path.
Never call `hasattr`/`getattr` on that global or serialize it through arbitrary
object inspection. The controller's `compute_metric_score` defers importing
modeling_search until called; that method is excluded from this scope.

Launch in a filesystem exposing only pinned read-only sources, interpreter,
stdlib and rfc8785, with empty home and disposable tmp; neither `.codex`, host
repository, key/ledger paths nor real data are mounted. Unshare networking and
use OS syscall restrictions denying connect/socket, child creation/exec after
initial launch, filesystem writes and host namespace changes. Also install an
import allowlist denying every other V6 module, an audit hook recording/refusing
unexpected opens/process/network calls, disable bytecode writes and cap CPU,
wall time, address space, open FDs and output. Python audit hooks alone are not
OS isolation. The launch owner must qualify this runner's OS restrictions and
resource controls before the import; existing source-export tests do not do so.
Log observed imported modules and compare to approved closure. Stop on any
unexpected module/access/call rather than broadening the allowlist live.

### Gate 2: constructor-only

After Gate 1, the exact proposed construction is below. This is reviewable
future code, not a script invoked by ordinary tests. No supplied data is real.

```python
from backend.automl.v6.bounded_improvement_controller import (
    VixanaBudgetedImprovementController, SearchBudget,
    SimulatedTrialAuthorityAdapter, ControllerState,
    FitBudgetExhaustedError, ProtectedPartitionAccessError,
    InvalidStateTransitionError,
)
from backend.automl.v6.contracts import TaskType, MetricDirection
from backend.automl.v6.decision_trace import DecisionLedger
from backend.automl.v6.metric_registry import METRIC_VERSION, TIE_POLICY_LEXICAL_ASCENDING

budget = SearchBudget(
    max_rounds=1, candidate_budget_max=0, fit_budget_max=0,
    patience_max=0, patience_current=0, epsilon_min=0.001,
    branching_factor_max=0, deadline_seconds=10.0, start_time=0.0,
)
ledger = DecisionLedger(
    ledger_id='r30-proposed-constructor', sink_path=None,
    live_emitter=None, auto_resume=False,
)
adapter = SimulatedTrialAuthorityAdapter(
    step_id='R30_PROPOSED_NONFITTING',
    scope='BOUNDED_CONTROLLER_SIMULATED_TRIAL_ONLY',
    supervisor_master_key=None, enforce_master_key=False, supervisor_factory=None,
)
controller = VixanaBudgetedImprovementController(
    dataset_id='r30-synthetic-only', task_type=TaskType.REGRESSION,
    primary_metric='rmse', metric_direction=MetricDirection.MINIMIZE,
    num_folds=1, is_temporal=False, budget=budget,
    authority_adapter=adapter, decision_ledger=ledger,
    simulated_evaluator=None, empirical_evaluator=None, evaluator=None,
    protected_test_ids=(99,), execution_mode='SIMULATED_NON_FITTING',
    step_id='R30_PROPOSED_NONFITTING', fixture_id='r30-synthetic-only',
    content_commitment='a'*64, split_digest='b'*64, environment_digest='c'*64,
    expected_development_row_ids=(0,1),
    expected_split_commitment={0: {'train_row_ids': (0,), 'val_row_ids': (1,)}},
    authoritative_targets={0: 0.0, 1: 2.0}, group_assignments=None,
    metric_version=METRIC_VERSION, tie_policy=TIE_POLICY_LEXICAL_ASCENDING,
)
if controller.current_state != ControllerState.CONTROLLER_INITIALIZING:
    raise RuntimeError('Unexpected constructor state')
if ledger.events or controller.rounds or controller.historical_evaluations:
    raise RuntimeError('Unexpected constructor activity')
if budget.remaining_fits != 0 or budget.attempted_physical_fits_count != 0:
    raise RuntimeError('Unexpected fit counters')
```

The real simulated adapter constructor obtains **two ephemeral random secrets**
(`token_bytes(32)` and `token_hex(32)`) and creates empty in-memory registries.
This is additional constructor behavior, not a genuine key read or token issue;
it must be explicitly included in Gate 2 approval. Never log those secrets.
Do not instantiate `SyntheticTrialAuthority` or `RealTrialAuthorityAdapter`.
The explicit ledger has no sink and no emitter. SearchBudget has explicit
start_time to avoid its default clock call. No evaluator is supplied or called.
Constructor accepts synthetic split declarations without scientific validation;
these values do not establish dataset custody or a legitimate task split.

### Gate 3: selected real methods only

The following continuation is the entire minimal proposed method boundary:

```python
def must_refuse(exception, operation):
    try:
        operation()
    except exception:
        return
    raise RuntimeError('Expected refusal absent')

if adapter.verify_token({}) is not False:
    raise RuntimeError('Empty token was accepted')
before = budget.snapshot()
must_refuse(FitBudgetExhaustedError, lambda: budget.reserve_fits(1))
if budget.snapshot() != before:
    raise RuntimeError('Refusal mutated budget')
must_refuse(ProtectedPartitionAccessError, lambda: controller.query_row_for_evaluation(99))
controller.initialize()
if controller.current_state != ControllerState.INITIAL_FRONTIER_PROPOSING:
    raise RuntimeError('Initialization transition failed')
must_refuse(InvalidStateTransitionError, controller.initialize)
controller.transition_to(ControllerState.CONTROLLER_HALTED_ERROR, 'synthetic cancellation before proposal')
if not ledger.verify_integrity() or len(ledger.events) != 3:
    raise RuntimeError('In-memory decision provenance failed')
if not budget.verify_conservation() or budget.snapshot() != before:
    raise RuntimeError('Zero-fit conservation failed')
if [e.topic for e in ledger.events] != ['DATASET_INTAKE', 'STATE_TRANSITION', 'STATE_TRANSITION']:
    raise RuntimeError('Unexpected decision event sequence')
```

This halt is an explicit guarded state transition before proposal, not proof of
worker cancellation, refund, token revocation or supervisor cleanup. Empty-token
refusal takes the schema rejection path; it proves no cryptographic verifier.
`initialize()` emits a rationale saying intake was verified although this method
does not perform split/task validation. Record that as source behavior; never
present its narrative as scientific validation. Decision timestamps use real
clock time, so compare deterministic topics, states and counters across runs,
not byte-identical ledger roots. Chaining integrity is checked within each run.

Any subsequent budget reservation/cancellation conservation, candidate ranking,
cache/evidence replay or coordinator call needs an enlarged source/call review
and a new explicit authorization. R25 still requires its distinct independent
human acknowledgment and fresh owner window. The above proposal grants none.

## Review disposition

Scoped architecture and implementation review: archival identity projection and
current metric arithmetic remain separate; malformed input and scientific
substitution are refused; external classes and unauthenticated identities cannot
be mistaken for current admission. The complete empirical subsystem, runtime
controller gates, live trust and source-change Science acceptance remain open.
Tests exercise actual repository-owned code; they do not execute the proposal.

## Exact reviewed identity manifest

Pinned source commit `8857ab642b96dbcee21b4eb41b04da6bc938618f`, tree
`b04216448702dc19df4cd914a3b3195caccf86d8`. Potential-eager closure:

| Module | SHA-256 |
|---|---|
| `backend.automl.v6` | `89af08fcb67454e1a1ccdbcc04b2324b962b1abde5316375a752867364c2c9f7` |
| `backend.automl.v6.authorization` | `934e3d61fb1806fe1b343cacab23af10fbef4bda752957d73dae6a572fe3855d` |
| `backend.automl.v6.bounded_improvement_controller` | `c328c69c7aea555e398adc74c3873eae33f8e8df24804e5d9e27c2e82715edf6` |
| `backend.automl.v6.canonical` | `b6577800894e1188f888b2f4af2cfde8e0584ae55689f2df6b394a8703d72325` |
| `backend.automl.v6.contracts` | `260397b35d9be7ff3347e3b3b5674feaa678122e538cdb941bd863e0606f9755` |
| `backend.automl.v6.decision_trace` | `5f2988cd7c4249195324df9069eb0eabc7f92efc31d61802acf6bd1c371e0ca6` |
| `backend.automl.v6.lineage` | `a70e6d9063653b355bd3b952049df821f7696ed418547793655aebcdfb109869` |
| `backend.automl.v6.metric_registry` | `63e56880efe009514f07c9bc3c823ac0c5c082581b629504ee7de9c22e8702c5` |
| `backend.automl.v6.policies` | `3f96793bfd20a0150dcd851458e486a54de4632b6aefc66d4d2b693021b1ed06` |
| `backend.automl.v6.scientific_integrity` | `4588d192ddd03ef1a2a75965595c2be3393a4e41aeda4a39d5db4691e23d7234` |
| `backend.automl.v6.trial_authority` | `be78d33581c9722bd1c7ef095621f787496a13365b25c1c894d300cf57ad5c29` |

Original source members (all rehashed successfully):

| ID | SHA-256 | Original path |
|---|---|---|
| REC-0045 | `2c78b2a3c8c0ae8c6f7d91dfd2fc4dd54837c1a638844c355219483b203b5b34` | `archive:codex-vixana-review-20261013/history/ARCHIVES/VIXANA_V6_D3_EXECUTION_TRUTH_ADVERSARIAL_CORRECTION2.tar.gz::backend/automl/v6/empirical_evidence.py` |
| REC-1091 | `3bc833c2d1667bb0e25f86c7ab1bbfd87d9926c164fe535f85947cb035a36485` | `archive:vixana-scientific-readiness-20261016/SCIENTIFIC_READINESS_HANDOFF.zip::tests/test_source_findings.py` |
| REC-2346 | `94f3aa80ba65654db91e2f4ddbb3b54da57e2646c743c3439be4dfee0a2b146c` | `archive:VIXANA_V6_STAGE2_SCIENTIFIC_CLOSURE_SCIENCE_HANDOFF_20261016.zip::tests/test_closure_baseline_findings.py` |
| REC-2347 | `ddc6f432d52eb636fcceedf62066fdfc7b2774f124bfba1a8f1ea5ea12f19d1d` | `archive:VIXANA_V6_STAGE2_SCIENTIFIC_CLOSURE_SCIENCE_HANDOFF_20261016.zip::tests/test_closure_candidate_corrections.py` |
| REC-2349 | `79227694c2f295f025ddd5cec3d896fa2ae78e4a542ce4617fc49f18c3156506` | `archive:VIXANA_V6_STAGE2_SCIENTIFIC_CLOSURE_FINAL_SANITY_SCIENCE_HANDOFF_20261016.zip::tests/test_closure_contracts_and_search.py` |
| REC-2350 | `8fb73391fc0068bfd69d6807c934e7fd72325c9c2b23368e51cd9b13648c1124` | `archive:VIXANA_V6_STAGE2_SCIENTIFIC_CLOSURE_FINAL_SANITY_SCIENCE_HANDOFF_20261016.zip::tests/test_closure_legacy_provenance_matrix.py` |
| REC-0042 | `f8aceff1200e167af4a27399a2379da26c7e9f855006dbdf7b5ac5f4a133c943` | `archive:codex-vixana-review-20261013/history/ARCHIVES/VIXANA_V6_D3_CONTROLLER_EXECUTION_TRUTH_CLOSURE1.tar.gz::backend/automl/v6/deterministic_coordinator.py` |
