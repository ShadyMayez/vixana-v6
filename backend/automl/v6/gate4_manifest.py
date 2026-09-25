"""Manifest binding the base V6 policies and Gate 4 policy surface."""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any

from .canonical import canonical_digest, to_primitive
from .gate4_policies import Gate4PolicySet
from .policies import PolicySet


GATE4_MANIFEST_SCHEMA_VERSION = "vixana.v6.gate4-manifest/1.0"
_POLICY_RE = re.compile(
    r"^(?P<name>[a-z_]+):(?P<version>[0-9]+\.[0-9]+\.[0-9]+):(?P<digest>[a-f0-9]{64})$"
)


@dataclass(frozen=True, slots=True)
class Gate4RunManifest:
    run_id: str
    architecture_version: str
    base_policy_identities: tuple[tuple[str, str], ...]
    gate4_policy_identities: tuple[tuple[str, str], ...]
    context_digest: str
    authorization_decision_id: str
    authorization_digest: str
    code_identity: str
    scientific_evidence: bool = False
    schema_version: str = GATE4_MANIFEST_SCHEMA_VERSION

    def __post_init__(self) -> None:
        if not self.run_id.startswith("run_v6_"):
            raise ValueError("Gate 4 manifest requires a V6 run identity")
        if self.architecture_version != "v6.0.0":
            raise ValueError("Gate 4 supports architecture version v6.0.0")
        expected_base = {
            "split",
            "shortlist",
            "probability",
            "resource",
            "promotion",
            "provenance",
        }
        expected_gate4 = {
            "feature_grammar",
            "agent_context",
            "agent_generation",
            "feature_evaluation",
        }
        self._validate_policy_entries(self.base_policy_identities, expected_base)
        self._validate_policy_entries(self.gate4_policy_identities, expected_gate4)
        if len(self.context_digest) != 64 or len(self.authorization_digest) != 64:
            raise ValueError("manifest custody identities must be SHA-256 digests")
        if not self.authorization_decision_id.startswith("decision_"):
            raise ValueError("Gate 4 manifest requires an authorization decision")
        if not self.code_identity.strip():
            raise ValueError("Gate 4 manifest requires code identity")
        if self.scientific_evidence:
            raise ValueError("Gate 4 scripted manifests cannot claim scientific evidence")

    @staticmethod
    def _validate_policy_entries(
        entries: tuple[tuple[str, str], ...], expected: set[str]
    ) -> None:
        names = [name for name, _identity in entries]
        if set(names) != expected or len(names) != len(expected):
            raise ValueError("Gate 4 manifest policy identities are incomplete")
        for name, identity in entries:
            match = _POLICY_RE.fullmatch(identity)
            if match is None or match.group("name") != name:
                raise ValueError("Gate 4 manifest policy identity is malformed")

    @property
    def digest(self) -> str:
        return canonical_digest(self)

    def to_dict(self) -> dict[str, Any]:
        payload = to_primitive(self)
        payload["manifest_digest"] = self.digest
        return payload


def build_gate4_manifest(
    *,
    run_id: str,
    base_policies: PolicySet,
    gate4_policies: Gate4PolicySet,
    context_digest: str,
    authorization_decision_id: str,
    authorization_digest: str,
    code_identity: str,
) -> Gate4RunManifest:
    return Gate4RunManifest(
        run_id=run_id,
        architecture_version="v6.0.0",
        base_policy_identities=base_policies.manifest_entries(),
        gate4_policy_identities=gate4_policies.manifest_entries(),
        context_digest=context_digest,
        authorization_decision_id=authorization_decision_id,
        authorization_digest=authorization_digest,
        code_identity=code_identity,
    )
