"""Synthetic-only B2 tests. Known-answer model coefficients are not fitted models."""
import copy
import json
from pathlib import Path
import pytest
from backend.automl.v6.path_b.contracts import *
from backend.automl.v6.path_b.source import produce
from backend.automl.v6.path_b.reference import replay_source, replay_partition
from backend.automl.v6.path_b.partition import partition, salt_commitment, view
from backend.automl.v6.path_b.evaluation import evaluate, rank, lock_synthetic
from backend.automl.v6.path_b.evaluation_reference import verify_evaluation, verify_ranking
from backend.automl.v6.path_b.authority import SyntheticHost, request, authorize_real_execution, SCOPE


from backend.automl.v6.path_b.fixtures import synthetic_arff as fixture_bytes

@pytest.fixture(scope='module')
def source():
    raw = fixture_bytes()
    manifest = produce(raw)
    replay_source(raw,manifest)
    return raw,manifest

@pytest.fixture(scope='module')
def split(source):
    manifest = source[1]
    salt = '01'*32  # Fixed published SYNTHETIC fixture, never production entropy.
    commitment = salt_commitment(manifest['source'],salt)
    parts = partition(manifest,salt,commitment)
    replay_partition(manifest,salt,commitment,parts)
    return salt,commitment,parts


def model(candidate, training):
    return canonical(dict(protocol=PROTOCOL,candidate=candidate,configuration=population()[candidate],
        features=FEATURES,classes=[0,1],mean=[0]*7,scale=[1]*7,coef=[1,0,0,0,0,0,0],
        intercept=-2000,training_view=training))


def outcomes(n=32):
    return {c: dict(candidate=c,configuration_hash=digest(conf),status='SUCCESS',correct=300,n=571,
                    fit_verified=True,evaluation_verified=True,cleanup_verified=True,convergence_warning=False)
            if i<n else dict(candidate=c,configuration_hash=digest(conf),status='FAILED',reason='SYNTHETIC_FAILURE')
            for i,(c,conf) in enumerate(population().items())}


def test_population():
    p=population()
    assert list(p)==[f'c_{i:02d}' for i in range(32)]
    assert len({digest(c) for c in p.values()})==32
    assert p['c_24']==dict(alpha=100,solver='svd',fit_intercept=True,class_weight=None)


def test_full_source(source):
    raw,m=source
    assert len(replay_source(raw,m))==3810
    assert sum(end-start for start,end,_ in m['spans'])==len(raw)
    assert [sum(r['target']==k for r in m['rows']) for k in (0,1)]==[1630,2180]

@pytest.mark.parametrize('field', ['source','schema','mapping','rows_digest','chain','protocol','scope'])
def test_source_commitment_tamper(source,field):
    raw,m=source
    altered=copy.deepcopy(m); altered[field]='bad'
    with pytest.raises(ValueError): replay_source(raw,altered)

@pytest.mark.parametrize('field', ['ordinal','start','end','verifier_end','physical','raw','feature','nominal','target','target_digest','chain','x'])
def test_full_row_tamper(source,field):
    raw,m=source
    altered=copy.deepcopy(m); altered['rows'][10][field]='bad'
    altered['rows_digest']=digest(altered['rows'])
    with pytest.raises(ValueError): replay_source(raw,altered)

@pytest.mark.parametrize('change', ['missing','nan','inf','schema','label','trailing','unknown_header','nul','duplicate','contradiction'])
def test_source_corruption(source,change):
    raw,m=source
    if change=='missing': raw=raw.replace(b'1,2,3,4,5,6,7,Cammeo',b'?,2,3,4,5,6,7,Cammeo')
    elif change=='nan': raw=raw.replace(b'1,2,3,4,5,6,7,Cammeo',b'nan,2,3,4,5,6,7,Cammeo')
    elif change=='inf': raw=raw.replace(b'1,2,3,4,5,6,7,Cammeo',b'1e999,2,3,4,5,6,7,Cammeo')
    elif change=='schema': raw=raw.replace(b'Area numeric',b'Other numeric',1)
    elif change=='label': raw=raw.replace(b',Cammeo',b',cammeo',1)
    elif change=='trailing': raw+=b'junk\n'
    elif change=='unknown_header': raw=raw.replace(b'@data',b'@evil x\n@data')
    elif change=='nul': raw+=b'\x00'
    elif change=='duplicate': raw+=b'1,2,3,4,5,6,7,Cammeo\n'
    elif change=='contradiction': raw+=b'1,2,3,4,5,6,7,Osmancik\n'
    altered=copy.deepcopy(m); altered['source']=sha(raw)
    with pytest.raises(ValueError): replay_source(raw,altered)


def test_partition_counts_and_determinism(source,split):
    salt,commit,parts=split
    assert partition(source[1],salt,commit)==parts
    assert [len(parts[s]['payload']['entries']) for s in parts]==[2667,571,572]
    assert [parts[s]['payload']['class_counts'] for s in parts]==[
        {'Cammeo':1141,'Osmancik':1526},{'Cammeo':244,'Osmancik':327},{'Cammeo':245,'Osmancik':327}]
    assert replay_partition(source[1],salt,commit,parts)

@pytest.mark.parametrize('change',['omit','overlap','source','protocol','mapping','hash','census','order'])
def test_partition_adversary(source,split,change):
    salt,commit,parts=split
    parts=copy.deepcopy(parts); p=parts['development']['payload']
    if change=='omit': p['entries'].pop()
    elif change=='overlap': p['entries'][0]=parts['validation']['payload']['entries'][0]
    elif change=='census': p['class_counts']['Cammeo']=1140
    elif change=='order': p['entries'].reverse()
    elif change=='hash': parts['development']['digest']='0'*64
    else: p[change]='bad'
    if change!='hash': parts['development']['digest']=digest(p)
    with pytest.raises(ValueError): replay_partition(source[1],salt,commit,parts)


def test_bad_salt_and_duplicate(source,split):
    salt,commit,parts=split
    with pytest.raises(ValueError): partition(source[1],'02'*32,commit)
    altered=copy.deepcopy(source[1]); altered['rows'][1]['feature']=altered['rows'][0]['feature']
    altered['rows_digest']=digest(altered['rows'])
    with pytest.raises(ValueError): partition(altered,salt,commit)
    with pytest.raises(ValueError): replay_partition(altered,salt,commit,parts)

@pytest.mark.parametrize('role,part',[('training','validation'),('training','final'),('evaluator','development'),('evaluator','final'),('owner','final')])
def test_leakage_denial(split,role,part):
    with pytest.raises(ValueError): view(split[2][part],role)

@pytest.mark.parametrize('change',['nan','zero_scale','shape','schema','classes','configuration','duplicate_key','huge','training'])
def test_model_rejection(change):
    raw=model('c_24','1'*64); m=json.loads(raw)
    if change=='nan': m['intercept']=float('nan')
    elif change=='zero_scale': m['scale'][0]=0
    elif change=='shape': m['coef'].pop()
    elif change=='schema': m['features'].reverse()
    elif change=='classes': m['classes']=[1,0]
    elif change=='configuration': m['configuration']['alpha']=1
    elif change=='training': m['training_view']='invalid'
    elif change=='duplicate_key': raw=b'{"x":1,"x":2}'
    elif change=='huge': raw=b' '*65537
    if change not in ('duplicate_key','huge'): raw=json.dumps(m).encode()
    with pytest.raises(ValueError): validate_model(raw)


def test_evaluation_and_replay(split):
    training=view(split[2]['development'],'training'); validation=view(split[2]['validation'],'evaluator')
    raw=model('c_24',training['digest']); evidence=evaluate(raw,validation)
    assert verify_evaluation(raw,validation,evidence)
    evidence['predictions'].pop()
    with pytest.raises(ValueError): verify_evaluation(raw,validation,evidence)
    validation['y'][0]=1-validation['y'][0]
    with pytest.raises(ValueError): evaluate(raw,validation)

@pytest.mark.parametrize('n',[0,15,16,24,25,31,32])
def test_quorum(n):
    o=outcomes(n); result=rank(o)
    assert verify_ranking(o,result)
    assert (result['winner'] is not None)==(n>=16)
    assert result['final_eligible']==(n>=25)
    assert len(result['shortlist'])==(16 if n>=16 else 0)


def test_ties_and_ranking_tamper():
    o=outcomes(); result=rank(o)
    assert result['order']==sorted(population(),key=lambda c:digest(population()[c]))
    result['order'].reverse()
    with pytest.raises(ValueError): verify_ranking(o,result)
    del o['c_31']
    with pytest.raises(ValueError): rank(o)

@pytest.mark.parametrize('field,value',[('fit_verified',False),('evaluation_verified',False),('cleanup_verified',False),('convergence_warning',True),('n',570),('correct',True)])
def test_failed_success_receipts(field,value):
    o=outcomes(); o['c_00'][field]=value
    with pytest.raises(ValueError): rank(o)


def setup_authority(tmp_path, **changes):
    owner=tmp_path/'owner'; worker=tmp_path/'worker'; owner.mkdir(); worker.mkdir()
    body=request('1'*64,'2'*64,'c_24','3'*64,'4'*64)
    d=dict(id='synthetic-001',scope=SCOPE,decision='SYNTHETIC_TEST_PERMISSION',request=digest(body),issued=100,expires=200)
    d.update(changes)
    raw=canonical(d); (owner/'decision.json').write_bytes(raw)
    return owner,worker,body,sha(raw)


def test_durable_claim_replay(tmp_path):
    owner,worker,body,pin=setup_authority(tmp_path)
    host=SyntheticHost(owner,worker,pin)
    try: assert host.claim(body,150)['request']==digest(body)
    finally: host.close()
    host=SyntheticHost(owner,worker,pin)
    try:
        with pytest.raises(ValueError): host.claim(body,150)
    finally: host.close()

@pytest.mark.parametrize('change',['altered','missing','expired','cancelled','scope','source','derived','candidate','budget','protocol','symlink'])
def test_authority_denials(tmp_path,change):
    owner,worker,body,pin=setup_authority(tmp_path)
    host=SyntheticHost(owner,worker,pin)
    try:
        if change=='altered': (owner/'decision.json').write_bytes(b'{}')
        elif change=='missing': (owner/'decision.json').unlink()
        elif change=='cancelled': host.cancel('synthetic-001')
        elif change=='symlink':
            (owner/'decision.json').rename(worker/'decision.json')
            (owner/'decision.json').symlink_to(worker/'decision.json')
        elif change=='budget': body['resources']['memory_bytes']*=2
        elif change not in ('expired',): body[change]='bad'
        with pytest.raises((ValueError,OSError)): host.claim(body,250 if change=='expired' else 150)
    finally: host.close()


def test_real_disabled_and_boundary(tmp_path):
    with pytest.raises(PermissionError): authorize_real_execution()
    with pytest.raises(ValueError): SyntheticHost(tmp_path,tmp_path,'1'*64)


def test_integrated_nonfit_source_to_known_answer_lock(source,split,tmp_path):
    """No native fit: diagnostic integration must never claim fitted end-to-end PASS."""
    salt,commit,parts=split
    replay_source(*source); replay_partition(source[1],salt,commit,parts)
    training=view(parts['development'],'training'); validation=view(parts['validation'],'evaluator')
    owner,worker,body,pin=setup_authority(tmp_path)
    host=SyntheticHost(owner,worker,pin)
    try: host.claim(body,150)
    finally: host.close()
    artifacts={c:model(c,training['digest']) for c in population()}
    o=outcomes()
    for c in o:
        evidence=evaluate(artifacts[c],validation)
        verify_evaluation(artifacts[c],validation,evidence)
        o[c]['correct']=evidence['metrics']['correct']
    locked=lock_synthetic(o,artifacts,validation,training)
    assert locked['payload']['ranking']['successful']==32
    assert locked['payload']['fitted_pipeline_pass'] is False
    assert locked['payload']['final_authorized'] is False
    assert locked['payload']['scope']=='SYNTHETIC_KNOWN_ANSWER_ONLY'


def test_independence_no_producer_calls(source,split,monkeypatch):
    import backend.automl.v6.path_b.source as producer
    import backend.automl.v6.path_b.partition as partition_module
    def forbidden(*args,**kwargs): raise AssertionError('PRODUCER_CALLED')
    monkeypatch.setattr(producer,'parse_synthetic',forbidden)
    monkeypatch.setattr(producer,'build_lineage',forbidden)
    monkeypatch.setattr(partition_module,'partition',forbidden)
    assert len(replay_source(*source))==3810
    assert replay_partition(source[1],*split)


def test_nonfit_pipeline_reports_partial():
    from backend.automl.v6.path_b.pipeline import qualify_nonfit
    receipt=qualify_nonfit()
    assert receipt['status']=='PARTIAL'
    assert receipt['fitted_models']==0 and receipt['locked_fitted_winner'] is None
    assert len(receipt['candidates'])==32
    assert all(r['status']=='NOT_RUN' for r in receipt['candidates'].values())


def test_worker_refuses_uncontained(monkeypatch):
    # Importing this entry point does not import NumPy/sklearn. Refusal precedes them.
    from backend.automl.v6.path_b import worker
    monkeypatch.setattr(worker,'verify_cgroup_containment',lambda *a:(False,'UNCONTAINED',None))
    with pytest.raises(RuntimeError,match='UNCONTAINED'): worker.main()


def test_zero_decision_margin_and_prediction_overflow(split):
    from backend.automl.v6.path_b.evaluation import predict
    raw=model('c_24','1'*64)
    assert predict(raw,[[2000,0,0,0,0,0,0]])==[0]
    m=json.loads(raw);m['coef'][0]=1e308
    with pytest.raises(ValueError): predict(canonical(m),[[1e308,0,0,0,0,0,0]])


def test_current_frozen_hash():
    from backend.automl.v6.stage2_governance.frozen import verifier_bytes,EXPECTED_SHA256
    assert sha(verifier_bytes())==EXPECTED_SHA256


def test_native_pressure_refuses_before_launch(monkeypatch):
    from backend.automl.v6.path_b import native
    monkeypatch.setattr(native,'check_host_memory_safety',lambda:(False,'synthetic pressure'))
    def forbidden(*args,**kwargs): raise AssertionError('CHILD_LAUNCHED')
    monkeypatch.setattr(native.subprocess,'run',forbidden)
    assert native.qualify_no_fit()['status']=='BLOCKED_HOST_PRESSURE'


def test_native_failure_cleanup_receipt(monkeypatch):
    from backend.automl.v6.path_b import native
    from types import SimpleNamespace
    calls=[]
    monkeypatch.setattr(native,'check_host_memory_safety',lambda:(True,'SAFE'))
    def run(cmd,**kwargs):
        calls.append(cmd)
        if cmd[0]=='systemd-run': return SimpleNamespace(returncode=1,stdout='',stderr='')
        if '--property=Result,ExecMainStatus,MemoryPeak,CPUUsageNSec,TasksCurrent,ControlGroup,ActiveState' in cmd:
            return SimpleNamespace(stdout='Result=timeout\nMemoryPeak=67108864\nCPUUsageNSec=1\nActiveState=failed\nControlGroup=\n')
        if '--property=LoadState' in cmd: return SimpleNamespace(stdout='LoadState=not-found\n')
        return SimpleNamespace(stdout='ActiveState=failed\nControlGroup=\nTasksCurrent=[not set]\n')
    monkeypatch.setattr(native.subprocess,'run',run)
    receipt=native.qualify_no_fit()
    assert receipt['status']=='NO_FIT_FAILED' and receipt['cleanup_verified'] and receipt['unit_removed']
    assert receipt['worker_started'] is None
    command=calls[0]
    assert all(v in command for v in ('MemoryMax=64M','MemorySwapMax=0','TasksMax=16','CPUQuota=100%','RuntimeMaxSec=5s','KillSignal=SIGKILL'))


def test_independent_authority_rejects_replayed_and_altered(tmp_path):
    from backend.automl.v6.path_b.evaluation_reference import verify_synthetic_decision
    owner,worker,body,pin=setup_authority(tmp_path)
    raw=(owner/'decision.json').read_bytes()
    assert verify_synthetic_decision(raw,pin,body,[],150)
    with pytest.raises(ValueError): verify_synthetic_decision(raw,pin,body,[{'id':'synthetic-001'}],150)
    body['resources']['memory_bytes']*=2
    with pytest.raises(ValueError): verify_synthetic_decision(raw,pin,body,[],150)


def test_concurrent_claim_exactly_once(tmp_path):
    from concurrent.futures import ThreadPoolExecutor
    owner,worker,body,pin=setup_authority(tmp_path)
    host=SyntheticHost(owner,worker,pin)
    def attempt(_):
        try: host.claim(body,150); return True
        except ValueError: return False
    try:
        with ThreadPoolExecutor(max_workers=4) as pool:
            assert sum(pool.map(attempt,range(8)))==1
    finally: host.close()


def test_authority_fifo_rejected_without_blocking(tmp_path):
    import os
    owner,worker,body,pin=setup_authority(tmp_path)
    (owner/'decision.json').unlink();os.mkfifo(owner/'decision.json')
    host=SyntheticHost(owner,worker,pin)
    try:
        with pytest.raises(ValueError,match='REGULAR_FILE'): host.claim(body,150)
    finally: host.close()
