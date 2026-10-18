# R30 — R18 disposable source channel

The omitted R18 implementation is recovered as
`tools/release_engineering/source_channel.py`. This closes REC-1622's two
remaining assertions (object identity/create-only behavior and incomplete owner
proposal), alongside its two dependency-graph assertions already recovered in
`test_r30_dependency_closure.py`. The entire four-assertion historical test
capability is now covered by repository-owned tests.

The uncatalogued original is
`vixana-r18-host-preparation-20261017/r18_source_channel.py`, SHA-256
`722dc2f41697231b8c6c4e47e51ae8bfa2333f018da5cc1f5d464c3ddf213aba`.
It receives supplemental identity **R30-SUP-0001**; the original 2,605-ID
catalog is untouched. R18_TOOL_FINGERPRINTS.json agrees with this hash and
explicitly describes candidate review fingerprints, not an installed trusted
bundle. R18_SOURCE_CHANNEL_RESULT.json and its NOFOLLOW result record a
historical object-only channel: 2,292 files, 2,497 objects, no refs or host
installation. Those are old observations, not this session's test counts.
R18_CONSOLIDATED_CHANGE_REQUEST.md preserves external owner/admin and review
requirements for host changes. The current owner explicitly authorizes this
inert, disposable source integration; neither document authorizes installation.

The port reuses the existing release-engine attestation contract, exact Git
object identities and path checks. It creates a new bare object channel under
temporary storage in an invoking-user-owned private parent, with no-follow
ancestor traversal and FD-bound destination writes. It rejects source overlap,
live host destinations, preexisting paths (including dangling symlinks), invalid
attestations, absent objects, hash drift and destination substitution. It
copies only the attested commit/tree/blob closure, reads back every copied
object, and excludes refs, parent history, source Git configuration and
untracked files. The historical source pin remains the CLI default. Synthetic
fixtures alone use `pinned=False`. Failed fresh channels remain for inspection.
The 64 MiB copy-object limit is not a claim of arbitrary-input resource
hardening. This is a same-user disposable engineering tool, not a hostile
same-UID process or privileged-administrator security boundary.

Sixteen targeted tests cover these boundaries, including building and verifying
an attested release from the resulting channel without its parent commit.
The public incomplete R18 owner proposal is a separately hashed support fixture
(R30-SUP-0002). Tests never use the historical source repository or `.codex`.

Related artifacts remain reviewed but unresolved:

- REC-1595: R16 preflight snapshots protected host metadata/index/status and
  checks historical NSS identities. It is not the missing object-channel code;
  porting its host observations needs a separate current custody contract.
- REC-1620: R18 import review reads historical files and a fixed R17 matrix;
  its six `find_spec` observations and bridge/37-module assertions are not a
  current import permit. Its function-scope traversal also treats definition
  expressions as deferred. Existing `ast_import_boundary.evaluated_calls`
  already handles decorators/defaults without engine imports. The old fixed
  source expectations still need reconciliation; no duplicate analyzer added.
- REC-1621: host preflight includes NSS, service/security/mount observations
  and historical pins. No host survey or administrative action was executed.

The supplemental mapping and deep-recovery handoff bind resulting hashes,
Git blobs, commits and validation receipts.
