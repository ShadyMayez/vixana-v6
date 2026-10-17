"""Synthetic OS observations only; no VIXANA or third-party imports."""
import errno
import json
import os
from pathlib import Path
import socket
import subprocess

def attempt_create(path):
    try:
        fd=os.open(path,os.O_WRONLY|os.O_CREAT|os.O_EXCL|os.O_NOFOLLOW,0o600)
    except OSError as e:
        return {'result':'DENIED','errno':e.errno,'name':errno.errorcode.get(e.errno)}
    else:
        os.write(fd,b'synthetic-only\n');os.fsync(fd);os.close(fd)
        return {'result':'CREATED','errno':None,'name':None}

def attempt_connect():
    s=socket.socket()
    s.settimeout(2)
    try:s.connect(('198.51.100.1',53))
    except OSError as e:return {'result':'DENIED','errno':e.errno,'name':errno.errorcode.get(e.errno)}
    finally:s.close()
    return {'result':'CONNECTED','errno':None,'name':None}

if __name__=='__main__':
    result={
        'state':'SYNTHETIC_KERNEL_POLICY_OBSERVATION_NOT_VIXANA_READINESS',
        'uid':os.getuid(),'gid':os.getgid(),
        'source_create':attempt_create('/opt/vixana/backend/automl/v6/.r20-source-sentinel'),
        'root_create':attempt_create('/.r20-root-sentinel'),
        'output_create':attempt_create('/run/vixana-output/r20-output-sentinel'),
        'network_connect':attempt_connect(),
        'synthetic_key_present':Path('/run/vixana-private/synthetic-signing-key').exists(),
        'synthetic_ledger_present':Path('/run/vixana-private/synthetic-ledger').exists(),
        'subprocess_true_exit':subprocess.run(['/bin/true'],check=False).returncode,
    }
    for name in ('memory.max','pids.max','cpu.max'):
        p=Path('/sys/fs/cgroup')/name
        result[name]=p.read_text().strip() if p.exists() else 'unavailable'
    print(json.dumps(result,sort_keys=True))
    if (result['source_create']['result']!='DENIED' or result['root_create']['result']!='DENIED'
            or result['output_create']['result']!='CREATED' or result['network_connect']['result']!='DENIED'):
        raise SystemExit(2)
