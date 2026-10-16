"""Separate scalar prediction, confusion-matrix and ranking recomputation."""
import math
from .contracts import validate_model, require, digest, sha, population, PROTOCOL


def verify_evaluation(raw, view, receipt):
    model = validate_model(raw)
    require(view['role'] == 'evaluator' and view['digest'] == digest({'x':view['x'], 'y':view['y']}), 'REFERENCE_VIEW')
    require(len(view['x']) == len(view['y']) == 571, 'REFERENCE_COVERAGE')
    require(view['y'].count(0)==244 and view['y'].count(1)==327, 'REFERENCE_CENSUS')
    output = []
    counts = {(0,0):0, (0,1):0, (1,0):0, (1,1):0}
    for row, target in zip(view['x'],view['y']):
        require(len(row)==7 and type(target) is int and target in (0,1), 'REFERENCE_SHAPE')
        total = 0.0
        for value, center, scale, coefficient in zip(row,model['mean'],model['scale'],model['coef']):
            require(type(value) in (int,float) and math.isfinite(value), 'REFERENCE_NUMBER')
            total += ((value-center)/scale)*coefficient
        total += model['intercept']
        require(math.isfinite(total), 'REFERENCE_OVERFLOW')
        predicted = 0 if total <= 0 else 1
        output.append(predicted)
        counts[target,predicted] += 1
    expected = {'correct': counts[0,0]+counts[1,1], 'n':571,
        'accuracy':(counts[0,0]+counts[1,1])/571,
        'confusion':[[counts[0,0],counts[0,1]],[counts[1,0],counts[1,1]]], 'per_class':[]}
    for k in range(2):
        tp, fn, fp = counts[k,k], counts[k,1-k], counts[1-k,k]
        expected['per_class'].append(dict(tp=tp,fn=fn,precision=tp/(tp+fp) if tp+fp else 0,
            recall=tp/(tp+fn),f1=(2*tp)/(2*tp+fn+fp) if 2*tp+fn+fp else 0))
    expected['balanced_accuracy']=(expected['per_class'][0]['recall']+expected['per_class'][1]['recall'])/2
    expected['macro_f1']=(expected['per_class'][0]['f1']+expected['per_class'][1]['f1'])/2
    require(receipt == dict(protocol=PROTOCOL, scope='SYNTHETIC_ONLY', candidate=model['candidate'],
        artifact=sha(raw), training_view=model['training_view'], validation_view=view['digest'],
        partition=view['partition'], predictions=output, metrics=expected), 'EVALUATION_REPLAY')
    return True


def verify_ranking(outcomes, claimed):
    configs = population()
    require(set(outcomes)==set(configs), 'REFERENCE_POPULATION')
    successes, failures = [], []
    for c in configs:
        o = outcomes[c]
        require(o['candidate']==c and o['configuration_hash']==digest(configs[c]), 'REFERENCE_CONFIG')
        if o['status']=='SUCCESS':
            require(type(o['correct']) is int and 0<=o['correct']<=571 and o['n']==571 and
                    all(o[k] is True for k in ('fit_verified','evaluation_verified','cleanup_verified')) and
                    o['convergence_warning'] is False, 'REFERENCE_SUCCESS')
            successes.append((-o['correct'],digest(configs[c]),c))
        else:
            require(o['status']=='FAILED' and isinstance(o['reason'],str) and o['reason'], 'REFERENCE_FAILURE')
            failures.append((digest(configs[c]),c))
    winners = [item[2] for item in sorted(successes)]
    n = len(winners)
    expected = dict(order=winners+[item[1] for item in sorted(failures)], successful=n,
        status='FULL_PORTFOLIO' if n==32 else ('PARTIAL_PORTFOLIO' if n>=16 else 'INSUFFICIENT_SUCCESSFUL_POPULATION'),
        shortlist=winners[:16] if n>=16 else [], winner=winners[0] if n>=16 else None,
        comparator='c_24' if 'c_24' in winners else None, final_eligible=n>=16 and 'c_24' in winners)
    require(claimed==expected, 'RANKING_REPLAY')
    return True


def verify_synthetic_decision(raw, pinned_hash, body, events, now):
    """Independent host decision check; no call to producer request/claim logic."""
    from .contracts import wire, BINDINGS, SETTINGS
    d = wire(raw)
    require(sha(raw)==pinned_hash, 'REFERENCE_DECISION_HASH')
    require(set(d)=={'id','scope','decision','request','issued','expires'}, 'REFERENCE_AUTHORITY_SCHEMA')
    require(d['scope']=='SYNTHETIC_B2_QUALIFICATION' and d['decision']=='SYNTHETIC_TEST_PERMISSION', 'REFERENCE_SCOPE')
    require(type(d['issued']) is int and type(d['expires']) is int and
            d['issued']<=now<d['expires'] and 0<d['expires']-d['issued']<=3600, 'REFERENCE_EXPIRY')
    require(d['request']==digest(body) and body['protocol']==PROTOCOL and body['bindings']==BINDINGS and
            body['scope']=='SYNTHETIC_B2_QUALIFICATION', 'REFERENCE_REQUEST')
    require(body['candidate'] in population() and body['configuration']==population()[body['candidate']] and
            body['settings']==SETTINGS and body['resources']==dict(memory_bytes=67108864,swap_bytes=0,tasks=16,
                cpu_percent=100,deadline_seconds=5,model_bytes=65536), 'REFERENCE_SETTINGS')
    require(not any(e['id']==d['id'] for e in events), 'REFERENCE_REPLAY')
    return True
