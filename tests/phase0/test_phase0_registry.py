"""Synthetic identity fixtures only: these tests never import or fit learners."""
import copy
import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'scripts'))
from modeling_dataset_phase0_core import (
    components, fingerprint_table, infer_edges, json_bytes, overlap, sha256,
    validate_bundle, validate_documents,
)
from modeling_dataset_phase0 import Inventory, ROOT, write_snapshot


def fixture():
    records = [{'canonical_dataset_id': f'fixture:{i}', 'canonical_family_id': f'family:{i}',
                'display_name': f'dataset{i}', 'source': 'fixture', 'task_type': 'BINARY',
                'target_column': 'target', 'exposures': [], 'rows': 100 + i,
                'feature_count': 2, 'aliases': [], 'lineage_keys': []}
               for i in range(50)]
    clusters = components(records, [])
    for rec in records:
        rec['alias_cluster_id'] = clusters[rec['canonical_dataset_id']]
    registry = {'datasets': records, 'development_pool_cluster_ids': [], 'source_audit': []}
    contamination = {'edges': []}
    manifest = {'existing_reserved_count': 20, 'new_reserved_count': 30, 'total_reserved_count': 50,
                'families': [{'dataset_id': r['canonical_dataset_id'], 'family_id': r['canonical_family_id'],
                              'alias_cluster_id': r['alias_cluster_id'], 'task_type': 'BINARY',
                              'reservation_origin': 'EXISTING_20' if i < 20 else 'NEW_PHASE0',
                              'contamination_status': 'CLEAR'} for i, r in enumerate(records)]}
    return registry, contamination, manifest


class CustodyTests(unittest.TestCase):
    def test_valid_fifty(self):
        self.assertEqual(validate_documents(*fixture()), [])

    def test_duplicate_dataset_id(self):
        r, c, m = fixture(); r['datasets'].append(copy.deepcopy(r['datasets'][0]))
        self.assertIn('DUPLICATE_CANONICAL_DATASET_ID', validate_documents(r, c, m))

    def test_development_cluster_overlap(self):
        r, c, m = fixture(); r['development_pool_cluster_ids'] = [r['datasets'][0]['alias_cluster_id']]
        self.assertIn('TRAIN_CONFIRM_CLUSTER_INTERSECTION', validate_documents(r, c, m))

    def test_all_exposure_types_block_confirmation(self):
        for exposure in ('HISTORICAL_STAGE3_TRAINING', 'CONSUMED_DIAGNOSTIC', 'PRIOR_VIXANA_DEVELOPMENT', 'STAGE2_OUTCOME_ACQUISITION'):
            with self.subTest(exposure=exposure):
                r, c, m = fixture(); r['datasets'][0]['exposures'] = [exposure]
                self.assertIn('HISTORICAL_OR_DIAGNOSTIC_CONFIRM_CLUSTER_INTERSECTION', validate_documents(r, c, m))

    def test_duplicate_reservation(self):
        r, c, m = fixture(); m['families'][-1] = copy.deepcopy(m['families'][0])
        self.assertIn('DUPLICATE_RESERVED_FAMILY_OR_CLUSTER', validate_documents(r, c, m))

    def test_missing_task(self):
        r, c, m = fixture(); r['datasets'][0]['task_type'] = None
        self.assertIn('MISSING_TASK_TYPE', validate_documents(r, c, m))

    def test_target_substitution(self):
        r, c, m = fixture(); m['families'][0]['target_column'] = 'different_target'
        self.assertIn('RESERVE_TASK_TARGET_MISMATCH', validate_documents(r, c, m))

    def test_original_reserve_cannot_be_relabelled(self):
        r, c, m = fixture()
        for record in r['datasets'][:20]: record['exposures'] = ['EXISTING_UNTOUCHED_CONFIRMATORY']
        m['families'][0]['reservation_origin'] = 'NEW_PHASE0'
        self.assertIn('ORIGINAL_RESERVE_NOT_PRESERVED', validate_documents(r, c, m))

    def test_family_id_cannot_hide_distinct_components(self):
        r, c, m = fixture(); r['datasets'][1]['canonical_family_id'] = r['datasets'][0]['canonical_family_id']
        self.assertIn('CANONICAL_FAMILY_COMPONENT_MISMATCH', validate_documents(r, c, m))

    def test_sealed_snapshot_refuses_overwrite(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp); sentinel = path / 'PHASE0_SEAL_MANIFEST.json'; sentinel.write_text('original seal')
            with self.assertRaises(ValueError): write_snapshot(path, (), finalize=True)
            self.assertEqual(sentinel.read_text(), 'original seal')

    def test_incomplete_count(self):
        r, c, m = fixture(); m['families'].pop(); m['new_reserved_count'] = 29; m['total_reserved_count'] = 49
        self.assertIn('CONFIRMATORY_COUNT_NOT_50', validate_documents(r, c, m))

    def test_unresolved_edge_cannot_enter_confirmation(self):
        r, c, m = fixture(); c['edges'] = [{'dataset_A': 'fixture:0', 'dataset_B': 'fixture:1', 'relationship': 'UNRESOLVED'}]
        self.assertIn('UNRESOLVED_ALIAS_IN_CONFIRMATION', validate_documents(r, c, m))

    def test_transitive_family_union(self):
        r, _, _ = fixture()
        edges = [{'dataset_A': 'fixture:0', 'dataset_B': 'fixture:1', 'relationship': 'SAME_FAMILY'},
                 {'dataset_A': 'fixture:1', 'dataset_B': 'fixture:2', 'relationship': 'RELATED_FAMILY'}]
        result = components(r['datasets'], edges)
        self.assertEqual(result['fixture:0'], result['fixture:2'])
        self.assertNotEqual(result['fixture:0'], result['fixture:3'])

    def test_hash_tampering(self):
        r, c, m = fixture()
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp)
            docs = {'DATASET_REGISTRY.json': r, 'CONTAMINATION_REGISTRY.json': c,
                    'CONFIRMATORY_50_FAMILY_MANIFEST.json': m,
                    'PHASE0_FAMILY_DIVERSITY_REPORT.json': {}, 'PHASE0_MANUAL_REVIEW_QUEUE.json': {}}
            hashes = {}
            for name, value in docs.items():
                data = json_bytes(value); (path / name).write_bytes(data); hashes[name] = sha256(data)
            (path / 'PHASE0_REPORT.md').write_text('fixture only\n')
            hashes['PHASE0_REPORT.md'] = sha256((path / 'PHASE0_REPORT.md').read_bytes())
            seal = {'status': 'SEALED', 'artifact_sha256': hashes, 'number_of_datasets': 50, 'number_of_confirmatory_families': 50,
                    'number_of_alias_clusters': 50, 'task_distribution': {'BINARY': 50},
                    'existing_20_ids': [f'fixture:{i}' for i in range(20)],
                    'new_30_ids': [f'fixture:{i}' for i in range(20, 50)]}
            (path / 'PHASE0_SEAL_MANIFEST.json').write_bytes(json_bytes(seal))
            (path / 'PHASE0_SEAL_MANIFEST.sha256').write_text(sha256(json_bytes(seal))+'  PHASE0_SEAL_MANIFEST.json\n')
            self.assertEqual(validate_bundle(path), [])
            (path / 'PHASE0_REPORT.md').write_text('tampered\n')
            self.assertIn('INCORRECT_SHA256:PHASE0_REPORT.md', validate_bundle(path))
            (path / 'PHASE0_SEAL_MANIFEST.sha256').write_text('0'*64+'  PHASE0_SEAL_MANIFEST.json\n')
            self.assertIn('INCORRECT_SEAL_SHA256', validate_bundle(path))


class FingerprintTests(unittest.TestCase):
    def test_malformed_metadata_is_not_parsed_as_a_url(self):
        self.assertEqual(Inventory().lineage('http://[broken]\n[metadata description]'), [])

    def test_non_string_description_does_not_crash_discovery(self):
        inv = Inventory()
        rec = inv.add_openml({'id': '999', 'name': 'fixture', 'description': ['metadata']}, ROOT/'fixture.json')
        self.assertEqual(rec['canonical_dataset_id'], 'openml:999')

    def test_row_and_column_permutations(self):
        a = fingerprint_table(['a', 'b'], ['numeric', 'string'], [[1, 'x'], [2, 'y'], [1, 'x']])
        b = fingerprint_table(['b', 'a'], ['string', 'numeric'], [['y', 2], ['x', 1], ['x', 1]])
        self.assertEqual(a['content_multiset_sha256'], b['content_multiset_sha256'])
        self.assertEqual(a['schema_unordered_sha256'], b['schema_unordered_sha256'])
        self.assertNotEqual(a['schema_ordered_sha256'], b['schema_ordered_sha256'])

    def test_multiplicity_and_subset(self):
        a = fingerprint_table(['x'], ['numeric'], [[1], [1], [2]])
        b = fingerprint_table(['x'], ['numeric'], [[1], [2]])
        self.assertNotEqual(a['content_multiset_sha256'], b['content_multiset_sha256'])
        self.assertEqual(overlap(a, b)['smaller_table_containment'], 1)
        self.assertAlmostEqual(overlap(a, b)['row_jaccard'], 2 / 3)

    def test_typed_values(self):
        a = fingerprint_table(['x'], ['numeric'], [[1]])
        b = fingerprint_table(['x'], ['string'], [['1']])
        self.assertNotEqual(a['content_multiset_sha256'], b['content_multiset_sha256'])

    def test_protected_profile_refusal(self):
        with self.assertRaises(ValueError):
            fingerprint_table(['x'], ['numeric'], [[1]], protected=True)

    def test_misleading_name_can_be_adjudicated(self):
        r, _, _ = fixture(); two = r['datasets'][:2]
        two[0]['display_name'] = two[1]['display_name'] = 'misleading_name'
        explicit = [{'dataset_A': 'fixture:0', 'dataset_B': 'fixture:1', 'relationship': 'INDEPENDENT',
                     'evidence': 'Distinct source and content identity verified', 'override': True}]
        edges = infer_edges(two, explicit)
        self.assertEqual(edges[0]['relationship'], 'INDEPENDENT')
        result = components(two, edges)
        self.assertNotEqual(result['fixture:0'], result['fixture:1'])


if __name__ == '__main__':
    unittest.main()
