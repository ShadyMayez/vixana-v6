"""Bounded offline terminal/cancellation diagnostics, never host admission.

Adapt REC-2293's incomplete/OOM precedence and minimum fold/run deadline.
All observations are caller supplied; no signature, kernel or peer is verified.
"""
from __future__ import annotations

from dataclasses import dataclass, asdict
import re
from typing import Any


class TerminalRefused(ValueError):
    """Malformed or substituted diagnostic inputs."""


def _hex(value, size):
    return type(value) is str and re.fullmatch('[0-9a-f]{' + str(size) + '}', value) is not None


def _positive(value):
    return type(value) is int and 0 < value <= 2**53 - 1


@dataclass(frozen=True)
class TerminalWindow:
    run_started_ns: int
    armed_ns: int
    run_deadline_ns: int

    def __post_init__(self):
        if (not all(_positive(x) for x in (self.run_started_ns, self.armed_ns, self.run_deadline_ns))
                or self.run_deadline_ns != self.run_started_ns + 210_000_000_000
                or not self.run_started_ns <= self.armed_ns < self.run_deadline_ns
                or self.armed_ns + 60_000_000_000 > 2**53 - 1):
            raise TerminalRefused('Invalid independently expected run/fold window')

    @property
    def fold_deadline_ns(self):
        return self.armed_ns + 60_000_000_000

    @property
    def effective_deadline_ns(self):
        return min(self.fold_deadline_ns, self.run_deadline_ns)


@dataclass(frozen=True)
class AttemptIdentity:
    run_id: str
    candidate_id: str
    fold_idx: int
    task: str
    request_sha256: str
    source_sha256: str
    dependency_sha256: str
    authorization_sha256: str
    launch_id: str
    boot_id: str

    def __post_init__(self):
        if any(not _hex(getattr(self, name), 32) or getattr(self, name) == '0'*32
               for name in ('run_id', 'launch_id', 'boot_id')):
            raise TerminalRefused('Invalid attempt/boot/invocation identity')
        if any(not _hex(getattr(self, name), 64) for name in
               ('request_sha256', 'source_sha256', 'dependency_sha256', 'authorization_sha256')):
            raise TerminalRefused('Invalid expected byte identity')
        if (type(self.candidate_id) is not str or not re.fullmatch('[A-Za-z0-9_-]{1,128}', self.candidate_id)
                or type(self.fold_idx) is not int or self.fold_idx not in (0, 1, 2)
                or type(self.task) is not str or self.task not in ('classification', 'regression')):
            raise TerminalRefused('Invalid candidate/fold/task')

    def binding(self):
        return asdict(self)


@dataclass(frozen=True)
class CancellationExpectation:
    nonce: str
    cancel_request_sha256: str
    requested_ns: int

    def __post_init__(self):
        if (not _hex(self.nonce, 32) or not _hex(self.cancel_request_sha256, 64)
                or not _positive(self.requested_ns)):
            raise TerminalRefused('Invalid independent cancellation expectation')


def _record(value: Any, binding: dict, extra: set[str]):
    if type(value) is not dict or set(value) != set(binding) | extra:
        raise TerminalRefused('Missing or unknown terminal/cancellation fields')
    if any(type(value[key]) is not type(item) or value[key] != item for key, item in binding.items()):
        raise TerminalRefused('Attempt identity substitution')


def classify_terminal_evidence(*, expected: AttemptIdentity, window: TerminalWindow,
                               terminal: dict[str, Any], cancellation: dict[str, Any] | None = None,
                               expected_cancellation: CancellationExpectation | None = None):
    """Classify explicit observations, preserving failure and no-retry outcomes.

    Missing telemetry is represented by null counters or an unknown terminal
    result, not omitted fields. A cancellation request never proves cancellation.
    A complete success result is terminal consistency only, with no predictions
    checked and no authenticity, retry, scientific or execution authority.
    """
    if type(expected) is not AttemptIdentity or type(window) is not TerminalWindow:
        raise TerminalRefused('Independent attempt identity and time window required')
    binding = expected.binding()
    _record(terminal, binding, {'schema_version', 'kind', 'result', 'exit_code', 'worker_oom',
            'aggregate_oom', 'descendants', 'armed_ns', 'deadline_ns', 'observed_ns'})
    if (terminal['schema_version'] != 'vixana.offline.terminal/1' or terminal['kind'] != 'terminal'
            or type(terminal['result']) is not str or terminal['result'] not in
            ('success', 'exit-code', 'signal', 'timeout', 'cancelled', 'oom-kill', 'unknown')):
        raise TerminalRefused('Unknown terminal schema, kind or result')
    if (type(terminal['armed_ns']) is not int or type(terminal['deadline_ns']) is not int
            or terminal['armed_ns'] != window.armed_ns or terminal['deadline_ns'] != window.effective_deadline_ns
            or not _positive(terminal['observed_ns']) or terminal['observed_ns'] < window.armed_ns):
        raise TerminalRefused('Terminal time substitution or malformed observation')
    counters = ('exit_code', 'worker_oom', 'aggregate_oom', 'descendants')
    if any(terminal[key] is not None and (type(terminal[key]) is not int
           or not 0 <= terminal[key] <= 2**53 - 1) for key in counters):
        raise TerminalRefused('Malformed terminal counter')
    if (cancellation is None) != (expected_cancellation is None):
        raise TerminalRefused('Cancellation receipt requires independent expectation and conversely')
    if cancellation is not None:
        if type(expected_cancellation) is not CancellationExpectation:
            raise TerminalRefused('Independent cancellation expectation required')
        cancel_binding = {**binding, **asdict(expected_cancellation)}
        _record(cancellation, cancel_binding, {'schema_version', 'kind', 'status'})
        if (cancellation['schema_version'] != 'vixana.offline.cancellation/1'
                or cancellation['kind'] != 'cancellation' or cancellation['status'] != 'REQUEST_RECORDED'
                or not window.armed_ns <= expected_cancellation.requested_ns <= terminal['observed_ns']):
            raise TerminalRefused('Invalid cancellation receipt or order')
    result = terminal['result']
    if result == 'cancelled' and cancellation is None:
        raise TerminalRefused('Cancellation outcome lacks independently bound request receipt')
    # As in REC-2293, an affirmative OOM observation outranks missing telemetry.
    if (terminal['aggregate_oom'] or 0) > 0:
        outcome = 'AGGREGATE_OOM_NO_RETRY'
    elif (terminal['worker_oom'] or 0) > 0 or result == 'oom-kill':
        outcome = 'WORKER_OOM_NO_RETRY'
    elif any(terminal[key] is None for key in counters) or result == 'unknown':
        outcome = 'UNCERTAIN_INCOMPLETE_NO_RETRY'
    elif terminal['descendants'] != 0:
        outcome = 'FAILED_OR_CONFLICTED_NO_RETRY'
    elif result == 'cancelled':
        outcome = 'CANCELLED_REPORTED_NO_RETRY'
    elif terminal['observed_ns'] > window.effective_deadline_ns:
        outcome = 'DEADLINE_EXCEEDED_NO_RETRY'
    elif result == 'timeout':
        outcome = 'FAILED_OR_CONFLICTED_NO_RETRY'
    elif result == 'success' and terminal['exit_code'] == 0:
        outcome = 'SUCCESS_TERMINAL_CONSISTENT'
    else:
        outcome = 'FAILED_OR_CONFLICTED_NO_RETRY'
    return {'schema_version': 'vixana.offline.terminal-diagnostic/1', **binding,
            'outcome': outcome, 'effective_deadline_ns': window.effective_deadline_ns,
            'shortened_deadline': window.effective_deadline_ns < window.fold_deadline_ns,
            'cancellation_requested': cancellation is not None, 'retry_authorized': False,
            'authenticated': False, 'execution_authorized': False, 'science_accepted': False}
