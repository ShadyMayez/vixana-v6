"""R14 documentary approval workflow, synthetic NSS and verifier only.
"""
"""Synthetic approval/NSS fixtures; they do not create accounts or authenticate people."""
import copy
import datetime as dt
import unittest
from types import SimpleNamespace
from tools.release_engineering import decision_validator as d

NOW = dt.datetime(2026, 10, 17, tzinfo=dt.timezone.utc)

class FakeNSS:
    def __init__(self, installed=False):
        self.users = {'root': (0, 0), 'shady': (1000, 1000)}
        self.groups = {'root': 0, 'shady': 1000}
        self.memberships = {'shady': {1000}}
        if installed:
            self.users.update({'vixana-builder-r14': (2001, 2001), 'vixana-runtime-r14': (2002, 2002)})
            self.groups.update({'vixana-builder-r14': 2001, 'vixana-runtime-r14': 2002, 'vixana-release-read-r14': 2003})
            self.memberships.update({'vixana-builder-r14': {2001}, 'vixana-runtime-r14': {2002, 2003}})
    def user(self, name):
        uid, gid = self.users[name]
        return SimpleNamespace(pw_name=name, pw_uid=uid, pw_gid=gid)
    def user_by_uid(self, uid):
        name = next((name for name, pair in self.users.items() if pair[0] == uid), None)
        if name is None: raise KeyError(uid)
        return self.user(name)
    def group(self, name):
        return SimpleNamespace(gr_name=name, gr_gid=self.groups[name])
    def group_by_gid(self, gid):
        name = next((name for name, number in self.groups.items() if number == gid), None)
        if name is None: raise KeyError(gid)
        return self.group(name)
    def groups_for(self, name, primary_gid): return self.memberships[name]

class FakeVerifier:
    def __init__(self):
        self.people = {'owner-record': ('owner-id', 'Synthetic Owner', 'owner'), 'admin-record': ('admin-id', 'Synthetic Admin', 'administrator'), 'reviewer-record': ('reviewer-id', 'Synthetic Reviewer', 'reviewer')}
    def verify(self, reference, role, scope_hash):
        principal, name, permitted_role = self.people[reference]
        return {'principal_id': principal, 'display_name': name, 'authenticated': True, 'authorized_roles': [permitted_role], 'scope_sha256': scope_hash, 'record_reference': reference}

def proposed():
    p = copy.deepcopy(d.TEMPLATE)
    p['paths']['runtime_output_root'] = '/var/lib/vixana/runtime-output'
    ids = p['identities']
    ids['builder'] = {'name': 'vixana-builder-r14', 'uid': 2001, 'primary_group': 'vixana-builder-r14', 'primary_gid': 2001}
    ids['runtime'] = {'name': 'vixana-runtime-r14', 'uid': 2002, 'primary_group': 'vixana-runtime-r14', 'primary_gid': 2002}
    ids['runtime_read_group'] = {'name': 'vixana-release-read-r14', 'gid': 2003}
    s = p['scope']
    s['allowed_host_paths'] = {p['paths'][k]: copy.deepcopy(v) for k, v in d.ACTIONS.items()}
    s['excluded_preservation_scope'] = 'BOUNDED_ISOLATED_MATERIALIZER'
    s['installation_experiment_window'] = {'start': '2026-10-18T12:00:00+03:00', 'end': '2026-10-18T13:00:00+03:00'}
    s['authorized_administrator'] = {'name': 'Synthetic Admin', 'identity_reference': 'admin-id'}
    s['independent_reviewer'] = {'name': 'Synthetic Reviewer', 'identity_reference': 'reviewer-id'}
    bind(p)
    return p

def bind(p):
    s = p['scope']
    h = d.digest_scope(p)
    for role, key, name in (('owner', 'owner_decision_record', 'Synthetic Owner'), ('admin', 'administrator_decision_record', 'Synthetic Admin'), ('reviewer', 'reviewer_acceptance_record', 'Synthetic Reviewer')):
        s[key] = {'approver_name': name, 'record_reference': role + '-record', 'scope_sha256': h}

class WorkflowTests(unittest.TestCase):
    def reject(self, p, gate='proposal', nss=None, verifier=None):
        func = d.validate_proposal if gate == 'proposal' else d.validate_post_creation
        with self.assertRaises(d.Invalid): func(p, verifier if verifier is not None else FakeVerifier(), nss or FakeNSS(gate == 'post'), NOW)
    def test_blank_template_incomplete(self):
        self.assertEqual(d.inspect(d.TEMPLATE)['state'], 'INCOMPLETE_NO_AUTHORIZATION')
        self.assertIn('scope.reviewer_acceptance_record', d.inspect(d.TEMPLATE)['missing'])
        self.reject(d.TEMPLATE)
    def test_proposal_accepts_absent_planned_accounts_only_for_review(self):
        r = d.validate_proposal(proposed(), FakeVerifier(), FakeNSS(), NOW)
        self.assertEqual(r['state'], 'PROPOSAL_REVIEW_ONLY')
        self.assertFalse(r['host_installation_authorized'])
    def test_post_creation_accepts_realized_nss_only_for_review(self):
        r = d.validate_post_creation(proposed(), FakeVerifier(), FakeNSS(True), NOW)
        self.assertEqual(r['state'], 'POST_CREATION_NSS_VERIFIED_HOST_POLICY_PENDING')
        self.assertFalse(r['acl_capability_selinux_mount_service_context_checked'])
    def test_pre_rejects_existing_accounts(self): self.reject(proposed(), nss=FakeNSS(True))
    def test_post_rejects_absent_accounts(self): self.reject(proposed(), gate='post', nss=FakeNSS())
    def test_pre_rejects_occupied_uid(self):
        n = FakeNSS(); n.users['other'] = (2001, 4000); self.reject(proposed(), nss=n)
    def test_pre_rejects_occupied_gid(self):
        n = FakeNSS(); n.groups['other'] = 2003; self.reject(proposed(), nss=n)
    def test_pre_rejects_occupied_name(self):
        n = FakeNSS(); n.users['vixana-builder-r14'] = (3999, 3999); self.reject(proposed(), nss=n)
    def test_post_rejects_uid_mismatch(self):
        n = FakeNSS(True); n.users['vixana-builder-r14'] = (3999, 2001); self.reject(proposed(), gate='post', nss=n)
    def test_post_rejects_group_mismatch(self):
        n = FakeNSS(True); n.groups['vixana-release-read-r14'] = 3999; self.reject(proposed(), gate='post', nss=n)
    def test_post_rejects_missing_runtime_membership(self):
        n = FakeNSS(True); n.memberships['vixana-runtime-r14'] = {2002}; self.reject(proposed(), gate='post', nss=n)
    def test_post_rejects_developer_read_membership(self):
        n = FakeNSS(True); n.memberships['shady'] = {1000, 2003}; self.reject(proposed(), gate='post', nss=n)
    def test_post_rejects_root_group_membership(self):
        n = FakeNSS(True); n.memberships['vixana-runtime-r14'] = {0, 2002, 2003}; self.reject(proposed(), gate='post', nss=n)
    def test_same_owner_and_administrator_principal_rejected(self):
        v = FakeVerifier(); v.people['admin-record'] = ('owner-id', 'Synthetic Admin', 'administrator')
        self.reject(proposed(), verifier=v)
    def test_same_administrator_and_reviewer_principal_rejected(self):
        v = FakeVerifier(); v.people['reviewer-record'] = ('admin-id', 'Synthetic Reviewer', 'reviewer')
        self.reject(proposed(), verifier=v)
    def test_same_named_owner_and_admin_rejected(self):
        p = proposed(); p['scope']['owner_decision_record']['approver_name'] = 'Synthetic Admin'
        v = FakeVerifier(); v.people['owner-record'] = ('owner-id', 'Synthetic Admin', 'owner')
        self.reject(p, verifier=v)
    def test_same_named_admin_and_reviewer_rejected(self):
        p = proposed(); p['scope']['independent_reviewer']['name'] = 'Synthetic Admin'; bind(p)
        p['scope']['reviewer_acceptance_record']['approver_name'] = 'Synthetic Admin'
        v = FakeVerifier(); v.people['reviewer-record'] = ('reviewer-id', 'Synthetic Admin', 'reviewer')
        self.reject(p, verifier=v)
    def test_fake_distinct_references_cannot_override_canonical_id(self):
        p = proposed(); p['scope']['independent_reviewer']['identity_reference'] = 'forged-other-id'; bind(p)
        self.reject(p)
    def test_missing_verifier_rejected(self):
        with self.assertRaises(d.Invalid): d.validate_proposal(proposed(), None, FakeNSS(), NOW)
    def test_unverified_approval_rejected(self):
        v = FakeVerifier(); v.people['owner-record'] = ('owner-id', 'Synthetic Owner', 'administrator')
        self.reject(proposed(), verifier=v)
    def test_unauthenticated_approval_rejected(self):
        class Unauthenticated(FakeVerifier):
            def verify(self, reference, role, scope_hash):
                result = super().verify(reference, role, scope_hash)
                result['authenticated'] = False
                return result
        self.reject(proposed(), verifier=Unauthenticated())
    def test_verifier_scope_mismatch_rejected(self):
        class WrongScope(FakeVerifier):
            def verify(self, reference, role, scope_hash):
                result = super().verify(reference, role, scope_hash)
                result['scope_sha256'] = '0' * 64
                return result
        self.reject(proposed(), verifier=WrongScope())
    def test_missing_reviewer_record_rejected(self):
        p = proposed(); p['scope']['reviewer_acceptance_record'] = None; self.reject(p)
    def test_tampered_scope_digest_rejected(self):
        p = proposed(); p['scope']['excluded_preservation_scope'] = 'ABSOLUTE_HISTORICAL_BYTES'; self.reject(p)
    def test_root_read_gid_rejected(self):
        p = proposed(); p['identities']['runtime_read_group']['gid'] = 0; self.reject(p)
    def test_planned_uid_collision_rejected(self):
        p = proposed(); p['identities']['runtime']['uid'] = 2001; self.reject(p)
    def test_repository_admin_changed_rejected(self):
        p = proposed(); p['identities']['repository_admin']['uid'] = 2999; self.reject(p)
    def test_selector_write_scope_rejected(self):
        p = proposed(); p['scope']['allowed_host_paths'][p['paths']['selection_path']] = ['replace_selector']; self.reject(p)
    def test_approval_record_reuse_rejected(self):
        p = proposed(); p['scope']['administrator_decision_record']['record_reference'] = 'owner-record'; self.reject(p)
    def test_unbounded_window_rejected(self):
        p = proposed(); p['scope']['installation_experiment_window']['end'] = '2026-10-20T13:00:00+03:00'; self.reject(p)
    def test_extra_field_rejected(self):
        p = proposed(); p['extra'] = True; self.reject(p)

if __name__ == '__main__': unittest.main()
