#!/usr/bin/env python3
"""Minimal JSON RidgeClassifier child. Run only through qualified containment.

The no-fit mode imports the exact numerical stack and exercises payload/artifact
validation without estimator fitting. Standalone imports avoid generic V6 workers.
"""
import json
import os
from pathlib import Path
import sys
import warnings

# Refuse direct/uncontained numerical imports, including in developer tests.
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'stage1_operational'))
from preflight_launcher import verify_cgroup_containment, check_host_memory_floor

def main():
    ok, why, _ = verify_cgroup_containment(64 * 1024 * 1024, 16)
    if not ok:
        raise RuntimeError(why)
    ok, why = check_host_memory_floor(1024)
    if not ok:
        raise RuntimeError(why)
    for key in ('OPENBLAS_NUM_THREADS', 'OMP_NUM_THREADS', 'MKL_NUM_THREADS', 'NUMEXPR_NUM_THREADS'):
        if os.environ.get(key) != '1':
            raise RuntimeError('THREAD_LIMIT_REQUIRED')
    sys.stderr.write('PATH_B_KERNEL_CONTAINMENT_VERIFIED\n')
    sys.stderr.flush()
    from contracts import (PROTOCOL, FEATURES, SETTINGS, population, wire, require,
                           canonical, sha, validate_matrix, validate_model)
    import numpy as np
    from sklearn.preprocessing import StandardScaler
    from sklearn.linear_model import RidgeClassifier
    from sklearn.exceptions import ConvergenceWarning
    request = wire(sys.stdin.buffer.read(1024 * 1024 + 1), 1024 * 1024)
    require(request.get('scope') == 'SYNTHETIC_ONLY', 'REAL_EXECUTION_DISABLED')
    if request.get('mode') == 'no_fit':
        m = dict(protocol=PROTOCOL, candidate='c_24', configuration=population()['c_24'],
                 features=FEATURES, classes=[0, 1], mean=[0]*7, scale=[1]*7,
                 coef=[0]*7, intercept=0, training_view='0'*64)
        validate_model(canonical(m))
        print(json.dumps({'status': 'NO_FIT_PASS', 'artifact_interface_checked': True}))
        return
    require(set(request) == {'scope', 'mode', 'candidate', 'training_view', 'x', 'y'}, 'REQUEST_SCHEMA')
    require(request['mode'] == 'fit' and request['candidate'] in population(), 'CANDIDATE')
    validate_matrix(request['x'], request['y'], 2667)
    require(request['y'].count(0) == 1141 and request['y'].count(1) == 1526, 'DEVELOPMENT_CENSUS')
    require(request['training_view'] == sha(canonical({'x': request['x'], 'y': request['y']})), 'VIEW_HASH')
    x = np.asarray(request['x'], dtype=np.float64)
    y = np.asarray(request['y'], dtype=np.int64)
    scaler = StandardScaler(copy=True, with_mean=True, with_std=True)
    clf = RidgeClassifier(**population()[request['candidate']], **SETTINGS)
    with warnings.catch_warnings():
        warnings.simplefilter('error', ConvergenceWarning)
        clf.fit(scaler.fit_transform(x), y)
    artifact = canonical(dict(protocol=PROTOCOL, candidate=request['candidate'],
        configuration=population()[request['candidate']], features=FEATURES,
        classes=clf.classes_.tolist(), mean=scaler.mean_.tolist(), scale=scaler.scale_.tolist(),
        coef=clf.coef_[0].tolist(), intercept=float(np.asarray(clf.intercept_).reshape(-1)[0]), training_view=request['training_view']))
    validate_model(artifact)
    # Native estimator agreement checked before export, independent replay outside child.
    from evaluation import predict
    require(predict(artifact, request['x']) == clf.predict(scaler.transform(x)).tolist(), 'EXPORT_DISAGREEMENT')
    print(json.dumps({'status': 'FIT_COMPLETE', 'artifact': json.loads(artifact),
                      'artifact_sha256': sha(artifact), 'resolved_solver': str(clf.solver_)}))

if __name__ == '__main__':
    main()
