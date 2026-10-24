"""Offline verification of authorized OpenML split ARFF bytes; no data client or fit."""

from __future__ import annotations

from dataclasses import dataclass
import hashlib
import json
from pathlib import Path
import re
from urllib.parse import urlsplit

from backend.automl.v6.canonical import canonical_bytes, canonical_digest
from tools.release_engineering.stage3_benchmark_readiness import BenchmarkContractError, ProspectiveTask

SCHEMA = "vixana.stage3.official-openml-split-evidence/1"
PIN_MANIFEST_CANONICAL_SHA256 = "9a14e3cbf793bc7a7f60084b7a50b6ebaee96c20be4673a558c8f72815c176d7"
_ATTRIBUTE = re.compile(r"@attribute\s+(\w+)\s+(.+)", re.IGNORECASE)
_EXPECTED_TYPES = {"type": "{TRAIN,TEST}", "rowid": "numeric",
                   "repeat": "numeric", "fold": "numeric", "sample": "numeric"}


def _positive_integer(value: str, label: str) -> int:
    if (not value.isascii() or not value.isdecimal() or len(value) > 10
            or str(int(value)) != value or int(value) > 2_147_483_647):
        raise BenchmarkContractError(f"{label} requires a nonnegative integer")
    return int(value)


def _rows_digest(rows: list[tuple[int, int, int]], mask: int, bit: int) -> tuple[int, str]:
    """Digest canonical JSON string row IDs without materializing each fold list."""
    digest = hashlib.sha256()
    digest.update(b"[")
    count = 0
    for rowid, train_mask, test_mask in rows:
        if (train_mask if mask == 0 else test_mask) & bit:
            if count:
                digest.update(b",")
            digest.update(json.dumps(str(rowid)).encode("ascii"))
            count += 1
    digest.update(b"]")
    return count, digest.hexdigest()


@dataclass(frozen=True, init=False)
class OfficialOpenMLSplitEvidence:
    _canonical: bytes
    digest: str

    def __init__(self, record: dict[str, object]):
        if record.get("schema") != SCHEMA:
            raise BenchmarkContractError("official split evidence schema mismatch")
        raw = canonical_bytes(record)
        object.__setattr__(self, "_canonical", raw)
        object.__setattr__(self, "digest", canonical_digest(record))

    def primitive(self) -> dict[str, object]:
        return json.loads(self._canonical)


def pinned_official_splits() -> dict[int, OfficialOpenMLSplitEvidence]:
    """Load the reviewed source manifest, failing closed if its contents drift."""
    path = Path(__file__).resolve().parents[2] / "docs/benchmark/stage3_b0_official_split_pins.json"
    records = json.loads(path.read_text(encoding="utf-8"))
    if (type(records) is not list or len(records) != 3
            or canonical_digest(records) != PIN_MANIFEST_CANONICAL_SHA256):
        raise BenchmarkContractError("official split pin manifest changed")
    result = {record["task"]["task_id"]: OfficialOpenMLSplitEvidence(record)
              for record in records}
    if set(result) != {168757, 7593, 362423}:
        raise BenchmarkContractError("official split pin task set mismatch")
    return result


def parse_official_split_artifact(
    path: Path, task: ProspectiveTask, observation: dict[str, object],
    metadata_bytes: bytes, *, effective_url: str, redirects: list[str],
) -> OfficialOpenMLSplitEvidence:
    """Verify exact source identities, bytes, memberships and declared dimensions."""
    try:
        metadata = json.loads(metadata_bytes)["task"]
        inputs = {item["name"]: item for item in metadata["input"]}
        source = inputs["source_data"]["data_set"]
        procedure = inputs["estimation_procedure"]["estimation_procedure"]
        parameters = {item["name"]: item.get("value") for item in procedure["parameter"]}
        split_url = procedure["data_splits_url"]
    except (ValueError, KeyError, TypeError) as exc:
        raise BenchmarkContractError("malformed official task metadata") from exc
    if (metadata.get("task_id") != str(task.task_id)
            or source["data_set_id"] != str(task.dataset_id)
            or source["target_feature"] != task.target
            or procedure["id"] != str(observation["procedure_id"])
            or procedure["type"] != observation["procedure_type"]
            or parameters.get("number_repeats") != str(observation["repeats"])
            or parameters.get("number_folds") != str(observation["fold_count"])
            or split_url != observation["split_source_url"]
            or hashlib.sha256(metadata_bytes).hexdigest() != observation["task_metadata_sha256"]):
        raise BenchmarkContractError("official task metadata identity mismatch")
    expected_path = f"/api_splits/get/{task.task_id}/Task_{task.task_id}_splits.arff"
    parsed = urlsplit(effective_url)
    if (parsed.scheme != "https" or parsed.netloc != "www.openml.org"
            or parsed.path != expected_path or parsed.query or parsed.fragment
            or redirects != [split_url, effective_url]):
        raise BenchmarkContractError("unexpected split retrieval origin or redirect")
    if not path.is_file():
        raise BenchmarkContractError("split artifact missing")
    content_hash = hashlib.sha256()
    byte_length = 0
    header: list[str] = []
    attributes: list[str] = []
    data_started = False
    groups: dict[tuple[int, int, int | None], int] = {}
    memberships: dict[int, list[int]] = {}
    line_count = 0
    with path.open("rb") as stream:
        for line_number, raw_line in enumerate(stream, 1):
            content_hash.update(raw_line)
            byte_length += len(raw_line)
            try:
                line = raw_line.decode("ascii").strip()
            except UnicodeDecodeError as exc:
                raise BenchmarkContractError("split ARFF must be ASCII") from exc
            if not line or line.startswith("%"):
                continue
            if not data_started:
                if line.lower().startswith("@relation "):
                    if header:
                        raise BenchmarkContractError("duplicate ARFF relation")
                    header.append(line.split(None, 1)[1])
                elif line.lower() == "@data":
                    if len(header) != 1 or attributes not in (
                        ["type", "rowid", "repeat", "fold"],
                        ["type", "rowid", "repeat", "fold", "sample"],
                    ):
                        raise BenchmarkContractError("unexpected split ARFF schema")
                    data_started = True
                else:
                    match = _ATTRIBUTE.fullmatch(line)
                    if match is None:
                        raise BenchmarkContractError("malformed split ARFF header")
                    name, value = match.group(1).lower(), match.group(2).replace(" ", "")
                    if name not in _EXPECTED_TYPES or value.upper() != _EXPECTED_TYPES[name].upper():
                        raise BenchmarkContractError("unexpected split ARFF attribute")
                    attributes.append(name)
                continue
            values = line.split(",")
            if len(values) != len(attributes) or any(not value.strip() for value in values):
                raise BenchmarkContractError(f"malformed ARFF data row {line_number}")
            kind = values[0].strip()
            if kind not in ("TRAIN", "TEST"):
                raise BenchmarkContractError("split membership must be TRAIN or TEST")
            rowid = _positive_integer(values[1].strip(), "rowid")
            repeat = _positive_integer(values[2].strip(), "repeat")
            fold = _positive_integer(values[3].strip(), "fold")
            sample = (_positive_integer(values[4].strip(), "sample")
                      if len(attributes) == 5 else None)
            group = (repeat, fold, sample)
            bit_index = groups.setdefault(group, len(groups))
            bit = 1 << bit_index
            train_mask, test_mask = memberships.setdefault(rowid, [0, 0])
            if (train_mask | test_mask) & bit:
                raise BenchmarkContractError("duplicate or conflicting split membership")
            memberships[rowid][0 if kind == "TRAIN" else 1] |= bit
            line_count += 1
    if not data_started or not memberships:
        raise BenchmarkContractError("empty or incomplete split ARFF")
    if (observation["split_artifact_sha256"] is not None
            and content_hash.hexdigest() != observation["split_artifact_sha256"]):
        raise BenchmarkContractError("official split artifact SHA-256 mismatch")
    if header[0] != f"{task.dataset_name}_splits":
        raise BenchmarkContractError("split ARFF relation does not match task")
    repeats = sorted({group[0] for group in groups})
    folds = sorted({group[1] for group in groups})
    samples = sorted({group[2] for group in groups if group[2] is not None})
    if (len(repeats) != observation["repeats"] or len(folds) != observation["fold_count"]
            or len(groups) != len(repeats) * len(folds) * (len(samples) or 1)
            or (len(attributes) == 5 and not samples)):
        raise BenchmarkContractError("observed split dimensions disagree with task metadata")
    ordered_groups = sorted(groups)
    all_bits = (1 << len(groups)) - 1
    rows = sorted((rowid, *masks) for rowid, masks in memberships.items())
    if rows[0][0] != 0 or rows[-1][0] != len(rows) - 1:
        raise BenchmarkContractError("observed row indices are not contiguous zero-based IDs")
    for _, train_mask, test_mask in rows:
        if train_mask & test_mask or train_mask | test_mask != all_bits:
            raise BenchmarkContractError("fold train/test coverage or disjointness failure")
        for repeat in repeats:
            for sample in samples if samples else [None]:
                test_bits = sum(1 << groups[(repeat, fold, sample)] for fold in folds)
                if (test_mask & test_bits).bit_count() != 1:
                    raise BenchmarkContractError("cross-fold TEST uniqueness failure")
    memberships_record = []
    for repeat, fold, sample in ordered_groups:
        bit = 1 << groups[(repeat, fold, sample)]
        train_count, train_digest = _rows_digest(rows, 0, bit)
        test_count, test_digest = _rows_digest(rows, 1, bit)
        if not train_count or not test_count or train_count + test_count != len(rows):
            raise BenchmarkContractError("empty or incomplete fold membership")
        memberships_record.append({
            "repeat": repeat, "fold": fold, "sample": sample,
            "fold_id": str(fold), "train_count": train_count,
            "train_rows_digest": train_digest, "test_count": test_count,
            "test_rows_digest": test_digest,
        })
    if line_count != len(rows) * len(groups):
        raise BenchmarkContractError("split membership count mismatch")
    record = {
        "schema": SCHEMA, "task": task.primitive(),
        "task_metadata_url": observation["task_metadata_url"],
        "task_metadata_sha256": observation["task_metadata_sha256"],
        "procedure_id": observation["procedure_id"],
        "procedure_type": observation["procedure_type"],
        "split_source_url": split_url, "redirects": redirects,
        "effective_url": effective_url, "retrieval_status": "HTTP_200_COMPLETE",
        "byte_length": byte_length, "artifact_sha256": content_hash.hexdigest(),
        "arff_relation": header[0], "arff_attributes": attributes,
        "repeat_ids": repeats, "fold_ids": folds, "sample_ids": samples,
        "sample_dimension_present": len(attributes) == 5,
        "row_index_min": rows[0][0], "row_index_max": rows[-1][0],
        "row_count_from_split": len(rows), "membership_line_count": line_count,
        "row_ids_digest": canonical_digest([str(item[0]) for item in rows]),
        "memberships": memberships_record,
        "source_bytes_status": "VERIFIED", "membership_status": "STRUCTURALLY_VERIFIED",
        "dataset_content_correspondence": "NOT_VERIFIED",
        "scientific_execution": "NOT_PERFORMED", "protocol_approval": "PENDING",
    }
    return OfficialOpenMLSplitEvidence(record)
