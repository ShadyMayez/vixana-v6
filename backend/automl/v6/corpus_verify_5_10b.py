"""Independent custody, prompt/history, target selection and randomized raw-data refits."""
from collections import defaultdict
import json
from pathlib import Path
import random
import re
import hashlib
import numpy as np
import pandas as pd
from threadpoolctl import threadpool_limits
from .canonical import canonical_digest
from .contracts import TaskType,TaskSpec,MetricSpec,MetricDirection
from .corpus_acquisition_5_10 import sha_file,write_json
from .corpus_acquisition_5_10b import family,row_signatures,normalized_row_signatures,origin_key,PILOT,LICENSES
from .corpus_verify_5_10 import verify,require,read_jsonl,candidate_from_dict,deserialize_program,verify_source_conversion
from .modeling_agent_boundary import ModelingAgentContext
from .modeling_agent_prompt import compile_modeling_agent_prompt
from .modeling_agent_external_evidence import EvidenceLeakageScanner
from .modeling_corpus_preflight import training_messages
from .modeling_search import ModelingSearchEngine,ModelingSearchBudget
from .preprocessing_search import SurvivorRecipeDescriptor,DevelopmentOOFFold


def survivors_from_receipt(receipt):
    return tuple(SurvivorRecipeDescriptor(s['candidate_id'],s['program_digest'],deserialize_program(s['program']),
      tuple(s['champion_for_probe_families']),s['best_probe_id'],s['best_metric_value'],s['selection_reason']) for s in receipt['preprocessing_survivors'])


def verify_expansion(root):
    proof=verify(root,human_sample_name='CORPUS_PRODUCTION_HUMAN_REVIEW_1000.jsonl',minimum_review_records=1000)
    manifest=json.loads((root/'acquisition_manifest.json').read_text());plan=json.loads((root/'evaluation_plan.json').read_text())
    require(plan['acquisition_manifest_sha256']==sha_file(root/'acquisition_manifest.json'),'Frozen design custody changed')
    records=sum([read_jsonl(root/'corpus'/f'{s}.records.jsonl') for s in ('train','validation','held_out')],[])
    by_dataset=defaultdict(list)
    for r in records:
        for message in training_messages(r):
            leak,detail=EvidenceLeakageScanner.scan_for_leakage(message['content'])
            require(not leak,f'Training message leakage: {detail}')
        by_dataset[r['provenance']['dataset_id']].append(r)
    inherited={}
    for source in (PILOT,PILOT/'heldout_extension'):
        for d in json.loads((source/'acquisition_manifest.json').read_text())['datasets']:inherited[family(d['dataset_name'])]=d['split']
    contents=[];near_contents=[];origins=set();functions=set();selection_checked=0;context_checked=0
    for d in manifest['datasets']:
        original=json.loads((root/'acquisition'/f"metadata_{d['dataset_id']}.json").read_text())['data_set_description']
        require(str(original['id'])==d['dataset_id'] and original['parquet_url']==d['source_url'],'Raw dataset locator differs from source metadata')
        require(original['default_target_attribute']==d['target_attribute'],'Unapproved source target change')
        source_columns=pd.read_parquet(root/'raw'/f"{d['dataset_id']}.parquet").columns.tolist()
        ignored=set(str(original.get('ignore_attribute','')).split(','))|{original.get('row_id_attribute'),d['target_attribute']}
        require([c for c in source_columns if c not in ignored]==list(d['original_feature_names'].values()),'Undeclared source feature selection')
        resolution=d.get('upstream_license_resolution')
        if resolution:
            uid=resolution['uci_id'];primary=json.loads((root/'licensing'/f'uci_{uid}.json').read_text())['data']
            frozen_resolution=json.loads((root/'licensing/resolutions.json').read_text())['datasets'][d['dataset_id']]
            require(resolution==frozen_resolution,'Descriptor differs from source rights resolution')
            require(primary['uci_id']==uid,'Upstream licensing dataset identity differs')
            require(sha_file(root/'licensing'/f'uci_{uid}.json')==resolution['uci_api_sha256'],'Upstream identity evidence changed')
            require(sha_file(root/'licensing'/f'uci_{uid}.html')==resolution['license_page_sha256'],'Upstream license evidence changed')
            require(primary['repository_url']==d['license_source'] and d['license']=='CC BY 4.0','License source or declaration changed')
            require(re.search(r'This dataset is licensed under a\s*<a href="https://creativecommons.org/licenses/by/4.0/legalcode"',
                              (root/'licensing'/f'uci_{uid}.html').read_text()) is not None,'Missing primary dataset license declaration')
            require(resolution['openml_metadata_sha256']==d['metadata_sha256'],'License bound to different OpenML source')
            from .corpus_source_rights_5_10b import linked_id,normalize
            official=json.loads((root/'licensing/uci_catalog.json').read_text())['data']
            original=json.loads((root/'acquisition'/f"metadata_{d['dataset_id']}.json").read_text())['data_set_description']
            require(linked_id(original,{normalize(r['name']):int(r['id']) for r in official})==uid,'Upstream license lacks explicit identity link')
            if d.get('source_task_resolution'):
                require(primary.get('tasks')==['Classification'] and d['task_type'] in ('BINARY','MULTICLASS'),'Primary task override contradicts source')
                require(d['source_task_resolution']['resolved_target']==original['default_target_attribute'],'Primary task changed target column')
        else:
            require(original.get('licence')==d['license'] and d['license'] in LICENSES,'Dataset rights declaration is not admitted')
        require(d['family']==(resolution['canonical_family'] if resolution else family(d['dataset_name'])),'Dataset family alias mismatch')
        if d['family'] in inherited:require(d['split']==inherited[d['family']],'Pilot family split changed')
        payload=json.loads(Path(d['data_path']).read_text());sig=row_signatures(payload)
        require(canonical_digest(sorted(sig.items()))==d['source_content_multiset_digest'],'Source content identity differs')
        for old in contents:require(sum((sig&old).values())/min(sum(sig.values()),sum(old.values()))<.8,'Source content overlap across admitted families')
        contents.append(sig)
        near=normalized_row_signatures(payload)
        for old in near_contents:require(sum((near&old).values())/min(sum(near.values()),sum(old.values()))<.8,'Affine-normalized source near-duplicate')
        near_contents.append(near)
        origin=origin_key(d.get('attribution',{}).get('original_data_url'))
        if origin:
            require(origin not in origins,'Repeated upstream dataset locator');origins.add(origin)
        path=root/'evaluations'/f"{d['dataset_id']}.json"
        if not path.exists():
            require(not by_dataset[d['dataset_id']],'Record from missing evaluation');continue
        receipt=json.loads(path.read_text());survivors=survivors_from_receipt(receipt);by_digest={s.program_digest:s for s in survivors}
        for name,expected in receipt['batch_receipt_sha256'].items():require(sha_file(Path(name))==expected,'Batch receipt changed')
        require(receipt['evaluation_plan_sha256']==sha_file(root/'evaluation_plan.json'),'Evaluation plan changed')
        actual=[e['candidate_digest'] for e in receipt['all_evaluations']]
        failures=json.loads((root/'batch_failures'/f"{d['dataset_id']}.json").read_text())
        actual += [digest for fail in failures for digest in fail['candidate_digests']]
        require(sorted(actual)==sorted(plan['datasets'][d['dataset_id']]['candidate_digests']),'Planned candidates missing or added')
        completed=[e for e in receipt['all_evaluations'] if e['status']=='COMPLETED'];index={e['evaluation_digest']:e for e in completed}
        positions={e['evaluation_digest']:i for i,e in enumerate(completed)}
        dev=receipt['development_indices'];data={k:[v[i] for i in dev] for k,v in payload['data'].items()}
        profile={'row_count':len(dev),'feature_count':len(data),'numeric_column_count':len(payload['numeric_columns']),
          'categorical_column_count':len(payload['categorical_columns']),
          'missing_fraction':sum(v is None for col in data.values() for v in col)/(len(dev)*len(data)),
          'class_count':len(set(payload['targets'][i] for i in dev)) if d['task_type']!='REGRESSION' else 0}
        maximize=d['task_type']=='BINARY'
        for r in by_dataset[d['dataset_id']]:
            e=index[r['provenance']['source_run_id']];prior=completed[:positions[e['evaluation_digest']]]
            for field in ('dataset_id','dataset_sha256','license','license_source','attribution'):
                require(r['provenance'][field]==d[field],f'Record provenance differs from admitted source: {field}')
            if r['split']=='train' and r['example_type']=='TYPE_A_PROPOSAL':
                array=np.round(np.asarray(e['oof_artifact']['predictions'],dtype='<f8'),12)
                array[array==0]=0.0
                signature=hashlib.sha256(str(array.shape).encode()+array.tobytes()).hexdigest()
                key=(r['dataset_family'],e['candidate']['learner_id'],signature)
                require(key not in functions,'Redundant empirical function in training targets')
                functions.add(key)
            best=(max if maximize else min)(prior,key=lambda p:p['primary_oof_metric']) if prior else None
            expected=[]
            if best:
                c=best['candidate'];expected=[{'learner_id':c['learner_id'],'preprocessing_program_id':by_digest[c['preprocessing_recipe_digest']].candidate_id,
                    'hyperparameters':c['hyperparameters'],'metric_value':round(best['primary_oof_metric'],6)}]
            require(r['prompt_context']['profile']==profile,'Prompt profile differs from development data')
            original_position=next(i for i,p in enumerate(receipt['all_evaluations']) if p['evaluation_digest']==e['evaluation_digest'])
            require(r['prompt_context']['budget']=={'remaining_candidates':len(receipt['all_evaluations'])-original_position,'thread_limit':1},'Prompt budget differs from execution order')
            require(r['prompt_context']['prior']==expected,'Prompt history differs from previous development trials')
            require(r['history_evaluation_digests']==([best['evaluation_digest']] if best else []),'Future/incorrect history evidence')
            context=ModelingAgentContext(dataset_profile=profile,survivors=survivors,task_type=TaskType(d['task_type']),target_name='target',
              metric_name=e['oof_artifact']['metric_name'],metric_direction='MAXIMIZE' if maximize else 'MINIMIZE',available_learners=(),hyperparameter_spaces={},
              budget_summary=r['prompt_context']['budget'],prior_experiment_summaries=tuple(expected))
            prompt=compile_modeling_agent_prompt(context)
            require(r['prompt']==prompt.user_prompt and r['system_prompt']==prompt.system_prompt and r['prompt_sha256']==prompt.prompt_digest,'Production prompt reconstruction differs')
            context_checked+=1
            selection=r.get('target_selection')
            if r['split']=='train':
                require(selection is not None,'Training target lacks empirical utility screen')
                pool=[index[digest] for digest in selection['pool_evaluation_digests']]
                require(len(pool)==len(set(selection['pool_evaluation_digests']))==selection['pool_count'],'Selection pool duplicates')
                require(all(p['candidate']['learner_id']==e['candidate']['learner_id'] and p['candidate']['preprocessing_recipe_digest']==e['candidate']['preprocessing_recipe_digest'] for p in pool),'Utility screen mixes task/configuration custody')
                expected_ranked=sorted(pool,key=lambda p:((-1 if maximize else 1)*p['primary_oof_metric'],p['candidate_digest']))
                rank=next(i for i,p in enumerate(expected_ranked,1) if p['evaluation_digest']==e['evaluation_digest'])
                require(selection['rank']==rank and rank<=(len(pool)+1)//2,'Target not in upper half of declared measured pool')
                selection_checked+=1
            else:require(selection is None and not r.get('correction'),'Sealed-family performance selection/correction')
    proof.update(expansion_contexts_verified=context_checked,training_utility_selections_verified=selection_checked,
      pilot_split_custody='PASS',frozen_candidate_design='PASS',source_content_overlap='PASS',production_prompt_reconstruction='PASS',
      future_result_excluded_from_prompt='PASS',heldout_target_selection='FIXED_DESIGN_NO_PERFORMANCE_SELECTION')
    proof.update(training_prediction_novelty='PASS_ROUNDED_12_DECIMALS_WITHIN_FAMILY_LEARNER',
      source_target_feature_coverage='PASS',source_rights_identity='PASS_ORIGINAL_DECLARATION_OR_EXPLICIT_LINKED_PRIMARY_SOURCE')
    write_json(root/'independent_verification.json',proof)
    return proof


def refit_sample(root):
    """One seeded random completed experiment in EACH training family/learner/recipe cell."""
    manifest=json.loads((root/'acquisition_manifest.json').read_text());results=[];selection=[]
    for d in manifest['datasets']:
        if d['split']!='train':continue
        path=root/'evaluations'/f"{d['dataset_id']}.json"
        if not path.exists():continue
        receipt=json.loads(path.read_text());groups=defaultdict(list)
        for e in receipt['all_evaluations']:
            if e['status']=='COMPLETED':groups[(e['candidate']['learner_id'],e['candidate']['preprocessing_recipe_digest'])].append(e)
        for key,group in sorted(groups.items()):
            selected=random.Random('510b-refit:'+d['family']+str(key)).choice(sorted(group,key=lambda e:e['evaluation_digest']))
            selection.append({'dataset_id':d['dataset_id'],'evaluation_digest':selected['evaluation_digest'],'cell':[d['family'],d['task_type'],*key]})
    write_json(root/'refit_sampling_plan.json',{'seed':'510b-refit','selection':selection,'selection_uses_scores':False})
    by_did=defaultdict(list)
    for s in selection:by_did[s['dataset_id']].append(s)
    with threadpool_limits(limits=1):
        for d in manifest['datasets']:
            if d['dataset_id'] not in by_did:continue
            path=root/'evaluations'/f"{d['dataset_id']}.json";receipt=json.loads(path.read_text());payload=json.loads(Path(d['data_path']).read_text())
            raw=root/'raw'/f"{d['dataset_id']}.parquet";require(sha_file(raw)==d['raw_sha256'],'Raw source changed before refit')
            verify_source_conversion(raw,d,payload)
            # Rebuild physical fit arrays from raw source, not saved predictions or transformed features.
            frame=pd.read_parquet(raw).loc[payload['source_row_indices']]
            data={}
            for name,original in d['original_feature_names'].items():
                series=frame[original]
                data[name]=[float(v) if pd.notna(v) and np.isfinite(float(v)) else None for v in series] if name in payload['numeric_columns'] else [str(v) if pd.notna(v) else None for v in series]
            y=frame[d['target_attribute']].astype(float).tolist() if d['task_type']=='REGRESSION' else frame[d['target_attribute']].astype(str).tolist()
            dev=receipt['development_indices'];ids=[f'r{i}' for i in dev];features={k:[v[i] for i in dev] for k,v in data.items()};targets=[y[i] for i in dev]
            task=TaskType(d['task_type']);metric='rmse' if task is TaskType.REGRESSION else 'roc_auc' if task is TaskType.BINARY else 'log_loss'
            spec=TaskSpec(task_id=f"data_{d['dataset_id']}",task_type=task,target_column='target',
              metric=MetricSpec(metric_id=metric,direction=MetricDirection.MAXIMIZE if metric=='roc_auc' else MetricDirection.MINIMIZE,objective_id=metric,reporting_name=metric),class_labels=tuple(sorted(set(targets))) if task is not TaskType.REGRESSION else ())
            folds=tuple(DevelopmentOOFFold(f['fold_idx'],f['fold_id'],tuple(f['fold_train_row_ids']),tuple(f['fold_val_row_ids']),f['fold_digest']) for f in receipt['inner_folds'])
            survivors=survivors_from_receipt(receipt);index={e['evaluation_digest']:e for e in receipt['all_evaluations']}
            for chosen in by_did[d['dataset_id']]:
                old=index[chosen['evaluation_digest']];candidate=candidate_from_dict(old['candidate'])
                result=ModelingSearchEngine.search(outer_train_data=features,outer_train_row_ids=ids,outer_train_targets=targets,task_spec=spec,
                  preprocessing_survivors=survivors,dataset_fingerprint=d['dataset_sha256'],outer_train_fingerprint=receipt['provenance']['outer_train_fingerprint'],
                  inner_folds=folds,custom_candidates=[candidate],seed=510,isolate_worker=False,resource_policy={'thread_limit':1,'memory_limit_bytes':1024**3},
                  budget=ModelingSearchBudget(max_candidates=1,max_fits=3,thread_limit=1))
                new=result.winning_evaluation
                require(new is not None and new.evaluation_digest==old['evaluation_digest'],'Raw refit failed or changed identity')
                require(np.allclose(new.oof_artifact.predictions,old['oof_artifact']['predictions'],rtol=0,atol=1e-12),'Raw refit predictions differ')
                require(abs(new.primary_oof_metric-old['primary_oof_metric'])<=1e-12,'Raw refit metric differs')
                results.append(dict(chosen,status='PASS',prediction_absolute_tolerance=1e-12,evidence_sha256=sha_file(path)))
            print('RAW_REFITS_VERIFIED',d['dataset_id'],len(results),flush=True)
    result={'status':'PASS','complete_oof_refits':len(results),'actual_model_fits':3*len(results),'records':results,
      'selection':'Seeded random experiment per training family/learner/recipe cell; no score-based selection',
      'sampling_plan_sha256':sha_file(root/'refit_sampling_plan.json')}
    write_json(root/'independent_refit_verification.json',result)
    return result

if __name__=='__main__':
    import argparse
    p=argparse.ArgumentParser();p.add_argument('--root',type=Path,required=True);p.add_argument('--refits',action='store_true');a=p.parse_args()
    refit_sample(a.root) if a.refits else verify_expansion(a.root)
