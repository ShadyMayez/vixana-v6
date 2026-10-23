# Stage 2 native local broker configuration lifecycle

The installed Fedora configuration remains `vixana.stage2.native-fedora-deployment/1`.
`NativeDeploymentConfig.from_bytes` accepts only the exact canonical 45-field
inactive record. It requires `activation_enabled=false`; the public key,
activation digest and fold identities remain null. This is valid installation
evidence but cannot start the local broker.

An owner-authorized, separately packet-bound transition may derive
`vixana.stage2.native-fedora-active-deployment/1`. The offline derivation
accepts only canonical inactive bytes with measured source manifest,
dependency lock, interpreter, SELinux policy, resource policy and numeric
identities. It binds the SHA-256 of those inactive bytes, switches only to the
fixed local broker service/socket identities, fixes the operation to
`PARK_FROZEN_FOLD`, supplies exactly three distinct fold digests, and sets
`activation_enabled=true`. Its activation digest is the SHA-256 of canonical
active fields excluding the activation digest itself. No public key is added.

Derivation is **not** authorization or installation. The future owner packet
must bind the exact inactive and active bytes, source commit/tree, 21-member
runtime archive, dependencies, interpreter, local units, SELinux policy,
authorization record and stop conditions. A changed source requires a fresh
inactive installation and a new Priority A decision; the old packet cannot be
reused. The revised dependency installation must contain SHA-256-verifiable
wheel RECORD members and no unhashed compiled caches; the prior installation
contains such caches and cannot satisfy the new native active preflight.

The local broker entrypoint parses **only** the native active schema. It runs
the mandatory read-only installed-byte, dependency, unit, policy, SELinux,
filesystem and process preflight before reading the root authorization record,
ledger or protected journal. A wrong schema, missing/extra field, noncanonical
bytes, inconsistent digest, missing installed member or failed host check
refuses startup. The separately validated schema-v2 local authorization then
binds the active policy and one inert operation with a maximum 60-second
lifetime and durable one-time consumption. Neither the inactive configuration
nor this document grants execution or physical fitting authority.
