"""Outcome-blind dataset inventory, alias audit, reserve selection, and sealing.

Only explicit dataset metadata/family manifests are read. No learner libraries,
protected raw tables, prediction artifacts, or performance results are used.
"""
from __future__ import annotations

import argparse
import json
import re
import subprocess
from collections import Counter, defaultdict
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import unquote, urlparse

from modeling_dataset_phase0_core import (
    EXPOSED, TASKS, components, infer_edges, json_bytes, normalized, sha256,
    validate_bundle, validate_documents,
)

ROOT = Path(__file__).resolve().parents[1]
BASE = ROOT / 'artifacts/llm_finetune'
DEFAULT = ROOT / 'artifacts/modeling_dataset_v2/phase0'
CACHE = BASE / 'foundation_5_10b_development/acquisition'
HISTORY = BASE / 'stage2_retraining_plan/CORRECTED_DATASET_FAMILY_CONTAMINATION_REGISTRY.json'
RESERVE = BASE / 'stage2_retraining_plan/RESERVED_UNTOUCHED_CONFIRMATION_MANIFEST.json'


def integer(value):
    try:
        return int(float(value)) if value is not None else None
    except (ValueError, TypeError, OverflowError):
        return None


def task(classes):
    count = integer(classes)
    return 'BINARY' if count == 2 else 'MULTICLASS' if count and count > 2 else 'REGRESSION' if count == 0 else None


def explicit_license(value):
    value = str(value or '').lower().replace('-', ' ')
    return any(s in value for s in ('cc0', 'cc by 4.0', 'cc by sa 4.0', 'creative commons attribution 4.0', 'attribution 4.0 international'))


class Inventory:
    def __init__(self):
        self.records = {}
        self.sources = {}
        self.explicit_edges = []
        self.uci_names = {}
        self.uci_dois = {}
        self.original_reserve = []
        self.custody_evidence = {}

    def load(self, path, fields):
        raw = path.read_bytes()
        rel = str(path.relative_to(ROOT))
        self.sources[rel] = {'path': rel, 'sha256': sha256(raw), 'bytes': len(raw), 'fields_used': fields}
        return json.loads(raw)

    def record(self, rid, name, source, path, *, aliases=(), exposure=None, **values):
        rec = self.records.setdefault(rid, {
            'canonical_dataset_id': rid, 'canonical_family_id': None, 'display_name': name,
            'record_kind': 'HISTORICAL_FAMILY_REFERENCE' if rid.startswith('historical:') else 'SOURCE_DATASET_REFERENCE',
            'normalized_name': normalized(name), 'source': source, 'source_dataset_id': rid.split(':', 1)[1],
            'source_version': None, 'task_type': None, 'target_column': None, 'rows': None,
            'columns': None, 'feature_count': None, 'numeric_feature_count': None,
            'categorical_feature_count': None, 'class_count': None, 'source_url': None,
            'original_source': None, 'publication': None, 'domain': None,
            'license': None, 'license_status': 'UNKNOWN', 'existing_vixana_status': 'UNKNOWN',
            'exposures': [], 'aliases': [], 'lineage_keys': [], 'content_fingerprints': {},
            'lineage_hints': [],
            'schema_fingerprints': {}, 'metadata_sources': [], 'metadata_issues': [],
            'field_provenance': {},
        })
        for alias in [name, *aliases]:
            if alias and alias not in rec['aliases']:
                rec['aliases'].append(alias)
        rel = str(path.relative_to(ROOT))
        if rel not in rec['metadata_sources']:
            rec['metadata_sources'].append(rel)
        if exposure and exposure not in rec['exposures']:
            rec['exposures'].append(exposure)
        for key, value in values.items():
            if value is not None and value != '':
                # Higher-authority readers execute later. Conflicts remain visible.
                prior = rec.get(key)
                if key in {'task_type', 'target_column', 'rows', 'feature_count'} and prior not in (None, '', value):
                    rec['metadata_issues'].append({'field': key, 'prior': prior, 'observed': value, 'source': rel})
                rec[key] = value
                rec['field_provenance'][key] = rel
        return rec

    def lineage(self, url):
        if not isinstance(url, str) or not url:
            return []
        text = unquote(url).lower().replace('&amp;', '&')
        keys = []
        for doi, rid in self.uci_dois.items():
            if doi in text:
                keys.append(rid)
        for value in re.findall(r'(?:www\.)?openml.org/(?:d|data)/(\d+)', text):
            keys.append('openml:' + value)
        for value in re.findall(r'archive(?:-beta)?\.ics\.uci\.edu/(?:dataset|static/public)/(\d+)', text):
            keys.append('uci:' + value)
        for slug in re.findall(r'archive(?:-beta)?\.ics\.uci\.edu/(?:ml/)?datasets/([^\s\]\)<>]+)', text):
            key = normalized(slug)
            if key in self.uci_names:
                keys.append(self.uci_names[key])
            else:
                keys.append('uci-legacy:' + key)
        for owner, name in re.findall(r'kaggle.com/datasets/([\w-]+)/([\w-]+)', text):
            keys.append(f'kaggle:{owner}/{name}')
        for value in re.findall(r'sci2s.ugr.es/keel/dataset.php\?cod=(\d+)', text):
            keys.append('keel:' + value)
        for value in re.findall(r'10\.24432/[a-z0-9]+', text):
            keys.append('doi:' + value)
        if re.fullmatch(r'https?://[^\s<>\[\]]+', text):
            parsed = urlparse(text)
            if parsed.path.endswith(('.csv', '.arff', '.data', '.tsv', '.zip', '.txt')):
                keys.append('source-file:' + parsed.netloc + parsed.path)
        return sorted(set(keys))

    def add_openml(self, description, path):
        did = str(description['id'])
        rid = 'openml:' + did
        rec = self.record(rid, description.get('name', rid), 'OpenML', path,
                          source_version=description.get('version'),
                          target_column=description.get('default_target_attribute'),
                          source_url=f'https://www.openml.org/d/{did}',
                          original_source=description.get('original_data_url'),
                          publication=description.get('citation') or description.get('paper_url'),
                          license=description.get('licence'))
        rec['license_status'] = 'EXPLICIT_UPSTREAM_DECLARATION' if explicit_license(rec['license']) else 'PENDING_REVIEW'
        # Extract source identifiers only. Descriptions are neither emitted nor
        # examined for benchmark scores or predictive-performance claims.
        rec['lineage_keys'] += self.lineage(description.get('original_data_url'))
        text = description.get('description', '')
        if not isinstance(text, str):
            text = ''
        for line in text.splitlines():
            plain = line.strip().replace('*', '').replace('#', '').strip('- ')
            if re.match(r'(?:original data )?source\s*:', plain, flags=re.I):
                rec['lineage_keys'] += self.lineage(line)
        rec['lineage_hints'] += self.lineage(text)
        for url in description.get('source_reference_urls', []):
            rec['lineage_hints'] += self.lineage(url)
        checksum = description.get('md5_checksum')
        if checksum:
            rec['content_fingerprints']['openml_file_md5'] = checksum
        return rec


def build_inventory(inputs):
    inv = Inventory()
    uci = []
    for path in sorted(inputs.glob('uci_*_identity.json')):
        d = inv.load(path, ['metadata identity and variable schema'])['metadata']
        rid = 'uci:' + str(d['uci_id'])
        inv.uci_names[normalized(d['name'])] = rid
        if d.get('dataset_doi'):
            inv.uci_dois[d['dataset_doi'].lower()] = rid
        uci.append((path, d))
    all_catalog = inputs / 'uci_all_catalog.json'
    if all_catalog.exists():
        for item in inv.load(all_catalog, ['data: public dataset IDs and names only'])['data']:
            inv.record('uci:' + str(item['id']), item['name'], 'UCI', all_catalog,
                       source_url='https://archive.ics.uci.edu/dataset/' + str(item['id']))
    custody_evidence = inputs / 'CUSTODY_REVIEW_EVIDENCE.json'
    if custody_evidence.exists():
        inv.custody_evidence = inv.load(custody_evidence, ['prior identity-only materialization and subsequent authoritative custody evidence'])
        for source in inv.custody_evidence.get('source_code_evidence', []):
            source_path = ROOT / source['path']
            raw = source_path.read_bytes()
            if sha256(raw) != source['sha256']:
                raise ValueError('Custody code evidence changed')
            inv.sources[source['path']] = {'path': source['path'], 'sha256': source['sha256'], 'bytes': len(raw),
                                          'fields_used': ['Read-only acquisition/evaluation boundary; never executed']}
    canonical_path = BASE / 'discovery/DATASET_CANONICAL_REGISTRY.json'
    canon = inv.load(canonical_path, ['families: IDs, names, aliases, task, shape, schema/content hashes; old admission/license claims not adopted'])['families']
    for d in canon.values():
        source = 'OpenML' if d['primary_source'] == 'OPENML' else 'PMLB'
        rid = source.lower() + ':' + str(d['primary_dataset_id'])
        if source == 'OpenML' and not str(d['primary_dataset_id']).isdigit():
            continue
        rec = inv.record(rid, d['primary_name'], source, canonical_path,
                         aliases=d.get('aliases', []) + [d['canonical_family_id']],
                         task_type=d.get('task_type'), rows=integer(d.get('rows')),
                         feature_count=integer(d.get('features')), class_count=integer(d.get('class_count')),
                         numeric_feature_count=integer(d.get('numeric_features')),
                         categorical_feature_count=integer(d.get('categorical_features')),
                         source_url=d.get('acquisition_url'))
        # Historic registry did not certify raw-content hashes; blank values are ignored.
        for key in ('dataset_content_hash', 'feature_schema_hash'):
            if d.get(key):
                target = 'schema_fingerprints' if 'schema' in key else 'content_fingerprints'
                rec[target]['historical_registry:' + key] = d[key]
    path = CACHE / 'catalog.json'
    for d in inv.load(path, ['data.dataset: identity, dimensions, type counts, checksum; no result endpoints'])['data']['dataset']:
        q = {v['name']: v['value'] for v in d.get('quality', [])}
        cols = integer(q.get('NumberOfFeatures'))
        rec = inv.record('openml:' + str(d['did']), d['name'], 'OpenML', path,
                         source_version=d.get('version'), task_type=task(q.get('NumberOfClasses')),
                         rows=integer(q.get('NumberOfInstances')), columns=cols,
                         feature_count=cols - 1 if cols else None,
                         numeric_feature_count=integer(q.get('NumberOfNumericFeatures')),
                         categorical_feature_count=integer(q.get('NumberOfSymbolicFeatures')),
                         class_count=integer(q.get('NumberOfClasses')))
        rec['type_count_scope'] = 'OpenML all attributes; target may be included'
        rec['source_attribute_type_counts'] = {'numeric': rec['numeric_feature_count'], 'categorical': rec['categorical_feature_count']}
        if rec['task_type'] in {'BINARY', 'MULTICLASS'} and rec['categorical_feature_count']:
            rec['categorical_feature_count'] -= 1
            rec['type_count_scope'] = 'OpenML attributes excluding the nominal target; ignored IDs may be included'
        elif rec['task_type'] == 'REGRESSION' and rec['numeric_feature_count']:
            rec['numeric_feature_count'] -= 1
            rec['type_count_scope'] = 'OpenML attributes excluding the numeric target; ignored IDs may be included'
        if d.get('md5_checksum'):
            rec['content_fingerprints']['openml_file_md5'] = d['md5_checksum']
    for path in sorted(CACHE.glob('metadata_*.json')):
        inv.add_openml(inv.load(path, ['data_set_description: identity, source URLs, source-link extraction, license, target, checksum'])['data_set_description'], path)
    for path in sorted(inputs.glob('openml_*_identity.json')):
        inv.add_openml(inv.load(path, ['metadata identity'])['metadata'], path)
    for path in sorted((inputs / 'schemas').glob('*.json')):
        schema = inv.load(path, ['ordered column names, dtypes and target flags; no data rows'])
        rec = inv.records[schema['dataset_id']]
        fields = [(v['name'], v['data_type'], v.get('is_target')) for v in schema['features']]
        rec['schema_fingerprints']['ordered_name_dtype_sha256'] = sha256(json_bytes(fields))
        rec['schema_fingerprints']['unordered_name_dtype_sha256'] = sha256(json_bytes(sorted(fields)))
        rec['schema_column_count'] = len(fields)
        rec['schema_source'] = str(path.relative_to(ROOT))
    for path, d in uci:
        targets = d.get('target_col') or []
        variables = d.get('variables') or []
        features = [v for v in variables if v.get('role', '').lower() == 'feature']
        declared = d.get('tasks') or []
        target_vars = [v for v in variables if v.get('role', '').lower() == 'target']
        numeric_target = len(target_vars) == 1 and target_vars[0].get('type') in ('Continuous', 'Integer')
        typ = 'REGRESSION' if 'Regression' in declared and 'Classification' not in declared and numeric_target else None
        rec = inv.record('uci:' + str(d['uci_id']), d['name'], 'UCI', path,
                         task_type=typ, target_column=targets[0] if len(targets) == 1 else None,
                         rows=integer(d.get('num_instances')), feature_count=integer(d.get('num_features')),
                         columns=integer(d.get('num_features')) + len(targets) if d.get('num_features') is not None else None,
                         numeric_feature_count=sum(v.get('type') in ('Continuous', 'Integer', 'Real') for v in features) if features else None,
                         categorical_feature_count=sum(v.get('type') in ('Categorical', 'Binary') for v in features) if features else None,
                         source_url=d.get('repository_url'), original_source=d.get('repository_url'),
                         publication=d.get('intro_paper'), domain=d.get('area'))
        rec['lineage_keys'] += [rec['canonical_dataset_id'], 'doi:' + d['dataset_doi'].lower()] if d.get('dataset_doi') else [rec['canonical_dataset_id']]
        rec['declared_tasks'] = declared
        rec['declared_targets'] = targets
        rec['target_schema'] = target_vars
        rec['dataset_characteristics'] = d.get('characteristics') or []
        rec['type_count_scope'] = 'UCI variables explicitly assigned Feature role'
        rec['schema_fingerprints'] = {
            'ordered_name_dtype_sha256': sha256(json_bytes([(v['name'], v.get('type'), v.get('role')) for v in variables])),
            'unordered_name_dtype_sha256': sha256(json_bytes(sorted((v['name'], v.get('type'), v.get('role')) for v in variables))),
        }
    for path in sorted((inputs / 'primary_reviews').glob('uci_*.json')):
        proof = inv.load(path, ['dataset license section and license URI; primary variable definitions only'])
        rec = inv.records[proof['dataset_id']]
        rec['documented_variable_names'] = re.findall(r'^\s*\d+\.\s+(.+?)\s+-\s+', proof.get('variable_info') or '', flags=re.M)
        if proof.get('dataset_license_section_present') and any('creativecommons.org/licenses/by/4.0' in u for u in proof.get('license_urls', [])):
            rec['license'] = 'CC BY 4.0'
            rec['license_status'] = 'VERIFIED_PRIMARY_SOURCE'
            rec['license_evidence'] = str(path.relative_to(ROOT))
    for path in sorted((inputs / 'label_evidence').glob('*.json')):
        evidence = inv.load(path, ['primary dataset class-definition sentences; performance sentences excluded'])
        inv.records[evidence['dataset_id']]['class_definition_evidence'] = str(path.relative_to(ROOT))
    path = HISTORY
    history = inv.load(path, ['training_seen_families', 'diagnostic_consumed_families', 'alias_contamination_quarantine'])
    for field, exposure in [('training_seen_families', 'HISTORICAL_STAGE3_TRAINING'), ('diagnostic_consumed_families', 'CONSUMED_DIAGNOSTIC')]:
        for name in history[field]:
            inv.record('historical:' + normalized(name), name, 'Vixana family manifest', path, exposure=exposure)
    path = BASE / 'sealed_v2_1_final/SEALED_TASK_MAP_V2.json'
    for d in inv.load(path, ['task_map: dataset identity, target, task, dimensions; metric names excluded'])['task_map']:
        source = str(d.get('benchmark_source', '')).upper()
        source_id = d.get('source_dataset_id')
        rid = ('openml:' if source_id and str(source_id).isdigit() and 'OPENML' in source else 'pmlb:') + str(source_id or d.get('dataset_name') or d['canonical_family_id'])
        rec = inv.record(rid, d.get('dataset_name') or d['canonical_family_id'], 'OpenML' if rid.startswith('openml:') else 'PMLB', path,
                         exposure='CONSUMED_DIAGNOSTIC', aliases=[d['canonical_family_id']], task_type=d.get('task_type'),
                         target_column=d.get('target_column'), rows=integer(d.get('rows')),
                         columns=integer(d.get('features')), class_count=integer(d.get('class_count')))
    path = BASE / 'sealed_v2_1_final/SEALED_DATASET_IDENTITY_MANIFEST.json'
    for d in inv.load(path, ['datasets: IDs, names, content/schema identity hashes only'])['datasets']:
        for rec in inv.records.values():
            if d['canonical_family_id'] in rec['aliases'] and 'CONSUMED_DIAGNOSTIC' in rec['exposures']:
                if d.get('content_hash'):
                    rec['content_fingerprints']['diagnostic_content_hash'] = d['content_hash']
                if d.get('schema_hash'):
                    rec['schema_fingerprints']['diagnostic_schema_hash'] = d['schema_hash']
    # Every acquired local development family is conservatively exposed, including
    # pilots/preflights and historical heldout partitions. No outcome files are read.
    for path in sorted(BASE.glob('foundation_5_10*/**/acquisition_manifest.json')):
        if any(part in path.parts for part in ('quarantine', 'source_snapshots')):
            continue
        for d in inv.load(path, ['datasets: family identity, target, task, dimensions, existing content fingerprints'])['datasets']:
            rid = 'openml:' + str(d['dataset_id'])
            used_for_modeling = path.parent.name in {'foundation_5_10', 'foundation_5_10b', 'foundation_5_10b_smoke', 'heldout_extension'}
            rec = inv.record(rid, d['dataset_name'], 'OpenML', path,
                             exposure='PRIOR_VIXANA_DEVELOPMENT' if used_for_modeling else 'PRIOR_IDENTITY_MATERIALIZATION', aliases=[d.get('family')],
                             task_type=d.get('task_type', '').upper(), target_column=d.get('target_attribute'))
            # Sampling changes row counts: retain full-source catalog dimensions.
            rec['materialized_rows'] = integer(d.get('row_count'))
            for key in ('feature_matrix_digest', 'source_content_multiset_digest'):
                if d.get(key):
                    rec['content_fingerprints']['foundation_materialization:' + key] = d[key]
    path = BASE / 'stage2_retraining_plan/OPENML_EXTERNAL_FAMILY_REGISTRY.json'
    for d in inv.load(path, ['families: dataset_id, dataset_name, canonical_family_id, task_type, family_status; evaluation counts excluded'])['families']:
        rid = 'openml:' + str(d['dataset_id'])
        inv.record(rid, d['dataset_name'], 'OpenML', path, exposure='STAGE2_OUTCOME_ACQUISITION', aliases=[d['canonical_family_id']], task_type=d.get('task_type'))
    path = BASE / 'stage2_retraining_plan/STAGE2_FAMILY_SPLIT_MANIFEST.json'
    splits = inv.load(path, ['train_families', 'val_families'])
    for name in splits['train_families'] + splits['val_families']:
        inv.record('historical:' + normalized(name), name, 'Vixana family manifest', path, exposure='STAGE2_OUTCOME_ACQUISITION')
    path = BASE / 'sealed_v2_1_final/SEALED_FAMILY_ROSTER.json'
    for d in inv.load(path, ['families: names and aliases'])['families']:
        rid = 'historical:' + normalized(d['canonical_family_id'])
        inv.record(rid, d.get('primary_name') or d['canonical_family_id'], 'Vixana family manifest', path,
                   aliases=d.get('aliases', []) + [d['canonical_family_id']], exposure='CONSUMED_DIAGNOSTIC')
    path = RESERVE
    inv.original_reserve = inv.load(path, ['families: authoritative protected identity only'])['families']
    for d in inv.original_reserve:
        rec = inv.record('openml:' + str(d['openml_dataset_id']), d['canonical_family_id'], 'OpenML', path,
                         exposure='EXISTING_UNTOUCHED_CONFIRMATORY', task_type=d['task_type'],
                         target_column=d.get('target_column'), rows=integer(d.get('rows')), columns=integer(d.get('features')),
                         feature_count=integer(d.get('features')) - 1 if d.get('features') else None,
                         class_count=integer(d.get('classes')), domain=d.get('domain'))
        rec['original_reserved_family_id'] = d['canonical_family_id']
    path = BASE / 'stage2_retraining_plan/DATASET_ALIAS_COLLISION_REPORT.json'
    aliases = inv.load(path, ['explicit_alias_dictionary: identity relationships only'])['explicit_alias_dictionary']
    for name, d in aliases.items():
        rid = 'openml:' + str(d['did'])
        inv.record(rid, name, 'OpenML', path, aliases=[d['canonical']])
    # Existing historical alias facts + source-specific generator variants.
    # These name classes are explicit reproducible rules; broad domain words
    # such as "credit" or "cancer" never collapse unrelated studies.
    groups = defaultdict(list)
    patterns = [r'^(?:delta)?ailerons$', r'^(?:delta)?elevators$', r'^puma\d+[a-z]*$', r'^kin\d+[a-z]*$', r'^waveform(?:\d+|(?:databasegenerator)?version\d+)?$']
    for rid, rec in inv.records.items():
        for name in rec['aliases']:
            n = normalized(re.sub(r'^\d+_', '', name))
            for pattern in patterns:
                if re.fullmatch(pattern, n):
                    groups[pattern].append(rid)
    for pattern, members in groups.items():
        members = sorted(set(members))
        for rid in members[1:]:
            inv.explicit_edges.append({'dataset_A': members[0], 'dataset_B': rid, 'relationship': 'RELATED_FAMILY', 'evidence': f'Documented named simulation/generator variant group {pattern}'})
    # Ensure referenced parents participate in transitive graph closure.
    for rec in list(inv.records.values()):
        for key in rec['lineage_keys']:
            if re.fullmatch(r'(?:openml|uci):\d+', key) and key not in inv.records:
                inv.record(key, key, 'OpenML' if key.startswith('openml:') else 'UCI', Path(ROOT / rec['metadata_sources'][0]))
        rec['lineage_keys'] = sorted(set(rec['lineage_keys']))
        rec['lineage_hints'] = sorted(set(rec['lineage_hints']) - set(rec['lineage_keys']))
        rec['aliases'] = sorted(set(rec['aliases']))
        rec['exposures'] = sorted(set(rec['exposures']))
    return inv


def apply_policy(inv, path):
    if not path.exists():
        return {'candidates': [], 'relationships': []}
    policy = inv.load(path, ['metadata identity reviews, task/target declarations, source license evidence'])
    for item in policy.get('candidates', []):
        rec = inv.records[item['dataset_id']]
        for key in ('task_type', 'target_column', 'class_count', 'domain', 'license', 'license_status', 'future_task_constraints', 'columns', 'feature_count'):
            if key in item:
                if key in {'columns', 'feature_count'} and rec.get(key) != item[key]:
                    rec['metadata_issues'].append({'field': key, 'prior': rec.get(key), 'observed': item[key],
                                                  'source': str(path.relative_to(ROOT)),
                                                  'resolution': item.get('metadata_resolution')})
                rec[key] = item[key]
                rec['field_provenance'][key] = str(path.relative_to(ROOT))
        rec['identity_review'] = item.get('identity_review')
        rec['selection_reason'] = item.get('selection_reason')
        rec['license_evidence'] = item.get('license_evidence')
        rec['rights_scope'] = item.get('rights_scope')
        rec['manual_review_reasons'] = item.get('manual_review_reasons', [])
    for edge in policy.get('relationships', []):
        inv.explicit_edges.append(edge)
    return policy


def inventory_documents(inputs, policy_path):
    inv = build_inventory(inputs)
    policy = apply_policy(inv, policy_path)
    records = sorted(inv.records.values(), key=lambda r: r['canonical_dataset_id'])
    edges = infer_edges(records, inv.explicit_edges)
    clusters = components(records, edges)
    for edge in edges:
        if edge['relationship'] == 'UNRESOLVED' and clusters[edge['dataset_A']] == clusters[edge['dataset_B']]:
            edge.update(relationship='RELATED_FAMILY', confidence='TRANSITIVE_CONFIRMED_COMPONENT',
                        manual_review_required=False, resolved_by_confirmed_component=True)
            edge['evidence'].append('A path of confirmed SAME_FAMILY/RELATED_FAMILY edges already puts both records in the same family cluster.')
    for rec in records:
        cid = clusters[rec['canonical_dataset_id']]
        rec['alias_cluster_id'] = cid
        rec['canonical_family_id'] = 'family:' + cid.split(':')[1]
        priority = ['EXISTING_UNTOUCHED_CONFIRMATORY', 'HISTORICAL_STAGE3_TRAINING', 'CONSUMED_DIAGNOSTIC']
        rec['existing_vixana_status'] = next((v for v in priority if v in rec['exposures']), 'NEW_CANDIDATE_DEVELOPMENT' if not rec['exposures'] else 'UNKNOWN')
    for edge in edges:
        a, b = clusters[edge['dataset_A']], clusters[edge['dataset_B']]
        edge['cluster_id'] = a if a == b else None
        edge['cluster_ids'] = sorted(set((a, b)))
    return inv, policy, records, edges, clusters


def summarize(ids, index):
    records = [index[rid] for rid in ids]
    def bucket(value, thresholds):
        return 'UNKNOWN' if value is None else 'SMALL' if value < thresholds[0] else 'MEDIUM' if value < thresholds[1] else 'LARGE'
    def composition(rec):
        a, b = rec['numeric_feature_count'], rec['categorical_feature_count']
        if a is None or b is None:
            return 'UNKNOWN'
        return 'NUMERIC_DOMINANT' if a > 2 * b else 'CATEGORICAL_DOMINANT' if b > 2 * a else 'MIXED'
    def count(fn):
        return dict(sorted(Counter(str(fn(r) if fn(r) is not None else 'UNKNOWN') for r in records).items()))
    return {'count': len(records), 'task_type': count(lambda r: r['task_type']),
            'row_buckets': count(lambda r: bucket(r['rows'], (1000, 10000))),
            'column_buckets': count(lambda r: bucket(r['feature_count'], (10, 50))),
            'source': count(lambda r: r['source']), 'composition': count(composition),
            'class_count': count(lambda r: r['class_count']), 'domain': count(lambda r: r['domain']),
            'bucket_definitions': {'rows': '<1000, 1000..9999, >=10000', 'features': '<10, 10..49, >=50'}}


def assemble(inputs, policy_path):
    inv, policy, records, edges, clusters = inventory_documents(inputs, policy_path)
    index = inv.records
    groups = defaultdict(list)
    for rid, cid in clusters.items():
        groups[cid].append(rid)
    exposed = {cid for rid, cid in clusters.items() if set(index[rid]['exposures']) & EXPOSED}
    hist = {cid for rid, cid in clusters.items() if 'HISTORICAL_STAGE3_TRAINING' in index[rid]['exposures']}
    diag = {cid for rid, cid in clusters.items() if 'CONSUMED_DIAGNOSTIC' in index[rid]['exposures']}
    uncertain = {clusters[e[k]] for e in edges if e['relationship'] == 'UNRESOLVED' for k in ('dataset_A', 'dataset_B')}
    originals = ['openml:' + str(d['openml_dataset_id']) for d in inv.original_reserve]
    original_clusters = Counter(clusters[rid] for rid in originals)
    original_checks = []
    for rid in originals:
        cid = clusters[rid]
        conflict = [x for x in groups[cid] if set(index[x]['exposures']) & EXPOSED]
        prior_materialization = any('PRIOR_IDENTITY_MATERIALIZATION' in index[x]['exposures'] for x in groups[cid])
        proof = inv.custody_evidence
        identity_only_resolved = (proof.get('dataset_id') == rid and proof.get('assessment') == 'RESOLVED_IDENTITY_ONLY_PREPARATION'
                                  and proof.get('preflight_frozen_before_evaluation') is True
                                  and proof.get('preflight_source_scores_admitted') == 0
                                  and proof.get('present_in_execution_rosters') == []
                                  and proof.get('subsequent_authoritative_reserve_outcome_status') == 'STRICTLY_PROHIBITED_AND_UNPERFORMED')
        status = 'COLLISION_FOUND' if conflict or original_clusters[cid] > 1 else 'UNRESOLVED' if cid in uncertain or (prior_materialization and not identity_only_resolved) else 'CLEAR'
        original_checks.append({'dataset_id': rid, 'original_family_id': index[rid]['original_reserved_family_id'],
                                'status': status, 'exposed_collision_members': conflict,
                                'intra_reserve_collision': original_clusters[cid] > 1, 'alias_cluster_id': cid})
        original_checks[-1]['prior_identity_materialization_observed'] = prior_materialization
        original_checks[-1]['prior_identity_materialization_requires_custody_review'] = prior_materialization and not identity_only_resolved
        original_checks[-1]['custody_adjudication'] = 'RESOLVED_IDENTITY_ONLY_PREPARATION' if identity_only_resolved else 'NO_ADJUDICATION_NEEDED'
    selected = []
    selected_per_task = Counter()
    occupied = set(original_clusters)
    checks = []
    for item in policy.get('candidates', []):
        rid = item['dataset_id']; rec = index[rid]; cid = clusters[rid]
        reasons = list(rec.get('manual_review_reasons', []))
        if cid in exposed: reasons.append('PREVIOUS_VIXANA_EXPOSURE')
        if cid in occupied: reasons.append('RESERVED_CLUSTER_COLLISION')
        if cid in uncertain: reasons.append('UNRESOLVED_ALIAS')
        if any('PRIOR_IDENTITY_MATERIALIZATION' in index[x]['exposures'] for x in groups[cid]):
            reasons.append('PRIOR_MATERIALIZATION_REQUIRES_CUSTODY_REVIEW')
        if rec['task_type'] not in TASKS or not rec['target_column']: reasons.append('UNRESOLVED_TASK_OR_TARGET')
        if rec['source'] == 'UCI':
            declared_task = 'Regression' if rec['task_type'] == 'REGRESSION' else 'Classification'
            if declared_task not in rec.get('declared_tasks', []): reasons.append('TASK_NOT_DECLARED_BY_PRIMARY_SOURCE')
            documented_targets = rec.get('declared_targets', []) + rec.get('documented_variable_names', [])
            if rec['target_column'] not in documented_targets: reasons.append('TARGET_NOT_IN_PRIMARY_SCHEMA')
        if not rec.get('identity_review'): reasons.append('SOURCE_IDENTITY_REVIEW_MISSING')
        allowed_license = rec['license_status'] in {'VERIFIED_PRIMARY_SOURCE', 'EXPLICIT_UPSTREAM_DECLARATION'}
        if rec['license_status'] == 'DECLARED_LICENSE_PENDING_PRIMARY_REVIEW' and item.get('license_pending_review_permitted'):
            allowed_license = True  # Explicit exception in the user's Phase-0 eligibility rule.
        if not allowed_license: reasons.append('LICENSE_PENDING_REVIEW')
        checks.append({'dataset_id': rid, 'admissible': not reasons, 'reasons': reasons, 'alias_cluster_id': cid})
        if not reasons and len(selected) < 30 and selected_per_task[rec['task_type']] < 10:
            selected.append(rid); occupied.add(cid)
            selected_per_task[rec['task_type']] += 1
            rec['existing_vixana_status'] = 'NEW_CANDIDATE_CONFIRMATORY'
        checks[-1]['selected'] = rid in selected
    reserve_ids = originals + selected
    family_checks = {v['dataset_id']: v['status'] for v in original_checks}
    families = []
    for rid in reserve_ids:
        r = index[rid]
        families.append({'family_id': r['canonical_family_id'], 'dataset_id': rid, 'source': r['source'],
                         'source_dataset_id': r['source_dataset_id'], 'display_name': r['display_name'],
                         'task_type': r['task_type'], 'target_column': r['target_column'],
                         'alias_cluster_id': clusters[rid], 'rows': r['rows'], 'feature_count': r['feature_count'],
                         'domain': r['domain'], 'license_status': r['license_status'],
                         'selection_reason': 'Retain authoritative original untouched reserve' if rid in originals else r['selection_reason'],
                         'contamination_status': family_checks.get(rid, 'CLEAR'),
                         'future_task_constraints': r.get('future_task_constraints', {}),
                         'reservation_origin': 'EXISTING_20' if rid in originals else 'NEW_PHASE0'} )
    # Pool members must have a defined target/task, documented license and source
    # identity, and no unresolved graph edge. Exposure is allowed for development.
    dev_candidates = [r for r in records if r['alias_cluster_id'] not in occupied | uncertain
                      and r['task_type'] in TASKS and r['target_column']
                      and r['license_status'] in {'VERIFIED_PRIMARY_SOURCE', 'EXPLICIT_UPSTREAM_DECLARATION'}
                      and r['lineage_keys'] and (set(r['exposures']) & EXPOSED or r.get('identity_review'))]
    dev_by_cluster = {}
    for r in sorted(dev_candidates, key=lambda r: (bool(r['exposures']), r['canonical_dataset_id']), reverse=True):
        dev_by_cluster[r['alias_cluster_id']] = r['canonical_dataset_id']
    dev_ids = sorted(dev_by_cluster.values())
    for rid in dev_ids: index[rid]['pool_assignment'] = 'DEVELOPMENT_POOL'
    registry = {'schema_version': '1.0.0', 'source_audit': sorted(inv.sources.values(), key=lambda s: s['path']),
                'datasets': records, 'development_pool_cluster_ids': sorted(dev_by_cluster),
                'development_pool_representative_ids': dev_ids,
                'identity_scope': 'Metadata and existing identity digests; graph components are not proof of statistical independence.',
                'model_performance_values_inspected': 0}
    counts = Counter(e['relationship'] for e in edges)
    summary = {'total_datasets_discovered': len(records), 'total_alias_components': len(groups),
               'source_identified_dataset_records': sum(r['record_kind']=='SOURCE_DATASET_REFERENCE' for r in records),
               'historical_family_reference_records': sum(r['record_kind']=='HISTORICAL_FAMILY_REFERENCE' for r in records),
               'total_independent_clusters': len(groups),
               'independence_scope': 'Provisional connected components, not certified independence for unreviewed records.',
               'certified_independent_clusters': None, 'same_family_edges': counts['SAME_FAMILY'],
               'related_family_edges': counts['RELATED_FAMILY'], 'independent_edges': counts['INDEPENDENT'],
               'unresolved_edges': counts['UNRESOLVED'],
               'existing_reserved_collisions_discovered': sum(v['status'] == 'COLLISION_FOUND' for v in original_checks),
               'existing_reserved_unresolved': sum(v['status'] == 'UNRESOLVED' for v in original_checks),
               'historical_training_collisions': len(occupied & hist), 'diagnostic_collisions': len(occupied & diag),
               'all_development_exposure_collisions': len(occupied & exposed)}
    summary.update(TRAIN_CONFIRM_CLUSTER_INTERSECTION=len(set(dev_by_cluster) & occupied),
                   DIAGNOSTIC_CONFIRM_CLUSTER_INTERSECTION=len(occupied & diag),
                   HISTORICAL_TRAIN_CONFIRM_CLUSTER_INTERSECTION=len(occupied & hist))
    contamination = {'schema_version': '1.0.0', 'summary': summary, 'edges': edges,
                     'unexamined_pairs': 'Not asserted INDEPENDENT; no positive signal is insufficient proof.',
                     'existing_reserved_checks': original_checks}
    manifest = {'schema_version': '1.0.0', 'existing_reserved_count': len(originals),
                'new_reserved_count': len(selected), 'total_reserved_count': len(families),
                'required_total': 50, 'families': families, 'candidate_checks': checks,
                'custody_note': 'Original 20 remain reserved even when flagged; flagged families cannot execute or be replaced automatically.'}
    diversity = {'DEVELOPMENT_POOL': summarize(dev_ids, index), 'CONFIRMATORY_RESERVE': summarize(reserve_ids, index),
                 'CURRENT_CLEAN_DEVELOPMENT_FAMILIES': len(dev_ids),
                 'ADDITIONAL_FAMILIES_NEEDED_TO_REACH_200': max(0, 200-len(dev_ids)),
                 'pool_scope': 'Metadata-screened potential families; prior exposure is permitted only in development.',
                 'gaps': ['Unreviewed source rights and task metadata remain outside the clean pool.',
                          'Domain metadata is incomplete for historical OpenML and PMLB records.',
                          'A connected-component count must not be presented as certified independence.']}
    queue = []
    for check in original_checks:
        if check['status'] != 'CLEAR': queue.append({'dataset_id': check['dataset_id'], 'priority': 'PROTECTED_FAMILY_STOP', 'reasons': [check['status']], 'evidence': check})
    for check in checks:
        if check['reasons']: queue.append({'dataset_id': check['dataset_id'], 'priority': 'NOMINATED_CANDIDATE', 'reasons': check['reasons']})
    for r in records:
        reasons = []
        if r['license_status'] in {'UNKNOWN', 'PENDING_REVIEW', 'DECLARED_LICENSE_PENDING_PRIMARY_REVIEW'}: reasons.append('UNCLEAR_LICENSE')
        if r['task_type'] not in TASKS: reasons.append('UNCLEAR_TASK')
        if not r['target_column']: reasons.append('UNCLEAR_TARGET')
        if any(not issue.get('resolution') for issue in r['metadata_issues']): reasons.append('METADATA_INCONSISTENCY')
        if r['alias_cluster_id'] in uncertain: reasons.append('UNRESOLVED_ALIAS_OR_SOURCE_RELATIONSHIP')
        if reasons: queue.append({'dataset_id': r['canonical_dataset_id'], 'priority': 'INVENTORY', 'reasons': reasons})
    errors = validate_documents(registry, contamination, manifest)
    if len(selected) < 30:
        status = 'BLOCKED_INSUFFICIENT_CLEAN_CONFIRMATORY_FAMILIES'
    elif summary['existing_reserved_collisions_discovered']:
        status = 'BLOCKED_EXISTING_RESERVED_COLLISION'
    elif summary['existing_reserved_unresolved']:
        status = 'BLOCKED_EXISTING_RESERVED_REVIEW'
    elif errors:
        status = 'BLOCKED_VALIDATION'
    else:
        status = 'PASS'
    manifest['status'] = status
    review = {'schema_version': '1.0.0', 'items': queue,
              'unique_dataset_records': len({x['dataset_id'] for x in queue}),
              'unique_alias_clusters': len({clusters[x['dataset_id']] for x in queue}),
              'selected_new_license_pending': [r for r in selected if index[r]['license_status']=='DECLARED_LICENSE_PENDING_PRIMARY_REVIEW']}
    return registry, contamination, manifest, diversity, review, errors


def write_snapshot(output, documents, *, finalize):
    output.mkdir(parents=True, exist_ok=True)
    if (output / 'PHASE0_SEAL_MANIFEST.json').exists():
        raise ValueError('Snapshot already sealed: use a new version and record human-reviewed replacement authority')
    if finalize:
        required = ('PHASE0_VALIDATION_REPORT.json', 'PHASE0_ACCESS_AUDIT.json', 'PHASE0_REVIEW.md', 'validation/UNIT_TESTS.txt')
        if any(not (output / name).is_file() for name in required):
            raise ValueError('Finalization requires completed validation, access-audit and review evidence')
        validation = json.loads((output/'PHASE0_VALIDATION_REPORT.json').read_text())
        if not validation.get('software_tests_passed') or validation.get('scientific_validation_errors') != documents[-1]:
            raise ValueError('Validation receipt does not match this snapshot')
    registry, contamination, manifest, diversity, review, errors = documents
    filenames = ['DATASET_REGISTRY.json', 'CONTAMINATION_REGISTRY.json', 'CONFIRMATORY_50_FAMILY_MANIFEST.json', 'PHASE0_FAMILY_DIVERSITY_REPORT.json', 'PHASE0_MANUAL_REVIEW_QUEUE.json']
    hashes = {}
    for name, doc in zip(filenames, documents[:5]):
        data = json_bytes(doc); (output / name).write_bytes(data); hashes[name] = sha256(data)
    if not finalize:
        return
    status = manifest['status']; summary = contamination['summary']
    original_issues = [x for x in contamination['existing_reserved_checks'] if x['status'] != 'CLEAR']
    pending_new = review['selected_new_license_pending']
    report = f'''# Modeling Dataset V2 Phase 0

MODELING_DATASET_V2_PHASE0 = {status}

This snapshot records {summary['total_datasets_discovered']} dataset identities in {summary['total_alias_components']} alias components. The component count is not a certification that every component is independent.

The registry contains {summary['source_identified_dataset_records']} source-identified
dataset records and {summary['historical_family_reference_records']} historical
family-reference nodes used to attach exposure where a source ID was absent.
Those reference nodes are not newly discovered physical datasets.

| Required answer | Result |
|---|---|
| SAME_FAMILY relationships | {summary['same_family_edges']} |
| RELATED_FAMILY relationships | {summary['related_family_edges']} |
| Unresolved relationships | {summary['unresolved_edges']} |
| Original reserved collisions | {summary['existing_reserved_collisions_discovered']} |
| Original reserved unresolved | {summary['existing_reserved_unresolved']} |
| All original 20 revalidated | {all(x['status']=='CLEAR' for x in contamination['existing_reserved_checks'])} |
| New clean families admitted | {manifest['new_reserved_count']} |
| Current reserved custody count | {manifest['total_reserved_count']} |
| Additional new clean families needed | {30-manifest['new_reserved_count']} |
| Reserve task distribution | {diversity['CONFIRMATORY_RESERVE']['task_type']} |
| Potential clean development clusters | {diversity['CURRENT_CLEAN_DEVELOPMENT_FAMILIES']} |
| Additional development clusters to 200 | {diversity['ADDITIONAL_FAMILIES_NEEDED_TO_REACH_200']} |
| Manual review queue entries | {len(review['items'])} |
| Unique records / clusters in review | {review['unique_dataset_records']} / {review['unique_alias_clusters']} |
| Newly reserved primary-license reviews pending | {len(pending_new)} |
| TRAIN_CONFIRM_CLUSTER_INTERSECTION | {summary['TRAIN_CONFIRM_CLUSTER_INTERSECTION']} |
| DIAGNOSTIC_CONFIRM_CLUSTER_INTERSECTION | {summary['DIAGNOSTIC_CONFIRM_CLUSTER_INTERSECTION']} |
| HISTORICAL_TRAIN_CONFIRM_CLUSTER_INTERSECTION | {summary['HISTORICAL_TRAIN_CONFIRM_CLUSTER_INTERSECTION']} |
| Model performance values inspected/mined | 0 |
| Candidate model fits | 0 |
| LLM training steps | 0 |
| Existing 20-family benchmark executions | 0 |
| GPU process interference | 0 |

Original families with a collision or unresolved relationship remain under custody, require human review, and must not execute or be automatically replaced. The manifest filename retains the requested target of 50; its actual count and status are explicit.

Scientific validation errors: {errors}.

Protected-family review evidence:

```json
{json.dumps(original_issues, indent=2)}
```

The earlier waveform-5000 identity materialization is documented in
`inputs/CUSTODY_REVIEW_EVIDENCE.json`. Its acquisition manifest declares
pre-evaluation freezing and zero source scores; the acquisition code separates
identity preparation from evaluation, and the dataset is absent from the later
execution rosters. The subsequent authoritative reserve declares outcome
inspection unperformed. These metadata facts resolve identity-only preparation
without treating it as model-selection exposure. A real exposure or unresolved
alias always overrides this adjudication. No original family was replaced.

The registry's source_audit lists every historical metadata source with its SHA256 and the fields used. Acquisition used only dataset identity APIs. No model scores or predictions were queried. The OpenML description parser extracts source identifiers only. Existing content/schema digests were reused with their declared scope; no protected raw data was profiled. Broad mainline test suites were not run because they can execute learners; Phase-0 validation uses synthetic identity fixtures only.

License evidence is attached per record. Unknown or ambiguous rights stay in the manual review queue. Historical blanket license approval claims were not treated as verified primary-source rights.

Newly reserved datasets with an explicit OpenML license declaration but pending
primary-source rights confirmation: {pending_new}. Their admission uses the
user's explicit Phase-0 clause allowing license-pending reservations. This is
not authorization to download or train on those datasets. The other new
reservations have primary UCI license evidence. Historical reserve license
metadata remains recorded separately and has not been silently upgraded.

All remaining discovery-only records are unverified acquisition leads. The
development count is a conservative metadata-screened count, not the number of
all potentially usable public families. Missing class-imbalance metadata was
not filled by profiling protected datasets. Temporal/grouped sources carry
future split-policy constraints; no execution policy has been authorized.

`PHASE0_ACCESS_AUDIT.json` discloses preliminary key-only probes, including one
mixed historical training manifest that was rejected as a source when metric
fields were found. No metric values from that file were surfaced or used.

Complete SHA256 values are in `PHASE0_SEAL_MANIFEST.json`; its own SHA256 is in
`PHASE0_SEAL_MANIFEST.sha256`. Software validation and source preservation are
recorded in `PHASE0_VALIDATION_REPORT.json` and `PHASE0_REVIEW.md`.

A sealed successful reserve may not be silently changed: replacements require a version bump, documented reason, new manifest hashes, and human review. A blocked snapshot is hash-frozen audit evidence and grants no execution authority.

STOP_MARKER = READY_FOR_HUMAN_REVIEW

NEXT_STEP = {'PHASE1_CANDIDATE_UNIVERSE_PILOT' if status == 'PASS' else 'RESOLVE_PHASE0_REVIEW_ITEMS'}
No future model execution is authorized by this snapshot.
'''
    report_path = output / 'PHASE0_REPORT.md'; report_path.write_text(report); hashes[report_path.name] = sha256(report_path.read_bytes())
    for name in ('PHASE0_VALIDATION_REPORT.json', 'PHASE0_ACCESS_AUDIT.json', 'PHASE0_REVIEW.md', 'validation/UNIT_TESTS.txt'):
        path = output / name
        if path.is_file():
            hashes[name] = sha256(path.read_bytes())
    seal = {'schema_version': '1.0.0', 'status': 'SEALED' if status == 'PASS' else 'BLOCKED_SNAPSHOT_HASHED',
            'phase0_status': status, 'creation_timestamp_utc': datetime.now(timezone.utc).isoformat(),
            'repository_commit_sha': subprocess.check_output(['git','rev-parse','HEAD'],cwd=ROOT,text=True).strip(),
            'artifact_sha256': hashes, 'number_of_datasets': len(registry['datasets']),
            'number_of_alias_clusters': summary['total_alias_components'],
            'number_of_confirmatory_families': manifest['total_reserved_count'],
            'task_distribution': diversity['CONFIRMATORY_RESERVE']['task_type'],
            'existing_20_ids': [f['dataset_id'] for f in manifest['families'] if f['reservation_origin']=='EXISTING_20'],
            'new_30_ids': [f['dataset_id'] for f in manifest['families'] if f['reservation_origin']=='NEW_PHASE0'],
            'manual_review_items': len(review['items']), 'scientific_validation_errors': errors,
            'source_tree_dirty': bool(subprocess.check_output(['git','status','--porcelain'],cwd=ROOT,text=True).strip()),
            'tool_sha256': {str(p.relative_to(ROOT)): sha256(p.read_bytes()) for p in sorted((ROOT/'scripts').glob('modeling_dataset_phase0*.py'))},
            'replacement_policy': 'Explicit version bump, documented reason, new hashes, human review. No silent overwrite.'}
    (output / 'PHASE0_SEAL_MANIFEST.json').write_bytes(json_bytes(seal))
    (output / 'PHASE0_SEAL_MANIFEST.sha256').write_text(sha256((output/'PHASE0_SEAL_MANIFEST.json').read_bytes())+'  PHASE0_SEAL_MANIFEST.json\n')
    # Only newly generated Phase-0 evidence gets write protection. Historical
    # input files elsewhere in the repository retain their original modes.
    for name in list(hashes) + ['PHASE0_SEAL_MANIFEST.json', 'PHASE0_SEAL_MANIFEST.sha256']:
        (output / name).chmod(0o444)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--inputs', type=Path, default=DEFAULT/'inputs')
    parser.add_argument('--policy', type=Path, default=DEFAULT/'inputs/SELECTION_POLICY.json')
    parser.add_argument('--output', type=Path, default=DEFAULT)
    parser.add_argument('--finalize', action='store_true')
    parser.add_argument('--validate', action='store_true')
    parser.add_argument('--allow-blocked', action='store_true')
    parser.add_argument('--verify-sources', action='store_true')
    args = parser.parse_args()
    if args.validate:
        errors = validate_bundle(args.output, require_complete=not args.allow_blocked, verify_sources=args.verify_sources, root=ROOT)
        print(json.dumps({'validation_errors': errors})); raise SystemExit(bool(errors))
    docs = assemble(args.inputs, args.policy)
    write_snapshot(args.output, docs, finalize=args.finalize)
    print(json.dumps({'status': docs[2]['status'], 'summary': docs[1]['summary'], 'reserved': docs[2]['total_reserved_count'], 'new': docs[2]['new_reserved_count'], 'validation_errors': docs[-1]}, sort_keys=True))


if __name__ == '__main__':
    main()
