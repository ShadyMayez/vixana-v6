"""Native Landlock/openat2/cgroup paths; failures are not mocked or skipped."""
import json
import os
from pathlib import Path
import pytest
from backend.automl.v6.controlled_review.native import run_native_review


@pytest.mark.parametrize('mode',['review','rice','modified','kernel_failure','timeout','output'])
def test_native_staged_review(mode):
    result=run_native_review(mode,timeout=1.0 if mode=='timeout' else 30)
    folder=os.environ.get('VIXANA_CONTROLLED_EVIDENCE_DIR')
    if folder:
        Path(folder).mkdir(parents=True,exist_ok=True)
        (Path(folder)/f'native-final-{mode}.json').write_text(json.dumps(result,indent=2)+'\n')
    assert result['cleanup_verified'] and result['scratch_removed'],result
    assert result['output_bytes']<=32768
    if mode in ('timeout','output'):
        assert result['status']==('WALL_TIMEOUT' if mode=='timeout' else 'PARENT_OUTPUT_LIMIT'),result
        return
    assert result['status']=='NATIVE_PATH_EXECUTED',result
    body=json.loads(result['output'])
    if mode=='kernel_failure':
        assert body['status']=='KERNEL_SETUP_REJECTED' and body['parser_executed'] is False
        return
    assert body['kernel_and_filesystem']['filesystem']['landlock_abi']>=9
    assert body['kernel_and_filesystem']['kernel']['memory.max']=='536870912'
    assert body['kernel_and_filesystem']['kernel']['memory.swap.max']=='0'
    assert body['kernel_and_filesystem']['kernel']['cpu.max']=='100000 100000'
    assert body['kernel_and_filesystem']['kernel']['pids.max']=='16'
    assert body['actual_denials']=={'outside_read':13,'symlink_outside_read':13,'staging_write':13,
                                    'inherited_data_fd_closed':9,'descendant_outside_read':'EACCES'}
    review=body['review']
    if mode=='modified':
        assert review['status']=='REVIEW_REJECTED',body
    else:
        assert review['status']=='SYNTHETIC_CONTROLLED_REVIEW_QUALIFIED',body
        assert review['physical_rows']==(3810 if mode=='rice' else 500)
        assert sum(review['span_byte_counts'].values())==(417600 if mode=='rice' else 7060)
        assert review['prospective_dataset_admission']=='BLOCKED'
        assert review['source_rights']=='UNVERIFIED' and review['physical_row_hr1']=='NOT_ACCEPTED'
    assert review['new_training_examples_admitted']==0
