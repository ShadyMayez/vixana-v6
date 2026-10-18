"""R16 host installation gate. No production trust adapter is bundled.

The administrator must provide an independently reviewed verifier backed by an
external authenticated approval and gate-receipt system. JSON supplied by the
installer caller is never treated as its own authorization.
"""
import datetime as dt
import copy
import os
import secrets
import socket

from tools.release_engineering import decision_validator as r14
from tools.release_engineering import release_engine as r

ACTION = 'INSTALL_FRESH_UNSELECTED_STAGE2_RELEASE'
_ISSUER = object()
MAX_LIVE_PROOF_SECONDS = 60


def _utcnow():
    return dt.datetime.now(dt.timezone.utc)


class HostInstallationPermit:
    __slots__ = ('release_id', 'release_path', 'runtime_read_gid', 'runtime_groups',
                 'selinux_label', 'scope_sha256', 'order_sha256', 'nonce', 'expires_at',
                 '_issuer', '_document', '_change_order', '_verifier', '_nss', '_state')

    def __init__(self, issuer, checked, nonce, document, change_order, verifier, nss):
        r.need(issuer is _ISSUER, 'permit cannot be self-issued')
        self._issuer = issuer
        self.release_id = checked['release_id']
        self.release_path = checked['release_path']
        self.runtime_read_gid = checked['runtime_read_gid']
        self.runtime_groups = frozenset(checked['runtime_groups'])
        self.selinux_label = checked['selinux_label']
        self.scope_sha256 = checked['scope_sha256']
        self.order_sha256 = checked['order_sha256']
        self.nonce = nonce
        self.expires_at = checked['expires_at']
        self._document = copy.deepcopy(document)
        self._change_order = copy.deepcopy(change_order)
        self._verifier = verifier
        self._nss = nss
        self._state = 'ISSUED'

    @property
    def active(self):
        return self._state == 'ACTIVE'

    def _refresh(self, phase):
        now = _utcnow()
        r.need(now < self.expires_at, 'permit proof expired')
        checked = _check_installation(self._document, self._change_order, self._verifier,
                                      self._nss, now, self.nonce, phase)
        for field in ('release_id', 'release_path', 'runtime_read_gid', 'selinux_label',
                      'scope_sha256', 'order_sha256'):
            r.need(checked[field] == getattr(self, field), f'permit {field} changed')
        r.need(frozenset(checked['runtime_groups']) == self.runtime_groups,
               'permit runtime groups changed')
        self.expires_at = checked['expires_at']

    def begin(self):
        r.need(self._state == 'ISSUED', 'permit already consumed')
        self._refresh('START')
        self._state = 'ACTIVE'

    def revalidate(self):
        r.need(self._state == 'ACTIVE', 'permit not active')
        self._refresh('CONTINUE')

    def finish(self):
        r.need(self._state == 'ACTIVE', 'permit not active')
        self._state = 'SPENT'


def _current_nss(document, nss):
    ids = document['identities']
    mapping = {}
    for role in ('builder', 'runtime', 'repository_admin', 'artifact_owner'):
        item = ids[role]
        user = r14._existing_user(nss, item['name'], item['uid'], role)
        mapping[role] = {'name': user.pw_name, 'uid': user.pw_uid, 'primary_gid': user.pw_gid}
        if role in ('builder', 'runtime'):
            r14._existing_group(nss, item['primary_group'], item['primary_gid'], role)
            r14.need(user.pw_gid == item['primary_gid'], f'{role} primary group drift')
    read = ids['runtime_read_group']
    r14._existing_group(nss, read['name'], read['gid'], 'runtime read')
    mapping['runtime_read_group'] = {'name': read['name'], 'gid': read['gid']}
    groups = {}
    for role in ('builder', 'runtime', 'repository_admin'):
        item = ids[role]
        groups[role] = set(nss.groups_for(item['name'], nss.user(item['name']).pw_gid))
        mapping[role]['supplementary_gids'] = sorted(groups[role])
        r14.need(0 not in groups[role], f'{role} has root group')
    r14.need(read['gid'] in groups['runtime'], 'runtime lacks read group')
    r14.need(read['gid'] not in groups['builder'] | groups['repository_admin'], 'builder/developer shares read group')
    r14.need(ids['builder']['primary_gid'] not in groups['runtime'], 'runtime shares builder group')
    return r.sha_json(mapping)


def _check_installation(document, change_order, approval_verifier, nss, now, nonce, phase):
    """Authenticate the complete current decision and a fresh external proof."""
    r.need(getattr(approval_verifier, 'production_trust_anchor', False) is True,
           'production approval verifier unavailable')
    r.need(callable(getattr(approval_verifier, 'verify', None)) and
           callable(getattr(approval_verifier, 'verify_gate_receipt', None)) and
           callable(getattr(approval_verifier, 'verify_installation_order', None)) and
           callable(getattr(approval_verifier, 'verify_live_installation', None)),
           'approval verifier interface incomplete')
    r14.need(now.tzinfo is not None, 'timezone-aware current time required')
    window = document['scope']['installation_experiment_window']
    start = dt.datetime.fromisoformat(window['start'])
    end = dt.datetime.fromisoformat(window['end'])
    r14.need(start <= now < end, 'outside approved maintenance window')
    # R14's document validator is a *proposal-time* gate; it requires now <
    # start. Validate the immutable decision at its pre-window boundary, then
    # independently require the present time to be inside the window.
    scope_hash = r14._common(document, approval_verifier, start - dt.timedelta(microseconds=1))
    current_nss_sha256 = _current_nss(document, nss)
    r14.need(type(change_order) is dict and set(change_order) == {
        'action', 'release_id', 'release_path', 'scope_sha256', 'post_creation_receipt_ref',
        'administrator_principal_id', 'reviewer_principal_id', 'selinux_label',
        'read_only_source_channel', 'approved_host_paths', 'failure_policy'},
        'change-order schema mismatch')
    release_id = document['accepted_source']['commit'] + '-' + document['accepted_source']['merged_tree']
    release_path = '/var/lib/vixana/releases/' + release_id
    r14.need(change_order['action'] == ACTION and change_order['release_id'] == release_id and
             change_order['release_path'] == release_path and change_order['scope_sha256'] == scope_hash,
             'change order not bound to accepted release and decision')
    r14.need(change_order['approved_host_paths'] == document['scope']['allowed_host_paths'],
             'host path/action allowlist changed')
    r14.need(change_order['failure_policy'] == 'QUARANTINE_NO_AUTO_CLEANUP', 'failure policy changed')
    r14.need(type(change_order['selinux_label']) is str and change_order['selinux_label'] and
             '\x00' not in change_order['selinux_label'], 'reviewed SELinux label missing')
    r14.need(type(change_order['read_only_source_channel']) is str and
             change_order['read_only_source_channel'].strip(), 'source object channel missing')
    order_proof = approval_verifier.verify_installation_order(change_order)
    r14.need(type(order_proof) is dict and set(order_proof) == {
        'authenticated', 'action', 'scope_sha256', 'release_path', 'administrator_principal_id',
        'reviewer_principal_id', 'host_identity', 'approved_window_start', 'approved_window_end'},
        'external change-order proof invalid')
    r14.need(order_proof['authenticated'] is True and order_proof['action'] == ACTION and
             order_proof['scope_sha256'] == scope_hash and order_proof['release_path'] == release_path and
             order_proof['host_identity'] == socket.getfqdn() and
             order_proof['approved_window_start'] == window['start'] and
             order_proof['approved_window_end'] == window['end'], 'external change order does not bind this host/window')
    owner = approval_verifier.verify(document['scope']['owner_decision_record']['record_reference'], 'owner', scope_hash)
    admin = approval_verifier.verify(document['scope']['administrator_decision_record']['record_reference'], 'administrator', scope_hash)
    reviewer = approval_verifier.verify(document['scope']['reviewer_acceptance_record']['record_reference'], 'reviewer', scope_hash)
    r14.need(len({p['principal_id'] for p in (owner, admin, reviewer)}) == 3, 'approver independence lost')
    r14.need(change_order['administrator_principal_id'] == order_proof['administrator_principal_id'] == admin['principal_id'] and
             change_order['reviewer_principal_id'] == order_proof['reviewer_principal_id'] == reviewer['principal_id'],
             'change order approver mismatch')
    receipt = approval_verifier.verify_gate_receipt(change_order['post_creation_receipt_ref'])
    r14.need(type(receipt) is dict and set(receipt) == {
        'authenticated', 'state', 'scope_sha256', 'host_identity', 'checked_at', 'nss_mapping_sha256'},
        'post-creation receipt shape invalid')
    checked_at = dt.datetime.fromisoformat(receipt['checked_at'])
    r14.need(receipt['authenticated'] is True and
             receipt['state'] == 'POST_CREATION_NSS_VERIFIED_HOST_POLICY_PENDING' and
             receipt['scope_sha256'] == scope_hash and receipt['host_identity'] == socket.getfqdn() and
             checked_at.tzinfo is not None and checked_at < start and
             receipt['nss_mapping_sha256'] == current_nss_sha256,
             'post-creation receipt not authenticated or not pre-window')
    order_sha256 = r.sha_json(change_order)
    live = approval_verifier.verify_live_installation(order_sha256, nonce, phase)
    r14.need(type(live) is dict and set(live) == {
        'authenticated', 'revoked', 'scope_sha256', 'order_sha256', 'host_identity',
        'nonce', 'phase', 'checked_at', 'valid_until'}, 'live approval proof shape invalid')
    checked_at = dt.datetime.fromisoformat(live['checked_at'])
    expires_at = dt.datetime.fromisoformat(live['valid_until'])
    r14.need(live['authenticated'] is True and live['revoked'] is False and
             live['scope_sha256'] == scope_hash and live['order_sha256'] == order_sha256 and
             live['host_identity'] == socket.getfqdn() and live['nonce'] == nonce and
             live['phase'] == phase and checked_at.tzinfo is not None and
             expires_at.tzinfo is not None and start <= checked_at < end and
             abs(now - checked_at) <= dt.timedelta(seconds=5) and
             now < expires_at <= min(end, now + dt.timedelta(seconds=MAX_LIVE_PROOF_SECONDS)),
             'approval expired, revoked, stale or not bound to this invocation')
    r14.need(os.geteuid() == 0, 'administrator root context required')
    runtime = document['identities']['runtime']
    runtime_groups = nss.groups_for(runtime['name'], runtime['primary_gid'])
    return {'release_id': release_id, 'release_path': release_path,
            'runtime_read_gid': document['identities']['runtime_read_group']['gid'],
            'runtime_groups': runtime_groups, 'selinux_label': change_order['selinux_label'],
            'scope_sha256': scope_hash, 'order_sha256': order_sha256,
            'expires_at': expires_at}


def authorize_installation(document, change_order, approval_verifier, *, nss=None):
    """Issue a single-use short-lived permit from a current external proof."""
    nss = nss or r14.SystemNSS()
    nonce = secrets.token_hex(16)
    checked = _check_installation(document, change_order, approval_verifier,
                                  nss, _utcnow(), nonce, 'ISSUE')
    return HostInstallationPermit(_ISSUER, checked, nonce, document, change_order,
                                  approval_verifier, nss)
