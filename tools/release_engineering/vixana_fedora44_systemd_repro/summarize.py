#!/usr/bin/env python3
"""Summarize completed VM experiment outputs without claiming causality."""
import argparse
import json
from pathlib import Path


def summarize(folder):
    folder = Path(folder)
    inventory = json.loads((folder / 'inventory.json').read_text())
    print('VM machine ID:', inventory['machine_id'])
    print('Profile SHA-256:', inventory['profile_sha256'])
    print('Host equivalence verified:', inventory['host_comparability_verified'])
    print('CASE | outer status | outer code | inner status | inner code | worker marker')
    for case in inventory['cases']:
        evidence = json.loads((folder / (case + '.json')).read_text())
        outcome = evidence['outcome']
        stdout = outcome.get('stdout', '')
        inner = None
        for line in stdout.splitlines():
            if line.startswith('VIXANA_LAB_INNER_RESULT:'):
                try:
                    inner = json.loads(line.split(':', 1)[1])['result']
                except (ValueError, KeyError, TypeError):
                    pass
        worker_marker = ('VIXANA_LAB_MARKER:' in stdout or
                         (inner is not None and 'VIXANA_LAB_MARKER:' in inner.get('stdout', '')))
        print(f"{case} | {outcome['status']} | {outcome.get('returncode', '-') } | "
              f"{inner.get('status', '-') if inner else '-'} | "
              f"{inner.get('returncode', '-') if inner else '-'} | {worker_marker}")
    print('\nIMPORTANT: Lack of a stdout marker can be expected without --pipe.')
    print('Inspect each unit journal and the PID 1/audit logs before inferring a failure.')
    print('This summary does NOT establish a systemd root cause or certify production Gate 6.')


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('output_directory')
    summarize(parser.parse_args().output_directory)
