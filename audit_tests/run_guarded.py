"""Reviewed runner: deny native launch/network/live workspace and fitting calls."""
import os,sys,json,site,importlib.metadata
from pathlib import Path
root=Path(__file__).resolve().parents[1]
os.environ['PYTEST_DISABLE_PLUGIN_AUTOLOAD']='1'
os.environ['OPENBLAS_NUM_THREADS']='1'
os.environ['OMP_NUM_THREADS']='1'
sys.path.insert(0,str(root))
package_roots=tuple(str(Path(p).resolve())+'/' for p in site.getsitepackages()+[site.getusersitepackages()])
blocked=[]
def audit(event,args):
    if event in {'subprocess.Popen','os.system','os.fork','os.posix_spawn','socket.connect','socket.bind'}:
        blocked.append(event);raise RuntimeError('AUDIT_BLOCKED '+event)
    if event=='open' and isinstance(args[0],(str,bytes)):
        p=os.fsdecode(args[0])
        if p.startswith('/home/shady/') and not p.startswith((str(root.parent)+'/',)+package_roots):
            blocked.append('external-home-read');raise RuntimeError('AUDIT_BLOCKED external home path')
sys.addaudithook(audit)
def profile(frame,event,arg):
    if event=='call':
        name=frame.f_code.co_name
        if name in {'fit','fit_transform','partial_fit','fit_predict','guarded_backend_fit','issue_token'} and frame.f_globals.get('__name__') not in {'sklearn.preprocessing._label', 'backend.automl.v6.data_transformation_pipeline'}:
            blocked.append(name);raise RuntimeError('AUDIT_BLOCKED '+name)
        if name=='validate_and_consume' and frame.f_globals.get('__name__','').endswith('trial_authority'):
            blocked.append(name);raise RuntimeError('AUDIT_BLOCKED authentic consumption')
sys.setprofile(profile)
import pytest
class GuardPlugin:
    def pytest_runtest_setup(self,item):
        sys.setprofile(profile)
selection=json.loads((root/'audit_tests/selection.json').read_text()) if not sys.argv[1:] else sys.argv[1:]
print('COMMAND: python audit_tests/run_guarded.py '+ ' '.join(selection),flush=True)
print('PYTHON: '+sys.version,flush=True)
print('VERSIONS: '+json.dumps({n:importlib.metadata.version(n) for n in ['pytest','rfc8785','pyarrow','numpy','scipy','scikit-learn','pydantic']}),flush=True)
args=['-c',str(root/'pytest.ini'),'--confcutdir',str(root/'audit_tests'),'--noconftest','-p','no:cacheprovider','-v','--tb=short']+selection
try:code=pytest.main(args,plugins=[GuardPlugin()])
finally:
    sys.setprofile(None)
    print('ZERO_FIT_GUARD: forbidden attempts='+json.dumps(blocked)+'; no authentic token issuance/consumption or native process permitted')
print('PYTEST_EXIT_CODE: '+str(code),flush=True)
sys.exit(code if not blocked else 99)
