"""R15 adoption plus R16 policy and independent readback.

No command-line host installer is supplied. The host function requires an
externally authenticated R16 permit and actual root context.
"""
import os
from pathlib import Path
import stat

from tools.release_engineering import release_engine as r
from tools.release_engineering import r16_policy
from tools.release_engineering import r16_readback


def rehearse_install(staging, releases_parent, spec, att, *, owner_uid, read_gid,
                     pinned=False, hook=None):
    """Exercise the whole transfer/policy/readback path in temporary storage."""
    r16_policy._deny_live(staging)
    r16_policy._deny_live(releases_parent)
    release_id = spec['commit'] + '-' + spec['tree']
    adoption = r.adopt(staging, releases_parent, release_id, spec, att, pinned=pinned, hook=hook)
    target = Path(releases_parent) / release_id
    expected = r.contract(spec, att, pinned=pinned)
    policy = r16_policy.rehearse(target, expected, owner_uid=owner_uid, read_gid=read_gid)
    independent = r16_readback.readback(target, spec, att, owner_uid=owner_uid,
                                         read_gid=read_gid, pinned=pinned)
    return {'state': 'DISPOSABLE_TRANSFER_POLICY_READBACK__UNSELECTED',
            'adoption': adoption, 'policy': policy, 'independent_readback': independent,
            'host_custody_qualified': False, 'selected': False}


def install_host_candidate(staging, spec, att, *, permit):
    """Future administrator invocation after a separately verified change order.

    The caller must set up approved parents and verify the source channel;
    this function never creates accounts, parent paths, attestations, or a
    selector. It retains any partial candidate on failure.
    """
    from tools.release_engineering.r16_authorization import HostInstallationPermit
    r.need(type(permit) is HostInstallationPermit and os.geteuid() == 0,
           'authenticated administrator context required')
    permit.begin()
    try:
        return _install_host_candidate_active(staging, spec, att, permit=permit)
    finally:
        permit.finish()


def _install_host_candidate_active(staging, spec, att, *, permit):
    permit.revalidate()
    r.need(Path(staging).absolute().parent == Path('/var/lib/vixana/staging'),
           'staging outside approved parent')
    r.need(Path(staging).is_dir() and not Path(staging).is_symlink(), 'staging invalid')
    parent = Path('/var/lib/vixana/releases')
    parentfd = r._dirfd(parent)
    try:
        st = os.fstat(parentfd)
        r.need(st.st_uid == 0 and st.st_gid == permit.runtime_read_gid and
               stat.S_IMODE(st.st_mode) == 0o750, 'release parent policy invalid')
        r16_readback._absent_xattr(parentfd, 'system.posix_acl_access')
        r16_readback._absent_xattr(parentfd, 'system.posix_acl_default')
    finally:
        os.close(parentfd)
    r16_readback.ancestor_policy(parent, owner_uid=0,
                                 runtime_groups=permit.runtime_groups,
                                 stop='/var/lib/vixana')
    expected = r.contract(spec, att, pinned=True)
    r.need(permit.release_id == spec['commit'] + '-' + spec['tree'], 'permit/source mismatch')
    adoption = r.adopt(staging, parent, permit.release_id, spec, att, pinned=True,
                       hook=lambda event, path: permit.revalidate())
    target = parent / permit.release_id
    policy = r16_policy.apply_host_authorized(target, expected, owner_uid=0,
                                               read_gid=permit.runtime_read_gid,
                                               selinux_label=permit.selinux_label,
                                               authorization=permit)
    independent = r16_readback.readback(target, spec, att, owner_uid=0,
                                         read_gid=permit.runtime_read_gid,
                                         selinux_label=permit.selinux_label,
                                         pinned=True)
    return {'state': 'HOST_CANDIDATE_INSTALLED_UNSELECTED_PENDING_INDEPENDENT_REVIEW',
            'adoption': adoption, 'policy': policy, 'readback': independent,
            'selected': False, 'reviewer_accepted': False}
