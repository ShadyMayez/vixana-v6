import hashlib
import json
import os
from pathlib import Path
import shutil
import uuid

import pytest

from backend.automl.v6.rice_review import native as n
from backend.automl.v6.rice_review import whole_zip as w
from backend.automl.v6.rice_review.content import FEATURES, inspect_arff
from backend.automl.v6.stage2_governance.common import GovernanceError
from test_zip_gate import fixture, Stream


def synthetic_arff():
    header='@relation generated_rice_shape\n'+''.join('@attribute '+name+' REAL\n' for name in FEATURES)
    header+='@attribute Class {Cammeo,Osmancik}\n@data\n'
    return (header+''.join(','.join([str(i+1),*['1']*6,'Cammeo' if i%2 else 'Osmancik'])+'\n' for i in range(500))).encode()


def test_aggregate_inspection_synthetic_only():
    result=inspect_arff(synthetic_arff())
    assert result['records']==500 and result['feature_count']==7
    assert result['class_counts']=={'Osmancik':250,'Cammeo':250}
    assert result['physical_duplicate_groups']==result['logical_duplicate_groups']==0
    assert result['contradictory_feature_groups']==0 and result['source_reconstructed_exactly']
    assert sum(result['span_bytes'].values())==len(synthetic_arff())
    assert result['partitions_created'] is False


@pytest.mark.parametrize('old,new',[(b'Area REAL',b'Area STRING'),(b'Extent REAL',b'Identifier REAL'),
    (b'{Cammeo,Osmancik}',b'{A,B}'),(b'@attribute Area',b'@attribute "Area"'),
    (b'1,1,1,1,1,1,1,Osmancik',b'1,1,1,1,1,1,1,Other'),
    (b'1,1,1,1,1,1,1,Osmancik',b'NaN,1,1,1,1,1,1,Osmancik')])
def test_invalid_synthetic_content(old,new):
    with pytest.raises(GovernanceError): inspect_arff(synthetic_arff().replace(old,new,1))


def test_synthetic_duplicate_and_contradiction_census():
    raw=synthetic_arff().replace(b'2,1,1,1,1,1,1,Cammeo',b'1,1,1,1,1,1,1,Osmancik',1)
    result=inspect_arff(raw)
    assert result['physical_duplicate_groups']==result['logical_duplicate_groups']==1
    assert result['matching_label_duplicate_groups']==1
    raw=synthetic_arff().replace(b'2,1,1,1,1,1,1,Cammeo',b'1,1,1,1,1,1,1,Cammeo',1)
    result=inspect_arff(raw)
    assert result['contradictory_feature_groups']==1 and result['lineage_chain'] is None


@pytest.fixture
def custody():
    relative='artifacts/rice-review-synthetic-'+uuid.uuid4().hex
    root=Path(relative)
    root.mkdir(mode=0o700)
    fd=os.open(root,os.O_RDONLY|os.O_DIRECTORY)
    raw=fixture(arff=synthetic_arff())
    record=w.publish_stream(fd,Stream(raw),{}, {})
    os.close(fd)
    record.update(dataset_id='uci:545',source_kind='SYNTHETIC',root_relative=relative,
                  owner_decision=w.AUTHORIZATION,action='ZIP_NOTICE_REVIEW_ONLY')
    record['notice_review']={'archive_sha256':record['sha256'],
        'notice_sha256':hashlib.sha256(b'SYNTHETIC: cite the generated fixture.').hexdigest(),
        'finding':'NO_MATERIAL_CONFLICT'}
    try: yield record
    finally:
        shutil.rmtree(root)
        assert not root.exists()


@pytest.mark.parametrize('mode',['notice','content','digest','conflict','kernel_failure','timeout','output'])
def test_native_review_boundary(custody,mode):
    effective=mode
    if mode=='digest': custody['sha256']='0'*64;effective='notice'
    if mode=='conflict': custody['notice_review']['finding']='CONFLICT';effective='content'
    result=n.run_native_zip(effective,custody,timeout=1 if mode=='timeout' else 30)
    evidence=os.environ.get('VIXANA_RICE_EVIDENCE_DIR')
    if evidence:
        Path(evidence).mkdir(parents=True,exist_ok=True)
        (Path(evidence)/('native-synthetic-'+mode+'.json')).write_text(json.dumps(result,indent=2)+'\n')
    assert result['cleanup_verified'] and result['output_bytes']<=32768
    if mode in {'timeout','output'}:
        assert result['status']==('WALL_TIMEOUT' if mode=='timeout' else 'PARENT_OUTPUT_LIMIT'),result
    elif mode in {'digest','conflict','kernel_failure'}:
        assert result['returncode']==2,result
        body=json.loads(result['output'])
        assert body['status']=='RICE_REVIEW_REJECTED'
        assert body['code']=={'digest':'CUSTODY_DIGEST_MISMATCH','conflict':'NOTICE_RIGHTS_GATE_BLOCKED',
                              'kernel_failure':'LANDLOCK_UNAVAILABLE'}[mode]
    else:
        assert result['status']=='NATIVE_PATH_EXECUTED',result
        body=json.loads(result['output'])
        assert body['kernel_and_filesystem']['kernel']['memory.max']=='536870912'
        assert body['kernel_and_filesystem']['filesystem']['landlock_abi']>=9
        assert body['denials']=={'outside_read':'EACCES','custody_write':'EACCES','inherited_fd':'EBADF'}
        review=body['review']
        assert review['source_kind']=='SYNTHETIC' and review['custody_rechecked']
        assert review['arff_decompressed']==(mode=='content')
        assert review['new_training_examples_admitted']==0
        if mode=='content': assert review['content']['records']==500


@pytest.mark.parametrize('change', [{'dataset_id':'uci:544'},{'action':'ADMIT'},
    {'root_relative':'../../escape'}, {'source_kind':'PUBLISHER'}, {'filename':'../rice-distribution.zip'},
    {'canonicalization_version':'substitute/2'}, {'owner_decision':{'synthetic_authority':'test'}}])
def test_scope_and_path_reject_before_launch(custody,change,monkeypatch):
    custody.update(change)
    monkeypatch.setattr(n,'_run',lambda *a:pytest.fail('launched'))
    with pytest.raises(GovernanceError): n.run_native_zip('notice',custody)


@pytest.mark.parametrize('attack',['symlink','hardlink','truncate','replace'])
def test_inode_substitution_rejects_before_launch(custody,attack,monkeypatch):
    root=Path(custody['root_relative'])
    leaf=root/w.FILENAME
    if attack=='symlink':
        leaf.rename(root/'original.zip');leaf.symlink_to('original.zip')
    elif attack=='hardlink': os.link(leaf,root/'alias.zip')
    elif attack=='truncate': leaf.chmod(0o600);leaf.write_bytes(b'x')
    elif attack=='replace':
        raw=leaf.read_bytes();leaf.unlink();leaf.write_bytes(raw);leaf.chmod(0o400)
    monkeypatch.setattr(n,'_run',lambda *a:pytest.fail('launched'))
    with pytest.raises((GovernanceError,OSError)): n.run_native_zip('notice',custody)
