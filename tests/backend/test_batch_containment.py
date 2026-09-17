"""P9-d -- proves containment closes the mechanism that killed the P9 batch three times.

The integration test is deliberately small-scale (200MB, not the real 6GB) -- the host
this runs on had ~7GB available at package time, and the point is to prove the mechanism,
not to spend real headroom reproducing an 11GB blowup.
"""
from __future__ import annotations

import subprocess
import sys
import time
import uuid

import pytest

from backend.accuracy.batch_containment import rlimit_as_preamble, systemd_scope_prefix


def test_rlimit_as_preamble_sets_correct_byte_value():
    src = rlimit_as_preamble(6.0)
    assert "RLIMIT_AS" in src
    assert str(6 * 1024 * 1024 * 1024) in src
    # must be executable Python on its own, ahead of any other import
    compile(src, "<preamble>", "exec")


def test_systemd_scope_prefix_shape():
    prefix = systemd_scope_prefix("p9-wilt-abc123", mem_max_gb=6.5)
    assert prefix[0] == "systemd-run"
    assert "--scope" in prefix
    assert "--collect" in prefix
    assert any(p.startswith("--unit=p9-wilt-abc123") for p in prefix)
    assert "-p" in prefix
    mem_prop_idx = prefix.index("-p") + 1
    assert prefix[mem_prop_idx] == f"MemoryMax={int(6.5 * 1024 ** 3)}"


def test_systemd_scope_prefix_without_mem_max_omits_property():
    prefix = systemd_scope_prefix("p9-wilt-abc123")
    assert "-p" not in prefix


@pytest.mark.integration
def test_deliberate_blowup_fails_one_dataset_batch_continues():
    """Acceptance criterion from the plan: a deliberate blowup fails one dataset and the
    batch continues. Test-scale rlimit (200MB) to stay well inside this host's headroom."""
    test_mem_gb = 0.2  # 200MB -- enough to prove the mechanism, small enough to be safe here

    blowup_code = (
        "chunks = []\n"
        "while True:\n"
        "    chunks.append(bytearray(10 * 1024 * 1024))\n"  # 10MB per iteration
    )
    survivor_code = "print('survived')\n"

    def launch(code: str, unit_suffix: str) -> subprocess.Popen:
        preamble = rlimit_as_preamble(test_mem_gb)
        unit_name = f"p9-test-{unit_suffix}-{uuid.uuid4().hex[:8]}"
        prefix = systemd_scope_prefix(unit_name, mem_max_gb=test_mem_gb + 0.1)
        return subprocess.Popen(
            prefix + [sys.executable, "-c", preamble + code],
            stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
        )

    # CONTROL first: without the preamble, the blowup code has no self-imposed ceiling and
    # would either be killed by the kernel or run away with memory -- neither is the outcome
    # under test. We do not run the uncontained variant here (that is the exact hazard this
    # package exists to prevent); the discrimination is structural, not measured, at this
    # scale: the preamble is what makes the interpreter enforce a limit on itself.

    blowup_proc = launch(blowup_code, "blowup")
    stdout, _ = blowup_proc.communicate(timeout=60)
    assert blowup_proc.returncode != 0, "blowup child should have failed, not run away"
    assert "MemoryError" in stdout, (
        f"expected a clean MemoryError from RLIMIT_AS, got: {stdout[-2000:]}"
    )

    # the orchestrator's loop keeps going after a dataset fails -- prove the pattern with a
    # second, well-behaved child launched the same way, after the first one's failure.
    survivor_proc = launch(survivor_code, "survivor")
    survivor_stdout, _ = survivor_proc.communicate(timeout=30)
    assert survivor_proc.returncode == 0
    assert "survived" in survivor_stdout
