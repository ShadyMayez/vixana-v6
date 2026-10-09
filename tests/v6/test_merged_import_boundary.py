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


def test_merged_bridge_imports_local_backend_and_keeps_old_head_rejection():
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
        "assert not ok and 'Modeling git HEAD' in reason\n"
        "print('LOCAL_IMPORT_OK; OLD_PIN_REJECTED')\n"
    )
    assert probe.returncode == 0, probe.stderr
    assert "LOCAL_IMPORT_OK; OLD_PIN_REJECTED" in probe.stdout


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
