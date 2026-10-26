# Stage 3 B0 AMLB runner dependency completion

## Current runtime follow-up — 2026-10-26

The original note below records the no-install state on 2026-10-24. Since then,
both pinned Core and Tuned RF runner package closures were materialized in
fresh CPython 3.11.15 environments using the exact per-package wheel hashes in
the runner closure records. OpenML 0.13.1 and liac-arff 2.5.0 were rebuilt in
two network-isolated runs; both wheel hashes match the recorded source-build
manifest. Fresh no-data imports and exact hashes are recorded in
[`stage3_b0_runner_import_observations.json`](stage3_b0_runner_import_observations.json).

The Core scoped OpenML import passes after the existing NumPy compatibility
shim, while direct import fails at `np.sctypes`. Tuned RF direct import fails
at the same attribute. Its shimmed AMLB imports stop with `ModuleNotFoundError:
pip`: `pip` is absent from the exact 32-package runner closure. No dependency
was added or substituted. The five earlier logs remain absent; new logs are
stored separately under
`artifacts/stage3_b0_runtime_qualification_20261026/logs/`. Runtime objective,
adapter execution, dataset access, prediction, and fitting remain unverified
or unperformed. The current Core adapter source is also different from its
candidate manifest pin; the Tuned RF adapter source was restored from the exact
pinned AMLB commit and matches its SHA-256.

Status on 2026-10-24: **four Python distribution graphs closed as candidate compatibility profiles; AMLB runtime and Science unverified**. Physical fit authority remains zero. The baseline commit was `4056d63840d4f1f4c44922a4b8aac061f2a468de` (tree `89391e373a8f8ab8156785adeff981e7ff204f3d`), with a clean worktree. This evidence does not admit dataset rows, install a comparator environment, or authorize an AMLB execution.

## Source and build provenance

Official PyPI release JSON and exact `files.pythonhosted.org` source archives were retrieved. The archived release JSON responses are in ignored `artifacts/stage3_b0_runner_closure/`; their hashes and the archive publication checks are pinned in [source_build.json](stage3_b0_environments/source_build.json). The package identities and actual local byte hashes are:

| Package | Source archive size | SHA-256 |
|---|---:|---|
| openml 0.13.1 | 127,553 | `38ce7c32c28293cb1446d22e96e95e0352f7c62a5d88fe58ffdcad0e8c7a945b` |
| liac-arff 2.5.0 | 13,358 | `3220d0af6487c5aa71b47579be7ad1d94f3849ff1e224af3bf05ad49a0b5c4da` |

Both sdists have no `pyproject.toml` and use setuptools `setup.py`. OpenML's script reads its version and README, declares ten base requirements, discovers packages, and registers a CLI entry point. liac-arff's script reads README, defines one `arff` module, and contains an `ez_setup` fallback if setuptools is absent. Neither script contains an evident network fetch or subprocess command on the reviewed build path. Both remain untrusted package code. The `ez_setup` fallback was excluded by explicitly supplying setuptools.

The build dependencies were exact PyPI wheels, separately byte-checked against official JSON: `setuptools==82.0.1` (`a59e362652f08dcd477c78bb6e7bd9d80a7995bc73ce773050228a348ce2e5bb`) and `wheel==0.46.3` (`4b399d56c9d9338230118d705d9737a2a468ccca63d5e813e2a4fc7815d8bc4d`), and the wheel package's active build-tool dependency `packaging==26.3` (`d7193f7c8e4e93f444fde0262bf90af30e16fa0ad0ad44cb553c87339b23cd1c`). The frontend was pip 26.1.2, interpreter CPython 3.11.15, backend setuptools through pip's legacy PEP 517 fallback. `pip install --no-index --no-deps --target /work/builddeps` staged only these three build tools inside each disposable sandbox. `PYTHONPATH=/work/builddeps /opt/python/bin/python3.11 -m pip wheel --no-index --no-deps --no-build-isolation --wheel-dir /work/out` built the two verified sdists. Build and tool-install logs are retained in ignored `build_run_5` and `build_run_6` folders. Both build commands used the exact archive filenames listed in the manifest. The sandbox staging command specified all three wheel files explicitly and disabled index access and dependency discovery.

Before execution, a bubblewrap probe verified a single mapped unprivileged UID, no `/home/shady` path inside the sandbox, and `ENETUNREACH` for an attempted outbound TCP connection. Each build used `bwrap --die-with-parent --unshare-user --uid 1000 --gid 1000 --unshare-pid --unshare-net --unshare-ipc --unshare-uts`, read-only binds for `/usr`, `/bin`, `/lib`, `/lib64`, and the CPython 3.11.15 runtime under `/opt/python`; the verified build dependencies were read-only under `/deps`. Only the dedicated ignored `build_run_N` directory was writable under `/work`, with `/tmp` as tmpfs and isolated `/proc` and `/dev`. `HOME=/tmp`, `PYTHONNOUSERSITE=1`, and `PIP_NO_CACHE_DIR=1` prevented use of host user packages or credentials. Project source and user files were not mounted. The host runs were nonprivileged; no sudo, podman container, or system package operation was used. These observations establish the applied boundary, not a general proof of sandbox security.

Unstamped independent builds succeeded but had different wheel SHA-256 values from ZIP member timestamps, with matching file content. Two further independent builds with `SOURCE_DATE_EPOCH=1700000000` were byte identical. The reproducible output pair is:

| Wheel | Size | SHA-256 | Tag |
|---|---:|---|---|
| `openml-0.13.1-py3-none-any.whl` | 142,889 | `1fa91e59b2665130f24fe8adc0fbd074bed53d2f002eec8c3b7d5620e493eb4c` | pure Python |
| `liac_arff-2.5.0-py3-none-any.whl` | 11,769 | `b728693ab72a387448d5fb2fc1a4f34e6d613cef7822bbb08d791308917b96a7` | pure Python |

The verifier checks wheel ZIP CRC, every hashed RECORD member, package/version metadata, WHEEL tags, target Python, both independent output hashes, build-tool archive bytes, and both published source hashes. These two wheels introduce no native extension of their own. Their dependencies include native wheels; runtime dynamic linking remains unverified.

## Four isolated runner candidates

`uv 0.11.15` resolved the existing four `*_compat_runner.in` inputs independently for CPython 3.11.15 and `x86_64-manylinux_2_28`, using `--no-build --find-links` pointed at only the two verified local source-built wheels. No runner environment was installed or imported. Nine additional selected public PyPI wheels were downloaded into the existing ignored wheel cache and each checked against official PyPI URL, size, and SHA-256. The committed `runner_pylock.toml` files are the exact resolver output except the machine-specific `file://` prefix for the two local wheels is normalized to `file:///__verified_source_build__/`; the offline verifier accepts that prefix only for the two separately pinned wheel identities. Each lock retains all other selected wheel URLs, sizes, hashes, versions, and markers. [Runner closure verifier](../../tools/release_engineering/stage3_b0_runner_closure.py) recomputes every selected distribution, active dependency edge, local wheel byte hash, target tag, and the existing framework candidate identity. The four closure manifests are under [stage3_b0_environments](stage3_b0_environments/).

| Candidate | Packages | Active edges | Canonical closure digest |
|---|---:|---:|---|
| VIXANA Core | 44 | 57 | `51c61559f039c0994649f625556c5aa5607b7187b287f6084cd080c393c6c332` |
| Tuned RF | 32 | 38 | `928cb91729be3f6660d83e9157356775c7bc3ad3852253f056590f05d125682c` |
| FLAML | 37 | 51 | `546ef14f257c05d987ef277e71518d9bd746f0d80f5aec8036c0e5bca4d9b336` |
| AutoGluon | 54 | 91 | `592c624138160a14f36527ab229c14cf58b19c6d2f954a6e165b222b8e7d3606` |

Stock AMLB requirements remain unsatisfiable for Core's NumPy 2.3.5 and AutoGluon's pandas 2.3.3. These closures use only the previously proposed relaxed NumPy/pandas/psutil upper bounds; the modern selections are not approved AMLB versions. Core resolves NumPy 2.3.5/pandas 3.1.0, RF and FLAML NumPy 2.4.6/pandas 3.1.0, and AutoGluon NumPy 2.4.6/pandas 2.3.3. All four include exact OpenML 0.13.1 and liac-arff 2.5.0. This is a full selected Python distribution graph for the declared runner input, not a complete AMLB executable installation or a runtime pass. GAMA, H2O, and Semantic retain their prior blocked/excluded statuses. AutoGluon's `libmpi.so.12` and FLAML's `libgomp.so.1` remain native prerequisites whose presence/linking has not been checked on an execution host.

## AMLB source compatibility

The reference source remains AMLB v2.1.7 commit `73823c55d8674761aab25520a75cbeea065ca124`. Its task parser, OpenML task/fold loader, framework dispatch, resource/configuration code, prediction/result writer, and failure handling are identified in [stage3_b0_runner_readiness.json](stage3_b0_runner_readiness.json). Static inspection of the exact OpenML 0.13.1 sdist confirms `get_task`, `get_dataset`, `get_data`, and `get_train_test_split_indices` definitions used by AMLB; liac-arff 2.5.0 contains the `_RE_QUOTE_CHARS` and `dump` interfaces AMLB references. Signature existence is not runtime compatibility. Framework adapters reference `flaml.AutoML` and `autogluon.tabular.TabularPredictor`; their behavior with the selected versions remains `RUNTIME_UNVERIFIED`.

Static source inspection exposed two concrete failures in the proposed modern profiles: `amlb/datautils.py` evaluates removed `np.NaN` at function-definition time under NumPy 2.x, and `amlb/results.py` calls removed pandas `DataFrame.append` in result/scoreboard paths. The separate, versioned [compatibility patch](stage3_b0_amlb_compat.patch) changes those references to `np.nan` and `pd.concat` while leaving the pinned clone untouched. `patch --dry-run -p1` succeeds against the exact clone. No runtime import or prediction test has validated the patch. No objective, budget, fold, class-order, or failure semantics were changed.

OpenML dataset content is not admitted. Native libraries, interpreter installation of these graphs, imported AMLB/adapter behavior, OpenML loading, budget enforcement, prediction custody, independent scoring, failure handling, and scientific eligibility remain unverified. The B0 proposed objectives remain credit-g ROC-AUC maximize, covertype log loss minimize, and california_housing MAE minimize. The benchmark protocol remains blocked pending the recorded Science and owner decisions and separate dataset and protected execution authorization.

**Next development milestone:** build a no-fit prediction custody and independent ROC-AUC/log-loss/MAE recomputation bridge over synthetic AMLB outputs, binding it to the existing B0 receipt and authorization contracts.
