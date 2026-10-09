"""Durable, restartable Phase-2B warehouse orchestration. No selector training."""
from __future__ import annotations

import json
import os
from pathlib import Path
import subprocess
import sys
import time

ROOT=Path(__file__).resolve().parents[1]
sys.path[:0]=[str(ROOT),str(ROOT/'scripts')]
from modeling_dataset_phase2a_discover import OUT,atomic_write
from modeling_dataset_phase2b_preflight import authority,projection

PYTHON=sys.executable
STAGE_LOGS=OUT/'phase2b_logs'


def status(stage,state,**extra):
    atomic_write(OUT/'PHASE2B_EXECUTION_STATUS.json',{'schema_version':'1.0','stage':stage,
        'state':state,'updated_epoch_seconds':time.time(),**extra})


def command(stage,args):
    STAGE_LOGS.mkdir(parents=True,exist_ok=True)
    log_path=STAGE_LOGS/(stage+'.log')
    status(stage,'RUNNING')
    with log_path.open('a') as log:
        log.write(f'\n=== restartable stage {stage} ===\n');log.flush()
        process=subprocess.Popen([PYTHON,*args],cwd=ROOT,stdout=log,stderr=subprocess.STDOUT)
        while process.poll() is None:
            status(stage,'RUNNING',pid=process.pid)
            time.sleep(30)
        if process.returncode:
            status(stage,'FAILED',exit_code=process.returncode,log_path=str(log_path.relative_to(ROOT)))
            raise RuntimeError(f'{stage} failed with exit {process.returncode}; see {log_path}')
    status(stage,'COMPLETE')


def shard_pair(stage,common_args,shard_count=2):
    STAGE_LOGS.mkdir(parents=True,exist_ok=True)
    if shard_count < 1:
        raise ValueError('shard_count must be positive')
    status(stage,'RUNNING',shards=shard_count)
    workers=[]
    try:
        for index in range(shard_count):
            log_path=STAGE_LOGS/f'{stage}_shard_{index}.log'
            handle=log_path.open('a')
            handle.write(f'\n=== restartable {stage} shard {index}/{shard_count} ===\n');handle.flush()
            process=subprocess.Popen([PYTHON,*common_args,str(index),str(shard_count)],cwd=ROOT,
                                     stdout=handle,stderr=subprocess.STDOUT)
            workers.append((process,handle,log_path))
        while any(proc.poll() is None for proc,_,_ in workers):
            if any(proc.poll() not in (None,0) for proc,_,_ in workers):
                raise RuntimeError(f'{stage} shard failed')
            status(stage,'RUNNING',shards=shard_count,pids=[proc.pid for proc,_,_ in workers])
            time.sleep(30)
        if any(proc.returncode for proc,_,_ in workers):
            raise RuntimeError(f'{stage} shard failed')
    except BaseException:
        for proc,_,_ in workers:
            if proc.poll() is None:proc.terminate()
        for proc,_,_ in workers:
            try:proc.wait(timeout=10)
            except subprocess.TimeoutExpired:proc.kill()
        status(stage,'FAILED',logs=[str(p.relative_to(ROOT)) for _,_,p in workers])
        raise
    finally:
        for _,handle,_ in workers:handle.close()
    status(stage,'COMPLETE',shards=shard_count)


def main():
    families,universes=authority()
    cost_path=OUT/'PHASE2B_COST_PROJECTION.json'
    if not cost_path.exists():projection(families,universes)
    if json.loads(cost_path.read_text())['safety_decision']!='SAFE_TO_START':
        raise RuntimeError('Resource preflight blocked execution')
    shard_count=max(1,int(os.environ.get('VIXANA_PHASE2B_WORKERS','2')))
    shard_pair('primary',['scripts/modeling_dataset_phase2b_supervised.py','all','all'],shard_count)
    command('primary_warehouse',['scripts/modeling_dataset_phase2b_supervised_warehouse.py','primary_strict'])
    command('characterization',['scripts/modeling_dataset_phase2b_characterize.py'])
    shard_pair('confirmation',['scripts/modeling_dataset_phase2b_supervised_warehouse.py','confirm','all'],shard_count)
    command('confirmation_warehouse',['scripts/modeling_dataset_phase2b_supervised_warehouse.py','confirmation_strict'])
    for task in ('anomaly','clustering','dimensionality_reduction'):
        command(task,['scripts/modeling_dataset_phase2b_unsupervised.py',task])
    command('qc',['scripts/modeling_dataset_phase2b_qc.py'])
    report=json.loads((OUT/'PHASE2B_QC_REPORT.json').read_text())
    status('FINAL','COMPLETE' if report['warehouse_qc']=='PASS' else 'REVIEW_REQUIRED',
           warehouse_qc=report['warehouse_qc'])


if __name__=='__main__':
    try:main()
    except BaseException as exc:
        status('PIPELINE','FAILED',reason=f'{type(exc).__name__}: {str(exc)[:300]}')
        raise
