"""The frozen host bundle imports only its closed no-fit source set."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
import subprocess
import sys
import tarfile

from backend.automl.v6.canonical import canonical_digest
from tools.release_engineering.build_stage3_b0_direct_preflight import build


ROOT = Path(__file__).resolve().parents[2]
ARCHIVE = ROOT / "artifacts/stage3_b0_direct_gate6_probe_20261026/vixana_gate6_no_fit_probe.tar"


def test_frozen_probe_source_closure_and_inert_import(tmp_path: Path) -> None:
    expected = (ARCHIVE.parent / "sha256.txt").read_text().split()[0]
    assert hashlib.sha256(ARCHIVE.read_bytes()).hexdigest() == expected
    with tarfile.open(ARCHIVE) as bundle:
        members = bundle.getmembers()
        assert all(member.isfile() and not member.name.startswith("/") and ".." not in Path(member.name).parts
                   for member in members)
        bundle.extractall(tmp_path, filter="data")
    manifest = json.loads((tmp_path / "manifest.json").read_text())
    assert manifest["classification"] == "NO_FIT_DIRECT_GATE6_HOST_PROBE"
    assert manifest["production_b0_pids_max"] is None
    for name, digest in manifest["source_sha256"].items():
        assert hashlib.sha256((tmp_path / name).read_bytes()).hexdigest() == digest
    code = ("import sys;sys.path.insert(0,sys.argv[1]);import probe;"
            "assert probe._policy().pids_max==6;"
            "assert probe._policy().schema_version.endswith('/3.0');"
            "print('INERT_IMPORT_OK')")
    result = subprocess.run([sys.executable, "-I", "-S", "-c", code, str(tmp_path)],
                            capture_output=True, text=True, timeout=5)
    assert result.returncode == 0, result.stderr
    assert result.stdout.strip() == "INERT_IMPORT_OK"


def test_probe_refuses_execution_outside_root_installation(tmp_path: Path) -> None:
    with tarfile.open(ARCHIVE) as bundle:
        bundle.extractall(tmp_path, filter="data")
    code = ("import sys;sys.path.insert(0,sys.argv[1]);import probe;sys.argv=['probe'];probe.main()")
    result = subprocess.run([sys.executable, "-I", "-S", "-c", code, str(tmp_path)],
                            capture_output=True, text=True, timeout=5)
    assert result.returncode != 0
    assert "refuse noninstalled or nonroot execution" in result.stderr
    direct = subprocess.run([sys.executable, "-I", "-S", str(tmp_path / "probe.py")],
                            capture_output=True, text=True, timeout=5)
    assert direct.returncode != 0
    assert "refuse noninstalled or nonroot execution" in direct.stderr


def test_current_preflight_is_bound_and_blocked() -> None:
    saved = json.loads((ROOT / "docs/benchmark/stage3_b0_direct_gate6_current_preflight.json").read_text())
    assert saved == build()
    assert saved["digest"] == canonical_digest({k: v for k, v in saved.items() if k != "digest"})
    assert saved["physical_fit_authority"] == 0
    assert saved["production_pids_max"] is None
    assert saved["historical_source_pins_reusable"] is False
    assert saved["protected_host_status"] == "BOUND_MOUNT_RW_DELEGATED_SUBTREE_UNPROVEN_PROBE_FAILED_CLOSED"
    assert "delegated_cpu_memory_pids_subtree_control_missing" in saved["remaining_blockers"]
    assert "empirical_bindpaths_boundary_and_delegated_subtree_evidence" in saved["remaining_blockers"]


def test_probe_contains_exact_mount_and_negative_cgroup_boundary_checks() -> None:
    source = (ROOT / "tools/release_engineering/stage3_b0_direct_host_probe.py").read_text()
    assert "VIXANA_CGROUP_MOUNT" in source
    assert "/run/vixana-gate6-probe/cgroup" in source
    assert "cgroup.freeze" in source
    assert "ancestor or sibling cgroup control was writable" in source
    assert "allow_mount_root=True" in source


def test_packet_blocks_owner_execution_until_mount_semantics_are_proven() -> None:
    packet = (ROOT / "docs/benchmark/stage3_b0_direct_gate6_host_probe_approval.md").read_text()
    assert "Mount-semantics review status: UNPROVEN" in packet
    assert "ProtectControlGroups=yes" in packet
    assert "BindPaths=/sys/fs/cgroup/system.slice" in packet
    assert "-p 'ReadWritePaths=/sys/fs/cgroup'" not in packet
    assert "ProtectControlGroups=private" in packet
    assert "pids.max" in packet and "memory.max" in packet and "cpu.max" in packet
    assert "/sys/fs/cgroup/cgroup.freeze" in packet
    assert "/sys/fs/cgroup/system.slice/cgroup.freeze" in packet
