#!/usr/bin/env python3
"""Package the committed R31 partial result and bounded public evidence."""
from __future__ import annotations
import argparse
import hashlib
import json
from pathlib import Path
import stat
import subprocess
import zipfile

from tools.recovery.controller_sandbox import verify_package, verify_qualification

START='b9b30c7f1c370cca7c872be265614dcb8ff1e145'
PACKAGE='artifacts/r31/controller-qualification/final-52da078'
EVIDENCE='artifacts/r31/controller-qualification'
LOGS=('continuation-normal.log','continuation-optimized.log','ubuntu-components-normal.log',
      'ubuntu-components-optimized.log','ubuntu-source-probe.log',
      'continuation-register-rebuild.log','final-52da078-qualification.log')
MANIFEST='SHA256SUMS.json'


def sha(raw):return hashlib.sha256(raw).hexdigest()
def git(repo,*args):return subprocess.check_output(['git','-C',str(repo),*args])


def payload(repo):
    if git(repo,'diff','--name-only',START,'HEAD','--','backend/automl/v6').strip():
        raise ValueError('accepted V6 source changed')
    names=[p.decode() for p in git(repo,'diff','--name-only','-z',START,'HEAD').split(b'\0') if p]
    allowed=('docs/engineering/recovery/','tools/recovery/','tools/release_engineering/',
             'tests/v6/','scripts/recovery/')
    if not names or any(not name.startswith(allowed) for name in names):
        raise ValueError('unexpected committed change')
    result={}
    for name in names:
        mode=git(repo,'ls-tree','HEAD','--',name).split(b' ',1)[0]
        raw=git(repo,'show','HEAD:'+name)
        file=repo/name
        if mode not in (b'100644',b'100755') or file.is_symlink() or file.read_bytes()!=raw:
            raise ValueError('committed file drift: '+name)
        result['committed/'+name]=raw
    return result


def safe_read(path, limit=5_000_000):
    if path.is_symlink() or not path.is_file() or path.stat().st_size>limit:
        raise ValueError('unsafe evidence member: '+str(path))
    return path.read_bytes()


def write(repo,output):
    if output.exists():raise FileExistsError(output)
    repo=repo.resolve();data=payload(repo)
    package=repo/PACKAGE
    proposal,digest=verify_package(package)
    qualification=verify_qualification(package,digest)
    if proposal['source_commit']!='52da078484c4ee8b865fb5b4ea71d201c5213c57' or not proposal['launcher_committed']:
        raise ValueError('uncommitted or unexpected proposal')
    if (package/'attempts/gate1-normal').exists() or (repo/'artifacts/r31/gate1-reservations'/ (digest+'.json')).exists():
        raise ValueError('Gate 1 status changed; this partial receipt is stale')
    data['controller/proposal.json']=safe_read(package/'proposal.json')
    data['controller/qualification.json']=safe_read(package/'qualification.json')
    for optimized in (False,True):
        for mode in proposal['synthetic_modes']:
            name=mode+('-optimized' if optimized else '-normal')
            for leaf in ('started.json','receipt.json','stdout.log','stderr.log'):
                data['controller/attempts/'+name+'/'+leaf]=safe_read(package/'attempts'/name/leaf)
    for name in LOGS:
        data['logs/'+name]=safe_read(repo/EVIDENCE/name)
    data['runtime/controller-manifest.json']=safe_read(repo/'artifacts/r31/ubuntu-controller-runtime-final/R31_RUNTIME_MANIFEST.json')
    data['runtime/scientific-manifest.json']=safe_read(repo/'artifacts/r31/ubuntu-scientific-runtime/R31_RUNTIME_MANIFEST.json')
    data['source-export/manifest.json']=safe_read(repo/'artifacts/r31/ubuntu-source-export-52da078/R31_EXPORT_MANIFEST.json')
    data['EXECUTION_REGISTER.json']=(json.dumps({
        'real_controller_import':False,'synthetic_launcher_attempts':len(qualification['attempts']),
        'ubuntu_component_tests_per_mode':107,'ubuntu_component_skips_per_mode':1,
        'host_safe_gate_passed_per_mode':417,'host_safe_gate_skipped_per_mode':1,
        'gate2_executed':False,'gate3_executed':False,'stage2_exit':False},sort_keys=True,indent=2)+'\n').encode()
    receipt={'schema':'vixana.r31.partial-evidence/1','starting_commit':START,
             'ending_head':git(repo,'rev-parse','HEAD').decode().strip(),
             'ending_tree':git(repo,'rev-parse','HEAD^{tree}').decode().strip(),
             'source_commit':proposal['source_commit'],'proposal_sha256':digest,
             'synthetic_attempts':len(qualification['attempts']),
             'gate1_executed':False,'gate2_executed':False,'gate3_executed':False,
             'private_archive_bytes_included':False,'disposition':'PARTIAL'}
    data['R31_RECEIPT.json']=(json.dumps(receipt,sort_keys=True,indent=2)+'\n').encode()
    sums={name:sha(raw) for name,raw in sorted(data.items())}
    data[MANIFEST]=(json.dumps({'schema':'vixana.r31.sha256-manifest/1','members':sums},sort_keys=True,indent=2)+'\n').encode()
    output.parent.mkdir(parents=True,exist_ok=True)
    with zipfile.ZipFile(output,'x',compression=zipfile.ZIP_DEFLATED,compresslevel=9) as archive:
        for name,raw in sorted(data.items()):
            info=zipfile.ZipInfo(name,date_time=(1980,1,1,0,0,0))
            info.compress_type=zipfile.ZIP_DEFLATED
            info.external_attr=(stat.S_IFREG|0o644)<<16
            archive.writestr(info,raw)
    return {'zip_sha256':sha(output.read_bytes()),'members':len(data),**receipt}


def verify(path):
    with zipfile.ZipFile(path) as archive:
        names=archive.namelist()
        if len(names)!=len(set(names)) or MANIFEST not in names:raise ValueError('member inventory invalid')
        sums=json.loads(archive.read(MANIFEST))['members']
        if set(names)!=set(sums)|{MANIFEST}:raise ValueError('member inventory differs')
        for member in archive.infolist():
            if member.is_dir() or stat.S_IFMT(member.external_attr>>16)!=stat.S_IFREG:
                raise ValueError('nonregular member')
            if member.filename!=MANIFEST and sha(archive.read(member))!=sums[member.filename]:
                raise ValueError('member digest differs')
        if archive.testzip() is not None:raise ValueError('ZIP CRC failure')
        return {'verified':True,'members':len(names),'zip_sha256':sha(path.read_bytes())}


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--repo',type=Path,default=Path(__file__).resolve().parents[2])
    parser.add_argument('--out',type=Path)
    parser.add_argument('--verify',type=Path)
    args=parser.parse_args()
    if args.verify:result=verify(args.verify)
    elif args.out:result=write(args.repo,args.out)
    else:parser.error('provide --out or --verify')
    print(json.dumps(result,sort_keys=True,indent=2))


if __name__=='__main__':main()
