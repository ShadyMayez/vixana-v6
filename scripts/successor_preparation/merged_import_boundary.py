"""Fail closed when merged Science and Modeling modules resolve from different roots.

This only selects an import location. It does not requalify the Science source pin,
candidate manifests, learner worker, or runtime sandbox.
"""

from __future__ import annotations

import importlib.util
import sys
from pathlib import Path


_ROOT = Path(__file__).resolve().parents[2]
_SCIENCE_SOURCE = _ROOT / "scripts" / "successor_preparation"
_BACKEND_SOURCE = _ROOT / "backend"


def require_merged_v6_imports(caller_file: str) -> None:
    """Require normal imports to select the checkout containing this caller.

    The root is derived from this module's location, never from caller input or
    an environment variable. A competing checkout earlier on ``sys.path`` or a
    previously loaded duplicate package is rejected before Modeling imports.
    """
    caller = Path(caller_file).resolve()
    if not caller.is_relative_to(_SCIENCE_SOURCE):
        raise ImportError(f"Science module is outside the local source root: {caller}")

    expected_backend = _BACKEND_SOURCE / "__init__.py"
    expected_profile = _BACKEND_SOURCE / "automl" / "v6" / "dataset_processing_profile.py"
    if not expected_backend.is_file() or not expected_profile.is_file():
        raise ImportError("Merged V6 backend modules are missing from the local source root")

    for source_dir, expected_root in (("backend", _ROOT), ("scripts/successor_preparation", _ROOT)):
        first_root = next(
            (
                path.resolve()
                for entry in sys.path
                if (
                    (path := Path(entry or ".")).resolve().joinpath(source_dir).exists()
                    and (source_dir != "backend" or path.resolve().joinpath("backend/__init__.py").is_file())
                )
            ),
            None,
        )
        if first_root != expected_root:
            raise ImportError(f"{source_dir} would resolve outside the local source root")

    backend_spec = importlib.util.find_spec("backend")
    if backend_spec is None or backend_spec.origin is None or Path(backend_spec.origin).resolve() != expected_backend:
        raise ImportError("backend package resolves outside the local source root")

    for name, module in tuple(sys.modules.items()):
        if name == "backend" or name.startswith("backend."):
            allowed_dir = _BACKEND_SOURCE
        elif name.startswith("scripts.successor_preparation."):
            allowed_dir = _SCIENCE_SOURCE
        else:
            continue
        module_file = getattr(module, "__file__", None)
        if module_file is not None and not Path(module_file).resolve().is_relative_to(allowed_dir):
            raise ImportError(f"Previously loaded module {name} is outside the local source root")
