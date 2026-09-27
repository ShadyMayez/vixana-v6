from __future__ import annotations

import os
import sys
from pathlib import Path

import pytest


REPO_ROOT = Path(__file__).resolve().parent.parent

if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))


@pytest.fixture(scope="session", autouse=True)
def v5_signing_environment(tmp_path_factory: pytest.TempPathFactory):
    """Supply test-only signing paths without overriding an operator's configuration."""
    directory = tmp_path_factory.mktemp("v5-governance")
    configured = {
        "VIXANA_GOVERNANCE_SIGNING_KEY_PATH": directory / "signing.key",
        "VIXANA_GOVERNANCE_TRUSTED_KEYS_PATH": directory / "trusted-keys.json",
    }
    injected: dict[str, str] = {}
    for name, path in configured.items():
        if name not in os.environ:
            value = str(path)
            os.environ[name] = value
            injected[name] = value
    # ⛔ THE TEST HARNESS IS THE OWNER IN A TEST ENVIRONMENT, AND IT PROVISIONS
    # EXPLICITLY. Mint paths no longer create a key when one is absent, so the material
    # has to exist before the first signature. Provisioning here — once, visibly, in the
    # harness — is what the removal of implicit bootstrap actually means: the authority
    # to sign is HELD by someone, rather than issued to whichever caller asked first.
    #
    # Only when WE chose the paths. If an operator's own configuration is already in the
    # environment, this must not write to it.
    if len(injected) == len(configured):
        from backend.governance.signer import provision_signing_material

        provision_signing_material()
    for name, value in injected.items():
        if os.environ.get(name) == value:
            os.environ.pop(name)


@pytest.fixture(autouse=True)
def reset_openrouter_circuit():
    """Ensure OpenRouter circuit breaker state does not leak between unit tests."""
    from backend.llm.openrouter_client import OpenRouterClient
    OpenRouterClient.reset_circuit()
    yield
    OpenRouterClient.reset_circuit()


@pytest.fixture(scope="session", autouse=True)
def execution_root_test_session_registry(tmp_path_factory: pytest.TempPathFactory):
    """Ensure pytest basetemp is registered in an active execution root registry if none configured."""
    from backend.automl.v6.physical_fit_execution_root_registry import (
        ENV_EXECUTION_ROOT_REGISTRY,
        register_execution_root,
        mark_root_active,
        mark_root_execution_finished,
    )

    existing = os.environ.get(ENV_EXECUTION_ROOT_REGISTRY)
    if existing:
        yield
        return

    basetemp = tmp_path_factory.getbasetemp()
    ledger_path = basetemp / "pytest_session_root_registry.jsonl"
    os.environ[ENV_EXECUTION_ROOT_REGISTRY] = str(ledger_path)
    rid = register_execution_root(
        ledger_path,
        basetemp,
        root_kind="PYTEST_BASETEMP",
        purpose="PYTEST_UNIT_TEST_SESSION",
        step_id="pytest_session",
    )
    mark_root_active(ledger_path, rid)
    try:
        yield
    finally:
        os.environ.pop(ENV_EXECUTION_ROOT_REGISTRY, None)
        mark_root_execution_finished(ledger_path, rid)

