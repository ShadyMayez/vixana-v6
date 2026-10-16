"""Explicit bounded synthetic qualification budgets; never admission authority."""
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass


@dataclass(frozen=True)
class QualificationProfile:
    source_bytes: int = 512 * 1024
    rows: int = 10000
    min_rows: int = 500
    min_features: int = 5
    features: int = 50
    manifest_bytes: int = 12 * 1024 * 1024
    traversal_nodes: int = 600000

    def validate(self):
        from .common import require
        ceilings = {'source_bytes': 1280 * 1024, 'rows': 10000,
                    'min_rows': 10000, 'min_features': 50, 'features': 50,
                    'manifest_bytes': 12 * 1024 * 1024, 'traversal_nodes': 600000}
        for name, maximum in ceilings.items():
            value = getattr(self, name)
            require(type(value) is int and 0 < value <= maximum, 'INVALID_QUALIFICATION_BUDGET', name)
        require(500 <= self.min_rows <= self.rows and 5 <= self.min_features <= self.features,
                'INVALID_SELECTION_POLICY')


@dataclass(frozen=True)
class _TinyProfile:
    source_bytes: int = 65536
    rows: int = 2048
    min_rows: int = 1
    min_features: int = 1
    features: int = 50
    manifest_bytes: int = 2 * 1024 * 1024
    traversal_nodes: int = 50000


_lineage_cache = ContextVar('stage2_bounded_lineage_cache', default=None)


_active = ContextVar('stage2_synthetic_profile', default=_TinyProfile())


def current_profile():
    return _active.get()


@contextmanager
def qualification_profile(profile):
    from .common import require
    require(type(profile) is QualificationProfile, 'TYPED_QUALIFICATION_PROFILE_REQUIRED')
    profile.validate()
    token = _active.set(profile)
    cache_token = _lineage_cache.set({})
    try:
        yield profile
    finally:
        _lineage_cache.reset(cache_token)
        _active.reset(token)
