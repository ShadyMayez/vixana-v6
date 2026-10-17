#!/usr/bin/env python3
"""Create an attested, create-only Docker context from accepted Git blobs."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import stat
import subprocess

COMMIT='185f2add38055e91b4c76854456d249ce28a5e58'
TREE='7fc4cc3461e41761e0b9ed0e7762d7d58ac155ab'
HERE=Path(__file__).resolve().parent
SOURCE_FILES=('Dockerfile.synthetic-ubuntu','synthetic_health.py','synthetic_policy_probe.py',
              'requirements-science-core-candidate.txt')

def git(repo,*args):
    p=subprocess.run(['git','-C',str(repo),*args],capture_output=True,check=True)
    return p.stdout
def build(repo,attestation,out):
    repo=Path(repo);out=Path(out)
    if out.exists():raise FileExistsError(out)
    manifest=json.loads(Path(attestation).read_text())
    if manifest['commit']!=COMMIT or manifest['tree']!=TREE:raise ValueError('attestation identity')
    if git(repo,'rev-parse',COMMIT+'^{tree}').decode().strip()!=TREE:raise ValueError('Git tree identity')
    rows=[r for r in manifest['files'] if r['path'].startswith('backend/automl/v6/')]
    if len(rows)!=203:raise ValueError('expected 203 Stage 2 modules')
    entries={}
    for item in git(repo,'ls-tree','-r','-z',COMMIT,'--','backend/automl/v6').split(b'\0'):
        if not item:continue
        meta,path=item.split(b'\t',1)
        mode,kind,blob=meta.decode().split()
        if kind!='blob':raise ValueError('non-blob Stage 2 entry')
        entries[os.fsdecode(path)]=(mode,blob)
    if len(entries)!=203 or entries!={r['path']:(r['mode'],r['blob']) for r in rows}:
        raise ValueError('attestation does not match accepted Git tree')
    out.mkdir(mode=0o700)
    receipt=[]
    for row in rows:
        rel=Path(row['path'])
        if rel.is_absolute() or '..' in rel.parts or row['mode'] not in ('100644','100755'):raise ValueError('unsafe row')
        raw=git(repo,'cat-file','blob',row['blob'])
        if hashlib.sha256(raw).hexdigest()!=row['sha256']:raise ValueError('Git blob SHA-256 mismatch')
        dst=out/'accepted-source'/rel
        dst.parent.mkdir(mode=0o700,parents=True,exist_ok=True)
        fd=os.open(dst,os.O_WRONLY|os.O_CREAT|os.O_EXCL|os.O_NOFOLLOW,0o644)
        try:
            with os.fdopen(fd,'wb',closefd=False) as f:f.write(raw);f.flush()
            os.fchmod(fd,0o755 if row['mode']=='100755' else 0o644)
            os.fsync(fd)
        finally:os.close(fd)
        receipt.append({'path':row['path'],'sha256':row['sha256'],'mode':row['mode']})
    for name in SOURCE_FILES:
        src=HERE/name;dst=out/('Dockerfile' if name=='Dockerfile.synthetic-ubuntu' else name)
        raw=src.read_bytes()
        fd=os.open(dst,os.O_WRONLY|os.O_CREAT|os.O_EXCL|os.O_NOFOLLOW,0o644)
        try:
            with os.fdopen(fd,'wb',closefd=False) as f:f.write(raw);f.flush()
            os.fsync(fd)
        finally:os.close(fd)
    result={'status':'ATTESTED_SYNTHETIC_CONTEXT_ONLY','accepted_commit':COMMIT,'accepted_tree':TREE,
            'source_files':len(receipt),'vixana_imports':0,'context_path':str(out),
            'source_manifest_sha256':hashlib.sha256(json.dumps(receipt,sort_keys=True).encode()).hexdigest()}
    print(json.dumps(result,indent=2,sort_keys=True))
    return result

if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--repo',required=True);p.add_argument('--attestation',required=True);p.add_argument('--out',required=True)
    a=p.parse_args();build(a.repo,a.attestation,a.out)
