"""Inert subscription wire model; signatures are opaque, never verified here.
Commercial entitlements manage subscription product access ONLY.
They NEVER grant scientific execution authority or bypass scientific token governance.
"""
from __future__ import annotations
from dataclasses import dataclass, fields, asdict
from typing import Any
from .contracts import Refused, canonical, exact, identifier, integer, sha, strict_json

SUBSCRIPTION_TIERS = frozenset({'community', 'pro', 'enterprise'})
MAX_GRACE_PERIOD_SECONDS = 14 * 86400

@dataclass(frozen=True)
class SubscriptionEntitlementV1:
    customer_id: str
    subscription_tier: str
    features: tuple[str, ...]
    issued_at: int
    expires_at: int
    grace_until: int
    device_hash: str
    signature: str
    schema: str = 'vixana.commercial.entitlement/1'

    def __post_init__(self):
        if self.schema != 'vixana.commercial.entitlement/1':
            raise Refused('unsupported entitlement schema')
        identifier(self.customer_id)
        if type(self.subscription_tier) is not str or self.subscription_tier not in SUBSCRIPTION_TIERS:
            raise Refused(f'unknown subscription tier: {self.subscription_tier}')
        if not isinstance(self.features, (tuple, list)):
            raise Refused('features must be a list/tuple of strings')
        for f in self.features:
            if not isinstance(f, str) or not f:
                raise Refused('invalid feature item')
        # Freeze caller-owned lists without changing the historical JSON payload.
        object.__setattr__(self, 'features', tuple(self.features))
        integer(self.issued_at, 0, 2**63 - 1)
        integer(self.expires_at, self.issued_at + 1, self.issued_at + 365 * 86400)
        integer(self.grace_until, self.expires_at, self.expires_at + MAX_GRACE_PERIOD_SECONDS)
        sha(self.device_hash)
        if not isinstance(self.signature, str) or len(self.signature) not in (88, 128):
            raise Refused('invalid entitlement signature format')

    def unsigned(self) -> dict[str, Any]:
        val = asdict(self)
        val.pop('signature')
        val['features'] = list(self.features)
        return val

    @classmethod
    def parse(cls, value: dict[str, Any]) -> SubscriptionEntitlementV1:
        data = dict(exact(value, (f.name for f in fields(cls))))
        if isinstance(data.get('features'), list):
            data['features'] = tuple(data['features'])
        return cls(**data)

def assert_not_scientific_grant(val: Any) -> None:
    """Ensure commercial entitlement is never confused with scientific grant."""
    if hasattr(val, 'schema'):
        if getattr(val, 'schema') == 'vixana.commercial.grant/1':
            raise Refused('scientific grant cannot be used as commercial entitlement')
        if getattr(val, 'schema') == 'vixana.commercial.entitlement/1':
            return
    if isinstance(val, dict):
        if val.get('schema') == 'vixana.commercial.grant/1' or 'plan_digest' in val:
            raise Refused('scientific grant cannot be used as commercial entitlement')

def assert_not_commercial_entitlement(val: Any) -> None:
    """Ensure scientific authority never accepts a commercial entitlement as an execution grant."""
    if hasattr(val, 'schema') and getattr(val, 'schema') == 'vixana.commercial.entitlement/1':
        raise Refused('commercial entitlement cannot be used as scientific execution grant')
    if isinstance(val, dict) and val.get('schema') == 'vixana.commercial.entitlement/1':
        raise Refused('commercial entitlement cannot be used as scientific execution grant')

