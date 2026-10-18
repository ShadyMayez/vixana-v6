"""Run a disposable, actual-kernel read-only mount test; never a live release."""
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile


def _inventory(root):
    return {p.relative_to(root).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest()
            for p in root.rglob('*') if p.is_file()}


def run():
    if not shutil.which('bwrap'):
        return {'state': 'UNAVAILABLE', 'reason': 'Bubblewrap not installed', 'service_identity_checked': False}
    base = Path(tempfile.mkdtemp(prefix='vixana-r16-os-denial-'))
    release, output = base/'synthetic-release', base/'output'
    (release/'child').mkdir(parents=True)
    output.mkdir()
    (release/'source.py').write_text('synthetic only\n')
    (release/'selector.tmp').write_text('synthetic selector surrogate\n')
    (release/'active').write_text('synthetic old target\n')
    (release/'child'/'file').write_text('synthetic child\n')
    before = _inventory(release)
    here = Path(__file__).resolve().parent
    args = ['bwrap', '--unshare-user', '--uid', '65534', '--gid', '65534', '--unshare-net',
            '--ro-bind', '/usr', '/usr', '--ro-bind', '/lib64', '/lib64',
            '--ro-bind', '/lib', '/lib', '--dev', '/dev', '--proc', '/proc',
            '--tmpfs', '/tmp', '--ro-bind', str(release), '/release',
            '--bind', str(output), '/out', '--ro-bind', str(here), '/app',
            '/usr/bin/python3', '/app/r16_denial_child.py']
    try:
        process = subprocess.run(args, capture_output=True, text=True, timeout=30)
        if process.returncode:
            raise RuntimeError(f'Bubblewrap exit {process.returncode}: {process.stderr[-300:]}')
        result = json.loads((output/'result.json').read_text())
        if len(result['cases']) != 6 or any(x['state'] != 'OS_DENIED' for x in result['cases']):
            raise RuntimeError('unexpected write success or incomplete OS denial')
        if _inventory(release) != before or {p.name for p in output.iterdir()} != {'result.json'}:
            raise RuntimeError('synthetic fixture mutated')
        result.update({'state': 'SYNTHETIC_READ_ONLY_MOUNT_DENIAL_OBSERVED',
                       'fixture_preserved_within_test': True,
                       'service_identity_checked': False, 'service_selinux_domain_checked': False,
                       'source_ownership_separation_checked': False,
                       'context_limit': 'user namespace and read-only mount, not eventual service UID/domain'})
        shutil.rmtree(base)
        return result
    except BaseException as exc:
        raise RuntimeError(f'{exc}; fixture retained at {base}') from exc
