"""Fixed live acquisition supervisor. Requires the explicitly issued owner label.

The 30-second subprocess deadline includes DNS and HTTP header handling. Parent
owns a fresh private root and removes partial custody on every failed transfer.
No offline member reader or ARFF parser is called here.
"""
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import uuid

from backend.automl.v6.controlled_review.linux import open_beneath
from backend.automl.v6.stage2_governance.common import require
from .whole_zip import authorize, acquire, AUTHORIZATION


def run_acquisition(decision):
    authorize(decision)
    repo=Path(__file__).resolve().parents[4]
    repo_fd=os.open(repo,os.O_PATH|os.O_DIRECTORY|os.O_NOFOLLOW)
    artifacts=open_beneath(repo_fd,'artifacts',os.O_RDONLY|os.O_DIRECTORY)
    name='rice-review-custody-'+uuid.uuid4().hex
    relative='artifacts/'+name
    os.mkdir(name,mode=0o700,dir_fd=artifacts)
    success=False
    try:
        cmd=[sys.executable,'-m','backend.automl.v6.rice_review.acquisition_runner','--child',decision,relative]
        result=subprocess.run(cmd,cwd=repo,stdin=subprocess.DEVNULL,stdout=subprocess.PIPE,
                              stderr=subprocess.PIPE,timeout=30,check=False)
        require(len(result.stdout)<=32768 and len(result.stderr)<=4096,'ACQUISITION_OUTPUT_LIMIT')
        require(result.returncode==0,'ACQUISITION_FAILED')
        receipt=json.loads(result.stdout)
        require(receipt.get('status')=='SEALED_ZIP_CUSTODY_RETAINED','ACQUISITION_INCOMPLETE')
        receipt.update(root_relative=relative,source_kind='PUBLISHER',supervisor_deadline_seconds=30,
                       subprocess_returncode=result.returncode)
        success=True
        return receipt
    finally:
        if not success:
            shutil.rmtree(name,dir_fd=artifacts)
        os.close(artifacts)
        os.close(repo_fd)


def child(decision,relative):
    import re
    authorize(decision)
    require(re.fullmatch(r'artifacts/rice-review-custody-[0-9a-f]{32}',relative),'CUSTODY_PATH_REJECTED')
    repo_fd=os.open(Path(__file__).resolve().parents[4],os.O_PATH|os.O_DIRECTORY|os.O_NOFOLLOW)
    root=open_beneath(repo_fd,relative,os.O_RDONLY|os.O_DIRECTORY)
    receipt={}
    try:
        acquire(decision,root,receipt)
        print(json.dumps(receipt),flush=True)
    finally:
        os.close(root)
        os.close(repo_fd)


if __name__=='__main__':
    try:
        require(len(sys.argv)==4 and sys.argv[1]=='--child','FIXED_ACQUISITION_CHILD_REQUIRED')
        child(*sys.argv[2:])
    except BaseException as exc:
        print(json.dumps({'status':'ACQUISITION_REJECTED','code':getattr(exc,'code',type(exc).__name__)}),flush=True)
        raise SystemExit(2)
