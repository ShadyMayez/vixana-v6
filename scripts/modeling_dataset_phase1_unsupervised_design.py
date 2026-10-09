"""Separate, label-blind Phase-1 unsupervised pilot designs."""
from __future__ import annotations

from collections import Counter
import hashlib
import importlib.metadata
import json
from pathlib import Path
import sys

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
sys.path.insert(0,str(ROOT/'scripts'))
from modeling_dataset_phase1 import PHASE0,PHASE1,SEAL_SHA,digest,encoded,read,verify_phase0

BASE=PHASE1/'unsupervised'
UCI_IDS=(63,565,915)
TRACKS=('clustering','anomaly_detection','dimensionality_reduction')


def write_once(path,doc):
    raw=encoded(doc);path.parent.mkdir(parents=True,exist_ok=True)
    if path.exists() and path.read_bytes()!=raw:raise ValueError('Unsupervised design drift:'+str(path))
    if not path.exists():path.write_bytes(raw)


def source_record(family):
    result={key:family[key] for key in ('alias_cluster_id','task_type','target_column',
        'rows','columns','numeric_feature_count','categorical_feature_count','license_status','source')}
    result['dataset_id']=family['canonical_dataset_id']
    return result


def manifests():
    registry=read(PHASE0/'DATASET_REGISTRY.json')
    reserve=read(PHASE0/'CONFIRMATORY_50_FAMILY_MANIFEST.json')
    protected={x['alias_cluster_id'] for x in reserve['families']}
    pool=set(registry['development_pool_representative_ids'])
    supervised=read(PHASE1/'PHASE1_PILOT_FAMILY_MANIFEST.json')
    selected={x['dataset_id'] for x in supervised['families'] if x['task_type'] in {'BINARY','MULTICLASS'}}
    selected.update('uci:'+str(id) for id in UCI_IDS)
    by_id={x['canonical_dataset_id']:x for x in registry['datasets']}
    if len(selected)!=20 or not selected.issubset(pool):raise ValueError('Clustering dataset admission mismatch')
    clustering=[]
    for did in sorted(selected):
        rec=by_id[did]
        if rec['alias_cluster_id'] in protected:raise ValueError('Confirmatory collision:'+did)
        source=source_record(rec)
        if did.startswith('uci:'):
            uid=int(did.split(':')[1]);path=BASE/'inputs'/f'uci_{uid}.csv'
            meta=PHASE0/'inputs'/f'uci_{uid}_identity.json'
            if not path.is_file():raise FileNotFoundError(path)
            source.update(data_path=str(path.relative_to(ROOT)),data_sha256=digest(path.read_bytes()),
                          identity_metadata_sha256=digest(meta.read_bytes()),
                          acquisition_url=read(meta)['metadata']['data_url'])
        else:
            prior=next(x for x in supervised['families'] if x['dataset_id']==did)
            source.update(data_path=prior['local_data_path'],data_sha256=prior['local_data_sha256'],
                          acquisition_url=prior['source'])
        clustering.append(source)
    # Ground-truth event semantics are established from the declared target
    # names/classes; no prevalence thresholds or model outcomes select families.
    anomaly_events={
        'openml:46938':'Yes',  # bad_client_target
        'openml:46950':'Yes',  # company_bankrupt
        'openml:46956':'Yes',  # HighEnergySeismicBump
        'openml:46918':'bad',  # good_or_bad_customer
        'uci:915':'Yes',      # Recurred
    }
    anomaly=[dict(row,positive_evaluation_label=anomaly_events[row['dataset_id']])
             for row in clustering if row['dataset_id'] in anomaly_events]
    # Numeric-only reconstruction has an interpretable common squared-error
    # objective. Categorical variables are excluded from this separate track.
    numeric=[x for x in supervised['families'] if (x['numeric_feature_count'] or 0)>=4]
    numeric.sort(key=lambda x:(-(x['numeric_feature_count'] or 0),x['dataset_id']))
    dim=[]
    for prior in numeric[:20]:
        rec=by_id[prior['dataset_id']]
        source=source_record(rec)
        source.update(data_path=prior['local_data_path'],data_sha256=prior['local_data_sha256'],
                      feature_policy='Numeric features only; labels never loaded by reduction worker.')
        dim.append(source)
    if len(dim)!=20 or len({x['alias_cluster_id'] for x in dim})!=20:raise ValueError('Dimension pilot unavailable')
    common={'phase0_seal_sha256':SEAL_SHA,'selection_basis':'Phase-0 clean development representatives only; source IDs, declared target semantics, feature types and local availability. No model outcomes.',
            'confirmatory_cluster_intersection':0,'label_custody':'Evaluation labels are loaded only by parent evaluator after feature-only worker output. Candidate generation never sees labels.'}
    return {
      'clustering':dict(common,task_class='CLUSTERING',families=clustering,
        k_modes={'UNKNOWN_K_MODE':'ACTIVE_FIXED_CANDIDATE_K_OR_DENSITY_POLICY_WITHOUT_LABELS',
                 'KNOWN_K_MODE':'NOT_EVALUATED_NO_USER_SUPPLIED_K'},
        metric_policy={'authoritative':'adjusted_mutual_info','secondary':['adjusted_rand','normalized_mutual_info','silhouette_sampled','calinski_harabasz','davies_bouldin']}),
      'anomaly_detection':dict(common,task_class='ANOMALY_DETECTION',families=anomaly,
        shortfall_reason='Only five development families have a defensible adverse-event target mapping in the available metadata; ordinary binary labels are not automatically anomalies.',
        metric_policy={'authoritative':'average_precision','secondary':['roc_auc']}),
      'dimensionality_reduction':dict(common,task_class='DIMENSIONALITY_REDUCTION',families=dim,
        metric_policy={'authoritative':'five_fold_normalized_reconstruction_mse','secondary':['explained_variance_ratio']}),
    }


def candidate(algorithm,params,origin,task,mode=None):
    ident='u1_'+digest(encoded([task,algorithm,params,mode]))[:20]
    return {'candidate_id':ident,'algorithm':algorithm,'hyperparameters':params,
            'origin':origin,'task_class':task,'k_mode':mode,'backend':'scikit-learn','validated':True}


def systematic(algorithm,values,count,task,mode=None):
    import itertools
    keys=list(values)
    # Deterministic low-discrepancy traversal of a declared bounded grid.
    grids=list(itertools.product(*(values[key] for key in keys)))
    if len(grids)<count:raise ValueError('Configuration grid too small:'+algorithm)
    order=[0,len(grids)-1]
    order.extend((i*37)%len(grids) for i in range(1,len(grids)*2))
    output=[];seen=set()
    for position in order:
        params=dict(zip(keys,grids[position]))
        key=digest(encoded(params))
        if key in seen:continue
        seen.add(key)
        origin='DEFAULT_OR_BOUNDARY' if len(output)<2 else 'DETERMINISTIC_SPACE_FILLING'
        output.append(candidate(algorithm,params,origin,task,mode))
        if len(output)==count:return output
    raise ValueError('Cannot fill grid:'+algorithm)


def candidates():
    c=[]
    c+=systematic('KMeans',{'n_clusters':[2,3,4,5,6,8,10],'init':['k-means++','random'],'n_init':[5,10,20],'max_iter':[100,300]},20,'CLUSTERING','UNKNOWN_K_MODE')
    c+=systematic('MiniBatchKMeans',{'n_clusters':[2,3,4,5,6,8,10],'batch_size':[64,256,512],'reassignment_ratio':[0.0,0.01,0.05]},15,'CLUSTERING','UNKNOWN_K_MODE')
    c+=systematic('DBSCAN',{'eps':[0.2,0.5,1.0,2.0],'min_samples':[3,5,10,20],'metric':['euclidean','manhattan']},12,'CLUSTERING','UNKNOWN_K_MODE')
    c+=systematic('HDBSCAN',{'min_cluster_size':[5,10,20,40],'min_samples':[3,5,10],'metric':['euclidean']},8,'CLUSTERING','UNKNOWN_K_MODE')
    c+=systematic('GaussianMixture',{'n_components':[2,3,4,5,6,8,10],'covariance_type':['diag','full'],'reg_covar':[1e-6,1e-3]},10,'CLUSTERING','UNKNOWN_K_MODE')
    c+=systematic('AgglomerativeClustering',{'n_clusters':[2,3,4,5,6,8],'linkage':['ward','average','complete']},8,'CLUSTERING','UNKNOWN_K_MODE')
    c+=systematic('Birch',{'n_clusters':[2,3,4,5,6,8],'threshold':[0.2,0.5,1.0]},7,'CLUSTERING','UNKNOWN_K_MODE')
    a=[]
    a+=systematic('IsolationForest',{'n_estimators':[50,100,200,300],'max_samples':['auto',0.5,1.0],'max_features':[0.5,0.75,1.0]},32,'ANOMALY_DETECTION')
    a+=systematic('LocalOutlierFactor',{'n_neighbors':[5,10,20,35,50,80,100],'metric':['euclidean','manhattan'],'leaf_size':[20,30,50]},28,'ANOMALY_DETECTION')
    a+=systematic('OneClassSVM',{'nu':[0.01,0.05,0.1,0.2,0.5],'gamma':['scale','auto',0.01,0.1],'kernel':['rbf']},20,'ANOMALY_DETECTION')
    d=[]
    d+=systematic('PCA',{'n_components':[2,3,4,5,8,12,16,24,32],'svd_solver':['full','randomized'],'whiten':[False,True],'iterated_power':[3,7]},35,'DIMENSIONALITY_REDUCTION')
    d+=systematic('IncrementalPCA',{'n_components':[2,3,4,5,8,12,16,24,32],'batch_size':[64,128,256,512],'whiten':[False,True]},25,'DIMENSIONALITY_REDUCTION')
    d+=systematic('TruncatedSVD',{'n_components':[2,3,4,5,8,12,16,24,32],'n_iter':[5,7,10,15],'algorithm':['randomized','arpack']},20,'DIMENSIONALITY_REDUCTION')
    for task,rows in [('clustering',c),('anomaly_detection',a),('dimensionality_reduction',d)]:
        if len(rows)!=80 or len({r['candidate_id'] for r in rows})!=80:
            raise ValueError('Unsup candidate count or identity error:'+task)
    return {'clustering':c,'anomaly_detection':a,'dimensionality_reduction':d}


def capability_audit():
    return {'vixana_task_contract':'TaskType currently contains BINARY, MULTICLASS, REGRESSION only. No end-to-end unsupervised modeling executor or registry descriptor exists.',
            'SUPPORTED_NOW':['PCA and TruncatedSVD as Vixana preprocessing operators only; not standalone modeling tasks'],
            'EASY_TO_ADD_STANDALONE_PILOT':['KMeans','MiniBatchKMeans','DBSCAN','HDBSCAN (sklearn 1.8 installed)','GaussianMixture','AgglomerativeClustering','Birch','IsolationForest','LocalOutlierFactor','OneClassSVM','PCA','IncrementalPCA','TruncatedSVD'],
            'NOT_APPROPRIATE':['EllipticEnvelope for the broad mixed/categorical pool without Gaussian continuous-data evidence','Known-k clustering without a user/task-supplied k'],
            'BLOCKED_BY_DEPENDENCY':['RAPIDS cuML GPU equivalents unavailable; no silent substitution'],
            'production_integration':'Requires a separately reviewed V6 task-contract and execution architecture change. Phase-1 pilots use isolated tooling only.',
            'sklearn_version':importlib.metadata.version('scikit-learn')}


def main():
    verify_phase0()
    write_once(BASE/'UNSUPERVISED_CAPABILITY_AUDIT.json',capability_audit())
    for task,doc in manifests().items():
        write_once(BASE/task/'PHASE1_PILOT_FAMILY_MANIFEST.json',doc)
    for task,rows in candidates().items():
        write_once(BASE/task/'PHASE1_EXPLORATORY_CANDIDATE_REGISTRY.json',
            {'schema_version':'1.0','phase0_seal_sha256':SEAL_SHA,'task_class':rows[0]['task_class'],
             'generator':'Deterministic bounded-grid low-discrepancy traversal; no labels or model outcomes.',
             'candidates':rows,'count':len(rows)})
    print(json.dumps({'clustering_families':20,'anomaly_families':5,'dim_reduction_families':20,
                      'candidate_count_per_track':80,'status':'DESIGNED_NO_FITS'},sort_keys=True))

if __name__=='__main__':main()
