"""Bounded third-party wheel ABI probe. Never imports VIXANA or fits a model."""
import importlib.metadata as metadata
import json
import os
import sys

if __name__=='__main__':
    if sys.version_info[:2]!=(3,12) or os.getuid()!=2102:
        raise SystemExit(1)
    import numpy
    import numpy._core._multiarray_umath
    import scipy
    import scipy.linalg
    import scipy.linalg._fblas
    import sklearn
    import sklearn.utils._cython_blas
    import joblib
    import rfc8785
    import threadpoolctl
    versions={name:metadata.version(name) for name in
              ('joblib','numpy','rfc8785','scikit-learn','scipy','threadpoolctl')}
    determinant=float(scipy.linalg.det(numpy.array([[1.0,2.0],[3.0,4.0]])))
    if abs(determinant+2.0)>1e-10:raise SystemExit(2)
    print(json.dumps({'state':'SIX_WHEEL_UBUNTU_ABI_PROBE_ONLY',
                      'python':sys.version.split()[0],'uid':os.getuid(),
                      'versions':versions,'determinant':determinant,
                      'native_extensions_loaded':3,'vixana_imports':0,'fits':0},sort_keys=True))
