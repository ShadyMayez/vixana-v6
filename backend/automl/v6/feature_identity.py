"""Versioned feature names at the scientific prompt and execution boundary.

The model speaks only in display names. A validated program speaks only in
execution IDs. Arrow retains its own storage column names.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass
from typing import Any, Mapping
import unicodedata

from .canonical import canonical_digest


FEATURE_IDENTITY_SCHEMA = "vixana.v6.feature-identity/1.0"


def decode_arff_feature_name(name: str) -> str:
    """Decode the outer quoting retained by scipy's ARFF metadata parser."""
    if len(name) >= 2 and name[0] in ("'", '"') and name[-1] == name[0]:
        quote = name[0]
        return name[1:-1].replace("\\" + quote, quote).replace(quote * 2, quote)
    return name


@dataclass(frozen=True, slots=True)
class FeatureIdentity:
    ordinal: int
    source_feature_name: str
    prompt_display_name: str
    execution_feature_id: str
    sanitized_storage_name: str


@dataclass(frozen=True, slots=True)
class FeatureIdentityMap:
    task_id: int
    scientific_source_digest: str
    task_manifest_digest: str
    features: tuple[FeatureIdentity, ...]
    schema_version: str = FEATURE_IDENTITY_SCHEMA

    def __post_init__(self) -> None:
        if self.schema_version != FEATURE_IDENTITY_SCHEMA:
            raise ValueError("unsupported feature-identity schema")
        if self.task_id <= 0 or len(self.scientific_source_digest) != 64 or len(self.task_manifest_digest) != 64:
            raise ValueError("feature identity requires task and scientific source identity")
        if not self.features:
            raise ValueError("feature identity cannot be empty")
        if any(feature.ordinal != index for index, feature in enumerate(self.features)):
            raise ValueError("feature ordinals must preserve source order")
        for feature in self.features:
            if (not isinstance(feature.source_feature_name, str)
                    or not isinstance(feature.prompt_display_name, str)
                    or not feature.source_feature_name or not feature.prompt_display_name.strip()):
                raise ValueError("empty or whitespace-only feature name")
            if feature.prompt_display_name != feature.source_feature_name:
                raise ValueError("display-name change requires a new reviewed feature identity schema")
            if feature.prompt_display_name.startswith(("prog_", "generated_feature_", "feature_")):
                raise ValueError("source feature collides with generated or execution namespace")
            if feature.execution_feature_id != f"feature_{feature.ordinal:06d}":
                raise ValueError("execution feature ID differs from bound ordinal")
            if not feature.sanitized_storage_name or feature.sanitized_storage_name == "__target__":
                raise ValueError("invalid storage feature name")
        for field in ("prompt_display_name", "execution_feature_id", "sanitized_storage_name"):
            values = [getattr(feature, field) for feature in self.features]
            if len(values) != len(set(values)):
                raise ValueError(f"feature identity collision in {field}")
        normalized = [unicodedata.normalize("NFC", f.prompt_display_name) for f in self.features]
        if len(normalized) != len(set(normalized)):
            raise ValueError("feature identity collision after Unicode normalization")
        compatibility = [unicodedata.normalize("NFKC", f.prompt_display_name) for f in self.features]
        if len(compatibility) != len(set(compatibility)):
            raise ValueError("feature identity collision after Unicode compatibility normalization")
        folded = [name.casefold() for name in compatibility]
        if len(folded) != len(set(folded)):
            raise ValueError("feature identity collision after case folding")

    @property
    def digest(self) -> str:
        return canonical_digest(self)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, raw: Mapping[str, Any]) -> FeatureIdentityMap:
        expected = {"task_id", "scientific_source_digest", "task_manifest_digest", "features", "schema_version"}
        if set(raw) != expected:
            raise ValueError("feature identity mapping fields differ from schema")
        return cls(
            task_id=raw["task_id"],
            scientific_source_digest=raw["scientific_source_digest"],
            task_manifest_digest=raw["task_manifest_digest"],
            features=tuple(FeatureIdentity(**entry) for entry in raw["features"]),
            schema_version=raw["schema_version"],
        )

    @property
    def display_to_execution(self) -> dict[str, str]:
        return {f.prompt_display_name: f.execution_feature_id for f in self.features}

    @property
    def execution_to_storage(self) -> dict[str, str]:
        return {f.execution_feature_id: f.sanitized_storage_name for f in self.features}

    @property
    def display_to_storage(self) -> dict[str, str]:
        return {f.prompt_display_name: f.sanitized_storage_name for f in self.features}

    def resolve_program_payload(self, raw: Mapping[str, Any]) -> dict[str, Any]:
        """Resolve model references before strict FeatureProgram parsing.

        Unknown display names fail the candidate; no fallback to a storage name
        or to the first available column is permitted.
        """
        lookup = self.display_to_execution

        def resolve(name: str) -> str:
            if name not in lookup:
                raise ValueError(f"unknown prompt display feature name: {name!r}")
            return lookup[name]

        mapped = dict(raw)
        columns = raw["input_columns"]
        if not isinstance(columns, (list, tuple)):
            raise ValueError("input_columns must be a sequence")
        mapped["input_columns"] = [resolve(name) for name in columns]
        nodes = raw["nodes"]
        if not isinstance(nodes, (list, tuple)):
            raise ValueError("nodes must be a sequence")
        mapped_nodes = []
        for node in nodes:
            mapped_node = dict(node)
            refs = node["input_refs"]
            if not isinstance(refs, (list, tuple)):
                raise ValueError("input_refs must be a sequence")
            mapped_node["input_refs"] = [
                "column:" + resolve(ref[len("column:"):])
                if isinstance(ref, str) and ref.startswith("column:") else ref
                for ref in refs
            ]
            mapped_nodes.append(mapped_node)
        mapped["nodes"] = mapped_nodes
        return mapped


def build_feature_identity_map(
    *,
    task_id: int,
    scientific_source_digest: str,
    task_manifest_digest: str,
    raw_feature_names: tuple[str, ...],
    storage_feature_names: tuple[str, ...],
    target_name: str,
) -> FeatureIdentityMap:
    if len(raw_feature_names) != len(storage_feature_names):
        raise ValueError("source and storage feature widths differ")
    target_semantic = decode_arff_feature_name(target_name)
    features = tuple(
        FeatureIdentity(
            ordinal=index,
            source_feature_name=decode_arff_feature_name(raw),
            prompt_display_name=decode_arff_feature_name(raw),
            execution_feature_id=f"feature_{index:06d}",
            sanitized_storage_name=storage,
        )
        for index, (raw, storage) in enumerate(zip(raw_feature_names, storage_feature_names))
    )
    if any(
        f.prompt_display_name.casefold() == target_semantic.casefold()
        or f.prompt_display_name == "__target__"
        or f.sanitized_storage_name in {target_name, "__target__"}
        for f in features
    ):
        raise ValueError("feature name collides with target")
    return FeatureIdentityMap(
        task_id=task_id,
        scientific_source_digest=scientific_source_digest,
        task_manifest_digest=task_manifest_digest,
        features=features,
    )
