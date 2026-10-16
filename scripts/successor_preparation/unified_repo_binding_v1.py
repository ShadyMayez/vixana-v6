"""Versioned source identity for the merged, no-fit Science integration."""

from __future__ import annotations

import hashlib
import sys
from pathlib import Path


BINDING_VERSION = "vixana.v6.science.unified_repo_source_binding/2"
UNIFIED_REPO_ROOT = Path(__file__).resolve().parents[2]
EXPECTED_UNIFIED_GIT_HEAD = "61f92dac72711569ed802a119f9902e9b007f6be"
FROZEN_CONTRACT_DIR = (
    UNIFIED_REPO_ROOT / "artifacts/data_llm/modeling_r5_1_targeted_contract_correction"
)

# These are exact bytes, not package names. Update only after an independent
# source review and a newly versioned binding decision.
EXPECTED_SCIENCE_SOURCE_SHA256: dict[str, str] = {
    'scripts/successor_preparation/science_r5_1_guarded_ridge_smoke_handoff1/__init__.py': '85a79b154f223a54f16f22b9cd725dc343927fd6df928021d3c05e73512828f0',
    'scripts/successor_preparation/science_r5_1_guarded_ridge_smoke_handoff1/handoff.py': '051c5067c11e8de446ae06a5ffe6da9e802cc8c28a7486b0051de7994a499507',
    'scripts/successor_preparation/merged_import_boundary.py': '0a6ff5be9fcb2596013662045ea220166c4e4fe8ce00bcecad674d8ce0ad60cd',
    'scripts/successor_preparation/science_r5_1_consumer_harness.py': 'd458606fa7798cbc450fad9b200b18fbfa7715fb3780f67cd52df39cbd24cb89',
    'scripts/successor_preparation/science_r5_1_execution_bridge_remediation1/bridge.py': '4bc072d9020222e524a7d4b9e55af3652ecb71a3c4cddde82d0305a86ccc2833',
    'scripts/successor_preparation/science_r5_1_execution_bridge_remediation1/contracts.py': 'b61682bbc5a16f483fa33a358797f1bf54d747f95336c35f63f8440a4d38bc8b',
    'scripts/successor_preparation/science_r5_1_runtime_sentinel_remediation1/contracts.py': '8e7fee2f3cfc8badaca66d9f1154d018b2b40ea3ffac01ffe85c88b66d658bfd',
    'scripts/successor_preparation/science_r5_1_runtime_sentinel_remediation1/hardened_consumer.py': 'c4ce470d8b49f5fcf4139f8a4cb6af4278d96a82bf96ec2192ee0c4d5dc65250',
    'scripts/successor_preparation/science_r5_1_runtime_sentinel_remediation1/sentinel_guard.py': '0c71853a9f79707a18ad2d9c4fa5c73d2c6852488358bf5bcb0d12ba52468fdd',
    'scripts/successor_preparation/science_r5_1_typed_ast_adapter_trust_anchor_remediation1/adapter.py': '5617f9cbbb58c5b5fb4dc0ab0333701c818e356b6354e92f87cb8e0f9877215f',
    'scripts/successor_preparation/science_r5_1_typed_ast_adapter_trust_anchor_remediation1/contracts.py': '510ac55c8bb4950ab551c8079ed5d36480117cde8715d79df19c8bb48ec499d2',
    'scripts/successor_preparation/science_r5_1_resource_sandbox_remediation1/contracts.py': '16bbae6d2e868c14cae80f9545d6836efd5e296e652029af335f4ce436f769e9',
    'scripts/successor_preparation/science_r5_1_resource_sandbox_remediation1/probe_worker.py': '2935e7cc675f939f907461f1723bcac9a0cabc6a82235da8ce7431a67b0eaff0',
    'scripts/successor_preparation/science_r5_1_resource_sandbox_remediation1/scope_keeper.sh': 'f7ff792be0dd64eb0d4d4f6d6896d4ff011890c97da69176542e1db292d2e8ae',
    'scripts/successor_preparation/science_r5_1_resource_sandbox_remediation1/ridge_authorization.py': 'f93cb62515bc23ad50c5ed438613b3744e3ae854859e1154574ca1489d1fcfe4',
    'scripts/successor_preparation/science_r5_1_resource_sandbox_remediation1/supervisor.py': 'ebea6870344cfee64959ae26e5927bc025b9339bddf0845420f580a8a6593561',
    'scripts/successor_preparation/science_r5_1_worker_attestation1.py': '453a220d63ea2bb2af215057990039b19b7dd8c14778cbb44762ba9369fa229f',
}


def verify_science_source_files() -> tuple[bool, str]:
    """Reject changed Science interfaces even while Git HEAD is still pinned."""
    if not EXPECTED_SCIENCE_SOURCE_SHA256:
        return False, "Science source binding is incomplete"
    for relative, expected in EXPECTED_SCIENCE_SOURCE_SHA256.items():
        path = UNIFIED_REPO_ROOT / relative
        if not path.is_file() or not path.resolve().is_relative_to(UNIFIED_REPO_ROOT):
            return False, f"Science source missing or outside unified root: {relative}"
        actual = hashlib.sha256(path.read_bytes()).hexdigest()
        if actual != expected:
            return False, f"Science source hash mismatch: {relative}"
        if path.suffix == ".py":
            module_name = relative.removesuffix(".py").replace("/", ".")
            loaded = sys.modules.get(module_name)
            if loaded is not None:
                origin = getattr(loaded, "__file__", None)
                if origin is None or Path(origin).resolve() != path.resolve():
                    return False, f"Loaded Science module outside reviewed source: {module_name}"
    return True, BINDING_VERSION
