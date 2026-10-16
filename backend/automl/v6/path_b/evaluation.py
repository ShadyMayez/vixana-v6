"""Safe artifact evaluation, fixed portfolio ranking and locked synthetic outcomes."""
import math
try:  # Standalone bounded child and package controller share only wire validation.
    from .contracts import (PROTOCOL, canonical, digest, sha, require, validate_model,
                            validate_matrix, population)
except ImportError:
    from contracts import (PROTOCOL, canonical, digest, sha, require, validate_model,
                           validate_matrix, population)


def predict(raw, x):
    model = validate_model(raw)
    validate_matrix(x, [0]*len(x), len(x))
    result = []
    for row in x:
        z = sum(model['coef'][j] * ((row[j]-model['mean'][j])/model['scale'][j]) for j in range(7)) + model['intercept']
        require(math.isfinite(z), 'NONFINITE_PREDICTION')
        result.append(int(z > 0))
    return result


def metrics(y, predictions):
    require(len(y) == len(predictions) and len(y) > 0 and
            all(type(v) is int and v in (0,1) for v in y+predictions), 'PREDICTION_COVERAGE')
    cm = [[0, 0], [0, 0]]
    for target, pred in zip(y, predictions):
        cm[target][pred] += 1
    per_class = []
    for k in (0,1):
        tp, fn, fp = cm[k][k], cm[k][1-k], cm[1-k][k]
        require(tp+fn > 0, 'MISSING_TRUE_CLASS')
        per_class.append(dict(tp=tp, fn=fn, precision=tp/(tp+fp) if tp+fp else 0,
                              recall=tp/(tp+fn), f1=2*tp/(2*tp+fn+fp) if 2*tp+fn+fp else 0))
    correct = cm[0][0]+cm[1][1]
    return dict(correct=correct, n=len(y), accuracy=correct/len(y), confusion=cm,
                per_class=per_class, balanced_accuracy=sum(c['recall'] for c in per_class)/2,
                macro_f1=sum(c['f1'] for c in per_class)/2)


def evaluate(raw, validation):
    require(validation['role'] == 'evaluator', 'EVALUATOR_CONTEXT')
    x, y = validation['x'], validation['y']
    require(validation['digest'] == digest(dict(x=x, y=y)), 'VALIDATION_BINDING')
    validate_matrix(x,y,571)
    require(y.count(0) == 244 and y.count(1) == 327, 'VALIDATION_CENSUS')
    model = validate_model(raw)
    predictions = predict(raw, x)
    return dict(protocol=PROTOCOL, scope='SYNTHETIC_ONLY', candidate=model['candidate'],
                artifact=sha(raw), training_view=model['training_view'], validation_view=validation['digest'],
                partition=validation['partition'], predictions=predictions, metrics=metrics(y,predictions))


def rank(outcomes):
    configs = population()
    require(type(outcomes) is dict and set(outcomes) == set(configs), 'INCOMPLETE_POPULATION')
    successful, failed = [], []
    for candidate, outcome in outcomes.items():
        require(outcome['candidate'] == candidate and outcome['configuration_hash'] == digest(configs[candidate]), 'CONFIG_BINDING')
        if outcome['status'] == 'SUCCESS':
            require(type(outcome['correct']) is int and 0 <= outcome['correct'] <= 571 and outcome['n'] == 571, 'SCORE')
            require(outcome['fit_verified'] is True and outcome['evaluation_verified'] is True and outcome['cleanup_verified'] is True and outcome['convergence_warning'] is False, 'UNVERIFIED_OUTCOME')
            successful.append(candidate)
        else:
            require(outcome['status'] == 'FAILED' and type(outcome['reason']) is str and bool(outcome['reason']), 'FAILURE_REASON')
            failed.append(candidate)
    successful.sort(key=lambda c: (-outcomes[c]['correct'], digest(configs[c])))
    failed.sort(key=lambda c: digest(configs[c]))
    sufficient = len(successful) >= 16
    return dict(order=successful+failed, successful=len(successful),
        status='FULL_PORTFOLIO' if len(successful)==32 else ('PARTIAL_PORTFOLIO' if sufficient else 'INSUFFICIENT_SUCCESSFUL_POPULATION'),
        shortlist=successful[:16] if sufficient else [], winner=successful[0] if sufficient else None,
        comparator='c_24' if 'c_24' in successful else None,
        final_eligible=sufficient and 'c_24' in successful)


def lock_synthetic(outcomes, artifacts, validation, training):
    """Recompute each successful evaluation; fixture fits remain explicitly non-fit.

    This does not certify native fit receipts. Integration must separately qualify
    them before enabling the disabled real execution path.
    """
    from .evaluation_reference import verify_evaluation, verify_ranking
    require(training['role'] == 'training', 'TRAIN_CONTEXT')
    validate_matrix(training['x'], training['y'], 2667)
    require(training['digest'] == digest(dict(x=training['x'], y=training['y'])), 'TRAIN_BINDING')
    require(training['y'].count(0)==1141 and training['y'].count(1)==1526, 'TRAIN_CENSUS')
    for c, o in outcomes.items():
        if o['status'] == 'SUCCESS':
            raw = artifacts[c]
            model = validate_model(raw)
            require(model['candidate'] == c and model['training_view'] == training['digest'], 'ARTIFACT_BINDING')
            receipt = evaluate(raw, validation)
            verify_evaluation(raw, validation, receipt)
            require(receipt['metrics']['correct'] == o['correct'], 'SCORE_MISMATCH')
    ranking = rank(outcomes)
    verify_ranking(outcomes, ranking)
    majority = int(training['y'].count(1) > training['y'].count(0))
    body = dict(protocol=PROTOCOL, scope='SYNTHETIC_KNOWN_ANSWER_ONLY', ranking=ranking,
        outcomes=digest(outcomes), winner_artifact=sha(artifacts[ranking['winner']]) if ranking['winner'] else None,
        comparator_artifact=sha(artifacts['c_24']) if ranking['comparator'] else None,
        majority=majority, majority_metrics=metrics(validation['y'], [majority]*571),
        validation_view=validation['digest'], final_authorized=False, fitted_pipeline_pass=False)
    return dict(payload=body, digest=digest(body))
