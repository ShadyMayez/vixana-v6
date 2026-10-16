"""Fault injection into the actual executor; no process or authentic authority."""
import json
import subprocess
from types import SimpleNamespace
import pytest
from backend.automl.v6 import cgroup_executor as executor
from backend.automl.v6.bounded_improvement_controller import SimulatedTrialAuthorityAdapter
from audit_tests.test_codex_regressions import request_file

class Process:
    def __init__(self):
        self.returncode = None
        self.terminated = self.killed = False
        self.timeouts = []
    def terminate(self): self.terminated = True
    def kill(self): self.killed = True; self.returncode = -9
    def poll(self): return self.returncode
    def communicate(self, timeout=None):
        self.timeouts.append(timeout)
        if not self.killed: raise subprocess.TimeoutExpired('mock', timeout)
        return '', ''

@pytest.mark.parametrize('failing_method', ['record_supervisor_launch', 'record_worker_launch'])
def test_post_spawn_journal_failure_cleans_up(tmp_path, monkeypatch, failing_method):
    p, req = request_file(tmp_path)
    adapter = SimulatedTrialAuthorityAdapter(supervisor_master_key='test-only')
    channel = adapter.create_supervisor_channel('vixana.v6.cgroup-executor', master_key='test-only')
    # Lifecycle test only: no claim of authorization qualification from these stubs.
    monkeypatch.setattr(adapter, 'verify_token', lambda token: True)
    monkeypatch.setattr(adapter, 'is_token_consumed', lambda token: True)
    monkeypatch.setattr(adapter, 'get_execution_binding_for_proposal', lambda *a: SimpleNamespace(
        verify=lambda: None, proposal_digest=req['proposal_digest'], executable_candidate_digest=req['candidate_digest']))
    monkeypatch.setattr(executor, 'check_host_safety_invariants', lambda **kw: {})
    monkeypatch.setattr(adapter, 'record_supervisor_launch', lambda *a, **kw: None)
    monkeypatch.setattr(adapter, 'record_worker_launch', lambda *a, **kw: None)
    def fail(*a, **kw): raise OSError('injected journal failure')
    monkeypatch.setattr(adapter, failing_method, fail)
    process = Process(); spawns = []
    def factory(*a, **kw): spawns.append(True); return process
    with pytest.raises(OSError, match='journal failure'):
        executor.execute_native_worker_in_cgroup(unit_name='mock.scope', request_path=p,
            response_path=tmp_path/'response', repo_root=tmp_path, authority_adapter=adapter,
            supervisor_channel=channel, popen_factory=factory)
    assert spawns == [True]
    assert process.terminated and process.killed
    assert process.timeouts and all(t is not None and t <= 1. for t in process.timeouts)

@pytest.mark.parametrize('responsive', [True, False])
def test_cleanup_is_bounded_and_skips_native_dispatch(responsive):
    process = Process()
    if responsive:
        def respond(timeout=None): process.timeouts.append(timeout); process.returncode=0; return '', ''
        process.communicate = respond
    executor._cleanup_worker(process, 'mock.scope', native=False)
    assert process.terminated
    assert process.killed is (not responsive)
    assert process.timeouts and all(t == 1. for t in process.timeouts)
