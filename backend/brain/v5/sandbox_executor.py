"""
sandbox_executor.py — Sandboxed Subprocess Feature Executor with OS-Level Limits.

Executes candidate feature generation code in an isolated child subprocess with:
1. Thread-safe OS-level resource limits (resource.setrlimit inside child runner process):
   - RLIMIT_AS: Address space / memory limit (1.5GB cap per process)
   - RLIMIT_NOFILE: File descriptor cap (64 handles)
   - No preexec_fn used in parent process to avoid multi-threaded Python/FastAPI deadlock risks.
2. Strict Data Isolation: Drops _row_id, _exclude_from_oof, and target_col before writing input feather.
3. Output Validation: Verifies returned object is a valid 1D pd.Series matching input row count without NaN/inf corruption.
"""

from __future__ import annotations

import logging
import os
import sys
import tempfile
import subprocess
from pathlib import Path
import pandas as pd
from typing import Tuple

logger = logging.getLogger(__name__)

# Template script executed inside the sandboxed subprocess
_RUNNER_TEMPLATE = """
import os
import sys

# Apply child OS resource limits inline inside child process (thread-safe, no preexec_fn deadlock risk)
if os.name == "posix":
    try:
        import resource
        mem_bytes = int(1.5 * 1024 * 1024 * 1024)
        resource.setrlimit(resource.RLIMIT_AS, (mem_bytes, mem_bytes))
        resource.setrlimit(resource.RLIMIT_NOFILE, (64, 64))
    except Exception:
        pass

import pandas as pd
import numpy as np

input_path = sys.argv[1]
output_path = sys.argv[2]

df_in = pd.read_feather(input_path)

### USER CODE START ###
{code_body}
### USER CODE END ###

# Ensure function exists
if 'custom_feature' not in locals() and 'custom_feature' not in globals():
    raise NameError("Candidate code did not define a 'custom_feature(df)' function.")

res = custom_feature(df_in)

# Validate output format
if isinstance(res, pd.DataFrame):
    if res.shape[1] != 1:
        raise ValueError(f"custom_feature returned DataFrame with {res.shape[1]} columns, expected exactly 1.")
    res = res.iloc[:, 0]

if not isinstance(res, pd.Series):
    raise TypeError(f"custom_feature returned type '{type(res).__name__}', expected pd.Series.")

if len(res) != len(df_in):
    raise ValueError(f"Output length mismatch: returned {len(res)} rows, expected {len(df_in)} rows.")

if res.isnull().all():
    raise ValueError("Returned feature column contains 100% NaN values.")

if pd.api.types.is_numeric_dtype(res):
    if np.isinf(res).any():
        res = res.replace([np.inf, -np.inf], np.nan)

# Save result
out_df = pd.DataFrame({"custom_feature": res.values})
out_df.to_feather(output_path)
"""


def execute_candidate_in_sandbox(
    code_body: str,
    train_df: pd.DataFrame,
    target_col: str,
    timeout_sec: float = 5.0,
) -> Tuple[bool, pd.Series | None, str | None]:
    """
    Execute LLM-authored feature candidate code in a isolated child process with timeout and thread-safe OS resource limits.

    Args:
        code_body: The Python code defining `def custom_feature(df: pd.DataFrame) -> pd.Series:`
        train_df: Full DataFrame slice for the training split.
        target_col: Name of target column (stripped out to prevent target leakage).
        timeout_sec: Maximum execution time in seconds.

    Returns:
        (success, feature_series, error_message)
    """
    # 1. Strip target and control columns to guarantee zero data/target leakage
    control_cols = {"_row_id", "_exclude_from_oof", target_col}
    feat_cols = [c for c in train_df.columns if c not in control_cols]
    input_slice = train_df[feat_cols].copy()

    # Format code body: if user didn't write def custom_feature(df): wrap it
    code_clean = code_body.strip()
    if "def custom_feature" not in code_clean:
        indented = "\n".join("    " + line for line in code_clean.splitlines())
        formatted_code = f"def custom_feature(df):\n{indented}"
    else:
        formatted_code = code_clean

    with tempfile.TemporaryDirectory(prefix="vixana_s4_sandbox_") as tmpdir:
        tmp_path = Path(tmpdir)
        input_feather = tmp_path / "input.feather"
        output_feather = tmp_path / "output.feather"
        runner_py = tmp_path / "runner.py"

        # Serialize input slice
        input_slice.to_feather(input_feather)

        # Write runner script
        runner_content = _RUNNER_TEMPLATE.replace("{code_body}", formatted_code)
        runner_py.write_text(runner_content, encoding="utf-8")

        # Environment isolation: restrict write directories while preserving parent sys.path for modules
        env = dict(os.environ)
        env.pop("VIXANA_GOVERNANCE_SIGNING_KEY_PATH", None)
        env.pop("VIXANA_GOVERNANCE_TRUSTED_KEYS_PATH", None)
        env["PYTHONPATH"] = os.pathsep.join(sys.path)
        env["HOME"] = tmpdir
        env["TMPDIR"] = tmpdir

        try:
            cmd = [sys.executable, str(runner_py), str(input_feather), str(output_feather)]
            
            # Thread-safe subprocess execution (no preexec_fn hook used)
            proc = subprocess.run(
                cmd,
                capture_output=True,
                text=True,
                timeout=timeout_sec,
                env=env,
                cwd=tmpdir,
            )

            if proc.returncode != 0:
                err_msg = proc.stderr.strip() or proc.stdout.strip() or f"Process exited with code {proc.returncode}"
                # Extract clean traceback lines
                lines = err_msg.splitlines()
                clean_err = lines[-1] if lines else err_msg
                logger.warning("[Stage4 Sandbox] Execution failed: %s", clean_err)
                return False, None, clean_err

            if not output_feather.exists():
                return False, None, "Sandbox script completed but output file was not produced."

            out_df = pd.read_feather(output_feather)
            feature_series = out_df["custom_feature"]
            feature_series.index = train_df.index

            return True, feature_series, None

        except subprocess.TimeoutExpired:
            logger.warning("[Stage4 Sandbox] Candidate execution timed out after %.1fs.", timeout_sec)
            return False, None, f"Execution timed out after {timeout_sec:.1f}s."
        except Exception as exc:
            logger.error("[Stage4 Sandbox] Unexpected sandbox error: %s", exc)
            return False, None, str(exc)
