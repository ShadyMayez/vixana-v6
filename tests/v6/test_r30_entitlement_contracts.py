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
