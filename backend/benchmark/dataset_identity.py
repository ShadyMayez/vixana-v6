"""Dataset identity verification for benchmark fetching.

A cache keyed on a name, with no check that the contents match the name, is the
declaration-versus-reality failure again -- and the first instance of it to corrupt
results rather than documentation.

The 19-dataset benchmark reported `california_housing` R2 = -31.2 and `vehicle` accuracy
1.0000. Neither was a modelling failure. OpenML id 540 is `mu284`, a 284-row Swedish
municipalities table; id 1504 is `steel-plates-fault`. The downloader fetched exactly what
it was asked for. **The specification was wrong, and nothing checked it.**

So identity is verified against OpenML's own metadata at fetch time, not inferred from a
filename, and a mismatch is a hard failure. A silent fall back to whatever is cached is
what turned a typo in an id column into eleven wrong scores.
"""
from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Mapping, Sequence

DEFAULT_TIMEOUT_SECONDS = 30
_OPENML_DATA_URL = "https://www.openml.org/api/v1/json/data/{dataset_id}"


class DatasetIdentityError(ValueError):
    """A dataset does not verifiably match what was requested."""


class IdentityUnverifiable(DatasetIdentityError):
    """Identity could not be checked at all. NOT the same as a mismatch.

    A network failure means we do not know. Treating "cannot check" as "checked and fine"
    is how the original defect would survive this module.
    """


@dataclass(frozen=True)
class DatasetIdentity:
    """What a dataset must be, and the evidence that it is."""

    name: str
    openml_id: int
    n_rows: int
    n_columns: int
    target_column: str
    target_cardinality: int
    content_digest: str

    def to_dict(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "openml_id": self.openml_id,
            "n_rows": self.n_rows,
            "n_columns": self.n_columns,
            "target_column": self.target_column,
            "target_cardinality": self.target_cardinality,
            "content_digest": self.content_digest,
        }


def _normalise(name: str) -> str:
    """Case and separators only. Nothing cleverer, deliberately.

    OpenML calls id 4534 `PhishingWebsites` where the benchmark says `phishing-websites`
    -- same dataset, different formatting, and normalising separators and case settles it.

    It calls id 195 `auto_price` where the benchmark says `auto_prices`. That does NOT
    normalise to equal, and the fix is to correct the SPECIFICATION to OpenML's canonical
    name, not to teach this function about plurals. Fuzzy matching is what would let
    `wine_quality` (6,497 rows, red and white) pass as `wine-quality-white` (4,898, white
    only) -- a genuine substitution that any prefix or edit-distance rule would wave
    through. A strict comparator plus an accurate specification is safer than a lenient
    comparator plus a hopeful one.
    """
    lowered = name.strip().lower()
    for separator in ("-", "_", " ", "."):
        lowered = lowered.replace(separator, "")
    return lowered


def fetch_openml_name(dataset_id: int, *, timeout: int = DEFAULT_TIMEOUT_SECONDS) -> str:
    """The name OpenML itself gives this id."""
    import urllib.error
    import urllib.request

    try:
        with urllib.request.urlopen(
            _OPENML_DATA_URL.format(dataset_id=int(dataset_id)), timeout=timeout
        ) as response:
            payload = json.load(response)
    except (urllib.error.URLError, TimeoutError, OSError, json.JSONDecodeError) as exc:
        raise IdentityUnverifiable(
            f"could not reach OpenML for id {dataset_id}: {type(exc).__name__}. "
            f"Identity is UNKNOWN, which is not the same as verified."
        ) from exc
    try:
        return str(payload["data_set_description"]["name"])
    except (KeyError, TypeError) as exc:
        raise IdentityUnverifiable(
            f"OpenML returned no name for id {dataset_id}"
        ) from exc


def assert_id_matches_name(
    requested_name: str, dataset_id: int, *, timeout: int = DEFAULT_TIMEOUT_SECONDS
) -> str:
    """THE CHECK THAT WAS MISSING. Refuses when an id names a different dataset."""
    actual = fetch_openml_name(dataset_id, timeout=timeout)
    if _normalise(actual) != _normalise(requested_name):
        raise DatasetIdentityError(
            f"OpenML id {dataset_id} is {actual!r}, not {requested_name!r}. "
            f"The specification is wrong; the download was not. Refusing rather than "
            f"scoring one dataset under another's name."
        )
    return actual


def content_digest(frame: Any) -> str:
    """A digest over the frame's bytes, recorded at fetch so drift is detectable later."""
    import pandas as pd

    if not isinstance(frame, pd.DataFrame):
        raise DatasetIdentityError("content digest requires a DataFrame")
    hashed = pd.util.hash_pandas_object(frame, index=True).values.tobytes()
    header = "|".join(map(str, frame.columns)).encode()
    return hashlib.sha256(header + hashed).hexdigest()


def derive_identity(
    frame: Any, *, name: str, openml_id: int, target_column: str
) -> DatasetIdentity:
    """Record what the fetched frame actually IS, from the frame itself."""
    if target_column not in frame.columns:
        raise DatasetIdentityError(
            f"{name}: declared target {target_column!r} is not a column of the fetched data"
        )
    return DatasetIdentity(
        name=name,
        openml_id=int(openml_id),
        n_rows=int(frame.shape[0]),
        n_columns=int(frame.shape[1]),
        target_column=target_column,
        target_cardinality=int(frame[target_column].nunique(dropna=True)),
        content_digest=content_digest(frame),
    )


def verify_against_expectation(
    identity: DatasetIdentity, expectation: Mapping[str, Any]
) -> None:
    """Compare a derived identity to what the benchmark declared. Hard failure on any gap.

    Every field is checked and ALL mismatches are reported together. Reporting only the
    first would have hidden that `segment` is both the wrong row count and the wrong
    column count -- two independent signals that it is a different dataset.
    """
    problems: list[str] = []
    for field, actual in (
        ("n_rows", identity.n_rows),
        ("n_columns", identity.n_columns),
        ("target_cardinality", identity.target_cardinality),
        ("content_digest", identity.content_digest),
    ):
        if field not in expectation:
            continue
        expected = expectation[field]
        if expected is not None and expected != actual:
            problems.append(f"{field}: expected {expected!r}, got {actual!r}")
    if problems:
        raise DatasetIdentityError(
            f"{identity.name} (openml id {identity.openml_id}) does not match its "
            f"declaration: " + "; ".join(problems)
        )


def load_verified(
    name: str,
    openml_id: int,
    target_column: str,
    *,
    cache_path: str | Path,
    expectation: Mapping[str, Any] | None = None,
    fetch: Any = None,
    verify_remote_name: bool = True,
    timeout: int = DEFAULT_TIMEOUT_SECONDS,
) -> tuple[Any, DatasetIdentity]:
    """Load a benchmark dataset, or refuse.

    Order matters. The remote name is checked BEFORE anything is cached or reused,
    because a cache populated from a wrong id is indistinguishable from a correct one
    once it is on disk -- which is exactly the state the benchmark was in.
    """
    import pandas as pd

    if verify_remote_name:
        assert_id_matches_name(name, openml_id, timeout=timeout)

    path = Path(cache_path)
    if path.is_file():
        frame = pd.read_csv(path)
    else:
        if fetch is None:
            raise DatasetIdentityError(
                f"{name}: no cached file at {path} and no fetch callable supplied"
            )
        frame = fetch(openml_id)
        path.parent.mkdir(parents=True, exist_ok=True)
        frame.to_csv(path, index=False)

    identity = derive_identity(
        frame, name=name, openml_id=openml_id, target_column=target_column
    )
    if expectation:
        verify_against_expectation(identity, expectation)
    return frame, identity


def audit_cache(
    entries: Sequence[Mapping[str, Any]], *, cache_dir: str | Path
) -> dict[str, Any]:
    """Report identity for a whole cache directory without fetching anything.

    Offline-safe, so it can run in the gate. It answers "does what is on disk match what
    was declared", which is the question that was never asked.
    """
    import pandas as pd

    root = Path(cache_dir)
    report: dict[str, Any] = {}
    for entry in entries:
        name = str(entry["name"])
        path = root / f"{name}.csv"
        if not path.is_file():
            report[name] = {"status": "MISSING", "path": str(path)}
            continue
        frame = pd.read_csv(path)
        row = {
            "openml_id": entry.get("openml_id"),
            "cached_rows": int(frame.shape[0]),
            "cached_columns": int(frame.shape[1]),
            "expected_rows": entry.get("n_rows"),
            "expected_columns": entry.get("n_columns"),
            "first_columns": list(frame.columns[:6]),
        }
        expected_rows = entry.get("n_rows")
        row["status"] = (
            "OK" if expected_rows is None or expected_rows == row["cached_rows"]
            else "MISMATCH"
        )
        report[name] = row
    report["_summary"] = {
        "total": len([k for k in report if not k.startswith("_")]),
        "mismatched": len([v for k, v in report.items()
                           if not k.startswith("_") and v.get("status") == "MISMATCH"]),
        "missing": len([v for k, v in report.items()
                        if not k.startswith("_") and v.get("status") == "MISSING"]),
    }
    return report
