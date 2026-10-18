# Stage 2 Ubuntu synthetic qualification

## Recovered isolated source materializer

`isolated_materializer.py` is the byte-identical R12 detached Git materializer
(SHA-256 `00ad8f01be266041df1539d0ced15f2be88d7384e8702e5acf73ace63e18d160`).
It accepts an explicit source repository, fresh destination parent/name, and
accepted-source specification. Its result qualifies one observed disposable
snapshot only; it does not install a root-owned release, move a selector, promote
a branch, or authorize an application import. Do not use a live repository or
protected destination for a rehearsal. The 49 synthetic adversarial fixtures
are in `tests/v6/test_isolated_materializer.py` and require only Python's
standard library, Linux, and `/usr/bin/git`.

The historical R12 specification describes commit `185f2add...`, whereas the
current R29 tree has additional accepted source changes. A future materialization
requires a separately reviewed specification for the exact intended tree; this
repository integration does not silently update or apply the old one.

This directory contains a deliberately non-operational Ubuntu container experiment. It builds from an explicit Ubuntu image digest, installs Python 3.12 for a standard-library health marker, copies exactly 203 accepted `backend/automl/v6` Git blobs, and starts as UID/GID 2102. It never imports VIXANA or installs the six-package scientific dependency candidate.

Generate a fresh build context outside the repository with `build_synthetic_context.py --repo /home/shady/Vixana-V6-automl --attestation PATH_TO_ACCEPTED_SOURCE_ATTESTATION --out NEW_EMPTY_DIRECTORY`. The script requires commit `185f2add38055e91b4c76854456d249ce28a5e58`, tree `7fc4cc3461e41761e0b9ed0e7762d7d58ac155ab`, exact Git path/blob/mode identity and SHA-256 for all 203 copied modules. It reads accepted Git blobs, not the dirty worktree, so private untracked files are outside the context.

The Dockerfile has no default `UBUNTU_BASE_IMAGE` or `PYTHON_PACKAGE_VERSION`; the caller must provide both. For the first Fedora/rootless-Podman experiment, the observed amd64 base manifest was `docker.io/library/ubuntu@sha256:a2d43bffc46670d7108bb3c0468c67c5557c4c92e83e1e34cbff1322ad1b94dc` and the direct Python package pin was `3.12.3-1ubuntu0.17`. Ubuntu apt repositories were **not** snapshot-pinned, so this is not a reproducible production image or a complete dependency lock.

Run the image with a read-only root filesystem, no network, dropped capabilities, no-new-privileges, explicit PID/CPU/memory bounds and a separate disposable writable output mount. `synthetic_policy_probe.py` reports actual syscall outcomes for source/root creation, output creation, network connect and `/bin/true` execution. The observed `EROFS` and `ENETUNREACH` results are kernel denials under this local Podman configuration; absent synthetic key/ledger files prove absence only. `/bin/true` succeeds, so subprocess exclusion is not enforced.

This image cannot be used as an application release. A complete Ubuntu dependency/wheel lock, repository snapshot or equivalent reproducible package channel, full-engine ABI checks, import-side-effect controls, subprocess authority, host custody and separately authorized non-fitting VIXANA imports remain open. Runtime selection, fitting, genuine tokens and Stage 3 are outside this experiment.

`Dockerfile.core-abi` is a second disposable layer on the synthetic image. `wheel_manifest.json` and `requirements-science-core-lock.txt` pin six exact CPython 3.12 Linux wheels by SHA-256. `build_core_abi_context.py` checks every source wheel and the complete six-file inventory before copying it outside the repository. The layer installs them offline with `pip --require-hashes`, checks dependency metadata and runs `synthetic_core_abi_probe.py` under the restricted runtime policy. That probe loads NumPy, SciPy and scikit-learn native extensions and performs one tiny determinant calculation; it does not import VIXANA or fit a model. The apt-provided venv/pip packages remain outside a snapshot-pinned OS package closure, and six wheels are not the full engine dependency set.

## R21 selected-entrypoint candidate

R21 adds `Dockerfile.r21-os-snapshot` and `Dockerfile.r21-selected-abi`. The first pins the same Ubuntu amd64 base and the signed Ubuntu archive snapshot `20261016T000000Z`. A CA bootstrap `.deb` is independently verified against a signed Ubuntu index before it is copied into the build context; APT fails on any index fetch error. The installed OS inventory contains 108 packages, and all 108 package/version artifact hashes reconcile with signed `noble`, `noble-updates`, or `noble-security` main/universe indexes. Two uncached OS builds had identical normalized root filesystem content (5,842 entries). Their OCI image IDs differ, so bit-identical image output is **not** claimed.

The selected Python layer uses 15 exact CPython 3.12 Linux wheels, including R20's six accepted wheels plus PyArrow, Pandas, cryptography, CFFI and their resolved transitives. `build_r21_selected_context.py` verifies the complete wheelhouse and copies all 203 accepted V6 modules from pinned Git objects. Offline `pip --require-hashes` and `pip check` passed. A native probe loaded NumPy, SciPy, scikit-learn, Pandas, PyArrow, cryptography and CFFI. `ldd` found no missing library among 275 shared objects. Two uncached selected-image builds had identical normalized root filesystem content (14,509 entries); the image IDs differ.

The selected synthetic entrypoint installs a narrow x86_64 seccomp filter **after the initial Python process starts and before third-party imports**. It denied `execve` and `execveat` with `EPERM` in the observed rootless Podman run. `--network none`, `--read-only`, UID/GID 2102, dropped capabilities, no-new-privileges, resource budgets and one disposable output tmpfs were also exercised. This is a process-local guard, not proof that arbitrary alternate entrypoints in the image cannot execute child processes. The image still does not import VIXANA, fit a model or use tokens. The static import graph for `backend.automl.v6.stage2_execution_contract` reaches 29 eager modules; deferred and dynamic imports and import-time side effects remain a separate R22 gate. The full API and MLflow/Starlette subsystem are outside this selected scope.

R21 source, OS, wheel and security receipts are in the separate historical evidence package under `/home/shady/.codex`. At the time of R21, the IDE repository still had a linked `.git` pointer and only disposable self-containment rehearsals had run. The subsequent owner-operated migration made this repository standalone; see `docs/engineering/recovery/MIGRATION_COMPLETION_NOTICE.md` and `R30_POSTFLIGHT_AND_RECOVERY.md`. R21 itself performed no actual VIXANA import.

## R22 first-import preparation and repository cutover rehearsal

`build_r22_first_import_context.py` verifies the exact R21 OCI and wheelhouse archive hashes, rehashes all 203 accepted V6 Git blobs, checks the six-module `backend.automl.v6.canonical` eager graph against the R17 matrix, and creates a fresh context outside the repository. `Dockerfile.r22-first-import` adds a source manifest and a launcher to the pinned R21 selected image. The layer grants traverse access to accepted-source directories for UID 2102 while retaining read-only file modes. Its default command is `--self-test`: this hashes all 203 source files and observes a kernel `EPERM` denial for `execv`, with zero VIXANA imports. The inherited R21 synthetic ABI probe remains available for separate testing; it uses `/tmp/r21-output`, while the R22 launcher uses `/tmp/r22-output`.

The launcher has a separate `--execute-approved-gate` branch for `canonical_digest({"r22": "synthetic"})`. It installs the process-local x86_64 seccomp exec guard before importing VIXANA. **Do not run that branch without the separate owner and Independent Science execution approval.** The launcher does not turn a synthetic image into a general application release. Its Python audit counters do not constitute a full native syscall trace, and an alternate container entrypoint can bypass the process-local guard. The external operator must enforce the exact image, command, runtime flags and execution window.

`rehearse_actual_history_clone.py` now compares all refs, including `refs/codex/*`, and reconciles supported local branch, remote and user configuration in a disposable standalone clone. `rehearse_complete_workspace_transition.py` reduces non-Git workspace material, including ignored subtrees and nested `.git` directories, to disjoint root transfer units; it rehearses no-overwrite moves with synthetic placeholders and recovers the clean target. It never reads private file bytes or moves live workspace paths. These are readiness checks only. The actual canonical Git cutover still needs a separately approved maintenance decision and a fresh preservation baseline.

The complete R22 disposition, private-baseline receipt and external artifact hashes live in the historical R22 evidence directory under `/home/shady/.codex`. Deployment tooling was later committed after the canonical Git migration and a reviewed allowlist; the R22 text remains a record of its earlier gate. Nothing in this section authorizes a push or application runtime execution.

## R30 wheelhouse archive readback

`verify_wheelhouse_archive.py` adapts the R23 wheelhouse readback into a reusable repository tool. It checks a complete tar archive against `r21-wheel-manifest.json` without extracting or importing wheels. It rejects extra, missing, duplicate, nonregular, changed-size and changed-hash entries; a caller may also supply the expected whole-archive SHA-256. The retained R21 15-wheel archive passed with SHA-256 `4a105fad656e7d6f6688cfa5687653dc656a674ad92c9a6227ff7614f8ad9065`. Synthetic tamper tests live in `tests/v6/test_r30_wheelhouse_archive.py`. This check does not establish package compatibility or authorize any VIXANA import.

The same tool adapts R26's hardcoded selected-wheel directory recheck via `--wheelhouse PATH`. It requires the exact 15-file manifest inventory, regular non-symlink files, sizes and hashes. The retained R21 selected source directory passed; this is a source-byte check only.

```sh
python deploy/stage2/verify_wheelhouse_archive.py \
  --archive PATH_TO_WHEELHOUSE_TAR \
  --manifest deploy/stage2/r21-wheel-manifest.json \
  --archive-sha256 EXPECTED_ARCHIVE_SHA256
python deploy/stage2/verify_wheelhouse_archive.py \
  --wheelhouse PATH_TO_WHEELHOUSE_DIR \
  --manifest deploy/stage2/r21-wheel-manifest.json
```
