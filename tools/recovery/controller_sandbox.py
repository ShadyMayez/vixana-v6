"""Prepare and qualify the R31 import-only sandbox; default never imports V6.

Reuse the fixed R21 Ubuntu runtime subset and R22 BPF structure. Gate 1 needs a
separately recorded exact-manifest Science/owner decision and a passing inert
qualification receipt. Gate 2/3 are not executable through this launcher.
"""
from __future__ import annotations
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import selectors
import signal
import subprocess
import time
from .r31_runtime import OCI_SHA256

MODULES = frozenset('backend.automl.v6'+suffix for suffix in ('', '.authorization', '.bounded_improvement_controller',
    '.canonical', '.contracts', '.decision_trace', '.lineage', '.metric_registry', '.policies', '.scientific_integrity', '.trial_authority'))
LAUNCHER_PATHS=('tools/recovery/controller_sandbox.py','tools/recovery/controller_sandbox_child.py',
                'tools/recovery/r31_seccomp.py','tools/recovery/r31_runtime.py',
                'deploy/stage2/seccomp_exec_guard.py')
MODES=('inert','kernel','import_refusal','audit_refusal','memory','fds','cpu','wall','closed_stdio_wall','output')
LIMITS=dict(cpu_seconds=2,memory_bytes=256*1024**2,file_descriptors=32,wall_seconds=6,output_bytes=65536)
BASELINE='f624a5a8d7247b741ed6757d573b2f00f6ff07a1'
OWNER_INSTRUCTION_SHA256='b70aace60c0b93bef56c2da0bb4a8c0f83327646b5a20ba25cb0e8aa4bdad35b'
PREVIOUS_PROPOSAL_SHA256='1812670127b8f4ca09cde74e54fa9694792f29f2549107394aebb95e9d6aca32'
OWNER_DECISION_PATH='docs/engineering/recovery/R31_GATE1_OWNER_GOVERNANCE_DECISION.md'
OWNER_SCOPE='single controller import; no construction or method calls'
OWNER_RISKS=('unobserved successful real import', 'trusted quiescent host writers',
             'absolute sitecustomize symlink', 'limited native syscall observations')

OWNER_INSTRUCTION_SHA256_GATE2='c03ba146774ae178d164addf0aa13797091efc9920e259618ba4aa9c36aba80c'
GATE1_PROPOSAL_SHA256='c47eeb1a143d4c812becacff70a96a6f4f8e8ca43767d8aa4748b3df8bf77d69'
OWNER_DECISION_PATH_GATE2='docs/engineering/recovery/R31_GATE2_OWNER_GOVERNANCE_DECISION.md'
OWNER_SCOPE_GATE2='zero-fit controller construction; no method calls or fitting'
OWNER_RISKS_GATE2=('unobserved successful real construction', 'trusted quiescent host writers',
                   'absolute sitecustomize symlink', 'limited native syscall observations',
                   'ephemeral in-memory simulation secrets')

GATE2_PROPOSAL_SHA256='a265fa4d5724c0c38f2119358c30c44d97efd708e7ff13975d7a68b63afe3374'
OWNER_INSTRUCTION_SHA256_GATE3='074a7f50b1f7766531844243ff73ac04d8a82c7fac4b0adf4ff43dbec150842a'
OWNER_DECISION_PATH_GATE3='docs/engineering/recovery/R31_GATE3_OWNER_GOVERNANCE_DECISION.md'
OWNER_SCOPE_GATE3='selected non-fitting controller behavior; no physical fitting or candidate evaluation'
OWNER_RISKS_GATE3=('unobserved real non-fitting behavior', 'trusted quiescent host writers',
                   'absolute sitecustomize symlink', 'limited native syscall observations',
                   'ephemeral in-memory simulation secrets')


def sha(raw):return hashlib.sha256(raw).hexdigest()
def encoded(value):return (json.dumps(value,sort_keys=True,indent=2)+'\n').encode()
def git(repo,*args):return subprocess.check_output(['git','-C',str(repo),*args])


def write_new(path,raw):
    with path.open('xb') as stream:
        stream.write(raw);stream.flush();os.fsync(stream.fileno())
    directory=os.open(path.parent,os.O_RDONLY|os.O_DIRECTORY)
    try:os.fsync(directory)
    finally:os.close(directory)


def verify_runtime(root):
    if root.is_symlink():raise ValueError('runtime symlink')
    raw=(root/'R31_RUNTIME_MANIFEST.json').read_bytes();manifest=json.loads(raw)
    if manifest.get('oci_sha256')!=OCI_SHA256 or manifest.get('numpy_included') is not False or manifest.get('vixana_source_included') is not False:
        raise ValueError('controller runtime scope differs')
    files=manifest['files'];seen=set()
    for path in root.rglob('*'):
        name=path.relative_to(root).as_posix()
        if name=='R31_RUNTIME_MANIFEST.json':continue
        item=files.get(name)
        if path.is_symlink():
            if item is None or item['type']!='symlink' or os.readlink(path)!=item['target']:raise ValueError('runtime link changed')
            seen.add(name)
        elif path.is_file():
            if item is None or item['type']!='file' or sha(path.read_bytes())!=item['sha256']:raise ValueError('runtime file changed')
            seen.add(name)
        elif not path.is_dir():raise ValueError('runtime special file')
    if seen!={name for name,item in files.items() if item['type'] in ('file','symlink')}:raise ValueError('runtime inventory mismatch')
    return manifest,sha(raw)


def prepare(repo: Path, runtime: Path, output: Path, *, gate='gate2'):
    repo=repo.resolve();runtime=runtime.resolve();output=output.absolute()
    if not output.resolve().is_relative_to(repo/'artifacts/r31') or output.exists():raise ValueError('new repository-owned output required')
    manifest,runtime_sha=verify_runtime(runtime)
    head=git(repo,'rev-parse','HEAD').decode().strip();tree=git(repo,'rev-parse','HEAD^{tree}').decode().strip()
    paths={'backend/__init__.py','backend/automl/__init__.py'}
    for name in MODULES:
        paths.add(name.replace('.','/')+('/__init__.py' if name=='backend.automl.v6' else '.py'))
    source={}
    for path in sorted(paths):
        raw=git(repo,'show',head+':'+path)
        if raw!=git(repo,'show',BASELINE+':'+path) or (repo/path).read_bytes()!=raw:raise ValueError('protected accepted source drift')
        source[path]=raw
    launcher={path:(repo/path).read_bytes() for path in LAUNCHER_PATHS}
    committed=True
    for path,raw in launcher.items():
        result=subprocess.run(['git','-C',str(repo),'show',head+':'+path],capture_output=True)
        if result.returncode or result.stdout!=raw:committed=False
    output.mkdir(parents=True,mode=0o700)
    for subtree,values in (('source',source),('launcher',launcher)):
        for path,raw in values.items():
            dest=output/subtree/path;dest.parent.mkdir(parents=True,exist_ok=True);write_new(dest,raw);dest.chmod(0o444)
    readable={'/source/'+path for path in source}
    # Only interpreter stdlib and RFC8785 may be opened after audit activation.
    for path,item in manifest['files'].items():
        if item['type']=='file' and (path.startswith('usr/lib/python3.12/') or path.startswith('opt/vixana/venv/lib/python3.12/site-packages/rfc8785/')):
            readable.add('/'+path)
    if gate == 'gate1':
        gate_schema = 'vixana.r31.controller-import-sandbox/1'
        gate_id = 'GATE_1_IMPORT_ONLY'
        gate2_auth = False
        gate3_auth = False
        dec_path = OWNER_DECISION_PATH
        instr_sha = OWNER_INSTRUCTION_SHA256
        prev_prop = PREVIOUS_PROPOSAL_SHA256
    elif gate == 'gate2':
        gate_schema = 'vixana.r31.controller-constructor-sandbox/1'
        gate_id = 'GATE_2_CONSTRUCTOR_ONLY'
        gate2_auth = True
        gate3_auth = False
        dec_path = OWNER_DECISION_PATH_GATE2
        instr_sha = OWNER_INSTRUCTION_SHA256_GATE2
        prev_prop = GATE1_PROPOSAL_SHA256
    elif gate == 'gate3':
        gate_schema = 'vixana.r31.controller-behavior-sandbox/1'
        gate_id = 'GATE_3_NON_FITTING_BEHAVIOR'
        gate2_auth = True
        gate3_auth = True
        dec_path = OWNER_DECISION_PATH_GATE3
        instr_sha = OWNER_INSTRUCTION_SHA256_GATE3
        prev_prop = GATE2_PROPOSAL_SHA256
    else:
        raise ValueError(f'unknown gate: {gate}')
    proposal=dict(schema=gate_schema,gate=gate_id,source_commit=head,source_tree=tree,
        source_files={path:sha(raw) for path,raw in source.items()},allowed_v6_modules=sorted(MODULES),
        launcher_files={path:sha(raw) for path,raw in launcher.items()},launcher_committed=committed,
        runtime_manifest_sha256=runtime_sha,runtime_oci_sha256=OCI_SHA256,
        interpreter='/usr/bin/python3.12',interpreter_sha256=manifest['files']['usr/bin/python3.12']['sha256'],
        bubblewrap_sha256=sha(Path('/usr/bin/bwrap').read_bytes()),limits=LIMITS,
        readable_files=sorted(readable),synthetic_modes=list(MODES),gate2_authorized=gate2_auth,gate3_authorized=gate3_auth,
        restrictions=['read-only root/source','no host mounts','network/pid/ipc/uts/user namespaces',
                      'post-initialization seccomp','exact V6 and third-party import allowlist','bounded external output/wall clock'],
        runtime_location=str(runtime),approval_model='OWNER_SCIENTIFIC_SELF_REVIEW',
        owner_decision_path=dec_path,source_instruction_sha256=instr_sha,
        previous_proposal_sha256=prev_prop)
    write_new(output/'launcher/manifest.json',encoded(proposal))
    write_new(output/'proposal.json',encoded(proposal))
    return {'proposal_sha256':sha(encoded(proposal)),'output':str(output),'launcher_committed':committed,'gate':gate_id}


def verify_package(package):
    raw=(package/'proposal.json').read_bytes();proposal=json.loads(raw)
    if (package/'launcher/manifest.json').read_bytes()!=raw:raise ValueError('child manifest drift')
    gate = proposal.get('gate')
    if gate == 'GATE_1_IMPORT_ONLY':
        if (set(proposal['allowed_v6_modules'])!=MODULES or
                proposal['limits']!=LIMITS or proposal.get('approval_model')!='OWNER_SCIENTIFIC_SELF_REVIEW' or
                proposal.get('owner_decision_path')!=OWNER_DECISION_PATH or
                proposal.get('source_instruction_sha256')!=OWNER_INSTRUCTION_SHA256 or
                proposal.get('previous_proposal_sha256')!=PREVIOUS_PROPOSAL_SHA256 or
                proposal.get('gate2_authorized') is not False or proposal.get('gate3_authorized') is not False):
            raise ValueError('gate scope drift')
    elif gate == 'GATE_2_CONSTRUCTOR_ONLY':
        if (set(proposal['allowed_v6_modules'])!=MODULES or
                proposal['limits']!=LIMITS or proposal.get('approval_model')!='OWNER_SCIENTIFIC_SELF_REVIEW' or
                proposal.get('owner_decision_path')!=OWNER_DECISION_PATH_GATE2 or
                proposal.get('source_instruction_sha256')!=OWNER_INSTRUCTION_SHA256_GATE2 or
                proposal.get('previous_proposal_sha256')!=GATE1_PROPOSAL_SHA256 or
                proposal.get('gate2_authorized') is not True or proposal.get('gate3_authorized') is not False):
            raise ValueError('gate scope drift')
    elif gate == 'GATE_3_NON_FITTING_BEHAVIOR':
        if (set(proposal['allowed_v6_modules'])!=MODULES or
                proposal['limits']!=LIMITS or proposal.get('approval_model')!='OWNER_SCIENTIFIC_SELF_REVIEW' or
                proposal.get('owner_decision_path')!=OWNER_DECISION_PATH_GATE3 or
                proposal.get('source_instruction_sha256')!=OWNER_INSTRUCTION_SHA256_GATE3 or
                proposal.get('previous_proposal_sha256')!=GATE2_PROPOSAL_SHA256 or
                proposal.get('gate2_authorized') is not True or proposal.get('gate3_authorized') is not True):
            raise ValueError('gate scope drift')
    else:
        raise ValueError(f'unknown gate: {gate}')
    for subtree,key in [('source','source_files'),('launcher','launcher_files')]:
        expected=set(proposal[key])|({'manifest.json'} if subtree=='launcher' else set())
        observed={p.relative_to(package/subtree).as_posix() for p in (package/subtree).rglob('*') if p.is_file() or p.is_symlink()}
        if observed!=expected:raise ValueError('package inventory drift')
        for path,digest in proposal[key].items():
            p=package/subtree/path
            if p.is_symlink() or sha(p.read_bytes())!=digest:raise ValueError('package content drift')
    _,digest=verify_runtime(Path(proposal['runtime_location']))
    if digest!=proposal['runtime_manifest_sha256'] or sha(Path('/usr/bin/bwrap').read_bytes())!=proposal['bubblewrap_sha256']:
        raise ValueError('runtime or launcher binary drift')
    return proposal,sha(raw)


def validate_approval(value,proposal_sha,gate=None):
    if type(value) is dict and value.get('schema')=='vixana.r31.owner-scientific-decision/1':
        fields={'schema','gate','proposal_sha256','previous_proposal_sha256',
                'source_instruction_sha256','decision_id','owner','scientific_reviewer',
                'review_type','independence_status','decision','scope','accepted_residual_risks',
                'gate2_authorized','gate3_authorized'}
        if set(value)!=fields:raise PermissionError('exact owner scientific decision required')
        val_gate = value.get('gate')
        if gate is not None:
            expected_gate = {'gate1':'GATE_1_IMPORT_ONLY', 'gate2':'GATE_2_CONSTRUCTOR_ONLY', 'gate3':'GATE_3_NON_FITTING_BEHAVIOR'}.get(gate)
            if val_gate != expected_gate:
                raise PermissionError('decision gate does not match requested gate')
        if val_gate == 'GATE_1_IMPORT_ONLY':
            fixed={'gate':'GATE_1_IMPORT_ONLY','proposal_sha256':proposal_sha,
                   'previous_proposal_sha256':PREVIOUS_PROPOSAL_SHA256,
                   'source_instruction_sha256':OWNER_INSTRUCTION_SHA256,
                   'owner':'Shady Mayez','scientific_reviewer':'Shady Mayez',
                   'review_type':'OWNER_SCIENTIFIC_SELF_REVIEW',
                   'independence_status':'NOT_INDEPENDENT',
                   'decision':'CONDITIONAL_AUTHORIZE_ONE_ATTEMPT','scope':OWNER_SCOPE,
                   'accepted_residual_risks':list(OWNER_RISKS),
                   'gate2_authorized':False,'gate3_authorized':False}
        elif val_gate == 'GATE_2_CONSTRUCTOR_ONLY':
            fixed={'gate':'GATE_2_CONSTRUCTOR_ONLY','proposal_sha256':proposal_sha,
                   'previous_proposal_sha256':GATE1_PROPOSAL_SHA256,
                   'source_instruction_sha256':OWNER_INSTRUCTION_SHA256_GATE2,
                   'owner':'Shady Mayez','scientific_reviewer':'Shady Mayez',
                   'review_type':'OWNER_SCIENTIFIC_SELF_REVIEW',
                   'independence_status':'NOT_INDEPENDENT',
                   'decision':'CONDITIONAL_AUTHORIZE_ONE_ATTEMPT','scope':OWNER_SCOPE_GATE2,
                   'accepted_residual_risks':list(OWNER_RISKS_GATE2),
                   'gate2_authorized':True,'gate3_authorized':False}
        elif val_gate == 'GATE_3_NON_FITTING_BEHAVIOR':
            fixed={'gate':'GATE_3_NON_FITTING_BEHAVIOR','proposal_sha256':proposal_sha,
                   'previous_proposal_sha256':GATE2_PROPOSAL_SHA256,
                   'source_instruction_sha256':OWNER_INSTRUCTION_SHA256_GATE3,
                   'owner':'Shady Mayez','scientific_reviewer':'Shady Mayez',
                   'review_type':'OWNER_SCIENTIFIC_SELF_REVIEW',
                   'independence_status':'NOT_INDEPENDENT',
                   'decision':'CONDITIONAL_AUTHORIZE_ONE_ATTEMPT','scope':OWNER_SCOPE_GATE3,
                   'accepted_residual_risks':list(OWNER_RISKS_GATE3),
                   'gate2_authorized':True,'gate3_authorized':True}
        else:
            raise PermissionError(f'unsupported owner scientific decision gate: {val_gate}')
        if any(value[key]!=expected or type(value[key]) is not type(expected)
               for key,expected in fixed.items()):
            raise PermissionError('owner scientific decision scope mismatch')
        decision_id=value['decision_id']
        if type(decision_id) is not str or not decision_id.strip() or decision_id.lower() in ('pending','placeholder','synthetic','test'):
            raise PermissionError('attributable owner decision ID required')
        return
    fields={'schema','gate','proposal_sha256','science_reviewer','science_decision_id','owner','owner_decision_id','approved','scope'}
    if type(value) is not dict or set(value)!=fields or value.get('schema')!='vixana.r31.live-decision/1':raise PermissionError('exact decision record required')
    if value['gate']!='GATE_1_IMPORT_ONLY' or value['proposal_sha256']!=proposal_sha or value['approved'] is not True or value['scope']!='single controller import; no construction or method calls':
        raise PermissionError('live decision scope mismatch')
    for key in ('science_reviewer','science_decision_id','owner','owner_decision_id'):
        if type(value[key]) is not str or not value[key].strip() or value[key].lower() in ('pending','placeholder','synthetic','test'):
            raise PermissionError('separately attributable decisions required')
    if value['science_reviewer']==value['owner']:raise PermissionError('independent Science attribution required')


def load_approval(repository: Path, approval: Path, gate='gate1'):
    """Read the committed owner scientific decision record.

    The committed-byte check detects repository drift; it does not authenticate
    a human. The current user instruction is the human provenance for the
    owner-led record and must be checked separately before invocation.
    """
    if approval.suffix!='.md':
        raise PermissionError('Gate decision requires the committed owner decision record')
    expected_rel = {'gate1': OWNER_DECISION_PATH, 'gate2': OWNER_DECISION_PATH_GATE2, 'gate3': OWNER_DECISION_PATH_GATE3}.get(gate, OWNER_DECISION_PATH)
    target=repository/expected_rel
    if approval.is_symlink() or approval.resolve()!=target.resolve() or target.is_symlink():
        raise PermissionError('owner decision must be the repository record')
    raw=target.read_bytes()
    head=git(repository,'rev-parse','HEAD').decode().strip()
    if git(repository,'show',head+':'+expected_rel)!=raw:
        raise PermissionError('owner decision differs from committed record')
    blocks=re.findall(r'```json\n(.*?)\n```',raw.decode('utf-8'),re.DOTALL)
    if len(blocks)!=1:raise PermissionError('one machine-readable owner decision required')
    return json.loads(blocks[0])


def verify_qualification(package, digest):
    value=json.loads((package/'qualification.json').read_bytes())
    if (value.get('schema')!='vixana.r31.synthetic-qualification/1' or
            value.get('proposal_sha256')!=digest or value.get('passed') is not True or
            value.get('actual_controller_import') is not False):
        raise PermissionError('inert qualification identity mismatch')
    expected={(mode,optimized) for optimized in (False,True) for mode in MODES}
    attempts=value.get('attempts')
    if type(attempts) is not list or len(attempts)!=len(expected):
        raise PermissionError('inert qualification incomplete')
    seen=set()
    for receipt in attempts:
        if type(receipt) is not dict:raise PermissionError('invalid qualification attempt')
        mode=receipt.get('mode');optimized=receipt.get('optimized')
        identity=(mode,optimized)
        if identity not in expected or identity in seen:raise PermissionError('qualification attempt identity mismatch')
        seen.add(identity)
        name=mode+('-optimized' if optimized else '-normal')
        directory=package/'attempts'/name
        actual=json.loads((directory/'receipt.json').read_bytes())
        if actual!=receipt or receipt.get('proposal_sha256')!=digest or receipt.get('passed') is not True or receipt.get('actual_controller_import') is not False:
            raise PermissionError('qualification attempt receipt mismatch')
        for label in ('stdout','stderr'):
            if sha((directory/(label+'.log')).read_bytes())!=receipt[label+'_sha256']:
                raise PermissionError('qualification log mismatch')
    if seen!=expected:raise PermissionError('qualification modes incomplete')
    return value


def verify_committed_launcher(repository, proposal):
    head=git(repository,'rev-parse','HEAD').decode().strip()
    ancestry=subprocess.run(['git','-C',str(repository),'merge-base','--is-ancestor',
                             proposal['source_commit'],head],capture_output=True)
    if ancestry.returncode!=0:
        raise PermissionError('approved source commit is not in current history')
    for path,digest_expected in proposal['launcher_files'].items():
        raw=(repository/path).read_bytes()
        if sha(raw)!=digest_expected or git(repository,'show',head+':'+path)!=raw:
            raise PermissionError('executing launcher differs from approved commit')
    for path,digest_expected in proposal['source_files'].items():
        if sha((repository/path).read_bytes())!=digest_expected:
            raise PermissionError('protected source differs from approved commit')


def run_attempt(package: Path, mode: str, *, approval: Path|None=None, optimized=False):
    repository=Path(__file__).resolve().parents[2]
    if package.is_symlink() or not package.resolve().is_relative_to(repository/'artifacts/r31'):
        raise ValueError('package must be under repository-owned R31 evidence')
    proposal,digest=verify_package(package)
    if mode not in MODES+('gate1','gate2','gate3'):raise ValueError('unknown mode')
    if mode in ('gate1','gate2','gate3'):
        if mode == 'gate1' and proposal['gate'] != 'GATE_1_IMPORT_ONLY':
            raise PermissionError('package gate scope is not GATE_1_IMPORT_ONLY')
        if mode == 'gate2' and proposal['gate'] != 'GATE_2_CONSTRUCTOR_ONLY':
            raise PermissionError('package gate scope is not GATE_2_CONSTRUCTOR_ONLY')
        if mode == 'gate3' and proposal['gate'] != 'GATE_3_NON_FITTING_BEHAVIOR':
            raise PermissionError('package gate scope is not GATE_3_NON_FITTING_BEHAVIOR')
        if approval is None or not proposal['launcher_committed']:raise PermissionError('recorded live approval and committed launcher required')
        verify_committed_launcher(repository,proposal)
        validate_approval(load_approval(repository,approval,gate=mode),digest,gate=mode)
        verify_qualification(package,digest)
        res_dir = repository/'artifacts/r31'/('gate1-reservations' if mode=='gate1' else ('gate2-reservations' if mode=='gate2' else 'gate3-reservations'))
        res_dir.mkdir(exist_ok=True)
        res_file = res_dir/(digest+'.json')
        if res_file.exists():
            raise PermissionError(f'reservation already consumed for proposal {digest}')
        write_new(res_file,encoded({'proposal_sha256':digest,'approval_sha256':sha(approval.read_bytes()),'attempt_spent':True}))
    name=mode+('-optimized' if optimized else '-normal')
    attempt=package/'attempts'/name;attempt.mkdir(parents=True,exist_ok=False)
    runtime=Path(proposal['runtime_location'])
    command=['/usr/bin/bwrap','--unshare-all','--die-with-parent','--new-session','--cap-drop','ALL','--clearenv',
             '--ro-bind',str(runtime),'/', '--ro-bind',str(package/'source'),'/source',
             '--ro-bind',str(package/'launcher'),'/launcher','--chdir','/tmp',
             '--setenv','HOME','/home/empty','--setenv','PYTHONDONTWRITEBYTECODE','1',
             '/usr/bin/python3.12','-I','-S','-B',*(['-O'] if optimized else []),
             '/launcher/tools/recovery/controller_sandbox_child.py',mode]
    start=time.monotonic();reason=None;outputs={'stdout':bytearray(),'stderr':bytearray()}
    write_new(attempt/'started.json',encoded({'proposal_sha256':digest,'mode':mode,'command':command,'no_retry':True}))
    try:
        process=subprocess.Popen(command,stdin=subprocess.DEVNULL,stdout=subprocess.PIPE,stderr=subprocess.PIPE,start_new_session=True)
    except OSError as exc:
        write_new(attempt/'stdout.log',b'');write_new(attempt/'stderr.log',str(exc).encode())
        write_new(attempt/'receipt.json',encoded({'schema':'vixana.r31.attempt/1','proposal_sha256':digest,
            'mode':mode,'passed':False,'launch_error':type(exc).__name__,'no_retry':True,
            'actual_controller_import':False}))
        raise
    selector=selectors.DefaultSelector()
    for label,stream in [('stdout',process.stdout),('stderr',process.stderr)]:selector.register(stream,selectors.EVENT_READ,label)
    logfiles={label:(attempt/(label+'.log')).open('xb') for label in outputs}
    try:
        while selector.get_map() or process.poll() is None:
            if reason is None and time.monotonic()-start>LIMITS['wall_seconds']:
                reason='WALL_LIMIT'
                try:os.killpg(process.pid,signal.SIGKILL)
                except ProcessLookupError:pass
            for key,_ in selector.select(0.05):
                chunk=os.read(key.fileobj.fileno(),8192)
                if not chunk:selector.unregister(key.fileobj);key.fileobj.close();continue
                total=sum(len(v) for v in outputs.values());remaining=max(0,LIMITS['output_bytes']-total)
                bounded=chunk[:remaining]
                outputs[key.data].extend(bounded)
                stream=logfiles[key.data];stream.write(bounded);stream.flush();os.fsync(stream.fileno())
                if len(chunk)>remaining and reason is None:
                    reason='OUTPUT_LIMIT'
                    try:os.killpg(process.pid,signal.SIGKILL)
                    except ProcessLookupError:pass
    finally:
        for stream in logfiles.values():stream.close()
    returncode=process.wait();selector.close()
    try:
        after,_=verify_package(package);post_error=None
    except (OSError,ValueError) as exc:
        after=None;post_error=type(exc).__name__
    ready=b'GUARDS_INSTALLED' in outputs['stdout']
    if mode=='cpu':passed=ready and returncode in (-signal.SIGKILL,-signal.SIGXCPU,128+signal.SIGKILL,128+signal.SIGXCPU) and reason is None
    elif mode in ('wall','closed_stdio_wall'):passed=ready and reason=='WALL_LIMIT'
    elif mode=='output':passed=ready and reason=='OUTPUT_LIMIT'
    else:
        try:last=json.loads(bytes(outputs['stdout']).splitlines()[-1])
        except (ValueError,IndexError):last={}
        passed=returncode==0 and reason is None and last.get('status')=='PASS' and last.get('mode')==mode
    passed=passed and post_error is None
    actual_controller_import = mode in ('gate1', 'gate2', 'gate3')
    gate2_executed = mode in ('gate2', 'gate3')
    gate3_executed = (mode == 'gate3')
    receipt=dict(schema='vixana.r31.attempt/1',proposal_sha256=digest,mode=mode,optimized=optimized,
        returncode=returncode,termination=reason,passed=passed,elapsed_seconds=time.monotonic()-start,
        stdout_sha256=sha(outputs['stdout']),stderr_sha256=sha(outputs['stderr']),output_bytes=sum(map(len,outputs.values())),
        source_pre_post_match=after is not None and after['source_files']==proposal['source_files'],
        runtime_pre_post_match=post_error is None,post_error=post_error,
        no_retry=True,actual_controller_import=actual_controller_import,
        gate2_executed=gate2_executed,gate3_executed=gate3_executed,
        audit_limit='No complete native syscall trace; explicit direct-syscall probes and Python audit observations are separate')
    write_new(attempt/'receipt.json',encoded(receipt))
    if not passed:raise RuntimeError('attempt failed; receipt retained at '+str(attempt))
    return receipt


def qualify(package: Path):
    _,digest=verify_package(package);results=[]
    for optimized in (False,True):
        for mode in MODES:results.append(run_attempt(package,mode,optimized=optimized))
    receipt=dict(schema='vixana.r31.synthetic-qualification/1',proposal_sha256=digest,passed=True,
                 actual_controller_import=False,attempts=results)
    write_new(package/'qualification.json',encoded(receipt));return receipt


def main():
    parser=argparse.ArgumentParser(description=__doc__);sub=parser.add_subparsers(dest='action',required=True)
    prep=sub.add_parser('prepare');prep.add_argument('--runtime',type=Path,required=True);prep.add_argument('--output',type=Path,required=True)
    prep.add_argument('--gate',choices=['gate1','gate2','gate3'],default='gate3')
    run=sub.add_parser('qualify');run.add_argument('--package',type=Path,required=True)
    gate1=sub.add_parser('gate1');gate1.add_argument('--package',type=Path,required=True);gate1.add_argument('--approval',type=Path,required=True)
    gate2=sub.add_parser('gate2');gate2.add_argument('--package',type=Path,required=True);gate2.add_argument('--approval',type=Path,required=True)
    gate3=sub.add_parser('gate3');gate3.add_argument('--package',type=Path,required=True);gate3.add_argument('--approval',type=Path,required=True)
    args=parser.parse_args();repo=Path(__file__).resolve().parents[2]
    if args.action=='prepare':result=prepare(repo,args.runtime,args.output,gate=args.gate)
    elif args.action=='qualify':result=qualify(args.package.resolve())
    elif args.action=='gate1':result=run_attempt(args.package.resolve(),'gate1',approval=args.approval)
    elif args.action=='gate2':result=run_attempt(args.package.resolve(),'gate2',approval=args.approval)
    else:result=run_attempt(args.package.resolve(),'gate3',approval=args.approval)
    print(json.dumps(result,sort_keys=True))
if __name__=='__main__':main()
