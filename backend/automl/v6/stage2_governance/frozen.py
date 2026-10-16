"""Load the original Section 5.4 bytes, verifying the immutable checksum first.

No scientific decision is copied or reimplemented here. The original source
remains in its frozen qualification file; only its exact verifier section runs.
"""
from pathlib import Path
from functools import lru_cache
from types import ModuleType
from .common import digest, require

EXPECTED_SHA256 = '37b859a63f7c85c6d112d5ec3825377ed202688cebbe644731bbcb57074058df'
SOURCE = Path(__file__).resolve().parents[4] / 'tests/v6/test_prospective_protocol_synthetic.py'
START = 'import hashlib\nimport io\nimport json\nimport re\nimport rfc8785\nfrom cryptography.hazmat.primitives.asymmetric import ed25519'
END = '\n\n\n# =============================================================================='


def verifier_bytes():
    source = SOURCE.read_text(encoding='utf-8')
    start = source.find(START)
    end = source.find(END, start)
    require(start >= 0 and end > start, 'FROZEN_VERIFIER_SECTION_MISSING')
    code = source[start:end + 1].encode('utf-8')
    require(digest(code) == EXPECTED_SHA256, 'FROZEN_VERIFIER_CHECKSUM_MISMATCH')
    return code


@lru_cache(maxsize=1)
def _compile_verified(code):
    return compile(code, str(SOURCE) + ":section5.4", "exec")


def load_verifier():
    code = verifier_bytes()
    module = ModuleType('_vixana_frozen_section54')
    exec(_compile_verified(code), module.__dict__)
    return module
