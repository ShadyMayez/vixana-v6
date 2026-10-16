"""Build a minimal, hashed source and runtime snapshot for a fixed synthetic probe.

This module never imports or fits the preprocessing executor.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import subprocess
from pathlib import Path


REPO = Path(__file__).resolve().parents[3]
SITE_PACKAGES = Path('/srv/vixana/backend/.venv312/lib/python3.12/site-packages')
SYSTEM_STDLIB = Path('/usr/lib64/python3.12')
SYSTEM_PYTHON = Path('/usr/bin/python3.12')

SOURCE_FILES = (
    'backend/automl/v6/canonical.py',
    'backend/automl/v6/lineage.py',
    'backend/automl/v6/contracts.py',
    'backend/automl/v6/type_inference.py',
    'backend/automl/v6/dataset_processing_profile.py',
    'backend/automl/v6/preprocessing_registry.py',
    'backend/automl/v6/preprocessing_programs.py',
    'backend/automl/v6/preprocessing_compiler.py',
    'backend/automl/v6/preprocessing_executor.py',
    'scripts/successor_preparation/merged_import_boundary.py',
    'scripts/successor_preparation/unified_repo_binding_v1.py',
    'scripts/successor_preparation/science_r5_1_typed_ast_adapter_trust_anchor_remediation1/contracts.py',
    'scripts/successor_preparation/science_r5_1_typed_ast_adapter_trust_anchor_remediation1/adapter.py',
    'scripts/successor_preparation/science_r5_1_runtime_sentinel_remediation1/contracts.py',
    'scripts/successor_preparation/science_r5_1_runtime_sentinel_remediation1/sentinel_guard.py',
    'scripts/successor_preparation/science_preprocessing_sandbox_remediation1/child.py',
    'scripts/successor_preparation/science_preprocessing_sandbox_remediation1/launcher.py',
    'scripts/successor_preparation/science_preprocessing_sandbox_remediation1/snapshot.py',
    'artifacts/data_llm/modeling_r5_1_targeted_contract_correction/R5_1_CANDIDATE_PORTFOLIO_BINDING.json',
    'artifacts/data_llm/modeling_r5_1_targeted_contract_correction/R5_1_RECIPE_REGISTRY.json',
    'artifacts/modeling_dataset_v2/phase3/phase3c/closeout_r4/DETERMINISTIC_MODELING_PORTFOLIO_CONTRACT.json',
)

# Reviewed, pre-existing bytes. New test-only files are checked against the
# staging manifest and reported separately; no production binding is changed.
REVIEWED_SOURCE_SHA256 = {
    'backend/automl/v6/canonical.py': 'b6577800894e1188f888b2f4af2cfde8e0584ae55689f2df6b394a8703d72325',
    'backend/automl/v6/lineage.py': 'a70e6d9063653b355bd3b952049df821f7696ed418547793655aebcdfb109869',
    'backend/automl/v6/contracts.py': 'e71e3c550e4fc7632c5207bb00bb401acbb0fe9a277cde97050305e3c0884920',
    'backend/automl/v6/type_inference.py': '9020ab04ab746406a81350195130969b1734da2933aa93d443dbc68d9a819d44',
    'backend/automl/v6/dataset_processing_profile.py': '675465465cdca6c7ee5f5a2e56e80fd9fb913594e6c2989fea2cdf5ffb2e1b36',
    'backend/automl/v6/preprocessing_registry.py': '28f61bb3c774a626bf399b63a3115bfd20196a3b4b66a7cac172d8d7be5d134a',
    'backend/automl/v6/preprocessing_programs.py': '2b7490db6913c912d4782ecefb6fb4d06d226e5f7061edf635554205f8c0d6af',
    'backend/automl/v6/preprocessing_compiler.py': '823099acdcf4b2025f37e5a75e4534469d81ef10e30c046c721f818a7db30708',
    'backend/automl/v6/preprocessing_executor.py': '17bfc08cf5cf800e2f49f3801e2559bfc31eb6a31cc713847e0aadbe04383b9c',
    'scripts/successor_preparation/merged_import_boundary.py': '0a6ff5be9fcb2596013662045ea220166c4e4fe8ce00bcecad674d8ce0ad60cd',
    'scripts/successor_preparation/unified_repo_binding_v1.py': '8d56e91b632eb5057debe1e169aeee075c9cccbcba219dfd4b479b5fd93e2936',
    'scripts/successor_preparation/science_r5_1_typed_ast_adapter_trust_anchor_remediation1/contracts.py': '510ac55c8bb4950ab551c8079ed5d36480117cde8715d79df19c8bb48ec499d2',
    'scripts/successor_preparation/science_r5_1_typed_ast_adapter_trust_anchor_remediation1/adapter.py': '5617f9cbbb58c5b5fb4dc0ab0333701c818e356b6354e92f87cb8e0f9877215f',
    'scripts/successor_preparation/science_r5_1_runtime_sentinel_remediation1/contracts.py': '8e7fee2f3cfc8badaca66d9f1154d018b2b40ea3ffac01ffe85c88b66d658bfd',
    'scripts/successor_preparation/science_r5_1_runtime_sentinel_remediation1/sentinel_guard.py': '0c71853a9f79707a18ad2d9c4fa5c73d2c6852488358bf5bcb0d12ba52468fdd',
    'artifacts/data_llm/modeling_r5_1_targeted_contract_correction/R5_1_CANDIDATE_PORTFOLIO_BINDING.json': 'c4a014e57591f08e1b11b0ff33bc971bb2b7057b7320b3385ef9ddc9e382449f',
    'artifacts/data_llm/modeling_r5_1_targeted_contract_correction/R5_1_RECIPE_REGISTRY.json': 'c72de4ae833b7433630e413e2ba0485065b77102028dc30c4510a798978e7a0f',
    'artifacts/modeling_dataset_v2/phase3/phase3c/closeout_r4/DETERMINISTIC_MODELING_PORTFOLIO_CONTRACT.json': '8883d9113ef52ef86188f5be3e321ac04d22b2cbe1c7982a68000fc0c57848eb',
}

# Only these installed packages are needed by the authentic preprocessing imports.
RUNTIME_PACKAGES = (
    'numpy', 'numpy.libs', 'scipy', 'scipy.libs', 'sklearn', 'scikit_learn.libs', 'pyarrow',
    'rfc8785', 'joblib', 'threadpoolctl.py', 'packaging',
)
EXCLUDED_PARTS = frozenset({'test', 'tests', 'datasets', 'data', 'fixtures',
                            'samples', 'examples', 'docs', 'doc', '__pycache__',
                            'benchmarks', 'site-packages'})
EXCLUDED_SUFFIXES = frozenset({'.csv', '.tsv', '.parquet', '.arff', '.arrow',
                               '.feather', '.sqlite', '.db', '.jsonl', '.npy', '.npz'})


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _safe_source(path: Path, root: Path) -> None:
    relative = path.relative_to(root)
    current = root
    for part in relative.parts:
        current = current / part
        if current.is_symlink():
            raise RuntimeError(f'Symlink in approved source path: {relative}')
    if not path.is_file() or not path.resolve().is_relative_to(root.resolve()):
        raise RuntimeError(f'Untrusted approved source path: {relative}')


def build_snapshot(destination: Path) -> dict[str, str]:
    """Copy reviewed source bytes and selected runtime code, excluding datasets."""
    source_root = destination / 'source'
    runtime_root = destination / 'runtime'
    source_root.mkdir(parents=True, exist_ok=False)
    runtime_root.mkdir(parents=True, exist_ok=False)
    manifest: dict[str, str] = {}
    for relative in SOURCE_FILES:
        origin = REPO / relative
        _safe_source(origin, REPO)
        target = source_root / relative
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(origin, target, follow_symlinks=False)
        digest = sha256(origin)
        if relative in REVIEWED_SOURCE_SHA256 and digest != REVIEWED_SOURCE_SHA256[relative]:
            raise RuntimeError(f'Reviewed source identity changed: {relative}')
        if sha256(target) != digest:
            raise RuntimeError(f'Source changed while staging: {relative}')
        manifest[relative] = digest

    # Package initializers are deliberately empty in this closed test-only
    # import tree. This avoids importing unrelated backend or Science modules.
    for relative in (
        'backend/__init__.py', 'backend/automl/__init__.py',
        'backend/automl/v6/__init__.py', 'scripts/__init__.py',
        'scripts/successor_preparation/__init__.py',
        'scripts/successor_preparation/science_r5_1_typed_ast_adapter_trust_anchor_remediation1/__init__.py',
        'scripts/successor_preparation/science_r5_1_runtime_sentinel_remediation1/__init__.py',
        'scripts/successor_preparation/science_preprocessing_sandbox_remediation1/__init__.py',
    ):
        target = source_root / relative
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(b'')
        manifest[relative] = sha256(target)

    for package in RUNTIME_PACKAGES:
        origin = SITE_PACKAGES / package
        _safe_source(origin, SITE_PACKAGES) if origin.is_file() else None
        if not origin.exists() or origin.is_symlink():
            raise RuntimeError(f'Runtime dependency unavailable or symlinked: {package}')
        target = runtime_root / package
        if origin.is_file():
            shutil.copy2(origin, target, follow_symlinks=False)
        else:
            for path in origin.rglob('*'):
                relative = path.relative_to(origin)
                if any(part.lower() in EXCLUDED_PARTS for part in relative.parts):
                    continue
                if path.is_symlink():
                    raise RuntimeError(f'Symlink in runtime dependency: {package}/{relative}')
                if path.is_dir():
                    continue
                if path.suffix.lower() in EXCLUDED_SUFFIXES:
                    continue
                if not path.is_file():
                    raise RuntimeError(f'Non-regular runtime dependency: {package}/{relative}')
                dest_file = target / relative
                dest_file.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(path, dest_file, follow_symlinks=False)
        if not target.exists():
            raise RuntimeError(f'Runtime package not staged: {package}')

    # Stage the system Python standard library and only the ELF libraries
    # required by the reviewed runtime extension modules. No host /usr/lib64
    # directory is mounted into the child.
    system_root = destination / 'system_lib64'
    system_root.mkdir()
    for path in SYSTEM_STDLIB.rglob('*'):
        relative = path.relative_to(SYSTEM_STDLIB)
        if any(part.lower() in EXCLUDED_PARTS for part in relative.parts):
            continue
        if path.is_symlink():
            raise RuntimeError(f'Symlink in Python standard library: {relative}')
        if path.is_dir():
            continue
        if path.suffix.lower() in EXCLUDED_SUFFIXES:
            continue
        if not path.is_file():
            raise RuntimeError(f'Non-regular standard-library file: {relative}')
        target = system_root / 'python3.12' / relative
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(path, target, follow_symlinks=False)

    elf_inputs = [SYSTEM_PYTHON]
    elf_inputs.extend(path for path in runtime_root.rglob('*')
                      if path.is_file() and '.so' in path.name)
    elf_inputs.extend(path for path in (system_root / 'python3.12/lib-dynload').glob('*.so')
                      if path.is_file())
    library_dirs = [runtime_root / name for name in RUNTIME_PACKAGES
                    if name.endswith('.libs') or name == 'pyarrow']
    ldd_env = {**os.environ, 'LD_LIBRARY_PATH': ':'.join(str(path) for path in library_dirs)}
    dependency_paths: dict[str, Path] = {}
    for elf in elf_inputs:
        result = subprocess.run(['ldd', str(elf)], capture_output=True, text=True,
                                timeout=10, check=False, env=ldd_env)
        if result.returncode != 0 or 'not found' in result.stdout:
            raise RuntimeError(f'Shared-library closure unavailable for {elf.name}: {result.stdout[-500:]}')
        for line in result.stdout.splitlines():
            for match in re.findall(r'(?<!\S)(/(?:usr/)?lib64/[^\s(]+)', line):
                origin = Path(match)
                resolved = origin.resolve()
                if (not resolved.is_file()
                        or not resolved.is_relative_to(Path('/usr/lib64'))):
                    raise RuntimeError(f'Shared library outside approved system runtime: {origin}')
                dependency_paths[origin.name] = resolved
    for name, origin in dependency_paths.items():
        shutil.copy2(origin, system_root / name, follow_symlinks=False)
    if 'ld-linux-x86-64.so.2' not in dependency_paths:
        raise RuntimeError('ELF interpreter absent from resolved library closure')

    for path in destination.rglob('*'):
        if path.is_symlink():
            raise RuntimeError(f'Symlink in isolated snapshot: {path}')
        if path.is_file() and path.suffix.lower() in EXCLUDED_SUFFIXES:
            raise RuntimeError(f'Dataset-like file in isolated snapshot: {path}')

    manifest_path = source_root / 'source_manifest.json'
    manifest_path.write_text(json.dumps(manifest, sort_keys=True, separators=(',', ':')), encoding='utf-8')
    return manifest
