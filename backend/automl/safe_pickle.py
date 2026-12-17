"""Check a model file before ``joblib.load`` runs it.

Loading a pickle runs whatever functions it names, so a model file someone sends you (``vixana predict --model
x.pkl``, a registry bundle that was swapped on disk) could run any command. ``check_model_file`` reads only the
file's opcodes (nothing is imported or called) and refuses it unless every global it names comes from the libraries
a Vixana model is built from, and none of them is a known way to run code. Nested pickles (a G-final handle carries
the GPU model as bytes) are checked too.

This narrows the risk; it is not a sandbox. Load only model files you or this app wrote.
"""

from __future__ import annotations

import io
import os
import pickletools
from pathlib import Path
from typing import Any, BinaryIO

# Top-level packages a Vixana (CPU V5.7.1 or GPU G-final) model is made of.
ALLOWED_ROOTS = frozenset({
    "backend", "vixana_cli", "numpy", "pandas", "sklearn", "scipy", "lightgbm", "xgboost", "catboost", "torch",
    "joblib", "collections", "functools", "datetime", "copyreg", "_codecs", "decimal", "uuid", "pathlib",
    "re", "enum", "builtins", "__builtin__", "cloudpickle", "tabicl", "tabpfn", "kumo",
    "kumo_tabular", "category_encoders", "skrub", "zoneinfo", "pytz", "dateutil",
})
# builtins a model may name (containers and plain values only: never getattr, eval, exec, open, __import__ ...)
SAFE_BUILTINS = frozenset({
    "slice", "set", "frozenset", "dict", "list", "tuple", "complex", "bytearray", "bytes", "int", "float", "str",
    "bool", "range", "object", "NotImplemented", "Ellipsis",
})
# names that run code or touch the system whatever module they are found in
DENIED_NAMES = frozenset({
    "eval", "exec", "compile", "system", "popen", "Popen", "run", "call", "check_call", "check_output", "spawn",
    "execv", "execve", "execvp", "runstring", "runcode", "load", "loads", "load_module", "import_module",
    "__import__", "getattr", "setattr", "delattr", "open", "remove", "rmtree", "unlink", "write", "urlopen",
    "fdopen", "dlopen", "CDLL", "LoadLibrary", "hub", "attrgetter", "methodcaller", "apply",
    # cloudpickle's by-value code (functions and classes rebuilt from bytecode)
    "_builtin_type", "_make_function", "_make_skeleton_class", "_make_skeleton_enum", "_make_cell",
    "_make_empty_cell", "_function_setstate", "_class_setstate", "_enum_setstate", "_make_typevar",
    "CodeType", "FunctionType",
})
# a few exact (module, name) pairs that legitimate model files need although the name is denied above
ALLOWED_EXACT = frozenset({
    ("joblib.numpy_pickle", "NumpyArrayWrapper"),
    ("torch._utils", "_rebuild_tensor_v2"),
    ("torch.serialization", "_get_layout"),
    ("lightgbm.basic", "Booster"),
})


class UnsafeModelFile(Exception):
    """The file names a function that could run code when loaded; it was not loaded."""


def pickle_globals(stream: BinaryIO) -> set[tuple[str, str]]:
    """Every ``(module, name)`` a pickle imports, from its opcodes (nothing is loaded), nested pickles included.
    A name built in a way this cannot follow comes out as ``("?", "?")`` or ``("None", ...)``, which is refused."""
    found: set[tuple[str, str]] = set()
    memo: dict[int, Any] = {}
    recent: list[Any] = []
    for op, arg, _ in pickletools.genops(stream):
        name = op.name
        if name in ("SHORT_BINBYTES", "BINBYTES", "BINBYTES8") and arg[:1] == b"\x80":  # a pickle inside (G-final)
            try:
                found |= pickle_globals(io.BytesIO(arg))
            except Exception:  # noqa: BLE001 - raw bytes that only look like a pickle
                pass
        if name in ("SHORT_BINUNICODE", "BINUNICODE", "BINUNICODE8", "UNICODE", "SHORT_BINSTRING", "BINSTRING",
                    "STRING"):
            recent.append(arg)
        elif name == "MEMOIZE":
            memo[len(memo)] = recent[-1] if recent else None
        elif name in ("PUT", "BINPUT", "LONG_BINPUT"):
            memo[arg] = recent[-1] if recent else None
        elif name in ("GET", "BINGET", "LONG_BINGET"):
            recent.append(memo.get(arg))
        elif name in ("GLOBAL", "INST"):
            module, _, attr = str(arg).partition(" ")
            found.add((module, attr))
            recent.append(None)
        elif name == "STACK_GLOBAL":
            found.add((str(recent[-2]) if len(recent) > 1 else "?", str(recent[-1]) if recent else "?"))
            recent.append(None)
        elif name not in ("FRAME", "PROTO", "MARK", "STOP"):
            recent.append(None)
        if len(recent) > 64:
            del recent[:-8]
    return found


def problems(path: str | Path) -> list[str]:
    """What makes ``path`` unsafe to load (empty: every global is an allowed model building block)."""
    bad: set[str] = set()
    with open(path, "rb") as handle:
        try:
            names = pickle_globals(handle)
        except Exception as exc:  # noqa: BLE001 - not a pickle at all
            return [f"not a readable model file ({type(exc).__name__})"]
    for module, attr in names:
        if (module, attr) in ALLOWED_EXACT:
            continue
        root = module.split(".", 1)[0]
        leaf = attr.rsplit(".", 1)[-1]
        if root not in ALLOWED_ROOTS:
            bad.add(f"{module}.{attr}")
        elif root in ("builtins", "__builtin__") and attr not in SAFE_BUILTINS:
            bad.add(f"{module}.{attr}")
        elif leaf in DENIED_NAMES or "testing" in module.split("."):
            bad.add(f"{module}.{attr}")
    return sorted(bad)


TRUST_ENV = "VIXANA_TRUST_MODEL_FILES"


def check_model_file(path: str | Path) -> None:
    """Raise ``UnsafeModelFile`` unless ``path`` only names allowed model building blocks. ``VIXANA_TRUST_MODEL_FILES=1``
    skips the check (a G-final model saved by the Studio carries the GPU model's code by value)."""
    if os.environ.get(TRUST_ENV) == "1":
        return
    found = problems(path)
    if found:
        raise UnsafeModelFile(f"{Path(path).name} is not loaded: it names code a model never needs "
                              f"({', '.join(found[:5])}{'…' if len(found) > 5 else ''}). "
                              f"Load only model files you or Vixana wrote; to load this one anyway set {TRUST_ENV}=1.")
