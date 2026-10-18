#!/usr/bin/env python3
"""Run the R30 deep-recovery tests from committed source without historical inputs.

Requires Linux Bubblewrap, Git, Python/pytest, NumPy and RFC 8785. Dependencies
are supplied explicitly; this is not a complete application rebuild test.
"""
import argparse
import hashlib
import io
import json
from pathlib import Path
import subprocess
import tarfile

TESTS = ['tests/v6/test_r30_' + name + '.py' for name in
         ('source_channel', 'commercial_diagnostics', 'metric_regressions', 'r24_documentary')]
PATHS = [*TESTS, 'pytest.ini', 'tools/release_engineering',
         'tools/recovery/r24_document_validator.py', 'tools/recovery/r24_reference.py',
         'vixana_commercial', 'tests/v6/__init__.py',
         'tests/v6/test_r30_release_engineering.py', 'tests/v6/fixtures/r30',
         'deploy/stage2/rehearse_untracked_transition.py',
         'backend/__init__.py', 'backend/automl/__init__.py',
         *['backend/automl/v6/' + name + '.py' for name in
           ('__init__', 'authorization', 'canonical', 'contracts', 'lineage',
            'metric_registry', 'policies', 'metric_contract')]]


CAPABILITY_TESTS = ['tests/v6/test_r30_' + name + '.py' for name in
                    ('broker_plan', 'entitlement_contracts', 'artifact_custody', 'controller_source_contracts', 'artifact_semantics')]
CAPABILITY_PATHS = [*PATHS, *CAPABILITY_TESTS, 'tools/recovery/ast_import_boundary.py',
                    'tools/recovery/controller_qualification.py',
                    *['backend/automl/v6/' + name + '.py' for name in
                      ('bounded_improvement_controller', 'deterministic_coordinator', 'empirical_evidence', 'trial_authority', 'prediction_contracts')]]


SUBSYSTEM_TESTS = ['tests/v6/test_r30_' + name + '.py' for name in
                   ('stage2_protocol', 'stage2_evidence', 'historical_replay', 'entitlement_contracts')]
SUBSYSTEM_PATHS = [*CAPABILITY_PATHS, *SUBSYSTEM_TESTS, 'tools/recovery/historical_replay.py']


def verify(repo, output, dependencies, *, suite='deep'):
    if suite not in ('deep', 'capability', 'subsystem'):
        raise ValueError('unknown source-export suite')
    tests, paths = {'deep': (TESTS, PATHS), 'capability': (CAPABILITY_TESTS, CAPABILITY_PATHS),
                    'subsystem': (SUBSYSTEM_TESTS, SUBSYSTEM_PATHS)}[suite]
    repo, output, dependencies = repo.resolve(), output.absolute(), dependencies.resolve()
    if not output.resolve().is_relative_to(repo / 'artifacts/r30'):
        raise ValueError('output must be in repository-owned artifacts/r30')
    if output.exists():
        raise FileExistsError(output)
    head = subprocess.check_output(['git', '-C', str(repo), 'rev-parse', 'HEAD'], text=True).strip()
    tree = subprocess.check_output(['git', '-C', str(repo), 'rev-parse', 'HEAD^{tree}'], text=True).strip()
    archive = subprocess.check_output(['git', '-C', str(repo), 'archive', head, '--', *paths])
    output.mkdir(parents=True)
    source = output / 'source'; source.mkdir()
    results = output / 'results'; results.mkdir()
    with tarfile.open(fileobj=io.BytesIO(archive)) as stream:
        members = stream.getmembers()
        if any(not (member.isfile() or member.isdir()) for member in members):
            raise ValueError('export contains a nonregular source entry')
        stream.extractall(source, filter='data')
    files = {str(p.relative_to(source)): hashlib.sha256(p.read_bytes()).hexdigest()
             for p in sorted(source.rglob('*')) if p.is_file()}
    receipt = dict(schema='vixana.r30.deep-source-export/1', commit=head, tree=tree,
                   suite=suite, files=files, dependencies_mount=str(dependencies), results={})
    base = ['bwrap', '--unshare-net', '--ro-bind', '/usr', '/usr',
            '--ro-bind', '/lib', '/lib', '--ro-bind', '/lib64', '/lib64',
            '--ro-bind', str(dependencies), '/deps', '--ro-bind', str(source), '/source',
            '--bind', str(results), '/results', '--tmpfs', '/tmp', '--dev', '/dev', '--proc', '/proc',
            '--setenv', 'HOME', '/tmp', '--setenv', 'PYTHONPATH', '/deps:/source',
            '--setenv', 'PYTEST_DISABLE_PLUGIN_AUTOLOAD', '1', '--chdir', '/source']
    probe = '''
from pathlib import Path
if Path('/home/shady/.codex').exists() or Path('/home/shady/Vixana-V6-automl').exists():
    raise RuntimeError('historical inputs or original checkout visible')
try:
    Path('/source/write-probe').write_text('refused')
except OSError as exc:
    import errno
    if exc.errno != errno.EROFS: raise
else:
    raise RuntimeError('source export is writable')
print('source read-only; historical inputs and original checkout absent')
'''
    subprocess.run(base + ['/usr/bin/python', '-c', probe], check=True)
    for mode, flags in [('normal', []), ('optimized', ['-O'])]:
        command = base + ['/usr/bin/python', *flags, '-m', 'pytest', '-q',
                          '-p', 'no:cacheprovider', *tests, '--junitxml=/results/' + mode + '.xml']
        with (results / (mode + '.log')).open('wb') as log:
            result = subprocess.run(command, stdout=log, stderr=subprocess.STDOUT)
        receipt['results'][mode] = {'returncode': result.returncode,
                                   'command': command}
        (output/'receipt.json').write_text(json.dumps(receipt, indent=2)+'\n')
        if result.returncode:
            raise RuntimeError(mode + ' export tests failed; see retained log')
    print(json.dumps({'commit': head, 'exported_files': len(files), 'results':
                      {key: value['returncode'] for key, value in receipt['results'].items()}}))


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--repo', type=Path, default=Path(__file__).resolve().parents[2])
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--dependencies', type=Path, required=True)
    parser.add_argument('--suite', choices=('deep','capability','subsystem'), default='deep')
    args = parser.parse_args()
    verify(args.repo, args.output, args.dependencies, suite=args.suite)
