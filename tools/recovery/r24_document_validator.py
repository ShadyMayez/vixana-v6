#!/usr/bin/env python3
"""Document completeness only; never emits an execution permit."""
import argparse
import json
from pathlib import Path

HEAD='6aa582772b6ebd5ced7c5be66db6209d2fe493c6'
TREE='c2b014c7962b4f028b099f65b7d7dce9b27c347e'
IMAGE='sha256:ec32e9ddbd7d9ca0ec3f43d50d4b58340109d472371179f130a0107c8d6cf950'
EXPECTED_ARGV=['podman','create','--name','<APPROVED_UNIQUE_NAME>','--network','none','--read-only',
               '--cap-drop','all','--security-opt','no-new-privileges','--pids-limit','1',
               '--memory','768m','--cpus','1','--user','2102:2102','--tmpfs',
               '/tmp/r22-output:rw,size=1m,mode=1777',
               'localhost/vixana-r22-first-import@'+IMAGE,'--execute-approved-gate']

def validate(record):
    if record.get('schema')!='vixana.r24.owner-science-final-decisions/1':raise ValueError('wrong schema')
    git=record['git_cutover'];runtime=record['first_import']
    if git['expected_head']!=HEAD or git['expected_tree']!=TREE:raise ValueError('Git source identity changed')
    if runtime['image_digest']!=IMAGE:
        raise ValueError('runtime image identity changed')
    command=runtime['proposed_container_argv']
    expected=EXPECTED_ARGV.copy()
    if runtime.get('approved_unique_container_name'):
        expected[3]=runtime['approved_unique_container_name']
    if command!=expected:raise ValueError('exact container command changed')
    if runtime['proposed_start_argv']!=['podman','start','--attach','<CREATED_CONTAINER_ID>']:
        raise ValueError('exact start command changed')
    git_needed=['operator','independent_verifier','maintenance_window_start_utc','maintenance_window_end_utc',
                'frozen_private_inventory_sha256','frozen_complete_refs_sha256','independent_preflight_receipt','owner_final_change_order']
    import_needed=['operator','independent_science_reviewer','independent_science_acceptance_receipt',
                   'owner_final_execution_order','bounded_window_start_utc','bounded_window_end_utc',
                   'approved_unique_container_name','durable_external_stdout_path','durable_external_stderr_path',
                   'explicit_science_acceptance_of_observation_limits']
    missing_git=[k for k in git_needed if not git.get(k)]
    missing_import=[k for k in import_needed if not runtime.get(k)]
    if git.get('operator') and git.get('operator')==git.get('independent_verifier'):
        raise ValueError('Git operator and verifier must be distinct')
    if runtime.get('operator') and runtime.get('operator')==runtime.get('independent_science_reviewer'):
        raise ValueError('runtime operator and Science reviewer must be distinct')
    if git.get('live_transition_authorized') or runtime.get('actual_import_authorized'):
        raise ValueError('untrusted document cannot self-authorize execution')
    return {'schema':'vixana.r24.document-readiness/1','git_missing_fields':missing_git,
            'first_import_missing_fields':missing_import,
            'git_document_complete':not missing_git,'first_import_document_complete':not missing_import,
            'live_git_cutover_authorized':False,'actual_import_authorized':False,
            'reason':'External authenticated approvals and independent verification are not supplied by this validator.'}

if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('record',type=Path);a=p.parse_args()
    print(json.dumps(validate(json.loads(a.record.read_text())),indent=2,sort_keys=True))
