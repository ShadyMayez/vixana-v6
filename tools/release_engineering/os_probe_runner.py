"""Runs only the synthetic Bubblewrap/seccomp fixture and checks resulting state."""
import json
from pathlib import Path
import subprocess
import tempfile

HERE = Path(__file__).resolve().parent

def run(adversarial=False):
    with tempfile.TemporaryDirectory(prefix='r15-os-probe-') as directory:
        base = Path(directory); release = base / 'release'; output = base / 'out'
        (release / 'artifacts').mkdir(parents=True); output.mkdir()
        (release / 'source.py').write_text('synthetic source\n')
        (release / 'artifacts' / 'durable_trial_ledger.json').write_text('{}\n')
        before = {p.relative_to(release).as_posix(): p.read_bytes() for p in release.rglob('*') if p.is_file()}
        args = ['bwrap', '--unshare-user', '--uid', '65534', '--gid', '65534', '--unshare-net',
            '--ro-bind', '/usr', '/usr', '--ro-bind', '/lib64', '/lib64', '--ro-bind', '/lib', '/lib',
            '--dev', '/dev', '--proc', '/proc', '--tmpfs', '/tmp', '--ro-bind', str(release), '/release',
            '--bind', str(output), '/out', '--ro-bind', str(HERE), '/app',
            '/usr/bin/python3', '/app/os_runtime_probe.py', '--synthetic-adversarial' if adversarial else '--synthetic-fixture']
        process = subprocess.run(args, capture_output=True, text=True)
        if process.returncode:
            raise RuntimeError(f'OS probe failed: {process.returncode}: {process.stderr[-500:]}')
        result = json.loads((output / 'result.json').read_text())
        after = {p.relative_to(release).as_posix(): p.read_bytes() for p in release.rglob('*') if p.is_file()}
        if before != after:
            raise RuntimeError('synthetic release fixture changed')
        observed_outputs = set(p.name for p in output.iterdir())
        expected_outputs = {'result.json', 'package_init.sentinel', 'model_fit.sentinel', 'trial_token.sentinel'} if adversarial else {'result.json'}
        if observed_outputs != expected_outputs:
            raise RuntimeError('synthetic output inventory mismatch')
        if len(result['tests']) != 6 or any(row['outcome'] != 'OS_DENIED' for row in result['tests']):
            raise RuntimeError('OS denial incomplete')
        result['fixture_preserved'] = True
        result['output_inventory'] = sorted(observed_outputs)
        result['synthetic_side_effects_detected'] = adversarial and observed_outputs != {'result.json'}
        result['context_limit'] = 'unprivileged user namespace, not eventual systemd/SELinux service identity'
        return result

if __name__ == '__main__': print(json.dumps(run(), indent=2))
