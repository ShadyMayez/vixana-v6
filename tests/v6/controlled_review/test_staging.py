"""Actual scratch file attacks. Races are scheduled around real read syscalls."""
import copy
import errno
import fcntl
import os
from pathlib import Path
import socket
import pytest
from backend.automl.v6.stage2_governance.common import GovernanceError
from backend.automl.v6.controlled_review.staging import create_generated_stage, verified_snapshot, GeneratedStage, _write_atomic
from backend.automl.v6.controlled_review.linux import open_beneath


@pytest.fixture
def stage():
    with create_generated_stage() as stage:
        yield stage


def test_original_bytes_and_sealed_snapshot(stage):
    raw=(stage.root/stage.source_name).read_bytes()
    fd=verified_snapshot(stage,stage.files[0])
    try:
        assert os.read(fd,len(raw)+1)==raw
        with pytest.raises(OSError) as error: os.write(fd,b'changed')
        assert error.value.errno==errno.EPERM
        with pytest.raises(OSError): os.ftruncate(fd,0)
        assert fcntl.fcntl(fd,fcntl.F_GET_SEALS)==15
    finally: os.close(fd)


@pytest.mark.parametrize('path',['/absolute/decoy','../outside.txt','nested/../../outside.txt','./generated.arff','a//b','a\x00b'])
def test_path_escape(stage,path):
    with pytest.raises(GovernanceError): open_beneath(stage.root_fd,path)


def test_symlink_and_magiclink_rejected(stage):
    outside=Path(stage._temp.name)/'outside.txt';outside.write_text('synthetic decoy')
    (stage.root/'link.txt').symlink_to(outside)
    (stage.root/'nested').symlink_to(outside.parent,target_is_directory=True)
    for path in ['link.txt','nested/outside.txt']:
        with pytest.raises(GovernanceError,match='OPENAT2_REJECTED'): open_beneath(stage.root_fd,path)


@pytest.mark.parametrize('kind',['fifo','socket','directory','hardlink','symlink'])
def test_inode_substitution(stage,kind):
    file=stage.root/stage.source_name;file.unlink()
    sock=None
    if kind=='fifo': os.mkfifo(file)
    elif kind=='socket': sock=socket.socket(socket.AF_UNIX);sock.bind(str(file))
    elif kind=='directory': file.mkdir()
    else:
        outside=Path(stage._temp.name)/'substitute.txt';outside.write_text('synthetic substitute')
        if kind=='hardlink': os.link(outside,file)
        else: file.symlink_to(outside)
    try:
        with pytest.raises(GovernanceError): verified_snapshot(stage,stage.files[0])
    finally:
        if sock: sock.close()


@pytest.mark.parametrize('size',[1,524289])
def test_truncated_and_oversized(stage,size):
    file=stage.root/stage.source_name;file.chmod(0o600)
    with file.open('r+b') as stream: stream.truncate(size)
    with pytest.raises(GovernanceError,match='SOURCE_SIZE_MISMATCH'): verified_snapshot(stage,stage.files[0])


def test_unexpected_name_and_invalid_fd(stage):
    item=copy.deepcopy(stage.files[0]);item['name']='payload.exe'
    with pytest.raises(GovernanceError,match='UNSUPPORTED_STAGED_PATH'): verified_snapshot(stage,item)
    with pytest.raises(GovernanceError,match='INVALID_ROOT_FD'): open_beneath(-1,'generated.arff')
    fd=os.dup(stage.root_fd);os.close(fd)
    with pytest.raises(GovernanceError,match='OPENAT2_REJECTED'): open_beneath(fd,'generated.arff')
    with pytest.raises(GovernanceError,match='GENERATED_STAGE_FACTORY_REQUIRED'): GeneratedStage('/arbitrary/path')


@pytest.mark.parametrize('attack',['root_rename','parent_rename','file_replace','file_mutate'])
def test_actual_mutation_during_read(stage,monkeypatch,attack):
    read=os.read
    fired=False
    old=stage.root.with_name('old-root')
    old_parent=Path(stage._temp.name).with_name('old-'+Path(stage._temp.name).name)
    def racing_read(fd,size):
        nonlocal fired
        data=read(fd,size)
        if not fired:
            fired=True
            if attack=='root_rename':
                stage.root.rename(old);stage.root.mkdir()
            elif attack=='parent_rename':
                Path(stage._temp.name).rename(old_parent);Path(stage._temp.name).mkdir()
            elif attack=='file_replace':
                path=stage.root/stage.source_name;replacement=stage.root/'replacement.arff'
                replacement.write_bytes(path.read_bytes());replacement.replace(path)
            else:
                path=stage.root/stage.source_name;path.chmod(0o600)
                with path.open('r+b') as stream: stream.write(b'X')
        return data
    monkeypatch.setattr(os,'read',racing_read)
    try:
        with pytest.raises(GovernanceError): verified_snapshot(stage,stage.files[0])
        assert fired
    finally:
        if attack=='root_rename': stage.root.rmdir();old.rename(stage.root)
        if attack=='parent_rename': Path(stage._temp.name).rmdir();old_parent.rename(stage._temp.name)


def test_replacement_before_open(stage):
    file=stage.root/stage.source_name;raw=file.read_bytes();file.unlink();file.write_bytes(raw)
    with pytest.raises(GovernanceError,match='SOURCE_IDENTITY_MISMATCH'): verified_snapshot(stage,stage.files[0])


def test_digest_cannot_be_omitted_or_forged(stage):
    for bad in ['', '0'*64]:
        record=copy.deepcopy(stage.files[0]);record['sha256']=bad
        with pytest.raises(GovernanceError): verified_snapshot(stage,record)


def test_atomic_stage_refuses_overwrite_and_cleans_partial(stage,monkeypatch):
    original=(stage.root/stage.source_name).read_bytes()
    with pytest.raises(FileExistsError): _write_atomic(stage.root_fd,stage.source_name,b'new')
    assert (stage.root/stage.source_name).read_bytes()==original
    assert not (stage.root/('.pending-'+stage.source_name)).exists()
    write=os.write
    def partial(fd,data):
        write(fd,data[:1])
        raise OSError(errno.ENOSPC,'synthetic interrupted write')
    monkeypatch.setattr(os,'write',partial)
    with pytest.raises(OSError): _write_atomic(stage.root_fd,'new.txt',b'synthetic')
    assert not (stage.root/'new.txt').exists() and not (stage.root/'.pending-new.txt').exists()


def test_snapshot_survives_later_original_mutation(stage):
    original=(stage.root/stage.source_name).read_bytes()
    fd=verified_snapshot(stage,stage.files[0])
    try:
        source=stage.root/stage.source_name;source.chmod(0o600);source.write_bytes(b'changed synthetic original')
        assert os.read(fd,len(original)+1)==original
        with pytest.raises(GovernanceError): verified_snapshot(stage,stage.files[0])
    finally: os.close(fd)


def test_scratch_parent_symlink_rejected(tmp_path):
    import uuid
    link=Path('/tmp')/('vixana-review-run-'+uuid.uuid4().hex)
    link.symlink_to(tmp_path,target_is_directory=True)
    try:
        with pytest.raises(GovernanceError,match='OPENAT2_REJECTED'):
            create_generated_stage(_scratch_parent=str(link))
        assert list(tmp_path.iterdir())==[]
    finally: link.unlink()
