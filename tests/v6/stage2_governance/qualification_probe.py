"""Portable six-capability probe; all inputs/keys come from synthetic fixtures."""
from dataclasses import replace
import json
import tempfile
from .conftest import case
from .test_bridge_partition_pipeline import resign_inventory
from backend.automl.v6.stage2_governance.common import GovernanceError, canonical, digest, seal_test
from backend.automl.v6.stage2_governance.rights import validate_rights
from backend.automl.v6.stage2_governance.parser import parse_synthetic
from backend.automl.v6.stage2_governance.lineage import verify_lineage
from backend.automl.v6.stage2_governance.quarantine import read_synthetic_decoy
from backend.automl.v6.stage2_governance.bridge import verify_synthetic_non_overlap
from backend.automl.v6.stage2_governance.partition import seal_partitions, verify_partitions
from backend.automl.v6.stage2_governance.pipeline import qualify_synthetic


def main():
    c = case.__wrapped__()
    observations = []
    def reject(capability, action):
        try:
            action()
        except GovernanceError as exc:
            observations.append({'capability':capability, 'outcome':'REJECTED', 'code':exc.code, 'detail':str(exc)})
        else:
            raise AssertionError(f'{capability}: bypass succeeded')
    reject('rights', lambda: validate_rights(dict(c['descriptor'], license_id='CC-BY-4.0'), c['approval'], c['authority']))
    reject('parser', lambda: parse_synthetic(b'f1,f2,target\n"1,2,0', c['schema'], 'CSV'))
    reject('lineage', lambda: verify_lineage(c['parsed'], replace(c['ledger'], chain_head='0'*64)))
    with tempfile.TemporaryDirectory(prefix='vixana_stage2_decoy_') as root:
        reject('quarantine', lambda: read_synthetic_decoy(root, '../decoy'))
    env = json.loads(c['custody'].envelope_json)
    manifests = json.loads(c['custody'].source_manifests_json)
    collision = c['ledger'].rows[0].feature_digest
    env['inventory_payload']['physical_observations'][0]['canonical_feature_representation']['canonical_feature_hash'] = collision
    manifests['synth_reserved_fixture']['rows']['0']['canonical_feature_hash'] = collision
    custody, policy = resign_inventory(c, env, manifests)
    reject('frozen_bridge', lambda: verify_synthetic_non_overlap(c['parsed'], 'synth_prospective', custody, policy))
    sealed = seal_partitions(c['parsed'], c['ledger'], 'synth_prospective', 'fixed', c['authority'], c['key'])
    payload = json.loads(sealed.payload); payload['membership'].pop()
    forged = seal_test(payload, 'outer-partition', c['authority'], c['key'])
    reject('partitions', lambda: verify_partitions(forged, c['authority'], c['parsed'], c['ledger'], 'synth_prospective', 'fixed'))
    result = qualify_synthetic(c['raw'], c['schema'], c['descriptor'], c['approval'], c['authority'],
                               c['custody'], c['policy'], 'fixed', c['authority'], c['key'])
    observations.append({'capability':'integration', 'outcome':result.status,
                         'source_rights':result.source_rights, 'reserved_split_non_overlap':result.reserved_split_non_overlap,
                         'prospective_dataset_admission':result.prospective_dataset_admission,
                         'new_training_examples_admitted':result.new_training_examples_admitted})
    print(json.dumps(observations, indent=2))


if __name__ == '__main__':
    main()
