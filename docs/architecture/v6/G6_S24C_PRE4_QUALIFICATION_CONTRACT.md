# PRE4 pre-registration qualification contract

`PRE_REGISTRATION_QUALIFICATION` is an operational, read-only validation domain.
Its request schema is `vixana.v6.pre-registration-qualification-request/1.0`.
It is absent from the scientific `successor-execution-spec/1.0` task-role enum.

| Surface | Accepted preparation classes | Execution capability |
|---|---|---|
| `DEVELOPMENT_TEST` scientific preflight | `DEVELOPMENT_TEST_FIXTURE` only | Development test approval, with separate synthetic authority |
| Pre-registration qualification | `FINAL_SUCCESSOR_MATERIALIZATION` and `FINAL_SUCCESSOR_CONTEXT` | None |
| `LOCKED_EVALUATION` scientific preflight | Final artifacts, subject to frozen source, specification, authority and readiness checks | Future scientific approval |

The qualification request binds the exact N58 roster, runtime source manifest,
final inventory and context references with raw and canonical digests, feature
identity schema, tokenizer, prompt sources, materializer, parity attestation
inventory and isolation policy. Validation reads each source, manifest, Arrow
artifact and parity attestation. It creates no run ID, scientific output
namespace, authority, commitment, fit, model send or scientific evidence.

Temporary final-like test graphs use `QUALIFICATION_TEST_FIXTURE` request
provenance under a temporary repository root. Their materialization manifests
also carry that marker, which is bound by manifest and inventory digests.
Production qualification requires `REAL_FINAL_PREPARATION` provenance and
frozen roster source custody. Scientific locked preflight rejects the test
marker. Relabeling only the outer inventory or context classification cannot
change those inner identities or the frozen source digests.

`PreRegistrationQualificationResult` is immutable operational evidence. It
has no output namespace, execution coordinates, authorization digest, or
commitment. Scientific approval validation checks its concrete type. A saved
qualification result is not a reusable launch capability; a future execution
must perform its own fresh scientific preflight and isolation readiness check.

Future sequence: Q1 seals and qualifies final preparation artifacts; human
scientific review then precedes S24C's real frozen ExperimentSpecification.
Only after authority generation may `LOCKED_EVALUATION` scientific preflight
run, followed by the canary. PRE4 creates none of those scientific artifacts.
