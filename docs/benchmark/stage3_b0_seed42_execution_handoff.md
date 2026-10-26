# credit-g Core engineering smoke: seed and execution handoff

The owner selected root seed **42** for the existing Core-only engineering
scope. The production rule `vixana-b0/credit-g-slot-seed/1` hashes compact ASCII
JSON `["vixana-b0/credit-g-slot-seed/1",168757,"VIXANA_CORE",0,0,42]` and
interprets the first four SHA-256 bytes as an unsigned big-endian integer. The
slot seed is **999734655**. It must match the inner split and all 17 registered
fit coordinates. The plan is fit-disabled and does not supply an approval token.

## Source path and outstanding engineering

`V6MainlineOrchestrator.run_pipeline` checks the experiment, base execution
authorization, registered workload authorization and commitment, exact resource
policy, B0 handoff and seed lineage. The coordinator sends each registered
coordinate to the real worker, which returns a prediction artifact and worker
receipts. Mainline ranks the inner candidates on ROC-AUC and the locked refit
exports ordered `good,bad` probabilities with the `bad` column positive. Outer
truth is masked at Mainline intake. The result is pending external validation.
Feature yield and valid candidates are conditional, so registration of 17 fits
alone does not establish that all 17 will run or succeed.

The existing synthetic B0 custody module remains development-only. The new
`stage3_b0_authenticated_custody` path now binds a terminal
`V6MainlinePredictionExport` to separately supplied held-out truth, recomputes
ROC-AUC independently, validates replay and row substitution, and binds a
terminal receipt. Synthetic fixtures can exercise the complete chain but are
explicitly non-promotable. A real receipt still requires admitted dataset and
split claims, the registered worker identity, and genuine Gate 6 runtime
evidence. The `pending_core_prediction_references` helper deliberately leaves
those fields absent until then. No fit or genuine prediction was performed in
preparing this handoff.

The metadata-only admission review is recorded in
`docs/benchmark/stage3_b0_credit_g_admission_packet.md` with JSON identity
`19c611bbc6c9658ccd4c8934e099c1f7ad61cd0e5b900feff75c9c835520d39b`. Its
contract remains `NOT_ADMITTED`: UCI records CC BY 4.0 while the exact OpenML
dataset record says `Public`, so the authority decision and content admission
hashes are intentionally absent.

The final preflight builder now checks the entire plan and every current
production source hash in its bridge reference. Six stale hashes were found in
the previously saved reference; its historical adapter and task identities
were retained while the production source hashes were rebuilt by the existing
reference method. This does not requalify the adapter, environment or host.

## Prerequisites for one separately authorized attempt

1. Formal credit-g admission must bind source provenance, rights/license and
   attribution evidence, an admission decision and authority reference, and
   dataset/schema/row identities. OpenML's `public` metadata label alone does
   not establish the terms or admission. The existing evidence contract treats
   digest references as claims that still require verification.
2. The owner must decide a concrete Gate 6 policy within the proposed 2 CPU,
   4096 MiB and 300-second complete-slot ceiling: per-attempt allocation and
   finalization reserve for all 17 coordinates, OS-enforced process-tree
   memory, CPU/thread environment, input/output limits, and production
   `pids.max`. The B0 handoff checks a registered policy digest, but does not
   itself impose the proposed three ceiling values; registration and review
   must compare the policy with the plan.
3. The delegated cgroup host boundary must be qualified under a separately
   authorized no-fit probe. The reported prior attempt stopped because `cpu`
   was absent from `cgroup.subtree_control`; its raw log is unavailable and
   child-cgroup readback, ancestor/sibling protection, cleanup and watchdog
   behavior remain unproved. The current inert probe archive SHA-256 is
   `333324c2307360333be84a8a019bce270cb3b6c9f94370384e900f9378b9da55`.
4. A real registration must bind the approved plan and source/environment,
   admitted task and snapshot, exact official and nested splits, seed approval,
   resource and positive-class decisions, unexpired B0 handoff, and the exact
   protected worker. `WorkloadAuthorization` enumerates the 17 `PlannedFit`
   records with seed 999734655 and no retries; it names the experiment and
   registered resource policy, protected access, no network, issuer and explicit
   owner authorization. `ExecutionCommitment` binds that authorization, exact
   attempt IDs, policy, protected access and base authorization decision.
   Durable Gate 6 registration receipts must exist before Mainline intake.
5. The new prediction and truth custody, scorer, resource accounting, and
   terminal success/failure receipt path must be exercised with real custody
   and runtime evidence. Only then can the owner separately authorize one
   named protected attempt.
   A timeout or failure remains a terminal outcome, without an automatic retry.

These requirements do not authorize data access, host changes, a worker, or a
fit. Scientific interpretation and a comparative B0 protocol require separate
review beyond this engineering smoke.
