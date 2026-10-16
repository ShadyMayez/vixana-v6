"""Bounded synthetic counterexamples for the independent Codex Stage 1 audit."""
import struct
import socket
import threading
from concurrent.futures import ThreadPoolExecutor

import pytest
from backend.automl.v6.stage1_operational.wal import DurableWAL, WALCorruptionError
from backend.automl.v6.stage1_operational.hostd import (
    VixanaHostDaemon, VixanaHostClient, HostDaemonError, MAX_IPC_MSG_SIZE,
)
from tests.v6.stage1_operational.test_stage1_host_ipc import build_test_contract_args


@pytest.mark.parametrize('damage', ['length', 'short_header', 'short_payload'])
def test_committed_frame_damage_never_truncated(tmp_path, damage):
    wal = DurableWAL(str(tmp_path))
    wal.append(1, b'committed synthetic record')
    wal.close()
    path = tmp_path / 'active.wal'
    raw = bytearray(path.read_bytes())
    if damage == 'length':
        raw[20:24] = struct.pack('>I', 1000)
    elif damage == 'short_header':
        raw = raw[:40]
    else:
        raw = raw[:-2]
    path.write_bytes(raw)
    try:
        with pytest.raises(WALCorruptionError):
            reopened = DurableWAL(str(tmp_path))
            reopened.close()
        assert path.read_bytes() == raw
    finally:
        pass


def test_contradictory_concurrent_seals_are_serialized(tmp_path, monkeypatch):
    daemon = VixanaHostDaemon(str(tmp_path), science_capability_token='synthetic-test-only')
    first_entered = threading.Event()
    release_first = threading.Event()
    original = daemon.wal.append
    calls = []
    def delayed_append(*args):
        calls.append(args)
        if len(calls) == 1:
            first_entered.set()
            assert release_first.wait(2)
        return original(*args)
    monkeypatch.setattr(daemon.wal, 'append', delayed_append)
    a = build_test_contract_args()
    b = dict(a, dataset_id='different_synthetic_dataset')
    def seal(args):
        try:
            return daemon._dispatch_op('test', 'SEAL_RUN_CONTRACT', daemon.science_token, args)
        except HostDaemonError as exc:
            return exc.code
    try:
        with ThreadPoolExecutor(max_workers=2) as pool:
            first = pool.submit(seal, a)
            assert first_entered.wait(2)
            second = pool.submit(seal, b)
            # Real state transitions; delay only opens the concurrent transaction window.
            threading.Event().wait(0.1)
            release_first.set()
            results = [first.result(2), second.result(2)]
        assert 'CONTRADICTORY_RUN_COMMITMENT' in results
        assert len(daemon.wal.records) == 1
    finally:
        release_first.set()
        daemon.stop()


def test_client_rejects_oversized_response_before_body(tmp_path):
    path = str(tmp_path / 'fake.sock')
    server = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    server.bind(path)
    server.listen(1)
    def serve():
        conn, _ = server.accept()
        with conn:
            conn.recv(4096)
            conn.sendall(struct.pack('>I', MAX_IPC_MSG_SIZE + 1))
    thread = threading.Thread(target=serve)
    thread.start()
    try:
        with pytest.raises(HostDaemonError, match='OVERSIZED_IPC_FRAME'):
            VixanaHostClient(path, timeout=1)._call('HEALTH_PING')
    finally:
        thread.join(2)
        server.close()


def test_identical_reseal_is_idempotent(tmp_path):
    daemon = VixanaHostDaemon(str(tmp_path))
    try:
        args = build_test_contract_args()
        first = daemon._seal_run_contract(args)
        assert daemon._seal_run_contract(args) == first
        assert len(daemon.wal.records) == 1
    finally:
        daemon.stop()

@pytest.mark.parametrize('cpu', [None, 'max 100000', '200000 100000', 'bad', '0 100000'])
def test_unverified_cpu_quota_rejected(tmp_path, cpu):
    from backend.automl.v6.stage1_operational.preflight_launcher import verify_cgroup_containment
    for name, value in {'memory.max':'33554432', 'memory.swap.max':'0', 'pids.max':'16', 'cgroup.procs':'123'}.items():
        (tmp_path / name).write_text(value)
    if cpu is not None:
        (tmp_path / 'cpu.max').write_text(cpu)
    ok, _, _ = verify_cgroup_containment(33554432, 16, tmp_path, 123)
    assert not ok


def test_watermark_preserves_commit_and_repairs_unacknowledged_tail(tmp_path):
    wal = DurableWAL(str(tmp_path))
    wal.append(1, b'acknowledged')
    wal.close()
    path = tmp_path / 'active.wal'
    original = path.read_bytes()
    with path.open('ab') as stream:
        stream.write(b'partial unacknowledged header')
    recovered = DurableWAL(str(tmp_path))
    try:
        assert len(recovered.records) == 1
        assert path.read_bytes() == original
    finally:
        recovered.close()


def test_corrupt_watermark_rejects_without_rewriting(tmp_path):
    wal = DurableWAL(str(tmp_path))
    wal.append(1, b'acknowledged')
    wal.close()
    path = tmp_path / 'active.wal'
    original = path.read_bytes()
    (tmp_path / 'committed.head').write_bytes(b'broken')
    with pytest.raises(WALCorruptionError):
        DurableWAL(str(tmp_path))
    assert path.read_bytes() == original


def test_failed_recovery_releases_writer_lock(tmp_path):
    wal = DurableWAL(str(tmp_path))
    wal.append(1, b'acknowledged')
    wal.close()
    path = tmp_path / 'active.wal'
    original = path.read_bytes()
    path.write_bytes(original[:-1])
    with pytest.raises(WALCorruptionError):
        DurableWAL(str(tmp_path))
    path.write_bytes(original)
    recovered = DurableWAL(str(tmp_path))
    recovered.close()


def test_admission_rejects_signed_epoch_rollback(tmp_path):
    import json
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
    from backend.automl.v6.stage1_operational.sandbox import VixanaSandboxSupervisor, create_authenticated_receipt
    worker = Ed25519PrivateKey.generate()
    daemon = VixanaHostDaemon(str(tmp_path / 'daemon'), science_capability_token='test-only')
    daemon.start()
    client = VixanaHostClient(daemon.socket_path, daemon.public_key_hex, 'test-only')
    try:
        args = build_test_contract_args()
        args['trusted_worker_pubkeys'] = [worker.public_key().public_bytes_raw().hex()]
        contract = client.seal_run_contract(args)
        sup = VixanaSandboxSupervisor(str(tmp_path / 'supervisor'), pinned_authority_pubkey_hex=daemon.public_key_hex)
        sup.bind_authoritative_run_contract(contract, host_client=client)
        receipt = create_authenticated_receipt('c_00', args['run_id'], worker,
            configuration_sha256=args['candidate_grid'][0]['configuration_sha256'],
            dataset_id=args['dataset_id'], group_id=args['group_id'],
            learner_id=args['learner_id'], preprocessing_recipe_id=args['preprocessing_recipe_id'])
        path = tmp_path / 'receipt.json'
        path.write_text(json.dumps(receipt))
        # Real daemon signs a rolled-back epoch; signatures remain valid.
        daemon.epoch = 1
        result = sup._validate_and_lock_artifacts('c_00', args['run_id'], str(path),
            str(tmp_path / 'absent-model.json'), 'rollback_probe', 65536, 65536,
            trusted_worker_pubkeys=set(args['trusted_worker_pubkeys']))
        assert result[-1] != 'SCIENCE_AUTHENTICATED'
    finally:
        daemon.stop()

@pytest.mark.parametrize('kwargs', [
    {'max_concurrent_workers': 2}, {'tasks_max': 17},
    {'default_timeout_seconds': 5.1}, {'min_host_available_mb': 1023},
])
def test_owner_strict_desktop_limits(tmp_path, kwargs):
    from backend.automl.v6.stage1_operational.sandbox import VixanaSandboxSupervisor, SandboxError
    with pytest.raises(SandboxError):
        VixanaSandboxSupervisor(str(tmp_path), **kwargs)
