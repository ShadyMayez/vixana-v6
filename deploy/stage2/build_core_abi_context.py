#!/usr/bin/env python3
"""Create-only context after exact six-wheel hash and pin verification."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import shutil

HERE=Path(__file__).resolve().parent
EXPECTED={'joblib','numpy','rfc8785','scikit-learn','scipy','threadpoolctl'}

def build(wheelhouse,out):
    out=Path(out);wheelhouse=Path(wheelhouse)
    if out.exists():raise FileExistsError(out)
    m=json.loads((HERE/'wheel_manifest.json').read_text())
    rows=m['wheels']
    if set(rows)!=EXPECTED:raise ValueError('six-package inventory mismatch')
    expected_lock=['# Six-package offline wheel candidate only; not the full Stage 2 lock.']
    for name in sorted(rows):
        r=rows[name]
        if Path(r['filename']).name!=r['filename'] or not r['filename'].endswith('.whl'):
            raise ValueError('unsafe wheel name')
        p=wheelhouse/r['filename']
        if not p.is_file() or p.is_symlink() or p.stat().st_size!=r['size_bytes']:
            raise ValueError('wheel file mismatch: '+name)
        if hashlib.sha256(p.read_bytes()).hexdigest()!=r['sha256']:
            raise ValueError('wheel hash mismatch: '+name)
        expected_lock.append(f'{name}=={r["version"]} --hash=sha256:{r["sha256"]}')
    if (HERE/'requirements-science-core-lock.txt').read_text().splitlines()!=expected_lock:
        raise ValueError('hash lock does not match wheel manifest')
    if {p.name for p in wheelhouse.iterdir()}!={r['filename'] for r in rows.values()}:
        raise ValueError('extra wheelhouse member')
    out.mkdir(mode=0o700)
    (out/'wheelhouse').mkdir(mode=0o700)
    for r in rows.values():
        dst=out/'wheelhouse'/r['filename']
        shutil.copyfile(wheelhouse/r['filename'],dst)
        if hashlib.sha256(dst.read_bytes()).hexdigest()!=r['sha256']:
            raise ValueError('wheel changed during context copy')
    shutil.copyfile(HERE/'Dockerfile.core-abi',out/'Dockerfile')
    shutil.copyfile(HERE/'requirements-science-core-lock.txt',out/'requirements-science-core-lock.txt')
    shutil.copyfile(HERE/'synthetic_core_abi_probe.py',out/'synthetic_core_abi_probe.py')
    return {'status':'SIX_WHEELS_HASH_VERIFIED_CONTEXT_ONLY','wheel_count':len(rows),
            'context_path':str(out),'wheel_bytes':sum(r['size_bytes'] for r in rows.values())}

if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--wheelhouse',required=True);p.add_argument('--out',required=True)
    a=p.parse_args();print(json.dumps(build(a.wheelhouse,a.out),indent=2,sort_keys=True))
