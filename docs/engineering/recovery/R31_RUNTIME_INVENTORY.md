# R31 reused Ubuntu runtime inventory and materializer

The R21 selected runtime still exists locally. This continuation verified the
actual archive hashes against the historical `EXTERNAL_ARTIFACTS.json` inside
`VIXANA_V6_R21_CANONICAL_REPOSITORY_AND_RUNTIME_QUALIFICATION_EVIDENCE.zip`:

| Read-only historical artifact | SHA-256 |
|---|---|
| `/home/shady/.codex/VIXANA_V6_R21_PINNED_SELECTED_RUNTIME_OCI.tar` | `4a94dd4007932bf2d9fd11f0b4054756e2227f4d084c498799ce8e1275a875a6` |
| `/home/shady/.codex/VIXANA_V6_R21_SELECTED_WHEELHOUSE.tar` | `4a105fad656e7d6f6688cfa5687653dc656a674ad92c9a6227ff7614f8ad9065` |

The matching locally stored Podman image, inspected without activation, is
`localhost/vixana-r21-selected:pinned-a`, config
`31b1af6d80ea1ebfb9e0887317f0a87dd8b6fa8eca3c334353ba7b58b245776f`.
The stored image manifest is `7a2380c5c35bf249a8040172550d4659d3e04a839e69d6d165a437d278769970`;
the OCI archive's manifest is `8731f3ca5cd7f863e5c7c0a2fb30ddae159fd4113163c77b8668de444f97d7f1`.
These identities are distinct; the materializer binds the archive and verifies
its actual blob descriptors using existing `attest_oci_archive.py`.

`tools/recovery/r31_runtime.py` materializes a narrowly selected runtime from
that exact archive in a create-only ignored repository directory. It includes
Ubuntu's `/usr/bin/python3.12`, standard library, loader/shared libraries and
OS identity; the default third-party selection is only `rfc8785`. An explicit
`--include-numpy` option adds the pinned NumPy package and its bundled native
libraries for separate numerical tests. No package installation, image startup,
old V6 source, operational VIXANA script, key, ledger or dataset is included.
The historical accepted engine under `/opt/vixana/backend` is deliberately
absent, so it cannot shadow a current source export.

The helper uses logical layer replacement, bounded regular-file copying and
checks for duplicate/unsafe paths. It never follows archive links while writing;
links materialize after regular files and non-directory ancestors are rejected.
Selected whiteouts, hard links and special nodes are unsupported and refused.
The pinned selected subset needs none. Absolute link targets retain sandbox-root
semantics; consumers must bind the root read-only in their separate sandbox.
The output is not itself an isolation mechanism. It records file SHA-256 values,
modes and sizes, link targets, origin attestations and empty mountpoints in
`R31_RUNTIME_MANIFEST.json`. Failed extraction preserves its incomplete output;
only successful extraction emits the final manifest. No automatic retry occurs.

A disposable root was produced at
`artifacts/r31/ubuntu-controller-runtime-final`: **2,495 manifest entries**.
It provides interpreter `/usr/bin/python3.12`, third-party path
`/opt/vixana/venv/lib/python3.12/site-packages`, and empty `/source`, `/launcher`,
`/tmp`, `/home/empty` mountpoints. An inert Bubblewrap probe with that root
read-only, no host root or repository mount, unshared namespaces and disposable
`/tmp` actually executed Python **3.12.3**, imported standard-library `ctypes`
and pure `rfc8785`, serialized a synthetic dictionary, and read the root's
Ubuntu **24.04.5** identity. It imported no V6 module. This is a runtime
availability probe, not controller approval or full isolation qualification.

## Dependencies and compatible reuse

The wheelhouse's verified NumPy member is
`numpy-2.3.5-cp312-cp312-manylinux_2_27_x86_64.manylinux_2_28_x86_64.whl`, SHA-256
`0d8163f43acde9a73c2a33605353a4f1bc4798745a8b1d73183b28e5b435ae28`.
The pure `rfc8785-0.1.4-py3-none-any.whl` hashes to
`520d690b448ecf0703691c76e1a34a24ddcd4fc5bc41d589cb7c58ec651bcd48`.
These match `deploy/stage2/requirements-r21-selected-lock.txt`. Reading those
wheel members established identities; the runtime helper copies the already
installed package bytes from the separately verified OCI, not from a fresh
installation. Both package sources have been retained unchanged.

The previous host Python 3.12.13 resolves to
`/home/shady/.local/share/uv/python/cpython-3.12.13-linux-x86_64-gnu/bin/python3.12`,
SHA-256 `202c17d1671602a4ef1d43e9b2fdbef0769443f37bf5e51f6b603e0b2c27d9d8`.
It is distinct from the Ubuntu interpreter above. Its previous 38-test receipts
are not substituted for fresh Ubuntu results. Useful next tests are existing
stdlib unittest entitlement/broker/custody cases; adding NumPy enables the
owned offline collector, prediction and historical replay tests. Pure pytest
and its dependencies would require their own explicit supplied identity if
used, since the pinned selected runtime does not claim a pytest installation.

R21's documented acceptance covers synthetic native dependency qualification,
not V6 import. R22's launcher hardcodes pre-R29 source `185f2ad` and a six-module
canonical gate; it cannot be reused unchanged for the new controller closure.
Its reusable exec guard denies only `execve`/`execveat`, not fork/clone, so it
does not satisfy the new process-creation boundary alone. The R31 launcher must
qualify the expanded controls independently. Neither this materializer nor its
inert probe executes the historical R25 experiment or grants controller Gate 1.

Nine synthetic materializer tests, with 12 subtests, pass on normal and optimized
host Python. They cover fixed subset selection, overlay replacement, deferred
links, existing-output preservation, traversal, duplicate paths, special nodes,
whiteouts, ancestor symlinks, size bounds and unknown-origin refusal. An initial
ancestor-link test exposed missing directory-root metadata in selection; it was
fixed before regenerating the final runtime. Only the expected optimized pytest
assertion warning remains. No commits were made by this delegated workstream.
