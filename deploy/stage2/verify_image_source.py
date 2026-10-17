#!/usr/bin/env python3
"""Read back accepted source from a stopped image without importing VIXANA."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import stat
import subprocess
import tempfile

def verify(image, attestation):
    rows=json.loads(Path(attestation).read_text())['files']
    selected=[r for r in rows if r['path'].startswith('backend/automl/v6/')]
    if len(selected)!=203:raise ValueError('attestation has wrong Stage 2 count')
    container=subprocess.check_output(['podman','create',image],text=True).strip()
    try:
        with tempfile.TemporaryDirectory() as d:
            root=Path(d)
            subprocess.run(['podman','cp',container+':/opt/vixana/backend/automl/v6',str(root)],check=True)
            source=root/'v6'
            observed={p.relative_to(source).as_posix() for p in source.rglob('*')
                      if not stat.S_ISDIR(os.lstat(p).st_mode)}
            expected={str(Path(r['path']).relative_to('backend/automl/v6')) for r in selected}
            if observed!=expected:raise ValueError('image source path inventory mismatch')
            for r in selected:
                p=source/Path(r['path']).relative_to('backend/automl/v6')
                s=os.lstat(p)
                if not stat.S_ISREG(s.st_mode) or s.st_nlink!=1:raise ValueError('nonregular image source')
                h=hashlib.sha256(p.read_bytes()).hexdigest()
                mode='100755' if s.st_mode&0o111 else '100644'
                if h!=r['sha256'] or mode!=r['mode']:raise ValueError('image source bytes/mode mismatch: '+r['path'])
    finally:subprocess.run(['podman','rm',container],check=True,stdout=subprocess.DEVNULL)
    return {'status':'PASS','image':image,'files_rehashed':len(selected),
            'accepted_tree':json.loads(Path(attestation).read_text())['tree'],'vixana_imports':0}

if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--image',required=True);p.add_argument('--attestation',required=True)
    a=p.parse_args();print(json.dumps(verify(a.image,a.attestation),indent=2,sort_keys=True))
