"""Administrator policy core. The public rehearsal entry point refuses live paths.

This module is not an approval verifier. A future privileged caller must validate
the R14/R16 change order before calling the host-only entry point.
"""
import errno
import os
from pathlib import Path
import stat
import tempfile

from tools.release_engineering import release_engine as r
from tools.release_engineering import custody_policy

LIVE_ROOT = Path('/var/lib/vixana')


def _inside(path, parent):
    path, parent = Path(path).absolute(), Path(parent).absolute()
    return path == parent or parent in path.parents


def _deny_live(root):
    path = Path(root).absolute()
    r.need(not _inside(path, LIVE_ROOT) and not _inside(path, r.PROTECTED_REPO),
           'rehearsal cannot touch live or protected paths')
    r.need(_inside(path, Path(tempfile.gettempdir())), 'rehearsal must be under temporary storage')


def _no_extra_acl_or_caps(fd, directory):
    for key in ('system.posix_acl_access', 'system.posix_acl_default') if directory else ('system.posix_acl_access', 'security.capability'):
        try:
            os.getxattr(fd, key)
        except OSError as exc:
            if exc.errno == errno.ENODATA:
                continue
            raise r.Rejected(f'cannot inspect {key}: errno {exc.errno}') from exc
        raise r.Rejected(f'unexpected {key}')


def _open_dir(rootfd, rel):
    fd = os.dup(rootfd)
    try:
        for part in rel.split('/') if rel else ():
            nxt = os.open(part, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=fd)
            os.close(fd)
            fd = nxt
        return fd
    except BaseException:
        os.close(fd)
        raise


def _set_label(fd, label):
    if label is not None:
        r.need(type(label) is str and label and '\x00' not in label, 'invalid SELinux label')
        os.setxattr(fd, 'security.selinux', label.encode())


def _apply(root, expected, *, owner_uid, read_gid, selinux_label=None, hook=None):
    """Create no paths. A failure leaves the candidate for quarantine/readback."""
    r.need(type(owner_uid) is int and owner_uid >= 0 and type(read_gid) is int and read_gid > 0,
           'invalid policy identities')
    r.attest(root, expected)
    found = r._actual_paths(root)
    dirs = sorted((p for p, st in found.items() if stat.S_ISDIR(st.st_mode)),
                  key=lambda p: (p.count('/'), p), reverse=True)
    rootfd = r._dirfd(root)
    try:
        for path, row in sorted(expected.items()):
            if hook: hook('before_file', path)
            fd, before = r._open_regular(rootfd, path)
            try:
                _no_extra_acl_or_caps(fd, False)
                r.need(before.st_nlink == 1, 'hardlink rejected')
                os.fchown(fd, owner_uid, read_gid)
                os.fchmod(fd, int(row['mode'], 8) & 0o777)
                _set_label(fd, selinux_label)
                os.fsync(fd)
            finally:
                os.close(fd)
        for rel in dirs + ['']:
            if hook: hook('before_directory', rel)
            fd = _open_dir(rootfd, rel)
            try:
                _no_extra_acl_or_caps(fd, True)
                os.fchown(fd, owner_uid, read_gid)
                os.fchmod(fd, 0o750)
                _set_label(fd, selinux_label)
                os.fsync(fd)
            finally:
                os.close(fd)
        r.need(set(r._actual_paths(root)) == set(found), 'candidate inventory changed during policy application')
        observed = custody_policy.inspect(root, expected, owner_uid=owner_uid, read_gid=read_gid,
                                           expected_selinux_label=selinux_label)
        r.need(observed['source_attestation_sha256'] == r.attest(root, expected)['attestation_sha256'],
               'post-policy source changed')
        parentfd = r._dirfd(Path(root).parent)
        try:
            os.fsync(parentfd)
        finally:
            os.close(parentfd)
        return observed
    finally:
        os.close(rootfd)


def rehearse(root, expected, *, owner_uid, read_gid, selinux_label=None, hook=None):
    """Only disposable policy application; same-UID success is not custody evidence."""
    _deny_live(root)
    return _apply(root, expected, owner_uid=owner_uid, read_gid=read_gid,
                  selinux_label=selinux_label, hook=hook)


def apply_host_authorized(root, expected, *, owner_uid, read_gid, selinux_label, authorization):
    """Future privileged integration. Requires an external verifier's scoped result.

    ``authorization`` is an object returned by the independent R16 gate, not
    a self-declared JSON decision. This function is never called in R16.
    """
    from tools.release_engineering.r16_authorization import HostInstallationPermit
    r.need(type(authorization) is HostInstallationPermit, 'authenticated host permit required')
    r.need(authorization.active, 'permit must be active inside one installation attempt')
    authorization.revalidate()
    r.need(os.geteuid() == 0, 'administrator context required')
    root = Path(root).absolute()
    r.need(root.parent == LIVE_ROOT / 'releases' and root.name == authorization.release_id,
           'release target outside approved scope')
    r.need(authorization.release_path == str(root), 'permit target mismatch')
    r.need(owner_uid == 0 and read_gid == authorization.runtime_read_gid,
           'policy identity mismatch')
    r.need(selinux_label == authorization.selinux_label, 'SELinux policy mismatch')
    return _apply(root, expected, owner_uid=owner_uid, read_gid=read_gid,
                  selinux_label=selinux_label,
                  hook=lambda event, path: authorization.revalidate())
