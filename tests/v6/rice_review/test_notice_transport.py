"""Synthetic HTTP fixtures only; no publisher requests or real observations."""
import socket

import pytest

from backend.automl.v6.rice_review import notice_transport as t
from backend.automl.v6.stage2_governance.common import GovernanceError


@pytest.mark.parametrize('url,kind,rng', [
    (t.LANDING.replace('545','544'),'landing',None),
    (t.ARCHIVE.replace('https:','http:'),'zip_metadata','bytes=-22'),
    (t.ARCHIVE+'?redirect=evil','zip_metadata','bytes=-22'),
    (t.ARCHIVE.replace(t.HOST,'evil.example'),'zip_metadata','bytes=-22'),
    (t.ARCHIVE,'zip_metadata',None),
    (t.ARCHIVE,'zip_metadata','bytes=0-100'),
    (t.ARCHIVE,'zip_metadata','bytes=-23'),
    (t.LANDING,'admit',None),
])
def test_narrow_request(url,kind,rng):
    with pytest.raises(GovernanceError,match='SOURCE_OR_RANGE_NOT_ALLOWLISTED'):
        t.validate_request(url,kind,rng)


def test_positive_range_header_control():
    assert t.validate_response(206,[('Content-Range','bytes 978-999/1000'),
                                    ('Content-Length','22')],'zip_metadata','bytes=-22')[0] == 22


@pytest.mark.parametrize('status,headers,code', [
    (200,[],'NOTICE_RANGE_UNSUPPORTED_BODY_NOT_READ'),
    (302,[('Location','https://evil.example')],'REDIRECT_NOT_ALLOWLISTED'),
    (302,[('Location',t.ARCHIVE)],'REDIRECT_NOT_ALLOWLISTED'),
    (206,[('Content-Range','bytes 0-21/1000'),('Content-Length','22')],'CONTENT_RANGE_MISMATCH'),
    (206,[('Content-Range','bytes 978-999/1000'),('Content-Length','23')],'RANGE_LENGTH_MISMATCH'),
    (206,[('Content-Range','bytes 978-999/1000'),('Content-Length','22'),('Transfer-Encoding','chunked')],'RANGE_LENGTH_MISMATCH'),
    (206,[('Content-Range','bytes 999978-999999/1000000')],'ARCHIVE_RANGE_LIMIT'),
    (206,[],'INVALID_CONTENT_RANGE'),
    (206,[('Content-Encoding','gzip')],'HTTP_ENCODING_REJECTED'),
    (206,[('Content-Length','22'),('content-length','22')],'DUPLICATE_HTTP_HEADER'),
    (206,[('X-Long','a'*16385)],'HTTP_HEADER_LIMIT'),
])
def test_response_fail_closed(status,headers,code):
    with pytest.raises(GovernanceError,match=code):
        t.validate_response(status,headers,'zip_metadata','bytes=-22')


class Response:
    def __init__(self,status,headers,chunks):
        self.status,self.headers,self.chunks = status,headers,iter(chunks)
        self.reads=0
        self.closed=False
    def getheaders(self): return self.headers
    def read1(self,size):
        self.reads+=1
        value=next(self.chunks,b'')
        assert len(value)<=size
        return value
    def close(self): self.closed=True


def install(monkeypatch,response):
    monkeypatch.setattr(socket,'getaddrinfo',lambda *a,**k:[(None,None,None,None,('128.195.10.252',443))])
    class Connection:
        def __init__(self,*a): self.closed=False
        def request(self,*a,**k): pass
        def getresponse(self): return response
        def close(self): self.closed=True
    monkeypatch.setattr(t,'PublisherConnection',Connection)


@pytest.mark.parametrize('status', [200,301,302,404,500])
def test_rejected_header_never_reads_body(monkeypatch,status):
    response=Response(status,[],[b'never read'])
    install(monkeypatch,response)
    receipt={}
    with pytest.raises(GovernanceError):
        t.retrieve(t.ARCHIVE,'zip_metadata','bytes=-22',receipt=receipt)
    assert response.reads == 0 and response.closed
    assert receipt['body_bytes_read'] == 0


def test_exact_metadata_body_positive(monkeypatch):
    response=Response(206,[('Content-Range','bytes 978-999/1000'),('Content-Length','22')],[b'x'*22])
    install(monkeypatch,response)
    assert t.retrieve(t.ARCHIVE,'zip_metadata','bytes=-22') == b'x'*22
    assert response.closed


def test_truncated_metadata(monkeypatch):
    response=Response(206,[('Content-Range','bytes 978-999/1000'),('Content-Length','22')],[b'x'])
    install(monkeypatch,response)
    with pytest.raises(GovernanceError,match='TRANSFER_TRUNCATED'):
        t.retrieve(t.ARCHIVE,'zip_metadata','bytes=-22')


def test_oversized_landing_header(monkeypatch):
    response=Response(200,[('Content-Type','text/html'),('Content-Length','524289')],[])
    install(monkeypatch,response)
    with pytest.raises(GovernanceError,match='TRANSFER_SIZE_LIMIT'):
        t.retrieve(t.LANDING,'landing')
    assert response.reads == 0


def test_streamed_size_limit(monkeypatch):
    response=Response(200,[('Content-Type','text/html')],[b'x'*16384]*32+[b'x'])
    install(monkeypatch,response)
    with pytest.raises(GovernanceError,match='TRANSFER_SIZE_LIMIT'):
        t.retrieve(t.LANDING,'landing')
    assert response.closed


def test_private_dns_rejected_before_connect(monkeypatch):
    monkeypatch.setattr(socket,'getaddrinfo',lambda *a,**k:[(None,None,None,None,('127.0.0.1',443))])
    monkeypatch.setattr(t,'PublisherConnection',lambda *a:pytest.fail('connected'))
    with pytest.raises(GovernanceError,match='NONPUBLIC_PUBLISHER_ADDRESS'):
        t.retrieve(t.LANDING,'landing')
