# Stage 2 native SELinux recovery and Priority A handoff

## Scope and authority boundary

This handoff covers correction of the already-installed V3 SELinux module,
replacement of only its installed policy evidence bytes, relabeling of the
exact Vixana paths, and verification of the inactive installation. It is not an
installation rerun. It creates no account, dependency, key, socket, journal,
worker, dataset, token, or model artifact. Physical-fit authority remains zero.

The proposal token is:

`AUTHORIZE_STAGE2_NATIVE_FEDORA_SELINUX_RECOVERY_1`

The token has no authority without the separately transmitted SHA-256 of the
exact canonical recovery packet. The packet binds the prior V3 decision and
packet, the blocked evidence ZIP, the raw partial-system evidence, corrected
committed source/tree, corrected TE/FC/PP/CIL identities, the recovery tool,
the exact mutation paths, and all stop conditions.

## Root cause and correction

V3 declared eight custom object types but associated none with Fedora's
standard `file_type` family. Fedora 44's active policy grants administrative
and `setfiles_t` relabel authority through the `file_type` attribute. It had no
effective `relabelto` relationship to any Vixana object type, so enforcing
SELinux rejected the first relabel.

The correction assigns only the eight object types to `file_type`,
`non_auth_file_type`, and `non_security_file_type`, matching Fedora's standard
application-file classification. It adds no direct allow rule for
`unconfined_t` or `setfiles_t`, no permissive declaration, and no process type
to the broad `domain` attribute. The broker/worker allow matrix and file-context
patterns otherwise remain byte-for-byte unchanged.

## Exact recovery transition

After a separate exact owner decision, the recovery executor must:

1. verify the canonical external packet against the externally supplied digest;
2. verify the original V3 and partial-evidence identities, current identities,
   installed immutable bytes, modes, owners, ACLs, dependency versions,
   release inventory, active policy semantics, labels, and inactive unit state;
3. refuse any unexpected file, substituted byte, metadata drift, unexpected
   label, active/enabled unit, Vixana process, key/socket/journal/anchor, or
   non-enforcing SELinux state;
4. replace priority-400 `vixana_stage2` with the exact corrected PP;
5. update only `/opt/vixana-stage2/release/policy/vixana_stage2.te` and
   `/opt/vixana-stage2/release/policy/vixana_stage2.pp`; the FC is verified and
   left untouched because its bytes did not change;
6. run `restorecon -RF` only over the eight packet-bound Vixana roots;
7. stop on any command failure or new Vixana AVC, then repeat all preflight
   checks as postconditions;
8. leave both units static/inactive and stop at
   `INACTIVE_INSTALLATION_RECOVERED__PRIORITY_A_NOT_AUTHORIZED`.

The state machine accepts only the old exact V3 state, exact interruption
prefixes produced by these operations, or the exact completed state. Repeating
an already-completed recovery performs no mutation.

## Conditional Priority A proposal

Priority A remains conditional on a verified inactive-recovery receipt. The
next proposed decision is:

`AUTHORIZE_STAGE2_NATIVE_PRIORITY_A_KEY_CUSTODY_AND_BROKER_QUALIFICATION_2`

That future packet must independently bind:

- the inactive-recovery evidence ZIP and installed-system receipt;
- an owner-designated Ed25519 public key's exact bytes, SHA-256, provenance,
  designated signer, destination, and proof that the private key stays outside
  the installed Vixana environment;
- an exact activation configuration/digest and a short qualification window;
- socket/service activation operations and an unconditional stop/inactivate
  procedure;
- positive and negative kernel peer-credential observations;
- valid, invalid, replayed, stale, wrong-signer, and malformed-signature cases;
- durable journal creation, commitment anchor, crash/restart replay, truncation,
  corruption, duplicate and sequence-gap cases;
- exactly one inert, non-fitting dispatch with a genuine signed terminal
  receipt and failure-recovery evidence;
- a ban on datasets, fitting, tokens, worker execution, R31 repetition, and
  authority inheritance into Priority B.

The supervisor public key is not generated or installed by this handoff.

## A–F dependency matrix after recovery

| Gate | Prepared interface | Genuine evidence still required |
|---|---|---|
| A | Broker, peer-credential, signature, durable replay and inert-dispatch plan | Separate key-custody/activation decision and protected host run |
| B | Worker identity, output boundary and cgroup plan | Separate worker payload/resource decision and kernel observations |
| C | Collector/coordinator contracts preserved | Genuine A/B receipts and separately admitted inputs |
| D | Accepted R29 scientific source preserved | Separately authorized non-physical qualification inputs/execution |
| E | Governance and terminal-receipt interfaces preserved | Genuine preceding receipts and independent decision |
| F | Independent acceptance boundary preserved | Independent reviewer acceptance; same-host limits remain explicit |

Consumed R31 gates are historical and must not be repeated. Historical VM
evidence remains preserved and superseded only where already formally recorded.
