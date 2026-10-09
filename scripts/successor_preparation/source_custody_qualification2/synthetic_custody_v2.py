"""Linux-only, synthetic-only custody remediation; no network or production imports.

Threat model: this process exclusively owns an opened root directory via advisory flock.
All child operations use no-follow directory descriptors. Hostile privileged mutation of
an already-open directory inode is outside this synthetic qualification.
"""
from __future__ import annotations

from dataclasses import dataclass
import fcntl
import hashlib
import json
import os
from pathlib import Path
import secrets
import stat
from typing import Iterable

DIR_FLAGS = os.O_RDONLY | os.O_DIRECTORY | os.O_CLOEXEC | os.O_NOFOLLOW
FILE_FLAGS = os.O_CLOEXEC | os.O_NOFOLLOW


class CustodyError(ValueError):
    pass


@dataclass(frozen=True)
class SourceContext:
    synthetic_id: str
    version: str
    endpoint: str
    acquisition_epoch: str
    representation: str

    def validate(self) -> None:
        if any(type(x) is not str or not x for x in self.__dict__.values()):
            raise CustodyError("complete synthetic context required")
        if not self.synthetic_id.startswith("synthetic:") or not self.endpoint.startswith("synthetic://"):
            raise CustodyError("non-synthetic source forbidden")

    def key(self) -> str:
        self.validate()
        raw = json.dumps(self.__dict__, sort_keys=True, separators=(",", ":")).encode()
        return hashlib.sha256(raw).hexdigest()


def _write_all(fd: int, data: bytes) -> None:
    view = memoryview(data)
    while view:
        written = os.write(fd, view)
        if written <= 0:
            raise OSError("short filesystem write")
        view = view[written:]


def _open_root(root: Path) -> int:
    raw = os.fspath(root)
    if '..' in Path(raw).parts:
        raise CustodyError("parent path traversal forbidden")
    absolute = os.path.abspath(raw)
    parts = Path(absolute).parts[1:]
    if not parts:
        raise CustodyError("filesystem root is not a custody directory")
    fd = os.open('/', DIR_FLAGS)
    try:
        for index, part in enumerate(parts):
            if index == len(parts) - 1:
                try:
                    os.mkdir(part, 0o700, dir_fd=fd)
                    os.fsync(fd)
                except FileExistsError:
                    pass
            next_fd = os.open(part, DIR_FLAGS, dir_fd=fd)
            os.close(fd)
            fd = next_fd
        return fd
    except BaseException:
        os.close(fd)
        raise


def _child_dir(parent_fd: int, name: str) -> int:
    try:
        os.mkdir(name, 0o700, dir_fd=parent_fd)
        os.fsync(parent_fd)
    except FileExistsError:
        pass
    return os.open(name, DIR_FLAGS, dir_fd=parent_fd)


def _read_json(directory_fd: int, name: str) -> dict | None:
    try:
        fd = os.open(name, os.O_RDONLY | FILE_FLAGS, dir_fd=directory_fd)
    except FileNotFoundError:
        return None
    try:
        if not stat.S_ISREG(os.fstat(fd).st_mode):
            raise CustodyError("nonregular evidence file")
        with os.fdopen(fd, 'rb', closefd=False) as file:
            data = file.read(65537)
            if len(data) > 65536 or file.read(1):
                raise CustodyError("evidence file exceeds bound")
        value = json.loads(data)
        if type(value) is not dict:
            raise CustodyError("malformed evidence record")
        return value
    finally:
        os.close(fd)


def _json_bytes(value: dict) -> bytes:
    data = (json.dumps(value, sort_keys=True, separators=(",", ":")) + '\n').encode()
    if len(data) > 65536:
        raise CustodyError("evidence record exceeds bound")
    return data


def _atomic_json(directory_fd: int, name: str, value: dict, *, exclusive: bool) -> None:
    stage = '.record-' + secrets.token_hex(16)
    try:
        fd = os.open(stage, os.O_WRONLY | os.O_CREAT | os.O_EXCL | FILE_FLAGS, 0o600, dir_fd=directory_fd)
        try:
            _write_all(fd, _json_bytes(value))
            os.fsync(fd)
        finally:
            os.close(fd)
        if exclusive:
            os.link(stage, name, src_dir_fd=directory_fd, dst_dir_fd=directory_fd, follow_symlinks=False)
        else:
            os.replace(stage, name, src_dir_fd=directory_fd, dst_dir_fd=directory_fd)
        os.fsync(directory_fd)
    finally:
        try:
            os.unlink(stage, dir_fd=directory_fd)
        except FileNotFoundError:
            pass


def _cleanup_record_stages(directory_fd: int) -> None:
    for name in os.listdir(directory_fd):
        if name.startswith('.record-'):
            mode = os.stat(name, dir_fd=directory_fd, follow_symlinks=False).st_mode
            if not (stat.S_ISREG(mode) or stat.S_ISLNK(mode)):
                raise CustodyError("unsafe record stage")
            os.unlink(name, dir_fd=directory_fd)
    os.fsync(directory_fd)


class SyntheticCustody:
    def __init__(self, root: Path) -> None:
        self.root_fd = _open_root(root)
        self.lock_fd = None
        self.blobs_fd = self.tmp_fd = self.attempts_fd = self.receipts_fd = None
        try:
            self.lock_fd = os.open('.custody.lock', os.O_RDWR | os.O_CREAT | FILE_FLAGS, 0o600, dir_fd=self.root_fd)
            fcntl.flock(self.lock_fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
            self.blobs_fd = _child_dir(self.root_fd, 'blobs')
            self.tmp_fd = _child_dir(self.root_fd, 'tmp')
            self.attempts_fd = _child_dir(self.root_fd, 'attempts')
            self.receipts_fd = _child_dir(self.root_fd, 'receipts')
            # The exclusive lock makes startup cleanup safe against another instance.
            _cleanup_record_stages(self.attempts_fd)
            _cleanup_record_stages(self.receipts_fd)
            for name in os.listdir(self.tmp_fd):
                if not name.startswith('.stage-'):
                    raise CustodyError("unknown temporary entry")
                mode = os.stat(name, dir_fd=self.tmp_fd, follow_symlinks=False).st_mode
                if not (stat.S_ISREG(mode) or stat.S_ISLNK(mode)):
                    raise CustodyError("unsafe temporary entry")
                os.unlink(name, dir_fd=self.tmp_fd)
            os.fsync(self.tmp_fd)
            referenced = set()
            for name in os.listdir(self.receipts_fd):
                if not name.endswith('.json'):
                    raise CustodyError("unknown receipt entry")
                receipt = _read_json(self.receipts_fd, name)
                if receipt is None or receipt.get('sha256') is None:
                    raise CustodyError("malformed receipt")
                referenced.add(receipt['sha256'])
            for name in os.listdir(self.blobs_fd):
                if name not in referenced:
                    mode = os.stat(name, dir_fd=self.blobs_fd, follow_symlinks=False).st_mode
                    if not (stat.S_ISREG(mode) or stat.S_ISLNK(mode)):
                        raise CustodyError("unsafe blob entry")
                    os.unlink(name, dir_fd=self.blobs_fd)
            os.fsync(self.blobs_fd)
        except BaseException:
            self.close()
            raise

    def close(self) -> None:
        for name in ('receipts_fd','attempts_fd','tmp_fd','blobs_fd','lock_fd','root_fd'):
            fd = getattr(self, name, None)
            if fd is not None:
                os.close(fd)
                setattr(self, name, None)

    def __enter__(self) -> 'SyntheticCustody':
        return self

    def __exit__(self, *_: object) -> None:
        self.close()

    def _attempt_name(self, context: SourceContext, attempt: int) -> str:
        if type(attempt) is not int or attempt < 1:
            raise CustodyError("positive attempt ID required")
        return context.key() + '-' + str(attempt) + '.json'

    def get_attempt(self, context: SourceContext, attempt: int) -> dict | None:
        value = _read_json(self.attempts_fd, self._attempt_name(context, attempt))
        if value is not None and (value.get('context_key') != context.key() or value.get('attempt') != attempt):
            raise CustodyError("attempt record identity mismatch")
        return value

    def list_attempts(self, context: SourceContext) -> list[dict]:
        prefix = context.key() + '-'
        values = []
        for name in sorted(os.listdir(self.attempts_fd)):
            if name.startswith(prefix) and name.endswith('.json'):
                attempt = int(name[len(prefix):-5])
                values.append(self.get_attempt(context, attempt))
        return values

    def _verify_blob(self, sha256: str, expected_bytes: int, expected_sha512: str) -> None:
        if type(sha256) is not str or len(sha256) != 64 or any(c not in '0123456789abcdef' for c in sha256):
            raise CustodyError("invalid blob identity")
        try:
            fd = os.open(sha256, os.O_RDONLY | FILE_FLAGS, dir_fd=self.blobs_fd)
        except OSError as exc:
            raise CustodyError("unsafe or absent retained blob") from exc
        try:
            info = os.fstat(fd)
            if not stat.S_ISREG(info.st_mode) or info.st_size != expected_bytes:
                raise CustodyError("retained blob type/size mismatch")
            h256, h512 = hashlib.sha256(), hashlib.sha512()
            while block := os.read(fd, 65536):
                h256.update(block); h512.update(block)
            if h256.hexdigest() != sha256 or h512.hexdigest() != expected_sha512:
                raise CustodyError("retained blob hash mismatch")
        finally:
            os.close(fd)

    def get(self, context: SourceContext) -> dict | None:
        key = context.key()
        receipt = _read_json(self.receipts_fd, key + '.json')
        if receipt is None:
            return None
        if receipt.get('context_key') != key or receipt.get('context') != context.__dict__ or receipt.get('transfer_complete') is not True:
            raise CustodyError("receipt context/completion mismatch")
        attempt = self.get_attempt(context, receipt.get('attempt'))
        if attempt is None or attempt.get('state') != 'COMPLETED' or attempt.get('sha256') != receipt.get('sha256'):
            raise CustodyError("receipt lacks completed attempt")
        self._verify_blob(receipt['sha256'], receipt['bytes'], receipt['sha512'])
        return receipt

    def ingest(self, context: SourceContext, chunks: Iterable[bytes], *, expected_bytes: int,
               max_bytes: int, expected_sha256: str, attempt: int, complete: bool = True) -> dict:
        context.validate()
        attempt_name = self._attempt_name(context, attempt)
        if type(expected_bytes) is not int or type(max_bytes) is not int or min(expected_bytes,max_bytes) < 0 or expected_bytes > max_bytes:
            raise CustodyError("invalid byte bounds")
        if type(expected_sha256) is not str or len(expected_sha256) != 64 or any(c not in '0123456789abcdef' for c in expected_sha256):
            raise CustodyError("invalid expected SHA-256")
        if type(complete) is not bool:
            raise CustodyError("completion flag must be bool")
        key = context.key()
        reserved = {'schema_version':'synthetic-attempt/2','context_key':key,'attempt':attempt,'state':'RESERVED',
                    'expected_bytes':expected_bytes,'max_bytes':max_bytes,'expected_sha256':expected_sha256}
        try:
            _atomic_json(self.attempts_fd, attempt_name, reserved, exclusive=True)
        except FileExistsError as exc:
            raise CustodyError("attempt identity already reserved") from exc
        # Reservation is durable before the iterator is advanced.
        stage = '.stage-' + secrets.token_hex(16)
        stage_fd = None
        count = 0
        h256,h512 = hashlib.sha256(),hashlib.sha512()
        try:
            existing = self.get(context)
            if existing is not None and (existing['sha256'] != expected_sha256 or existing['bytes'] != expected_bytes):
                raise CustodyError("conflicting receipt for source context")
            stage_fd = os.open(stage, os.O_WRONLY | os.O_CREAT | os.O_EXCL | FILE_FLAGS, 0o600, dir_fd=self.tmp_fd)
            for chunk in chunks:
                if type(chunk) is not bytes:
                    raise CustodyError("non-byte stream chunk")
                count += len(chunk)
                if count > max_bytes or count > expected_bytes:
                    raise CustodyError("byte bound exceeded during read")
                _write_all(stage_fd,chunk)
                h256.update(chunk);h512.update(chunk)
            os.fsync(stage_fd)
            os.close(stage_fd);stage_fd=None
            if not complete or count != expected_bytes:
                raise CustodyError("incomplete or truncated transfer")
            if h256.hexdigest() != expected_sha256:
                raise CustodyError("source hash mismatch")
            if existing is None:
                try:
                    os.link(stage, expected_sha256, src_dir_fd=self.tmp_fd, dst_dir_fd=self.blobs_fd, follow_symlinks=False)
                except FileExistsError:
                    self._verify_blob(expected_sha256,count,h512.hexdigest())
                os.fsync(self.blobs_fd)
            else:
                self._verify_blob(existing['sha256'],existing['bytes'],existing['sha512'])
            completed = {**reserved,'state':'COMPLETED','bytes':count,'sha256':expected_sha256,'sha512':h512.hexdigest(),
                         'receipt_disposition':'DUPLICATE' if existing is not None else 'NEW'}
            _atomic_json(self.attempts_fd,attempt_name,completed,exclusive=False)
            if existing is not None:
                return {**existing,'disposition':'DUPLICATE','verified_attempt':attempt}
            receipt = {'schema_version':'synthetic-custody-receipt/2','context':context.__dict__,'context_key':key,
                       'bytes':count,'sha256':expected_sha256,'sha512':h512.hexdigest(),'attempt':attempt,
                       'representation_boundary':context.representation,'transfer_complete':True,
                       'authority':'SYNTHETIC_ONLY_NONHISTORICAL'}
            _atomic_json(self.receipts_fd,key+'.json',receipt,exclusive=True)
            self.get(context)
            return {**receipt,'disposition':'NEW'}
        except BaseException as exc:
            current = self.get_attempt(context,attempt)
            if current is not None and current.get('state') == 'RESERVED':
                failed = {**reserved,'state':'INTERRUPTED' if isinstance(exc,(OSError,KeyboardInterrupt)) else 'FAILED',
                          'reason':type(exc).__name__,'bytes_observed':count}
                try:
                    _atomic_json(self.attempts_fd,attempt_name,failed,exclusive=False)
                except BaseException:
                    pass  # RESERVED remains non-reusable and cannot support a receipt.
            raise
        finally:
            if stage_fd is not None:
                os.close(stage_fd)
            try:
                os.unlink(stage,dir_fd=self.tmp_fd)
                os.fsync(self.tmp_fd)
            except FileNotFoundError:
                pass
