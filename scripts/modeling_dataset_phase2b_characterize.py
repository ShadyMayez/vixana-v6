"""Training-partition-only dataset profiles and fixed-budget landmarks."""
from __future__ import annotations

from collections import Counter
import json
import math
import os
from pathlib import Path
import sys
import time

for key in ('OMP_NUM_THREADS','OPENBLAS_NUM_THREADS','MKL_NUM_THREADS','NUMEXPR_NUM_THREADS'):
    os.environ[key]='1'
os.environ['CUDA_VISIBLE_DEVICES']=''

import numpy as np
import pandas as pd
from scipy.stats import entropy, kurtosis, skew
from sklearn.compose import ColumnTransformer
from sklearn.decomposition import PCA
from sklearn.ensemble import ExtraTreesClassifier,ExtraTreesRegressor,HistGradientBoostingClassifier,HistGradientBoostingRegressor
from sklearn.feature_selection import mutual_info_classif,mutual_info_regression
from sklearn.impute import SimpleImputer
from sklearn.linear_model import LogisticRegression,Ridge
from sklearn.metrics import log_loss,mean_squared_error,roc_auc_score
from sklearn.naive_bayes import GaussianNB
from sklearn.neighbors import KNeighborsClassifier,KNeighborsRegressor
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import OneHotEncoder,StandardScaler
from sklearn.tree import DecisionTreeClassifier,DecisionTreeRegressor

ROOT=Path(__file__).resolve().parents[1]
sys.path[:0]=[str(ROOT),str(ROOT/'scripts')]
from modeling_dataset_phase1 import read
from modeling_dataset_phase2a_discover import OUT,atomic_write
from modeling_dataset_phase2b_preflight import authority,sha
from modeling_dataset_phase2b_supervised import BASE,fold_document,atomic_parquet

SEED=62052


def raw_frame(payload):
    x=pd.DataFrame(payload['data'])
    numeric=[c for c in payload['numeric_columns'] if c in x]
    categorical=[c for c in payload['categorical_columns'] if c in x]
    if set(x)!=(set(numeric)|set(categorical)):
        raise ValueError('Feature type partition drift')
    return x,numeric,categorical


def profile_fold(x,y,numeric,categorical,train_idx,task):
    # A fixed train-only subsample bounds all matrix diagnostics.
    rng=np.random.default_rng(SEED)
    train_idx=np.asarray(train_idx,dtype=int)
    if len(train_idx)>2000:
        train_idx=np.sort(rng.choice(train_idx,2000,replace=False))
    train=x.iloc[train_idx]
    targets=np.asarray(y)[train_idx]
    num=train[numeric].apply(pd.to_numeric,errors='coerce') if numeric else pd.DataFrame(index=train.index)
    card=[int(train[c].nunique(dropna=True)) for c in categorical]
    numeric_values=num.to_numpy(dtype=float)
    finite_values=numeric_values[np.isfinite(numeric_values)]
    row_hash=pd.util.hash_pandas_object(train.astype(str),index=False)
    result={'train_rows_used':len(train),'features':len(train.columns),
            'numeric_ratio':len(numeric)/len(train.columns),'categorical_ratio':len(categorical)/len(train.columns),
            'missing_fraction':float(train.isna().to_numpy().mean()),
            'categorical_cardinality_mean':float(np.mean(card)) if card else 0.0,
            'categorical_cardinality_max':max(card,default=0),
            'duplicate_fraction':float(row_hash.duplicated().mean()),
            'numeric_skew_mean':float(np.nanmean(np.abs(skew(numeric_values,nan_policy='omit',axis=0)))) if numeric_values.size else None,
            'numeric_kurtosis_mean':float(np.nanmean(np.abs(kurtosis(numeric_values,nan_policy='omit',axis=0)))) if numeric_values.size else None,
            'outlier_fraction_iqr':None,'abs_correlation_mean':None,
            'pca_effective_rank':None,'pca_spectrum_top1':None,'pca_spectrum_top5':None,
            'mutual_information_mean':None,'mutual_information_max':None}
    if numeric_values.size:
        q1=np.nanpercentile(numeric_values,25,axis=0);q3=np.nanpercentile(numeric_values,75,axis=0)
        iqr=q3-q1;mask=np.isfinite(numeric_values) & (iqr>0)
        out=((numeric_values<q1-1.5*iqr)|(numeric_values>q3+1.5*iqr)) & mask
        result['outlier_fraction_iqr']=float(out.sum()/max(1,mask.sum()))
        subset=num.iloc[:,:min(64,num.shape[1])].fillna(num.median()).fillna(0)
        values=subset.to_numpy(dtype=float)
        if values.shape[1]>1:
            corr=np.corrcoef(values,rowvar=False)
            triangle=np.abs(corr[np.triu_indices(len(corr),1)])
            result['abs_correlation_mean']=float(np.nanmean(triangle)) if np.isfinite(triangle).any() else 0.0
        if min(values.shape)>2:
            scaled=StandardScaler().fit_transform(values)
            n_components=min(12,scaled.shape[1],scaled.shape[0]-1)
            if n_components>0:
                pca=PCA(n_components=n_components,random_state=SEED).fit(scaled)
                spectrum=np.maximum(pca.explained_variance_ratio_,0)
                if spectrum.sum()>0:
                    p=spectrum/spectrum.sum()
                    result['pca_effective_rank']=float(np.exp(entropy(p)))
                    result['pca_spectrum_top1']=float(spectrum[0])
                    result['pca_spectrum_top5']=float(spectrum[:5].sum())
        if values.shape[1] and len(values)>10:
            try:
                if task=='REGRESSION':
                    mi=mutual_info_regression(values,targets.astype(float),random_state=SEED)
                else:
                    mi=mutual_info_classif(values,targets,random_state=SEED)
                result['mutual_information_mean']=float(np.mean(mi))
                result['mutual_information_max']=float(np.max(mi))
            except (ValueError,TypeError):
                pass
    if task=='REGRESSION':
        vals=np.asarray(targets,dtype=float)
        result.update(target_skew=float(skew(vals)) if len(vals)>2 else None,
                      target_kurtosis=float(kurtosis(vals)) if len(vals)>3 else None,
                      target_entropy=None,class_balance_min_fraction=None)
    else:
        counts=np.array(list(Counter(map(str,targets)).values()),dtype=float)
        result.update(target_skew=None,target_kurtosis=None,
                      target_entropy=float(entropy(counts/counts.sum())),
                      class_balance_min_fraction=float(counts.min()/counts.sum()))
    for key,value in result.items():
        if isinstance(value,(float,np.floating)) and not math.isfinite(value):
            result[key]=None
    return result


def encoder(numeric,categorical):
    parts=[]
    if numeric:
        parts.append(('numeric',make_pipeline(SimpleImputer(strategy='median',keep_empty_features=True),StandardScaler()),numeric))
    if categorical:
        parts.append(('categorical',make_pipeline(SimpleImputer(strategy='most_frequent',keep_empty_features=True),OneHotEncoder(handle_unknown='ignore',sparse_output=False)),categorical))
    return ColumnTransformer(parts,sparse_threshold=0)


def landmark_models(task):
    if task=='REGRESSION':
        return {'linear':Ridge(alpha=1.0),'tree':DecisionTreeRegressor(max_depth=2,random_state=SEED),
                'extra_trees':ExtraTreesRegressor(n_estimators=10,max_depth=4,n_jobs=1,random_state=SEED),
                'hgb':HistGradientBoostingRegressor(max_iter=20,max_depth=2,random_state=SEED),
                'knn':KNeighborsRegressor(n_neighbors=5)}
    return {'linear':LogisticRegression(C=1.0,max_iter=200,solver='lbfgs'),
            'tree':DecisionTreeClassifier(max_depth=2,random_state=SEED),
            'extra_trees':ExtraTreesClassifier(n_estimators=10,max_depth=4,n_jobs=1,random_state=SEED),
            'hgb':HistGradientBoostingClassifier(max_iter=20,max_depth=2,random_state=SEED),
            'knn':KNeighborsClassifier(n_neighbors=5), 'gaussian_nb':GaussianNB()}


def landmark_score(task,model,x_val,y_val,classes):
    if task=='REGRESSION':
        return float(np.sqrt(mean_squared_error(y_val.astype(float),model.predict(x_val))))
    probabilities=model.predict_proba(x_val)
    aligned=np.zeros((len(x_val),len(classes)),dtype=float)
    for j,label in enumerate(model.classes_):
        aligned[:,classes.index(str(label))]=probabilities[:,j]
    if task=='BINARY':
        return 1-float(roc_auc_score((y_val.astype(str)==classes[1]).astype(int),aligned[:,1]))
    return float(log_loss(y_val.astype(str),aligned,labels=classes))


def preserve_training_classes(sample, full_train, targets, rng, budget=2000):
    """Keep the bounded landmark sample usable for every class in its training fold."""
    labels=np.asarray(targets).astype(str)
    full_classes=set(labels[full_train])
    sampled_classes=set(labels[sample])
    if sampled_classes==full_classes:
        return sample
    selected=list(map(int,sample))
    for label in sorted(full_classes-sampled_classes):
        candidate=int(rng.choice(full_train[labels[full_train]==label]))
        counts=Counter(labels[selected])
        removable=[row for row in selected if counts[labels[row]]>1]
        if len(selected)>=budget:
            selected.remove(int(rng.choice(removable)))
        selected.append(candidate)
    return np.asarray(sorted(selected),dtype=int)


def process_family(family):
    did=family['dataset_id']
    path=ROOT/family['data_path']
    if sha(path)!=family['data_sha256']:
        raise ValueError('Source payload drift')
    payload=read(path)
    x,numeric,categorical=raw_frame(payload)
    y=np.asarray(payload['targets'])
    fold_doc=fold_document(family,payload,'PRIMARY')
    classes=sorted(map(str,set(y))) if family['task_type']!='REGRESSION' else []
    profile_rows=[];landmark_rows=[]
    for idx,fold in enumerate(fold_doc['folds']):
        train=np.array([int(r[1:]) for r in fold['fold_train_row_ids']]);val=np.array([int(r[1:]) for r in fold['fold_val_row_ids']])
        profile_path=OUT/'phase2b_characterization'/'profiles'/did.replace(':','_')/f'fold_{idx}.json'
        if profile_path.exists():
            profile=read(profile_path)
            if profile['fold_manifest_sha256']!=fold_doc['fold_manifest_sha256']:
                raise ValueError('Profile receipt drift')
        else:
            profile={'family_id':family['family_id'],'dataset_id':did,'fold':idx,
                     'fold_manifest_sha256':fold_doc['fold_manifest_sha256'],
                     **profile_fold(x,y,numeric,categorical,train,family['task_type'])}
            atomic_write(profile_path,profile)
        profile_rows.append(profile)
        # Fixed bounded train/validation samples, never selected by model performance.
        rng=np.random.default_rng(SEED+idx)
        full_train=train
        if len(train)>2000:train=np.sort(rng.choice(train,2000,replace=False))
        if family['task_type']!='REGRESSION':
            train=preserve_training_classes(train,full_train,y,rng)
        if len(val)>2000:val=np.sort(rng.choice(val,2000,replace=False))
        x_train,x_val=x.iloc[train],x.iloc[val]
        y_train,y_val=y[train],y[val]
        if family['task_type']!='REGRESSION' and len(set(map(str,y_train)))!=len(classes):
            # Rare classes in a bounded sample cannot support a valid landmark fit.
            landmark_rows.append({'family_id':family['family_id'],'dataset_id':did,'fold':idx,'status':'NOT_APPLICABLE','reason':'BOUNDED_SAMPLE_LOST_CLASS'})
            continue
        categorical_copy=list(categorical)
        if categorical_copy:
            x_train=x_train.copy();x_val=x_val.copy()
            for column in categorical_copy:
                x_train[column]=x_train[column].astype('string').fillna('__MISSING__').astype(str)
                x_val[column]=x_val[column].astype('string').fillna('__MISSING__').astype(str)
        prep=encoder(numeric,categorical_copy)
        t=prep.fit_transform(x_train);v=prep.transform(x_val)
        t=np.asarray(t,dtype=float);v=np.asarray(v,dtype=float)
        for name,model in landmark_models(family['task_type']).items():
            receipt_path=OUT/'phase2b_characterization'/'landmarkers'/did.replace(':','_')/f'fold_{idx}_{name}.json'
            if receipt_path.exists():
                result=read(receipt_path)
                if result['fold_manifest_sha256']!=fold_doc['fold_manifest_sha256']:
                    raise ValueError('Landmarker receipt drift')
            else:
                began=time.monotonic()
                try:
                    model.fit(t,y_train)
                    loss=landmark_score(family['task_type'],model,v,y_val,classes)
                    if not math.isfinite(loss):raise ValueError('Nonfinite loss')
                    result={'status':'COMPLETED','canonical_loss':loss}
                except Exception as exc:
                    result={'status':'FIT_EXCEPTION','reason':f'{type(exc).__name__}: {str(exc)[:240]}'}
                result.update(family_id=family['family_id'],dataset_id=did,fold=idx,model=name,
                              fold_manifest_sha256=fold_doc['fold_manifest_sha256'],
                              runtime_seconds=round(time.monotonic()-began,3),
                              training_rows=len(train),validation_rows=len(val),
                              task_type=family['task_type'])
                atomic_write(receipt_path,result)
            landmark_rows.append(result)
    return profile_rows,landmark_rows


def aggregate(families):
    profiles=[];landmarks=[]
    for family in families:
        did=family['dataset_id'].replace(':','_')
        p=list((OUT/'phase2b_characterization'/'profiles'/did).glob('fold_*.json'))
        l=list((OUT/'phase2b_characterization'/'landmarkers'/did).glob('fold_*.json'))
        profiles.extend(read(x) for x in p)
        landmarks.extend(read(x) for x in l)
    if profiles:
        atomic_parquet(OUT/'DATASET_PROFILE_FOLDS.parquet',pd.DataFrame(profiles))
        numeric_cols=[c for c in pd.DataFrame(profiles).columns if c not in {'family_id','dataset_id','fold','fold_manifest_sha256'}]
        table=pd.DataFrame(profiles).groupby(['family_id','dataset_id'],as_index=False)[numeric_cols].mean(numeric_only=True)
        atomic_parquet(OUT/'DATASET_PROFILE.parquet',table)
    if landmarks:
        detail=pd.DataFrame(landmarks)
        atomic_parquet(OUT/'LANDMARK_FEATURES_FOLDS.parquet',detail)
        good=detail[detail.status=='COMPLETED']
        if not good.empty:
            wide=good.pivot_table(index=['family_id','dataset_id'],columns='model',values='canonical_loss',aggfunc='mean').reset_index()
            for name,a,b in [('tree_minus_linear','tree','linear'),('hgb_minus_linear','hgb','linear'),
                             ('hgb_minus_tree','hgb','tree'),('knn_minus_linear','knn','linear')]:
                wide[name]=wide[a]-wide[b] if a in wide and b in wide else np.nan
            atomic_parquet(OUT/'LANDMARK_FEATURES.parquet',wide)
    return len(profiles),len(landmarks)


def run(max_families=None):
    families,_=authority()
    done=0
    for family in families[:max_families]:
        p,l=process_family(family)
        done+=1
        print(json.dumps({'family':family['dataset_id'],'profile_folds':len(p),'landmarker_receipts':len(l)}),flush=True)
        if done%10==0: authority()
    print(json.dumps({'processed_families':done,'rows':aggregate(families[:max_families])}),flush=True)


if __name__=='__main__':
    run(int(sys.argv[1]) if len(sys.argv)>1 else None)
