"""Pre-fit candidate applicability and supervised categorical feature views."""
from __future__ import annotations

import math
from typing import Any

from backend.automl.v6.type_inference import InferredType,infer_column_type
from modeling_dataset_phase1 import digest,encoded

VIEW_POLICY='phase1_declared_categorical_long_label_token_v1'
REMEDIATED_FIELDS={'openml:46918':('feature_2',),'openml:46960':('feature_8',)}


def supervised_feature_view(payload:dict[str,Any],dataset_id:str):
    """Preserve category identity with short, deterministic, nonnumeric tokens.

    The V6 inference heuristic classifies verbose repeated category labels as
    TEXT. This Phase-1 view changes only the two audited categorical fields;
    it never reads targets and never changes V6 legality rules.
    """
    fields=REMEDIATED_FIELDS.get(dataset_id,())
    if not fields:return payload,None
    transformed=dict(payload)
    transformed['data']=dict(payload['data'])
    details=[]
    for field in fields:
        if field not in payload['categorical_columns']:
            raise ValueError('Remediated field is not declared categorical:'+field)
        raw=payload['data'][field]
        original=infer_column_type(raw,field)
        if original.inferred_type is not InferredType.TEXT:
            raise ValueError('Expected verbose-category inference no longer reproduces:'+field)
        mapping={value:'cat_'+digest(encoded(value))[:20] for value in raw if value is not None}
        if len(set(mapping.values()))!=len(mapping):raise ValueError('Category token collision')
        values=[None if value is None else mapping[value] for value in raw]
        after=infer_column_type(values,field)
        if after.inferred_type is not InferredType.CATEGORICAL:
            raise ValueError('Remediated field is still not categorical:'+field)
        transformed['data'][field]=values
        details.append({'field':field,'raw_inferred_type':original.inferred_type.value,
                        'view_inferred_type':after.inferred_type.value,
                        'distinct_categories':len(mapping),'mapping_sha256':digest(encoded(mapping))})
    view={'policy':VIEW_POLICY,'dataset_id':dataset_id,'fields':details,
          'feature_view_sha256':digest(encoded(transformed['data'])),
          'target_values_read_by_transform':False}
    return transformed,view


def constraints(task:str,candidate:dict[str,Any]):
    algorithm=candidate.get('algorithm') or candidate.get('learner_id')
    categorical_support=task!='dimensionality_reduction'
    parameters=candidate.get('hyperparameters',candidate.get('base_hyperparameters',{}))
    return {'supported_task_class':task,'supported_task_types':candidate.get('applicable_tasks',[task]),
            'algorithm':algorithm,'minimum_samples':5 if task!='clustering' else 3,
            'minimum_features':1,'dense_supported':True,'sparse_supported':False,
            'support_scope':'PHASE1_EXECUTOR_DENSE_FEATURE_VIEW',
            'categorical_supported':categorical_support,
            'known_k_requirement':'TASK_SUPPLIED_K' if candidate.get('k_mode')=='KNOWN_K_MODE' else 'NONE',
            'component_count':parameters.get('n_components') if task=='dimensionality_reduction' else None,
            'incremental_batch_size':parameters.get('batch_size') if algorithm=='IncrementalPCA' else None,
            'svd_solver':parameters.get('algorithm') if algorithm=='TruncatedSVD' else None,
            'cluster_count':parameters.get('n_clusters',parameters.get('n_components')) if task=='clustering' else None,
            'candidate_k_values':candidate.get('candidate_k_values') if task=='clustering' else None,
            'neighbor_count':parameters.get('n_neighbors') if algorithm=='LocalOutlierFactor' else None,
            'preprocessing_program_id':candidate.get('preprocessing_program_id'),
            'metric_supported':{'clustering':'adjusted_mutual_info','anomaly_detection':'average_precision',
                'dimensionality_reduction':'normalized_reconstruction_mse','supervised':'TASK_SPECIFIC_OOF'}[task],
            'preprocessing_compatibility':'NUMERIC_ONLY' if task=='dimensionality_reduction' else 'DECLARED_FEATURE_PARTITION'}


def supervised_applicability(family,candidate,payload,*,feature_view_applied=False):
    if family['task_type'] not in candidate['applicable_tasks']:
        return 'NOT_APPLICABLE','TASK_TYPE'
    if len(payload['targets'])<5:return 'NOT_APPLICABLE','MINIMUM_SAMPLES'
    if not payload['data']:return 'NOT_APPLICABLE','MINIMUM_FEATURES'
    if candidate['preprocessing_program_id']=='surv_native_categorical' and not payload['categorical_columns']:
        return 'NOT_APPLICABLE','NATIVE_CATEGORICAL_REQUIRES_CATEGORY'
    viewed=payload if feature_view_applied else supervised_feature_view(payload,family['dataset_id'])[0]
    for field in viewed['categorical_columns']:
        inferred=infer_column_type(viewed['data'][field],field).inferred_type
        if inferred not in (InferredType.CATEGORICAL,InferredType.BOOLEAN):
            return 'NOT_APPLICABLE','CATEGORICAL_SCHEMA_'+inferred.value
    return 'APPLICABLE','SUPPORTED'


def unsupervised_applicability(task,family,candidate,profile=None):
    profile=profile or {}
    rows=profile.get('rows',family['rows'])
    numeric=len(profile['numeric_columns']) if 'numeric_columns' in profile else (family['numeric_feature_count'] or 0)
    categorical=len(profile['categorical_columns']) if 'categorical_columns' in profile else (family['categorical_feature_count'] or 0)
    if rows<5:return 'NOT_APPLICABLE','MINIMUM_SAMPLES'
    if numeric+categorical<1:return 'NOT_APPLICABLE','MINIMUM_FEATURES'
    if task=='dimensionality_reduction':
        if numeric<1:return 'NOT_APPLICABLE','NUMERIC_FEATURES_REQUIRED'
        n=int(candidate['hyperparameters']['n_components'])
        min_train=rows-math.ceil(rows/5)
        bound=min(numeric,min_train)
        algorithm=candidate['algorithm']
        if algorithm=='TruncatedSVD' and candidate['hyperparameters']['algorithm']=='arpack':
            if n>=bound:return 'NOT_APPLICABLE','ARPACK_REQUIRES_COMPONENTS_BELOW_MATRIX_RANK_BOUND'
        elif n>bound:
            return 'NOT_APPLICABLE','COMPONENTS_EXCEED_MATRIX_DIMENSION'
        if algorithm=='IncrementalPCA' and n>candidate['hyperparameters']['batch_size']:
            return 'NOT_APPLICABLE','COMPONENTS_EXCEED_BATCH_SIZE'
        return 'APPLICABLE','SUPPORTED'
    if task=='clustering':
        p=candidate.get('hyperparameters',candidate.get('base_hyperparameters',{}))
        if candidate.get('candidate_k_values') and not any(2<=k<rows for k in candidate['candidate_k_values']):
            return 'NOT_APPLICABLE','NO_VALID_INTERNAL_K'
        k=p.get('n_clusters',p.get('n_components'))
        if k is not None and k>=rows:return 'NOT_APPLICABLE','CLUSTER_COUNT_EXCEEDS_ROWS'
        if p.get('min_cluster_size',0)>rows:return 'NOT_APPLICABLE','MIN_CLUSTER_SIZE_EXCEEDS_ROWS'
        return 'APPLICABLE','SUPPORTED'
    if task=='anomaly_detection':
        p=candidate['hyperparameters']
        min_train=rows-math.ceil(rows/5)
        if candidate['algorithm']=='LocalOutlierFactor' and p['n_neighbors']>=min_train:
            return 'NOT_APPLICABLE','NEIGHBORS_EXCEED_TRAINING_ROWS'
        return 'APPLICABLE','SUPPORTED'
    raise ValueError('Unknown Phase-1 task class:'+task)
