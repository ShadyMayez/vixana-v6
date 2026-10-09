"""Bounded public OpenML acquisition for newly measured Vixana corpus evidence."""
from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor, as_completed
import hashlib
import json
from pathlib import Path
import re
from typing import Any

import numpy as np
import pandas as pd
import requests

from .canonical import canonical_digest

ALLOWED_LICENSES = {'CC0', 'CC0: Public Domain', 'CC BY 4.0', 'CC BY 3.0', 'CC BY 2.0'}
# Conservative alias groups; identical feature matrices are checked separately.
ALIASES = {
    'autompg': 'autompg', 'datasetautohorsefixed': 'autompg',
    'ele1': 'electricity', 'ele2': 'electricity',
    'weatherankara': 'weatherstations', 'weatherizmir': 'weatherstations',
    'cold': 'yeastgeneexpression', 'heat': 'yeastgeneexpression', 'diau': 'yeastgeneexpression',
    'dtt': 'yeastgeneexpression', 'spo': 'yeastgeneexpression',
    'qsarfishtoxycity': 'qsarfishtoxicity',
    '1studentperfromance': 'studentperformance', 'studentperformancepor': 'studentperformance',
}
BASELINE_NAMES = ('iris', 'diabetes', 'wine', 'breast', 'wisconsin', 'digits')


def sha_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open('rb') as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b''):
            h.update(block)
    return h.hexdigest()


def write_json(path: Path, data: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_suffix(path.suffix + '.tmp')
    temp.write_text(json.dumps(data, indent=2, allow_nan=False) + '\n')
    temp.replace(path)


def family_key(name: str) -> str:
    name = re.sub(r'(?i)_seed_.*$', '', name)
    name = re.sub(r'\([^)]*rows\)', '', name)
    name = re.sub(r'(?i)([-_](numeric|nominal|binary|discretized|normalized|onehot)|[-_]v[0-9]+)$', '', name)
    key = re.sub(r'[^a-z0-9]', '', name.lower())
    return ALIASES.get(key, key)


def download(url: str, destination: Path, max_bytes: int = 30_000_000) -> None:
    if destination.exists():
        return
    if not url.startswith(('https://data.openml.org/', 'https://openml.org/', 'https://www.openml.org/')):
        raise ValueError('Unexpected dataset download host')
    temp = destination.with_suffix(destination.suffix + '.partial')
    destination.parent.mkdir(parents=True, exist_ok=True)
    try:
        with requests.get(url, stream=True, timeout=(15, 45)) as response:
            response.raise_for_status()
            size = 0
            with temp.open('wb') as stream:
                for chunk in response.iter_content(1024 * 1024):
                    size += len(chunk)
                    if size > max_bytes:
                        raise ValueError('Dataset exceeds bounded download size')
                    stream.write(chunk)
        temp.replace(destination)
    finally:
        temp.unlink(missing_ok=True)


def acquire_one(root: Path, description: dict[str, Any], catalog: dict[str, Any], sample_cap: int | None = None, allow_high_cardinality: bool = False, classification: bool | None = None) -> dict[str, Any]:
    did = str(description['id'])
    pq = root / 'raw' / f'{did}.parquet'
    url = description.get('parquet_url')
    if not url:
        raise ValueError('No source parquet endpoint; acquisition unresolved')
    download(url, pq)
    frame = pd.read_parquet(pq)
    target = description['default_target_attribute']
    if ',' in target or target not in frame.columns:
        raise ValueError('Missing or multi-target task')
    frame = frame.loc[frame[target].notna()]
    source_row_indices = list(map(int, frame.index))
    if sample_cap is not None and len(frame) > sample_cap:
        # A single declared subset of an existing family, never a new dataset family.
        chosen = sorted(np.random.RandomState(510).choice(len(frame), sample_cap, replace=False).tolist())
        frame = frame.iloc[chosen]
        source_row_indices = [source_row_indices[i] for i in chosen]
    frame = frame.reset_index(drop=True)
    qualities = {q['name']: float(q['value']) for q in catalog.get('quality', [])}
    count_classes = int(qualities.get('NumberOfClasses', 0))
    y = frame.pop(target)
    ignored = str(description.get('ignore_attribute', '')).split(',')
    row_id = description.get('row_id_attribute')
    frame = frame.drop(columns=[c for c in ignored + [row_id] if c in frame], errors='ignore')
    if not 100 <= len(frame) <= 6000 or not 1 <= len(frame.columns) <= 75:
        raise ValueError('Dataset outside bounded row/feature range')
    if classification is not None and type(classification) is not bool:
        raise ValueError('Explicit task-kind override must be boolean')
    if bool(count_classes) if classification is None else classification:
        y = y.astype(str)
        counts = y.value_counts()
        if len(counts) < 2 or len(counts) > 15 or counts.min() < 5:
            raise ValueError('Class coverage insufficient for frozen split and 3-fold CV')
        task = 'BINARY' if len(counts) == 2 else 'MULTICLASS'
    else:
        y = pd.to_numeric(y, errors='raise').astype(float)
        if not np.isfinite(y).all() or y.nunique() < 5:
            raise ValueError('Invalid regression target')
        task = 'REGRESSION'
    values = {}
    numeric, categorical = [], []
    original_columns = {}
    for index, column in enumerate(frame):
        name = f'feature_{index}'
        original_columns[name] = str(column)
        series = frame[column]
        if pd.api.types.is_numeric_dtype(series.dtype) and not isinstance(series.dtype, pd.CategoricalDtype):
            numeric.append(name)
            values[name] = [float(v) if pd.notna(v) and np.isfinite(float(v)) else None for v in series]
        else:
            categorical.append(name)
            values[name] = [str(v) if pd.notna(v) else None for v in series]
            if series.nunique() > 254 and not allow_high_cardinality:
                raise ValueError('Categorical cardinality outside bounded native compatibility scope')
    if all(len({str(v) for v in col if v is not None}) < 2 for col in values.values()):
        raise ValueError('No varying features')
    payload = {'data': values, 'targets': y.tolist(), 'task_type': task,
               'numeric_columns': numeric, 'categorical_columns': categorical,
               'source_row_indices': source_row_indices}
    dataset_path = root / 'datasets' / f'{did}.json'
    write_json(dataset_path, payload)
    return {'dataset_id': did, 'dataset_name': description['name'],
            'family': family_key(description['name']), 'task_type': task,
            'row_count': len(frame), 'feature_count': len(values),
            'data_path': str(dataset_path), 'dataset_sha256': sha_file(dataset_path),
            'feature_matrix_digest': canonical_digest(values),
            'source_url': url, 'raw_sha256': sha_file(pq),
            'metadata_sha256': sha_file(root / 'acquisition' / f'metadata_{did}.json'),
            'license': description['licence'], 'license_source': f'https://www.openml.org/api/v1/json/data/{did}',
            'attribution': {k: description.get(k) for k in ('name', 'creator', 'contributor', 'citation', 'original_data_url', 'paper_url')},
            'target_attribute': target, 'original_feature_names': original_columns,
            'evidence_class': 'NEW_VIXANA_COMPLETE_OOF_REQUIRED', 'external_score_reused': False}


def acquire(root: Path) -> dict[str, Any]:
    if (root / 'acquisition_manifest.json').exists():
        return json.loads((root / 'acquisition_manifest.json').read_text())
    catalog = {str(r['did']): r for r in json.loads((root / 'acquisition/catalog.json').read_text())['data']['dataset']}
    research = json.loads(Path('docs/research/modeling_qwen_phase3/source_manifest.json').read_text())['records']
    ancestors = {}
    for record in research:
        ancestors.setdefault(str(record.get('dataset_id')), []).append(record['source_record_id'])
    descriptions, quarantine, seen = [], [], set()
    for path in sorted((root / 'acquisition').glob('metadata_*.json'), key=lambda p: int(p.stem.split('_')[-1])):
        d = json.loads(path.read_text()).get('data_set_description', {})
        did = str(d.get('id'))
        name = d.get('name', '')
        family = family_key(name)
        reason = None
        if d.get('licence') not in ALLOWED_LICENSES:
            reason = 'RIGHTS_UNRESOLVED_OR_NOT_IN_ADMISSION_ALLOWLIST'
        elif not d.get('default_target_attribute'):
            reason = 'NO_EXPLICIT_TARGET'
        elif any(part in name.lower() for part in BASELINE_NAMES):
            reason = 'HISTORICAL_BASELINE_FAMILY_EXCLUDED'
        elif family in seen:
            reason = 'ALIAS_OR_VERSION_ALREADY_SELECTED'
        elif did not in catalog:
            reason = 'NO_CATALOG_IDENTITY'
        if reason:
            quarantine.append({'dataset_id': did, 'name': name, 'reason': reason})
            continue
        seen.add(family)
        descriptions.append(d)
    admitted = []
    with ThreadPoolExecutor(max_workers=6) as pool:
        futures = {pool.submit(acquire_one, root, d, catalog[str(d['id'])]): d for d in descriptions}
        for future in as_completed(futures):
            d = futures[future]
            try:
                item = future.result()
                item['external_research_ancestors'] = ancestors.get(item['dataset_id'], [])
                admitted.append(item)
                print(f"ACQUIRED {item['dataset_id']} {item['dataset_name']} {item['task_type']}", flush=True)
            except Exception as exc:
                quarantine.append({'dataset_id': str(d['id']), 'name': d['name'], 'reason': str(exc)})
                print(f"QUARANTINE {d['id']}: {exc}", flush=True)
    # Freeze all alias/content groups BEFORE any evaluation or corpus balancing.
    unique, matrices = [], set()
    for row in sorted(admitted, key=lambda r: int(r['dataset_id'])):
        if row['feature_matrix_digest'] in matrices:
            quarantine.append({'dataset_id': row['dataset_id'], 'reason': 'IDENTICAL_FEATURE_MATRIX'})
            continue
        matrices.add(row['feature_matrix_digest']); unique.append(row)
    # Deterministic family order, independent of measured performance and task outcomes.
    unique.sort(key=lambda r: hashlib.sha256(('vixana510:' + r['family']).encode()).hexdigest())
    for i, row in enumerate(unique):
        bucket = i % 10
        row['split'] = 'held_out' if bucket == 0 else 'validation' if bucket == 1 else 'train'
    manifest = {'datasets': unique, 'quarantine': quarantine, 'families': len(unique),
                'split_assignments': {r['family']: r['split'] for r in unique},
                'alias_policy': ALIASES, 'source': 'OpenML explicitly licensed raw datasets',
                'research_manifest_sha256': sha_file(Path('docs/research/modeling_qwen_phase3/source_manifest.json')),
                'source_scores_admitted': 0, 'frozen_before_evaluation': True}
    write_json(root / 'acquisition_manifest.json', manifest)
    print('ACQUISITION_FROZEN', len(unique), flush=True)
    return manifest


if __name__ == '__main__':
    acquire(Path('artifacts/llm_finetune/foundation_5_10'))
