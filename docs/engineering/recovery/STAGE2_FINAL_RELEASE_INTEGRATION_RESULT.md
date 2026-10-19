# Vixana V6 Stage 2 final release integration

Recorded: 2026-10-19 (Africa/Cairo)

Disposition: `SAFE_RELEASE_INTEGRATION_COMPLETE__OWNER_AUTHORIZATION_REQUIRED`

## Authority-bound preflight

The production-relevant inactive deployment entry point is
`stage2_deployment.run_inactive_release_preflight()`. It requires all of the
following before any staging write:

- an external owner decision equal to
  `AUTHORIZE_STAGE2_FINAL_RELEASE_TRANSFER_AMENDMENT_4`;
- the externally supplied raw SHA-256 of the canonical amendment;
- exact equality between the amendment and all seven ordered transfer roles;
- exact cross-references among the authorized source/dependency artifacts;
- canonical archive evidence and a byte-reproducible 21-member USTAR archive.

The transfer manifest is not an authority source. A completely internally
consistent replacement bundle, dependency substitution, role swap, manifest
substitution, wrong external decision, symlink, hardlink, unexpected member,
non-empty destination, and activation-enabled configuration are refused before
staging. Tests exercise this contract through the deployment entry point, not
only direct verifier calls.

## Release identity

Historical Amendment 3 remains unchanged:

- source commit: `1451210414604b9c47a9645818e24062f67c8c71`
- archive SHA-256: `754fbfdad45ec72a88168c8069a95837682ce3b0b01c5dfa47c20bc3ca358cc7`
- size: 221696 bytes; members: 21

Proposed Amendment 4:

- source commit: `7e0783ccbc7c8bd9dafa9afd4669eb46397f6567`
- source tree: `aea68a019a9733ef6925a78ccec5020925e4fad2`
- archive: `vixana-stage2-release-7e0783c.ustar`
- archive SHA-256: `cae922f037b6a2f6c34396b2266a463c2a8e0d97f9fc5d60ec6ca3d91c20950e`
- size: 224768 bytes; members: 21
- amendment raw SHA-256:
  `f07dd7cc7b4b3d6dc332fc33697fa6ab3d64b01bdf0a059d0b86a6712e05ad60`

Exactly one guest member differs: `stage2_collector_custody.py` changed from
blob `ded24fdf7593e126b2ac95e29cf44ce68750fd86` (7242 bytes, SHA-256
`220acc97341c919219a362a1859a8d08bf0501e1f0f908e94d3da9d3dcefbb54`)
to blob `43eb8ffc0d8daa70546c952eeaa31db9ddcb9394` (10385 bytes, SHA-256
`462093538cda3620ba5cbc1fe0843c2e9edbfa2047d80c0c7963fa177afb0b7f`).
The other 20 members are unchanged.

`stage2_release_install.py` and `stage2_release_candidate.py` are host-side
transfer/preflight tools and are not guest members. Stage 3 planning modules
are outside the deployed allowlist. The accepted R29 source was not modified.

## Dependency and installation state

The exact Ubuntu signed-source policy, direct package versions, rfc8785 wheel,
and hash-locked requirements file are bound by the dependency expectation
artifact. Installed interpreter, complete apt transaction, installed dpkg
versions, and installed dependency manifest remain future VM measurements.
The dependency expectation digest is deliberately not substituted for the
future installed dependency-manifest digest in the deployment configuration.
No package or service was installed or activated in this pass.

## Verification

The bounded normal gate passed: 377 passed, 1 skipped, 737 passing subtests.
The bounded optimized gate passed: 377 passed, 1 skipped, 737 passing subtests,
with the expected pytest warning that Python `-O` disables assert statements.
The skip is the accepted R29 module-allowlist attribution to its isolated
runner. The integrated deployment-path tests contributed six passing tests.

A preliminary broad `unittest discover` command was not used as a gate: it
mixed process-global import guards with out-of-scope tests and reported 415
run, 19 import errors, 1 failure and 1 skip. Its raw log is retained as a
non-gate diagnostic. The subsequent explicit, previously accepted safe
allowlist is the reported acceptance result.

No VM start, sudo, host installation, protected journal access, service/socket
activation, worker/controller/coordinator execution, real dataset access,
genuine token, physical fit, R31 repetition, or remote push occurred.

## Runtime prerequisites and shortest operational path

The latest read-only host observation was 3663495168 bytes `MemAvailable`, so
the mandatory 8589934592-byte pre-start gate fails. Swap is not counted.
Workspace filesystem availability was 65384505344 bytes on btrfs, above the
raw 64424509440-byte host-install and 60129542144-byte VM-start thresholds;
the exact ISO/package/image-growth and effective-headroom gates must still be
recomputed at each approved mutation boundary.

The remaining path is:

1. Owner approves the exact Amendment 4 decision and raw digest below.
2. Host reaches the 8 GiB `MemAvailable` gate and all existing disk gates pass.
3. Owner performs the required local interactive administrator authentication.
4. Resume the already bounded inactive Ubuntu VM provisioning/install scope,
   using only the authorized seven-role transfer and leaving the VM shut down,
   NIC detached, and service/socket disabled and stopped.
5. Obtain separate authorization for genuine Priority A qualification.
6. Qualify B through E, then perform independent F review.

## Exact owner decision requested

`AUTHORIZE_STAGE2_FINAL_RELEASE_TRANSFER_AMENDMENT_4`

Authoritative file:
`docs/engineering/recovery/STAGE2_FINAL_RELEASE_TRANSFER_AMENDMENT_4.json`

Required raw SHA-256:
`f07dd7cc7b4b3d6dc332fc33697fa6ab3d64b01bdf0a059d0b86a6712e05ad60`

This decision authorizes only exact seven-role bundle verification, transfer,
and inactive staging/installation within the previously bounded provisioning
scope. It does not authorize VM start unless every existing runtime gate passes;
nor service/socket activation, protected qualification or journal operations,
production credentials, worker/controller/coordinator execution, real data,
genuine tokens, fitting, R31 repetition, or remote push.
