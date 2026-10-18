"""Offline Stage 2 release preparation. No host installation or selection commands."""
import hashlib
import json
import os
from pathlib import Path, PurePosixPath
import re
import stat
import subprocess

PIN = {
    'parent': '61f92dac72711569ed802a119f9902e9b007f6be',
    'commit': '185f2add38055e91b4c76854456d249ce28a5e58',
    'tree': '7fc4cc3461e41761e0b9ed0e7762d7d58ac155ab',
    'candidate_tree': '92664184076415a88a7ad2185a49dd10e5b03560',
    'source_count': 2292,
    'candidate_count': 586,
}
FORBIDDEN = {'artifacts/durable_trial_ledger.json', 'artifacts/.trial_authority.key', 'memory.md'}
PROTECTED_REPO = Path('/home/shady/Vixana-V6-automl')

class Rejected(RuntimeError): pass

def need(ok, why):
    if not ok: raise Rejected(why)

def digest(data): return hashlib.sha256(data).hexdigest()
def blob_oid(data): return hashlib.sha1(b'blob ' + str(len(data)).encode() + b'\0' + data).hexdigest()
def object_oid(kind, data): return hashlib.sha1(kind.encode() + b' ' + str(len(data)).encode() + b'\0' + data).hexdigest()
def canonical(data): return json.dumps(data, sort_keys=True, separators=(',', ':'), ensure_ascii=False).encode()
def sha_json(data): return digest(canonical(data))

def safe_path(path):
    need(type(path) is str and path and not path.startswith('/') and '\x00' not in path, 'unsafe path')
    parts = path.split('/')
    need(all(p not in ('', '.', '..') and '\\' not in p and p.lower() != '.git' for p in parts), 'unsafe path')
    need(str(PurePosixPath(path)) == path, 'noncanonical path')
    return parts

def tree_oid(entries):
    root = {}
    for path, item in entries.items():
        parts = safe_path(path); node = root
        for part in parts[:-1]:
            need(not isinstance(node.get(part), tuple), 'file/directory collision')
            node = node.setdefault(part, {})
        need(parts[-1] not in node, 'duplicate/colliding path')
        node[parts[-1]] = (item['mode'], item['blob'])
    def compute(node):
        body = b''
        for name, item in sorted(node.items(), key=lambda pair: (pair[0] + ('/' if isinstance(pair[1], dict) else '')).encode()):
            mode, oid = ('40000', compute(item)) if isinstance(item, dict) else item
            need(mode in ('40000', '100644', '100755') and re.fullmatch('[0-9a-f]{40}', oid), 'invalid tree entry')
            body += mode.encode() + b' ' + name.encode() + b'\0' + bytes.fromhex(oid)
        return hashlib.sha1(b'tree ' + str(len(body)).encode() + b'\0' + body).hexdigest()
    return compute(root)

def contract(spec, att, pinned=True):
    if pinned:
        for key in ('commit', 'parent', 'tree', 'candidate_tree', 'candidate_count'):
            need(spec.get(key) == PIN[key], f'pinned {key} mismatch')
    need(att.get('commit') == spec['commit'] and att.get('tree') == spec['tree'], 'attestation source mismatch')
    files = att.get('files')
    need(type(files) is list, 'attestation files absent')
    expected = {}
    for row in files:
        need(type(row) is dict and set(row) == {'path', 'mode', 'blob', 'sha256'}, 'attestation row shape')
        path = row['path']; safe_path(path)
        need(path not in expected and path not in FORBIDDEN, 'duplicate or forbidden payload path')
        need(row['mode'] in ('100644', '100755') and re.fullmatch('[0-9a-f]{40}', row['blob']) and re.fullmatch('[0-9a-f]{64}', row['sha256']), 'invalid row identity')
        expected[path] = row
    need(len(expected) == len(files), 'duplicate attestation')
    if pinned: need(len(expected) == PIN['source_count'], 'source count mismatch')
    need(tree_oid(expected) == spec['tree'], 'attested merged tree mismatch')
    candidates = spec.get('files')
    need(type(candidates) is list and len(candidates) == spec['candidate_count'], 'candidate count mismatch')
    selected = {}
    for row in candidates:
        path = row['path']; safe_path(path)
        need(path not in selected and path in expected, 'candidate duplicate/absent')
        e = expected[path]
        need(row['git_mode'] == e['mode'] and row['git_blob_sha'] == e['blob'] and row['sha256'] == e['sha256'], 'candidate identity mismatch')
        selected[path] = e
    need(tree_oid(selected) == spec['candidate_tree'], 'candidate tree mismatch')
    if pinned: need(len(selected) == PIN['candidate_count'], 'candidate count not pinned')
    return expected

def git(repo, *args):
    env = {'PATH': '/usr/bin:/bin', 'HOME': '/nonexistent', 'LC_ALL': 'C', 'GIT_CONFIG_NOSYSTEM': '1',
           'GIT_CONFIG_GLOBAL': '/dev/null', 'GIT_OPTIONAL_LOCKS': '0', 'GIT_NO_REPLACE_OBJECTS': '1',
           'GIT_NO_LAZY_FETCH': '1', 'GIT_TERMINAL_PROMPT': '0', 'GIT_ALLOW_PROTOCOL': ''}
    result = subprocess.run(['/usr/bin/git', '--no-optional-locks', '-c', 'core.fsmonitor=false',
        '-c', 'core.hooksPath=/dev/null', '-c', 'core.attributesFile=/dev/null', '-C', str(repo), *args],
        env=env, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    need(result.returncode == 0, 'read-only Git object access failed: ' + result.stderr.decode(errors='replace')[:200])
    return result.stdout

def source_entries(repo, spec, expected):
    raw = git(repo, 'cat-file', 'commit', spec['commit'])
    need(object_oid('commit', raw) == spec['commit'], 'commit object identity mismatch')
    headers = raw.split(b'\n\n', 1)[0].splitlines()
    trees = [x[5:].decode() for x in headers if x.startswith(b'tree ')]
    parents = [x[7:].decode() for x in headers if x.startswith(b'parent ')]
    need(trees == [spec['tree']] and parents == [spec['parent']], 'commit parent/tree mismatch')
    listed = {}
    for item in git(repo, 'ls-tree', '-r', '-z', spec['commit']).split(b'\0'):
        if not item: continue
        try:
            meta, path_b = item.split(b'\t', 1)
            mode_b, kind, oid_b = meta.split(b' ')
            path = path_b.decode('utf-8', errors='strict')
        except (ValueError, UnicodeError) as exc:
            raise Rejected('malformed Git tree entry') from exc
        safe_path(path)
        need(kind == b'blob' and mode_b.decode() in ('100644', '100755') and path not in listed, 'unsafe Git entry')
        listed[path] = (mode_b.decode(), oid_b.decode())
    need({p: (e['mode'], e['blob']) for p, e in expected.items()} == listed, 'Git tree differs from pinned attestation')
    return listed

def _dirfd(path):
    p = Path(path)
    need(p.is_absolute(), 'absolute parent required')
    fd = os.open('/', os.O_RDONLY | os.O_DIRECTORY)
    try:
        for component in p.parts[1:]:
            need(component not in ('.', '..'), 'unsafe parent')
            new = os.open(component, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=fd)
            os.close(fd); fd = new
        return fd
    except BaseException:
        os.close(fd); raise

def _child_dir(fd, part, create=False):
    try:
        if create:
            os.mkdir(part, 0o700, dir_fd=fd)
            os.fsync(fd)
    except FileExistsError:
        pass
    return os.open(part, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=fd)

def _open_regular(rootfd, path):
    parts = safe_path(path); parent = os.dup(rootfd)
    try:
        for part in parts[:-1]:
            nxt = _child_dir(parent, part)
            os.close(parent); parent = nxt
        fd = os.open(parts[-1], os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=parent)
        st = os.fstat(fd)
        need(stat.S_ISREG(st.st_mode) and st.st_nlink == 1, 'source is not single-link regular file')
        return fd, st
    finally: os.close(parent)

def _new_file(rootfd, path, mode):
    parts = safe_path(path); parent = os.dup(rootfd)
    try:
        for part in parts[:-1]:
            nxt = _child_dir(parent, part, create=True)
            os.close(parent); parent = nxt
        fd = os.open(parts[-1], os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600, dir_fd=parent)
        os.fchmod(fd, mode)
        os.fsync(parent)
        return fd
    finally: os.close(parent)

def _write_all(fd, data):
    view = memoryview(data)
    while view:
        count = os.write(fd, view)
        need(count > 0, 'short write')
        view = view[count:]

def _copy_verified(source_fd, dest_fd, row, hook=None):
    before = os.fstat(source_fd)
    need(stat.S_ISREG(before.st_mode) and before.st_nlink == 1 and stat.S_IMODE(before.st_mode) == int(row['mode'], 8) & 0o777, 'source type/mode mismatch')
    raw_hash = hashlib.sha256(); blob_hash = hashlib.sha1()
    blob_hash.update(b'blob ' + str(before.st_size).encode() + b'\0')
    size = 0
    if hook: hook('before_write', row['path'])
    while True:
        chunk = os.read(source_fd, 1024 * 1024)
        if not chunk: break
        if hook: hook('before_chunk', row['path'])
        raw_hash.update(chunk); blob_hash.update(chunk); size += len(chunk)
        _write_all(dest_fd, chunk)
    os.fsync(dest_fd)
    after = os.fstat(source_fd)
    identity = lambda s: (s.st_dev, s.st_ino, s.st_size, s.st_mtime_ns, s.st_ctime_ns, s.st_mode, s.st_nlink)
    need(identity(before) == identity(after), 'source changed during transfer')
    need(size == before.st_size and raw_hash.hexdigest() == row['sha256'] and blob_hash.hexdigest() == row['blob'], 'source bytes differ from accepted identity')
    return size

def _actual_paths(root):
    found = {}
    for base, dirs, files in os.walk(root, topdown=True, followlinks=False):
        for name in dirs + files:
            full = Path(base) / name
            rel = full.relative_to(root).as_posix()
            safe_path(rel)
            st = os.lstat(full)
            need(stat.S_ISDIR(st.st_mode) or stat.S_ISREG(st.st_mode), 'unexpected payload type')
            if stat.S_ISREG(st.st_mode): need(st.st_nlink == 1, 'hardlink in payload')
            found[rel] = st
    return found

def attest(root, expected, expected_uid=None, expected_gid=None, sealed=False):
    root = Path(root)
    need(root.is_dir() and not root.is_symlink(), 'release root invalid')
    found = _actual_paths(root)
    need({p for p, st in found.items() if stat.S_ISREG(st.st_mode)} == set(expected), 'missing/extra files')
    expected_dirs = {part for path in expected for part in ('/'.join(path.split('/')[:n]) for n in range(1, len(path.split('/'))))}
    need({p for p, st in found.items() if stat.S_ISDIR(st.st_mode)} == expected_dirs, 'missing/extra directories')
    rootfd = _dirfd(root)
    rows = []
    try:
        for path, row in sorted(expected.items()):
            fd, before = _open_regular(rootfd, path)
            try:
                chunks = []
                while True:
                    chunk = os.read(fd, 1024 * 1024)
                    if not chunk: break
                    chunks.append(chunk)
                data = b''.join(chunks)
                after = os.fstat(fd)
                need((before.st_dev, before.st_ino, before.st_size, before.st_mtime_ns, before.st_ctime_ns) == (after.st_dev, after.st_ino, after.st_size, after.st_mtime_ns, after.st_ctime_ns), 'concurrent file mutation')
                need(blob_oid(data) == row['blob'] and digest(data) == row['sha256'], 'file content drift')
                base_mode = int(row['mode'], 8) & 0o777
                desired = (base_mode & ~0o222) if sealed else base_mode
                need(stat.S_IMODE(before.st_mode) == desired, 'mode drift')
                if expected_uid is not None: need(before.st_uid == expected_uid, 'owner drift')
                if expected_gid is not None: need(before.st_gid == expected_gid, 'group drift')
                rows.append({'path': path, 'sha256': row['sha256'], 'blob': row['blob'], 'mode': stat.S_IMODE(before.st_mode), 'uid': before.st_uid, 'gid': before.st_gid, 'inode': before.st_ino})
            finally: os.close(fd)
    finally: os.close(rootfd)
    return {'source_tree': tree_oid(expected), 'file_count': len(rows), 'attestation_sha256': sha_json(rows), 'files': rows}

def _fresh_dir(parent, name):
    need(re.fullmatch('[A-Za-z0-9._-]+', name) and name not in ('.', '..'), 'unsafe release name')
    parentfd = _dirfd(parent)
    try:
        os.mkdir(name, 0o700, dir_fd=parentfd)
        os.fsync(parentfd)
        fd = os.open(name, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=parentfd)
        return fd
    finally: os.close(parentfd)

def build(repo, parent, name, spec, att, pinned=True, hook=None):
    expected = contract(spec, att, pinned)
    source_entries(repo, spec, expected)
    destination = Path(parent) / name
    need(not destination.resolve().is_relative_to(Path(repo).resolve()), 'staging overlaps source repository')
    need(not destination.resolve().is_relative_to(PROTECTED_REPO.resolve()), 'staging overlaps protected repository')
    fd = _fresh_dir(parent, name)
    try:
        for path, row in sorted(expected.items()):
            if hook: hook('before_object', path)
            data = git(repo, 'cat-file', 'blob', row['blob'])
            need(blob_oid(data) == row['blob'] and digest(data) == row['sha256'], 'object content mismatch')
            out = _new_file(fd, path, int(row['mode'], 8) & 0o777)
            try: _write_all(out, data); os.fsync(out)
            finally: os.close(out)
        result = attest(destination, expected)
        need(result['source_tree'] == spec['tree'], 'built source tree mismatch')
        os.fsync(fd)
        return {'state': 'STAGED_AT_OBSERVATION', 'release_id': spec['commit'] + '-' + spec['tree'], 'source_attestation_sha256': result['attestation_sha256'], 'file_count': result['file_count']}
    finally: os.close(fd)

def adopt(staging, parent, name, spec, att, pinned=True, hook=None):
    expected = contract(spec, att, pinned)
    need(name == spec['commit'] + '-' + spec['tree'], 'release identity mismatch')
    need(Path(staging).resolve() != (Path(parent) / name).resolve(), 'source equals destination')
    attest(staging, expected)
    destination = Path(parent) / name
    need(not destination.resolve().is_relative_to(PROTECTED_REPO.resolve()), 'adoption overlaps protected repository')
    srcfd = _dirfd(staging)
    try:
        if hook: hook('before_create_release', None)
        dstfd = _fresh_dir(parent, name)
        try:
            for path, row in sorted(expected.items()):
                if hook: hook('before_file', path)
                source_fd, _ = _open_regular(srcfd, path)
                try:
                    output_fd = _new_file(dstfd, path, int(row['mode'], 8) & 0o777)
                    try: _copy_verified(source_fd, output_fd, row, hook)
                    finally: os.close(output_fd)
                finally: os.close(source_fd)
            if hook: hook('before_attest', None)
            result = attest(destination, expected)
            need(result['source_tree'] == spec['tree'], 'adopted tree mismatch')
            os.fsync(dstfd)
            return {'state': 'ADOPTED_UNSELECTED_AT_OBSERVATION', 'release_id': name, 'source_attestation_sha256': result['attestation_sha256'], 'file_count': result['file_count'], 'custody_enforced': False, 'selected': False}
        finally: os.close(dstfd)
    finally:
        os.close(srcfd)

def seal_disposable(root, expected):
    """Same-UID demonstration only; not a custody boundary."""
    root = Path(root)
    attest(root, expected)
    for path, row in expected.items():
        os.chmod(root / path, (int(row['mode'], 8) & 0o777) & ~0o222, follow_symlinks=False)
    directories = sorted((p for p, st in _actual_paths(root).items() if stat.S_ISDIR(st.st_mode)), key=lambda x: x.count('/'), reverse=True)
    for path in directories: os.chmod(root / path, 0o555, follow_symlinks=False)
    os.chmod(root, 0o555, follow_symlinks=False)
    return attest(root, expected, sealed=True)

def receipt(spec, build_result, adoption_result, sealed_attestation=None):
    need(build_result['release_id'] == adoption_result['release_id'] == spec['commit'] + '-' + spec['tree'], 'cross-release receipt mismatch')
    result = {'schema': 'vixana.r15.release-receipt/1', 'commit': spec['commit'], 'parent': spec['parent'], 'tree': spec['tree'],
              'candidate_tree': spec['candidate_tree'], 'release_id': build_result['release_id'],
              'build': build_result, 'adoption': adoption_result, 'sealed_attestation_sha256': sealed_attestation['attestation_sha256'] if sealed_attestation else None,
              'custody_policy': 'PROPOSED_ROOT_OWNED_DISTINCT_RUNTIME_UID', 'selection': 'UNSELECTED', 'authorization': 'NONE'}
    return {'receipt': result, 'receipt_sha256': sha_json(result)}

def verify_receipt(package, release_root, spec, att, pinned=True):
    """Read-only candidate check; never changes an active selector."""
    expected = contract(spec, att, pinned)
    need(type(package) is dict and set(package) == {'receipt', 'receipt_sha256'}, 'receipt shape mismatch')
    record = package['receipt']
    need(sha_json(record) == package['receipt_sha256'], 'receipt digest mismatch')
    need(record['schema'] == 'vixana.r15.release-receipt/1' and record['commit'] == spec['commit'] and
         record['parent'] == spec['parent'] and record['tree'] == spec['tree'] and record['candidate_tree'] == spec['candidate_tree'], 'receipt source mismatch')
    need(record['release_id'] == spec['commit'] + '-' + spec['tree'] and Path(release_root).name == record['release_id'], 'cross-release substitution')
    need(record['selection'] == 'UNSELECTED' and record['authorization'] == 'NONE', 'unexpected selection/authorization claim')
    need(record['build']['release_id'] == record['adoption']['release_id'] == record['release_id'], 'receipt phase mismatch')
    need(record['adoption']['state'] == 'ADOPTED_UNSELECTED_AT_OBSERVATION' and record['adoption']['custody_enforced'] is False, 'adoption claim mismatch')
    observed = attest(release_root, expected)
    need(observed['attestation_sha256'] == record['adoption']['source_attestation_sha256'], 'release changed since adoption')
    return {'state': 'SOURCE_RECEIPT_RECONCILED__SELECTION_NOT_AUTHORIZED', 'receipt_sha256': package['receipt_sha256'], 'host_custody_checked': False}
