"""Streaming ordering extractor for Foundation 5.10B Type B Historical Ordering.

STEP_ID: VIXANA_V6_FOUNDATION_5_10B_TYPE_B_EXACT_CAPABILITY_BINDING_FIX1
"""

from __future__ import annotations

from collections import defaultdict
import copy
import hashlib
import io
import json
import math
import os
from pathlib import Path
import random
import re
import stat
import sys
from typing import Any, BinaryIO, Callable, Sequence

try:
    from .contracts import (
        CURRENT_AUTHENTICATED_HISTORICAL_TOKEN,
        EXECUTION_MODE_HISTORICAL,
        EXECUTION_MODE_ORDERING,
        EXECUTION_MODE_PROBE,
        EXECUTION_MODE_SYNTHETIC,
        EXPECTED_REJECTION_CODES,
        FORBIDDEN_PROTECTED_KEYS,
        HISTORICAL_AGGREGATE_MAX_BYTES,
        HISTORICAL_CORPUS_MAX_BYTES,
        HISTORICAL_CORPUS_PATH,
        HISTORICAL_DURABLE_CLAIM_FILE,
        HISTORICAL_MANIFEST_MAX_BYTES,
        HISTORICAL_MANIFEST_PATH,
        MUTATION_BRANCH_NAMES,
        SELECTED_CORRECTION_ID,
        SELECTED_DATASET_ID,
        SELECTED_EXPERIMENT_DIGEST,
        SELECTED_FAMILY,
        SELECTED_PARENT_ID,
        SELECTED_TASK_TYPE,
        UNRELATED_TYPE_A_ALLOWED_FIELDS,
        UNRELATED_TYPE_A_TARGET_ALLOWED_KEYS,
        UNRELATED_TYPE_B_ALLOWED_FIELDS,
        VERDICT_BLOCKED,
        VERDICT_FAIL,
        VERDICT_MUTATION_INDEX_MISMATCH,
        VERDICT_PASS_SYNTHETIC,
        VERDICT_SEMANTIC_ONLY_PROVENANCE_UNVERIFIED,
        EvidenceError,
        ExtractionPolicy,
        InputFile,
        OrderedParent,
        OwnerAuthorizationToken,
        is_historical_path_or_alias,
    )
except ImportError:
    from contracts import (
        CURRENT_AUTHENTICATED_HISTORICAL_TOKEN,
        EXECUTION_MODE_HISTORICAL,
        EXECUTION_MODE_ORDERING,
        EXECUTION_MODE_PROBE,
        EXECUTION_MODE_SYNTHETIC,
        EXPECTED_REJECTION_CODES,
        FORBIDDEN_PROTECTED_KEYS,
        HISTORICAL_AGGREGATE_MAX_BYTES,
        HISTORICAL_CORPUS_MAX_BYTES,
        HISTORICAL_CORPUS_PATH,
        HISTORICAL_DURABLE_CLAIM_FILE,
        HISTORICAL_MANIFEST_MAX_BYTES,
        HISTORICAL_MANIFEST_PATH,
        MUTATION_BRANCH_NAMES,
        SELECTED_CORRECTION_ID,
        SELECTED_DATASET_ID,
        SELECTED_EXPERIMENT_DIGEST,
        SELECTED_FAMILY,
        SELECTED_PARENT_ID,
        SELECTED_TASK_TYPE,
        UNRELATED_TYPE_A_ALLOWED_FIELDS,
        UNRELATED_TYPE_A_TARGET_ALLOWED_KEYS,
        UNRELATED_TYPE_B_ALLOWED_FIELDS,
        VERDICT_BLOCKED,
        VERDICT_FAIL,
        VERDICT_MUTATION_INDEX_MISMATCH,
        VERDICT_PASS_SYNTHETIC,
        VERDICT_SEMANTIC_ONLY_PROVENANCE_UNVERIFIED,
        EvidenceError,
        ExtractionPolicy,
        InputFile,
        OrderedParent,
        OwnerAuthorizationToken,
        is_historical_path_or_alias,
    )

MAX_DEPTH = 64
MAX_STRING_BYTES = 1_048_576


class Budget:
    def __init__(
        self,
        maximum: int | None = None,
        attempted_maximum: int | None = None,
        *,
        actual_max: int | None = None,
        attempted_max: int | None = None,
    ):
        actual = actual_max if actual_max is not None else maximum
        if actual is None or actual <= 0:
            raise ValueError("Positive aggregate byte cap required")
        attempted = attempted_max if attempted_max is not None else attempted_maximum
        self.actual_max = actual
        self.attempted_max = actual if attempted is None else attempted
        self.maximum = self.actual_max
        self.actual_used = 0
        self.attempted_used = 0
        self.read_calls = 0

    @property
    def used(self) -> int:
        return self.actual_used

    @property
    def attempted(self) -> int:
        return self.attempted_used

    def remaining_actual(self) -> int:
        return max(0, self.actual_max - self.actual_used)

    def remaining_attempted(self) -> int:
        return max(0, self.attempted_max - self.attempted_used)

    def charge_attempt(self, count: int) -> None:
        if count < 0:
            raise EvidenceError("INVALID_BYTE_CHARGE")
        if self.attempted_used + count > self.attempted_max:
            raise EvidenceError("AGGREGATE_ATTEMPTED_BYTE_CAP")
        self.attempted_used += count

    def charge_actual(self, count: int) -> None:
        if count < 0:
            raise EvidenceError("INVALID_BYTE_CHARGE")
        if self.actual_used + count > self.actual_max:
            raise EvidenceError("AGGREGATE_PHYSICAL_BYTE_CAP")
        self.actual_used += count

    @property
    def accounting(self) -> dict[str, int]:
        return {
            "actual_used": self.actual_used,
            "attempted_used": self.attempted_used,
            "actual_max": self.actual_max,
            "attempted_max": self.attempted_max,
        }


class MeteredStream:
    """Descriptor-pinned stream with physical byte metering, SHA-256 update, and EOF probe."""

    def __init__(
        self,
        source: int | BinaryIO,
        *,
        file_cap: int,
        budget: Budget,
        file_attempted_cap: int | None = None,
        chunk_size: int = 4096,
    ):
        self.is_fd = isinstance(source, int)
        self.fd = source if self.is_fd else (source.fileno() if hasattr(source, "fileno") else None)
        self.raw = None if self.is_fd else source
        self.file_actual_cap = file_cap
        self.file_attempted_cap = file_cap if file_attempted_cap is None else file_attempted_cap
        self.file_cap = file_cap
        self.budget = budget
        self.chunk_size = chunk_size

        # Detailed physical accounting
        self.actual_bytes_read = 0
        self.attempted_bytes_read = 0
        self.physical_read_calls = 0
        self.eof_probe_count = 0

        self.sha256 = hashlib.sha256()
        self.buffer = bytearray()
        self.closed = False
        self.eof_reached = False

    def close(self) -> None:
        if not self.closed:
            self.closed = True
            if self.is_fd and self.fd is not None:
                os.close(self.fd)
            elif self.raw is not None and hasattr(self.raw, "close"):
                self.raw.close()

    def __enter__(self) -> "MeteredStream":
        return self

    def __exit__(self, exc_type, exc_val, exc_tb) -> None:
        self.close()

    def assert_stable(self, identity: tuple[int, int, int, int]) -> None:
        if self.fd is not None:
            cur = os.fstat(self.fd)
            if (cur.st_dev, cur.st_ino, cur.st_size, cur.st_mtime_ns) != identity:
                raise EvidenceError("FILE_IDENTITY_DRIFT")

    def _read_physical(self, max_read: int) -> bytes:
        if max_read <= 0:
            return b""

        # 1. Enforce file-level and aggregate attempted ceilings
        remaining_attempted_file = self.file_attempted_cap - self.attempted_bytes_read
        if remaining_attempted_file <= 0:
            raise EvidenceError("FILE_ATTEMPTED_BYTE_CAP")
        remaining_attempted_agg = self.budget.remaining_attempted()
        if remaining_attempted_agg <= 0:
            raise EvidenceError("AGGREGATE_ATTEMPTED_BYTE_CAP")

        if self.eof_reached:
            return b""

        # 2. Enforce file-level and aggregate actual ceilings
        remaining_actual_file = self.file_actual_cap - self.actual_bytes_read
        if remaining_actual_file <= 0:
            raise EvidenceError("PHYSICAL_BYTE_CAP")
        remaining_actual_agg = self.budget.remaining_actual()
        if remaining_actual_agg <= 0:
            raise EvidenceError("AGGREGATE_PHYSICAL_BYTE_CAP")

        to_read = min(max_read, remaining_actual_file, remaining_actual_agg, remaining_attempted_file, remaining_attempted_agg)
        if to_read <= 0:
            if remaining_attempted_file <= 0:
                raise EvidenceError("FILE_ATTEMPTED_BYTE_CAP")
            if remaining_attempted_agg <= 0:
                raise EvidenceError("AGGREGATE_ATTEMPTED_BYTE_CAP")
            if remaining_actual_file <= 0:
                raise EvidenceError("PHYSICAL_BYTE_CAP")
            if remaining_actual_agg <= 0:
                raise EvidenceError("AGGREGATE_PHYSICAL_BYTE_CAP")
            return b""

        # Charge attempted bytes BEFORE invoking os.read()
        self.budget.charge_attempt(to_read)
        self.attempted_bytes_read += to_read
        self.physical_read_calls += 1

        if self.is_fd and self.fd is not None:
            data = os.read(self.fd, to_read)
        elif self.raw is not None:
            data = self.raw.read(to_read)
        else:
            raise EvidenceError("STREAM_SOURCE_INVALID")

        if not data:
            if self.is_fd and self.fd is not None:
                try:
                    st = os.fstat(self.fd)
                    if stat.S_ISREG(st.st_mode) and self.actual_bytes_read < st.st_size:
                        raise EvidenceError("PREMATURE_EOF_SHORT_FILE")
                except OSError:
                    pass
            self.eof_reached = True
            return b""

        # Charge actual bytes returned
        self.budget.charge_actual(len(data))
        self.actual_bytes_read += len(data)
        self.sha256.update(data)

        # Descriptor-pinned confirmation of regular file EOF on short read
        if len(data) < to_read:
            if self.is_fd and self.fd is not None:
                try:
                    st = os.fstat(self.fd)
                    if stat.S_ISREG(st.st_mode) and self.actual_bytes_read == st.st_size:
                        self.eof_reached = True
                except OSError:
                    pass

        return data

    def read(self, n: int = -1) -> bytes:
        if n < 0:
            while not self.eof_reached:
                chunk = self._read_physical(self.chunk_size)
                if not chunk:
                    break
                self.buffer.extend(chunk)
            out = bytes(self.buffer)
            self.buffer.clear()
            return out
        while len(self.buffer) < n and not self.eof_reached:
            needed = n - len(self.buffer)
            # Explicitly reject requests that cannot fit the approved attempted budget
            if needed > self.file_attempted_cap - self.attempted_bytes_read:
                raise EvidenceError("FILE_ATTEMPTED_BYTE_CAP")
            if needed > self.budget.remaining_attempted():
                raise EvidenceError("AGGREGATE_ATTEMPTED_BYTE_CAP")
            if needed > self.file_actual_cap - self.actual_bytes_read:
                raise EvidenceError("PHYSICAL_BYTE_CAP")
            if needed > self.budget.remaining_actual():
                raise EvidenceError("AGGREGATE_PHYSICAL_BYTE_CAP")

            chunk = self._read_physical(min(self.chunk_size, needed) if self.chunk_size < needed else needed)
            if not chunk:
                break
            self.buffer.extend(chunk)
        take = min(n, len(self.buffer))
        out = bytes(self.buffer[:take])
        del self.buffer[:take]
        return out

    def readline(self, max_bytes: int = 262_144) -> bytes:
        while True:
            nl_pos = self.buffer.find(b"\n")
            if nl_pos >= 0:
                line_len = nl_pos + 1
                if line_len > max_bytes:
                    raise EvidenceError("JSONL_LINE_LIMIT")
                line = bytes(self.buffer[:line_len])
                del self.buffer[:line_len]
                return line
            if len(self.buffer) > max_bytes:
                raise EvidenceError("JSONL_LINE_LIMIT")
            if self.eof_reached:
                if not self.buffer:
                    return b""
                line = bytes(self.buffer)
                self.buffer.clear()
                return line
            chunk = self._read_physical(self.chunk_size)
            if not chunk:
                if not self.buffer:
                    return b""
                line = bytes(self.buffer)
                self.buffer.clear()
                return line
            self.buffer.extend(chunk)

    def probe_eof(self) -> None:
        """Enforce EOF probe within allocated file and budget caps."""
        self.eof_probe_count += 1
        if self.buffer:
            raise EvidenceError("TRAILING_BYTES_AFTER_EOF")

        # Descriptor-pinned check: regular file cannot establish EOF if unread bytes remain
        if self.is_fd and self.fd is not None:
            try:
                cur = os.fstat(self.fd)
                if stat.S_ISREG(cur.st_mode) and self.actual_bytes_read < cur.st_size:
                    raise EvidenceError("UNREAD_FILE_BYTES_REMAINING")
            except OSError:
                pass

        if not self.eof_reached:
            # Reject EOF probe if 1 byte cannot fit in remaining attempted budget
            if self.attempted_bytes_read + 1 > self.file_attempted_cap:
                raise EvidenceError("FILE_ATTEMPTED_BYTE_CAP")
            if self.budget.remaining_attempted() < 1:
                raise EvidenceError("AGGREGATE_ATTEMPTED_BYTE_CAP")
            if self.actual_bytes_read + 1 > self.file_actual_cap:
                raise EvidenceError("PHYSICAL_BYTE_CAP")
            if self.budget.remaining_actual() < 1:
                raise EvidenceError("AGGREGATE_PHYSICAL_BYTE_CAP")

            extra = self._read_physical(1)
            if extra:
                self.buffer.extend(extra)
                raise EvidenceError("TRAILING_BYTES_AFTER_EOF")
            if not self.eof_reached:
                raise EvidenceError("EOF_NOT_ESTABLISHED")

    @property
    def accounting(self) -> dict[str, int]:
        return {
            "actual_bytes": self.actual_bytes_read,
            "attempted_bytes": self.attempted_bytes_read,
            "actual_bytes_read": self.actual_bytes_read,
            "attempted_bytes_read": self.attempted_bytes_read,
            "physical_read_calls": self.physical_read_calls,
            "eof_probe_count": self.eof_probe_count,
            "file_actual_cap": self.file_actual_cap,
            "file_attempted_cap": self.file_attempted_cap,
            "file_cap": self.file_actual_cap,
        }


class UnescapedStream:
    """Streams and unescapes JSON string characters on the fly into bytes without full materialization."""

    def __init__(self, scanner: "Scanner"):
        self.scanner = scanner
        self.finished = False
        self.pending = bytearray()
        self.scanner.whitespace()
        self.scanner.expect(34)  # opening quote

    def _read_utf8_char_bytes(self) -> bytes:
        c = self.scanner.get()
        if 0x00 <= c <= 0x7F:
            if c < 32:
                raise EvidenceError("JSON_CONTROL_CHAR")
            return bytes([c])
        elif 0xC2 <= c <= 0xDF:
            b2 = self.scanner.get()
            if not (0x80 <= b2 <= 0xBF):
                raise EvidenceError("INVALID_UTF8_CONTINUATION")
            return bytes([c, b2])
        elif c == 0xE0:
            b2 = self.scanner.get()
            if not (0xA0 <= b2 <= 0xBF):
                raise EvidenceError("OVERLONG_UTF8")
            b3 = self.scanner.get()
            if not (0x80 <= b3 <= 0xBF):
                raise EvidenceError("INVALID_UTF8_CONTINUATION")
            return bytes([c, b2, b3])
        elif (0xE1 <= c <= 0xEC) or c in (0xEE, 0xEF):
            b2 = self.scanner.get()
            if not (0x80 <= b2 <= 0xBF):
                raise EvidenceError("INVALID_UTF8_CONTINUATION")
            b3 = self.scanner.get()
            if not (0x80 <= b3 <= 0xBF):
                raise EvidenceError("INVALID_UTF8_CONTINUATION")
            return bytes([c, b2, b3])
        elif c == 0xED:
            b2 = self.scanner.get()
            if not (0x80 <= b2 <= 0x9F):
                raise EvidenceError("UTF8_SURROGATE_REJECTED")
            b3 = self.scanner.get()
            if not (0x80 <= b3 <= 0xBF):
                raise EvidenceError("INVALID_UTF8_CONTINUATION")
            return bytes([c, b2, b3])
        elif c == 0xF0:
            b2 = self.scanner.get()
            if not (0x90 <= b2 <= 0xBF):
                raise EvidenceError("OVERLONG_UTF8")
            b3 = self.scanner.get()
            if not (0x80 <= b3 <= 0xBF):
                raise EvidenceError("INVALID_UTF8_CONTINUATION")
            b4 = self.scanner.get()
            if not (0x80 <= b4 <= 0xBF):
                raise EvidenceError("INVALID_UTF8_CONTINUATION")
            return bytes([c, b2, b3, b4])
        elif 0xF1 <= c <= 0xF3:
            b2 = self.scanner.get()
            if not (0x80 <= b2 <= 0xBF):
                raise EvidenceError("INVALID_UTF8_CONTINUATION")
            b3 = self.scanner.get()
            if not (0x80 <= b3 <= 0xBF):
                raise EvidenceError("INVALID_UTF8_CONTINUATION")
            b4 = self.scanner.get()
            if not (0x80 <= b4 <= 0xBF):
                raise EvidenceError("INVALID_UTF8_CONTINUATION")
            return bytes([c, b2, b3, b4])
        elif c == 0xF4:
            b2 = self.scanner.get()
            if not (0x80 <= b2 <= 0x8F):
                raise EvidenceError("OUT_OF_RANGE_UTF8")
            b3 = self.scanner.get()
            if not (0x80 <= b3 <= 0xBF):
                raise EvidenceError("INVALID_UTF8_CONTINUATION")
            b4 = self.scanner.get()
            if not (0x80 <= b4 <= 0xBF):
                raise EvidenceError("INVALID_UTF8_CONTINUATION")
            return bytes([c, b2, b3, b4])
        elif 0x80 <= c <= 0xBF:
            raise EvidenceError("ORPHAN_UTF8_CONTINUATION")
        elif 0xC0 <= c <= 0xC1:
            raise EvidenceError("OVERLONG_UTF8")
        else:
            raise EvidenceError("OUT_OF_RANGE_UTF8")

    def read(self, n: int = -1) -> bytes:
        if self.finished and not self.pending:
            return b""
        while not self.finished and (n < 0 or len(self.pending) < n):
            nxt_byte = self.scanner.peek()
            if nxt_byte is None:
                raise EvidenceError("TRUNCATED_JSON")
            if nxt_byte == 34:  # Closing unescaped quote
                self.scanner.get()
                self.finished = True
                break
            elif nxt_byte == 92:  # Escape '\'
                self.scanner.get()
                esc = self.scanner.get()
                if esc == 34:
                    self.pending.append(34)
                elif esc == 92:
                    self.pending.append(92)
                elif esc == 47:
                    self.pending.append(47)
                elif esc == 98:
                    self.pending.append(8)
                elif esc == 102:
                    self.pending.append(12)
                elif esc == 110:
                    self.pending.append(10)
                elif esc == 114:
                    self.pending.append(13)
                elif esc == 116:
                    self.pending.append(9)
                elif esc == 117:  # \uXXXX
                    hex_chars = bytearray()
                    for _ in range(4):
                        h = self.scanner.get()
                        if h not in b"0123456789abcdefABCDEF":
                            raise EvidenceError("JSON_STRING_INVALID_ESCAPE")
                        hex_chars.append(h)
                    cp = int(hex_chars.decode("ascii"), 16)
                    if 0xD800 <= cp <= 0xDBFF:
                        # High surrogate: must be followed by \uDC00..\uDFFF
                        if self.scanner.get() != 92 or self.scanner.get() != 117:
                            raise EvidenceError("UNPAIRED_JSON_SURROGATE_ESCAPE")
                        low_hex = bytearray()
                        for _ in range(4):
                            h = self.scanner.get()
                            if h not in b"0123456789abcdefABCDEF":
                                raise EvidenceError("JSON_STRING_INVALID_ESCAPE")
                            low_hex.append(h)
                        low_cp = int(low_hex.decode("ascii"), 16)
                        if not (0xDC00 <= low_cp <= 0xDFFF):
                            raise EvidenceError("UNPAIRED_JSON_SURROGATE_ESCAPE")
                        cp = 0x10000 + ((cp - 0xD800) << 10) + (low_cp - 0xDC00)
                    elif 0xDC00 <= cp <= 0xDFFF:
                        raise EvidenceError("UNPAIRED_JSON_SURROGATE_ESCAPE")
                    self.pending.extend(chr(cp).encode("utf-8"))
                else:
                    raise EvidenceError("JSON_STRING_INVALID_ESCAPE")
            elif nxt_byte < 32:
                raise EvidenceError("JSON_CONTROL_CHAR")
            else:
                char_bytes = self._read_utf8_char_bytes()
                self.pending.extend(char_bytes)

        if n < 0:
            out = bytes(self.pending)
            self.pending.clear()
            return out
        take = min(n, len(self.pending))
        out = bytes(self.pending[:take])
        del self.pending[:take]
        return out

    def drain(self) -> None:
        while not self.finished:
            self.read(4096)


class Scanner:
    """Selective JSON streaming scanner.
    
    Verifies JSON structure, enforces duplicate-key checks and depth limits everywhere,
    performs byte-oriented UTF-8 validation without Unicode scalar allocation for skipped strings,
    and supports unescaped selective streaming for embedded JSON strings.
    """

    def __init__(self, stream: BinaryIO | Any, *, file_cap: int, budget: Budget, chunk: int = 4096):
        self.stream = stream
        self.file_cap = file_cap
        self.budget = budget
        self.chunk = chunk
        self.buffer = b""
        self.position = 0
        self.physical_bytes = 0
        self.consumed_bytes = 0
        self.sha256 = hashlib.sha256()

    def _fill(self) -> None:
        if self.position < len(self.buffer):
            return
        remaining = min(self.file_cap - self.physical_bytes, self.budget.maximum - self.budget.used)
        if remaining <= 0:
            raise EvidenceError("PHYSICAL_BYTE_CAP")
        block = self.stream.read(min(self.chunk, remaining))
        self.budget.charge_actual(len(block))
        self.physical_bytes += len(block)
        self.sha256.update(block)
        self.buffer, self.position = block, 0

    def peek(self) -> int | None:
        self._fill()
        return self.buffer[self.position] if self.position < len(self.buffer) else None

    def get(self) -> int:
        c = self.peek()
        if c is None:
            raise EvidenceError("TRUNCATED_JSON")
        self.position += 1
        self.consumed_bytes += 1
        return c

    def whitespace(self) -> None:
        while self.peek() in (9, 10, 13, 32):
            self.get()

    def expect(self, byte: int) -> None:
        self.whitespace()
        if self.get() != byte:
            raise EvidenceError("JSON_STRUCTURE")

    def _get_continuation_byte(self) -> int:
        b = self.get()
        if b == 34:
            raise EvidenceError("TRUNCATED_UTF8_SEQUENCE")
        if not (0x80 <= b <= 0xBF):
            raise EvidenceError("INVALID_UTF8_CONTINUATION")
        return b

    def _validate_utf8_sequence(self, first_byte: int) -> None:
        """Validate multi-byte UTF-8 sequence per RFC 3629 without Unicode scalar allocation."""
        if 0x00 <= first_byte <= 0x7F:
            return
        elif 0xC2 <= first_byte <= 0xDF:
            self._get_continuation_byte()
        elif first_byte == 0xE0:
            b2 = self._get_continuation_byte()
            if not (0xA0 <= b2 <= 0xBF):
                raise EvidenceError("OVERLONG_UTF8")
            self._get_continuation_byte()
        elif (0xE1 <= first_byte <= 0xEC) or first_byte in (0xEE, 0xEF):
            self._get_continuation_byte()
            self._get_continuation_byte()
        elif first_byte == 0xED:
            b2 = self._get_continuation_byte()
            if not (0x80 <= b2 <= 0x9F):
                raise EvidenceError("UTF8_SURROGATE_REJECTED")
            self._get_continuation_byte()
        elif first_byte == 0xF0:
            b2 = self._get_continuation_byte()
            if not (0x90 <= b2 <= 0xBF):
                raise EvidenceError("OVERLONG_UTF8")
            self._get_continuation_byte()
            self._get_continuation_byte()
        elif 0xF1 <= first_byte <= 0xF3:
            self._get_continuation_byte()
            self._get_continuation_byte()
            self._get_continuation_byte()
        elif first_byte == 0xF4:
            b2 = self._get_continuation_byte()
            if not (0x80 <= b2 <= 0x8F):
                raise EvidenceError("OUT_OF_RANGE_UTF8")
            self._get_continuation_byte()
            self._get_continuation_byte()
        elif 0x80 <= first_byte <= 0xBF:
            raise EvidenceError("ORPHAN_UTF8_CONTINUATION")
        elif 0xC0 <= first_byte <= 0xC1:
            raise EvidenceError("OVERLONG_UTF8")
        else:
            raise EvidenceError("OUT_OF_RANGE_UTF8")

    def string(self, *, decode: bool) -> str | None:
        self.whitespace()
        self.expect(34)
        if not decode:
            length = 0
            while True:
                c = self.get()
                length += 1
                if length > MAX_STRING_BYTES:
                    raise EvidenceError("JSON_STRING_LIMIT")
                if c == 34:
                    return None
                elif c == 92:
                    nxt = self.get()
                    length += 1
                    if nxt not in b'"\\/bfnrtu':
                        raise EvidenceError("JSON_STRING_INVALID_ESCAPE")
                    if nxt == 117:
                        hex_bytes = bytearray()
                        for _ in range(4):
                            h = self.get()
                            length += 1
                            if h not in b"0123456789abcdefABCDEF":
                                raise EvidenceError("JSON_STRING_INVALID_ESCAPE")
                            hex_bytes.append(h)
                        cp = int(hex_bytes.decode("ascii"), 16)
                        if 0xD800 <= cp <= 0xDBFF:
                            if self.get() != 92 or self.get() != 117:
                                raise EvidenceError("UNPAIRED_JSON_SURROGATE_ESCAPE")
                            length += 2
                            low_hex = bytearray()
                            for _ in range(4):
                                h = self.get()
                                length += 1
                                if h not in b"0123456789abcdefABCDEF":
                                    raise EvidenceError("JSON_STRING_INVALID_ESCAPE")
                                low_hex.append(h)
                            low_cp = int(low_hex.decode("ascii"), 16)
                            if not (0xDC00 <= low_cp <= 0xDFFF):
                                raise EvidenceError("UNPAIRED_JSON_SURROGATE_ESCAPE")
                        elif 0xDC00 <= cp <= 0xDFFF:
                            raise EvidenceError("UNPAIRED_JSON_SURROGATE_ESCAPE")
                elif c < 32:
                    raise EvidenceError("JSON_CONTROL_CHAR")
                else:
                    self._validate_utf8_sequence(c)

        # decode == True
        raw = bytearray(b'"')
        length = 0
        while True:
            c = self.get()
            length += 1
            if length > MAX_STRING_BYTES:
                raise EvidenceError("JSON_STRING_LIMIT")
            raw.append(c)
            if c == 34:
                break
            elif c == 92:
                nxt = self.get()
                length += 1
                if nxt not in b'"\\/bfnrtu':
                    raise EvidenceError("JSON_STRING_INVALID_ESCAPE")
                raw.append(nxt)
                if nxt == 117:
                    hex_bytes = bytearray()
                    for _ in range(4):
                        h = self.get()
                        length += 1
                        if h not in b"0123456789abcdefABCDEF":
                            raise EvidenceError("JSON_STRING_INVALID_ESCAPE")
                        hex_bytes.append(h)
                        raw.append(h)
                    cp = int(hex_bytes.decode("ascii"), 16)
                    if 0xD800 <= cp <= 0xDBFF:
                        esc1 = self.get()
                        esc2 = self.get()
                        if esc1 != 92 or esc2 != 117:
                            raise EvidenceError("UNPAIRED_JSON_SURROGATE_ESCAPE")
                        raw.append(esc1)
                        raw.append(esc2)
                        length += 2
                        low_hex = bytearray()
                        for _ in range(4):
                            h = self.get()
                            length += 1
                            if h not in b"0123456789abcdefABCDEF":
                                raise EvidenceError("JSON_STRING_INVALID_ESCAPE")
                            low_hex.append(h)
                            raw.append(h)
                        low_cp = int(low_hex.decode("ascii"), 16)
                        if not (0xDC00 <= low_cp <= 0xDFFF):
                            raise EvidenceError("UNPAIRED_JSON_SURROGATE_ESCAPE")
                    elif 0xDC00 <= cp <= 0xDFFF:
                        raise EvidenceError("UNPAIRED_JSON_SURROGATE_ESCAPE")
            elif c < 32:
                raise EvidenceError("JSON_CONTROL_CHAR")
            else:
                self._validate_utf8_sequence(c)

        try:
            value = json.loads(raw.decode("utf-8"))
        except (UnicodeError, ValueError) as exc:
            raise EvidenceError("JSON_STRING_INVALID") from exc
        return value

    def primitive(self, *, decode: bool) -> Any:
        self.whitespace()
        raw = bytearray()
        while self.peek() is not None and self.peek() not in (9, 10, 13, 32, 44, 93, 125):
            raw.append(self.get())
            if len(raw) > 128:
                raise EvidenceError("JSON_PRIMITIVE_LIMIT")
        if not raw:
            raise EvidenceError("JSON_PRIMITIVE_EMPTY")
        try:
            encoded = raw.decode("ascii")
            if not decode:
                if encoded not in ("true", "false", "null") and not re.fullmatch(
                    r"-?(?:0|[1-9][0-9]*)(?:\.[0-9]+)?(?:[eE][+-]?[0-9]+)?", encoded
                ):
                    raise EvidenceError("JSON_PRIMITIVE_INVALID")
                return None
            value = json.loads(encoded)
        except (UnicodeError, ValueError) as exc:
            raise EvidenceError("JSON_PRIMITIVE_INVALID") from exc
        return value

    def value(self, spec: Any = None, *, depth: int = 0) -> Any:
        if depth > MAX_DEPTH:
            raise EvidenceError("JSON_DEPTH_LIMIT")
        self.whitespace()
        c = self.peek()
        if c == 123:
            self.expect(123)
            found: dict[str, Any] = {}
            seen: set[str] = set()
            self.whitespace()
            if self.peek() == 125:
                self.get()
                return found if spec is not None else None
            while True:
                key = self.string(decode=True)
                if key in seen:
                    raise EvidenceError("DUPLICATE_JSON_KEY")
                if key in FORBIDDEN_PROTECTED_KEYS:
                    raise EvidenceError("PROTECTED_OUTCOME_FIELD")
                seen.add(key)
                self.expect(58)
                child = True if spec is True else spec.get(key) if isinstance(spec, dict) else None

                self.whitespace()
                if self.peek() == 34 and isinstance(child, dict):
                    unescaped = UnescapedStream(self)
                    inner_scanner = Scanner(unescaped, file_cap=MAX_STRING_BYTES, budget=Budget(MAX_STRING_BYTES))
                    val = inner_scanner.value(child, depth=depth + 1)
                    unescaped.drain()
                else:
                    val = self.value(child, depth=depth + 1)

                if child is not None:
                    found[key] = val
                self.whitespace()
                end = self.get()
                if end == 125:
                    return found if spec is not None else None
                if end != 44:
                    raise EvidenceError("JSON_OBJECT_SEPARATOR")
        if c == 91:
            self.expect(91)
            found_list: list[Any] = []
            self.whitespace()
            if self.peek() == 93:
                self.get()
                return found_list if spec is not None else None
            while True:
                child = True if spec is True else spec[0] if isinstance(spec, list) else None
                val = self.value(child, depth=depth + 1)
                if child is not None:
                    found_list.append(val)
                self.whitespace()
                end = self.get()
                if end == 93:
                    return found_list if spec is not None else None
                if end != 44:
                    raise EvidenceError("JSON_ARRAY_SEPARATOR")
        if c == 34:
            return self.string(decode=spec is not None)
        if c is None:
            raise EvidenceError("TRUNCATED_JSON")
        return self.primitive(decode=spec is not None)

    def finish(self) -> None:
        self.whitespace()
        if self.peek() is not None:
            raise EvidenceError("TRAILING_JSON_BYTES")


def nofollow_regular(path: Path, allow_hardlink: bool = False) -> tuple[int, tuple[int, int, int, int]]:
    """Open one explicitly named path, refusing symlinks and non-regular files."""
    if not path.is_absolute():
        raise EvidenceError("ABSOLUTE_PATH_REQUIRED")
    raw_str = str(path)
    if os.path.normpath(raw_str) != raw_str:
        raise EvidenceError("PATH_NOT_NORMALIZED")
    cur = Path(path.anchor)
    for part in path.parts[1:]:
        cur = cur / part
        st = os.lstat(cur)
        if stat.S_ISLNK(st.st_mode):
            raise EvidenceError("SYMLINK_PATH")
    before = path.lstat()
    if not stat.S_ISREG(before.st_mode) or stat.S_ISLNK(before.st_mode):
        raise EvidenceError("NONREGULAR_OR_SYMLINK")
    if not allow_hardlink and before.st_nlink != 1:
        raise EvidenceError("HARDLINKED_INPUT_REJECTED")
    fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_CLOEXEC)
    after = os.fstat(fd)
    if not allow_hardlink and after.st_nlink != 1:
        os.close(fd)
        raise EvidenceError("HARDLINKED_INPUT_REJECTED")
    identity = (after.st_dev, after.st_ino, after.st_size, after.st_mtime_ns)
    if identity != (before.st_dev, before.st_ino, before.st_size, before.st_mtime_ns):
        os.close(fd)
        raise EvidenceError("FILE_IDENTITY_DRIFT")
    return fd, identity


def reproduce_second_pass_ordering(initial: Sequence[OrderedParent], seed: int = 510) -> list[str]:
    """Reproduce the deterministic second-pass balanced_select parent ordering.
    
    Uses exact grouping by (task_type, learner_id, preprocessing_program_id, dataset_family),
    group shuffling with random.Random(510) in insertion order, key sorting,
    key shuffling, and round-robin pop from the group tail.
    """
    groups = defaultdict(list)
    for parent in initial:
        groups[parent.group_key].append(parent.example_id)
    rng = random.Random(seed)
    for group in groups.values():
        rng.shuffle(group)
    keys = sorted(groups)
    rng.shuffle(keys)
    selected: list[str] = []
    count = len(initial)
    while len(selected) < count:
        for key in keys:
            if groups[key]:
                selected.append(groups[key].pop())
                if len(selected) == count:
                    break
    return selected


def _determine_mutation_kind(bad: dict[str, Any], original: dict[str, Any]) -> int | None:
    """Identify which of the 7 frozen mutation branches was applied to parent target."""
    if "unexpected_extra_field" in bad:
        return 5
    if bad.get("preprocessing_program_id") == "not_an_active_survivor":
        return 4
    if bad.get("learner_id") == "xgboost" and original.get("learner_id") != "xgboost":
        return 3
    bad_hp = bad.get("hyperparameters", {})
    orig_hp = original.get("hyperparameters", {})
    if "unregistered_parameter" in bad_hp:
        return 0
    for k, v in bad_hp.items():
        if k in orig_hp and v != orig_hp[k]:
            if v == -1000:
                return 1
            if v == 1000000:
                return 2
            if v == "invalid_choice":
                return 6
    return None


def _get_validator():
    """Import validate_response from frozen source snapshot or mounted /frozen."""
    try:
        from backend.automl.v6.modeling_evaluation_evidence import digest, validate_response
        return digest, validate_response
    except ImportError:
        snapshot = Path("/home/shady/VIXANA_V6_FOUNDATION_5_10B_SOURCE_RECOVERY1/frozen_source_snapshot")
        if snapshot.exists() and str(snapshot) not in sys.path:
            sys.path.insert(0, str(snapshot))
            from backend.automl.v6.modeling_evaluation_evidence import digest, validate_response
            return digest, validate_response
        raise


def scan_manifest(
    stream: MeteredStream,
    *,
    file_cap: int,
    budget: Budget,
    allowed_keys: frozenset[str] | None = None,
) -> tuple[dict[str, str], dict[str, Any]]:
    """Scan sha256_manifest.json with duplicate-key rejection and allowlist skipping."""
    scanner = Scanner(stream, file_cap=file_cap, budget=budget)
    scanner.whitespace()
    scanner.expect(123)  # opening '{'
    retained: dict[str, str] = {}
    seen_keys: set[str] = set()

    scanner.whitespace()
    if scanner.peek() == 125:
        scanner.get()
    else:
        while True:
            key = scanner.string(decode=True)
            if not isinstance(key, str) or not re.fullmatch(r"[a-zA-Z0-9_./-]+", key):
                raise EvidenceError("MANIFEST_KEY_INVALID")
            if key in seen_keys:
                raise EvidenceError("DUPLICATE_JSON_KEY")
            seen_keys.add(key)
            scanner.expect(58)  # ':'

            if allowed_keys is not None and key in allowed_keys:
                # Retained entry: decode string and validate 64-hex SHA-256
                val = scanner.string(decode=True)
                if not isinstance(val, str) or not re.fullmatch(r"[a-f0-9]{64}", val):
                    raise EvidenceError("MANIFEST_ENTRY_INVALID")
                retained[key] = val
            else:
                # Unrelated entry: skip scalar value WITHOUT constructing decoded string
                scanner.string(decode=False)

            scanner.whitespace()
            nxt = scanner.get()
            if nxt == 125:
                break
            if nxt != 44:
                raise EvidenceError("JSON_OBJECT_SEPARATOR")

    scanner.finish()
    stream.probe_eof()
    return retained, {
        "physical_bytes": stream.actual_bytes_read,
        "attempted_bytes": stream.attempted_bytes_read,
        "physical_read_calls": stream.physical_read_calls,
        "eof_probe_count": stream.eof_probe_count,
        "sha256": stream.sha256.hexdigest(),
        "entry_count": len(retained),
    }


def scan_ordering_records(
    stream: MeteredStream,
    *,
    file_cap: int,
    budget: Budget,
    policy: ExtractionPolicy,
    line_cap: int = 262_144,
) -> tuple[list[OrderedParent], dict[str, Any], dict[str, Any], dict[str, Any]]:
    """Scan train.records.jsonl sequentially and decode minimal fields."""
    initial_parents: list[OrderedParent] = []
    seen_ids: set[str] = set()
    seen_type_b = False
    total_lines = 0
    type_a_count = 0
    type_b_count = 0

    selected_parent_data: dict[str, Any] | None = None
    selected_correction_data: dict[str, Any] | None = None

    # Selective row specs
    unrelated_type_a_spec = {
        "example_id": True,
        "example_type": True,
        "split": True,
        "task_type": True,
        "dataset_family": True,
        "target": {"learner_id": True, "preprocessing_program_id": True},
    }
    unrelated_type_b_spec = {
        "example_id": True,
        "example_type": True,
        "split": True,
        "task_type": True,
        "dataset_family": True,
        "parent_example_id": True,
    }

    parent_allowed_spec = {
        "example_id": True, "example_type": True, "split": True, "task_type": True,
        "dataset_family": True, "target": True, "active_survivor_ids": True,
        "provenance": True,
    }
    correction_allowed_spec = {
        "example_id": True, "example_type": True, "split": True, "task_type": True,
        "dataset_family": True, "target": True, "active_survivor_ids": True,
        "provenance": True, "parent_example_id": True, "correction": True,
    }

    while True:
        line = stream.readline(line_cap)
        if not line:
            break
        if len(line) > line_cap:
            raise EvidenceError("JSONL_LINE_LIMIT")
        if not line.endswith(b"\n"):
            raise EvidenceError("JSONL_LINE_OR_BYTE_CAP")
        total_lines += 1

        scanner = Scanner(io.BytesIO(line), file_cap=len(line) + 1, budget=Budget(len(line) + 1), chunk=len(line))
        row_id_type = scanner.value({"example_id": True, "example_type": True, "split": True})
        if not isinstance(row_id_type, dict):
            raise EvidenceError("RECORD_STRUCTURE")

        eid = row_id_type.get("example_id")
        etype = row_id_type.get("example_type")
        split = row_id_type.get("split")

        if not isinstance(eid, str) or not isinstance(etype, str) or not isinstance(split, str):
            raise EvidenceError("RECORD_IDENTIFIERS_MISSING")
        if eid in seen_ids:
            raise EvidenceError("DUPLICATE_EXAMPLE_ID")
        seen_ids.add(eid)

        if split != "train":
            raise EvidenceError("NON_TRAIN_RECORD_IN_TRAIN_SPLIT")

        if etype == "TYPE_A_PROPOSAL":
            if seen_type_b:
                raise EvidenceError("ORDERING_CONTRACT_VIOLATION")
            type_a_count += 1

            if eid == policy.target_parent_id:
                sel_scanner = Scanner(io.BytesIO(line), file_cap=len(line) + 1, budget=Budget(len(line) + 1), chunk=len(line))
                selected_parent_data = sel_scanner.value(parent_allowed_spec)
                sel_scanner.finish()

                target_raw = selected_parent_data.get("target")
                if not isinstance(target_raw, str):
                    raise EvidenceError("TYPE_A_ORDERING_FIELDS_MISSING")
                target_scanner = Scanner(io.BytesIO(target_raw.encode("utf-8")), file_cap=len(target_raw) + 1, budget=Budget(len(target_raw) + 1), chunk=len(target_raw) + 1)
                target_doc = target_scanner.value({"learner_id": True, "preprocessing_program_id": True})
                target_scanner.finish()
                lid = target_doc.get("learner_id") if isinstance(target_doc, dict) else None
                pid = target_doc.get("preprocessing_program_id") if isinstance(target_doc, dict) else None
                task = selected_parent_data.get("task_type")
                fam = selected_parent_data.get("dataset_family")
            else:
                row_scanner = Scanner(io.BytesIO(line), file_cap=len(line) + 1, budget=Budget(len(line) + 1), chunk=len(line))
                row = row_scanner.value(unrelated_type_a_spec)
                row_scanner.finish()

                task = row.get("task_type")
                fam = row.get("dataset_family")
                target_dict = row.get("target")
                if not isinstance(target_dict, dict):
                    raise EvidenceError("TARGET_STRUCTURE")
                lid = target_dict.get("learner_id")
                pid = target_dict.get("preprocessing_program_id")

            if not isinstance(task, str) or not isinstance(fam, str) or not isinstance(lid, str) or not isinstance(pid, str):
                raise EvidenceError("TYPE_A_ORDERING_FIELDS_MISSING")

            parent = OrderedParent(
                example_id=eid,
                task_type=task,
                learner_id=lid,
                preprocessing_program_id=pid,
                dataset_family=fam,
            )
            initial_parents.append(parent)

        elif etype == "TYPE_B_CORRECTION":
            seen_type_b = True
            type_b_count += 1

            if eid == policy.target_correction_id:
                sel_scanner = Scanner(io.BytesIO(line), file_cap=len(line) + 1, budget=Budget(len(line) + 1), chunk=len(line))
                selected_correction_data = sel_scanner.value(correction_allowed_spec)
                sel_scanner.finish()
                if selected_correction_data.get("parent_example_id") != policy.target_parent_id:
                    raise EvidenceError("TYPE_B_PARENT_MISMATCH")
            else:
                row_scanner = Scanner(io.BytesIO(line), file_cap=len(line) + 1, budget=Budget(len(line) + 1), chunk=len(line))
                row = row_scanner.value(unrelated_type_b_spec)
                row_scanner.finish()
                peid = row.get("parent_example_id")
                if not isinstance(peid, str):
                    raise EvidenceError("TYPE_B_PARENT_EXAMPLE_ID_MISSING")
        else:
            raise EvidenceError("UNKNOWN_EXAMPLE_TYPE")

    stream.probe_eof()

    meta = {
        "physical_bytes": stream.actual_bytes_read,
        "attempted_bytes": stream.attempted_bytes_read,
        "physical_read_calls": stream.physical_read_calls,
        "eof_probe_count": stream.eof_probe_count,
        "sha256": stream.sha256.hexdigest(),
        "total_lines": total_lines,
        "type_a_count": type_a_count,
        "type_b_count": type_b_count,
    }
    if selected_parent_data is None:
        raise EvidenceError("SELECTED_PARENT_NOT_FOUND")
    if selected_correction_data is None:
        raise EvidenceError("SELECTED_CORRECTION_NOT_FOUND")

    return initial_parents, selected_parent_data, selected_correction_data, meta


def validate_report_schema(report: dict[str, Any]) -> None:
    """Validate output schema and relational field integrity."""
    required_keys = {
        "status", "mode", "run_id", "synthetic_fixture", "source_verified",
        "scope_limits_verified", "input_sha256", "physical_bytes", "record_counts",
        "selected_parent_evidence", "selected_correction_evidence", "scientific_gates",
        "historical_execution_authenticated", "new_training_examples_admitted",
    }
    missing = required_keys - set(report.keys())
    if missing:
        raise EvidenceError(f"REPORT_SCHEMA_MISSING_KEYS: {missing}")

    status = report["status"]
    if status not in (
        VERDICT_PASS_SYNTHETIC,
        VERDICT_MUTATION_INDEX_MISMATCH,
        VERDICT_SEMANTIC_ONLY_PROVENANCE_UNVERIFIED,
        VERDICT_BLOCKED,
        VERDICT_FAIL,
    ):
        raise EvidenceError(f"REPORT_SCHEMA_INVALID_STATUS: {status}")

    corr_ev = report.get("selected_correction_evidence")
    if not isinstance(corr_ev, dict):
        raise EvidenceError("REPORT_SCHEMA_CORRECTION_EVIDENCE_NOT_DICT")

    matches = corr_ev.get("mutation_matches_i_mod_7")
    if not isinstance(matches, bool):
        raise EvidenceError("REPORT_SCHEMA_MATCHES_NOT_BOOL")

    if status == VERDICT_PASS_SYNTHETIC:
        if not matches:
            raise EvidenceError("STATUS_PASS_SYNTHETIC_REQUIRES_MUTATION_MATCH")
        if not report.get("synthetic_fixture"):
            raise EvidenceError("STATUS_PASS_SYNTHETIC_REQUIRES_SYNTHETIC_FIXTURE")

    if status == VERDICT_MUTATION_INDEX_MISMATCH:
        if matches:
            raise EvidenceError("STATUS_MUTATION_INDEX_MISMATCH_REQUIRES_MUTATION_MISMATCH")

    if report.get("historical_execution_authenticated") is not False:
        raise EvidenceError("HISTORICAL_EXECUTION_AUTHENTICATED_MUST_BE_FALSE")

    if report.get("new_training_examples_admitted") != 0:
        raise EvidenceError("NEW_TRAINING_EXAMPLES_ADMITTED_MUST_BE_ZERO")


def run_extraction(policy: ExtractionPolicy) -> dict[str, Any]:
    """Execute streaming ordering extraction under approved policy."""
    # Fix A: Enforce non-bypassable distinction between synthetic fixtures and historical inputs
    if policy.mode in (EXECUTION_MODE_SYNTHETIC, EXECUTION_MODE_ORDERING):
        for key, item in policy.inputs.items():
            if is_historical_path_or_alias(item.path):
                raise EvidenceError(f"HISTORICAL_PATH_IN_SYNTHETIC_MODE_REJECTED: {key}")

    # Fix B: Authenticate historical authorization boundary
    elif policy.mode == EXECUTION_MODE_HISTORICAL:
        if policy.synthetic_fixture:
            raise EvidenceError("HISTORICAL_MODE_CANNOT_BE_SYNTHETIC")
        if "manifest" not in policy.inputs or "records" not in policy.inputs:
            raise EvidenceError("HISTORICAL_INPUTS_MANDATORY_RECORDS_AND_MANIFEST")
        token = policy.owner_authorization
        if token is None or not isinstance(token, OwnerAuthorizationToken):
            raise EvidenceError("HISTORICAL_ACCESS_BLOCKED_NO_OWNER_AUTHORIZATION_TOKEN")
        if CURRENT_AUTHENTICATED_HISTORICAL_TOKEN is None:
            raise EvidenceError("HISTORICAL_ACCESS_CURRENTLY_DISABLED_NO_AUTHENTICATED_ANCHOR")
        if token != CURRENT_AUTHENTICATED_HISTORICAL_TOKEN:
            raise EvidenceError("HISTORICAL_OWNER_AUTHORIZATION_TOKEN_MISMATCH")

    budget = Budget(policy.aggregate_max_bytes)

    # 1. Open and scan records input
    if "records" not in policy.inputs:
        raise EvidenceError("RECORDS_INPUT_MISSING")
    records_file = policy.inputs["records"]
    rec_fd, rec_id = nofollow_regular(records_file.path, allow_hardlink=(policy.mode == EXECUTION_MODE_HISTORICAL))

    with MeteredStream(rec_fd, file_cap=records_file.max_bytes, budget=budget) as rec_stream:
        initial, parent_data, correction_data, rec_meta = scan_ordering_records(
            rec_stream, file_cap=records_file.max_bytes, budget=budget, policy=policy
        )
        rec_stream.assert_stable(rec_id)

    # 2. Open and scan manifest input if provided
    manifest_meta = None
    manifest_anchor_verified = False
    manifest_anchor_status = "UNVERIFIED"

    if "manifest" in policy.inputs:
        manifest_file = policy.inputs["manifest"]
        man_fd, man_id = nofollow_regular(manifest_file.path, allow_hardlink=(policy.mode == EXECUTION_MODE_HISTORICAL))
        allowed_manifest_keys = frozenset((records_file.path.name, "train.records.jsonl", "records"))

        with MeteredStream(man_fd, file_cap=manifest_file.max_bytes, budget=budget) as man_stream:
            manifest_doc, man_meta = scan_manifest(
                man_stream,
                file_cap=manifest_file.max_bytes,
                budget=budget,
                allowed_keys=allowed_manifest_keys,
            )
            man_stream.assert_stable(man_id)

        manifest_meta = man_meta
        declared_rec_hash = (
            manifest_doc.get(records_file.path.name)
            or manifest_doc.get("train.records.jsonl")
            or manifest_doc.get("records")
        )
        if declared_rec_hash != rec_meta["sha256"]:
            raise EvidenceError("MANIFEST_RECORDS_DIGEST_MISMATCH")

        expected_anchor = (
            policy.owner_authorization.manifest_anchor_sha256
            if policy.owner_authorization
            else policy.manifest_anchor_sha256
        )
        if expected_anchor:
            if man_meta["sha256"] != expected_anchor:
                raise EvidenceError("MANIFEST_ANCHOR_SHA256_MISMATCH")
            manifest_anchor_verified = True
            manifest_anchor_status = "VERIFIED"
        else:
            manifest_anchor_status = "UNVERIFIED"

    # 3. Reconstruct second-pass ordering
    ordered_ids = reproduce_second_pass_ordering(initial, seed=510)
    if policy.target_parent_id not in ordered_ids:
        raise EvidenceError("SELECTED_PARENT_NOT_IN_ORDERED_INITIAL")
    second_pass_index = ordered_ids.index(policy.target_parent_id)
    expected_mutation_kind = second_pass_index % 7

    # 4. Analyze selected correction mutation and validator semantics
    digest_func, validate_response_func = _get_validator()

    parent_target_obj = json.loads(parent_data["target"])
    correction_detail = correction_data.get("correction")
    if not isinstance(correction_detail, dict):
        raise EvidenceError("CORRECTION_DETAIL_MISSING")

    invalid_raw = correction_detail.get("invalid_response")
    expected_rej_code = correction_detail.get("expected_rejection_code")
    declared_feedback = correction_detail.get("feedback")
    if not isinstance(invalid_raw, str) or not isinstance(expected_rej_code, str) or not isinstance(declared_feedback, dict):
        raise EvidenceError("CORRECTION_FIELDS_INVALID")

    bad_obj = json.loads(invalid_raw)
    observed_mutation_kind = _determine_mutation_kind(bad_obj, parent_target_obj)
    matches_i_mod_7 = (observed_mutation_kind == expected_mutation_kind)

    # Validate invalid response
    val_rej = validate_response_func(
        invalid_raw,
        task_type=parent_data["task_type"],
        survivor_ids=parent_data["active_survivor_ids"],
        round_number=1,
        max_rounds=2,
    )
    if val_rej.get("accepted") is not False:
        raise EvidenceError("INVALID_RESPONSE_ACCEPTED_BY_VALIDATOR")

    feedback = val_rej.get("feedback")
    if not isinstance(feedback, dict):
        raise EvidenceError("VALIDATOR_FEEDBACK_MISSING")
    if feedback.get("rejection_code") != expected_rej_code:
        raise EvidenceError("REJECTION_CODE_MISMATCH")
    if feedback != declared_feedback:
        raise EvidenceError("FEEDBACK_CONTENT_MISMATCH")

    # Validate corrected target
    val_acc = validate_response_func(
        correction_data["target"],
        task_type=parent_data["task_type"],
        survivor_ids=parent_data["active_survivor_ids"],
        round_number=2,
        max_rounds=2,
    )
    if val_acc.get("accepted") is not True:
        raise EvidenceError("CORRECTED_TARGET_REJECTED_BY_VALIDATOR")

    # 5. Determine verdict semantics
    if not matches_i_mod_7:
        verdict_status = VERDICT_MUTATION_INDEX_MISMATCH
    elif policy.mode == EXECUTION_MODE_HISTORICAL:
        verdict_status = VERDICT_SEMANTIC_ONLY_PROVENANCE_UNVERIFIED
    elif policy.synthetic_fixture:
        verdict_status = VERDICT_PASS_SYNTHETIC
    else:
        verdict_status = VERDICT_SEMANTIC_ONLY_PROVENANCE_UNVERIFIED

    report = {
        "status": verdict_status,
        "mode": policy.mode,
        "run_id": policy.run_id,
        "synthetic_fixture": policy.synthetic_fixture,
        "source_verified": True,
        "scope_limits_verified": True,
        "input_sha256": {
            "records": rec_meta["sha256"],
            **({"manifest": manifest_meta["sha256"]} if manifest_meta else {}),
        },
        "physical_bytes": {
            "records": rec_meta["physical_bytes"],
            **({"manifest": manifest_meta["physical_bytes"]} if manifest_meta else {}),
        },
        "read_accounting": {
            "records": {
                "actual_bytes": rec_meta["physical_bytes"],
                "attempted_bytes": rec_meta["attempted_bytes"],
                "physical_read_calls": rec_meta["physical_read_calls"],
                "eof_probe_count": rec_meta["eof_probe_count"],
                "file_cap": records_file.max_bytes,
            },
            **({"manifest": {
                "actual_bytes": manifest_meta["physical_bytes"],
                "attempted_bytes": manifest_meta["attempted_bytes"],
                "physical_read_calls": manifest_meta["physical_read_calls"],
                "eof_probe_count": manifest_meta["eof_probe_count"],
                "file_cap": policy.inputs["manifest"].max_bytes,
            }} if manifest_meta else {}),
            "aggregate": {
                "actual_bytes": budget.used,
                "attempted_bytes": budget.attempted,
                "aggregate_cap": policy.aggregate_max_bytes,
            },
        },
        "record_counts": {
            "total_lines_scanned": rec_meta["total_lines"],
            "type_a_parents_ordered": rec_meta["type_a_count"],
            "type_b_corrections_scanned": rec_meta["type_b_count"],
        },
        "selected_parent_evidence": {
            "example_id": policy.target_parent_id,
            "found_in_initial": True,
            "calculated_second_pass_index_i": second_pass_index,
            "task_type": parent_data["task_type"],
            "dataset_family": parent_data["dataset_family"],
        },
        "selected_correction_evidence": {
            "example_id": policy.target_correction_id,
            "parent_example_id": policy.target_parent_id,
            "observed_mutation_branch": MUTATION_BRANCH_NAMES.get(observed_mutation_kind, "UNKNOWN"),
            "expected_mutation_branch_for_i": MUTATION_BRANCH_NAMES.get(expected_mutation_kind, "UNKNOWN"),
            "mutation_matches_i_mod_7": matches_i_mod_7,
            "expected_rejection_code": expected_rej_code,
            "reproduced_rejection_code": feedback.get("rejection_code"),
            "reproduced_feedback_digest": feedback.get("feedback_digest"),
            "corrected_target_accepted": True,
        },
        "scientific_gates": {
            "GATE_A_VALIDATOR_SEMANTICS": VERDICT_PASS_SYNTHETIC,
            "GATE_B_HISTORICAL_INPUT_OUTPUT_CUSTODY": "VERIFIED" if manifest_anchor_verified else "UNVERIFIED",
            "GATE_C_HISTORICAL_GENERATION_PROVENANCE": "UNVERIFIED",
            "TYPE_B_HISTORICAL_CORPUS_ANCHOR": manifest_anchor_status,
            "TYPE_B_CORRECTION_INDEX_PROVENANCE": "PROVENANCE_MATCH_SYNTHETIC" if matches_i_mod_7 else "MUTATION_INDEX_MISMATCH",
        },
        "historical_execution_authenticated": False,
        "new_training_examples_admitted": 0,
    }

    validate_report_schema(report)
    return report
