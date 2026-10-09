"""Evidence-selected proposal corpus; sealed families never select training targets."""
from collections import defaultdict,Counter
from copy import deepcopy
import json
import math
from pathlib import Path
import random
import hashlib
import numpy as np
from .canonical import canonical_digest
from .contracts import TaskType
from .corpus_acquisition_5_10 import sha_file,write_json
from .corpus_evaluation_5_10 import make_survivors
from .corpus_render_5_10 import base_records,balanced_select,make_correction,write_jsonl
from .corpus_verify_5_10 import semantic_key
from .modeling_agent_boundary import ModelingAgentContext
from .modeling_agent_prompt import compile_modeling_agent_prompt
from .modeling_corpus_preflight import audit_records,training_messages,chat_token_ids,token_census,sample_training_for_review


def prediction_signature(predictions):
    """Ignore sub-tolerance numeric jitter when identifying redundant measured functions."""
    array=np.round(np.asarray(predictions,dtype='<f8'),12)
    array[array==0]=0.0
    return hashlib.sha256(str(array.shape).encode()+array.tobytes()).hexdigest()


def empirical_selection(records):
    """Only TRAIN is ranked. Non-training records remain the predeclared design."""
    groups=defaultdict(list);selected=[];rejected=[]
    for r in records:
        if r['split']!='train':selected.append(r);continue
        t=json.loads(r['target']);groups[(r['dataset_family'],t['learner_id'],t['preprocessing_program_id'])].append(r)
    for key,group in sorted(groups.items()):
        direction=-1 if group[0]['provenance']['measured_metric']=='roc_auc' else 1
        ranked=sorted(group,key=lambda r:(direction*r['provenance']['measured_score'],r['provenance']['configuration_sha256']))
        chosen=ranked[:math.ceil(len(ranked)/2)]
        for rank,r in enumerate(ranked,1):
            if r in chosen:
                r['target_selection']={'policy':'TRAIN_UPPER_HALF_WITHIN_LEARNER_RECIPE','rank':rank,'pool_count':len(ranked),
                  'pool_evaluation_digests':[p['provenance']['source_run_id'] for p in ranked],
                  'scope':'development_oof_only','optimality_claim':False}
                selected.append(r)
            else:rejected.append({'example_id':r['example_id'],'reason':'LOWER_HALF_DEVELOPMENT_UTILITY','dataset_family':r['dataset_family']})
    return selected,rejected


def enrich_history(records,root):
    by_dataset=defaultdict(list)
    for r in records:by_dataset[r['provenance']['dataset_id']].append(r)
    for did,group in by_dataset.items():
        evidence=json.loads((root/'evaluations'/f'{did}.json').read_text())
        descriptor=evidence['descriptor'];payload=json.loads(Path(descriptor['data_path']).read_text());survivors=make_survivors(payload)
        by_digest={s.program_digest:s for s in survivors};best=None
        by_eval={r['provenance']['source_run_id']:r for r in group}
        maximize=payload['task_type']=='BINARY'
        for evaluation in evidence['all_evaluations']:
            if evaluation['status']!='COMPLETED':continue
            record=by_eval.get(evaluation['evaluation_digest'])
            if record:
                previous=()
                if best:
                    c=best['candidate'];previous=({'learner_id':c['learner_id'],'preprocessing_program_id':by_digest[c['preprocessing_recipe_digest']].candidate_id,
                       'hyperparameters':c['hyperparameters'],'metric_value':round(best['primary_oof_metric'],6)},)
                context=ModelingAgentContext(dataset_profile=record['prompt_context']['profile'],survivors=survivors,
                    task_type=TaskType(record['task_type']),target_name='target',metric_name=record['provenance']['measured_metric'],
                    metric_direction='MAXIMIZE' if maximize else 'MINIMIZE',available_learners=(),hyperparameter_spaces={},
                    budget_summary=record['prompt_context']['budget'],prior_experiment_summaries=previous)
                prompt=compile_modeling_agent_prompt(context)
                record.update(prompt=prompt.user_prompt,system_prompt=prompt.system_prompt,prompt_sha256=prompt.prompt_digest)
                record['prompt_context']['prior']=list(previous)
                record['history_evaluation_digests']=[best['evaluation_digest']] if best else []
                record['construction_role']='empirically_screened_next_trial_not_oracle_label' if record['split']=='train' else 'sealed_fixed_design_next_trial'
            if best is None or ((evaluation['primary_oof_metric']>best['primary_oof_metric']) if maximize else (evaluation['primary_oof_metric']<best['primary_oof_metric'])):best=evaluation


def inspection_sample(records,count=1000):
    train=[r for r in records if r['split']=='train'];chosen={};groups=defaultdict(list)
    for r in train:
        t=json.loads(r['target'])
        for key in [('family',r['dataset_family']),('cell',r['task_type'],t['learner_id'],t['preprocessing_program_id'],r['example_type']),
                    ('correction',r.get('correction',{}).get('expected_rejection_code','none'))]:groups[key].append(r)
        for p,v in t['hyperparameters'].items():groups[('parameter',t['learner_id'],p)].append((v,r))
    for key,group in sorted(groups.items()):
        if key[0]=='parameter':
            group=sorted(group,key=lambda pair:(isinstance(pair[0],str),pair[0],pair[1]['example_id']))
            for _,r in (group[0],group[-1]):chosen[r['example_id']]=r
        else:
            r=min(group,key=lambda r:canonical_digest([510,r['example_id']]))
            chosen[r['example_id']]=r
    if len(chosen)>count:raise ValueError('Required inspection strata exceed sample size')
    # Include difficult profiles (highest missingness/cardinality proxy) before random strata fill.
    for r in sorted(train,key=lambda r:r['prompt_context']['profile']['missing_fraction'],reverse=True)[:20]:chosen[r['example_id']]=r
    for r in sample_training_for_review(records,count=min(len(train),max(count,1200)),seed=510):
        if len(chosen)>=count:break
        original=next((x for x in train if x['example_id']==r['example_id']),None)
        chosen[r['example_id']]=original
    if len(chosen)!=count:raise ValueError('Insufficient unique inspection examples')
    return [dict(deepcopy(r),training_messages=training_messages(r)) for r in chosen.values()]


def render(root):
    out=root/'corpus'
    if out.exists():raise FileExistsError('Final render requires clean directory')
    records,failures=base_records(root)
    enrich_history(records,root)
    # Scientific semantics and identical predictions are checked before selecting targets.
    unique=[];seen=set();prediction_seen=set();predictions={}
    for path in (root/'evaluations').glob('*.json'):
        for e in json.loads(path.read_text())['all_evaluations']:
            if e['status']=='COMPLETED':predictions[e['evaluation_digest']]=prediction_signature(e['oof_artifact']['predictions'])
    for r in records:
        entry={'preprocessing_program':r['preprocessing_operations']}
        key=semantic_key(r,entry)
        t=json.loads(r['target']);pk=(r['dataset_family'],t['learner_id'],predictions[r['provenance']['source_run_id']])
        if key in seen or (r['split']=='train' and pk in prediction_seen):
            failures.append({'example_id':r['example_id'],'reason':'SEMANTIC_OR_IDENTICAL_PREDICTION_DUPLICATE'});continue
        seen.add(key);prediction_seen.add(pk);unique.append(r)
    records,rejections=empirical_selection(unique);failures+=rejections
    from transformers import AutoTokenizer
    tokroot=Path('artifacts/llm_finetune/foundation_5_9');tok=AutoTokenizer.from_pretrained(str(tokroot),local_files_only=True)
    eligible=[]
    for r in records:
        if len(chat_token_ids(tok,training_messages(r)))>2048:failures.append({'example_id':r['example_id'],'reason':'OVER_CONTEXT_LIMIT'})
        else:eligible.append(r)
    train=[r for r in eligible if r['split']=='train'];nontrain=[r for r in eligible if r['split']!='train']
    # Count target is a ceiling only; no duplication to fill it. Corrections <=20% of training.
    initial=balanced_select(train,min(len(train),24000));corrections=[];target=min(6000,len(initial)//4)
    for i,parent in enumerate(balanced_select(initial,len(initial))):
        if len(corrections)>=target:break
        try:
            c=make_correction(parent,i)
            if len(chat_token_ids(tok,training_messages(c)))>2048:failures.append({'example_id':c['example_id'],'reason':'CORRECTION_OVER_CONTEXT_LIMIT'});continue
            corrections.append(c)
        except ValueError as e:failures.append({'example_id':parent['example_id'],'reason':'CORRECTION_REJECTED:'+str(e)})
    final=initial+corrections+nontrain
    manifest=json.loads((root/'acquisition_manifest.json').read_text());audit=audit_records(final,family_splits=manifest['split_assignments'])
    if audit['preflight_status']!='PASS':raise ValueError('Admission audit failed')
    census=token_census(final,tokenizer=tok,context_limit=2048)
    if census['over_context_limit_count']:raise ValueError('Overlength record entered final census')
    census.update(exact_tokenizer='Qwen/Qwen2.5-Coder-3B-Instruct',tokenizer_identity_certification='FROZEN_FOUNDATION_5_9_TOKENIZER_FILES',
      tokenizer_files={n:sha_file(tokroot/n) for n in ('tokenizer.json','tokenizer_config.json','chat_template.jinja')})
    sample=inspection_sample(final)
    out.mkdir()
    for split in ('train','validation','held_out'):
        rows=[r for r in final if r['split']==split]
        write_jsonl(out/f'{split}.records.jsonl',rows);write_jsonl(out/f'{split}.jsonl',[{'example_id':r['example_id'],'conversations':training_messages(r)} for r in rows])
    write_jsonl(out/'CORPUS_PRODUCTION_HUMAN_REVIEW_1000.jsonl',sample)
    write_jsonl(out/'quarantine.jsonl',manifest['quarantine']+failures)
    write_json(out/'token_census.json',census);write_json(out/'preflight.json',audit);write_json(out/'family_splits.json',manifest['split_assignments'])
    write_json(out/'sha256_manifest.json',{p.name:sha_file(p) for p in sorted(out.iterdir()) if p.is_file()})
    print('RENDERED',dict(Counter(r['split'] for r in final)),flush=True)

if __name__=='__main__':
    import argparse
    p=argparse.ArgumentParser();p.add_argument('--root',type=Path,required=True);a=p.parse_args();render(a.root)
