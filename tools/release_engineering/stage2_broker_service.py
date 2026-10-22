"""Inactive Linux service entry point for the existing Stage 2 broker adapter.

The checked-in systemd rendering omits ``--activate``.  Protected binding is
reachable only with complete activated configuration, a matching activation
digest, an authorized live preflight, and the existing inert dispatcher.
"""
from __future__ import annotations

import argparse
from dataclasses import dataclass
import os
from pathlib import Path
import signal
import socket
import stat
import threading
from typing import Any, Callable

from .stage2_broker_adapter import AuthenticatedBrokerAdapter, InertDispatchRecorder
from .stage2_deployment import (
    DeploymentConfig, load_deployment_config, render_systemd_service,
    render_systemd_socket, run_live_preflight,
)
from .stage2_journal import ProtectedBrokerJournal
from .stage2_protocol import Ed25519PeerVerifier
from .stage2_local_authorization import (
    LocalAuthorizationLedger, LocalAuthorizationVerifier, LocalBrokerConfig,
)


@dataclass
class BoundListener:
    """Own the listener and the verified directory handle used for cleanup."""

    listener: socket.socket
    parent_fd: int
    socket_name: str
    device: int
    inode: int

    def close(self) -> None:
        self.listener.close()
        try:
            current = os.stat(self.socket_name, dir_fd=self.parent_fd,
                              follow_symlinks=False)
            if (stat.S_ISSOCK(current.st_mode) and current.st_dev == self.device
                    and current.st_ino == self.inode):
                os.unlink(self.socket_name, dir_fd=self.parent_fd)
        except FileNotFoundError:
            pass
        finally:
            os.close(self.parent_fd)


class BrokerService:
    """Serve at most one request using already constructed exact dependencies."""

    def __init__(self, *, config: DeploymentConfig, journal: ProtectedBrokerJournal,
                 dispatcher: InertDispatchRecorder,
                 clock_ms: Callable[[], int] | None = None,
                 _disposable_socket_path: Path | None = None):
        if (type(config) is not DeploymentConfig
                or type(journal) is not ProtectedBrokerJournal
                or type(dispatcher) is not InertDispatchRecorder):
            raise TypeError('exact broker service dependencies required')
        config.require_complete()
        if config.activation_enabled is not True:
            raise PermissionError('inactive deployment cannot construct broker service')
        policy = config.policy()
        if journal.policy != policy or dispatcher.non_launching is not True:
            raise PermissionError('broker service dependency identity mismatch')
        if _disposable_socket_path is None:
            self.expected_socket_path = config.socket_path
            self.disposable = False
        else:
            path = Path(_disposable_socket_path)
            if not path.is_absolute() or '..' in path.parts:
                raise PermissionError('invalid disposable service socket path')
            self.expected_socket_path = path
            self.disposable = True
        self.config = config
        self.adapter = AuthenticatedBrokerAdapter(
            policy=policy,
            verifier=Ed25519PeerVerifier(config.supervisor_public_key_hex),
            journal=journal, dispatcher=dispatcher, clock_ms=clock_ms)

    @classmethod
    def for_disposable_test(cls, *, config: DeploymentConfig,
                            journal: ProtectedBrokerJournal,
                            dispatcher: InertDispatchRecorder,
                            socket_path: Path,
                            clock_ms: Callable[[], int] | None = None) -> 'BrokerService':
        return cls(config=config, journal=journal, dispatcher=dispatcher,
                   clock_ms=clock_ms, _disposable_socket_path=socket_path)

    def serve_listener_once(self, listener: socket.socket,
                            *, stop_event: threading.Event | None = None) -> dict[str, Any]:
        if (not isinstance(listener, socket.socket) or listener.family != socket.AF_UNIX
                or listener.type & socket.SOCK_STREAM != socket.SOCK_STREAM
                or listener.getsockname() != str(self.expected_socket_path)):
            raise PermissionError('broker listener differs from configured AF_UNIX socket')
        stop = threading.Event() if stop_event is None else stop_event
        if not isinstance(stop, threading.Event):
            raise TypeError('threading.Event shutdown control required')
        listener.settimeout(0.25)
        while not stop.is_set():
            try:
                peer, _address = listener.accept()
            except socket.timeout:
                continue
            with peer:
                return self.adapter.handle_connection(peer)
        return {
            'status': 'CONTROLLED_SHUTDOWN_NO_REQUEST', 'authenticated': False,
            'execution_authorized': False, 'worker_launched': False,
            'science_accepted': False,
        }


class LocalBrokerService:
    """Candidate service wiring for root-policy local authorization.

    The service is intentionally separate from ``BrokerService`` so the
    historical Ed25519 deployment path and its configuration remain available
    for audit.  It still uses the same protected journal and inert dispatcher.
    """

    def __init__(self, *, config: LocalBrokerConfig,
                 journal: ProtectedBrokerJournal,
                 ledger: LocalAuthorizationLedger,
                 dispatcher: InertDispatchRecorder,
                 clock_ms: Callable[[], int] | None = None):
        if (type(config) is not LocalBrokerConfig
                or type(journal) is not ProtectedBrokerJournal
                or type(ledger) is not LocalAuthorizationLedger
                or type(dispatcher) is not InertDispatchRecorder):
            raise TypeError('exact local broker service dependencies required')
        config.validate()
        if config.activation_enabled is not True:
            raise PermissionError('local broker service requires an explicitly activated candidate config')
        if journal.policy != config.policy or ledger.authorization != config.authorization:
            raise PermissionError('local broker service dependency identity mismatch')
        self.config = config
        self.expected_socket_path = config.socket_path
        self.adapter = AuthenticatedBrokerAdapter(
            policy=config.policy,
            verifier=LocalAuthorizationVerifier(config.authorization, ledger),
            journal=journal, dispatcher=dispatcher, clock_ms=clock_ms)

    def serve_listener_once(self, listener: socket.socket) -> dict[str, Any]:
        if (not isinstance(listener, socket.socket) or listener.family != socket.AF_UNIX
                or listener.type & socket.SOCK_STREAM != socket.SOCK_STREAM
                or listener.getsockname() != str(self.expected_socket_path)):
            raise PermissionError('local broker listener differs from configured socket')
        return self.adapter.serve_one(listener)


def bind_protected_listener(config: DeploymentConfig) -> BoundListener:
    """Bind the approved production socket; never creates its parent directory."""
    config.require_complete()
    if config.activation_enabled is not True:
        raise PermissionError('inactive deployment cannot bind broker socket')
    if os.geteuid() != config.broker_uid or os.getegid() != config.broker_gid:
        raise PermissionError('broker process identity differs from approved configuration')
    parent = config.socket_path.parent
    parent_fd = os.open(parent, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        info = os.fstat(parent_fd)
        if (not stat.S_ISDIR(info.st_mode) or info.st_uid != 0
                or info.st_gid != config.socket_gid or stat.S_IMODE(info.st_mode) != 0o750):
            raise PermissionError('broker socket parent ownership or mode invalid')
        try:
            os.stat(config.socket_path.name, dir_fd=parent_fd, follow_symlinks=False)
        except FileNotFoundError:
            pass
        else:
            raise PermissionError('broker socket path already exists')
    except BaseException:
        os.close(parent_fd)
        raise
    listener = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    created_identity = None
    try:
        listener.bind(str(config.socket_path))
        created = os.stat(config.socket_path.name, dir_fd=parent_fd,
                          follow_symlinks=False)
        if not stat.S_ISSOCK(created.st_mode):
            raise PermissionError('bound broker path is not a socket')
        created_identity = (created.st_dev, created.st_ino)
        os.chown(config.socket_path.name, config.broker_uid, config.socket_gid,
                 dir_fd=parent_fd, follow_symlinks=False)
        os.chmod(config.socket_path.name, 0o660, dir_fd=parent_fd,
                 follow_symlinks=False)
        bound = os.stat(config.socket_path.name, dir_fd=parent_fd,
                        follow_symlinks=False)
        if (not stat.S_ISSOCK(bound.st_mode) or bound.st_uid != config.broker_uid
                or bound.st_gid != config.socket_gid or stat.S_IMODE(bound.st_mode) != 0o660):
            raise PermissionError('bound broker socket metadata mismatch')
        listener.listen(1)
        return BoundListener(listener, parent_fd, config.socket_path.name,
                             bound.st_dev, bound.st_ino)
    except BaseException:
        listener.close()
        try:
            bound = os.stat(config.socket_path.name, dir_fd=parent_fd,
                            follow_symlinks=False)
            if (created_identity is not None and stat.S_ISSOCK(bound.st_mode)
                    and (bound.st_dev, bound.st_ino) == created_identity):
                os.unlink(config.socket_path.name, dir_fd=parent_fd)
        except (FileNotFoundError, OSError):
            pass
        os.close(parent_fd)
        raise


def adopt_systemd_listener(config: DeploymentConfig) -> socket.socket:
    """Adopt exactly one systemd-owned AF_UNIX listener from descriptor 3."""
    return _adopt_systemd_listener(
        config, expected_path=config.socket_path, descriptor=3,
        environment=dict(os.environ), enforce_metadata=True)


def adopt_systemd_listener_for_disposable_test(
        config: DeploymentConfig, *, socket_path: Path, descriptor: int,
        environment: dict[str, str]) -> socket.socket:
    """Exercise socket activation without using the protected runtime path."""
    return _adopt_systemd_listener(
        config, expected_path=Path(socket_path), descriptor=descriptor,
        environment=environment, enforce_metadata=False)


def _adopt_systemd_listener(
        config: DeploymentConfig, *, expected_path: Path, descriptor: int,
        environment: dict[str, str], enforce_metadata: bool) -> socket.socket:
    config.require_complete()
    if config.activation_enabled is not True:
        raise PermissionError('inactive deployment cannot adopt broker socket')
    expected = {
        'LISTEN_PID': str(os.getpid()), 'LISTEN_FDS': '1',
        'LISTEN_FDNAMES': 'stage2-broker',
    }
    if (type(environment) is not dict
            or any(environment.get(name) != value for name, value in expected.items())
            or type(descriptor) is not int or descriptor < 0):
        raise PermissionError('exact systemd socket-activation identity required')
    adopted = socket.fromfd(descriptor, socket.AF_UNIX, socket.SOCK_STREAM)
    try:
        if (adopted.family != socket.AF_UNIX
                or adopted.type & socket.SOCK_STREAM != socket.SOCK_STREAM
                or adopted.getsockname() != str(expected_path)
                or adopted.getsockopt(socket.SOL_SOCKET, socket.SO_ACCEPTCONN) != 1):
            raise PermissionError('systemd listener differs from configured AF_UNIX socket')
        if enforce_metadata:
            info = expected_path.lstat()
            if (not stat.S_ISSOCK(info.st_mode) or info.st_uid != config.broker_uid
                    or info.st_gid != config.socket_gid
                    or stat.S_IMODE(info.st_mode) != 0o660):
                raise PermissionError('systemd broker socket metadata mismatch')
        return adopted
    except BaseException:
        adopted.close()
        raise


def run_protected_service(config: DeploymentConfig, *, activation_digest: str,
                          systemd_socket: bool = False) -> dict[str, Any]:
    """Run one inert-dispatch request after explicit protected preflight."""
    config.require_complete()
    if (config.activation_enabled is not True
            or type(activation_digest) is not str
            or activation_digest != config.activation_digest):
        raise PermissionError('exact activated deployment digest required')
    unit = render_systemd_service(config, active=True)
    socket_unit = render_systemd_socket(config, active=True)
    preflight = run_live_preflight(
        config, service_unit=unit, socket_unit=socket_unit, authorized=True)
    if preflight['status'] != 'PASS':
        raise PermissionError('live deployment preflight refused service start')
    stop = threading.Event()
    previous: dict[int, Any] = {}

    def request_stop(_signum, _frame):
        stop.set()

    for signum in (signal.SIGTERM, signal.SIGINT):
        previous[signum] = signal.signal(signum, request_stop)
    bound_listener = None
    adopted_listener = None
    try:
        with ProtectedBrokerJournal(config.policy()) as journal:
            service = BrokerService(
                config=config, journal=journal, dispatcher=InertDispatchRecorder())
            if systemd_socket:
                adopted_listener = adopt_systemd_listener(config)
                listener = adopted_listener
            else:
                bound_listener = bind_protected_listener(config)
                listener = bound_listener.listener
            return service.serve_listener_once(listener, stop_event=stop)
    finally:
        if adopted_listener is not None:
            adopted_listener.close()
        if bound_listener is not None:
            bound_listener.close()
        for signum, handler in previous.items():
            signal.signal(signum, handler)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog='vixana-stage2-broker')
    parser.add_argument('--config', required=True, type=Path)
    parser.add_argument('--activate', action='store_true')
    parser.add_argument('--activation-digest')
    parser.add_argument('--systemd-socket', action='store_true')
    args = parser.parse_args(argv)
    try:
        config = load_deployment_config(args.config)
        if not args.activate:
            return 3
        run_protected_service(
            config, activation_digest=args.activation_digest,
            systemd_socket=args.systemd_socket)
        return 0
    except (OSError, PermissionError, TypeError, ValueError):
        return 2


if __name__ == '__main__':
    raise SystemExit(main())
