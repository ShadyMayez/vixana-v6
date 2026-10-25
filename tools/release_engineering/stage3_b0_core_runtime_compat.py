"""Scoped compatibility correction for the pinned Core OpenML loader.

OpenML 0.13.1 reads ``numpy.sctypes`` during import. NumPy 2 removed that
compatibility table. The overlay below recreates only the table OpenML needs,
for the duration of the import, and restores NumPy afterwards. It does not
change package versions, loader inputs, row order, split indices, or fit
authority.
"""
from __future__ import annotations

from contextlib import contextmanager
import importlib
import importlib.metadata
from typing import Iterator, Any

from tools.release_engineering.stage3_benchmark_readiness import BenchmarkContractError

SCHEMA = "vixana.stage3.b0-core-runtime-compatibility/1"
OPENML_VERSION = "0.13.1"
NUMPY_VERSION = "2.3.5"
UPSTREAM_REFERENCE = "openml/extensions/sklearn/extension.py:53 (np.sctypes)"
OVERLAY_IDENTITY = "vixana-core-openml-numpy-sctypes-table/1"


def numpy_sctypes_table(np: Any) -> dict[str, list[Any]]:
    """Return the exact legacy dtype groups consumed by OpenML 0.13.1."""
    return {
        "int": [np.int8, np.int16, np.int32, np.int64],
        "uint": [np.uint8, np.uint16, np.uint32, np.uint64],
        "float": [np.float16, np.float32, np.float64],
        "complex": [np.complex64, np.complex128],
        "others": [np.bool_, np.object_, np.str_, np.bytes_],
    }


@contextmanager
def scoped_openml_numpy_compatibility() -> Iterator[None]:
    """Install the table only while importing/initializing pinned OpenML."""
    import numpy as np

    sentinel = object()
    previous = getattr(np, "sctypes", sentinel)
    if previous is sentinel:
        np.sctypes = numpy_sctypes_table(np)
    try:
        yield
    finally:
        if previous is sentinel:
            delattr(np, "sctypes")
        else:
            np.sctypes = previous


def import_openml_scoped() -> Any:
    """Import only the selected OpenML/NumPy pair under the narrow scope."""
    import numpy as np

    try:
        openml_version = importlib.metadata.version("openml")
    except importlib.metadata.PackageNotFoundError as exc:
        raise BenchmarkContractError("selected OpenML distribution is absent") from exc
    if np.__version__ != NUMPY_VERSION or openml_version != OPENML_VERSION:
        raise BenchmarkContractError("Core OpenML compatibility overlay requires pinned distribution versions")
    try:
        with scoped_openml_numpy_compatibility():
            return importlib.import_module("openml")
    except Exception as exc:  # pragma: no cover - dependency-specific diagnostics
        raise BenchmarkContractError(
            f"scoped OpenML {OPENML_VERSION} import failed under the Core overlay"
        ) from exc


def compatibility_record(*, observed_log_sha256: str | None = None) -> dict[str, object]:
    """Return a durable, no-fit capability record for the overlay."""
    record: dict[str, object] = {
        "schema": SCHEMA,
        "overlay_identity": OVERLAY_IDENTITY,
        "upstream_openml": OPENML_VERSION,
        "numpy_target": NUMPY_VERSION,
        "upstream_reference": UPSTREAM_REFERENCE,
        "correction": "scoped_numpy_sctypes_legacy_dtype_table_during_openml_import_only",
        "semantic_preservation": [
            "task_dataset_identity_unchanged",
            "feature_target_separation_unchanged",
            "source_row_order_unchanged",
            "official_split_indices_unchanged",
            "categorical_label_interpretation_unchanged",
            "numeric_conversion_policy_unchanged",
            "objective_semantics_unchanged",
        ],
        "scope": "import_and_read_only_loader_initialization",
        "fit_called": False,
        "dataset_content_access": "EXISTING_PINNED_SOURCE_READ_ONLY_IN_SANDBOX",
        "physical_fit_authority": 0,
        "status": "SCOPED_IMPORT_AND_READ_ONLY_LOADER_VERIFIED_NO_FIT",
    }
    if observed_log_sha256 is not None:
        record["observed_log_sha256"] = observed_log_sha256
    return record
