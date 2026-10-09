"""Clean acquisition-to-review run. Does not import or invoke any LLM trainer."""
from __future__ import annotations
import argparse
import importlib.metadata
import json
import os
from pathlib import Path
import subprocess
import sys
import time
from .corpus_acquisition_5_10 import sha_file,write_json


def snapshot(paths):
    return {str(p):sha_file(p) for p in sorted(paths) if p.is_file()}


def run(root,cache):
    forbidden=[name for name in ('acquisition','datasets','raw','batches','evaluations','corpus','review_package') if (root/name).exists()]
    if forbidden:raise FileExistsError(f'Clean-run directory already has outputs: {forbidden}')
    (root/'logs').mkdir(parents=True,exist_ok=True)
    source_files=list(Path('backend/automl/v6').glob('*.py'))
    baseline_files=list(Path('artifacts/llm_finetune/dataset_v4').rglob('*'))+list(Path('artifacts/llm_finetune/foundation_5_9').rglob('*'))
    pilot=Path('artifacts/llm_finetune/foundation_5_10')
    for folder in ('corpus','review_package','evaluations','datasets','raw'):baseline_files+=list((pilot/folder).rglob('*'))
    source_hashes=snapshot(source_files);baseline_hashes=snapshot(baseline_files)
    write_json(root/'frozen_inputs.json',{'sources':source_hashes,'preserved_artifacts':baseline_hashes,
      'acquisition_metadata':snapshot((cache/'acquisition').glob('*.json')),
      'primary_source_rights':snapshot((cache/'licensing').rglob('*')),
      'environment':{p:importlib.metadata.version(p) for p in ('numpy','pandas','scikit-learn','catboost','transformers','pyarrow')},
      'clean_start':True,'llm_training_started':False})
    env=dict(os.environ,OMP_NUM_THREADS='1',OPENBLAS_NUM_THREADS='1',MKL_NUM_THREADS='1',NUMEXPR_NUM_THREADS='1',TOKENIZERS_PARALLELISM='false')
    stages=[('acquisition','corpus_acquisition_5_10b',['acquire','--root',str(root),'--cache',str(cache)]),
      ('design','corpus_evaluation_5_10b',['--root',str(root),'--freeze']),
      ('evaluation','corpus_evaluation_5_10b',['--root',str(root)]),
      ('render','corpus_render_5_10b',['--root',str(root)]),
      ('verification','corpus_verify_5_10b',['--root',str(root)]),
      ('refits','corpus_verify_5_10b',['--root',str(root),'--refits'])]
    results=[]
    for name,module,args in stages:
        write_json(root/'logs/status.json',{'phase':name.upper(),'llm_training_started':False})
        print('STAGE_START',name,flush=True);began=time.monotonic()
        log=root/'logs'/f'{name}.log'
        with log.open('w') as stream:
            proc=subprocess.run([sys.executable,'-m','backend.automl.v6.'+module,*args],env=env,stdout=stream,stderr=subprocess.STDOUT)
        results.append({'stage':name,'exit_code':proc.returncode,'seconds':round(time.monotonic()-began,3),'log_sha256':sha_file(log)})
        write_json(root/'stage_results.json',results)
        print('STAGE_FINISHED',name,proc.returncode,results[-1]['seconds'],flush=True)
        if proc.returncode:
            write_json(root/'logs/status.json',{'phase':'FAILED','stage':name,'READY_FOR_PRODUCTION_CORPUS_HUMAN_REVIEW':'NO','MAIN_FINE_TUNING_STARTED':'NO'})
            return 1
    changed_sources=[p for p,h in source_hashes.items() if sha_file(Path(p))!=h]
    changed_baselines=[p for p,h in baseline_hashes.items() if sha_file(Path(p))!=h]
    traces=[]
    for log in (root/'logs').glob('*.log'):
        if 'Traceback (most recent call last)' in log.read_text(errors='replace'):traces.append(log.name)
    if changed_sources or changed_baselines or traces:
        write_json(root/'clean_run_verification.json',{'status':'FAIL','source_changes':changed_sources,'baseline_changes':changed_baselines,'traceback_logs':traces})
        return 1
    write_json(root/'clean_run_verification.json',{'status':'PASS','clean_start':True,'all_stages':results,'unhandled_traceback_count':0,
      'preserved_artifact_count':len(baseline_hashes),'preserved_artifact_mismatches':[],
      'source_files_unchanged_during_run':True,'frozen_inputs_sha256':sha_file(root/'frozen_inputs.json'),
      'acquisition_mode':'Materialized from immutable cached public source bytes/metadata; no old model evaluations or rendered records reused'})
    from .corpus_package_5_10b import package
    stats=package(root)
    print('READY_FOR_HUMAN_REVIEW',json.dumps({k:stats[k] for k in ('TRAIN_EXAMPLES','TRAIN_DATASET_FAMILIES','COMPLETE_OOF_EVALUATIONS','INDEPENDENT_REFITS_PASSED')}),flush=True)
    return 0

if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--root',type=Path,required=True);p.add_argument('--cache',type=Path,required=True);a=p.parse_args()
    sys.exit(run(a.root,a.cache))
