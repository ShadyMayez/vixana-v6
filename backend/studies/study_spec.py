"""Fail-closed study manifests with separate metadata and source layers.

``load_study_spec`` reads manifest files only.  It deliberately does not test
source existence, hash source bytes, or ask pandas to open a source.  The sole
dataset-opening boundary is ``validate_study_source``.
"""
from __future__ import annotations

from dataclasses import dataclass
from hashlib import sha256
import json
from pathlib import Path
from types import MappingProxyType
from typing import Any, Callable, Mapping

import pandas as pd


_MANIFEST_DIRECTORY = ("docs", "studies")
_TASK_TYPES = frozenset({"binary", "regression"})
_TIME_ORDERINGS = frozenset({"ascending", "descending"})
_HEX_DIGITS = frozenset("0123456789abcdef")


class StudySpecError(ValueError):
    """A study manifest cannot be interpreted safely."""


class UnknownStudy(StudySpecError):
    """No manifest exists for the requested study identifier."""


class IncompleteStudySpec(StudySpecError):
    """A required manifest field is absent or structurally invalid."""


class UnknownNormalization(StudySpecError):
    """The requested target normalization is outside the closed vocabulary."""


class UnknownTaskType(StudySpecError):
    """The requested task type is outside the closed vocabulary."""


class StudyIdMismatch(StudySpecError):
    """Requested, filename, and internal study identities do not agree."""


class DuplicateStudyId(StudySpecError):
    """Multiple manifests declare the same internal study identifier."""


class SourceValidationError(StudySpecError):
    """A loaded study's source or SEARCH custody receipt is invalid."""


@dataclass(frozen=True)
class StudySpec:
    """Immutable, structurally validated metadata for one study."""

    study_id: str
    source_path: Path
    task_type: str
    target_column: str
    target_normalization: str | None
    feature_exclusions: tuple[str, ...]
    group_key: str | None
    time_key: str | None
    quarantined_columns: tuple[str, ...]
    time_policy: Mapping[str, object]
    custody_receipt_path: Path
    expectations: Mapping[str, object]
    repo_root: Path
    manifest_path: Path


def _binary_int_isin_0_1(frame: pd.DataFrame, target_column: str) -> pd.DataFrame:
    normalized = frame[frame[target_column].isin([0, 1, 0.0, 1.0])].copy()
    normalized[target_column] = normalized[target_column].astype(int)
    return normalized


_NORMALIZATIONS: dict[str, Callable[[pd.DataFrame, str], pd.DataFrame]] = {
    "binary_int_isin_0_1": _binary_int_isin_0_1,
}


def apply_target_normalization(spec: "StudySpec", frame: pd.DataFrame) -> pd.DataFrame:
    """Apply the study's declared normalization, or return the frame unchanged.

    Resolution is a literal dictionary lookup to a module-level function. A name taken
    from a manifest is never evaluated, imported or dispatched dynamically.
    """
    if spec.target_normalization is None:
        return frame
    try:
        normalizer = _NORMALIZATIONS[spec.target_normalization]
    except KeyError as exc:  # pragma: no cover - load_study_spec rejects these first
        raise UnknownNormalization(
            f"unknown target_normalization {spec.target_normalization!r}"
        ) from exc
    return normalizer(frame, spec.target_column)


def _manifest_directory(repo_root: Path) -> Path:
    return repo_root.joinpath(*_MANIFEST_DIRECTORY)


def available_studies(repo_root: str | Path) -> tuple[str, ...]:
    """Return sorted study identifiers derived solely from manifest filenames."""

    root = Path(repo_root).resolve()
    directory = _manifest_directory(root)
    if not directory.is_dir():
        return ()
    return tuple(sorted(path.stem for path in directory.glob("*.json") if path.is_file()))


def _required(mapping: object, key: str, location: str) -> object:
    if not isinstance(mapping, dict):
        raise IncompleteStudySpec(f"required field {location} must be an object")
    if key not in mapping:
        name = f"{location}.{key}" if location else key
        raise IncompleteStudySpec(f"missing required field {name}")
    return mapping[key]


def _required_string(mapping: object, key: str, location: str) -> str:
    name = f"{location}.{key}" if location else key
    value = _required(mapping, key, location)
    if not isinstance(value, str) or not value.strip():
        raise IncompleteStudySpec(f"required field {name} must be a non-empty string")
    return value


def _optional_string(mapping: object, key: str, location: str = "") -> str | None:
    name = f"{location}.{key}" if location else key
    value = _required(mapping, key, location)
    if value is not None and (not isinstance(value, str) or not value.strip()):
        raise IncompleteStudySpec(f"required field {name} must be null or a non-empty string")
    return value


def _required_count(mapping: object, key: str, location: str) -> int:
    name = f"{location}.{key}"
    value = _required(mapping, key, location)
    if isinstance(value, bool) or not isinstance(value, int) or value < 0:
        raise IncompleteStudySpec(f"required field {name} must be a non-negative integer")
    return value


def _required_digest(mapping: object, key: str, location: str) -> str:
    name = f"{location}.{key}"
    value = _required_string(mapping, key, location)
    if len(value) != 64 or any(character not in _HEX_DIGITS for character in value):
        raise IncompleteStudySpec(f"required field {name} must be a lowercase SHA-256 digest")
    return value


def _safe_repo_path(value: object, *, field: str, repo_root: Path) -> Path:
    if not isinstance(value, str) or not value.strip():
        raise IncompleteStudySpec(f"required field {field} must be a non-empty repo-relative path")
    relative = Path(value)
    if relative.is_absolute() or ".." in relative.parts:
        raise IncompleteStudySpec(f"required field {field} must be a safe repo-relative path: {value!r}")
    resolved = (repo_root / relative).resolve()
    if not resolved.is_relative_to(repo_root):
        raise IncompleteStudySpec(f"required field {field} escapes the repository: {value!r}")
    return resolved


def _load_manifest(path: Path) -> dict[str, Any]:
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise StudySpecError(f"study manifest is unavailable or invalid JSON: {path}") from exc
    if not isinstance(payload, dict):
        raise IncompleteStudySpec(f"study manifest must be an object: {path}")
    return payload


def _freeze(value: object) -> object:
    if isinstance(value, dict):
        return MappingProxyType({key: _freeze(item) for key, item in value.items()})
    if isinstance(value, list):
        return tuple(_freeze(item) for item in value)
    return value


def _validated_quarantine(payload: object) -> tuple[str, ...]:
    """Columns the study forbids as model inputs. Optional, defaulting to none.

    Optional on purpose: making it required would change every existing manifest and,
    through them, the frozen-evidence paths whose byte-equivalence is the only proof
    those results were not rewritten.
    """
    if not isinstance(payload, dict):
        return ()
    value = payload.get("quarantined_columns", ())
    if value is None:
        return ()
    if not isinstance(value, (list, tuple)):
        raise IncompleteStudySpec("quarantined_columns must be a list of column names")
    for item in value:
        if not isinstance(item, str) or not item.strip():
            raise IncompleteStudySpec("each quarantined column must be a non-empty string")
    return tuple(sorted(set(value)))


def _validated_expectations(payload: object) -> Mapping[str, object]:
    expectations = _required(payload, "expectations", "")
    dataset_sha256 = _required(expectations, "dataset_sha256", "expectations")
    binding = _required(
        dataset_sha256,
        "binding_expectation",
        "expectations.dataset_sha256",
    )
    recorded = (
        dataset_sha256.get("recorded_evidence")
        if isinstance(dataset_sha256, dict)
        else None
    )
    _required_digest(
        binding,
        "value",
        "expectations.dataset_sha256.binding_expectation",
    )
    _required_string(
        binding,
        "source",
        "expectations.dataset_sha256.binding_expectation",
    )
    _required_string(
        binding,
        "reason",
        "expectations.dataset_sha256.binding_expectation",
    )
    if recorded is not None:
        _required_digest(
            recorded,
            "value",
            "expectations.dataset_sha256.recorded_evidence",
        )
        _required_string(
            recorded,
            "source",
            "expectations.dataset_sha256.recorded_evidence",
        )
        _required_string(
            recorded,
            "status",
            "expectations.dataset_sha256.recorded_evidence",
        )
    _required_count(expectations, "row_count", "expectations")
    _required_count(expectations, "search_count", "expectations")
    return _freeze(expectations)  # type: ignore[return-value]


def _build_spec(payload: dict[str, Any], *, manifest_path: Path, repo_root: Path) -> StudySpec:
    study_id = _required_string(payload, "study_id", "")
    task_type = _required_string(payload, "task_type", "")
    if task_type not in _TASK_TYPES:
        raise UnknownTaskType(f"unknown task_type {task_type!r} for study {study_id!r}")

    normalization = _required(payload, "target_normalization", "")
    if normalization is not None and (
        not isinstance(normalization, str) or normalization not in _NORMALIZATIONS
    ):
        raise UnknownNormalization(
            f"unknown target_normalization {normalization!r} for study {study_id!r}"
        )

    exclusions = _required(payload, "feature_exclusions", "")
    if (
        not isinstance(exclusions, list)
        or any(not isinstance(item, str) or not item for item in exclusions)
        or len(exclusions) != len(set(exclusions))
    ):
        raise IncompleteStudySpec(
            "required field feature_exclusions must be an array of unique non-empty strings"
        )

    group_key = _optional_string(payload, "group_key")
    time_key = _optional_string(payload, "time_key")
    time_policy = _required(payload, "time_policy", "")
    ordering = _required(time_policy, "ordering", "time_policy")
    expected_order = _required(time_policy, "expected_order", "time_policy")
    if ordering is not None and ordering not in _TIME_ORDERINGS:
        raise IncompleteStudySpec(
            "required field time_policy.ordering must be null, 'ascending', or 'descending'"
        )
    if expected_order is not None and not isinstance(expected_order, list):
        raise IncompleteStudySpec("required field time_policy.expected_order must be null or an array")
    if ordering is None and expected_order is not None:
        raise IncompleteStudySpec(
            "required field time_policy.expected_order must be null without temporal ordering"
        )
    if ordering is not None and time_key is None:
        raise IncompleteStudySpec("required field time_key is required by temporal ordering")

    return StudySpec(
        study_id=study_id,
        source_path=_safe_repo_path(
            _required(payload, "source_path", ""), field="source_path", repo_root=repo_root
        ),
        task_type=task_type,
        target_column=_required_string(payload, "target_column", ""),
        target_normalization=normalization,
        quarantined_columns=_validated_quarantine(payload),
        feature_exclusions=tuple(exclusions),
        group_key=group_key,
        time_key=time_key,
        time_policy=_freeze(time_policy),  # type: ignore[arg-type]
        custody_receipt_path=_safe_repo_path(
            _required(payload, "custody_receipt_path", ""),
            field="custody_receipt_path",
            repo_root=repo_root,
        ),
        expectations=_validated_expectations(payload),
        repo_root=repo_root,
        manifest_path=manifest_path,
    )


def load_study_spec(study_id: str, *, repo_root: str | Path) -> StudySpec:
    """Load and structurally validate one study without opening any dataset."""

    root = Path(repo_root).resolve()
    manifest_paths = sorted(_manifest_directory(root).glob("*.json"))
    loaded = [(path, _load_manifest(path)) for path in manifest_paths if path.is_file()]

    internal_ids: dict[str, list[Path]] = {}
    for path, payload in loaded:
        internal = _required_string(payload, "study_id", "")
        internal_ids.setdefault(internal, []).append(path)
    duplicates = {key: paths for key, paths in internal_ids.items() if len(paths) > 1}
    if duplicates:
        duplicate = sorted(duplicates)[0]
        names = ", ".join(path.name for path in duplicates[duplicate])
        raise DuplicateStudyId(f"duplicate internal study_id {duplicate!r} in {names}")

    for path, payload in loaded:
        internal = str(payload["study_id"])
        filename = path.stem
        if filename != internal:
            raise StudyIdMismatch(
                "study identity mismatch: "
                f"requested={study_id!r}, filename={filename!r}, internal={internal!r}"
            )

    selected = next(((path, payload) for path, payload in loaded if path.stem == study_id), None)
    if selected is None:
        names = ", ".join(path.stem for path, _payload in loaded) or "none"
        raise UnknownStudy(f"unknown study_id {study_id!r}; available studies: {names}")
    path, payload = selected
    if payload["study_id"] != study_id:
        raise StudyIdMismatch(
            "study identity mismatch: "
            f"requested={study_id!r}, filename={path.stem!r}, internal={payload['study_id']!r}"
        )
    return _build_spec(payload, manifest_path=path.resolve(), repo_root=root)


def _file_sha256(path: Path) -> str:
    digest = sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _search_count(spec: StudySpec) -> int:
    try:
        custody = json.loads(spec.custody_receipt_path.read_text(encoding="utf-8"))
        search = custody["search"]
        row_ids = search["row_ids"]
        declared = search["count"]
    except (OSError, json.JSONDecodeError, KeyError, TypeError) as exc:
        raise SourceValidationError(
            f"{spec.study_id} custody receipt cannot be validated: {spec.custody_receipt_path}"
        ) from exc
    if custody.get("study") != spec.study_id:
        raise SourceValidationError(
            f"{spec.study_id} custody receipt declares study {custody.get('study')!r}"
        )
    if not isinstance(row_ids, list) or any(not isinstance(row_id, str) for row_id in row_ids):
        raise SourceValidationError(f"{spec.study_id} custody SEARCH row_ids are malformed")
    actual = len(row_ids)
    if isinstance(declared, bool) or not isinstance(declared, int) or declared != actual:
        raise SourceValidationError(
            f"{spec.study_id} custody SEARCH count mismatch: recorded {declared!r}, actual {actual}"
        )
    return actual


def validate_study_source(spec: StudySpec, *, repo_root: str | Path) -> pd.DataFrame:
    """Open and validate one source, returning its declared normalized frame."""

    root = Path(repo_root).resolve()
    if spec.repo_root != root:
        raise SourceValidationError(
            f"{spec.study_id} spec belongs to {spec.repo_root}, not requested repository {root}"
        )

    binding = spec.expectations["dataset_sha256"]["binding_expectation"]  # type: ignore[index]
    expected_digest = binding["value"]  # type: ignore[index]
    try:
        actual_digest = _file_sha256(spec.source_path)
    except OSError as exc:
        raise SourceValidationError(
            f"{spec.study_id} source cannot be opened: {spec.source_path}"
        ) from exc
    if actual_digest != expected_digest:
        raise SourceValidationError(
            f"{spec.study_id} source dataset_sha256 mismatch: "
            f"expected {expected_digest}, actual {actual_digest}"
        )

    try:
        frame = pd.read_csv(spec.source_path)
    except (OSError, ValueError) as exc:
        raise SourceValidationError(
            f"{spec.study_id} source cannot be parsed: {spec.source_path}"
        ) from exc

    expected_rows = spec.expectations["row_count"]
    actual_rows = len(frame)
    if actual_rows != expected_rows:
        raise SourceValidationError(
            f"{spec.study_id} source row_count mismatch: expected {expected_rows}, actual {actual_rows}"
        )
    required_columns = [spec.target_column, *spec.feature_exclusions]
    if spec.group_key is not None:
        required_columns.append(spec.group_key)
    if spec.time_key is not None:
        required_columns.append(spec.time_key)
    missing = [column for column in required_columns if column not in frame.columns]
    if missing:
        raise SourceValidationError(
            f"{spec.study_id} source is missing declared schema columns: {missing}"
        )

    expected_order = spec.time_policy["expected_order"]
    if spec.time_key is not None and expected_order is not None:
        # ``expected_order`` describes the ordered time domain of the MODELLING partition,
        # not of the whole file. For v6_cls the source spans 2009-2019 while SEARCH spans
        # 2009-2015, because the sealed partitions are the later years. Comparing against
        # the whole file would demand that a study's holdout be empty.
        #
        # Sorted, not order-of-appearance: ``dict.fromkeys`` made this depend on row order,
        # so reshuffling the file failed with an identical time domain.
        # Time values are not necessarily integers; a study may key on ordered labels.
        actual_order = tuple(sorted(set(frame[spec.time_key].dropna().tolist()), key=str))
        declared = tuple(expected_order)  # type: ignore[arg-type]
        if not set(declared) <= set(actual_order):
            raise SourceValidationError(
                f"{spec.study_id} declares time values absent from the source: "
                f"declared {declared!r}, source {actual_order!r}"
            )
        if declared != tuple(sorted(declared, key=str)):
            raise SourceValidationError(
                f"{spec.study_id} expected_order is not ascending: {declared!r}"
            )

    if spec.target_normalization is not None:
        try:
            frame = _NORMALIZATIONS[spec.target_normalization](frame, spec.target_column)
        except (KeyError, TypeError, ValueError) as exc:
            raise SourceValidationError(
                f"{spec.study_id} target normalization failed: {spec.target_normalization!r}"
            ) from exc

    expected_search_count = spec.expectations["search_count"]
    actual_search_count = _search_count(spec)
    if actual_search_count != expected_search_count:
        raise SourceValidationError(
            f"{spec.study_id} SEARCH count mismatch: "
            f"expected {expected_search_count}, actual {actual_search_count}"
        )
    return frame
