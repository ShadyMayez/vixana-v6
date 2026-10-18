"""R18 offline dependency assertions with repository-owned synthetic metadata."""
from importlib import metadata
import hashlib
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from packaging.markers import default_environment
from packaging.utils import canonicalize_name
from tools.release_engineering import dependency_closure as dep
from tools.release_engineering import dependency_audit as audit
from tools.release_engineering import release_engine as r


class FakeDist:
    def __init__(self, version, requires=(), python='>=3.12', files=()):
        self.version = version
        self.requires = list(requires)
        self.metadata = {'Requires-Python': python}
        self.files = list(files)
    def read_text(self, name):
        return 'Tag: py3-none-any\n' if name == 'WHEEL' else 'synthetic metadata'


def lookup(distributions):
    def get(name):
        try:
            return distributions[canonicalize_name(name)]
        except KeyError:
            raise metadata.PackageNotFoundError(name)
    return get


class MetadataGraphTests(unittest.TestCase):
    def test_offline_closure_resolves_extra_and_conflict(self):
        d = {'a': FakeDist('1.0', ['b>=2; extra == "x"', 'c>=1']),
             'b': FakeDist('1.0'), 'c': FakeDist('1.1')}
        result = dep.graph(['a[x]==1.0'], lookup(d))
        self.assertEqual(set(result['nodes']), {'a', 'b', 'c'})
        self.assertEqual(len(result['version_conflicts']), 1)
        self.assertEqual(result['version_conflicts'][0]['to'], 'b')

    def test_offline_closure_reports_missing(self):
        result = dep.graph(['a==1.0'], lookup({'a': FakeDist('1.0', ['absent>=1'])}))
        self.assertEqual([x['to'] for x in result['missing']], ['absent'])

    def test_cycle_terminates_and_later_extras_are_traversed(self):
        d = {'a': FakeDist('1', ['b', 'c; extra == "x"']),
             'b': FakeDist('1', ['a[x]']), 'c': FakeDist('1')}
        result = dep.graph(['a'], lookup(d))
        self.assertEqual(set(result['nodes']), {'a', 'b', 'c'})
        self.assertEqual(result['nodes']['a']['requested_extras'], ['x'])
        self.assertLess(result['edge_count'], 10)

    def test_generator_count_and_repeatability(self):
        d = lookup({'a': FakeDist('1')})
        lines = ['# ignored', '', 'a==1']
        self.assertEqual(dep.graph(iter(lines), d), dep.graph(lines, d))
        self.assertEqual(dep.graph(iter(lines), d)['direct_requirement_count'], 1)

    def test_environment_markers_and_python_incompatibility(self):
        env = {**default_environment(), 'python_full_version': '3.12.0', 'python_version': '3.12'}
        d = {'a': FakeDist('1', ['b; python_version < "3.13"'], python='>=3.13'), 'b': FakeDist('1')}
        result = dep.graph(['a', 'absent; python_version > "3.13"'], lookup(d), environment=env)
        self.assertEqual(set(result['nodes']), {'a', 'b'})
        self.assertEqual(result['python_incompatible'], [{'name': 'a', 'requires_python': '>=3.13'}])
        self.assertEqual(result['python'], '3.12.0')

    def test_wheel_metadata_is_observation_not_abi_approval(self):
        result = dep.graph(['a'], lookup({'a': FakeDist('1', files=['a.so', 'b.pyd', 'c.py'])}))
        node = result['nodes']['a']
        self.assertEqual(node['native_extension_file_count'], 2)
        self.assertEqual(node['wheel_tags'], ['py3-none-any'])
        self.assertEqual(node['metadata_sha256'], hashlib.sha256(b'synthetic metadata').hexdigest())
        self.assertIn('UNAPPROVED', result['lock_status'])

    def test_cli_refuses_hash_mismatch_before_metadata_lookup(self):
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / 'requirements.txt'
            path.write_text('not a valid requirement')
            result = subprocess.run([sys.executable, '-m', 'tools.release_engineering.dependency_closure',
                                     str(path), '--sha256', '0' * 64], capture_output=True, text=True)
            self.assertNotEqual(result.returncode, 0)
            self.assertIn('requirements hash mismatch', result.stderr)


class DeclarationInventoryTests(unittest.TestCase):
    def fixture(self, root):
        payload = b'# synthetic\na==1\nb>=2\n-r extra.txt\n'
        (root / 'requirements.txt').write_bytes(payload)
        row = {'path': 'requirements.txt', 'mode': '100644', 'blob': r.blob_oid(payload), 'sha256': r.digest(payload)}
        tree = r.tree_oid({'requirements.txt': row})
        spec = {'commit': '1' * 40, 'parent': '2' * 40, 'tree': tree, 'candidate_tree': tree,
                'candidate_count': 1, 'files': [{'path': row['path'], 'git_mode': row['mode'],
                                               'git_blob_sha': row['blob'], 'sha256': row['sha256']}]}
        return spec, {'commit': spec['commit'], 'tree': tree, 'files': [row]}

    def test_attested_inventory_and_missing_distribution(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            spec, att = self.fixture(root)
            def version(name):
                if name == 'a': return '1'
                raise metadata.PackageNotFoundError(name)
            result = audit.declaration_inventory(root, spec, att, dependency_files=['requirements.txt'],
                                                get_version=version, pinned=False)
            items = result['declarations']['requirements.txt']['items']
            self.assertTrue(items[0]['exact_pin'])
            self.assertIsNone(items[1]['host_metadata_version'])
            self.assertEqual(items[2]['parse'], 'UNRESOLVED')
            self.assertEqual(result['runtime_disposition'], 'BLOCKED_BY_DEPENDENCY_AND_CUSTODY')
            (root / 'requirements.txt').write_text('changed')
            with self.assertRaises(ValueError):
                audit.declaration_inventory(root, spec, att, dependency_files=['requirements.txt'],
                                            get_version=version, pinned=False)
