"""Create-only disposable, attested Git object channel recovered from R18.

No refs, worktree, parent history or source Git configuration is copied. This
is not a privileged host installer. Failed channels remain for inspection.
"""
import argparse
from collections import Counter
import hashlib
import json
import os
from pathlib import Path
import stat
import subprocess
import tempfile

from . import release_engine as r

MAX_OBJECT_BYTES = 64 * 1024 * 1024
oid = r.object_oid


def _channel_git(fd, *args, data=None):
    env = {'PATH': '/usr/bin:/bin', 'HOME': '/nonexistent', 'LC_ALL': 'C',
           'GIT_CONFIG_NOSYSTEM': '1', 'GIT_CONFIG_GLOBAL': '/dev/null',
           'GIT_OPTIONAL_LOCKS': '0', 'GIT_NO_LAZY_FETCH': '1',
           'GIT_TERMINAL_PROMPT': '0', 'GIT_NO_REPLACE_OBJECTS': '1',
           'GIT_ALLOW_PROTOCOL': ''}
    result = subprocess.run(['/usr/bin/git', '--no-optional-locks',
        '--git-dir=/proc/self/fd/' + str(fd), '-c', 'core.hooksPath=/dev/null',
        *args], input=data, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
        pass_fds=(fd,), env=env)
    r.need(result.returncode == 0, 'channel Git operation failed: ' + result.stderr.decode(errors='replace')[:160])
    return result.stdout


def _source_object(repo, kind, objectid):
    size = int(r.git(repo, 'cat-file', '-s', objectid))
    r.need(0 <= size <= MAX_OBJECT_BYTES, 'source object size exceeds channel bound')
    raw = r.git(repo, 'cat-file', kind, objectid)
    r.need(len(raw) == size and oid(kind, raw) == objectid, 'source object identity mismatch')
    return raw


def create(source_repo, destination, spec_path, att_path, *, pinned=True, hook=None):
    spec = json.loads(Path(spec_path).read_text())
    att = json.loads(Path(att_path).read_text())
    expected = r.contract(spec, att, pinned=pinned)
    source_repo = Path(source_repo).resolve()
    destination = Path(destination).absolute()
    r.need('..' not in destination.parts, 'noncanonical destination')
    temporary = Path(tempfile.gettempdir()).resolve()
    r.need(destination != temporary and temporary in destination.parents,
           'channel must be in disposable temporary storage')
    for protected in (source_repo, r.PROTECTED_REPO.resolve(), Path('/var/lib/vixana')):
        r.need(destination != protected and protected not in destination.parents,
               'channel overlaps protected source or host paths')
    parentfd = r._dirfd(destination.parent)
    channel_fd = None
    try:
        parent = os.fstat(parentfd)
        r.need(parent.st_uid == os.geteuid() and stat.S_IMODE(parent.st_mode) & 0o077 == 0,
               'channel parent must be private and owned by the invoking user')
        # Refuse existing files, directories and dangling symlinks before source IO.
        try:
            os.stat(destination.name, dir_fd=parentfd, follow_symlinks=False)
        except FileNotFoundError:
            pass
        else:
            raise FileExistsError('channel destination exists')
        listed = r.source_entries(source_repo, spec, expected)
        objects = {spec['commit']: 'commit', spec['tree']: 'tree'}
        for item in r.git(source_repo, 'ls-tree', '-r', '-t', '-z', spec['commit']).split(b'\0'):
            if not item:
                continue
            meta, raw_path = item.split(b'\t', 1)
            mode, kind, objectid = meta.decode().split(' ')
            path = raw_path.decode('utf-8')
            r.safe_path(path)
            r.need(kind in ('tree', 'blob'), 'unsupported object type')
            if kind == 'blob':
                r.need(listed.get(path) == (mode, objectid), 'tree changed during enumeration')
            else:
                r.need(mode == '040000', 'invalid tree mode')
            r.need(objects.get(objectid, kind) == kind, 'object type collision')
            objects[objectid] = kind
        by_blob = {}
        for path, row in expected.items():
            by_blob.setdefault(row['blob'], set()).add(row['sha256'])
        os.mkdir(destination.name, 0o700, dir_fd=parentfd)
        channel_fd = os.open(destination.name, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=parentfd)
        original = os.fstat(channel_fd)

        def check_entry():
            current = os.stat(destination.name, dir_fd=parentfd, follow_symlinks=False)
            r.need(stat.S_ISDIR(current.st_mode) and (current.st_dev, current.st_ino) ==
                   (original.st_dev, original.st_ino), 'channel directory substituted')

        _channel_git(channel_fd, 'init', '--bare', '--quiet', '--template=')
        for objectid, kind in sorted(objects.items()):
            if hook:
                hook('before_object', objectid)
            check_entry()
            raw = _source_object(source_repo, kind, objectid)
            if kind == 'blob':
                r.need(by_blob.get(objectid) == {hashlib.sha256(raw).hexdigest()},
                       'source SHA-256 mismatch')
            written = _channel_git(channel_fd, 'hash-object', '-w', '-t', kind, '--stdin', data=raw).decode().strip()
            r.need(written == objectid, 'copied object mismatch')
            readback = _channel_git(channel_fd, 'cat-file', kind, objectid)
            r.need(readback == raw, 'channel object readback mismatch')
        check_entry()
        r.need(not _channel_git(channel_fd, 'for-each-ref'), 'unexpected channel refs')
        actual = _channel_git(channel_fd, 'cat-file', '--batch-all-objects', '--batch-check=%(objectname) %(objecttype)')
        observed = dict(line.split() for line in actual.decode().splitlines())
        r.need(observed == objects, 'channel object closure differs')
        os.fsync(channel_fd)
        os.fsync(parentfd)
        return {'state': 'DISPOSABLE_MINIMAL_OBJECT_CHANNEL_ONLY',
                'commit': spec['commit'], 'tree': spec['tree'], 'file_count': len(expected),
                'unique_object_count': len(objects), 'object_types': dict(Counter(objects.values())),
                'refs_copied': 0, 'host_installation': False}
    finally:
        if channel_fd is not None:
            os.close(channel_fd)
        os.close(parentfd)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ('source_repo', 'destination', 'spec', 'attestation'):
        parser.add_argument(name, type=Path)
    args = parser.parse_args()
    print(json.dumps(create(args.source_repo, args.destination, args.spec, args.attestation), indent=2))


if __name__ == '__main__':
    main()
