"""Explicit, inactive deployment entry point for the local-policy candidate.

This module is not a fallback for the historical Ed25519 service.  It reads
the fixed deployment configuration, converts it to the explicit local mode,
loads the fixed root-owned authorization record and ledger, and accepts one
systemd-owned AF_UNIX listener only when every identity matches.
"""
from __future__ import annotations

import argparse
import os
from pathlib import Path
import socket
from typing import Any

from .stage2_broker_service import LocalBrokerService
from .stage2_broker_adapter import InertDispatchRecorder
from .stage2_deployment import load_deployment_config, run_live_preflight
from .stage2_journal import ProtectedBrokerJournal
from .stage2_local_authorization import (
    LOCAL_AUTHORIZATION_MODE, LOCAL_AUTHORIZATION_ROOT, LOCAL_LEDGER_ROOT,
    LOCAL_SOCKET_PATH, LocalAuthorizationLedger, LocalBrokerConfig,
    load_root_local_authorization,
)


CONFIG_PATH = Path("/etc/vixana-stage2/broker.json")


def _adopt_listener() -> socket.socket:
    expected = {
        "LISTEN_PID": str(os.getpid()),
        "LISTEN_FDS": "1",
        "LISTEN_FDNAMES": "stage2-local-broker",
    }
    if any(os.environ.get(name) != value for name, value in expected.items()):
        raise PermissionError("local candidate requires exact systemd socket activation")
    listener = socket.fromfd(3, socket.AF_UNIX, socket.SOCK_STREAM)
    try:
        if (listener.family != socket.AF_UNIX
                or listener.type & socket.SOCK_STREAM != socket.SOCK_STREAM
                or listener.getsockname() != str(LOCAL_SOCKET_PATH)
                or listener.getsockopt(socket.SOL_SOCKET, socket.SO_ACCEPTCONN) != 1):
            raise PermissionError("local candidate listener identity mismatch")
        return listener
    except BaseException:
        listener.close()
        raise


def run_once() -> dict[str, Any]:
    deployment = load_deployment_config(CONFIG_PATH)
    if deployment.supervisor_public_key_hex is not None:
        raise PermissionError("local candidate cannot carry the historical public key")
    preflight = run_live_preflight(
        deployment, service_unit=None, socket_unit=None,
        authorized=True, local_candidate=True)
    if preflight["status"] != "PASS":
        raise PermissionError("local candidate installed-byte preflight refused activation")
    policy = deployment.local_policy()
    authorization = load_root_local_authorization()
    ledger = LocalAuthorizationLedger.open_production(authorization)
    try:
        config = LocalBrokerConfig(
            policy=policy, authorization=authorization,
            socket_path=LOCAL_SOCKET_PATH,
            activation_enabled=deployment.activation_enabled)
        config.validate()
        with ProtectedBrokerJournal(policy) as journal:
            service = LocalBrokerService(
                config=config, journal=journal, ledger=ledger,
                dispatcher=InertDispatchRecorder())
            listener = _adopt_listener()
            try:
                return service.serve_listener_once(listener)
            finally:
                listener.close()
    finally:
        ledger.close()


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="vixana-stage2-local-broker")
    parser.add_argument("--activate", action="store_true")
    parser.add_argument("--systemd-socket", action="store_true")
    args = parser.parse_args(argv)
    if args.activate is not True or args.systemd_socket is not True:
        return 3
    try:
        run_once()
        return 0
    except (OSError, PermissionError, TypeError, ValueError):
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
