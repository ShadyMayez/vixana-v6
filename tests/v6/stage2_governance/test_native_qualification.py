"""Actual safe Fedora scopes; no simulated kernel successes or resource stress."""
import json
import os
from pathlib import Path
import pytest
from backend.automl.v6.stage2_governance.native import run_native, kernel_evidence, OUTPUT_BYTES


@pytest.mark.parametrize('mode,expected', [
    ('probe','NATIVE_EXECUTION_PASSED'),
    ('rice','NATIVE_EXECUTION_PASSED'),
    ('maximum','NATIVE_EXECUTION_PASSED'),
    ('csv','NATIVE_EXECUTION_PASSED'),
    ('timeout_probe','WALL_TIMEOUT'),
    ('output_probe','PARENT_OUTPUT_LIMIT'),
])
def test_native_generated_modes(mode, expected):
    result=run_native(mode,timeout=1.0 if mode=='timeout_probe' else 30.0)
    folder=os.environ.get('VIXANA_STAGE2_EVIDENCE_DIR')
    if folder:
        Path(folder).mkdir(parents=True,exist_ok=True)
        (Path(folder)/f'native-final-{mode}.json').write_text(json.dumps(result,indent=2)+'\n')
    assert result['cleanup_verified'],result
    assert result['output_bytes'] <= OUTPUT_BYTES
    assert result['status']==expected,result
    if expected=='NATIVE_EXECUTION_PASSED':
        evidence=json.loads(result['output'])
        assert evidence['kernel']['network_namespace']!=evidence['kernel']['parent_network_namespace']
        assert evidence['kernel']['memory.max']=='536870912'
        assert evidence['kernel']['memory.swap.max']=='0'
        assert evidence['kernel']['cpu.max']=='100000 100000'
        assert evidence['kernel']['pids.max']=='16'
        assert int(evidence['kernel']['memory.peak']) < 536870912
        assert 'oom_kill 0' in evidence['kernel']['memory.events']
        if evidence['qualification']:
            assert evidence['qualification']['prospective_dataset_admission']=='BLOCKED'
            assert evidence['qualification']['new_training_examples_admitted']==0


def test_wrong_scope_rejected_before_work():
    with pytest.raises(RuntimeError,match='CGROUP_IDENTITY_UNQUALIFIED'):
        kernel_evidence('vixana-stage2-never-launched.scope',os.readlink('/proc/self/ns/net'))


@pytest.mark.parametrize('mode,timeout',[('arbitrary-command',30),('probe',31),('probe',float('nan')),('probe',True)])
def test_no_arbitrary_native_command_or_budget(mode,timeout):
    with pytest.raises(ValueError,match='INVALID_NATIVE_QUALIFICATION_REQUEST'):
        run_native(mode,timeout)
