"""Standard-library-only liveness marker; it never imports VIXANA."""
import json
import os
import sys

if __name__ == '__main__':
    if sys.version_info[:2] != (3, 12) or os.getuid() != 2102 or os.getgid() != 2102:
        raise SystemExit(1)
    print(json.dumps({'state': 'SYNTHETIC_IMAGE_ALIVE_NOT_APPLICATION_READY',
                      'python': sys.version.split()[0], 'uid': os.getuid(), 'gid': os.getgid()}))
