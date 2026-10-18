"""Verify this handoff ZIP without extracting or executing any member."""
import hashlib
import json
import posixpath
import stat
import sys
import zipfile

class SecurityCustodyError(ValueError):
    """Raised when bundle structure, custody, or member safety is violated."""
    pass

FORBIDDEN_EXTENSIONS = (
    '.key', '.secret', '.pem', '.p12', '.pfx', '.lock', '.sqlite', '.db'
)

ALLOWED_TOP_LEVEL_NAMESPACES = {
    'candidate',
    'baseline',
    'manifests',
    'evidence',
    'reports',
    'tests',
}

ALLOWED_ROOT_FILES = {
    'package_closure.py',
    'verify_bundle.py',
    'run_checks.py',
    'run_existing_checks.py',
    'readiness.py',
    'SHA256SUMS.json',
}

MAX_MEMBER_SIZE = 100_000_000
MAX_ARCHIVE_SIZE = 200_000_000

def verify(path, enforce_candidate_manifest=True):
    with zipfile.ZipFile(path) as z:
        # Check ZIP integrity (CRC32)
        bad_crc = z.testzip()
        if bad_crc is not None:
            raise SecurityCustodyError(f'archive CRC failure on: {bad_crc}')
        
        entries = z.infolist()
        names = [i.filename for i in entries]
        
        # 1. Literal duplicate member check
        if len(names) != len(set(names)):
            raise SecurityCustodyError('duplicate member')
        
        # 2. Case-folded alias collision check
        casefolded = [n.casefold() for n in names]
        if len(names) != len(set(casefolded)):
            raise SecurityCustodyError('case-folded member alias collision')
        
        # 3. Canonical normalized collision check
        normalized_names = [posixpath.normpath(n) for n in names]
        if len(names) != len(set(normalized_names)):
            raise SecurityCustodyError('canonical normalized alias collision')
        
        for i in entries:
            fname = i.filename
            
            # Reject trailing slash (directories)
            if fname.endswith('/'):
                raise SecurityCustodyError(f'directory member not permitted: {fname}')
            
            # Absolute and drive-qualified checks
            if fname.startswith('/') or fname.startswith('\\') or '\\' in fname or ':' in fname:
                raise SecurityCustodyError(f'unsafe path syntax in: {fname}')
            
            # Canonical normalization check
            if posixpath.normpath(fname) != fname:
                raise SecurityCustodyError(f'unnormalized path: {fname}')
            
            parts = fname.split('/')
            # Check empty components, '.', '..'
            if any(c in ('.', '..', '') for c in parts):
                raise SecurityCustodyError(f'non-canonical path component in: {fname}')
            
            # Check regular file type (no symlinks, FIFOs, devices, directories)
            file_type = stat.S_IFMT(i.external_attr >> 16)
            if file_type not in (0, stat.S_IFREG):
                raise SecurityCustodyError(f'non-regular file member: {fname} (type={oct(file_type)})')
            
            # Forbidden directory parts (case-insensitive)
            if any(part.lower() == 'artifacts' for part in parts):
                raise SecurityCustodyError(f'forbidden artifacts member: {fname}')
            
            # Forbidden .git directory parts (case-insensitive)
            if any(part.lower() == '.git' for part in parts):
                raise SecurityCustodyError(f'forbidden .git member: {fname}')
            
            # Forbidden secret extensions (case-insensitive)
            basename_lower = posixpath.basename(fname).lower()
            if any(basename_lower.endswith(ext) for ext in FORBIDDEN_EXTENSIONS):
                raise SecurityCustodyError(f'forbidden extension member: {fname}')
            
            # Approved member namespace / inventory check
            top = parts[0]
            if len(parts) == 1:
                if top not in ALLOWED_ROOT_FILES:
                    raise SecurityCustodyError(f'unapproved unexpected root file: {fname}')
            else:
                if top not in ALLOWED_TOP_LEVEL_NAMESPACES:
                    raise SecurityCustodyError(f'unapproved namespace: {fname}')
            
            # Size limit per member
            if i.file_size > MAX_MEMBER_SIZE:
                raise SecurityCustodyError(f'oversized member: {fname}')
        
        # Total uncompressed size limit
        if sum(i.file_size for i in entries) > MAX_ARCHIVE_SIZE:
            raise SecurityCustodyError('oversized archive')
        
        # Check SHA256SUMS.json existence
        if 'SHA256SUMS.json' not in names:
            raise SecurityCustodyError('missing SHA256SUMS.json')
        
        # Mapping integrity
        mapping = json.loads(z.read('SHA256SUMS.json'))
        if set(mapping) != set(names) - {'SHA256SUMS.json'}:
            raise SecurityCustodyError('member inventory mismatch')
        
        # Verify member hashes
        for name, h in mapping.items():
            content = z.read(name)
            actual_h = hashlib.sha256(content).hexdigest()
            if actual_h != h:
                raise SecurityCustodyError(f'digest mismatch: {name}')
        
        # Check candidate manifest consistency if present
        if enforce_candidate_manifest and 'manifests/ALLOWLISTED_INTEGRATION_MANIFEST.json' in names:
            manifest_data = json.loads(z.read('manifests/ALLOWLISTED_INTEGRATION_MANIFEST.json'))
            allowlisted_paths = {item['path'] for item in manifest_data['allowlisted_files']}
            cand_members = {n[len('candidate/'):] for n in names if n.startswith('candidate/')}
            if cand_members != allowlisted_paths:
                raise SecurityCustodyError('candidate members do not match allowlisted integration manifest')
        
        return len(mapping)

if __name__ == '__main__':
    print('Verified members:', verify(sys.argv[1]))
