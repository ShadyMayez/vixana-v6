"""Generated staging and pinned-descriptor custody. Never accepts real source paths."""
from dataclasses import asdict
import fcntl
import hashlib
import os
from pathlib import Path
import re
import stat
import shutil
import uuid
import time
from types import SimpleNamespace
from backend.automl.v6.stage2_governance.common import require, GovernanceError
from backend.automl.v6.stage2_governance.generated import GeneratorSpec, generate
from backend.automl.v6.stage2_governance.profile import QualificationProfile
from .linux import open_beneath

MAX_SOURCE = 524288
MAX_NOTICE = 8192
ALLOWED_NAMES = re.compile(r'[A-Za-z0-9_-]{1,64}\.(arff|csv|txt)\Z')


def identity(st):
    return {'dev': str(st.st_dev), 'ino': str(st.st_ino), 'size': st.st_size, 'mtime_ns': str(st.st_mtime_ns),
            'ctime_ns': str(st.st_ctime_ns), 'mode': st.st_mode, 'nlink': st.st_nlink, 'uid': st.st_uid}


def directory_identity(fd):
    st = os.fstat(fd)
    require(stat.S_ISDIR(st.st_mode), 'INVALID_ROOT_FD')
    return [str(st.st_dev), str(st.st_ino)]


class GeneratedStage:
    """Only factory-created scratch directories; no caller-specified root."""
    def __init__(self, *args, **kwargs):
        raise GovernanceError('GENERATED_STAGE_FACTORY_REQUIRED')

    def validate_root(self):
        parent = open_beneath(self._container_fd, self._child_name, os.O_PATH | os.O_DIRECTORY)
        try:
            require(directory_identity(parent) == directory_identity(self.parent_fd), 'STAGING_PARENT_REPLACED')
        finally:
            os.close(parent)
        require(directory_identity(self.root_fd) == self.root_identity, 'STAGING_ROOT_REPLACED')
        fd = open_beneath(self.parent_fd, 'staging', os.O_PATH | os.O_DIRECTORY)
        try:
            require(directory_identity(fd) == self.root_identity, 'STAGING_ROOT_REPLACED')
        finally:
            os.close(fd)

    def close(self):
        for name in ('root_fd', 'parent_fd'):
            fd = getattr(self, name, -1)
            if fd >= 0:
                os.close(fd)
                setattr(self, name, -1)
        try:
            shutil.rmtree(self._child_name, dir_fd=self._container_fd)
        finally:
            os.close(self._container_fd)

    def __enter__(self):
        return self

    def __exit__(self, *args):
        self.close()


def _write_atomic(root_fd, name, raw):
    require(ALLOWED_NAMES.fullmatch(name) is not None and type(raw) is bytes, 'INVALID_STAGED_FILE')
    temporary = '.pending-' + name
    fd = os.open(temporary, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW | os.O_CLOEXEC,
                 0o600, dir_fd=root_fd)
    try:
        view = memoryview(raw)
        while view:
            n = os.write(fd, view)
            require(n > 0, 'SHORT_STAGE_WRITE')
            view = view[n:]
        os.fsync(fd)
        os.fchmod(fd, 0o400)
    except BaseException:
        os.unlink(temporary, dir_fd=root_fd)
        raise
    finally:
        os.close(fd)
    try:
        # No replacement of an existing staged name, even during a race.
        os.link(temporary, name, src_dir_fd=root_fd, dst_dir_fd=root_fd, follow_symlinks=False)
    finally:
        os.unlink(temporary, dir_fd=root_fd)
    os.fsync(root_fd)


def create_generated_stage(spec=GeneratorSpec(500, 5, 0), *, _scratch_parent=None):
    require(type(spec) is GeneratorSpec, 'GENERATED_SPEC_REQUIRED')
    raw, schema = generate(spec, QualificationProfile())
    stage = object.__new__(GeneratedStage)
    require(_scratch_parent is None or (type(_scratch_parent) is str and re.fullmatch(r'/tmp/vixana-review-run-[A-Za-z0-9_-]+', _scratch_parent)), 'INVALID_SCRATCH_PARENT')
    tmp_fd = os.open('/tmp', os.O_PATH | os.O_DIRECTORY | os.O_NOFOLLOW | os.O_CLOEXEC)
    if _scratch_parent:
        try:
            stage._container_fd = open_beneath(tmp_fd, _scratch_parent.removeprefix('/tmp/'), os.O_PATH | os.O_DIRECTORY)
        finally:
            os.close(tmp_fd)
    else:
        stage._container_fd = tmp_fd
    stage._child_name = 'vixana-controlled-' + uuid.uuid4().hex
    os.mkdir(stage._child_name, mode=0o700, dir_fd=stage._container_fd)
    stage._temp = SimpleNamespace(name=str(Path(_scratch_parent or '/tmp') / stage._child_name))
    stage.parent_fd = stage.root_fd = -1
    try:
        stage.parent_fd = open_beneath(stage._container_fd, stage._child_name, os.O_PATH | os.O_DIRECTORY)
        os.mkdir('staging', mode=0o700, dir_fd=stage.parent_fd)
        stage.root_fd = open_beneath(stage.parent_fd, 'staging', os.O_RDONLY | os.O_DIRECTORY)
        stage.root_identity = directory_identity(stage.root_fd)
        stage.root = Path(stage._temp.name) / 'staging'
        stage.schema = schema
        stage.spec = spec
        stage.acquired_at = int(time.time())
        stage.source_name = 'generated.arff' if spec.format == 'WEKA_ARFF' else 'generated.csv'
        generated = {stage.source_name: raw, 'notice.txt': b'SYNTHETIC NOTICE ONLY. No publisher rights or attribution certification.\n'}
        stage.files = []
        for name, content in generated.items():
            _write_atomic(stage.root_fd, name, content)
            fd = open_beneath(stage.root_fd, name)
            try:
                st = os.fstat(fd)
                require(stat.S_ISREG(st.st_mode) and st.st_nlink == 1, 'INVALID_STAGED_FILE')
                stage.files.append({'name': name, 'size': len(content), 'sha256': hashlib.sha256(content).hexdigest(),
                                    'identity': identity(st)})
            finally:
                os.close(fd)
        stage.validate_root()
        return stage
    except BaseException:
        stage.close()
        raise


def verified_snapshot(stage, record):
    """Hash/read once into a sealed memfd; recheck descriptor and directory entry.

    Digest, identity and size must come from separately verified test custody.
    Every failure closes the snapshot. Exact original bytes are returned only
    after all checks; mutation after return cannot change the sealed snapshot.
    """
    require(type(stage) is GeneratedStage and type(record) is dict, 'TYPED_STAGING_REQUIRED')
    require(set(record) == {'name', 'size', 'sha256', 'identity'}, 'MALFORMED_FILE_RECORD')
    name = record['name']
    require(type(name) is str and ALLOWED_NAMES.fullmatch(name) is not None, 'UNSUPPORTED_STAGED_PATH')
    limit = MAX_NOTICE if name.endswith('.txt') else MAX_SOURCE
    require(type(record['size']) is int and 0 < record['size'] <= limit, 'SOURCE_SIZE_LIMIT')
    require(type(record['sha256']) is str and re.fullmatch('[0-9a-f]{64}', record['sha256']), 'MISSING_SOURCE_DIGEST')
    leaf = snapshot = -1
    try:
        stage.validate_root()
        leaf = open_beneath(stage.root_fd, name)
        before = os.fstat(leaf)
        require(stat.S_ISREG(before.st_mode) and before.st_nlink == 1 and before.st_uid == os.getuid(), 'UNSUPPORTED_INODE_TYPE')
        require(before.st_size == record['size'] and before.st_size <= limit, 'SOURCE_SIZE_MISMATCH')
        require(identity(before) == record['identity'], 'SOURCE_IDENTITY_MISMATCH')
        snapshot = os.memfd_create('vixana-synthetic-snapshot', os.MFD_CLOEXEC | os.MFD_ALLOW_SEALING)
        hasher = hashlib.sha256()
        total = 0
        while True:
            chunk = os.read(leaf, min(16384, limit + 1 - total))
            if not chunk:
                break
            total += len(chunk)
            require(total <= limit, 'SOURCE_SIZE_LIMIT')
            hasher.update(chunk)
            view = memoryview(chunk)
            while view:
                written = os.write(snapshot, view)
                require(written > 0, 'SHORT_SNAPSHOT_WRITE')
                view = view[written:]
        require(total == record['size'], 'SOURCE_SIZE_MISMATCH')
        require(hasher.hexdigest() == record['sha256'], 'SOURCE_DIGEST_MISMATCH')
        require(identity(os.fstat(leaf)) == record['identity'], 'SOURCE_MUTATED_DURING_REVIEW')
        rebound = open_beneath(stage.root_fd, name)
        try:
            require(identity(os.fstat(rebound)) == record['identity'], 'SOURCE_REPLACED_DURING_REVIEW')
        finally:
            os.close(rebound)
        stage.validate_root()
        seals = fcntl.F_SEAL_WRITE | fcntl.F_SEAL_GROW | fcntl.F_SEAL_SHRINK | fcntl.F_SEAL_SEAL
        fcntl.fcntl(snapshot, fcntl.F_ADD_SEALS, seals)
        require(fcntl.fcntl(snapshot, fcntl.F_GET_SEALS) == seals, 'SNAPSHOT_SEAL_UNQUALIFIED')
        os.lseek(snapshot, 0, os.SEEK_SET)
        result = snapshot
        snapshot = -1
        return result
    except OSError as exc:
        raise GovernanceError('STAGED_IO_REJECTED', f'errno={exc.errno}') from exc
    finally:
        if leaf >= 0:
            os.close(leaf)
        if snapshot >= 0:
            os.close(snapshot)
