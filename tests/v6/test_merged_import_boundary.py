"""No-fit checks for the isolated Science/Modeling import boundary."""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path


ROOT = Path(__file__).resolve().parents[2]
ORIGINAL_SCIENCE = Path("/home/shady/Vixana-V6-science")


def _probe(code: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, "-c", code],
        cwd=ROOT,
        capture_output=True,
        text=True,
        timeout=20,
        check=False,
    )


def test_merged_bridge_imports_local_backend_and_accepts_reviewed_binding():
    probe = _probe(
        "import sys\n"
        "from pathlib import Path\n"
        "from scripts.successor_preparation.science_r5_1_execution_bridge_remediation1.bridge "
        "import ScienceR5_1GuardedExecutionBridge\n"
        "import backend.automl.v6.dataset_processing_profile as profile\n"
        "root = Path.cwd().resolve()\n"
        "assert Path(profile.__file__).resolve().is_relative_to(root)\n"
        "for name, module in sys.modules.items():\n"
        "    if name.startswith(('backend.automl.v6.', 'scripts.successor_preparation.science_r5_1_')):\n"
        "        source = getattr(module, '__file__', None)\n"
        "        assert source is None or Path(source).resolve().is_relative_to(root), name\n"
        "ok, reason, _ = ScienceR5_1GuardedExecutionBridge().verify_modeling_runtime_source_identity()\n"
        "assert ok, reason\n"
        "print('LOCAL_IMPORT_OK; REVIEWED_BINDING_ACCEPTED')\n"
    )
    assert probe.returncode == 0, probe.stderr
    assert "LOCAL_IMPORT_OK; REVIEWED_BINDING_ACCEPTED" in probe.stdout


def test_competing_science_checkout_is_rejected_before_modeling_import():
    probe = _probe(
        "import sys\n"
        f"sys.path.insert(0, {str(ORIGINAL_SCIENCE)!r})\n"
        "from scripts.successor_preparation.merged_import_boundary import require_merged_v6_imports\n"
        f"caller = {str(ROOT / 'scripts/successor_preparation/science_r5_1_execution_bridge_remediation1/bridge.py')!r}\n"
        "try:\n"
        "    require_merged_v6_imports(caller)\n"
        "except ImportError as exc:\n"
        "    assert 'outside the local source root' in str(exc)\n"
        "    print('WRONG_CHECKOUT_REJECTED')\n"
        "else:\n"
        "    raise AssertionError('competing checkout admitted')\n"
    )
    assert probe.returncode == 0, probe.stderr
    assert "WRONG_CHECKOUT_REJECTED" in probe.stdout


def test_preloaded_duplicate_backend_is_rejected():
    probe = _probe(
        "import sys\n"
        f"sys.path.insert(0, {str(ORIGINAL_SCIENCE)!r})\n"
        "import backend\n"
        "sys.path.pop(0)\n"
        "from scripts.successor_preparation.merged_import_boundary import require_merged_v6_imports\n"
        f"caller = {str(ROOT / 'scripts/successor_preparation/science_r5_1_execution_bridge_remediation1/bridge.py')!r}\n"
        "try:\n"
        "    require_merged_v6_imports(caller)\n"
        "except ImportError as exc:\n"
        "    assert 'outside the local source root' in str(exc)\n"
        "    print('DUPLICATE_BACKEND_REJECTED')\n"
        "else:\n"
        "    raise AssertionError('duplicate backend admitted')\n"
    )
    assert probe.returncode == 0, probe.stderr
    assert "DUPLICATE_BACKEND_REJECTED" in probe.stdout


def test_missing_profile_and_unsupported_import_path_fail_closed():
    probe = _probe(
        "import sys\n"
        "from pathlib import Path\n"
        "from unittest.mock import patch\n"
        "from scripts.successor_preparation.merged_import_boundary import require_merged_v6_imports\n"
        f"caller = {str(ROOT / 'scripts/successor_preparation/science_r5_1_execution_bridge_remediation1/bridge.py')!r}\n"
        "real_is_file = Path.is_file\n"
        "with patch.object(Path, 'is_file', lambda path: False if path.name == 'dataset_processing_profile.py' else real_is_file(path)):\n"
        "    try:\n"
        "        require_merged_v6_imports(caller)\n"
        "    except ImportError as exc:\n"
        "        assert 'missing' in str(exc)\n"
        "    else:\n"
        "        raise AssertionError('missing module admitted')\n"
        "sys.path = [path for path in sys.path if Path(path or '.').resolve() != Path.cwd().resolve()]\n"
        "try:\n"
        "    require_merged_v6_imports(caller)\n"
        "except ImportError as exc:\n"
        "    assert 'outside the local source root' in str(exc)\n"
        "    print('MISSING_AND_UNSUPPORTED_REJECTED')\n"
        "else:\n"
        "    raise AssertionError('unsupported import path admitted')\n"
    )
    assert probe.returncode == 0, probe.stderr
    assert "MISSING_AND_UNSUPPORTED_REJECTED" in probe.stdout


def test_selected_modeling_mainline_imports_without_fitting():
    probe = _probe(
        "from pathlib import Path\n"
        "import backend.automl.v6.v6_mainline as mainline\n"
        "assert Path(mainline.__file__).resolve().is_relative_to(Path.cwd().resolve())\n"
        "print('MODELING_MAINLINE_IMPORT_OK')\n"
    )
    assert probe.returncode == 0, probe.stderr
    assert "MODELING_MAINLINE_IMPORT_OK" in probe.stdout


def test_unreviewed_unified_head_fails_closed(monkeypatch):
    import scripts.successor_preparation.science_r5_1_execution_bridge_remediation1.bridge as bridge_module

    monkeypatch.setattr(bridge_module, "EXPECTED_MODELING_GIT_HEAD", "0" * 40)
    ok, reason, _ = bridge_module.ScienceR5_1GuardedExecutionBridge().verify_modeling_runtime_source_identity()
    assert ok is False
    assert "Modeling git HEAD" in reason


def test_changed_science_source_hash_fails_closed(monkeypatch):
    from scripts.successor_preparation.unified_repo_binding_v1 import (
        EXPECTED_SCIENCE_SOURCE_SHA256,
        verify_science_source_files,
    )

    key = "scripts/successor_preparation/science_r5_1_execution_bridge_remediation1/bridge.py"
    monkeypatch.setitem(EXPECTED_SCIENCE_SOURCE_SHA256, key, "0" * 64)
    ok, reason = verify_science_source_files()
    assert ok is False
    assert "Science source hash mismatch" in reason


def test_recovery_copy_module_swap_fails_source_binding(monkeypatch):
    import sys
    import types
    from scripts.successor_preparation.unified_repo_binding_v1 import verify_science_source_files

    name = "scripts.successor_preparation.science_r5_1_execution_bridge_remediation1.bridge"
    fake = types.ModuleType(name)
    fake.__file__ = str(ORIGINAL_SCIENCE / "scripts/successor_preparation/science_r5_1_execution_bridge_remediation1/bridge.py")
    monkeypatch.setitem(sys.modules, name, fake)
    ok, reason = verify_science_source_files()
    assert ok is False
    assert "Loaded Science module outside reviewed source" in reason


def test_modified_frozen_portfolio_bytes_fail_closed(monkeypatch):
    from scripts.successor_preparation.science_r5_1_execution_bridge_remediation1.bridge import (
        ScienceR5_1GuardedExecutionBridge,
    )

    portfolio = ROOT / (
        "artifacts/modeling_dataset_v2/phase3/phase3c/closeout_r4/"
        "DETERMINISTIC_MODELING_PORTFOLIO_CONTRACT.json"
    )
    original = Path.read_bytes
    monkeypatch.setattr(Path, "read_bytes", lambda path: b"modified" if path == portfolio else original(path))
    ok, reason, _ = ScienceR5_1GuardedExecutionBridge().verify_modeling_runtime_source_identity()
    assert ok is False
    assert "Frozen portfolio contract file hash mismatch" in reason
