"""Fixed R31 child programs. Real gate1 requires parent-recorded live approval.

No controller import occurs in any synthetic branch. This file is always run
inside the fixed read-only runtime, never directly by ordinary tests.
"""
from __future__ import annotations
import ctypes
import errno
import hashlib
import importlib
import importlib.abc
import json
import os
from pathlib import Path
import resource
import sys
import time

sys.path.insert(0,'/launcher')
from tools.recovery.r31_seccomp import install_guard


def emit(value):
    print(json.dumps(value,sort_keys=True),flush=True)


def hashes(files):
    return {path:hashlib.sha256(Path('/source',path).read_bytes()).hexdigest() for path in files}


def main():
    if len(sys.argv)!=2:
        raise RuntimeError('one fixed mode required')
    mode=sys.argv[1]
    manifest=json.loads(Path('/launcher/manifest.json').read_text())
    before=hashes(manifest['source_files'])
    if before!=manifest['source_files']:
        raise RuntimeError('source manifest mismatch')
    limits=manifest['limits']
    for key,number in [('cpu_seconds',resource.RLIMIT_CPU),('memory_bytes',resource.RLIMIT_AS),('file_descriptors',resource.RLIMIT_NOFILE)]:
        resource.setrlimit(number,(limits[key],limits[key]))
    resource.setrlimit(resource.RLIMIT_CORE,(0,0))
    # Read-only mount denial is observed separately from seccomp and audit hooks.
    try:
        os.open('/tmp/r31-write-probe',os.O_CREAT|os.O_WRONLY,0o600)
    except OSError as exc:
        if exc.errno!=errno.EROFS:raise
    else:
        raise RuntimeError('runtime root is writable')
    libc=ctypes.CDLL(None,use_errno=True)
    libc.syscall.restype=ctypes.c_long
    install_guard()
    emit(dict(phase='GUARDS_INSTALLED',mode=mode,python=sys.version,readonly_errno=errno.EROFS))
    # Direct libc calls deliberately bypass Python hooks to observe kernel denial.
    if mode=='kernel':
        results={}
        calls={'socket':(41,2,1,0),'socketpair':(53,1,1,0,0),
               'fork':(57,),'clone3':(435,0,0),'execve':(59,ctypes.c_char_p(b'/does-not-exist'),0,0),
               'unshare':(272,0x40000000),'setns':(308,-1,0),
               'write_open':(257,-100,ctypes.c_char_p(b'/tmp/new'),os.O_CREAT|os.O_WRONLY,0o600)}
        for name,args in calls.items():
            ctypes.set_errno(0);ret=libc.syscall(*args);error=ctypes.get_errno()
            if name=='fork' and ret==0:os._exit(94)
            if ret!=-1 or error!=errno.EPERM:raise RuntimeError('kernel denial absent: '+name)
            results[name]=error
        ctypes.set_errno(0)
        ret=libc.syscall(257,-100,ctypes.c_char_p(b'/home/shady/.codex/r31-absent-canary'),os.O_RDONLY,0)
        if ret!=-1 or ctypes.get_errno()!=errno.ENOENT:raise RuntimeError('host namespace exposed')
        results['protected_path_absent']=errno.ENOENT
        emit(dict(status='PASS',mode=mode,kernel_denials=results,engine_modules=[]))
        return
    if mode=='cpu':
        while True:pass
    if mode=='wall':
        time.sleep(limits['wall_seconds']+10);raise RuntimeError('wall limit absent')
    if mode=='closed_stdio_wall':
        os.close(1);os.close(2)
        time.sleep(limits['wall_seconds']+10);raise RuntimeError('wall limit absent')
    if mode=='output':
        while True:os.write(1,b'x'*4096)
    if mode=='memory':
        try:bytearray(limits['memory_bytes']*2)
        except MemoryError:emit(dict(status='PASS',mode=mode,control='RLIMIT_AS'));return
        raise RuntimeError('memory cap absent')
    if mode=='fds':
        opened=[]
        try:
            for _ in range(limits['file_descriptors']+1):opened.append(os.open('/etc/os-release',os.O_RDONLY))
        except OSError as exc:
            if exc.errno!=errno.EMFILE:raise
            emit(dict(status='PASS',mode=mode,control='RLIMIT_NOFILE',opened=len(opened)));return
        raise RuntimeError('FD cap absent')

    sys.path[:]=['/source','/opt/vixana/venv/lib/python3.12/site-packages',
                  '/usr/lib/python3.12','/usr/lib/python3.12/lib-dynload']
    allowed=set(manifest['allowed_v6_modules'])
    class Guard(importlib.abc.MetaPathFinder):
        def find_spec(self,fullname,path=None,target=None):
            if fullname.startswith('backend'):
                if mode not in ('gate1', 'gate2', 'gate3'):raise PermissionError('synthetic program cannot import VIXANA')
                if fullname not in allowed|{'backend','backend.automl'}:raise PermissionError('unapproved VIXANA import: '+fullname)
            elif fullname.split('.')[0] not in sys.stdlib_module_names|{'rfc8785'}:
                raise PermissionError('unapproved third-party import: '+fullname)
    sys.meta_path.insert(0,Guard())
    opens=[];audit_counts={}
    # Exact regular-file paths only; read-only kernel mounts remain independent.
    readable=set(manifest['readable_files'])
    def audit(event,args):
        if event=='open':
            path=args[0]
            if type(path) is not str or path not in readable:
                raise PermissionError('unexpected file access')
            flags=args[2]
            if type(flags) is int and flags & (os.O_WRONLY|os.O_RDWR|os.O_CREAT|os.O_TRUNC|os.O_APPEND):
                raise PermissionError('write access')
            if len(opens)>=512:raise PermissionError('audit open bound')
            opens.append(path)
        if event.startswith(('socket.','subprocess.')) or event in ('os.fork','os.exec','os.posix_spawn','os.system'):
            raise PermissionError('unexpected process/network event')
        if event.startswith(('open','os.','socket.','subprocess.')):
            audit_counts[event]=audit_counts.get(event,0)+1
    sys.addaudithook(audit)
    if mode=='import_refusal':
        for name in ('backend.automl.v6.unapproved_probe','numpy','cryptography'):
            # Synthetic mode refuses the backend parent before any V6 code.
            try:importlib.import_module(name)
            except PermissionError:continue
            raise RuntimeError('import allowlist absent')
    elif mode=='audit_refusal':
        for path in ('/home/shady/.codex/r31-absent-canary','/etc/os-release'):
            try:open(path,'rb')
            except PermissionError:continue
            raise RuntimeError('audit file restriction absent')
    elif mode=='inert':
        import rfc8785
        if rfc8785.dumps({'inert':True})!=b'{"inert":true}':raise RuntimeError('dependency mismatch')
    elif mode=='gate1':
        importlib.import_module('backend.automl.v6.bounded_improvement_controller')
        # Do not reflect on, serialize or access the lazy authority proxy.
    elif mode=='gate2':
        from backend.automl.v6.bounded_improvement_controller import (
            VixanaBudgetedImprovementController, SearchBudget,
            SimulatedTrialAuthorityAdapter, ControllerState,
        )
        from backend.automl.v6.contracts import TaskType, MetricDirection
        from backend.automl.v6.decision_trace import DecisionLedger
        from backend.automl.v6.metric_registry import METRIC_VERSION, TIE_POLICY_LEXICAL_ASCENDING

        budget = SearchBudget(
            max_rounds=1, candidate_budget_max=0, fit_budget_max=0,
            patience_max=0, patience_current=0, epsilon_min=0.001,
            branching_factor_max=0, deadline_seconds=10.0, start_time=0.0,
        )
        ledger = DecisionLedger(
            ledger_id='r30-proposed-constructor', sink_path=None,
            live_emitter=None, auto_resume=False,
        )
        adapter = SimulatedTrialAuthorityAdapter(
            step_id='R30_PROPOSED_NONFITTING',
            scope='BOUNDED_CONTROLLER_SIMULATED_TRIAL_ONLY',
            supervisor_master_key=None, enforce_master_key=False, supervisor_factory=None,
        )
        controller = VixanaBudgetedImprovementController(
            dataset_id='r30-synthetic-only', task_type=TaskType.REGRESSION,
            primary_metric='rmse', metric_direction=MetricDirection.MINIMIZE,
            num_folds=1, is_temporal=False, budget=budget,
            authority_adapter=adapter, decision_ledger=ledger,
            simulated_evaluator=None, empirical_evaluator=None, evaluator=None,
            protected_test_ids=(99,), execution_mode='SIMULATED_NON_FITTING',
            step_id='R30_PROPOSED_NONFITTING', fixture_id='r30-synthetic-only',
            content_commitment='a'*64, split_digest='b'*64, environment_digest='c'*64,
            expected_development_row_ids=(0,1),
            expected_split_commitment={0: {'train_row_ids': (0,), 'val_row_ids': (1,)}},
            authoritative_targets={0: 0.0, 1: 2.0}, group_assignments=None,
            metric_version=METRIC_VERSION, tie_policy=TIE_POLICY_LEXICAL_ASCENDING,
        )

        if controller.current_state != ControllerState.CONTROLLER_INITIALIZING:
            raise RuntimeError(f'Unexpected controller state: {controller.current_state}')
        if len(ledger.events) != 0:
            raise RuntimeError(f'Unexpected ledger events: {len(ledger.events)}')
        if len(controller.rounds) != 0:
            raise RuntimeError(f'Unexpected rounds: {len(controller.rounds)}')
        if len(controller.historical_evaluations) != 0:
            raise RuntimeError(f'Unexpected historical evaluations: {len(controller.historical_evaluations)}')
        if budget.remaining_fits != 0:
            raise RuntimeError(f'Unexpected remaining fits: {budget.remaining_fits}')
        if budget.remaining_candidates != 0:
            raise RuntimeError(f'Unexpected remaining candidates: {budget.remaining_candidates}')
        if budget.attempted_physical_fits_count != 0:
            raise RuntimeError(f'Unexpected attempted fits: {budget.attempted_physical_fits_count}')
        if budget.reserved_fits_count != 0:
            raise RuntimeError(f'Unexpected reserved fits: {budget.reserved_fits_count}')
        if getattr(controller, '_active_evaluator', None) is not None or getattr(controller, '_empirical_evaluator', None) is not None or getattr(controller, '_simulated_evaluator', None) is not None:
            raise RuntimeError('Evaluator unexpectedly present')
        if not getattr(adapter, 'is_test_authority', False):
            raise RuntimeError('Adapter is not marked test authority')
        if getattr(ledger, '_sink_path', None) is not None:
            raise RuntimeError('Ledger sink path unexpectedly present')
        # Do not reflect on, serialize or access the lazy authority proxy.
        # Do not log ephemeral adapter secrets.
    elif mode=='gate3':
        from backend.automl.v6.bounded_improvement_controller import (
            VixanaBudgetedImprovementController, SearchBudget,
            SimulatedTrialAuthorityAdapter, ControllerState,
            InvalidStateTransitionError, FitBudgetExhaustedError,
            ProtectedPartitionAccessError,
        )
        from backend.automl.v6.contracts import TaskType, MetricDirection
        from backend.automl.v6.decision_trace import DecisionLedger
        from backend.automl.v6.metric_registry import METRIC_VERSION, TIE_POLICY_LEXICAL_ASCENDING

        budget = SearchBudget(
            max_rounds=1, candidate_budget_max=0, fit_budget_max=0,
            patience_max=0, patience_current=0, epsilon_min=0.001,
            branching_factor_max=0, deadline_seconds=10.0, start_time=0.0,
        )
        ledger = DecisionLedger(
            ledger_id='r30-proposed-gate3', sink_path=None,
            live_emitter=None, auto_resume=False,
        )
        adapter = SimulatedTrialAuthorityAdapter(
            step_id='R30_PROPOSED_NONFITTING',
            scope='BOUNDED_CONTROLLER_SIMULATED_TRIAL_ONLY',
            supervisor_master_key=None, enforce_master_key=False, supervisor_factory=None,
        )
        controller = VixanaBudgetedImprovementController(
            dataset_id='r30-synthetic-only', task_type=TaskType.REGRESSION,
            primary_metric='rmse', metric_direction=MetricDirection.MINIMIZE,
            num_folds=1, is_temporal=False, budget=budget,
            authority_adapter=adapter, decision_ledger=ledger,
            simulated_evaluator=None, empirical_evaluator=None, evaluator=None,
            protected_test_ids=(99,), execution_mode='SIMULATED_NON_FITTING',
            step_id='R30_PROPOSED_NONFITTING', fixture_id='r30-synthetic-only',
            content_commitment='a'*64, split_digest='b'*64, environment_digest='c'*64,
            expected_development_row_ids=(0, 1),
            expected_split_commitment={0: {'train_row_ids': (0,), 'val_row_ids': (1,)}},
            authoritative_targets={0: 0.0, 1: 2.0}, group_assignments=None,
            metric_version=METRIC_VERSION, tie_policy=TIE_POLICY_LEXICAL_ASCENDING,
        )

        if controller.current_state != ControllerState.CONTROLLER_INITIALIZING:
            raise RuntimeError(f'Unexpected controller initial state: {controller.current_state}')
        if len(ledger.events) != 0:
            raise RuntimeError(f'Unexpected initial ledger events: {len(ledger.events)}')

        # 1. Invalid simulated-token refusal:
        for bad_token in ('', 'invalid_token_string', {'not': 'a_token'}):
            if adapter.verify_token(bad_token) is not False:
                raise RuntimeError(f'Simulated authority adapter accepted invalid token: {bad_token!r}')

        # 2. Zero-fit budget reservation refusal:
        try:
            budget.reserve_fits(1)
        except FitBudgetExhaustedError:
            pass
        else:
            raise RuntimeError('SearchBudget failed to refuse fit reservation with zero budget')

        # 3. Protected test-row refusal:
        try:
            controller.query_row_for_evaluation(99)
        except ProtectedPartitionAccessError:
            pass
        else:
            raise RuntimeError('Controller failed to refuse access to protected test row')

        # 4. Real controller.initialize() transition:
        controller.initialize()
        if controller.current_state != ControllerState.INITIAL_FRONTIER_PROPOSING:
            raise RuntimeError(f'Controller state after initialize() was {controller.current_state}, expected INITIAL_FRONTIER_PROPOSING')
        if len(ledger.events) != 2:
            raise RuntimeError(f'Expected 2 ledger events after initialize(), got {len(ledger.events)}')
        if ledger.events[0].topic != 'DATASET_INTAKE' or ledger.events[1].topic != 'STATE_TRANSITION':
            raise RuntimeError(f'Unexpected ledger event topics after initialize: {[e.topic for e in ledger.events]}')

        # 5. Repeated initialize() refusal:
        try:
            controller.initialize()
        except InvalidStateTransitionError:
            pass
        else:
            raise RuntimeError('Controller permitted repeated initialize() call')

        # 6. Explicit pre-proposal halt:
        controller.transition_to(ControllerState.CONTROLLER_HALTED_ERROR, "Explicit pre-proposal halt")
        if controller.current_state != ControllerState.CONTROLLER_HALTED_ERROR:
            raise RuntimeError(f'Controller state after halt was {controller.current_state}, expected CONTROLLER_HALTED_ERROR')
        if len(ledger.events) != 3:
            raise RuntimeError(f'Expected 3 ledger events after halt, got {len(ledger.events)}')
        if ledger.events[2].topic != 'STATE_TRANSITION':
            raise RuntimeError(f'Unexpected third ledger event topic: {ledger.events[2].topic}')

        # 7. In-memory decision-ledger integrity verification:
        topics = [e.topic for e in ledger.events]
        if topics != ['DATASET_INTAKE', 'STATE_TRANSITION', 'STATE_TRANSITION']:
            raise RuntimeError(f'Unexpected ledger event topic sequence: {topics}')
        if not ledger.verify_integrity():
            raise RuntimeError('Ledger integrity verification failed')
        if not getattr(ledger, 'merkle_root', None):
            raise RuntimeError('Ledger merkle root is missing')

        # 8. Zero-fit budget conservation verification:
        budget.verify_conservation()
        if budget.attempted_physical_fits_count != 0:
            raise RuntimeError(f'Unexpected attempted fits: {budget.attempted_physical_fits_count}')
        if budget.reserved_fits_count != 0:
            raise RuntimeError(f'Unexpected reserved fits: {budget.reserved_fits_count}')
        if budget.physical_fits_count != 0:
            raise RuntimeError(f'Unexpected physical fits count: {budget.physical_fits_count}')

        # Additional invariants check:
        if len(controller.rounds) != 0:
            raise RuntimeError(f'Unexpected rounds: {len(controller.rounds)}')
        if len(controller.historical_evaluations) != 0:
            raise RuntimeError(f'Unexpected historical evaluations: {len(controller.historical_evaluations)}')
        if getattr(controller, '_active_evaluator', None) is not None or getattr(controller, '_empirical_evaluator', None) is not None or getattr(controller, '_simulated_evaluator', None) is not None:
            raise RuntimeError('Evaluator unexpectedly present')
        if not getattr(adapter, 'is_test_authority', False):
            raise RuntimeError('Adapter is not marked test authority')
        if getattr(ledger, '_sink_path', None) is not None:
            raise RuntimeError('Ledger sink path unexpectedly present')
        # Do not reflect on, serialize or access the lazy authority proxy.
        # Do not log ephemeral adapter secrets.
    else:raise RuntimeError('unknown fixed mode')
    actual=sorted(name for name in sys.modules if name.startswith('backend.automl.v6'))
    if (mode in ('gate1', 'gate2', 'gate3') and set(actual)!=allowed) or (mode not in ('gate1', 'gate2', 'gate3') and actual):
        raise RuntimeError('observed engine import scope mismatch')
    after=hashes(manifest['source_files'])
    if after!=before:raise RuntimeError('source changed')
    scope='non-fitting behavior only' if mode=='gate3' else ('constructor only' if mode=='gate2' else ('import only' if mode=='gate1' else 'inert synthetic'))
    payload=dict(status='PASS',mode=mode,engine_modules=actual,source_before=before,source_after=after,
                 python_audit_open_paths=opens,python_audit_counts=audit_counts,
                 limit='Python audit is not complete native syscall tracing',execution_scope=scope)
    if mode=='gate3':
        payload.update(ledger_events_count=len(ledger.events),final_state=controller.current_state.value,topics=topics)
    emit(payload)

if __name__=='__main__':main()
