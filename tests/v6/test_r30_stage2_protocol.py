"""Offline lifecycle tests: no signature verification, service, socket or worker."""
import copy
from dataclasses import replace
import hashlib
import json
import unittest
from tools.release_engineering import stage2_protocol as p
from tools.release_engineering.stage2_journal import OfflineJournal, validate_transcript, ZERO
from tools.release_engineering.stage2_offline_session import OfflineBrokerSession
from .test_r30_broker_plan import policy
from .test_r30_stage2_evidence import synthetic_bundle


def setup_case(fold=0):
    bundle=synthetic_bundle(fold);pol=policy()
    expected=replace(bundle.pop('expected'),source_sha256=pol.source_manifest_sha256,dependency_sha256=pol.dependency_lock_sha256)
    for row in bundle['records']:row.update(expected.binding())
    request=dict(schema_version=p.SCHEMA,operation='PARK_FROZEN_FOLD',run_id=expected.run_id,fold_idx=fold,
        nonce=str(fold+1)*32,expires_at_ms=2000,token_id='tok_'+str(fold+1)*32,plan_digest=pol.fold_plan_digests[fold],
        source_manifest_sha256=pol.source_manifest_sha256,dependency_lock_sha256=pol.dependency_lock_sha256,
        activation_digest=pol.activation_digest,grant_digest=expected.authorization_sha256,worker_request_sha256=expected.request_sha256,signature='f'*128)
    return pol,expected,bundle,request


def control(request,operation='INGEST_FROZEN_FOLD'):
    return dict(schema_version=p.SCHEMA,operation=operation,run_id=request['run_id'],fold_idx=request['fold_idx'],
        token_id=request['token_id'],park_request_sha256=request['worker_request_sha256'],nonce='9'*32,
        expires_at_ms=2000,invocation_id='b'*32,control_group='/vixana-stage2.slice/'+p.fixed_unit_name(request['run_id'],request['fold_idx']),signature='e'*128)


class ProtocolTests(unittest.TestCase):
    def setUp(self):self.pol,self.expected,self.bundle,self.request=setup_case()
    def validate(self,r=None,**kw):return p.validate_request_structure(self.request if r is None else r,self.pol,peer_uid=kw.get('peer_uid',101),now_ms=kw.get('now_ms',1000))

    def test_roundtrip_identity_and_unsigned_builder(self):
        raw=p.encode_ipc_message(self.request)
        self.assertEqual(p.parse_one_ipc_message(raw),self.request)
        self.assertEqual(p.identity(self.request),p.identity(dict(reversed(list(self.request.items())))))
        payload=p.build_park_payload(self.pol,run_id='a'*32,fold_idx=0,nonce='1'*32,token_id='tok_'+'1'*32,
            grant_digest='4'*64,worker_request_bytes=b'synthetic',expires_at_ms=2000,now_ms=1000)
        self.assertNotIn('signature',payload)
        self.assertEqual(payload['worker_request_sha256'],hashlib.sha256(b'synthetic').hexdigest())
        self.assertNotIn('signature',self.validate())

    def test_all_request_field_types_and_substitutions(self):
        changes={'run_id':['../bad',None,[]],'fold_idx':[True,3,-1,'0'],'nonce':['z'*32,{}],
            'expires_at_ms':[True,1000,61001,'2000'],'token_id':[[],True,'grant'],
            'signature':['x'*128,'e'*127,[]],'worker_request_sha256':[[],True,'g'*64],
            'schema_version':['wrong'],'operation':['LAUNCH'],'plan_digest':['9'*64],
            'source_manifest_sha256':['9'*64],'dependency_lock_sha256':['9'*64],'activation_digest':['9'*64]}
        for key,values in changes.items():
            for value in values:
                with self.subTest(key=key,value=value),self.assertRaises(PermissionError):self.validate({**self.request,key:value})
        for value in ({**self.request,'extra':1},{k:v for k,v in self.request.items() if k!='signature'},[]):
            with self.subTest(value=value),self.assertRaises(PermissionError):self.validate(value)

    def test_wrong_peer_and_untrusted_clock_types(self):
        for uid in (True,0,102,'101'):
            with self.subTest(uid=uid),self.assertRaises(PermissionError):self.validate(peer_uid=uid)
        for now in (True,-1,'1'):
            with self.subTest(now=now),self.assertRaises(PermissionError):self.validate(now_ms=now)

    def test_ipc_duplicate_truncated_multiframe_nonfinite_unicode_and_oversize(self):
        for raw in (b'{}',b'{}\n{}\n',b'{"a":1,"a":2}\n',b'[]\n',b'{"x":NaN}\n',b'{"x":1e999}\n',
                    b'{"x":"\\ud800"}\n',b'\xff\n',b' '*p.MAX_IPC_BYTES+b'{}\n',b'['*1000+b']'*1000+b'\n','{}\n',b'{"a":{"b":1,"b":2}}\n'):
            with self.subTest(raw=str(raw)[:50]),self.assertRaises(PermissionError):p.parse_one_ipc_message(raw)

    def test_control_and_recovery_validation(self):
        for op in ('CANCEL_FROZEN_FOLD','INGEST_FROZEN_FOLD'):
            value=control(self.request,op);self.validate(value)
            for key,bad in [('invocation_id',[]),('control_group','/bad'),('park_request_sha256','bad'),('expires_at_ms',31001)]:
                with self.subTest(op=op,key=key),self.assertRaises(PermissionError):self.validate({**value,key:bad})
        with self.assertRaises(PermissionError):self.validate({**control(self.request),'invocation_id':'0'*32})
        value=dict(schema_version=p.SCHEMA,operation='RECOVER_FROZEN_RUN',run_id='a'*32,nonce='8'*32,
                   expires_at_ms=2000,activation_digest=self.pol.activation_digest,signature='f'*128)
        self.validate(value)
        with self.assertRaises(PermissionError):self.validate({**value,'activation_digest':'f'*64})

    def test_launch_binds_independently_expected_run(self):
        r=self.request
        value=dict(schema_version=p.PROTECTED_LAUNCH_SCHEMA,run_id=r['run_id'],fold_idx=0,unit_name=p.fixed_unit_name(r['run_id'],0),
            gate_socket=str(p.fixed_gate_socket(r['run_id'],0)),token_id=r['token_id'],worker_request_digest=r['worker_request_sha256'],
            token_attestation_digest='5'*64,plan_digest=self.pol.fold_plan_digests[0],source_manifest_sha256=self.pol.source_manifest_sha256,
            expires_at_ms=2000,signature='f'*128)
        kw=dict(expected_run_id=r['run_id'],fold_idx=0,token_id=r['token_id'],worker_request_digest=r['worker_request_sha256'],token_attestation_digest='5'*64,now_ms=1000)
        p.validate_launch_structure(value,self.pol,**kw)
        for field,bad in [('run_id','d'*32),('fold_idx',False),('gate_socket','/tmp/substitute'),('token_id','tok_'+'9'*32),('worker_request_digest','9'*64)]:
            with self.subTest(field=field),self.assertRaises(PermissionError):p.validate_launch_structure({**value,field:bad},self.pol,**kw)


class SessionTests(unittest.TestCase):
    def setUp(self):
        self.pol,self.expected,self.bundle,self.request=setup_case()
        self.session=OfflineBrokerSession(self.pol,(self.expected,))
    def submit(self,value,evidence=None):
        return self.session.submit(p.encode_ipc_message(value),peer_uid=101,now_ms=1000,evidence=evidence)
    def observe(self):
        self.session.record_collector_arm(fold_idx=0,armed_ns=10,run_deadline_ns=210000000010)
        self.session.record_unit_observation(fold_idx=0,invocation_id='b'*32,pid=123,pid_start_ticks=456,control_group=control(self.request)['control_group'])
    def test_complete_request_collector_prediction_and_recovery_path(self):
        result=self.submit(self.request);self.assertFalse(result['execution_authorized']);self.observe()
        result=self.submit(control(self.request),self.bundle)
        self.assertFalse(result['authenticated']);self.assertFalse(result['science_accepted'])
        raw,tail,count=self.session.snapshot();restored=OfflineJournal.restore(raw,expected_tail=tail,expected_count=count)
        self.assertEqual(restored.recover()['reserved_attempts'],1);self.assertTrue(restored.recover()['no_retry'])
        recovery=dict(schema_version=p.SCHEMA,operation='RECOVER_FROZEN_RUN',run_id='a'*32,nonce='8'*32,
                      expires_at_ms=2000,activation_digest=self.pol.activation_digest,signature='f'*128)
        self.assertEqual(self.submit(recovery)['count'],4)
        self.assertEqual(self.session.snapshot(),(raw,tail,count))
    def test_rejected_request_does_not_reserve(self):
        for key in ('worker_request_sha256','grant_digest'):
            with self.subTest(key=key),self.assertRaises(PermissionError):self.submit({**self.request,key:'9'*64})
        self.assertEqual(self.session.snapshot(),(b'',ZERO,0))
    def test_duplicate_nonce_token_or_fold_never_releases_spent_slot(self):
        self.submit(self.request);before=self.session.snapshot()
        for r in (self.request,{**self.request,'nonce':'2'*32}):
            with self.assertRaises(PermissionError):self.submit(r)
        self.assertEqual(before,self.session.snapshot())
    def test_unobserved_ingest_refused_and_cancellation_has_no_retry(self):
        self.submit(self.request)
        with self.assertRaises(PermissionError):self.submit(control(self.request),self.bundle)
        cancelled={**control(self.request,'CANCEL_FROZEN_FOLD'),'invocation_id':'0'*32}
        self.submit(cancelled)
        with self.assertRaises(PermissionError):self.observe()
        with self.assertRaises(PermissionError):self.submit({**self.request,'nonce':'7'*32})
    def test_terminal_tampering_refused_without_publishing_journal_update(self):
        self.submit(self.request);self.observe();before=self.session.snapshot()
        for key,bad in [('launch_id','d'*32),('candidate_id','other'),('exit_code',1),('armed_ns',11)]:
            bundle=copy.deepcopy(self.bundle);bundle['records'][1][key]=bad
            with self.subTest(key=key),self.assertRaises((ValueError,PermissionError)):self.submit(control(self.request),bundle)
            self.assertEqual(before,self.session.snapshot())
    def test_control_substitution_and_duplicate_ingest(self):
        self.submit(self.request);self.observe()
        for key,bad in [('token_id','tok_'+'8'*32),('park_request_sha256','8'*64),('invocation_id','d'*32)]:
            with self.subTest(key=key),self.assertRaises(PermissionError):self.submit({**control(self.request),key:bad},self.bundle)
        self.submit(control(self.request),self.bundle)
        with self.assertRaises(PermissionError):self.submit({**control(self.request),'nonce':'7'*32},self.bundle)
    def test_torn_truncated_reordered_and_rechained_journals_refused(self):
        self.submit(self.request);self.observe();raw,tail,count=self.session.snapshot()
        lines=raw.splitlines(keepends=True)
        for broken in (raw[:-1],b''.join(lines[:-1]),b''.join(reversed(lines)),raw.replace(b'123',b'124'),raw+b'partial'):
            with self.subTest(broken=broken[:30]),self.assertRaises(PermissionError):OfflineJournal.restore(broken,expected_tail=tail,expected_count=count)
        rows=[json.loads(line) for line in lines];rows[2]['invocation_id']='0'*32
        prev=ZERO;encoded=[]
        for row in rows:
            row['previous_sha256']=prev;line=p.encode_ipc_message(row);encoded.append(line);prev=hashlib.sha256(line[:-1]).hexdigest()
        with self.assertRaises(PermissionError):validate_transcript(b''.join(encoded),expected_tail=prev,expected_count=3)
    def test_caller_mutation_cannot_change_recorded_bytes(self):
        event=self.submit(self.request)['event'];before=self.session.snapshot();event['run_id']='changed'
        self.assertEqual(self.session.snapshot(),before)
    def test_three_slot_limit_and_nonce_replay_across_runs(self):
        journal=OfflineJournal()
        for fold in range(3):journal.append(dict(event='PARK_RESERVED',run_id='a'*32,fold_idx=fold,nonce=str(fold)*32,
            token_id='tok_'+str(fold)*32,worker_request_sha256='1'*64,park_envelope_sha256='2'*64,ordinal=fold+1))
        with self.assertRaises(PermissionError):journal.append(dict(event='PARK_RESERVED',run_id='b'*32,fold_idx=0,nonce='9'*32,
            token_id='tok_'+'9'*32,worker_request_sha256='1'*64,park_envelope_sha256='2'*64,ordinal=4))
        self.assertEqual(journal.recover()['reserved_attempts'],3)

class JournalAdversarialTests(unittest.TestCase):
    def park(self):
        return dict(event='PARK_RESERVED',run_id='a'*32,fold_idx=0,nonce='1'*32,token_id='tok_'+'1'*32,
                    worker_request_sha256='1'*64,park_envelope_sha256='2'*64,ordinal=1)
    def test_malformed_park_fields_leave_empty_snapshot(self):
        for field, values in {'run_id':[None,[]],'fold_idx':[True,-1,3], 'nonce':[[],None,'z'*32],
                              'token_id':[[],{},None,'x'], 'ordinal':[True,0,2],
                              'worker_request_sha256':['bad',None],'park_envelope_sha256':[False,[]]}.items():
            for value in values:
                journal=OfflineJournal()
                with self.subTest(field=field,value=value),self.assertRaises(PermissionError):journal.append({**self.park(),field:value})
                self.assertEqual(journal.snapshot(),(b'',ZERO,0))
    def test_importing_wire_modules_cannot_reach_operational_engine(self):
        import subprocess,sys
        code='''
import importlib.abc,sys
allowed={'backend.automl.v6',*['backend.automl.v6.'+n for n in ('authorization','canonical','contracts','lineage','metric_registry','policies','prediction_contracts')]}
class Guard(importlib.abc.MetaPathFinder):
 def find_spec(self,fullname,path=None,target=None):
  if fullname.startswith('backend.automl.v6') and fullname not in allowed:raise RuntimeError(fullname)
sys.meta_path.insert(0,Guard())
from tools.release_engineering.stage2_offline_session import OfflineBrokerSession
if {n for n in sys.modules if n.startswith('backend.automl.v6')}-allowed:raise RuntimeError('unexpected import')
'''
        result=subprocess.run([sys.executable]+(['-O'] if sys.flags.optimize else [])+['-c',code],capture_output=True,text=True,timeout=30)
        self.assertEqual(result.returncode,0,result.stderr)
    def test_arm_and_observation_order_and_boottime_refusals(self):
        journal=OfflineJournal();park=self.park()
        arm=dict(event='COLLECTOR_ARMED',run_id='a'*32,fold_idx=0,boot_id='b'*32,source_sha256='3'*64,
                 armed_boottime_ns=10,fold_deadline_boottime_ns=60000000010,run_deadline_boottime_ns=210000000010)
        observation=dict(event='UNIT_OBSERVED',run_id='a'*32,fold_idx=0,invocation_id='c'*32,pid=123,pid_start_ticks=456,
                         control_group='/vixana-stage2.slice/'+p.fixed_unit_name('a'*32,0))
        with self.assertRaises(PermissionError):journal.append(arm)
        journal.append(park)
        with self.assertRaises(PermissionError):journal.append(observation)
        for field,bad in [('armed_boottime_ns',False),('fold_deadline_boottime_ns',0),('run_deadline_boottime_ns',60000000010),('boot_id','bad')]:
            with self.subTest(field=field),self.assertRaises(PermissionError):journal.append({**arm,field:bad})
        journal.append(arm)
        with self.assertRaises(PermissionError):journal.append(arm)
        for field,bad in [('pid',True),('pid_start_ticks',0),('invocation_id','0'*32),('control_group','/other')]:
            with self.subTest(field=field),self.assertRaises(PermissionError):journal.append({**observation,field:bad})
        journal.append(observation)
        with self.assertRaises(PermissionError):journal.append(observation)
    def test_snapshot_anchor_not_self_computed_tail_required(self):
        journal=OfflineJournal();journal.append(self.park());raw,tail,count=journal.snapshot()
        for expected_tail,expected_count in ((ZERO,count),(tail,0),(tail,True),('bad',1)):
            with self.subTest(tail=expected_tail,count=expected_count),self.assertRaises(PermissionError):OfflineJournal.restore(raw,expected_tail=expected_tail,expected_count=expected_count)

    def test_cross_fold_process_reuse_and_backward_arm_refused(self):
        journal=OfflineJournal();journal.append(self.park())
        arm=dict(event='COLLECTOR_ARMED',run_id='a'*32,fold_idx=0,boot_id='b'*32,source_sha256='3'*64,
                 armed_boottime_ns=10,fold_deadline_boottime_ns=60000000010,run_deadline_boottime_ns=210000000010)
        journal.append(arm)
        observation=dict(event='UNIT_OBSERVED',run_id='a'*32,fold_idx=0,invocation_id='c'*32,pid=123,pid_start_ticks=456,
                         control_group='/vixana-stage2.slice/'+p.fixed_unit_name('a'*32,0))
        journal.append(observation)
        with self.assertRaises(PermissionError):journal.append({**self.park(),'run_id':'b'*32,'fold_idx':1,'nonce':'2'*32,'token_id':'tok_'+'2'*32,'ordinal':2})
        journal.append({**self.park(),'fold_idx':1,'nonce':'2'*32,'token_id':'tok_'+'2'*32,'ordinal':2})
        with self.assertRaises(PermissionError):journal.append({**arm,'fold_idx':1,'armed_boottime_ns':1,'fold_deadline_boottime_ns':60000000001})
        journal.append({**arm,'fold_idx':1,'armed_boottime_ns':20,'fold_deadline_boottime_ns':60000000020})
        obs={**observation,'fold_idx':1,'control_group':'/vixana-stage2.slice/'+p.fixed_unit_name('a'*32,1)}
        for changed in ({'pid':124,'pid_start_ticks':457},{'invocation_id':'d'*32}):
            with self.subTest(changed=changed),self.assertRaises(PermissionError):journal.append({**obs,**changed})
        journal.append({**obs,'invocation_id':'d'*32,'pid':124,'pid_start_ticks':457})

    def test_expected_launch_identity_cannot_be_reused(self):
        pol,expected,_,_=setup_case()
        with self.assertRaises(PermissionError):OfflineBrokerSession(pol,(expected,replace(expected,fold_idx=1)))

    def test_disposable_copy_connects_request_to_terminal_prediction_validation(self):
        from .test_r30_artifact_custody import ArtifactCustodyTests
        fixture=ArtifactCustodyTests('test_copies_and_independently_hashes_bounded_bytes')
        fixture.setUp();self.addCleanup(fixture.doCleanups)
        pol,expected,bundle,request=setup_case()
        fixture.path.write_bytes(next(iter(bundle['artifacts'].values())))
        bundle['custody_receipts']=[fixture.ingest()]
        bundle['artifacts']={fixture.name:(fixture.dest/fixture.name).read_bytes()}
        session=OfflineBrokerSession(pol,(expected,))
        session.submit(p.encode_ipc_message(request),peer_uid=101,now_ms=1000)
        session.record_collector_arm(fold_idx=0,armed_ns=10,run_deadline_ns=210000000010)
        session.record_unit_observation(fold_idx=0,invocation_id=expected.launch_id,pid=123,pid_start_ticks=456,
                                      control_group=control(request)['control_group'])
        result=session.submit(p.encode_ipc_message(control(request)),peer_uid=101,now_ms=1000,evidence=bundle)
        self.assertEqual(result['event']['event'],'INGEST_RESERVED')
        self.assertFalse(result['science_accepted'])

    def test_three_folds_complete_under_single_run_deadline(self):
        cases=[setup_case(fold) for fold in range(3)];expectations=[]
        for fold,(pol,expected,bundle,request) in enumerate(cases):
            expected=replace(expected,launch_id=str(fold+4)*32);expectations.append(expected)
            for row in bundle['records']:row.update(expected.binding())
            armed=(10,60000000010,200000000010)[fold]
            bundle['records'][1].update(armed_ns=armed,observed_ns=armed+10,
                deadline_ns=min(armed+60000000000,210000000010))
        session=OfflineBrokerSession(policy(),tuple(expectations))
        for fold,(_,_,bundle,request) in enumerate(cases):
            session.submit(p.encode_ipc_message(request),peer_uid=101,now_ms=1000)
            session.record_collector_arm(fold_idx=fold,armed_ns=(10,60000000010,200000000010)[fold],run_deadline_ns=210000000010)
            ctrl={**control(request),'nonce':str(fold+4)*32,'invocation_id':expectations[fold].launch_id}
            session.record_unit_observation(fold_idx=fold,invocation_id=expectations[fold].launch_id,pid=100+fold,pid_start_ticks=200+fold,control_group=ctrl['control_group'])
            session.submit(p.encode_ipc_message(ctrl),peer_uid=101,now_ms=1000,evidence=bundle)
        raw,tail,count=session.snapshot()
        self.assertEqual(validate_transcript(raw,expected_tail=tail,expected_count=count)['reserved_attempts'],3)
        self.assertEqual(count,12)
