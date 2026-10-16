"""Separate Rice ZIP review child; reuse the accepted native supervisor policy.

Network acquisition is never imported here. Only a pinned, hashed ZIP reaches
notice/member inspection. No synthetic authority objects or model code.
"""
import fcntl
import encodings.utf_16_be  # RFC 8785 key ordering must not lazily import after Landlock.
import hashlib
import json
import os
from pathlib import Path
import re
import selectors
import signal
import stat
import subprocess
import sys
import time
import uuid
from dataclasses import asdict

from backend.automl.v6.stage2_governance.common import require, GovernanceError, CANONICAL_VERSION
from backend.automl.v6.stage2_governance.frozen import load_verifier, SOURCE
from backend.automl.v6.stage2_governance.native import host_preflight, kernel_evidence, _ctl
from backend.automl.v6.controlled_review import linux
from backend.automl.v6.controlled_review.staging import identity, directory_identity
from .zip_gate import NoticeFirstZip
from .content import inspect_arff

MAX_OUTPUT=32768
MODES=('notice','content','probe','timeout','output','kernel_failure')
FILENAME='rice-distribution.zip'
DECISION='STAGE-2-RICE-SEALED-ZIP-NOTICE-AUTH'


def validate_record(record):
    require(type(record) is dict and record.get('dataset_id')=='uci:545' and
            type(record.get('owner_decision')) is str and record.get('owner_decision')==DECISION and
            record.get('action')=='ZIP_NOTICE_REVIEW_ONLY',
            'RICE_REVIEW_SCOPE_REQUIRED')
    require(record.get('canonicalization_version',CANONICAL_VERSION)==CANONICAL_VERSION,
            'CANONICALIZATION_VERSION_MISMATCH')
    kind=record.get('source_kind')
    require(kind in {'PUBLISHER','SYNTHETIC'},'CUSTODY_KIND_REQUIRED')
    prefix='custody' if kind=='PUBLISHER' else 'synthetic'
    require(type(record.get('root_relative')) is str and
            re.fullmatch(r'artifacts/rice-review-'+prefix+r'-[0-9a-f]{32}',record['root_relative']),
            'CUSTODY_PATH_REJECTED')
    require(record.get('filename')==FILENAME and type(record.get('size')) is int and
            22<=record['size']<=524288 and type(record.get('sha256')) is str and
            re.fullmatch('[0-9a-f]{64}',record['sha256']), 'CUSTODY_RECORD_INVALID')


def validate_root(repo_fd,root_fd,record):
    require(directory_identity(root_fd)==record['root_identity'],'CUSTODY_ROOT_REPLACED')
    current=linux.open_beneath(repo_fd,record['root_relative'],os.O_PATH|os.O_DIRECTORY)
    try:
        require(directory_identity(current)==record['root_identity'],'CUSTODY_ROOT_REPLACED')
    finally: os.close(current)


def snapshot(repo_fd,root_fd,record):
    validate_root(repo_fd,root_fd,record)
    leaf=linux.open_beneath(root_fd,FILENAME)
    output=-1
    try:
        before=os.fstat(leaf)
        expected=record['file_identity']
        observed=identity(before)
        require(stat.S_ISREG(before.st_mode) and before.st_nlink==1 and
                stat.S_IMODE(before.st_mode)==0o400 and before.st_uid==os.getuid(), 'UNSAFE_CUSTODY_INODE')
        # The empty unshare user map presents host-owned files as overflow UID.
        # Host owner is checked by the parent. Compare every other exact field;
        # explicitly report both UID views instead of editing the original log.
        require({k:v for k,v in observed.items() if k!='uid'}==
                {k:v for k,v in expected.items() if k!='uid'},'CUSTODY_IDENTITY_MISMATCH')
        require(before.st_size==record['size'],'CUSTODY_SIZE_MISMATCH')
        output=os.memfd_create('vixana-rice-zip-snapshot',os.MFD_CLOEXEC|os.MFD_ALLOW_SEALING)
        hasher=hashlib.sha256()
        total=0
        while True:
            chunk=os.read(leaf,min(16384,524289-total))
            if not chunk: break
            total+=len(chunk)
            require(total<=524288,'CUSTODY_SIZE_LIMIT')
            hasher.update(chunk)
            view=memoryview(chunk)
            while view:
                n=os.write(output,view)
                require(n>0,'SHORT_SNAPSHOT_WRITE')
                view=view[n:]
        require(total==record['size'] and hasher.hexdigest()==record['sha256'],'CUSTODY_DIGEST_MISMATCH')
        require(identity(os.fstat(leaf))==observed,'CUSTODY_MUTATED')
        rebound=linux.open_beneath(root_fd,FILENAME)
        try: require(identity(os.fstat(rebound))==observed,'CUSTODY_REPLACED')
        finally: os.close(rebound)
        validate_root(repo_fd,root_fd,record)
        seals=fcntl.F_SEAL_WRITE|fcntl.F_SEAL_GROW|fcntl.F_SEAL_SHRINK|fcntl.F_SEAL_SEAL
        fcntl.fcntl(output,fcntl.F_ADD_SEALS,seals)
        require(fcntl.fcntl(output,fcntl.F_GET_SEALS)==seals,'SNAPSHOT_SEAL_UNQUALIFIED')
        os.lseek(output,0,os.SEEK_SET)
        result=output
        output=-1
        return result
    finally:
        os.close(leaf)
        if output>=0: os.close(output)


def child(mode,unit,parent_net,payload):
    require(mode in MODES and len(payload)<=16384,'INVALID_REVIEW_REQUEST')
    record=json.loads(payload)
    validate_record(record)
    repo_fd=os.open(Path(__file__).resolve().parents[4],os.O_PATH|os.O_DIRECTORY|os.O_NOFOLLOW)
    root_fd=linux.open_beneath(repo_fd,record['root_relative'],os.O_RDONLY|os.O_DIRECTORY)
    validate_root(repo_fd,root_fd,record)
    evidence={'kernel':kernel_evidence(unit,parent_net),'host':host_preflight(),
              'uid_mapping':Path('/proc/self/uid_map').read_text(),
              'host_uid':record['file_identity']['uid'],'namespace_uid':os.getuid()}
    require(evidence['uid_mapping'].strip()=='' and os.getuid()==65534,'NAMESPACE_UID_MAPPING_UNQUALIFIED')
    load_verifier()
    runtime_fd=os.open(SOURCE,os.O_PATH|os.O_NOFOLLOW)
    # Open a real outside descriptor as a closure probe; never a data source.
    leak=os.open('/etc/hostname',os.O_RDONLY)
    allowed={0,1,2,repo_fd,root_fd,runtime_fd}
    for name in os.listdir('/proc/self/fd'):
        fd=int(name)
        if fd not in allowed:
            try: os.close(fd)
            except OSError: pass
    try:
        if mode=='kernel_failure': linux.restrict_filesystem(-1,-1)
        evidence['filesystem']=linux.restrict_filesystem(root_fd,runtime_fd)
    finally: os.close(runtime_fd)
    denials={}
    for key,path,flags in [('outside_read','/etc/hostname',os.O_RDONLY),
                           ('custody_write',str(Path.cwd()/record['root_relative']/FILENAME),os.O_WRONLY)]:
        try: fd=os.open(path,flags)
        except PermissionError: denials[key]='EACCES'
        else:
            os.close(fd)
            raise GovernanceError('FILESYSTEM_BOUNDARY_BYPASS')
    try: os.read(leak,1)
    except OSError as exc:
        require(exc.errno==9,'FD_CLOSURE_UNQUALIFIED')
        denials['inherited_fd']='EBADF'
    else: raise GovernanceError('FD_CLOSURE_UNQUALIFIED')
    if mode=='timeout': time.sleep(3)
    if mode=='output':
        for _ in range(64): os.write(1,b'x'*1024)
    fd=snapshot(repo_fd,root_fd,record)
    try:
        raw=os.read(fd,record['size']+1)
        require(hashlib.sha256(raw).hexdigest()==record['sha256'],'SNAPSHOT_READ_MISMATCH')
        gate=NoticeFirstZip(raw)
        notice=gate.notice()
        result={'dataset_id':'uci:545','source_kind':record['source_kind'],
                'archive_sha256':gate.archive_sha256,'inventory':[asdict(m) for m in gate.members],
                'notice_bytes':len(notice),'notice_sha256':hashlib.sha256(notice).hexdigest(),
                'notice_text':notice.decode('utf-8',errors='strict') if mode=='notice' else None,
                'snapshot_sealed':True,'arff_decompressed':False}
        if mode=='content':
            finding=record.get('notice_review',{})
            gate.record_notice_review(finding.get('archive_sha256'),finding.get('notice_sha256'),finding.get('finding'))
            arff=gate.arff()
            result['arff_decompressed']=True
            result['content']=inspect_arff(arff)
        elif mode not in {'notice','probe'}: raise GovernanceError('INVALID_REVIEW_MODE')
        result['access_order']=gate.access_order
        rechecked=snapshot(repo_fd,root_fd,record)
        os.close(rechecked)
        result.update(custody_rechecked=True,source_rights='UNVERIFIED',physical_row_hr1='NOT_ACCEPTED',
                      reserved_examples='832_HOLD',reserved_split_non_overlap='UNVERIFIED',
                      prospective_dataset_admission='BLOCKED',new_training_examples_admitted=0,
                      stage3='NOT_AUTHORIZED',fine_tuning='NOT_AUTHORIZED')
        print(json.dumps({'kernel_and_filesystem':evidence,'denials':denials,'review':result}),flush=True)
    finally: os.close(fd)
    os._exit(0)


def run_native_zip(mode,record,timeout=30):
    validate_record(record)
    require(mode in MODES and type(timeout) in {int,float} and .25<=timeout<=30,'INVALID_REVIEW_REQUEST')
    payload=json.dumps(record,separators=(',',':'))
    require(len(payload)<=16384,'REVIEW_METADATA_LIMIT')
    repo_fd=os.open(Path(__file__).resolve().parents[4],os.O_PATH|os.O_DIRECTORY|os.O_NOFOLLOW)
    root_fd=linux.open_beneath(repo_fd,record['root_relative'],os.O_RDONLY|os.O_DIRECTORY)
    try:
        validate_root(repo_fd,root_fd,record)
        require(stat.S_IMODE(os.fstat(root_fd).st_mode)==0o700 and os.fstat(root_fd).st_uid==os.getuid(),
                'PRIVATE_CUSTODY_REQUIRED')
        leaf=linux.open_beneath(root_fd,FILENAME)
        try:
            st=os.fstat(leaf)
            require(st.st_uid==os.getuid() and identity(st)==record['file_identity'],'HOST_CUSTODY_IDENTITY_MISMATCH')
        finally: os.close(leaf)
        host=host_preflight()
        lock=os.open(f'/run/user/{os.getuid()}/vixana-stage2-qualification.lock',os.O_RDWR|os.O_CREAT|os.O_NOFOLLOW,0o600)
        try:
            fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
            return _run(mode,timeout,'vixana-rice-'+uuid.uuid4().hex+'.scope',payload,host)
        finally: os.close(lock)
    finally:
        os.close(root_fd)
        os.close(repo_fd)

def _run(mode, timeout, unit, scratch, host):
    command = ['systemd-run', '--user', '--scope', '--quiet', '--unit=' + unit,
               '-p', 'MemoryMax=512M', '-p', 'MemorySwapMax=0', '-p', 'TasksMax=16',
               '-p', 'CPUQuota=100%', '-p', 'CPUQuotaPeriodSec=100ms', '-p', 'RuntimeMaxSec=30s',
               'unshare', '-U', '-n', sys.executable, '-m', 'backend.automl.v6.rice_review.native',
               '--child', mode, unit, os.readlink('/proc/self/ns/net'), scratch]
    env = os.environ.copy()
    env.update(OPENBLAS_NUM_THREADS='1', OMP_NUM_THREADS='1', MKL_NUM_THREADS='1', PYTHONDONTWRITEBYTECODE='1')
    output = bytearray()
    start = time.monotonic()
    reason = None
    proc = subprocess.Popen(command, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL,
                            start_new_session=True, cwd=Path(__file__).resolve().parents[4], env=env)
    try:
        with selectors.DefaultSelector() as selector:
            selector.register(proc.stdout, selectors.EVENT_READ)
            while selector.get_map() and reason is None:
                if time.monotonic() - start >= timeout:
                    reason = 'WALL_TIMEOUT'
                    break
                for key, _ in selector.select(0.05):
                    data = os.read(key.fd, 4096)
                    if not data:
                        selector.unregister(key.fileobj)
                        continue
                    room = MAX_OUTPUT - len(output)
                    output.extend(data[:room])
                    if len(data) > room:
                        reason = 'PARENT_OUTPUT_LIMIT'
                        break
        if reason is None:
            try:
                proc.wait(timeout=max(0.01, timeout - (time.monotonic() - start)))
            except subprocess.TimeoutExpired:
                reason = 'WALL_TIMEOUT'
    finally:
        try:
            _ctl('stop', unit)
        finally:
            if proc.poll() is None:
                try:
                    os.killpg(proc.pid, signal.SIGKILL)
                except ProcessLookupError:
                    pass
            proc.wait(timeout=3)
            proc.stdout.close()
            _ctl('reset-failed', unit)
            state = _ctl('show', unit, '-p', 'ActiveState', '-p', 'ControlGroup').stdout
    cleanup = 'ActiveState=inactive' in state and 'ControlGroup=\n' in state
    return {'mode': mode, 'unit': unit, 'command': command, 'host_preflight': host,
            'returncode': proc.returncode, 'wall_seconds': time.monotonic() - start,
            'output_bytes': len(output), 'output': output.decode(errors='replace'), 'cleanup_verified': cleanup,
            'status': 'CLEANUP_UNQUALIFIED' if not cleanup else reason or
            ('NATIVE_PATH_EXECUTED' if proc.returncode == 0 else 'NATIVE_PATH_UNQUALIFIED')}


if __name__=='__main__':
    try:
        require(len(sys.argv)==6 and sys.argv[1]=='--child','FIXED_CHILD_ENTRY_REQUIRED')
        child(*sys.argv[2:])
    except BaseException as exc:
        # No traceback or raw parser exception: it may contain actual row values.
        frames=[]
        tb=exc.__traceback__
        while tb is not None and len(frames)<12:
            frames.append({'module':tb.tb_frame.f_code.co_filename.split('/')[-1],
                           'function':tb.tb_frame.f_code.co_name,'line':tb.tb_lineno})
            tb=tb.tb_next
        print(json.dumps({'status':'RICE_REVIEW_REJECTED','code':getattr(exc,'code',type(exc).__name__),
                          'frames_without_source_or_values':frames,'new_training_examples_admitted':0}),flush=True)
        os._exit(2)

