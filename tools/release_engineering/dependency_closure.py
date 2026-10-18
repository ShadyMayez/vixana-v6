"""Offline dependency graph from supplied distribution metadata.

No VIXANA modules or native extensions are imported. This is an observed
candidate graph, not an approved lock or proof of importability.
"""
from collections import deque
import hashlib
from importlib import metadata
import json
from pathlib import Path
import sysconfig

from packaging.markers import default_environment
from packaging.requirements import Requirement
from packaging.specifiers import SpecifierSet
from packaging.utils import canonicalize_name

def graph(lines, get_distribution=metadata.distribution, *, environment=None):
    lines = list(lines)
    env = default_environment() if environment is None else dict(environment)
    queue=deque()
    for line in lines:
        s=line.strip()
        if s and not s.startswith('#'):
            req=Requirement(s)
            if req.marker is None or req.marker.evaluate({**env,'extra':''}):
                queue.append((req,'DIRECT'))
    nodes={};edges=[];missing=[];conflicts=[];python_incompatible=[];seen=set()
    while queue:
        req,parent=queue.popleft()
        name=canonicalize_name(req.name)
        requested=tuple(sorted(req.extras))
        edge={'from':parent,'to':name,'requirement':str(req),'extras':list(requested)}
        edges.append(edge)
        try: dist=get_distribution(req.name)
        except metadata.PackageNotFoundError:
            missing.append(edge);continue
        version=dist.version
        if req.specifier and version not in req.specifier:
            conflicts.append({**edge,'observed_version':version})
        requires_python=dist.metadata.get('Requires-Python')
        if requires_python and env['python_full_version'] not in SpecifierSet(requires_python):
            python_incompatible.append({'name':name,'requires_python':requires_python})
        wheel=dist.read_text('WHEEL') or ''
        tags=[s[5:] for s in wheel.splitlines() if s.startswith('Tag: ')]
        node=nodes.setdefault(name,{'version':version,'requires_python':requires_python,
                                   'metadata_sha256':hashlib.sha256((dist.read_text('METADATA') or '').encode()).hexdigest(),
                                   'wheel_metadata_sha256':hashlib.sha256(wheel.encode()).hexdigest() if wheel else None,
                                   'wheel_tags':tags,
                                   'native_extension_file_count':sum(1 for p in (dist.files or []) if str(p).endswith(('.so','.pyd'))),
                                   'requested_extras':[]})
        node['requested_extras']=sorted(set(node['requested_extras'])|set(requested))
        key=(name,requested)
        if key in seen:continue
        seen.add(key)
        for raw in dist.requires or []:
            child=Requirement(raw)
            extras=('',*requested)
            if child.marker is not None and not any(child.marker.evaluate({**env,'extra':extra}) for extra in extras):
                continue
            queue.append((child,name))
    return {'python':env['python_full_version'],'soabi':sysconfig.get_config_var('SOABI'),
            'scope':'provided distribution metadata only; no imports, installs or ABI qualification',
            'direct_requirement_count':len([s for s in lines if s.strip() and not s.lstrip().startswith('#')]),
            'closure_count':len(nodes),'edge_count':len(edges),'nodes':dict(sorted(nodes.items())),
            'edges':edges,'missing':missing,'version_conflicts':conflicts,
            'python_incompatible':python_incompatible,
            'lock_status':'UNAPPROVED_CANDIDATE_METADATA_NO_WHEEL_HASHES_OR_NATIVE_IMPORT_TEST'}

def main():
    import argparse
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('requirements', type=Path)
    parser.add_argument('--sha256', required=True,
                        help='Expected SHA-256 of the requirements declaration')
    args = parser.parse_args()
    raw = args.requirements.read_bytes()
    if hashlib.sha256(raw).hexdigest() != args.sha256:
        raise SystemExit('requirements hash mismatch')
    print(json.dumps(graph(raw.decode().splitlines()), indent=2, sort_keys=True))


if __name__ == '__main__':
    main()
