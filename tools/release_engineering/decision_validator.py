"""Read-only two-stage R14 custody document validator. Never authorizes mutation."""
import copy
import datetime as dt
import grp
import hashlib
import json
import os
import pathlib
import pwd
import sys

HERE = pathlib.Path(__file__).resolve().parent
TEMPLATE = json.loads((HERE / 'OWNER_DECISION_TEMPLATE.json').read_text())
ROOT = '/var/lib/vixana'
ACTIONS = {
    'staging_root': ['create_fresh_staging'],
    'release_root': ['create_fresh_unselected_release'],
    'attestation_root': ['create_scoped_attestation'],
    'selection_path': ['read_metadata_only'],
    'runtime_output_root': ['create_separate_output'],
}
ROLES = ('builder', 'runtime', 'repository_admin', 'artifact_owner')

class Invalid(ValueError):
    pass

def need(condition, message):
    if not condition:
        raise Invalid(message)

def _shape(value, model, path=''):
    if isinstance(model, dict):
        need(type(value) is dict and set(value) == set(model), f'schema mismatch: {path or "root"}')
        return sum((_shape(value[k], v, f'{path}.{k}' if path else k) for k, v in model.items()), [])
    return [path] if value is None else []

def inspect(document):
    missing = _shape(document, TEMPLATE)
    return {'state': 'INCOMPLETE_NO_AUTHORIZATION' if missing else 'FIELDS_PRESENT_UNVERIFIED', 'missing': missing}

def digest_scope(document):
    scoped = copy.deepcopy(document)
    for key in ('owner_decision_record', 'administrator_decision_record', 'reviewer_acceptance_record'):
        scoped['scope'][key] = None
    return hashlib.sha256(json.dumps(scoped, sort_keys=True, separators=(',', ':'), ensure_ascii=False).encode()).hexdigest()

class SystemNSS:
    def user(self, name): return pwd.getpwnam(name)
    def user_by_uid(self, uid): return pwd.getpwuid(uid)
    def group(self, name): return grp.getgrnam(name)
    def group_by_gid(self, gid): return grp.getgrgid(gid)
    def groups_for(self, name, primary_gid): return set(os.getgrouplist(name, primary_gid))

def _path(value, label):
    need(type(value) is str and value.startswith(ROOT + '/') and '\x00' not in value, f'invalid {label}')
    need(str(pathlib.PurePosixPath(value)) == value and all(part not in ('.', '..') for part in value.split('/')), f'noncanonical {label}')

def _integer(value, label, minimum=0):
    need(type(value) is int and value >= minimum, f'invalid {label}')

def _person(value, label):
    need(type(value) is dict and set(value) == {'name', 'identity_reference'}, f'{label} shape invalid')
    need(all(type(v) is str and v.strip() for v in value.values()), f'{label} incomplete')

def _approval(record, role, scope_hash, verifier):
    need(type(record) is dict and set(record) == {'approver_name', 'record_reference', 'scope_sha256'}, f'{role} record shape invalid')
    need(all(type(v) is str and v.strip() for v in record.values()), f'{role} record incomplete')
    need(record['scope_sha256'] == scope_hash, f'{role} record not bound to decisions')
    # The verifier must resolve an authenticated external record and its authority.
    # Self-declared names, references and hashes are not authentication evidence.
    try:
        result = verifier.verify(record['record_reference'], role, scope_hash)
    except (KeyError, ValueError) as exc:
        raise Invalid(f'{role} authentication failed') from exc
    expected = {'principal_id', 'display_name', 'authenticated', 'authorized_roles', 'scope_sha256', 'record_reference'}
    need(type(result) is dict and set(result) == expected, f'{role} verifier result invalid')
    need(result['authenticated'] is True and type(result['authorized_roles']) is list and role in result['authorized_roles'], f'{role} authentication or authority absent')
    need(result['scope_sha256'] == scope_hash and result['record_reference'] == record['record_reference'], f'{role} verifier did not bind this record and scope')
    need(type(result['principal_id']) is str and result['principal_id'].strip(), f'{role} principal absent')
    need(type(result['display_name']) is str and result['display_name'].strip(), f'{role} verified name absent')
    need(record['approver_name'] == result['display_name'], f'{role} claimed name differs from authenticated person')
    return result

def _common(document, verifier, now):
    missing = inspect(document)['missing']
    need(not missing, 'missing decisions: ' + ', '.join(missing))
    need(verifier is not None and callable(getattr(verifier, 'verify', None)), 'trusted approval verifier required')
    need(document['schema_version'] == TEMPLATE['schema_version'], 'schema version changed')
    need(document['accepted_source'] == TEMPLATE['accepted_source'], 'accepted source changed')
    paths = document['paths']
    for key in ('staging_root', 'release_root', 'attestation_root', 'selection_path'):
        need(paths[key] == TEMPLATE['paths'][key], f'unreviewed {key}')
    _path(paths['runtime_output_root'], 'runtime output')
    for key in ('staging_root', 'release_root', 'attestation_root', 'selection_path'):
        a, b = paths['runtime_output_root'], paths[key]
        need(a != b and not a.startswith(b + '/') and not b.startswith(a + '/'), 'runtime output overlaps protected path')
    ids = document['identities']
    need(ids['repository_admin'] == TEMPLATE['identities']['repository_admin'], 'repository admin changed; separate review required')
    need(ids['artifact_owner'] == TEMPLATE['identities']['artifact_owner'], 'artifact owner changed')
    for role in ROLES:
        item = ids[role]
        need(type(item['name']) is str and item['name'].strip(), f'{role} name missing')
        _integer(item['uid'], f'{role} UID')
        if role in ('builder', 'runtime'):
            need(type(item['primary_group']) is str and item['primary_group'].strip(), f'{role} primary group missing')
            _integer(item['primary_gid'], f'{role} primary GID', 1)
    need(len({ids[r]['uid'] for r in ROLES}) == 4, 'role UID collision')
    read = ids['runtime_read_group']
    need(type(read['name']) is str and read['name'].strip(), 'runtime read group name missing')
    _integer(read['gid'], 'runtime read GID', 1)
    need(len({ids['builder']['primary_gid'], ids['runtime']['primary_gid'], read['gid'], 0}) == 4, 'planned group collision')
    need(len({ids['builder']['primary_group'], ids['runtime']['primary_group'], read['name']}) == 3, 'planned group name collision')
    scope = document['scope']
    need(type(scope['allowed_host_paths']) is dict and scope['allowed_host_paths'] == {paths[k]: v for k, v in ACTIONS.items()}, 'allowed host paths/actions differ')
    need(scope['excluded_preservation_scope'] in ('BOUNDED_ISOLATED_MATERIALIZER', 'ABSOLUTE_HISTORICAL_BYTES'), 'excluded preservation choice required')
    for role in ('authorized_administrator', 'independent_reviewer'):
        _person(scope[role], role)
    window = scope['installation_experiment_window']
    need(type(window) is dict and set(window) == {'start', 'end'}, 'bounded window required')
    try:
        start, end = (dt.datetime.fromisoformat(window[k]) for k in ('start', 'end'))
    except (TypeError, ValueError) as exc:
        raise Invalid('invalid installation window') from exc
    need(start.tzinfo is not None and end.tzinfo is not None and now.tzinfo is not None, 'timezone-aware window required')
    need(now < start < end and end - start <= dt.timedelta(hours=24), 'future bounded window required')
    scope_hash = digest_scope(document)
    approval_keys = {'owner': 'owner_decision_record', 'administrator': 'administrator_decision_record', 'reviewer': 'reviewer_acceptance_record'}
    principals = {role: _approval(scope[key], role, scope_hash, verifier) for role, key in approval_keys.items()}
    need(len({p['principal_id'] for p in principals.values()}) == 3, 'owner, administrator and reviewer must be distinct authenticated principals')
    need(len({p['display_name'].casefold() for p in principals.values()}) == 3, 'owner, administrator and reviewer names overlap')
    need(len({scope[key]['record_reference'] for key in approval_keys.values()}) == 3, 'approval records must differ')
    for role, person_key in (('administrator', 'authorized_administrator'), ('reviewer', 'independent_reviewer')):
        person = scope[person_key]
        need(person['identity_reference'] == principals[role]['principal_id'] and person['name'] == principals[role]['display_name'], f'{role} assignment differs from authenticated principal')
    return scope_hash

def _existing_user(nss, name, uid, label):
    try:
        by_name, by_number = nss.user(name), nss.user_by_uid(uid)
    except KeyError as exc:
        raise Invalid(f'{label} account absent from NSS') from exc
    need(by_name.pw_uid == uid and by_number.pw_name == name, f'{label} name/UID mismatch')
    return by_name

def _existing_group(nss, name, gid, label):
    try:
        by_name, by_number = nss.group(name), nss.group_by_gid(gid)
    except KeyError as exc:
        raise Invalid(f'{label} group absent from NSS') from exc
    need(by_name.gr_gid == gid and by_number.gr_name == name, f'{label} name/GID mismatch')

def _absent(lookup, key, label):
    try:
        lookup(key)
    except KeyError:
        return
    raise Invalid(f'{label} already allocated; fresh-account proposal required')

def validate_proposal(document, approval_verifier, nss=None, now=None):
    """Check proposed *new* allocations against current NSS absence; never create them."""
    nss, now = nss or SystemNSS(), now or dt.datetime.now(dt.timezone.utc)
    scope_hash = _common(document, approval_verifier, now)
    ids = document['identities']
    for role in ('repository_admin', 'artifact_owner'):
        item = ids[role]
        _existing_user(nss, item['name'], item['uid'], role)
    for role in ('builder', 'runtime'):
        item = ids[role]
        _absent(nss.user, item['name'], f'{role} name')
        _absent(nss.user_by_uid, item['uid'], f'{role} UID')
        _absent(nss.group, item['primary_group'], f'{role} group name')
        _absent(nss.group_by_gid, item['primary_gid'], f'{role} GID')
    read = ids['runtime_read_group']
    _absent(nss.group, read['name'], 'runtime read group name')
    _absent(nss.group_by_gid, read['gid'], 'runtime read GID')
    return {'state': 'PROPOSAL_REVIEW_ONLY', 'scope_sha256': scope_hash, 'proposed_allocations_absent': True, 'authenticated_distinct_approvals_checked': True, 'host_installation_authorized': False, 'host_policy_checked': False}

def validate_post_creation(document, approval_verifier, nss=None, now=None):
    """Check actual NSS identities after separately approved creation; no OS custody claim."""
    nss, now = nss or SystemNSS(), now or dt.datetime.now(dt.timezone.utc)
    scope_hash = _common(document, approval_verifier, now)
    ids = document['identities']
    for role in ROLES:
        item = ids[role]
        actual = _existing_user(nss, item['name'], item['uid'], role)
        if role in ('builder', 'runtime'):
            _existing_group(nss, item['primary_group'], item['primary_gid'], f'{role} primary')
            need(actual.pw_gid == item['primary_gid'], f'{role} primary GID mismatch')
    read = ids['runtime_read_group']
    _existing_group(nss, read['name'], read['gid'], 'runtime read')
    groups = {}
    for role in ('builder', 'runtime', 'repository_admin'):
        item = ids[role]
        groups[role] = set(nss.groups_for(item['name'], nss.user(item['name']).pw_gid))
        need(0 not in groups[role], f'{role} has root group')
    need(read['gid'] in groups['runtime'], 'runtime lacks read group')
    need(read['gid'] not in groups['builder'] | groups['repository_admin'], 'builder/developer has read group')
    need(ids['builder']['primary_gid'] not in groups['runtime'], 'runtime shares builder group')
    return {'state': 'POST_CREATION_NSS_VERIFIED_HOST_POLICY_PENDING', 'scope_sha256': scope_hash, 'authenticated_distinct_approvals_checked': True, 'nss_checked': True, 'acl_capability_selinux_mount_service_context_checked': False, 'os_denial_checked': False, 'host_installation_authorized': False}

if __name__ == '__main__':
    if len(sys.argv) != 2:
        raise SystemExit('usage: decision_validator.py OWNER_DECISION_TEMPLATE.json')
    doc = json.loads(pathlib.Path(sys.argv[1]).read_text())
    try:
        print(json.dumps(inspect(doc), indent=2))
        raise SystemExit(2)
    except Invalid as exc:
        print(json.dumps({'state': 'INVALID_NO_AUTHORIZATION', 'reason': str(exc)}, indent=2))
        raise SystemExit(2)
