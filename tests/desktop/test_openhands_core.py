import sys
from pathlib import Path

import pytest

# Add session-template container path to sys.path
session_template_dir = Path(__file__).resolve().parent.parent.parent / "vixana-desktop" / "containers" / "session-template"
sys.path.insert(0, str(session_template_dir))

pytest.importorskip(
    "openhands_engine",
    reason=(
        "missing dependency 'openhands_engine'; expected at "
        "vixana-desktop/containers/session-template/openhands_engine"
    ),
)

from openhands_engine import (
    OpenHandsSandboxRuntime,
    CmdRunAction,
    IPythonRunCellAction,
    OPENHANDS_AVAILABLE,
)


def test_openhands_engine_initialization(tmp_path):
    sandbox = OpenHandsSandboxRuntime(workspace_dir=str(tmp_path))
    assert sandbox.workspace_dir == str(tmp_path)
    assert sandbox.engine_version is not None


def test_openhands_engine_cmd_execution(tmp_path):
    sandbox = OpenHandsSandboxRuntime(workspace_dir=str(tmp_path))
    obs = sandbox.execute_cmd(CmdRunAction(command="echo 'Vixana Official OpenHands Engine Running'"))
    
    assert obs.exit_code == 0
    assert "Vixana Official OpenHands Engine Running" in obs.output
    assert len(sandbox.event_stream) == 1
    assert sandbox.event_stream[0]["engine"] == "OpenHands"


def test_openhands_engine_ipython_cell(tmp_path):
    sandbox = OpenHandsSandboxRuntime(workspace_dir=str(tmp_path))
    obs = sandbox.execute_python_cell(IPythonRunCellAction(code="val1 = 15; val2 = 30; result = val1 + val2"))
    
    assert obs.error == ""
    assert obs.result.get("result") == 45
    assert len(sandbox.event_stream) == 1
