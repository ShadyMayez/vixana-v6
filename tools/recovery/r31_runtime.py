"""Materialize a fixed public R21 Ubuntu runtime subset, never run its source.

This is not a general OCI extractor. Unknown archive identities are refused.
The output is a disposable runtime input for a separate read-only sandbox.
"""
from __future__ import annotations
import argparse
import hashlib
import json
import os
from pathlib import Path, PurePosixPath
import shutil
import tarfile

from deploy.stage2.attest_oci_archive import attest

OCI_SHA256 = '4a94dd4007932bf2d9fd11f0b4054756e2227f4d084c498799ce8e1275a875a6'
WHEELS_SHA256 = '4a105fad656e7d6f6688cfa5687653dc656a674ad92c9a6227ff7614f8ad9065'
MAX_FILE = 512 * 1024**2
MAX_TOTAL = 2 * 1024**3


def sha(path: Path) -> str:
    with path.open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


def safe_name(name: str) -> str:
    name = name.removeprefix('./').rstrip('/')
    if not name or name.startswith('/') or any(p in ('', '.', '..') for p in name.split('/')):
        raise ValueError('unsafe runtime path')
    return name


def selected(name: str, include_numpy: bool = False) -> bool:
    exact = {'usr/bin/python3.12', 'lib', 'lib64', 'etc/os-release', 'usr/lib/os-release'}
    prefixes = ('usr/lib/python3.12/', 'usr/lib/x86_64-linux-gnu/', 'usr/lib64/')
    site = 'opt/vixana/venv/lib/python3.12/site-packages/'
    dependency = name.removeprefix(site).split('/')[0] if name.startswith(site) else ''
    return (name in exact or any(name == prefix.rstrip('/') or name.startswith(prefix) for prefix in prefixes) or
            dependency in ('rfc8785', 'rfc8785-0.1.4.dist-info') or
            (include_numpy and dependency in ('numpy', 'numpy.libs', 'numpy-2.3.5.dist-info')))


def _extract_layers(layers, output: Path, *, include_numpy: bool = False) -> dict:
    """Build logical overlay first; materialize links only after regular files.

    Whiteouts touching selected paths, hard links, and special nodes fail closed.
    Current pinned runtime has no such selected entries.
    """
    output.mkdir(mode=0o700)
    objects = output / '.objects'
    objects.mkdir(mode=0o700)
    entries = {}
    total = 0
    object_count = 0
    for layer in layers:
        seen = set()
        for item in layer:
            if item.name in ('.', './'):
                continue
            name = safe_name(item.name)
            if name in seen:
                raise ValueError('duplicate path in runtime layer')
            seen.add(name)
            parent, _, base = name.rpartition('/')
            if base.startswith('.wh.'):
                affected = parent + '/' + base.removeprefix('.wh.')
                if selected(affected, include_numpy) or selected(parent + '/', include_numpy):
                    raise ValueError('selected runtime whiteout is unsupported')
                continue
            if not selected(name, include_numpy):
                continue
            if item.isdir():
                entries[name] = {'type': 'directory'}
            elif item.issym():
                if '\x00' in item.linkname or not item.linkname:
                    raise ValueError('invalid runtime symlink')
                target_parts = [] if item.linkname.startswith('/') else name.split('/')[:-1]
                for part in item.linkname.split('/'):
                    if part == '..':
                        if not target_parts:
                            raise ValueError('runtime link escapes root')
                        target_parts.pop()
                    elif part not in ('', '.'):
                        target_parts.append(part)
                # Absolute links deliberately retain container-root semantics.
                # They are never followed by this materializer.
                entries[name] = {'type': 'symlink', 'target': item.linkname}
            elif item.isfile():
                if item.size < 0 or item.size > MAX_FILE:
                    raise ValueError('runtime member size exceeded')
                total += item.size
                if total > MAX_TOTAL:
                    raise ValueError('runtime total size exceeded')
                stream = layer.extractfile(item)
                if stream is None:
                    raise ValueError('runtime file has no stream')
                blob = objects / str(object_count)
                object_count += 1
                h = hashlib.sha256(); count = 0
                with blob.open('xb') as dest:
                    while chunk := stream.read(1024**2):
                        count += len(chunk)
                        if count > item.size:
                            raise ValueError('oversized runtime stream')
                        dest.write(chunk); h.update(chunk)
                if count != item.size:
                    raise ValueError('truncated runtime stream')
                entries[name] = {'type': 'file', 'sha256': h.hexdigest(), 'size': count,
                                 'mode': 0o555 if item.mode & 0o111 else 0o444, 'object': str(blob)}
            else:
                raise ValueError('unsupported runtime member type')
    # No materialization may traverse a link or a regular-file ancestor.
    for name in entries:
        for ancestor in PurePosixPath(name).parents:
            parent = entries.get(str(ancestor))
            if parent and parent['type'] != 'directory':
                raise ValueError('runtime non-directory ancestor')
    for name, item in sorted(entries.items()):
        dest = output / name
        dest.parent.mkdir(parents=True, exist_ok=True)
        if item['type'] == 'directory':
            dest.mkdir(exist_ok=True)
        elif item['type'] == 'file':
            shutil.copyfile(item.pop('object'), dest)
            dest.chmod(item['mode'])
    for name, item in entries.items():
        if item['type'] == 'symlink':
            (output / name).symlink_to(item['target'])
    shutil.rmtree(objects)
    return entries


def materialize(archive: Path, wheelhouse: Path, output: Path, *, include_numpy: bool = False) -> dict:
    if sha(archive) != OCI_SHA256 or sha(wheelhouse) != WHEELS_SHA256:
        raise ValueError('unrecognized pinned runtime origin')
    receipt = attest(archive)
    if receipt['archive_sha256'] != OCI_SHA256:
        raise ValueError('runtime archive changed')
    with tarfile.open(archive) as outer:
        def layers():
            for digest in receipt['layer_digests']:
                stream = outer.extractfile('blobs/' + digest.replace(':', '/'))
                with tarfile.open(fileobj=stream, mode='r|*') as layer:
                    yield layer
        entries = _extract_layers(layers(), output, include_numpy=include_numpy)
    if sha(archive) != OCI_SHA256 or sha(wheelhouse) != WHEELS_SHA256:
        raise ValueError('runtime origin changed during extraction')
    required = ('usr/bin/python3.12', 'usr/lib/os-release',
                'opt/vixana/venv/lib/python3.12/site-packages/rfc8785/__init__.py')
    if any(name not in entries for name in required):
        raise ValueError('required runtime source missing')
    for name in ('source', 'launcher', 'tmp', 'home', 'home/empty'):
        (output / name).mkdir(parents=True, exist_ok=True)
        entries[name] = {'type': 'directory', 'origin': 'empty sandbox mountpoint'}
    manifest = {'schema': 'vixana.r31.public-runtime-subset/1',
                'oci_sha256': OCI_SHA256, 'wheelhouse_sha256': WHEELS_SHA256,
                'oci_attestation': receipt, 'files': entries,
                'interpreter': '/usr/bin/python3.12',
                'dependencies': '/opt/vixana/venv/lib/python3.12/site-packages',
                'numpy_included': include_numpy,
                'execution_performed': False, 'vixana_source_included': False,
                'limits': 'Runtime subset only; not an OCI image activation or R25 execution permit.'}
    (output / 'R31_RUNTIME_MANIFEST.json').write_text(json.dumps(manifest, sort_keys=True, indent=2)+'\n')
    return manifest


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--archive', type=Path, required=True)
    parser.add_argument('--wheelhouse', type=Path, required=True)
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--include-numpy', action='store_true')
    args = parser.parse_args()
    value = materialize(args.archive, args.wheelhouse, args.output, include_numpy=args.include_numpy)
    print(json.dumps({'files': len(value['files']), 'output': str(args.output), 'executed': False}))
