"""Science R5.1 Typed Preprocessing AST Adapter (Isolated Development Scope).

STEP_ID: VIXANA_V6_SCIENCE_R5_1_TYPED_AST_ADAPTER_DEV1
Translates version-bound Modeling R5.1 preprocessing recipe proposals
into authoritative Science V6 PreprocessingPrograms validated by PreprocessingCompiler.
"""

from .contracts import (
    ADAPTER_VERSION,
    AdapterRejectionCode,
    AdapterTranslationError,
    AdapterTranslationResult,
    SUPPORTED_RECIPE_IDS,
    LEGACY_RECIPE_IDS,
    EXPECTED_PORTFOLIO_SHA256,
)
from .adapter import ScienceR5_1TypedAstAdapter

__all__ = [
    "ADAPTER_VERSION",
    "AdapterRejectionCode",
    "AdapterTranslationError",
    "AdapterTranslationResult",
    "SUPPORTED_RECIPE_IDS",
    "LEGACY_RECIPE_IDS",
    "EXPECTED_PORTFOLIO_SHA256",
    "ScienceR5_1TypedAstAdapter",
]
