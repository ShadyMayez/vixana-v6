#!/usr/bin/env python3
"""Create/verify a read-only byte bundle for independent R31 Gate 1 review.

This packages approved-input *bytes*, not an approval or an execution. Never
extract an untrusted bundle to verify it; verification reads tar members only.
"""
from __future__ import annotations
import argparse
import hashlib
import io
import json
import os
from pathlib import Path
import tarfile

from tools.recovery.controller_sandbox import (
    verify_committed_launcher, verify_package, verify_qualification,
)

PACKAGE=Path('artifacts/r31/controller-qualification/final-52da078')
PACKET=Path('docs/engineering/recovery/R31_GATE1_SCIENCE_PACKET.json')
REVIEW=Path('docs/engineering/recovery/R31_GATE1_INDEPENDENT_SCIENCE_REVIEW.md')
MANIFEST='REVIEW_BYTES_MANIFEST.json'
EXPECTED='1812670127b8f4ca09cde74e54fa9694792f29f2549107394aebb95e9d6aca32'


def sha(raw):return hashlib.sha256(raw).hexdigest()


def safe_regular(path):
    if path.is_symlink() or not path.is_file():raise ValueError('nonregular review input: '+str(path))
    return path.read_bytes()


def collect(repo):
    repo=repo.resolve();package=repo/PACKAGE
    proposal,digest=verify_package(package)
    qualification=verify_qualification(package,digest)
    verify_committed_launcher(repo,proposal)
    if digest!=EXPECTED or proposal['launcher_committed'] is not True:
        raise ValueError('frozen proposal identity differs')
    if (repo/'artifacts/r31/gate1-reservations'/(digest+'.json')).exists() or (package/'attempts/gate1-normal').exists():
        raise ValueError('Gate 1 attempt state differs')
    packet=json.loads(safe_regular(repo/PACKET))
    if (packet['current_proposal_sha256']!=digest or packet['science_decision'] is not None
            or packet['owner_decision'] is not None or packet['gate1_executed'] is not False):
        raise ValueError('review packet is no longer pending')
    runtime=Path(proposal['runtime_location'])
    runtime_manifest=json.loads(safe_regular(runtime/'R31_RUNTIME_MANIFEST.json'))
    members={}
    for name,item in runtime_manifest['files'].items():
        path=runtime/name
        if item['type']=='file':
            raw=safe_regular(path)
            if sha(raw)!=item['sha256'] or len(raw)!=item['size']:
                raise ValueError('runtime byte drift: '+name)
            members['runtime/'+name]=('file',raw)
        elif item['type']=='symlink':
            if not path.is_symlink() or os.readlink(path)!=item['target']:
                raise ValueError('runtime link drift: '+name)
            members['runtime/'+name]=('symlink',item['target'])
        elif item['type']=='directory':
            if path.is_symlink() or not path.is_dir():
                raise ValueError('runtime directory drift: '+name)
            members['runtime/'+name]=('directory',None)
        else:raise ValueError('unexpected runtime member type')
    actual={p.relative_to(runtime).as_posix() for p in runtime.rglob('*')}
    expected=set(runtime_manifest['files'])|{'R31_RUNTIME_MANIFEST.json'}
    if expected-actual:
        raise ValueError('runtime member inventory differs')
    for name in sorted(actual-expected):
        path=runtime/name
        if path.is_symlink() or not path.is_dir():
            raise ValueError('unexpected runtime member: '+name)
        # The materializer records selected leaf directories, while their
        # necessary ancestor directories are implicit in the runtime root.
        members['runtime/'+name]=('directory',None)
    for subtree,key in (('source','source_files'),('launcher','launcher_files')):
        for name,digest_expected in proposal[key].items():
            raw=safe_regular(package/subtree/name)
            if sha(raw)!=digest_expected:raise ValueError('frozen file drift: '+name)
            members[subtree+'/'+name]=('file',raw)
    for name in ('proposal.json','qualification.json'):
        members['frozen/'+name]=('file',safe_regular(package/name))
    members['runtime/R31_RUNTIME_MANIFEST.json']=('file',safe_regular(runtime/'R31_RUNTIME_MANIFEST.json'))
    members['launcher/manifest.json']=('file',safe_regular(package/'launcher/manifest.json'))
    for receipt in qualification['attempts']:
        label=receipt['mode']+('-optimized' if receipt['optimized'] else '-normal')
        for name in ('started.json','receipt.json','stdout.log','stderr.log'):
            members['qualification/attempts/'+label+'/'+name]=('file',safe_regular(package/'attempts'/label/name))
    members['review/R31_GATE1_SCIENCE_PACKET.json']=('file',safe_regular(repo/PACKET))
    members['review/R31_GATE1_INDEPENDENT_SCIENCE_REVIEW.md']=('file',safe_regular(repo/REVIEW))
    return members


def write(repo,output):
    if output.exists():raise FileExistsError(output)
    members=collect(repo);manifest={}
    for name,(kind,value) in sorted(members.items()):
        manifest[name]=({'type':'file','size':len(value),'sha256':sha(value)} if kind=='file'
                        else {'type':'symlink','target':value} if kind=='symlink'
                        else {'type':'directory'})
    manifest_raw=(json.dumps({'schema':'vixana.r31.gate1-review-bytes/1',
        'proposal_sha256':EXPECTED,'approval_state':'HUMAN_SCIENCE_AND_OWNER_PENDING',
        'members':manifest},sort_keys=True,indent=2)+'\n').encode()
    output.parent.mkdir(parents=True,exist_ok=True)
    with tarfile.open(output,'w:gz',format=tarfile.PAX_FORMAT) as archive:
        for name,(kind,value) in sorted(members.items()):
            info=tarfile.TarInfo(name);info.mtime=0;info.uid=info.gid=0
            info.uname=info.gname='';info.mode=0o444
            if kind=='file':
                info.size=len(value);archive.addfile(info,io.BytesIO(value))
            elif kind=='symlink':
                info.type=tarfile.SYMTYPE;info.linkname=value;archive.addfile(info)
            else:
                info.type=tarfile.DIRTYPE;info.mode=0o555;archive.addfile(info)
        info=tarfile.TarInfo(MANIFEST);info.size=len(manifest_raw);info.mtime=0
        info.uid=info.gid=0;info.uname=info.gname='';info.mode=0o444
        archive.addfile(info,io.BytesIO(manifest_raw))
    return {'path':str(output),'sha256':sha(output.read_bytes()),
            'members':len(members)+1,'manifest_sha256':sha(manifest_raw)}


def verify(path):
    with tarfile.open(path,'r:gz') as archive:
        entries=archive.getmembers();names=[m.name for m in entries]
        if len(names)!=len(set(names)) or MANIFEST not in names:
            raise ValueError('review bundle inventory invalid')
        manifest_member=archive.getmember(MANIFEST)
        if not manifest_member.isfile():raise ValueError('manifest type invalid')
        manifest=json.load(archive.extractfile(manifest_member))
        if manifest['proposal_sha256']!=EXPECTED or manifest['approval_state']!='HUMAN_SCIENCE_AND_OWNER_PENDING':
            raise ValueError('review bundle decision state invalid')
        expected=manifest['members']
        if set(names)!=set(expected)|{MANIFEST}:raise ValueError('review bundle inventory differs')
        for member in entries:
            if member.name==MANIFEST:continue
            item=expected[member.name]
            if item['type']=='file':
                if not member.isfile() or member.size!=item['size'] or sha(archive.extractfile(member).read())!=item['sha256']:
                    raise ValueError('review file differs: '+member.name)
            elif item['type']=='symlink':
                if not member.issym() or member.linkname!=item['target']:
                    raise ValueError('review symlink differs: '+member.name)
            elif item['type']=='directory':
                if not member.isdir():raise ValueError('review directory differs: '+member.name)
            else:raise ValueError('unknown review member type')
        return {'verified':True,'members':len(names),'sha256':sha(path.read_bytes()),
                'manifest_sha256':sha(json.dumps(manifest,sort_keys=True,indent=2).encode()+b'\n')}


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
