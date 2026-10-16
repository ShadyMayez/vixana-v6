"""Pre-access exclusion policy; this is not kernel filesystem isolation."""
import os
import stat
import unicodedata
from .common import GovernanceError, MAX_SOURCE_BYTES, require


def _parts(value, *, absolute=False):
    require(type(value) is str and value and len(value) <= 4096, 'QUARANTINE_PATH_ACCESS_REJECTED')
    normalized = unicodedata.normalize('NFKC', value)
    require(normalized == value and '%' not in value and '\\' not in value and '\x00' not in value,
            'QUARANTINE_PATH_ACCESS_REJECTED')
    require(value.startswith('/') == absolute, 'QUARANTINE_PATH_ACCESS_REJECTED')
    parts = value.split('/')[1:] if absolute else value.split('/')
    require(all(p and p not in {'.', '..'} and 'foundation_5_10b' not in p.casefold() for p in parts),
            'QUARANTINE_PATH_ACCESS_REJECTED')
    return parts


def read_synthetic_decoy(root: str, relative_path: str):
    """Read a bounded decoy via directory FDs, rejecting every symlink component.

    Both identifiers are validated before *any* open. Callers own the synthetic
    scratch root; this API grants no authority to read a real dataset.
    """
    root_parts = _parts(root, absolute=True)
    parts = _parts(relative_path)
    fd = None
    leaf = None
    try:
        fd = os.open('/', os.O_RDONLY | os.O_DIRECTORY)
        for component in root_parts + parts[:-1]:
            next_fd = os.open(component, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=fd)
            os.close(fd)
            fd = next_fd
        leaf = os.open(parts[-1], os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=fd)
        metadata = os.fstat(leaf)
        require(stat.S_ISREG(metadata.st_mode) and metadata.st_size <= MAX_SOURCE_BYTES, 'QUARANTINE_PATH_ACCESS_REJECTED')
        chunks = []
        total = 0
        while True:
            chunk = os.read(leaf, min(4096, MAX_SOURCE_BYTES + 1 - total))
            if not chunk:
                break
            chunks.append(chunk)
            total += len(chunk)
            require(total <= MAX_SOURCE_BYTES, 'SOURCE_SIZE_LIMIT')
        return b''.join(chunks)
    except OSError as exc:
        raise GovernanceError('QUARANTINE_PATH_ACCESS_REJECTED', type(exc).__name__) from exc
    finally:
        if leaf is not None:
            os.close(leaf)
        if fd is not None:
            os.close(fd)


def validate_source_identifier(value):
    """Lexical exclusion for in-memory pipeline metadata; performs no file IO."""
    _parts(value)
    return value
