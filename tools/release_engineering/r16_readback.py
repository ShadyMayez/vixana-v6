"""Independent post-policy file and metadata readback; never mutates a release."""
import errno
import hashlib
import os
from pathlib import Path
import stat

from tools.release_engineering import release_engine as r


def _absent_xattr(fd, key):
    try:
        os.getxattr(fd, key)
    except OSError as exc:
        if exc.errno == errno.ENODATA:
            return
        raise r.Rejected(f'cannot inspect {key}: errno {exc.errno}') from exc
    raise r.Rejected(f'unexpected {key}')


def _label(fd):
    try:
        return os.getxattr(fd, 'security.selinux').decode().rstrip('\0')
    except OSError as exc:
        raise r.Rejected(f'SELinux label unavailable: errno {exc.errno}') from exc


def _metadata(fd, *, directory, owner_uid, read_gid, label):
    st = os.fstat(fd)
    r.need(st.st_uid == owner_uid and st.st_gid == read_gid, 'owner/group drift')
    r.need(stat.S_ISDIR(st.st_mode) if directory else stat.S_ISREG(st.st_mode), 'file type drift')
    if not directory:
        r.need(st.st_nlink == 1, 'hardlink drift')
    _absent_xattr(fd, 'system.posix_acl_access')
    if directory:
        _absent_xattr(fd, 'system.posix_acl_default')
    else:
        _absent_xattr(fd, 'security.capability')
    if label is not None:
        r.need(_label(fd) == label, 'SELinux label drift')
    return st


def readback(root, spec, att, *, owner_uid, read_gid, selinux_label=None, pinned=True):
    """Separately reopen and hash every file with no-follow descriptors."""
    expected = r.contract(spec, att, pinned=pinned)
    rootfd = r._dirfd(root)
    observed = {}
    try:
        def visit(fd, prefix=''):
            directory = _metadata(fd, directory=True, owner_uid=owner_uid,
                                  read_gid=read_gid, label=selinux_label)
            r.need(stat.S_IMODE(directory.st_mode) == 0o750, 'directory mode drift')
            for name in sorted(os.listdir(fd)):
                path = f'{prefix}/{name}' if prefix else name
                r.safe_path(path)
                st = os.stat(name, dir_fd=fd, follow_symlinks=False)
                flags = os.O_RDONLY | os.O_NOFOLLOW | (os.O_DIRECTORY if stat.S_ISDIR(st.st_mode) else os.O_NONBLOCK)
                child = os.open(name, flags, dir_fd=fd)
                try:
                    before = os.fstat(child)
                    r.need((before.st_dev, before.st_ino, before.st_mode) ==
                           (st.st_dev, st.st_ino, st.st_mode), 'path substitution during readback')
                    if stat.S_ISDIR(st.st_mode):
                        observed[path] = {'type': 'directory', 'uid': st.st_uid, 'gid': st.st_gid,
                                          'mode': stat.S_IMODE(st.st_mode)}
                        visit(child, path)
                    else:
                        r.need(path in expected and stat.S_ISREG(st.st_mode), 'unexpected file/type')
                        row = expected[path]
                        checked = _metadata(child, directory=False, owner_uid=owner_uid,
                                            read_gid=read_gid, label=selinux_label)
                        mode = int(row['mode'], 8) & 0o777
                        r.need(stat.S_IMODE(checked.st_mode) == mode, 'file mode drift')
                        sha = hashlib.sha256()
                        blob = hashlib.sha1(b'blob ' + str(checked.st_size).encode() + b'\0')
                        size = 0
                        while True:
                            chunk = os.read(child, 1024 * 1024)
                            if not chunk: break
                            sha.update(chunk); blob.update(chunk); size += len(chunk)
                        after = os.fstat(child)
                        identity = lambda x: (x.st_dev, x.st_ino, x.st_size, x.st_mtime_ns, x.st_ctime_ns, x.st_mode, x.st_uid, x.st_gid, x.st_nlink)
                        r.need(identity(checked) == identity(after) and size == checked.st_size,
                               'file changed during readback')
                        r.need(sha.hexdigest() == row['sha256'] and blob.hexdigest() == row['blob'],
                               'source identity drift')
                        observed[path] = {'type': 'file', 'sha256': sha.hexdigest(), 'blob': blob.hexdigest(),
                                          'uid': checked.st_uid, 'gid': checked.st_gid, 'mode': mode}
                finally:
                    os.close(child)
        visit(rootfd)
    finally:
        os.close(rootfd)
    required_dirs = {'/'.join(p.split('/')[:n]) for p in expected for n in range(1, len(p.split('/')))}
    r.need({p for p, row in observed.items() if row['type'] == 'file'} == set(expected), 'file inventory drift')
    r.need({p for p, row in observed.items() if row['type'] == 'directory'} == required_dirs, 'directory inventory drift')
    return {'state': 'POINT_IN_TIME_INDEPENDENT_SOURCE_AND_POLICY_READBACK',
            'commit': spec['commit'], 'merged_tree': spec['tree'], 'candidate_tree': spec['candidate_tree'],
            'file_count': len(expected), 'candidate_count': len(spec['files']),
            'path_count': len(observed) + 1, 'readback_sha256': r.sha_json(observed),
            'selinux_checked': selinux_label is not None, 'os_denial_checked': False,
            'continuous_custody_proven': False}


def ancestor_policy(root, *, owner_uid, runtime_groups, stop):
    """Read-only DAC/ACL check from a trust anchor to the release root.

    SELinux and mount namespace are separate required checks. This cannot
    replace an actual service-context create/rename denial probe.
    """
    root, stop = Path(root).absolute(), Path(stop).absolute()
    r.need(stop == root or stop in root.parents, 'ancestor stop is not parent')
    checked = []
    paths = [stop]
    cursor = stop
    for part in root.relative_to(stop).parts:
        cursor = cursor / part
        paths.append(cursor)
    for path in paths:
        fd = r._dirfd(path)
        try:
            st = os.fstat(fd)
            _absent_xattr(fd, 'system.posix_acl_access')
            _absent_xattr(fd, 'system.posix_acl_default')
            r.need(st.st_uid == owner_uid, 'ancestor owner drift')
            r.need(not (st.st_mode & stat.S_IWOTH), 'world-writable ancestor')
            r.need(not (st.st_gid in runtime_groups and st.st_mode & stat.S_IWGRP), 'runtime group writes ancestor')
            checked.append(str(path))
        finally:
            os.close(fd)
    return {'state': 'POINT_IN_TIME_ANCESTOR_DAC_OBSERVED', 'paths_checked': checked,
            'selinux_and_mount_checked': False, 'syscall_denial_checked': False}
