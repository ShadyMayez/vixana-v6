"""Independent artifact/OOF/corpus verifier. Never trusts builder PASS flags."""
from __future__ import annotations

from collections import Counter
from dataclasses import fields
import json
from pathlib import Path

import numpy as np
import pandas as pd
from sklearn.model_selection import train_test_split
from threadpoolctl import threadpool_limits

from .canonical import canonical_digest, to_primitive
from .contracts import MetricDirection, MetricSpec, PredictionKind, TaskSpec, TaskType
from .corpus_acquisition_5_10 import sha_file, write_json
from .modeling_agent_boundary import parse_agent_proposal, ProposalValidator
from .modeling_executor import FoldModelPredictionArtifact
from .modeling_registry import build_default_learner_registry
from .modeling_search import ModelCandidate, reconstruct_complete_oof, compute_evaluation_digest, compute_inner_cv_manifest_digest, compute_metric_score
from .preprocessing_search import DevelopmentOOFFold, validate_development_folds
from .preprocessing_programs import PreprocessingProgram, OperatorInvocation, PreprocessingProgramMetadata
from .preprocessing_executor import PreprocessingExecutor
from .modeling_corpus_preflight import audit_records, token_census, training_messages

ROOT=Path('artifacts/llm_finetune/foundation_5_10')


def require(condition, message):
    if not condition:raise ValueError(message)


def read_jsonl(path):
    return [json.loads(line) for line in path.read_text().splitlines() if line.strip()]


def deserialize_program(data):
    return PreprocessingProgram(program_id=data['program_id'],
      **{k:tuple(OperatorInvocation(**op) for op in data[k]) for k in ('numeric_branch','categorical_branch','text_branch','global_transforms')},
      metadata=PreprocessingProgramMetadata(**data['metadata']),schema_version=data['schema_version'])


def candidate_from_dict(data):
    allowed={f.name for f in fields(ModelCandidate)}
    values={k:v for k,v in data.items() if k in allowed};values['task_type']=TaskType(values['task_type'])
    return ModelCandidate(**values)


def fold_artifact(data):
    data=dict(data)
    data['task_type']=TaskType(data['task_type']);data['prediction_kind']=PredictionKind(data['prediction_kind'])
    for key in ('prediction_row_ids','class_order'):data[key]=tuple(data[key])
    data['predictions']=tuple(tuple(row) for row in data['predictions'])
    return FoldModelPredictionArtifact(**data)


def verify_source_conversion(raw_path, descriptor, payload):
    """Recompute admitted feature/target values from the original downloaded table."""
    raw=pd.read_parquet(raw_path)
    target=descriptor['target_attribute']
    valid=raw.loc[raw[target].notna()]
    if 'source_row_indices' in payload:
        expected_indices=list(map(int,valid.index))
        cap=descriptor.get('source_row_sample_cap')
        if cap is not None and len(valid)>cap:
            positions=sorted(np.random.RandomState(510).choice(len(valid),cap,replace=False).tolist())
            expected_indices=[expected_indices[i] for i in positions]
        require(payload['source_row_indices']==expected_indices,'Source sampling plan mismatch')
        require(len(set(payload['source_row_indices']))==len(payload['source_row_indices']),'Duplicate source rows')
        valid=valid.loc[payload['source_row_indices']]
    require(len(valid)==len(payload['targets']),'Source row conversion mismatch')
    data={};numeric=[];categorical=[]
    for name,original in descriptor['original_feature_names'].items():
        series=valid[original]
        if pd.api.types.is_numeric_dtype(series.dtype) and not isinstance(series.dtype,pd.CategoricalDtype):
            numeric.append(name)
            data[name]=[float(v) if pd.notna(v) and np.isfinite(float(v)) else None for v in series]
        else:
            categorical.append(name)
            data[name]=[str(v) if pd.notna(v) else None for v in series]
    targets=valid[target].astype(float).tolist() if payload['task_type']=='REGRESSION' else valid[target].astype(str).tolist()
    require(canonical_digest(data)==canonical_digest(payload['data']),'Raw source features differ from measured dataset')
    require(targets==payload['targets'],'Raw source targets differ from measured dataset')
    require(numeric==payload['numeric_columns'] and categorical==payload['categorical_columns'],'Source feature type mapping mismatch')


def verify_receipt(receipt, descriptor, payload):
    """Reconstruct folds, transformations, predictions, scores and all scientific bindings."""
    n=len(payload['targets']);task=TaskType(payload['task_type'])
    dev,protected=train_test_split(np.arange(n),test_size=.2,random_state=510,
                     stratify=payload['targets'] if task is not TaskType.REGRESSION else None)
    dev=sorted(int(i) for i in dev);protected=sorted(int(i) for i in protected)
    require(dev==receipt['development_indices'] and protected==receipt['protected_outer_indices'],'Partition custody mismatch')
    require(not set(dev)&set(protected) and set(dev)|set(protected)==set(range(n)),'Partition coverage mismatch')
    ids=tuple(f'r{i}' for i in dev);targets=[payload['targets'][i] for i in dev]
    data={k:[values[i] for i in dev] for k,values in payload['data'].items()}
    outer_digest=canonical_digest({'row_ids':list(ids),'features':data,'targets':targets})
    require(outer_digest==receipt['provenance']['outer_train_fingerprint'],'Development fingerprint mismatch')
    folds=tuple(DevelopmentOOFFold(f['fold_idx'],f['fold_id'],tuple(f['fold_train_row_ids']),tuple(f['fold_val_row_ids']),f['fold_digest']) for f in receipt['inner_folds'])
    validate_development_folds(folds,ids)
    require(len(folds)==3,'Not a complete 3-fold experiment')
    for fold in folds:
        require(set(fold.fold_train_row_ids)==set(ids)-set(fold.fold_val_row_ids),'Fold training membership mismatch')
    cv_digest=compute_inner_cv_manifest_digest(folds)
    require(cv_digest==receipt['provenance']['inner_cv_manifest_digest'],'CV manifest mismatch')
    programs={s['program_digest']:deserialize_program(s['program']) for s in receipt['preprocessing_survivors']}
    for key,program in programs.items():require(program.digest==key,'Preprocessing program digest mismatch')
    metric='rmse' if task is TaskType.REGRESSION else 'roc_auc' if task is TaskType.BINARY else 'log_loss'
    direction=MetricDirection.MAXIMIZE if metric=='roc_auc' else MetricDirection.MINIMIZE
    classes=tuple(sorted(set(targets))) if task is not TaskType.REGRESSION else ()
    spec=TaskSpec(task_id=f"data_{descriptor['dataset_id']}",task_type=task,target_column='target',
      metric=MetricSpec(metric_id=metric,direction=direction,objective_id=metric,reporting_name=metric),class_labels=classes)
    registry=build_default_learner_registry()
    # Independently re-fit preprocessing on each permitted fold's training rows.
    pipelines={}
    by_id={rid:i for i,rid in enumerate(ids)}
    for digest,program in programs.items():
        for fold in folds:
            subset={k:[values[by_id[rid]] for rid in fold.fold_train_row_ids] for k,values in data.items()}
            pipeline=PreprocessingExecutor.fit(program,subset,seed=510+fold.fold_idx,
              training_partition_digest=fold.fold_digest,split_identity=fold.fold_digest,fold_identity=fold.fold_id,
              resource_policy={'thread_limit':1,'memory_limit_bytes':1024**3})
            pipelines[(digest,fold.fold_id)]=pipeline.digest
    verified={};statuses=Counter()
    for evaluation in receipt['all_evaluations']:
        statuses[evaluation['status']]+=1
        if evaluation['status']!='COMPLETED':continue
        cand=candidate_from_dict(evaluation['candidate'])
        require(cand.candidate_digest==evaluation['candidate_digest'],'Candidate identity mismatch')
        expected=compute_evaluation_digest(cand.candidate_digest,descriptor['dataset_sha256'],outer_digest,cv_digest,
                   metric,direction,task_contract_digest=canonical_digest(to_primitive(spec)),learner_registry_digest=registry.digest)
        require(expected==evaluation['evaluation_digest'],'Evaluation identity mismatch')
        artifacts=tuple(fold_artifact(f) for f in evaluation['fold_results'])
        require(len(artifacts)==len(folds),'Missing fold receipt')
        for artifact,fold in zip(artifacts,folds):
            require(artifact.prediction_row_ids==fold.fold_val_row_ids,'Prediction row identity mismatch')
            require(artifact.fold_digest==fold.fold_digest and artifact.fold_id==fold.fold_id,'Fold identity mismatch')
            require(artifact.preprocessing_program_digest==cand.preprocessing_recipe_digest,'Wrong preprocessing binding')
            require(artifact.fitted_preprocessing_pipeline_digest==pipelines[(cand.preprocessing_recipe_digest,fold.fold_id)],'Fold-local preprocessing fit mismatch')
            require(artifact.modeling_program_digest==cand.to_modeling_program(metric_contract=metric).digest,'Wrong executed modeling program')
            require(artifact.learner_id==cand.learner_id,'Learner substitution')
        oof=reconstruct_complete_oof(candidate_digest=cand.candidate_digest,evaluation_digest=expected,
          fold_artifacts=artifacts,outer_train_row_ids=ids,outer_train_targets=targets,task_type=task,
          metric_name=metric,class_order=classes)
        require(oof.digest==evaluation['oof_artifact']['digest'],'Complete-OOF digest mismatch')
        require(to_primitive(oof.to_dict())==evaluation['oof_artifact'],'Complete-OOF contents differ')
        require(abs(oof.primary_metric_score-evaluation['primary_oof_metric'])<1e-12,'OOF metric mismatch')
        scores=[compute_metric_score(task,metric,[targets[by_id[r]] for r in a.prediction_row_ids],a.predictions,class_order=a.class_order) for a in artifacts]
        require(np.allclose(scores,evaluation['per_fold_metrics'],rtol=0,atol=1e-12),'Fold metric mismatch')
        verified[expected]={'candidate':evaluation['candidate'],'oof_digest':oof.digest,
             'dataset_id':descriptor['dataset_id'],'split':descriptor['split'],'family':descriptor['family'],
             'preprocessing_program':programs[cand.preprocessing_recipe_digest].to_dict(),
             'score':oof.primary_metric_score,'task_type':task.value}
    return verified,dict(statuses)


def semantic_key(record, entry):
    proposal=json.loads(record['target'])
    defaults=build_default_learner_registry().get_hyperparameter_space(proposal['learner_id']).default_parameters()
    defaults.update(proposal['hyperparameters'])
    program=entry['preprocessing_program']
    operations={k:program[k] for k in ('numeric_branch','categorical_branch','text_branch','global_transforms')}
    correction=record.get('correction')
    correction_context=None
    if correction:
        feedback=correction['feedback']
        correction_context={k:feedback.get(k) for k in ('rejection_code','field_path','offending_value','expected_contract')}
    # Ignore proposal IDs, wording, rounds, seed-only variation and program display IDs.
    return canonical_digest([record['dataset_family'],record['task_type'],proposal['learner_id'],
                             defaults,operations,correction_context])


def verify(root: Path=ROOT, *, human_sample_name='human_review_500.jsonl', minimum_review_records=500):
    corpus=root/'corpus'
    manifests=[(root,json.loads((root/'acquisition_manifest.json').read_text()))]
    extension=root/'heldout_extension'
    if (extension/'acquisition_manifest.json').exists():
        manifests.append((extension,json.loads((extension/'acquisition_manifest.json').read_text())))
    families={}
    datasets=[]
    for source_root,manifest in manifests:
        require(not set(families)&set(manifest['split_assignments']),'Family crosses acquisition batches')
        families.update(manifest['split_assignments'])
        datasets.extend((source_root,descriptor) for descriptor in manifest['datasets'])
    manifest_hash_before=sha_file(corpus/'sha256_manifest.json')
    stored=json.loads((corpus/'sha256_manifest.json').read_text())
    for name,expected in stored.items():require(sha_file(corpus/name)==expected,f'Corpus hash changed: {name}')
    records=sum([read_jsonl(corpus/f'{split}.records.jsonl') for split in ('train','validation','held_out')],[])
    audit=audit_records(records,family_splits=families)
    require(audit['preflight_status']=='PASS','Admission preflight fails')
    index={};statuses=Counter();receipt_hashes={}
    with threadpool_limits(limits=1):
        for source_root,descriptor in datasets:
            path=source_root/'evaluations'/f"{descriptor['dataset_id']}.json"
            if not path.exists():continue
            require(sha_file(Path(descriptor['data_path']))==descriptor['dataset_sha256'],'Dataset bytes changed')
            require(sha_file(source_root/'raw'/f"{descriptor['dataset_id']}.parquet")==descriptor['raw_sha256'],'Raw acquisition bytes changed')
            require(sha_file(source_root/'acquisition'/f"metadata_{descriptor['dataset_id']}.json")==descriptor['metadata_sha256'],'Source metadata bytes changed')
            receipt=json.loads(path.read_text())
            require(receipt['acquisition_manifest_sha256']==sha_file(source_root/'acquisition_manifest.json'),'Acquisition manifest changed')
            payload=json.loads(Path(descriptor['data_path']).read_text())
            verify_source_conversion(source_root/'raw'/f"{descriptor['dataset_id']}.parquet",descriptor,payload)
            verified,counts=verify_receipt(receipt,descriptor,payload);index.update(verified);statuses.update(counts)
            receipt_hashes[str(path)]=sha_file(path)
            print(f"VERIFIED dataset={descriptor['dataset_id']} complete_oof={len(verified)}",flush=True)
    semantic={};duplicates=[]
    record_ids={r['example_id']:r for r in records}
    for record in records:
        provenance=record['provenance'];entry=index[provenance['source_run_id']]
        require(record['split']==entry['split'] and record['dataset_family']==entry['family'],'Family custody mismatch')
        require(provenance['evidence_sha256']==receipt_hashes[provenance['evidence_file']],'Evidence reference hash mismatch')
        require(provenance['complete_oof_digest']==entry['oof_digest'],'OOF reference mismatch')
        require(provenance['measured_score']==entry['score'],'Invented score')
        proposal=parse_agent_proposal(record['target']);cand=entry['candidate']
        require(proposal.learner_id==cand['learner_id'] and proposal.hyperparameters==cand['hyperparameters'] and proposal.deterministic_seed==cand['seed'],'Target differs from measured experiment')
        require(proposal.preprocessing_program_id==entry['preprocessing_program']['program_id'],'Target survivor differs from measured experiment')
        if record.get('correction'):
            parent=record_ids[record['parent_example_id']]
            require(parent['split']=='train' and parent['dataset_family']==record['dataset_family'],'Correction parent isolation mismatch')
            require(parent['provenance']==provenance,'Correction does not share its empirical parent')
        key=semantic_key(record,entry)
        if key in semantic:duplicates.append([semantic[key],record['example_id']])
        semantic[key]=record['example_id']
    require(not duplicates,f'Semantic duplicates require quarantine: {duplicates[:5]}')
    sample=read_jsonl(corpus/human_sample_name)
    require(len(sample)>=minimum_review_records and len({r['example_id'] for r in sample})==len(sample),'Incomplete human sample')
    for record in sample:
        original=record_ids[record['example_id']]
        require(original['split']=='train','Human sample exposes held-out/validation family')
        expected=dict(original,training_messages=training_messages(original))
        require(record==expected,'Human inspection record incomplete or altered')
    for split in ('train','validation','held_out'):
        serialized=read_jsonl(corpus/f'{split}.jsonl')
        expected=[{'example_id':r['example_id'],'conversations':training_messages(r)} for r in records if r['split']==split]
        require(serialized==expected,'Training chat projection differs from certified records')
    from transformers import AutoTokenizer
    tokenizer=AutoTokenizer.from_pretrained('artifacts/llm_finetune/foundation_5_9',local_files_only=True)
    census=token_census(records,tokenizer=tokenizer,context_limit=2048)
    old=json.loads((corpus/'token_census.json').read_text())
    for key in ('record_count','total_tokens','training_tokens','min_tokens','max_tokens','over_context_limit_count'):
        require(census[key]==old[key],f'Token census mismatch: {key}')
    require(census['over_context_limit_count']==0,'Silent truncation required')
    require(sha_file(corpus/'sha256_manifest.json')==manifest_hash_before,'Corpus changed during independent verification')
    result={'status':'PASS','all_complete_oof_evaluations_verified':len(index),'evaluation_status_counts':dict(statuses),
      'corpus_records_verified':len(records),'unique_empirical_parents_in_corpus':len({r['provenance']['source_run_id'] for r in records}),
      'production_validator':'PASS','complete_oof_reconstruction':'PASS','fold_local_preprocessing_refit':'PASS',
      'prediction_metric_recomputation':'PASS','known_family_alias_and_exact_content_isolation':'PASS',
      'semantic_deduplication':'PASS_STRUCTURAL_EFFECTIVE_CONFIG_AND_RECIPE','semantic_duplicates':duplicates,
      'human_review_complete_training_records':len(sample),'exact_tokenizer_recount':'PASS',
      'raw_source_and_receipt_hashes':'PASS','source_feature_target_reconstruction':'PASS','receipt_sha256':receipt_hashes,
      'corpus_sha256_manifest':sha_file(corpus/'sha256_manifest.json'),
      'important_scope':'Checks this declared tabular/IID corpus. Does not prove unknown source aliases, optimal model choices, predictive superiority or generalization.'}
    write_json(root/'independent_verification.json',result)
    return result


if __name__=='__main__':verify()
