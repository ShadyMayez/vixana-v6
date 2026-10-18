#!/usr/bin/env python3
"""Build the exact, non-authorizing R31 Gate 1 Science review packet."""
from __future__ import annotations
import argparse
import hashlib
import json
from pathlib import Path

from tools.recovery.controller_sandbox import (
    verify_committed_launcher, verify_package, verify_qualification,
)

PACKAGE = Path('artifacts/r31/controller-qualification/final-52da078')
RUNTIME = Path('artifacts/r31/ubuntu-controller-runtime-final/R31_RUNTIME_MANIFEST.json')
ZIP = Path('artifacts/r31/VIXANA_R31_CONTROLLER_QUALIFICATION_PARTIAL_FINAL_20261018.zip')
OUTPUT = Path('docs/engineering/recovery/R31_GATE1_SCIENCE_PACKET.json')


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def build(repo: Path):
    repo = repo.resolve()
    package = repo / PACKAGE
    proposal, digest = verify_package(package)
    qualification = verify_qualification(package, digest)
    verify_committed_launcher(repo, proposal)
    if digest != '1812670127b8f4ca09cde74e54fa9694792f29f2549107394aebb95e9d6aca32':
        raise ValueError('reviewed corrected proposal changed')
    if (repo/'artifacts/r31/gate1-reservations'/(digest+'.json')).exists():
        raise ValueError('Gate 1 attempt state changed')
    runtime_raw = (repo / RUNTIME).read_bytes()
    runtime = json.loads(runtime_raw)
    dependency_prefix = 'opt/vixana/venv/lib/python3.12/site-packages/'
    dependencies = {name:item['sha256'] for name,item in runtime['files'].items()
                    if name.startswith(dependency_prefix) and item['type']=='file'}
    if not dependencies or any('/rfc8785' not in name for name in dependencies):
        raise ValueError('unexpected third-party runtime content')
    attempts = []
    for receipt in qualification['attempts']:
        mode = receipt['mode']
        name = mode + ('-optimized' if receipt['optimized'] else '-normal')
        directory = package/'attempts'/name
        attempts.append({
            'name':name,
            'receipt_sha256':sha((directory/'receipt.json').read_bytes()),
            'stdout_sha256':receipt['stdout_sha256'],
            'stderr_sha256':receipt['stderr_sha256'],
            'passed':receipt['passed'],
            'returncode':receipt['returncode'],
            'termination':receipt['termination'],
            'actual_controller_import':receipt['actual_controller_import'],
        })
    kernel = json.loads((package/'attempts/kernel-normal/stdout.log').read_text().splitlines()[-1])
    if kernel.get('status')!='PASS' or kernel.get('engine_modules')!=[]:
        raise ValueError('kernel observation mismatch')
    zip_raw = (repo / ZIP).read_bytes()
    return {
        'schema':'vixana.r31.gate1-science-review-packet/1',
        'decision_state':'PENDING_INDEPENDENT_SCIENCE_AND_OWNER',
        'superseded_proposal_sha256':'f724bb6428f0d5bce86444fa29b2778c89795a9748658618cab1d3e29908bcc2',
        'current_proposal_sha256':digest,
        'proposal_path':PACKAGE.as_posix()+'/proposal.json',
        'source_commit':proposal['source_commit'],
        'source_tree':proposal['source_tree'],
        'source_files':proposal['source_files'],
        'allowed_v6_modules':proposal['allowed_v6_modules'],
        'launcher_files':proposal['launcher_files'],
        'bubblewrap_sha256':proposal['bubblewrap_sha256'],
        'interpreter':proposal['interpreter'],
        'interpreter_sha256':proposal['interpreter_sha256'],
        'ubuntu_release':'24.04.5',
        'python_version':'3.12.3',
        'runtime_oci_sha256':proposal['runtime_oci_sha256'],
        'runtime_wheelhouse_sha256':runtime['wheelhouse_sha256'],
        'runtime_manifest_sha256':sha(runtime_raw),
        'runtime_member_count':len(runtime['files']),
        'third_party_file_sha256':dependencies,
        'limits':proposal['limits'],
        'isolation':{
            'mounts':'read-only runtime root, exact read-only source and launcher; no host repository, historical archives, keys, data or ledger mounts',
            'namespaces':['network','pid','ipc','uts','user'],
            'capabilities':'all dropped',
            'syscalls':'post-initialization x86_64 seccomp deny rules for network/process/namespace/writable opens',
            'python_guards':'exact V6 import allowlist, third-party allowlist, open/process/network audit hook',
            'limitations':'direct denial probes are not a complete native syscall trace; Python audit is supplemental',
        },
        'synthetic_qualification_sha256':sha((package/'qualification.json').read_bytes()),
        'synthetic_attempts':attempts,
        'observed_kernel_denials':kernel['kernel_denials'],
        'evidence_zip':ZIP.as_posix(),
        'evidence_zip_sha256':sha(zip_raw),
        'execution_scope':'one fresh-process import of backend.automl.v6.bounded_improvement_controller only',
        'prohibited_operations':['controller construction','controller method calls','coordinator/modeling imports',
            'authority proxy attribute access','token issue or verification','fit','worker/service/child launch',
            'real dataset/key/ledger access','filesystem writes from child','network access','R25 canonical-container execution'],
        'gate1_executed':False,
        'gate2_executed':False,
        'gate3_executed':False,
        'science_decision':None,
        'owner_decision':None,
    }


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--repo',type=Path,default=Path(__file__).resolve().parents[2])
    parser.add_argument('--output',type=Path,default=OUTPUT)
    parser.add_argument('--check',action='store_true')
    args=parser.parse_args()
    raw=(json.dumps(build(args.repo),sort_keys=True,indent=2)+'\n').encode()
    path=args.repo/args.output
    if args.check:
        if path.read_bytes()!=raw:raise ValueError('packet drift')
    else:
        path.write_bytes(raw)
    print(json.dumps({'path':str(path),'sha256':sha(raw),'checked':args.check}))


if __name__=='__main__':main()
