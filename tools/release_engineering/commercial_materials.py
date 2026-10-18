"""Offline G2 materials consistency check; no build, install or release approval.

The historical source digest covers Python files only, not a complete build
context. Results are point-in-time observations of operator-supplied material.
"""
import argparse
import hashlib
import json
import os
from pathlib import Path
import stat

from vixana_commercial.contracts import Refused, canonical, exact, sha, strict_json
from . import release_engine as paths

HOST_PACKAGES = frozenset({'linux-image', 'docker-ce', 'docker-ce-cli',
    'docker-ce-rootless-extras', 'docker-compose-plugin', 'containerd', 'runc',
    'rootlesskit', 'systemd', 'libseccomp', 'xfsprogs'})


def _read(fd, name, limit, *, content=False):
    child, before = paths._open_regular(fd, name)
    try:
        if before.st_nlink != 1 or before.st_size > limit:
            raise Refused('file custody or size limit: ' + name)
        digest = hashlib.sha256()
        chunks = []
        size = 0
        while chunk := os.read(child, min(1024 * 1024, limit - size + 1)):
            size += len(chunk)
            if size > limit:
                raise Refused('file size limit: ' + name)
            digest.update(chunk)
            if content:
                chunks.append(chunk)
        after = os.fstat(child)
        identity = lambda s: (s.st_dev, s.st_ino, s.st_size, s.st_mtime_ns,
                              s.st_ctime_ns, s.st_mode, s.st_nlink)
        if identity(before) != identity(after) or size != before.st_size:
            raise Refused('file changed during verification: ' + name)
        return b''.join(chunks) if content else digest.hexdigest()
    finally:
        os.close(child)


def _python_sources(fd, prefix=''):
    result = {}
    for name in sorted(os.listdir(fd)):
        paths.safe_path(name)
        st = os.stat(name, dir_fd=fd, follow_symlinks=False)
        relative = prefix + name
        if stat.S_ISDIR(st.st_mode):
            child = os.open(name, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=fd)
            try:
                result.update(_python_sources(child, relative + '/'))
            finally:
                os.close(child)
        elif not stat.S_ISREG(st.st_mode) or st.st_nlink != 1:
            raise Refused('unsupported source entry: ' + relative)
        elif name.endswith('.py'):
            result[relative] = _read(fd, name, 16 * 1024 * 1024)
    return result


def validate(root):
    """Retain the historical materials/1 identity with fail-closed inventories."""
    rootfd = paths._dirfd(Path(root).absolute())
    try:
        lock = strict_json(_read(rootfd, 'materials.lock.json', 1024 * 1024, content=True), 1024 * 1024)
        exact(lock, ('schema', 'base_image', 'host_packages', 'wheels', 'source_digest'))
        if lock['schema'] != 'vixana.commercial.materials/1':
            raise Refused('materials version')
        base = lock['base_image']
        if type(base) is not str or base.count('@sha256:') != 1 or not base.split('@')[0]:
            raise Refused('digest-pinned base required')
        sha(base.split('@sha256:')[1])
        sha(lock['source_digest'])
        exact(lock['host_packages'], HOST_PACKAGES)
        for entry in lock['host_packages'].values():
            exact(entry, ('version', 'sha256'))
            if type(entry['version']) is not str or not entry['version'].strip() or '*' in entry['version']:
                raise Refused('unbound package version')
            sha(entry['sha256'])
        if type(lock['wheels']) is not dict or not lock['wheels']:
            raise Refused('missing transitive wheel lock')
        for name, checksum in lock['wheels'].items():
            if not name.endswith('.whl') or '/' in name or '\\' in name or '\0' in name:
                raise Refused('unsafe wheel name')
            sha(checksum)
        wheelfd = os.open('wheels', os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=rootfd)
        try:
            if set(os.listdir(wheelfd)) != set(lock['wheels']):
                raise Refused('wheel inventory mismatch')
            for name, checksum in lock['wheels'].items():
                if _read(wheelfd, name, 2 * 1024**3) != checksum:
                    raise Refused('wheel drift')
        finally:
            os.close(wheelfd)
        sourcefd = os.open('src', os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=rootfd)
        try:
            sources = _python_sources(sourcefd)
        finally:
            os.close(sourcefd)
        if not sources or hashlib.sha256(canonical(sources)).hexdigest() != lock['source_digest']:
            raise Refused('source manifest drift')
        return lock
    except paths.Rejected as exc:
        raise Refused(str(exc)) from exc
    finally:
        os.close(rootfd)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('context', type=Path)
    args = parser.parse_args()
    try:
        lock = validate(args.context)
    except (OSError, Refused) as exc:
        print(json.dumps({'state': 'BLOCKED', 'reason': str(exc)}))
        return 2
    print(json.dumps({'state': 'MATERIALS_CONSISTENT_NOT_RELEASE_APPROVAL',
                      'source_scope': 'Python files only',
                      'base_image': lock['base_image'], 'source_digest': lock['source_digest']}))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
