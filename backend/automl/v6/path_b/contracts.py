"""Frozen experiment identities and bounded, non-executable wire contracts."""
import hashlib
import json
import math
import rfc8785

PROTOCOL = 'vixana-prospective-rice-research/1.2'
FEATURES = ['Area', 'Perimeter', 'Major_Axis_Length', 'Minor_Axis_Length',
            'Eccentricity', 'Convex_Area', 'Extent']
LABELS = {'Cammeo': 0, 'Osmancik': 1}
BINDINGS = {
    'base_archive': '899749b7b2ce5477344c98c8dbd669635131bd672349851780d0d46ae3e6d23c',
    'base_manifest': '4c7a3061c45777ced93f1571633a1150d0a283cfed31e012e0d512dd9e3e08f3',
    'amendment': '7bb78b464ce2e1b4ae00c7e4d2741f5c56c76431af7b82fa8be3c98ae26c5256',
    'normative_diff': 'ab9673db816ea2bf9a1fddf5595f7b9bcc7bd68507b00e14c4fb93285125c423',
}
SETTINGS = dict(tol=0.0001, max_iter=10000, random_state=545, positive=False, copy_X=True)

class Refused(ValueError):
    pass

def require(condition, reason):
    if not condition:
        raise Refused(reason)

def canonical(value):
    return rfc8785.dumps(value)

def sha(raw):
    return hashlib.sha256(raw).hexdigest()

def digest(value):
    return sha(canonical(value))

def wire(raw, limit=65536):
    require(type(raw) is bytes and 0 < len(raw) <= limit, 'WIRE_SIZE')
    def pairs(items):
        out = {}
        for key, value in items:
            require(key not in out, 'DUPLICATE_JSON_KEY')
            out[key] = value
        return out
    try:
        obj = json.loads(raw, object_pairs_hook=pairs,
                         parse_constant=lambda x: (_ for _ in ()).throw(Refused('NONFINITE')))
        canonical(obj)
        return obj
    except (UnicodeError, ValueError, RecursionError) as exc:
        raise Refused('INVALID_JSON') from exc

def population():
    result = {}
    for block, (alpha, solver) in enumerate(zip(
            [0.0001, .001, .01, .1, 1, 10, 100, 1000],
            ['auto', 'auto', 'lsqr', 'lsqr', 'saga', 'saga', 'svd', 'svd'])):
        for offset, (intercept, weight) in enumerate([(True, None), (True, 'balanced'),
                                                     (False, None), (False, 'balanced')]):
            result[f'c_{block*4+offset:02d}'] = dict(alpha=alpha, solver=solver,
                fit_intercept=intercept, class_weight=weight)
    return result

def finite_number(v):
    return type(v) in (int, float) and math.isfinite(v)

def validate_matrix(x, y, n):
    require(type(x) is list and len(x) == n and type(y) is list and len(y) == n, 'SHAPE')
    require(all(type(r) is list and len(r) == 7 and all(finite_number(v) for v in r) for r in x), 'FEATURES')
    require(all(type(v) is int and v in (0, 1) for v in y), 'TARGET')

def validate_model(raw):
    m = wire(raw)
    require(type(m) is dict and set(m) == {'protocol', 'candidate', 'configuration',
        'features', 'classes', 'mean', 'scale', 'coef', 'intercept', 'training_view'}, 'ARTIFACT_SCHEMA')
    require(m['protocol'] == PROTOCOL and m['features'] == FEATURES and
            m['classes'] == [0, 1] and all(type(v) is int for v in m['classes']), 'ARTIFACT_IDENTITY')
    require(m['candidate'] in population() and canonical(m['configuration']) == canonical(population()[m['candidate']]), 'CANDIDATE')
    for field in ('mean', 'scale', 'coef'):
        require(type(m[field]) is list and len(m[field]) == 7 and all(finite_number(v) for v in m[field]), 'ARTIFACT_VECTOR')
    require(all(v > 0 for v in m['scale']) and finite_number(m['intercept']), 'ARTIFACT_NUMBER')
    require(type(m['training_view']) is str and len(m['training_view']) == 64 and
            all(c in '0123456789abcdef' for c in m['training_view']), 'TRAINING_BINDING')
    return m
