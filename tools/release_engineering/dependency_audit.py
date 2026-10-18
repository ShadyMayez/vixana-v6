"""Offline accepted-source dependency and import-risk reconciliation; no app imports."""
import ast
from collections import Counter
import importlib.metadata as metadata
import json
from pathlib import Path
import re
import platform
import sysconfig
import sys
from . import release_engine as r

NATIVE_ROOTS = {'numpy','scipy','sklearn','torch','catboost','xgboost','lightgbm','pyarrow','cryptography','onnxruntime','duckdb','psycopg','bitsandbytes'}
DEPENDENCY_FILES = ('backend/requirements.txt','requirements-closure.txt','backend/requirements-stage3-optional.txt','docs/v8/migration/v8c-lock-3.12.13.txt')

def audit(source_root, spec, att, matrix, *, required_count=203, dependency_files=DEPENDENCY_FILES, pinned=True):
    expected = r.contract(spec, att, pinned=pinned)
    source_root = Path(source_root)
    modules = matrix['modules']
    r.need(len(modules) == matrix['module_count'] == required_count, 'module inventory mismatch')
    observed = Counter(); dynamic = []; sensitive = []; native = set(); candidates = []
    for name, row in modules.items():
        path = row['path']; r.safe_path(path)
        r.need(path in expected and row['sha256'] == expected[path]['sha256'], 'R13 module differs from pinned R12 attestation')
        raw = (source_root/path).read_bytes()
        r.need(r.digest(raw) == row['sha256'], 'R15 source module differs from R13 matrix')
        ast.parse(raw, filename=path)
        observed[row['classification']] += 1
        if row['dynamic_imports']: dynamic.append(name)
        if row['top_level_sensitive_calls'] or row['import_time_environment_write']: sensitive.append(name)
        native.update(set(row['external_import_roots']) & NATIVE_ROOTS)
        if row['classification'] == 'CANDIDATE_FOR_ISOLATED_IMPORT': candidates.append(name)
    r.need(dict(observed) == matrix['classification_counts'], 'R13 risk count mismatch')
    requirements = {}
    for path in dependency_files:
        r.need(path in expected, 'declared dependency file absent from accepted source')
        raw = (source_root/path).read_bytes()
        r.need(r.digest(raw) == expected[path]['sha256'], 'dependency bytes differ from accepted source')
        lines = [s.strip() for s in raw.decode().splitlines() if s.strip() and not s.strip().startswith('#')]
        declared = matrix['declared_dependencies'][path]
        r.need(r.digest(raw) == declared['sha256'] and len(lines) == declared['count'], 'R13 declared dependency inventory mismatch')
        observations = []
        for entry in lines:
            match = re.match(r'^([A-Za-z0-9][A-Za-z0-9_.-]*)', entry)
            if not match:
                observations.append({'declaration': entry, 'status': 'UNPARSED_STATIC_ONLY'}); continue
            package = match.group(1)
            try: version = metadata.version(package)
            except metadata.PackageNotFoundError: version = None
            observations.append({'declaration': entry, 'host_installed_version_observed': version})
        requirements[path] = {'count': len(lines), 'unpinned': declared['unpinned'], 'sha256': r.digest(raw), 'host_metadata_only': observations}
    return {'scope': 'offline AST and distribution-metadata analysis only; no VIXANA or third-party import',
        'accepted_commit': spec['commit'], 'accepted_tree': spec['tree'], 'module_count': len(modules),
        'classification_counts': dict(observed), 'candidate_modules_for_later_manual_review': sorted(candidates),
        'dynamic_import_modules': sorted(dynamic), 'top_level_sensitive_modules': sorted(sensitive),
        'native_extension_import_roots': sorted(native), 'requirements': requirements,
        'host_python': sys.version.split()[0], 'stage2_python_target': 'UNAPPROVED',
        'stage2_lock_status': 'UNRESOLVED: backend direct declarations mostly unpinned; closure list narrow; V8 migration lock out of scope',
        'trial_authority_import': modules['backend.automl.v6.trial_authority']['classification'] if 'backend.automl.v6.trial_authority' in modules else 'NOT_IN_SYNTHETIC_FIXTURE',
        'runtime_disposition': 'STATIC_PARTIAL__NO_ACTUAL_IMPORT_OR_NO_FIT_EXECUTION_AUTHORIZED',
        'later_gate_prerequisites': ['approved Python ABI and Stage 2 lock with native wheels', 'manual review of package initializers and dynamic imports',
             'root-owned sealed release under distinct runtime UID', 'actual service SELinux/capability/mount controls and denial receipts',
             'no credentials, datasets, ledger or signing key in qualification environment', 'separate owner and Science authorization']}

def declaration_inventory(source_root, spec, attestation, *,
                          dependency_files=DEPENDENCY_FILES + ("backend/browser_worker/requirements.txt",),
                          get_version=metadata.version, pinned=True):
    root = Path(source_root)
    att = r.contract(spec, attestation, pinned=pinned)
    declarations = {}
    for path in dependency_files:
        r.safe_path(path)
        r.need(path in att, "dependency declaration absent from attestation")
        raw = (root/path).read_bytes()
        if r.digest(raw) != att[path]['sha256']:
            raise ValueError('dependency declaration hash mismatch: '+path)
        lines = [x.strip() for x in raw.decode().splitlines() if x.strip() and not x.lstrip().startswith('#')]
        items=[]
        for line in lines:
            m = re.match(r'^([A-Za-z0-9][A-Za-z0-9_.-]*)',line)
            if not m:
                items.append({'declaration':line,'parse':'UNRESOLVED'});continue
            name=m.group(1)
            try: observed=get_version(name)
            except metadata.PackageNotFoundError: observed=None
            items.append({'declaration':line,'name':name,'host_metadata_version':observed,
                          'exact_pin':bool(re.fullmatch(r'[A-Za-z0-9_.-]+==[^;\s]+',line))})
        declarations[path]={'sha256':att[path]['sha256'],'count':len(items),'items':items}
    return {'scope':'Offline declarations and host distribution metadata only; no package imports or installs',
            'host_python':platform.python_version(), 'host_implementation':platform.python_implementation(),
            'host_soabi':sysconfig.get_config_var('SOABI'), 'host_platform':sys.platform,
            'declarations':declarations,
            'stage2_environment_contract':{'python_abi':'UNAPPROVED', 'complete_transitive_lock':'ABSENT',
                'native_wheel_hashes':'UNVERIFIED','offline_install':'NOT_PERFORMED',
                'v8_403_entry_lock':'SEPARATE_SUBSYSTEM_NOT_ADOPTED_FOR_STAGE2'},
            'runtime_disposition':'BLOCKED_BY_DEPENDENCY_AND_CUSTODY'}


if __name__ == '__main__':
    home=Path(__file__).resolve().parent
    spec=json.loads((home/'accepted_spec.json').read_text()); att=json.loads((home/'SOURCE_TREE_AND_MODE_ATTESTATION.json').read_text())
    matrix=json.loads((home/'R13_MODULE_IMPORT_RISK_MATRIX.json').read_text())
    result=audit(sys.argv[1],spec,att,matrix)
    print(json.dumps(result,indent=2))
