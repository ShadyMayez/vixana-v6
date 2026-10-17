"""Third-party native ABI and synthetic policy probe; no VIXANA import."""

from __future__ import annotations

import ctypes
import errno
import json
import os
from pathlib import Path
import platform
import socket
import subprocess
import sys


def main() -> dict[str, object]:
    if sys.version_info[:2] != (3, 12) or platform.machine() != "x86_64":
        raise RuntimeError("unqualified Python or architecture")
    from seccomp_exec_guard import install_exec_guard
    install_exec_guard()
    import cffi
    import cryptography
    import numpy as np
    import pandas as pd
    import pyarrow as pa
    import scipy
    import sklearn
    if round(float(np.linalg.det(np.array([[1., 2.], [3., 4.]]))), 8) != -2.0:
        raise RuntimeError("NumPy ABI calculation failed")
    if len(pa.array([1, 2])) != 2 or pd.Series([1, 2]).sum() != 3:
        raise RuntimeError("Arrow/Pandas ABI calculation failed")
    try:
        subprocess.run(["/bin/true"], check=True)
        execve_denied = False
    except PermissionError as exc:
        execve_denied = exc.errno == errno.EPERM
    libc = ctypes.CDLL(None, use_errno=True)
    ctypes.set_errno(0)
    execveat_result = libc.syscall(322, -1, ctypes.c_char_p(b""), 0, 0, 0)
    execveat_denied = execveat_result == -1 and ctypes.get_errno() == errno.EPERM
    try:
        Path("/opt/vixana/source-create-probe").write_text("x")
        source_denied = False
    except OSError as exc:
        source_denied = exc.errno in (errno.EROFS, errno.EACCES)
    try:
        socket.create_connection(("1.1.1.1", 80), timeout=1)
        network_denied = False
    except OSError as exc:
        network_denied = exc.errno in (errno.ENETUNREACH, errno.EPERM, errno.EHOSTUNREACH)
    output = Path("/tmp/r21-output/probe.txt")
    output.write_text("synthetic-only\n")
    return {"python": sys.version.split()[0], "architecture": platform.machine(),
            "versions": {"numpy": np.__version__, "scipy": scipy.__version__,
                         "sklearn": sklearn.__version__, "pandas": pd.__version__,
                         "pyarrow": pa.__version__, "cryptography": cryptography.__version__,
                         "cffi": cffi.__version__},
            "execve_denied": execve_denied, "execveat_denied": execveat_denied,
            "source_write_denied": source_denied, "network_denied": network_denied,
            "output_written": output.read_text() == "synthetic-only\n",
            "vixana_imports": 0, "fits": 0, "tokens": 0}


if __name__ == "__main__":
    result = main()
    print(json.dumps(result, sort_keys=True, indent=2))
    if not all(result[key] for key in ("execve_denied", "execveat_denied",
                                       "source_write_denied", "network_denied", "output_written")):
        raise SystemExit(1)
