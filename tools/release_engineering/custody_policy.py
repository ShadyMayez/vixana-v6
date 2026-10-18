"""Point-in-time root-owned release policy inspection; never applies policy."""
import errno
import os
from pathlib import Path
import stat
from . import release_engine as r

class PolicyRejected(r.Rejected): pass

def absence_xattr(path, name):
    try:
        os.getxattr(path, name, follow_symlinks=False)
    except OSError as exc:
        if exc.errno in (errno.ENODATA, getattr(errno, 'ENOATTR', errno.ENODATA)):
            return True
        raise PolicyRejected(f'cannot inspect {name}: errno {exc.errno}') from exc
    raise PolicyRejected(f'unexpected extended attribute: {name}')

def label(path):
    try: return os.getxattr(path, 'security.selinux', follow_symlinks=False).decode().rstrip('\x00')
    except OSError as exc: raise PolicyRejected(f'SELinux label unavailable: errno {exc.errno}') from exc

def inspect(root, expected, *, owner_uid, read_gid, expected_selinux_label=None, directory_mode=0o750):
    r.need(type(owner_uid) is int and type(read_gid) is int and read_gid > 0, 'custody identities invalid')
    source = r.attest(root, expected, expected_uid=owner_uid, expected_gid=read_gid)
    root = Path(root)
    found = r._actual_paths(root)
    paths = [root] + [root / name for name in sorted(found)]
    for path in paths:
        st = os.lstat(path)
        r.need(not stat.S_ISLNK(st.st_mode) and st.st_uid == owner_uid and st.st_gid == read_gid, 'custody owner/group drift')
        if stat.S_ISDIR(st.st_mode):
            r.need(stat.S_IMODE(st.st_mode) == directory_mode, 'custody directory mode drift')
            absence_xattr(path, 'system.posix_acl_default')
        else:
            row = expected[path.relative_to(root).as_posix()]
            r.need(stat.S_IMODE(st.st_mode) == int(row['mode'],8) & 0o777, 'custody file mode drift')
            absence_xattr(path, 'security.capability')
        absence_xattr(path, 'system.posix_acl_access')
        if expected_selinux_label is not None:
            r.need(label(path) == expected_selinux_label, 'SELinux label drift')
    return {'state': 'POINT_IN_TIME_POLICY_OBSERVED_NOT_CONTINUOUS_CUSTODY', 'source_attestation_sha256': source['attestation_sha256'],
            'paths_checked': len(paths), 'owner_uid': owner_uid, 'runtime_read_gid': read_gid,
            'no_extended_acls_or_file_capabilities': True,
            'selinux_label_checked': expected_selinux_label is not None,
            'distinct_runtime_uid_denial_checked': False,
            'production_custody_demonstrated': False}
