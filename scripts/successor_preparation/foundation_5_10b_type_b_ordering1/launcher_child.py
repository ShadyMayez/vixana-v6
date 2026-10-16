"""Restricted child process executed inside Bubblewrap container for ordering extraction.

STEP_ID: VIXANA_V6_FOUNDATION_5_10B_TYPE_B_EXACT_CAPABILITY_BINDING_FIX1
"""

from __future__ import annotations

import json
import os
from pathlib import Path
import signal
import socket
import sys
import time

try:
    from . import extractor
    from .contracts import (
        EXECUTION_MODE_HISTORICAL,
        EXECUTION_MODE_ORDERING,
        EXECUTION_MODE_PROBE,
        EXECUTION_MODE_SYNTHETIC,
        ExtractionPolicy,
        InputFile,
    )
except ImportError:
    import extractor
    from contracts import (
        EXECUTION_MODE_HISTORICAL,
        EXECUTION_MODE_ORDERING,
        EXECUTION_MODE_PROBE,
        EXECUTION_MODE_SYNTHETIC,
        ExtractionPolicy,
        InputFile,
    )

MAX_CONTRACT_BYTES = 16384


def _read_contract() -> dict:
    raw = sys.stdin.buffer.readline(MAX_CONTRACT_BYTES + 1)
    if not raw.endswith(b"\n") or len(raw) > MAX_CONTRACT_BYTES:
        raise RuntimeError("CONTRACT_BYTE_CAP")
    contract = json.loads(raw)
    if not isinstance(contract, dict):
        raise RuntimeError("CONTRACT_STRUCTURE")
    return contract


def _handle_probe(kind: str) -> dict:
    if kind == "network":
        try:
            socket.create_connection(("1.1.1.1", 80), timeout=1)
        except OSError:
            return {"status": "PASS_SYNTHETIC", "probe_result": "NETWORK_DENIED"}
        raise RuntimeError("NETWORK_WAS_AVAILABLE")
    if kind == "fs":
        if Path("/host-secret/unauthorized").exists():
            raise RuntimeError("UNAUTHORIZED_PATH_VISIBLE")
        return {"status": "PASS_SYNTHETIC", "probe_result": "UNAUTHORIZED_PATH_DENIED"}
    if kind == "memory":
        blocks = []
        while True:
            blocks.append(bytearray(16 << 20))
            for i in range(0, len(blocks[-1]), 4096):
                blocks[-1][i] = 1
    if kind == "timeout":
        time.sleep(10)
    if kind == "output":
        sys.stdout.buffer.write(b"x" * (2 << 20) + b"\n")
        sys.stdout.buffer.flush()
        os._exit(0)
    if kind == "interrupt":
        os.kill(os.getpid(), signal.SIGTERM)
    raise RuntimeError(f"UNEXPECTED_PROBE: {kind}")


def main() -> None:
    # 1. Enforce CPU only and 1 CPU affinity
    if len(os.sched_getaffinity(0)) != 1 or Path("/dev/dri").exists():
        raise RuntimeError("CPU_ONLY_OR_AFFINITY_NOT_ENFORCED")

    # 2. Handshake with supervisor
    sys.stdout.buffer.write(b"READY\n")
    sys.stdout.buffer.flush()

    # 3. Read contract
    contract = _read_contract()
    mode = contract.get("mode")

    if mode == EXECUTION_MODE_PROBE:
        result = _handle_probe(contract.get("probe"))
    elif mode in (EXECUTION_MODE_ORDERING, EXECUTION_MODE_SYNTHETIC, EXECUTION_MODE_HISTORICAL):
        inputs = {}
        caps = contract.get("caps", {})
        for key in contract.get("keys", []):
            path = Path(f"/inputs/{key}")
            inputs[key] = InputFile(path=path, max_bytes=caps[key])

        policy = ExtractionPolicy(
            mode=mode,
            inputs=inputs,
            output_dir=Path("/tmp"),
            run_id=contract.get("run_id", "child_run"),
            aggregate_max_bytes=contract.get("aggregate_cap", 1 << 30),
            memory_max_bytes=contract.get("memory_cap", 1 << 30),
            timeout_seconds=contract.get("timeout_seconds", 120),
            output_max_bytes=contract.get("output_cap", 1 << 20),
            manifest_anchor_sha256=contract.get("manifest_anchor_sha256"),
            target_parent_id=contract.get("target_parent_id", extractor.SELECTED_PARENT_ID),
            target_correction_id=contract.get("target_correction_id", extractor.SELECTED_CORRECTION_ID),
            synthetic_fixture=contract.get("synthetic_fixture", False),
            owner_authorization=None,
        )
        result = extractor.run_extraction(policy)
    else:
        raise RuntimeError(f"UNKNOWN_MODE: {mode}")

    # Output strictly formatted single JSON line
    encoded = json.dumps(result, sort_keys=True, separators=(",", ":"), allow_nan=False).encode("utf-8") + b"\n"
    sys.stdout.buffer.write(encoded)
    sys.stdout.buffer.flush()


if __name__ == "__main__":
    main()
