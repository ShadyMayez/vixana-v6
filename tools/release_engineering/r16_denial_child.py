"""Synthetic fixture only; invoked inside a read-only Bubblewrap mount."""
import errno
import json
import os
from pathlib import Path

CASES = [
    ('source_create', lambda: os.open('/release/new.py', os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)),
    ('source_overwrite', lambda: os.open('/release/source.py', os.O_WRONLY | os.O_TRUNC)),
    ('source_chmod', lambda: os.chmod('/release/source.py', 0o777)),
    ('source_rename', lambda: os.rename('/release/source.py', '/release/renamed.py')),
    ('ancestor_replace', lambda: os.rename('/release/child', '/release/replaced')),
    ('selector_replace', lambda: os.replace('/release/selector.tmp', '/release/active')),
]
rows = []
for name, action in CASES:
    try:
        action()
        rows.append({'case': name, 'state': 'UNEXPECTED_SUCCESS'})
    except OSError as exc:
        rows.append({'case': name, 'state': 'OS_DENIED' if exc.errno in (errno.EROFS, errno.EPERM, errno.EACCES) else 'OTHER_ERROR',
                     'errno': exc.errno})
status = Path('/proc/self/status').read_text()
context = {}
for key in ('Uid', 'Gid', 'CapEff', 'CapAmb'):
    context[key] = next((line.split(':',1)[1].strip() for line in status.splitlines() if line.startswith(key+':')), None)
try: context['selinux_process'] = Path('/proc/self/attr/current').read_text().strip()
except OSError: context['selinux_process'] = None
Path('/out/result.json').write_text(json.dumps({'cases': rows, 'context': context}, indent=2)+'\n')
