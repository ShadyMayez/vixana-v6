"""Non-fitting contract tests for the dormant Stage 2 pre-fit gate."""

from __future__ import annotations

import copy
import hashlib
import json
import os
from pathlib import Path
import tempfile
import threading
import time

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from cryptography.hazmat.primitives.serialization import Encoding, NoEncryption, PrivateFormat, PublicFormat
import pytest

from backend.automl.v6 import stage2_supervisor_gate as gate_module
from backend.automl.v6.stage2_supervisor_gate import (
    OneUsePrefitGate, STAGE2_GATE_SCHEMA, STAGE2_PUBLIC_KEY_HEX,
    STAGE2_SIGNING_KEY_PATH, load_supervisor_signing_key,
    request_prefit_attestation, sign_prefit_attestation,
    verify_prefit_attestation, verify_prefit_scope,
)
from backend.automl.v6.stage2_execution_contract import Stage2PlanError, runtime_environment_digest


STAGE = Path(__file__).resolve().parents[2]
SCRATCH = STAGE / "scratch"
UNIT = "vixana-stage2-test.scope"
LOCK = STAGE / "evidence/STAGE2_DEPENDENCY_PROVENANCE.json"


def _fixture(root: Path, pid: int) -> tuple[Path, Path, Path]:
    proc = root / "proc"
    cg = root / "cgroup"
    member = proc / str(pid)
    scope = cg / "user.slice" / UNIT
    member.mkdir(parents=True)
    scope.mkdir(parents=True)
    (member / "cgroup").write_text(f"0::/user.slice/{UNIT}\n")
    (scope / "memory.max").write_text(str(192 * 1024 * 1024))
    (scope / "memory.swap.max").write_text("0")
    (scope / "pids.max").write_text("16")
    (scope / "cpu.max").write_text("100000 100000")
    (scope / "cgroup.procs").write_text(str(pid) + "\n")
    return proc, cg, scope


def _public(key: Ed25519PrivateKey) -> str:
    return key.public_key().public_bytes(Encoding.Raw, PublicFormat.Raw).hex()


def test_dormant_source_cannot_load_a_real_signing_identity():
    assert STAGE2_PUBLIC_KEY_HEX is None
    assert STAGE2_SIGNING_KEY_PATH is None
    with pytest.raises(PermissionError, match="inactive"):
        load_supervisor_signing_key()


def test_private_seed_is_read_only_after_nondumpable_readback(monkeypatch):
    key = Ed25519PrivateKey.generate()  # Disposable non-authority test seed.
    events = []

    class FakeLibC:
        def prctl(self, operation, *_args):
            events.append(operation)
            return 0

    monkeypatch.setattr(gate_module.ctypes, "CDLL", lambda *_a, **_kw: FakeLibC())
    original_read = gate_module.os.read

    def tracked_read(fd, length):
        events.append("seed_read")
        return original_read(fd, length)

    monkeypatch.setattr(gate_module.os, "read", tracked_read)
    with tempfile.TemporaryDirectory(dir=SCRATCH) as directory:
        seed_path = Path(directory) / "seed"
        seed_path.write_bytes(key.private_bytes(Encoding.Raw, PrivateFormat.Raw, NoEncryption()))
        seed_path.chmod(0o600)
        monkeypatch.setattr(gate_module, "STAGE2_PUBLIC_KEY_HEX", _public(key))
        monkeypatch.setattr(gate_module, "STAGE2_SIGNING_KEY_PATH", str(seed_path))
        loaded = load_supervisor_signing_key()
        assert _public(loaded) == _public(key)
        assert events == [4, 3, "seed_read"]
        assert not seed_path.exists()


@pytest.mark.parametrize("failed_operation", [4, 3])
def test_failed_memory_protection_refuses_before_seed_read(monkeypatch, failed_operation):
    key = Ed25519PrivateKey.generate()
    reads = []

    class FakeLibC:
        def prctl(self, operation, *_args):
            return 1 if operation == failed_operation else 0

    monkeypatch.setattr(gate_module.ctypes, "CDLL", lambda *_a, **_kw: FakeLibC())
    original_read = gate_module.os.read

    def tracked_read(fd, length):
        reads.append(length)
        return original_read(fd, length)

    monkeypatch.setattr(gate_module.os, "read", tracked_read)
    with tempfile.TemporaryDirectory(dir=SCRATCH) as directory:
        seed_path = Path(directory) / "seed"
        seed_path.write_bytes(key.private_bytes(Encoding.Raw, PrivateFormat.Raw, NoEncryption()))
        seed_path.chmod(0o600)
        monkeypatch.setattr(gate_module, "STAGE2_PUBLIC_KEY_HEX", _public(key))
        monkeypatch.setattr(gate_module, "STAGE2_SIGNING_KEY_PATH", str(seed_path))
        with pytest.raises(PermissionError, match="dumpable|inspection"):
            load_supervisor_signing_key()
        assert reads == []
        assert seed_path.exists()


def test_stage2_environment_rejects_dependency_byte_tamper():
    with tempfile.TemporaryDirectory(dir=SCRATCH) as directory:
        lock = json.loads(LOCK.read_text())
        lock["distributions"]["cryptography"]["files"][0][1] = "0" * 64
        path = Path(directory) / "lock.json"
        path.write_text(json.dumps(lock))
        with pytest.raises(Stage2PlanError, match="byte provenance mismatch"):
            runtime_environment_digest("0" * 64, path)


def test_prefit_kernel_readback_checks_membership_and_all_limits():
    with tempfile.TemporaryDirectory(dir=SCRATCH) as directory:
        proc, cg, scope = _fixture(Path(directory), os.getpid())
        args = dict(pid=os.getpid(), unit_name=UNIT,
                    memory_max_bytes=192 * 1024 * 1024,
                    tasks_max=16, cpu_quota="100%",
                    proc_root=proc, cgroup_root=cg)
        proof = verify_prefit_scope(**args)
        assert proof["pid"] == os.getpid()
        assert proof["memory_max_bytes"] == 192 * 1024 * 1024
        for control, bad in (
            ("memory.max", "max"), ("memory.swap.max", "max"),
            ("pids.max", "17"), ("cpu.max", "200000 100000"),
            ("cgroup.procs", "999999"),
        ):
            path = scope / control
            original = path.read_text()
            path.write_text(bad)
            with pytest.raises(PermissionError):
                verify_prefit_scope(**args)
            path.write_text(original)
        (proc / str(os.getpid()) / "cgroup").write_text("0::/user.slice/other.scope\n")
        with pytest.raises(PermissionError, match="outside"):
            verify_prefit_scope(**args)


def test_prefit_scope_rejects_path_substitution_and_missing_control():
    with tempfile.TemporaryDirectory(dir=SCRATCH) as directory:
        proc, cg, scope = _fixture(Path(directory), os.getpid())
        args = dict(pid=os.getpid(), unit_name=UNIT,
                    memory_max_bytes=192 * 1024 * 1024,
                    tasks_max=16, cpu_quota="100%",
                    proc_root=proc, cgroup_root=cg)
        (scope / "memory.max").unlink()
        (scope / "memory.max").symlink_to("pids.max")
        with pytest.raises(PermissionError, match="substituted"):
            verify_prefit_scope(**args)


def test_signed_gate_binds_request_token_grant_pid_scope_and_expiry():
    key = Ed25519PrivateKey.generate()  # Ephemeral test-only key; no trial token.
    payload = {
        "schema_version": STAGE2_GATE_SCHEMA, "request_digest": "r" * 64,
        "token_id": "simulated-token", "grant_digest": "g" * 64,
        "pid": os.getpid(), "unit_name": UNIT,
        "scope_observation": {"pid": os.getpid(), "scope_path": "/tmp/" + UNIT},
        "nonce": "a" * 32, "expires_at_ms": time.time_ns() // 1_000_000 + 2_000,
    }
    signed = sign_prefit_attestation(payload, key)
    kwargs = dict(public_key_hex=_public(key), request_digest="r" * 64,
                  token_id="simulated-token", grant_digest="g" * 64,
                  pid=os.getpid(), unit_name=UNIT)
    assert verify_prefit_attestation(signed, **kwargs) == payload
    for change in (dict(request_digest="x" * 64), dict(token_id="other"),
                   dict(grant_digest="z" * 64), dict(pid=os.getpid() + 1),
                   dict(unit_name="other.scope")):
        with pytest.raises(PermissionError):
            verify_prefit_attestation(signed, **(kwargs | change))
    tampered = copy.deepcopy(signed)
    tampered["payload"]["request_digest"] = "x" * 64
    with pytest.raises(PermissionError):
        verify_prefit_attestation(tampered, **(kwargs | {"request_digest": "x" * 64}))
    expired = sign_prefit_attestation(payload | {"expires_at_ms": time.time_ns() // 1_000_000 - 1}, key)
    with pytest.raises(PermissionError):
        verify_prefit_attestation(expired, **kwargs)


def test_one_use_local_gate_releases_only_after_simulated_launch_record():
    key = Ed25519PrivateKey.generate()
    with tempfile.TemporaryDirectory(dir=SCRATCH) as directory:
        root = Path(directory)
        proc, cg, _scope = _fixture(root, os.getpid())
        gate = OneUsePrefitGate(
            socket_path=root / "gate.sock", key=key,
            request_digest="r" * 64, token_id="simulated-token",
            grant_digest="g" * 64, unit_name=UNIT,
            memory_max_bytes=192 * 1024 * 1024,
            tasks_max=16, cpu_quota="100%", timeout_seconds=1.0,
            proc_root=proc, cgroup_root=cg,
        )
        try:
            gate.start()
            gate.arm()  # Represents completed test-only launch record.
            proof = request_prefit_attestation(
                socket_path=str(gate.path), request_digest="r" * 64,
                token_id="simulated-token", grant_digest="g" * 64,
                public_key_hex=_public(key), unit_name=UNIT,
                timeout_seconds=1.0,
            )
            assert proof["scope_observation"] == gate.finish()
            assert hashlib.sha256(gate.evidence_path.read_bytes()).hexdigest() == gate.attestation_sha256
            with pytest.raises((OSError, PermissionError)):
                request_prefit_attestation(
                    socket_path=str(gate.path), request_digest="r" * 64,
                    token_id="simulated-token", grant_digest="g" * 64,
                    public_key_hex=_public(key), unit_name=UNIT,
                    timeout_seconds=0.1,
                )
        finally:
            gate.close()


def test_unarmed_gate_refuses_before_any_fit():
    key = Ed25519PrivateKey.generate()
    with tempfile.TemporaryDirectory(dir=SCRATCH) as directory:
        root = Path(directory)
        proc, cg, _scope = _fixture(root, os.getpid())
        gate = OneUsePrefitGate(
            socket_path=root / "gate.sock", key=key,
            request_digest="r" * 64, token_id="simulated-token",
            grant_digest="g" * 64, unit_name=UNIT,
            memory_max_bytes=192 * 1024 * 1024,
            tasks_max=16, cpu_quota="100%", timeout_seconds=0.2,
            proc_root=proc, cgroup_root=cg,
        )
        try:
            gate.start()
            with pytest.raises((OSError, PermissionError)):
                request_prefit_attestation(
                    socket_path=str(gate.path), request_digest="r" * 64,
                    token_id="simulated-token", grant_digest="g" * 64,
                    public_key_hex=_public(key), unit_name=UNIT,
                    timeout_seconds=0.4,
                )
            with pytest.raises(PermissionError, match="did not verify"):
                gate.finish()
        finally:
            gate.close()


@pytest.mark.parametrize("change", ["memory_unbounded", "memory_tightened", "membership_moved", "cpu_tightened"])
def test_gate_refuses_scope_mutation_between_prearm_read_and_arm(monkeypatch, change):
    key = Ed25519PrivateKey.generate()
    first_read_complete = threading.Event()
    original_verify = gate_module.verify_prefit_scope

    def observed_readback(**kwargs):
        observation = original_verify(**kwargs)
        first_read_complete.set()
        return observation

    monkeypatch.setattr(gate_module, "verify_prefit_scope", observed_readback)
    with tempfile.TemporaryDirectory(dir=SCRATCH) as directory:
        root = Path(directory)
        proc, cg, scope = _fixture(root, os.getpid())
        gate = OneUsePrefitGate(
            socket_path=root / "gate.sock", key=key,
            request_digest="r" * 64, token_id="simulated-token",
            grant_digest="g" * 64, unit_name=UNIT,
            memory_max_bytes=192 * 1024 * 1024,
            tasks_max=16, cpu_quota="100%", timeout_seconds=2.0,
            proc_root=proc, cgroup_root=cg,
        )
        outcome = []

        def request():
            try:
                request_prefit_attestation(
                    socket_path=str(gate.path), request_digest="r" * 64,
                    token_id="simulated-token", grant_digest="g" * 64,
                    public_key_hex=_public(key), unit_name=UNIT,
                    timeout_seconds=2.0,
                )
                outcome.append("released")
            except (OSError, PermissionError):
                outcome.append("refused")

        try:
            gate.start()
            requester = threading.Thread(target=request)
            requester.start()
            assert first_read_complete.wait(timeout=2.0)
            if change == "memory_unbounded":
                (scope / "memory.max").write_text("max")
            elif change == "memory_tightened":
                (scope / "memory.max").write_text(str(128 * 1024 * 1024))
            elif change == "membership_moved":
                (proc / str(os.getpid()) / "cgroup").write_text("0::/user.slice/other.scope\n")
            else:
                (scope / "cpu.max").write_text("50000 100000")
            gate.arm()
            requester.join(timeout=3.0)
            assert not requester.is_alive()
            assert outcome == ["refused"]
            with pytest.raises(PermissionError, match="did not verify"):
                gate.finish()
            assert not gate.evidence_path.exists()
            assert gate.attestation_sha256 is None
        finally:
            gate.close()
