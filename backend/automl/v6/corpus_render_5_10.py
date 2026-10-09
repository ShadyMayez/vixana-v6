"""Render empirical corpus records after completed Vixana evaluations; never train an LLM."""
from __future__ import annotations

from collections import Counter, defaultdict
from copy import deepcopy
import json
from pathlib import Path
import random

import numpy as np

from .canonical import canonical_digest
from .contracts import TaskType
from .corpus_acquisition_5_10 import sha_file, write_json
from .corpus_evaluation_5_10 import make_survivors
from .modeling_agent_boundary import ModelingAgentContext
from .modeling_registry import build_default_learner_registry
from .modeling_agent_prompt import compile_modeling_agent_prompt
from .modeling_corpus_preflight import audit_records, sample_training_for_review, token_census, training_messages, chat_token_ids
from .modeling_evaluation_evidence import validate_response

ROOT = Path('artifacts/llm_finetune/foundation_5_10')


def base_records(root: Path):
    records=[]; failures=[]
    manifest=json.loads((root/'acquisition_manifest.json').read_text())
    for desc in manifest['datasets']:
        evidence_path=root/'evaluations'/f"{desc['dataset_id']}.json"
        if not evidence_path.exists():
            failures.append({'dataset_id':desc['dataset_id'],'reason':'NO_COMPLETED_DATASET_EVIDENCE'});continue
        evidence=json.loads(evidence_path.read_text())
        evidence_sha256=sha_file(evidence_path)
        if evidence['acquisition_manifest_sha256']!=sha_file(root/'acquisition_manifest.json'):
            raise ValueError('Acquisition identity mismatch')
        payload=json.loads(Path(desc['data_path']).read_text())
        if sha_file(Path(desc['data_path']))!=desc['dataset_sha256']:
            raise ValueError('Dataset source changed')
        indices=evidence['development_indices']
        features={k:[values[i] for i in indices] for k,values in payload['data'].items()}
        profile={'row_count':len(indices),'feature_count':len(features),
                 'numeric_column_count':len(payload['numeric_columns']),
                 'categorical_column_count':len(payload['categorical_columns']),
                 'missing_fraction':sum(v is None for col in features.values() for v in col)/(len(indices)*len(features)),
                 'class_count':len(set(payload['targets'][i] for i in indices)) if payload['task_type']!='REGRESSION' else 0}
        survivors=make_survivors(payload)
        by_digest={s.program_digest:s for s in survivors}
        previous=()
        for index,evaluation in enumerate(evidence['all_evaluations']):
            if evaluation['status']!='COMPLETED':
                failures.append({'dataset_id':desc['dataset_id'],'candidate_id':evaluation['candidate']['candidate_id'],
                                 'reason':evaluation['failure_reason'],'status':evaluation['status']});continue
            cand=evaluation['candidate']
            survivor=by_digest[cand['preprocessing_recipe_digest']]
            task=TaskType(payload['task_type'])
            metric=evaluation['oof_artifact']['metric_name']
            ctx=ModelingAgentContext(dataset_profile=profile,survivors=survivors,task_type=task,target_name='target',
                 metric_name=metric,metric_direction='MAXIMIZE' if metric=='roc_auc' else 'MINIMIZE',
                 available_learners=(),hyperparameter_spaces={},
                 budget_summary={'remaining_candidates':len(evidence['all_evaluations'])-index,'thread_limit':1},
                 prior_experiment_summaries=previous)
            prompt=compile_modeling_agent_prompt(ctx)
            proposal={'proposal_id':'p_'+evaluation['evaluation_digest'][:16],
                      'learner_id':cand['learner_id'],'preprocessing_program_id':survivor.candidate_id,
                      'hyperparameters':cand['hyperparameters'],'deterministic_seed':cand['seed'],'round_number':1,
                      'rationale':'Explore a registered configuration with the available development features and preprocessing recipe.'}
            target=json.dumps(proposal,sort_keys=True)
            check=validate_response(target,task_type=task.value,survivor_ids=[s.candidate_id for s in survivors])
            if not check['accepted']:
                raise ValueError(f'Executed candidate does not pass proposal boundary: {check}')
            record={'example_id':'ex_'+evaluation['evaluation_digest'][:20],
              'example_type':'TYPE_A_PROPOSAL','dataset_family':desc['family'],'split':desc['split'],
              'task_type':task.value,'prompt':prompt.user_prompt,'system_prompt':prompt.system_prompt,
              'target':target,'active_survivor_ids':[s.candidate_id for s in survivors],
              'provenance':{'source':'VIXANA_COMPLETE_OOF_ON_OPENML',
                'source_run_id':evaluation['evaluation_digest'],'configuration_sha256':evaluation['candidate_digest'],
                'dataset_id':desc['dataset_id'],'dataset_sha256':desc['dataset_sha256'],
                'original_data_url':desc['source_url'],'license':desc['license'],
                'license_source':desc['license_source'],'attribution':desc['attribution'],
                'external_research_ancestors':desc['external_research_ancestors'],
                'evidence_file':str(evidence_path),'evidence_sha256':evidence_sha256,
                'candidate_id':cand['candidate_id'],'preprocessing_digest':survivor.program_digest,
                'complete_oof_digest':evaluation['oof_artifact']['digest'],
                'measured_metric':metric,'measured_score':evaluation['primary_oof_metric'],
                'external_score_reused':False},
              'prompt_context':{'profile':profile,'budget':ctx.budget_summary,'prior':list(previous)},
              'prompt_sha256':prompt.prompt_digest,
              'construction_role':'next_search_trial_not_an_optimal_model_label',
              'preprocessing_operations':{key:survivor.program.to_dict()[key] for key in ('numeric_branch','categorical_branch','text_branch','global_transforms')}}
            records.append(record)
            # Only a previously completed development evaluation enters the next prompt.
            previous=({'learner_id':cand['learner_id'],'preprocessing_program_id':survivor.candidate_id,
                       'hyperparameters':cand['hyperparameters'],'metric_value':round(evaluation['primary_oof_metric'],6)},)
    return records,failures


def balanced_select(records,count):
    """Training-only deterministic round-robin across task/learner/recipe/family strata."""
    if any(r['split']!='train' for r in records):raise ValueError('No validation/held-out balancing')
    if len(records)<count:raise ValueError(f'Only {len(records)} qualified training parents; need {count}')
    groups=defaultdict(list)
    for record in records:
        target=json.loads(record['target'])
        groups[(record['task_type'],target['learner_id'],target['preprocessing_program_id'],record['dataset_family'])].append(record)
    rng=random.Random(510)
    for group in groups.values():rng.shuffle(group)
    keys=sorted(groups);rng.shuffle(keys)
    selected=[]
    while len(selected)<count:
        for key in keys:
            if groups[key]:
                selected.append(groups[key].pop())
                if len(selected)==count:break
    return selected


def make_correction(parent,index):
    if parent['split']!='train':raise ValueError('Only training families generate correction examples')
    record=deepcopy(parent);target=json.loads(parent['target']);bad=deepcopy(target)
    kind=index%7
    if kind==0:bad['hyperparameters']['unregistered_parameter']=1
    elif kind==1:
        parameter=next(iter(bad['hyperparameters']))
        # Always cause an actual type or domain rejection; no invented feedback.
        bad['hyperparameters'][parameter]=-1000
    elif kind==2:
        parameter=next(iter(bad['hyperparameters']))
        bad['hyperparameters'][parameter]=1000000
    elif kind==3:bad['learner_id']='xgboost'
    elif kind==4:bad['preprocessing_program_id']='not_an_active_survivor'
    elif kind==5:bad['unexpected_extra_field']='invalid'
    else:bad['hyperparameters'][next(iter(bad['hyperparameters']))]='invalid_choice'
    raw=json.dumps(bad,sort_keys=True)
    result=validate_response(raw,task_type=parent['task_type'],survivor_ids=parent['active_survivor_ids'],max_rounds=2)
    if result['accepted'] or result['feedback']['hard_stop']:
        raise ValueError('Mutation failed to produce a recoverable real rejection')
    record['example_id']=parent['example_id']+'_correction'
    record['example_type']='TYPE_B_CORRECTION'
    record['parent_example_id']=parent['example_id']
    target['round_number']=2;target['parent_proposal_id']=target['proposal_id'];target['proposal_id']+='_repair'
    record['target']=json.dumps(target,sort_keys=True)
    record['correction']={'invalid_response':raw,'expected_rejection_code':result['feedback']['rejection_code'],
                          'feedback':result['feedback']}
    return record


def write_jsonl(path,rows):
    path.write_text(''.join(json.dumps(r,sort_keys=True,allow_nan=False)+'\n' for r in rows))


def render(root: Path=ROOT):
    output=root/'corpus'
    if output.exists():raise FileExistsError('Do not overwrite a constructed corpus; use a reviewed new version')
    records,failures=base_records(root)
    # Tokenizer loads locally from the frozen checkpoint; no weights or GPU involved.
    from transformers import AutoTokenizer
    tok_path=Path('artifacts/llm_finetune/foundation_5_9')
    tokenizer=AutoTokenizer.from_pretrained(str(tok_path),local_files_only=True)
    eligible=[]
    for record in records:
        tokens=chat_token_ids(tokenizer,training_messages(record))
        if len(tokens)>2048:
            failures.append({'example_id':record['example_id'],'reason':'OVER_2048_TOKENS','tokens':len(tokens)})
        else:eligible.append(record)
    unique=[];seen=set();registry=build_default_learner_registry()
    for record in eligible:
        target=json.loads(record['target'])
        params=registry.get_hyperparameter_space(target['learner_id']).default_parameters()
        params.update(target['hyperparameters'])
        signature=canonical_digest([record['dataset_family'],record['task_type'],target['learner_id'],
                                    params,record['preprocessing_operations']])
        if signature in seen:
            failures.append({'example_id':record['example_id'],'reason':'SEMANTIC_EQUIVALENT_EFFECTIVE_RECIPE_AND_CONFIGURATION'})
        else:
            seen.add(signature);unique.append(record)
    eligible=unique
    initial=balanced_select([r for r in eligible if r['split']=='train'],800)
    corrections=[]
    for i,parent in enumerate(balanced_select(initial,len(initial))):
        correction=make_correction(parent,i)
        tokens=chat_token_ids(tokenizer,training_messages(correction))
        if len(tokens)<=2048:corrections.append(correction)
        else:failures.append({'example_id':correction['example_id'],'reason':'CORRECTION_OVER_2048_TOKENS','tokens':len(tokens)})
        if len(corrections)==200:break
    if len(corrections)!=200:raise ValueError(f'Only {len(corrections)} corrections fit the context budget')
    all_records=initial+corrections+[r for r in eligible if r['split']!='train']
    manifest=json.loads((root/'acquisition_manifest.json').read_text())
    audit=audit_records(all_records,family_splits=manifest['split_assignments'])
    if audit['preflight_status']!='PASS':raise ValueError(f'Corpus admission preflight failed: {audit}')
    output.mkdir()
    for split in ('train','validation','held_out'):
        selected=[r for r in all_records if r['split']==split]
        write_jsonl(output/f'{split}.records.jsonl',selected)
        write_jsonl(output/f'{split}.jsonl',[{'example_id':r['example_id'],'conversations':training_messages(r)} for r in selected])
    write_jsonl(output/'human_review_500.jsonl',sample_training_for_review(all_records))
    write_jsonl(output/'quarantine.jsonl',manifest['quarantine']+failures)
    census=token_census(all_records,tokenizer=tokenizer,context_limit=2048)
    census['exact_tokenizer']='Qwen/Qwen2.5-Coder-3B-Instruct'
    census['tokenizer_files']={name:sha_file(tok_path/name) for name in ('tokenizer.json','tokenizer_config.json','chat_template.jinja')}
    census['tokenizer_identity_certification']='FROZEN_FOUNDATION_5_9_TOKENIZER_FILES'
    write_json(output/'token_census.json',census)
    write_json(output/'preflight.json',audit)
    write_json(output/'family_splits.json',manifest['split_assignments'])
    write_json(output/'sha256_manifest.json',{p.name:sha_file(p) for p in sorted(output.iterdir()) if p.is_file()})
    print(f'CORPUS_RENDERED train=1000 total={len(all_records)} families={audit["family_count"]}',flush=True)


if __name__=='__main__':render()
