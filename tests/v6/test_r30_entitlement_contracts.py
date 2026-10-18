"""No keys or signatures generated: opaque placeholders test structure only."""
from dataclasses import asdict,replace,FrozenInstanceError
import unittest
from vixana_commercial.entitlement_contracts import (
    SubscriptionEntitlementV1 as Entitlement, MAX_GRACE_PERIOD_SECONDS,
    assert_not_scientific_grant, assert_not_commercial_entitlement,
)
from vixana_commercial.contracts import Refused,canonical,strict_json


def fixture():
    return Entitlement('synthetic-customer','pro',('export','cpu_automl'),1,3601,7201,'a'*64,'x'*88)


class EntitlementContractTests(unittest.TestCase):
    def test_all_tiers_and_opaque_signature_lengths(self):
        for tier in ('community','pro','enterprise'):
            for length in (88,128):
                value=replace(fixture(),subscription_tier=tier,signature='x'*length)
                self.assertEqual(Entitlement.parse(strict_json(canonical(value))),value)

    def test_unsigned_wire_identity_keeps_feature_list(self):
        value=fixture();wire=asdict(value);del wire['signature'];wire['features']=list(wire['features'])
        self.assertEqual(value.unsigned(),wire)
        self.assertEqual(canonical(value.unsigned()),canonical(replace(value,signature='y'*128).unsigned()))

    def test_features_are_detached_and_immutable(self):
        features=['export'];value=replace(fixture(),features=features);before=canonical(value)
        features.append('new');self.assertEqual(canonical(value),before)
        self.assertEqual(value.features,('export',))
        with self.assertRaises(FrozenInstanceError):value.features=('new',)

    def test_every_field_is_required_and_extra_refused(self):
        for key in asdict(fixture()):
            value=asdict(fixture());del value[key]
            with self.subTest(key=key),self.assertRaises(Refused):Entitlement.parse(value)
        value=asdict(fixture());value['authorized']=True
        with self.assertRaises(Refused):Entitlement.parse(value)

    def test_schema_identity_tier_features_and_digest_refusal(self):
        for field,value in [('schema','v0'),('customer_id','../x'),('subscription_tier','admin'),
                            ('subscription_tier',[]),('features','export'),('features',[None]),('features',['']),
                            ('device_hash','A'*64),('signature','x'*87),('signature',None)]:
            with self.subTest(field=field,value=value),self.assertRaises(Refused):replace(fixture(),**{field:value})

    def test_time_bounds_and_bool_refusal(self):
        for field,value in [('issued_at',True),('issued_at',-1),('issued_at',2**63),
                            ('expires_at',1),('expires_at',1+365*86400+1),
                            ('grace_until',3600),('grace_until',3601+MAX_GRACE_PERIOD_SECONDS+1)]:
            with self.subTest(field=field,value=value),self.assertRaises(Refused):replace(fixture(),**{field:value})
        replace(fixture(),expires_at=1+365*86400,grace_until=1+365*86400+MAX_GRACE_PERIOD_SECONDS)

    def test_entitlement_cannot_masquerade_as_execution_grant(self):
        for value in (fixture(),asdict(fixture())):
            with self.assertRaises(Refused):assert_not_commercial_entitlement(value)
        for value in ({'schema':'vixana.commercial.grant/1'}, {'plan_digest':'a'*64}):
            with self.assertRaises(Refused):assert_not_scientific_grant(value)

    def test_negative_guards_do_not_authenticate_arbitrary_data(self):
        self.assertIsNone(assert_not_scientific_grant(fixture()))
        self.assertIsNone(assert_not_scientific_grant({}))
        self.assertIsNone(assert_not_commercial_entitlement({}))
        import vixana_commercial.entitlement_contracts as module
        self.assertFalse(hasattr(module,'EntitlementVerifier'));self.assertFalse(hasattr(module,'verify'))

    def test_bounded_wire_roundtrip_and_historical_bytes(self):
        import json
        value=replace(fixture(),features=('export','é','export'))
        self.assertEqual(value.to_bytes(),canonical(value))
        self.assertEqual(Entitlement.parse_bytes(value.to_bytes()),value)
        # JSON ordering/spacing are transport choices; feature order is identity.
        wire=json.dumps(dict(reversed(list(asdict(value).items()))),ensure_ascii=False).encode()
        self.assertEqual(Entitlement.parse_bytes(wire).to_bytes(),value.to_bytes())
        self.assertNotEqual(value.unsigned(),replace(value,features=('é','export','export')).unsigned())

    def test_duplicate_fields_and_nonfinite_values_are_refused(self):
        raw=fixture().to_bytes()
        for suffix in (b',"schema":"vixana.commercial.entitlement/1"}',
                       b',"features":["export"]}',b',"issued_at":NaN}',
                       b',"expires_at":Infinity}'):
            with self.subTest(suffix=suffix),self.assertRaises(Refused):
                Entitlement.parse_bytes(raw[:-1]+suffix)

    def test_malformed_truncated_and_non_utf8_wire_refused(self):
        for raw in (b'',b'{',fixture().to_bytes()[:-1],b'null',b'[]',b'1',
                    b'false',b'{} {}',b'\xff',fixture().to_bytes().decode().encode('utf-16'),
                    b'['*2000+b']'*2000):
            with self.subTest(length=len(raw)),self.assertRaises(Refused):Entitlement.parse_bytes(raw)
        for raw in (None,'{}',bytearray(b'{}'),memoryview(b'{}')):
            with self.subTest(kind=type(raw)),self.assertRaises(Refused):Entitlement.parse_bytes(raw)

    def test_wire_limit_is_bytes_and_applies_in_both_directions(self):
        from vixana_commercial.entitlement_contracts import ENTITLEMENT_WIRE_LIMIT as limit
        raw=fixture().to_bytes()
        self.assertEqual(Entitlement.parse_bytes(raw+b' '*(limit-len(raw))),fixture())
        with self.assertRaises(Refused):Entitlement.parse_bytes(raw+b' '*(limit-len(raw)+1))
        oversized=replace(fixture(),features=('x'*limit,))
        with self.assertRaises(Refused):oversized.to_bytes()
        # UTF-8 byte length, not decoded character length, controls intake.
        import json
        raw=json.dumps(asdict(replace(fixture(),features=('é'*(limit//2),))),ensure_ascii=False).encode()
        self.assertLess(len(raw.decode()),limit)
        with self.assertRaises(Refused):Entitlement.parse_bytes(raw)

    def test_wire_timestamp_types_are_not_coerced(self):
        for name in ('issued_at','expires_at','grace_until'):
            for invalid in (True,False,1.0,'1',None,[],{}):
                raw=asdict(fixture());raw[name]=invalid
                with self.subTest(name=name,invalid=invalid),self.assertRaises(Refused):
                    Entitlement.parse_bytes(canonical(raw))

    def test_python_subclasses_cannot_enter_the_wire_model(self):
        class Text(str): pass
        class Items(list): pass
        for name,invalid in (('schema',Text(fixture().schema)),('signature',Text('x'*88)),
                             ('features',[Text('export')]),('features',Items(['export']))):
            with self.subTest(name=name),self.assertRaises(Refused):
                replace(fixture(),**{name:invalid})
            raw=asdict(fixture());raw[name]=invalid
            with self.assertRaises(Refused):Entitlement.parse(raw)

    def test_execution_grant_and_completion_proof_are_not_entitlements(self):
        from vixana_commercial.contracts import ScopedExecutionGrantV1,AuthorityCompletionProofV1
        grant=ScopedExecutionGrantV1('commercial-qualification/1','synthetic-issuer',
            'synthetic-audience','a'*64,'synthetic-nonce',1,2,'inert','opaque')
        proof=AuthorityCompletionProofV1('commercial-qualification/1','synthetic-issuer',
            'synthetic-audience','a'*64,'synthetic-attempt','b'*64,'c'*64,'CANCELLED',2)
        for record in (grant,proof):
            for value in (record,asdict(record)):
                with self.assertRaises(Refused):assert_not_scientific_grant(value)
            with self.assertRaises(Refused):Entitlement.parse_bytes(canonical(record))
            relabeled=asdict(record);relabeled['schema']=fixture().schema
            with self.assertRaises(Refused):Entitlement.parse_bytes(canonical(relabeled))
        for schema in ('vixana.commercial.plan/1','vixana.commercial.authority_proof/1'):
            with self.assertRaises(Refused):assert_not_scientific_grant({'schema':schema})
        with self.assertRaises(Refused):ScopedExecutionGrantV1.parse(asdict(fixture()))
        with self.assertRaises(Refused):AuthorityCompletionProofV1.parse(asdict(fixture()))

    def test_spoofed_or_hybrid_entitlement_is_not_a_grant(self):
        raw=asdict(fixture())
        for field in ('plan_digest','nonce','grant_digest','receipt_digest','authorized'):
            mixed=dict(raw);mixed[field]='a'*64
            with self.subTest(field=field),self.assertRaises(Refused):Entitlement.parse_bytes(canonical(mixed))
        raw['schema']='vixana.commercial.grant/1'
        with self.assertRaises(Refused):Entitlement.parse_bytes(canonical(raw))
        class Hybrid(dict): schema=fixture().schema
        with self.assertRaises(Refused):assert_not_scientific_grant(Hybrid(plan_digest='a'*64))

    def test_fresh_import_has_no_operational_dependencies(self):
        import subprocess,sys
        code="""
import sys
from vixana_commercial.entitlement_contracts import SubscriptionEntitlementV1
actual={name for name in sys.modules if name.startswith('vixana_commercial.')}
expected={'vixana_commercial.contracts','vixana_commercial.entitlement_contracts'}
if actual != expected: raise RuntimeError(sorted(actual))
if any(name.startswith(('backend.automl.v6', 'cryptography')) for name in sys.modules):
    raise RuntimeError('operational or cryptographic dependency imported')
"""
        flags=['-O'] if sys.flags.optimize else []
        result=subprocess.run([sys.executable,*flags,'-c',code],capture_output=True,text=True,check=False)
        self.assertEqual(result.returncode,0,result.stderr)
