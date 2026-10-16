"""Versioned numerical semantics; no fitting, prediction generation or authority.

Validation is shared; primary NumPy arithmetic and independent Python arithmetic
are separate. Legacy callers must explicitly select metric/1.0 at their adapter.
"""
from __future__ import annotations
import math
from dataclasses import dataclass
from typing import Any, Sequence
import numpy as np

METRIC_VERSION = 'vixana.v6.metric/2.0'
LEGACY_METRIC_VERSION = 'vixana.v6.metric/1.0'
TIE_POLICY_HISTORICAL_DESCENDING = 'vixana.v6.tie-policy/historical-controller-descending'
TIE_POLICY_LEXICAL_ASCENDING = 'vixana.v6.tie-policy/lexical-digest-ascending'
PROBABILITY_ATOL = 1e-8
LOG_LOSS_FLOOR = 1e-15
DIRECTIONS = {'accuracy':'MAXIMIZE','balanced_accuracy':'MAXIMIZE','roc_auc':'MAXIMIZE',
              'log_loss':'MINIMIZE','mae':'MINIMIZE','rmse':'MINIMIZE','r2':'MAXIMIZE'}

def expected_tie_policy_for_metric_version(version: str) -> str:
    if version == LEGACY_METRIC_VERSION:
        return TIE_POLICY_HISTORICAL_DESCENDING
    if version == METRIC_VERSION:
        return TIE_POLICY_LEXICAL_ASCENDING
    raise ValueError('Unknown metric contract version: ' + str(version))

@dataclass(frozen=True)
class MetricInput:
    task: str
    name: str
    targets: tuple
    predictions: tuple
    labels: tuple[str, ...]
    probabilities: bool
    matrix: bool
    version: str = METRIC_VERSION

def require_version(version: str) -> None:
    if version != METRIC_VERSION:
        raise ValueError('Unsupported current metric contract: '+str(version))

def _label(v: Any) -> str:
    if isinstance(v,(float,np.floating)):
        if not math.isfinite(v):raise ValueError('Nonfinite class label')
        if float(v).is_integer():return str(int(v))
    if not isinstance(v,(str,int,float,np.integer,np.floating)) or isinstance(v,(bool,np.bool_)):
        raise ValueError('Invalid class label')
    return str(v)

def validate_metric_input(task_type, metric_name: str, y_true: Sequence,
                          predictions: Sequence, class_order=None,
                          *, metric_version=METRIC_VERSION) -> MetricInput:
    require_version(metric_version)
    task=getattr(task_type,'value',task_type)
    if metric_name not in DIRECTIONS:raise ValueError('Unsupported metric')
    allowed={'BINARY':{'accuracy','balanced_accuracy','roc_auc','log_loss'},
             'MULTICLASS':{'accuracy','balanced_accuracy','log_loss'},
             'REGRESSION':{'mae','rmse','r2'}}
    if task not in allowed or metric_name not in allowed[task]:raise ValueError('Metric/task mismatch')
    y=np.asarray(y_true)
    p=np.asarray(predictions)
    if y.ndim!=1 or not len(y) or p.ndim not in (1,2) or len(p)!=len(y):
        raise ValueError('Invalid target/prediction shape or row count')
    if task=='REGRESSION':
        if p.ndim==2:
            if p.shape[1]!=1:raise ValueError('Regression requires one scalar per row')
            p=p[:,0]
        y=y.astype(float);p=p.astype(float)
        if not np.isfinite(y).all() or not np.isfinite(p).all():raise ValueError('Nonfinite regression values')
        if metric_name=='r2' and len(y)<2:raise ValueError('R2 requires at least two rows')
        return MetricInput(task,metric_name,tuple(y.tolist()),tuple(p.tolist()),(),False,False)
    ys=tuple(_label(v) for v in y)
    labels=tuple(_label(v) for v in class_order) if class_order is not None else tuple(sorted(set(ys)))
    if len(labels)<2 or len(set(labels))!=len(labels) or (task=='BINARY' and len(labels)!=2):
        raise ValueError('Classification requires unique complete class order')
    if not set(ys)<=set(labels):raise ValueError('Target absent from class order')
    targets=tuple(labels.index(v) for v in ys)
    if metric_name=='roc_auc' and len(set(targets))!=2:raise ValueError('ROC AUC undefined for one-class population')
    probabilities=p.ndim==2 or metric_name in {'roc_auc','log_loss'}
    if probabilities:
        p=p.astype(float)
        if not np.isfinite(p).all() or np.any(p<0) or np.any(p>1):raise ValueError('Invalid probability range')
        if p.ndim==2:
            if p.shape[1]!=len(labels) or not np.allclose(p.sum(axis=1),1.,rtol=0.,atol=PROBABILITY_ATOL):
                raise ValueError('Probability width or normalization mismatch')
            values=tuple(tuple(row) for row in p.tolist())
        else:
            if task!='BINARY':raise ValueError('Multiclass probabilities require a matrix')
            values=tuple(p.tolist())
    else:
        ps=tuple(_label(v) for v in p)
        if not set(ps)<=set(labels):raise ValueError('Predicted label absent from class order')
        values=tuple(labels.index(v) for v in ps)
    return MetricInput(task,metric_name,targets,values,labels,probabilities,p.ndim==2)

def _finite(score: float) -> float:
    score=float(score)
    if not math.isfinite(score):raise ValueError('Metric is not finite/representable')
    return score

def primary_score(data: MetricInput) -> float:
    """NumPy implementation, independent of the Python reference below."""
    require_version(data.version)
    y=np.asarray(data.targets);p=np.asarray(data.predictions)
    if data.task=='REGRESSION':
        # Long double avoids intermediate float64 overflow; scaling protects
        # sum-of-squares at very small/large units without an absolute cutoff.
        y=y.astype(np.longdouble);p=p.astype(np.longdouble)
        if data.name=='r2' and np.all(y==y[0]):return float(np.all(y==p))
        scale=max(np.max(np.abs(y)),np.max(np.abs(p)))
        if scale==0:return 0.0
        yn=y/scale;pn=p/scale;res=yn-pn
        if data.name=='mae':return _finite(np.mean(np.abs(res))*scale)
        if data.name=='rmse':return _finite(np.sqrt(np.mean(res*res))*scale)
        denom=np.sum((yn-np.mean(yn))**2)
        if denom<=0:raise ValueError('R2 variance not representable')
        return _finite(1-np.sum(res*res)/denom)
    if data.name in {'accuracy','balanced_accuracy'}:
        pred=p.argmax(axis=1) if data.matrix else p
        if data.name=='accuracy':return _finite(np.mean(pred==y))
        return _finite(np.mean([np.mean(pred[y==c]==c) for c in np.unique(y)]))
    if data.name=='roc_auc':
        scores=p[:,1] if data.matrix else p
        _,inverse,counts=np.unique(scores,return_inverse=True,return_counts=True)
        ranks=(np.cumsum(counts)-(counts-1)/2.)[inverse]
        npos=np.sum(y==1);nneg=len(y)-npos
        return _finite((ranks[y==1].sum()-npos*(npos+1)/2.)/(npos*nneg))
    if not data.matrix:p=np.column_stack((1-p,p))
    p=np.clip(p,LOG_LOSS_FLOOR,1-LOG_LOSS_FLOOR);p=p/p.sum(axis=1,keepdims=True)
    return _finite(-np.mean(np.log(p[np.arange(len(y)),y])))

def independent_score(data: MetricInput) -> float:
    """Python/math arithmetic; never calls primary_score or sklearn metrics."""
    require_version(data.version)
    y=data.targets;p=data.predictions;n=len(y)
    if data.task=='REGRESSION':
        if data.name=='r2' and all(v==y[0] for v in y):return float(all(a==b for a,b in zip(y,p)))
        scale=max(map(abs,y+p))
        if scale==0:return 0.
        yn=[v/scale for v in y];pn=[v/scale for v in p];res=[a-b for a,b in zip(yn,pn)]
        if data.name=='mae':return _finite(math.fsum(map(abs,res))/n*scale)
        if data.name=='rmse':return _finite(math.sqrt(math.fsum(v*v for v in res)/n)*scale)
        center=math.fsum(yn)/n
        denom=math.fsum((v-center)**2 for v in yn)
        if denom<=0:raise ValueError('R2 variance not representable')
        return _finite(1-math.fsum(v*v for v in res)/denom)
    if data.name in {'accuracy','balanced_accuracy'}:
        pred=[max(range(len(row)),key=lambda k:row[k]) for row in p] if data.matrix else p
        if data.name=='accuracy':return sum(a==b for a,b in zip(y,pred))/n
        return math.fsum(sum(a==c and b==c for a,b in zip(y,pred))/y.count(c) for c in set(y))/len(set(y))
    if data.name=='roc_auc':
        values=[row[1] for row in p] if data.matrix else p
        ordered=sorted(zip(values,y),key=lambda item:item[0]);negatives=0;wins=0.;i=0
        while i<n:
            j=i
            while j<n and ordered[j][0]==ordered[i][0]:j+=1
            positives=sum(label==1 for _,label in ordered[i:j]);neg=j-i-positives
            wins+=positives*(negatives+.5*neg);negatives+=neg;i=j
        return wins/(sum(y)*(n-sum(y)))
    rows=p if data.matrix else [(1-v,v) for v in p]
    losses=[]
    for label,row in zip(y,rows):
        clipped=[min(1-LOG_LOSS_FLOOR,max(LOG_LOSS_FLOOR,v)) for v in row]
        losses.append(-math.log(clipped[label]/math.fsum(clipped)))
    return _finite(math.fsum(losses)/n)
