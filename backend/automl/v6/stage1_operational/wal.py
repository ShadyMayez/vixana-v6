"""
Vixana V6 — Durable Write-Ahead Ledger (WAL) Engine
STEP_ID: VIXANA_V6_DESIGN2_GATE4_STAGE1_SYNTHETIC_OPERATIONAL_BOUNDARY_BUILD1

Implements durable, append-only transaction logging with cryptographic record
chaining, CRC32 integrity verification, fsync durability, single-writer locking,
and crash recovery replay for host authority commitments.
"""

import os
import fcntl
import struct
import zlib
import hashlib
import threading
from typing import List, Tuple, Optional, Dict, Any

WAL_MAGIC = b"VXWAL01\x00"  # 8 bytes
HEADER_SIZE = 92             # 8 magic + 8 seq + 4 type + 4 len + 32 prev_hash + 32 payload_hash + 4 crc32

RECORD_TYPE_GENESIS = 0
RECORD_TYPE_SEAL = 1
RECORD_TYPE_LEDGER_HEAD = 2
RECORD_TYPE_SNAPSHOT = 3

MAX_PAYLOAD_SIZE = 4 * 1024 * 1024  # 4 MiB limit per transaction


class WALError(Exception):
    """Base exception for WAL failures."""
    pass


class WALCorruptionError(WALError):
    """Raised when unrecoverable historical corruption is detected in the WAL."""
    pass


class WALRecord:
    def __init__(
        self,
        seq: int,
        record_type: int,
        prev_hash: bytes,
        payload_sha256: bytes,
        payload: bytes,
        record_hash: bytes
    ):
        self.seq = seq
        self.record_type = record_type
        self.prev_hash = prev_hash
        self.payload_sha256 = payload_sha256
        self.payload = payload
        self.record_hash = record_hash

    def __repr__(self) -> str:
        return f"<WALRecord seq={self.seq} type={self.record_type} len={len(self.payload)} hash={self.record_hash.hex()[:8]}>"


class DurableWAL:
    def __init__(self, wal_dir: str):
        self.wal_dir = os.path.abspath(wal_dir)
        os.makedirs(self.wal_dir, mode=0o700, exist_ok=True)
        self.wal_path = os.path.join(self.wal_dir, "active.wal")
        self.lock_path = os.path.join(self.wal_dir, "wal.lock")
        self.commit_path = os.path.join(self.wal_dir, "committed.head")
        self._mutex = threading.RLock()
        self._poisoned = False
        self._committed_offset = 0
        self._committed_hash = b"\x00" * 32
        
        self._lock_fd: Optional[int] = None
        self._wal_file = None
        self.last_seq = 0
        self.last_record_hash = b"\x00" * 32
        self.records: List[WALRecord] = []
        
        self._acquire_lock()
        try:
            self._open_and_recover()
        except BaseException:
            self.close()
            raise

    def _acquire_lock(self):
        """Acquire exclusive non-blocking file lock."""
        self._lock_fd = os.open(self.lock_path, os.O_CREAT | os.O_RDWR, 0o600)
        try:
            fcntl.flock(self._lock_fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except (BlockingIOError, OSError) as e:
            os.close(self._lock_fd)
            self._lock_fd = None
            raise WALError(f"CONCURRENT_WRITER_CONFLICT: Failed to acquire WAL lock on {self.lock_path}: {e}")

    def _open_and_recover(self):
        """Open WAL file and perform recovery replay."""
        # A separately fsynced watermark distinguishes acknowledged bytes from
        # an interrupted append. This is crash integrity, not same-UID anti-rollback.
        if os.path.exists(self.commit_path):
            with open(self.commit_path, "rb") as marker:
                raw_marker = marker.read(41)
            if len(raw_marker) != 40:
                raise WALCorruptionError("WAL_CORRUPTION_DETECTED: Invalid commit watermark")
            self._committed_offset = struct.unpack(">Q", raw_marker[:8])[0]
            self._committed_hash = raw_marker[8:]
        file_exists = os.path.exists(self.wal_path)
        if self._committed_offset and (not file_exists or os.path.getsize(self.wal_path) < self._committed_offset):
            raise WALCorruptionError("WAL_CORRUPTION_DETECTED: Committed bytes are missing")
        self._wal_file = open(self.wal_path, "a+b", buffering=0)
        
        if file_exists and os.path.getsize(self.wal_path) > 0:
            self.records = self._replay_and_verify()
            if self.records:
                self.last_seq = self.records[-1].seq
                self.last_record_hash = self.records[-1].record_hash
            else:
                self.last_seq = 0
                self.last_record_hash = b"\x00" * 32
        else:
            self.last_seq = 0
            self.last_record_hash = b"\x00" * 32

        # Migrate only a successfully verified legacy WAL. An ambiguous full
        # trailing header without a watermark is rejected rather than discarded.
        self._write_commit_watermark()

    def _write_commit_watermark(self):
        os.fdatasync(self._wal_file.fileno())
        offset = self._wal_file.seek(0, os.SEEK_END)
        temporary = self.commit_path + ".tmp"
        fd = os.open(temporary, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(fd, "wb") as marker:
            marker.write(struct.pack(">Q", offset) + self.last_record_hash)
            marker.flush()
            os.fsync(marker.fileno())
        os.replace(temporary, self.commit_path)
        self.sync_directory()
        self._committed_offset = offset
        self._committed_hash = self.last_record_hash

    def _replay_and_verify(self) -> List[WALRecord]:
        """Replay all frames from active.wal, verify CRC32 and hash chain, repair torn frames."""
        records = []
        self._wal_file.seek(0)
        raw = self._wal_file.read()
        offset = 0
        file_len = len(raw)
        last_hash = b"\x00" * 32
        expected_seq = 1

        while offset < file_len:
            frame_start = offset
            # Check if remaining bytes are fewer than header size
            if file_len - offset < HEADER_SIZE:
                # Torn frame at end of file -> truncate
                self._truncate_file(frame_start)
                break

            header = raw[offset:offset + HEADER_SIZE]
            magic = header[0:8]
            if magic != WAL_MAGIC:
                raise WALCorruptionError(f"WAL_CORRUPTION_DETECTED: Invalid magic at offset {offset}")

            seq, rec_type, plen = struct.unpack(">QII", header[8:24])
            prev_hash = header[24:56]
            payload_sha = header[56:88]
            expected_crc = struct.unpack(">I", header[88:92])[0]

            if plen > MAX_PAYLOAD_SIZE:
                raise WALCorruptionError(f"WAL_CORRUPTION_DETECTED: Frame payload size {plen} exceeds maximum limit")

            total_frame_len = 92 + plen
            if file_len - offset < total_frame_len:
                if not os.path.exists(self.commit_path):
                    raise WALCorruptionError("WAL_CORRUPTION_DETECTED: Ambiguous legacy trailing frame")
                # Only bytes beyond the acknowledged boundary may be repaired.
                self._truncate_file(frame_start)
                break

            payload = raw[offset + 92:offset + total_frame_len]
            
            # Verify CRC32 over header fields + payload
            computed_crc = zlib.crc32(header[0:88] + payload) & 0xFFFFFFFF
            if computed_crc != expected_crc:
                raise WALCorruptionError(f"WAL_CORRUPTION_DETECTED: CRC mismatch at offset {offset}")

            # Verify sequence continuity
            if seq != expected_seq:
                raise WALCorruptionError(f"WAL_CORRUPTION_DETECTED: Sequence discontinuity: got {seq}, expected {expected_seq}")

            # Verify hash chain
            if prev_hash != last_hash:
                raise WALCorruptionError(f"WAL_CORRUPTION_DETECTED: Hash chain broken at seq {seq}")

            # Verify payload SHA-256
            if hashlib.sha256(payload).digest() != payload_sha:
                raise WALCorruptionError(f"WAL_CORRUPTION_DETECTED: Payload SHA-256 mismatch at seq {seq}")

            record_hash = hashlib.sha256(header + payload).digest()
            rec = WALRecord(seq, rec_type, prev_hash, payload_sha, payload, record_hash)
            records.append(rec)

            last_hash = record_hash
            expected_seq += 1
            offset += total_frame_len
            if offset == self._committed_offset and record_hash != self._committed_hash:
                raise WALCorruptionError("WAL_CORRUPTION_DETECTED: Commit watermark hash mismatch")
            if frame_start < self._committed_offset < offset:
                raise WALCorruptionError("WAL_CORRUPTION_DETECTED: Commit boundary is not a frame boundary")

        return records

    def _truncate_file(self, valid_len: int):
        """Truncate active.wal to the last verified valid offset."""
        if valid_len < self._committed_offset:
            raise WALCorruptionError("WAL_CORRUPTION_DETECTED: Refusing to truncate committed bytes")
        self._wal_file.seek(valid_len)
        self._wal_file.truncate(valid_len)
        os.fdatasync(self._wal_file.fileno())

    def append(self, record_type: int, payload: bytes) -> WALRecord:
        """Atomically append a transaction record, sync to disk, and return record."""
        with self._mutex:
            if self._poisoned:
                raise WALError("WAL_WRITE_FAILED: Reopen and recover before another append")
            try:
                return self._append_locked(record_type, payload)
            except (OSError, WALError):
                self._poisoned = True
                raise

    def _append_locked(self, record_type: int, payload: bytes) -> WALRecord:
        if not isinstance(payload, bytes):
            raise ValueError("Payload must be bytes")
        if len(payload) > MAX_PAYLOAD_SIZE:
            raise ValueError(f"Payload size {len(payload)} exceeds maximum {MAX_PAYLOAD_SIZE}")

        next_seq = self.last_seq + 1
        plen = len(payload)
        payload_sha = hashlib.sha256(payload).digest()
        prev_hash = self.last_record_hash

        # Construct frame header fields (88 bytes)
        hdr_prefix = WAL_MAGIC + struct.pack(">QII", next_seq, record_type, plen) + prev_hash + payload_sha
        assert len(hdr_prefix) == 88, f"Header prefix length {len(hdr_prefix)} != 88"

        # Compute CRC32 over header prefix + payload
        crc = zlib.crc32(hdr_prefix + payload) & 0xFFFFFFFF
        header = hdr_prefix + struct.pack(">I", crc)
        assert len(header) == 92, f"Total header length {len(header)} != 92"

        frame = header + payload
        record_hash = hashlib.sha256(frame).digest()

        # Write frame to file and sync
        self._wal_file.seek(0, os.SEEK_END)
        remaining = memoryview(frame)
        while remaining:
            written = self._wal_file.write(remaining)
            if not written:
                raise WALError("WAL_WRITE_FAILED: Short write made no progress")
            remaining = remaining[written:]
        self._wal_file.flush()
        os.fdatasync(self._wal_file.fileno())

        # Update in-memory state
        record = WALRecord(next_seq, record_type, prev_hash, payload_sha, payload, record_hash)
        self.records.append(record)
        self.last_seq = next_seq
        self.last_record_hash = record_hash
        self._write_commit_watermark()
        return record

    def sync_directory(self):
        """Ensure filesystem directory metadata is synced to disk."""
        dir_fd = os.open(self.wal_dir, os.O_RDONLY | os.O_DIRECTORY)
        try:
            os.fsync(dir_fd)
        finally:
            os.close(dir_fd)

    def close(self):
        """Flush, close WAL file, and release lock."""
        if self._wal_file and not self._wal_file.closed:
            self._wal_file.flush()
            try:
                os.fdatasync(self._wal_file.fileno())
            except OSError:
                pass
            self._wal_file.close()
        if self._lock_fd is not None:
            try:
                fcntl.flock(self._lock_fd, fcntl.LOCK_UN)
            except OSError:
                pass
            os.close(self._lock_fd)
            self._lock_fd = None
