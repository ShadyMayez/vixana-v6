"""Document-only account allocation gate. Never invokes useradd/groupadd."""
import datetime as dt
import socket

from tools.release_engineering import decision_validator as r14
from tools.release_engineering import release_engine as r

ACTION = 'ALLOCATE_STAGE2_ACCOUNTS_AND_GROUPS_ONLY'


def review(decision, order, verifier, *, nss=None, now=None):
    r.need(getattr(verifier, 'production_trust_anchor', False) is True and
           callable(getattr(verifier, 'verify_account_order', None)),
           'trusted account-order verifier unavailable')
    now = now or dt.datetime.now(dt.timezone.utc)
    r14.need(now.tzinfo is not None, 'timezone-aware clock required')
    proposal = r14.validate_proposal(decision, verifier, nss=nss, now=now)
    r14.need(type(order) is dict and set(order) == {
        'action','scope_sha256','host_identity','accounts_and_groups',
        'administrator_principal_id','reviewer_principal_id','start','end','failure_policy'},
        'account change-order shape invalid')
    r14.need(order['action'] == ACTION and order['scope_sha256'] == proposal['scope_sha256'] and
             order['host_identity'] == socket.getfqdn(), 'account order scope or host mismatch')
    r14.need(order['accounts_and_groups'] == {
        'builder':decision['identities']['builder'], 'runtime':decision['identities']['runtime'],
        'runtime_read_group':decision['identities']['runtime_read_group']},
        'account allocation differs from approved decision')
    r14.need(order['failure_policy'] == 'STOP_ON_COLLISION_NO_AUTO_CLEANUP', 'account recovery changed')
    start, end = dt.datetime.fromisoformat(order['start']), dt.datetime.fromisoformat(order['end'])
    install_start = dt.datetime.fromisoformat(decision['scope']['installation_experiment_window']['start'])
    r14.need(start.tzinfo is not None and end.tzinfo is not None and now < start < end <= install_start and
             end-start <= dt.timedelta(hours=24), 'account window invalid')
    admin = verifier.verify(decision['scope']['administrator_decision_record']['record_reference'],
                            'administrator',proposal['scope_sha256'])
    reviewer = verifier.verify(decision['scope']['reviewer_acceptance_record']['record_reference'],
                               'reviewer',proposal['scope_sha256'])
    r14.need(order['administrator_principal_id'] == admin['principal_id'] and
             order['reviewer_principal_id'] == reviewer['principal_id'], 'account order principal mismatch')
    proof = verifier.verify_account_order(order)
    r14.need(type(proof) is dict and set(proof) == {
        'authenticated','action','scope_sha256','host_identity',
        'administrator_principal_id','reviewer_principal_id','start','end'},
        'external account-order proof invalid')
    r14.need(proof['authenticated'] is True and all(proof[key] == order[key] for key in (
        'action','scope_sha256','host_identity','administrator_principal_id',
        'reviewer_principal_id','start','end')), 'external account order not bound')
    return {'state':'ACCOUNT_ALLOCATION_CHANGE_ORDER_REVIEW_ONLY',
            'scope_sha256':proposal['scope_sha256'], 'nss_absence_checked':True,
            'host_mutation_performed':False, 'installation_authorized':False}
