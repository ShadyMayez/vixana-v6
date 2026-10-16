import hashlib
import io
import os
import stat
import struct
import zipfile

import pytest

from backend.automl.v6.rice_review import zip_gate as z
from backend.automl.v6.rice_review import whole_zip as w
from backend.automl.v6.stage2_governance.common import GovernanceError


def fixture(notice=b'SYNTHETIC: cite the generated fixture.',arff=b'@relation synthetic\n',method=zipfile.ZIP_DEFLATED):
    out=io.BytesIO()
    with zipfile.ZipFile(out,'w',compression=method) as file:
        file.writestr(z.ARFF,arff)  # ARFF first physically, but notice must open first.
        file.writestr(z.NOTICE,notice)
    return out.getvalue()


@pytest.mark.parametrize('method',[zipfile.ZIP_STORED,zipfile.ZIP_DEFLATED])
def test_notice_first_positive(method,monkeypatch):
    opened=[]
    original=z._member_bytes
    def capture(raw,member):
        opened.append(member.name)
        return original(raw,member)
    monkeypatch.setattr(z,'_member_bytes',capture)
    gate=z.NoticeFirstZip(fixture(method=method))
    assert opened==[]
    with pytest.raises(GovernanceError,match='NOTICE_RIGHTS_GATE_BLOCKED'): gate.arff()
    notice=gate.notice()
    assert opened==[z.NOTICE]
    gate.record_notice_review(gate.archive_sha256,hashlib.sha256(notice).hexdigest(),'NO_MATERIAL_CONFLICT')
    assert gate.arff()==b'@relation synthetic\n'
    assert opened==[z.NOTICE,z.ARFF]
    assert gate.access_order==['NOTICE_CRC_VERIFIED','NOTICE_REVIEW_RECORDED','ARFF_CRC_VERIFIED']


@pytest.mark.parametrize('finding',['CONFLICT','AMBIGUOUS','',None])
def test_conflict_never_opens_arff(finding,monkeypatch):
    gate=z.NoticeFirstZip(fixture(notice=b'SYNTHETIC RESTRICTION: no reuse'))
    notice=gate.notice()
    monkeypatch.setattr(z,'_member_bytes',lambda *a:pytest.fail('ARFF opened'))
    with pytest.raises(GovernanceError):
        gate.record_notice_review(gate.archive_sha256,hashlib.sha256(notice).hexdigest(),finding)
    with pytest.raises(GovernanceError): gate.arff()


def test_rejected_recheck_clears_old_finding():
    gate=z.NoticeFirstZip(fixture())
    digest=hashlib.sha256(gate.notice()).hexdigest()
    gate.record_notice_review(gate.archive_sha256,digest,'NO_MATERIAL_CONFLICT')
    with pytest.raises(GovernanceError): gate.record_notice_review(gate.archive_sha256,digest,'CONFLICT')
    with pytest.raises(GovernanceError): gate.arff()


def test_wrong_notice_binding_and_unread_notice():
    gate=z.NoticeFirstZip(fixture())
    with pytest.raises(GovernanceError): gate.record_notice_review('0'*64,'0'*64,'NO_MATERIAL_CONFLICT')
    notice=gate.notice()
    with pytest.raises(GovernanceError): gate.record_notice_review('0'*64,hashlib.sha256(notice).hexdigest(),'NO_MATERIAL_CONFLICT')
    with pytest.raises(GovernanceError): gate.arff()
    with pytest.raises(GovernanceError,match='REVIEW_ONLY_ADMISSION_PROHIBITED'): gate.admit('synthetic-test-only')


@pytest.mark.parametrize('mutation', ['truncate','trailer','name','duplicate','encrypted','method','symlink','oversized','offset','local_crc','local_name','zip64','overlap'])
def test_malformed_archives(mutation):
    raw=bytearray(fixture())
    central=raw.index(b'PK\x01\x02')
    second=raw.index(b'PK\x01\x02',central+4)
    if mutation=='truncate': del raw[-1:]
    elif mutation=='trailer': raw.extend(b'bad')
    elif mutation=='name': raw[central+46]=ord('/')
    elif mutation=='duplicate':
        out=io.BytesIO()
        with pytest.warns(UserWarning):
            with zipfile.ZipFile(out,'w') as f:
                f.writestr(z.NOTICE,b'a');f.writestr(z.NOTICE,b'b')
        raw=bytearray(out.getvalue())
    elif mutation=='encrypted': struct.pack_into('<H',raw,central+8,1)
    elif mutation=='method': struct.pack_into('<H',raw,central+10,99)
    elif mutation=='symlink': struct.pack_into('<I',raw,central+38,(stat.S_IFLNK|0o777)<<16)
    elif mutation=='oversized': struct.pack_into('<I',raw,second+24,8193)
    elif mutation=='offset': struct.pack_into('<I',raw,central+42,len(raw))
    elif mutation=='local_crc': raw[14]^=1
    elif mutation=='local_name': raw[30]^=1
    elif mutation=='zip64': struct.pack_into('<H',raw,central+6,45)
    elif mutation=='overlap': struct.pack_into('<I',raw,second+42,0)
    with pytest.raises(GovernanceError): z.inspect_structure(bytes(raw))


def test_actual_notice_crc_corruption_rejects():
    raw=bytearray(fixture(method=zipfile.ZIP_STORED))
    member=next(m for m in z.inspect_structure(bytes(raw)) if m.name==z.NOTICE)
    raw[member.start]^=1
    gate=z.NoticeFirstZip(bytes(raw))
    with pytest.raises(GovernanceError,match='ZIP_MEMBER_CRC_OR_SIZE'): gate.notice()
    with pytest.raises(GovernanceError): gate.arff()


@pytest.mark.parametrize('decision',[None,'',object(),'STAGE-2-CONTROLLED-RICE-ACQUISITION-AND-CONTENT-REVIEW-AUTH'])
def test_new_auth_required(decision,monkeypatch):
    monkeypatch.setattr(w.socket,'getaddrinfo',lambda *a,**k:pytest.fail('DNS before authorization'))
    with pytest.raises(GovernanceError): w.acquire(decision,-1,{})


@pytest.mark.parametrize('status,headers',[(206,[]),(302,[]),(200,[('Content-Range','bytes 0-9/10')]),
    (200,[('Content-Length','524289')]),(200,[('Content-Length','10')]),
    (200,[('Content-Encoding','gzip')]),(200,[('Transfer-Encoding','chunked'),('Content-Length','100')]),
    (200,[('Content-Type','text/html')])])
def test_invalid_whole_responses(status,headers):
    with pytest.raises(GovernanceError): w.whole_headers(w.AUTHORIZATION,w.ARCHIVE,status,headers)


def test_200_exact_scope_and_missing_length():
    assert w.whole_headers(w.AUTHORIZATION,w.ARCHIVE,200,[])=={}
    with pytest.raises(GovernanceError): w.whole_headers(w.AUTHORIZATION,w.ARCHIVE+'?other',200,[])
    with pytest.raises(GovernanceError): w.authorize(w.AUTHORIZATION,dataset='uci:544')
    with pytest.raises(GovernanceError): w.authorize(w.AUTHORIZATION,action='ADMIT')


class Stream:
    def __init__(self,raw): self.stream=io.BytesIO(raw)
    def read1(self,n): return self.stream.read(n)


@pytest.mark.parametrize('length',[True,False])
def test_atomic_private_publication(tmp_path,length):
    tmp_path.chmod(0o700)
    fd=os.open(tmp_path,os.O_RDONLY|os.O_DIRECTORY)
    try:
        raw=fixture()
        result=w.publish_stream(fd,Stream(raw),{'content-length':str(len(raw))} if length else {},{})
        assert result['sha256']==hashlib.sha256(raw).hexdigest()
        assert (tmp_path/w.FILENAME).read_bytes()==raw
        assert stat.S_IMODE((tmp_path/w.FILENAME).stat().st_mode)==0o400
        with pytest.raises(FileExistsError): w.publish_stream(fd,Stream(raw),{}, {})
        assert (tmp_path/w.FILENAME).read_bytes()==raw
        assert [p.name for p in tmp_path.iterdir()]==[w.FILENAME]
    finally: os.close(fd)


@pytest.mark.parametrize('attack',['oversized','truncated','length_mismatch','bad_zip'])
def test_transfer_failure_cleans_partial(tmp_path,attack):
    tmp_path.chmod(0o700)
    fd=os.open(tmp_path,os.O_RDONLY|os.O_DIRECTORY)
    raw=fixture()
    headers={}
    if attack=='oversized': raw=b'x'*(w.MAX_ZIP+1)
    elif attack=='truncated': raw=raw[:-1]
    elif attack=='length_mismatch': headers={'content-length':str(len(raw)+1)}
    elif attack=='bad_zip': raw=b'x'*100
    try:
        with pytest.raises(GovernanceError): w.publish_stream(fd,Stream(raw),headers,{})
        assert list(tmp_path.iterdir())==[]
    finally: os.close(fd)


def test_streaming_data_descriptor_supported():
    class Nonseekable(io.BytesIO):
        def seek(self,*a): raise io.UnsupportedOperation()
    out=Nonseekable()
    with zipfile.ZipFile(out,'w',compression=zipfile.ZIP_DEFLATED) as f:
        f.writestr(z.NOTICE,b'synthetic citation')
        f.writestr(z.ARFF,b'synthetic observations')
    gate=z.NoticeFirstZip(out.getvalue())
    assert gate.notice()==b'synthetic citation'
