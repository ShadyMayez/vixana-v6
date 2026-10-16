"""Explicitly owner-authorized whole ZIP acquisition; no member decompression.

The owner decision label is a trusted-launcher scope check, not a bearer secret,
signature, independently authenticated attestation or Science credential.
Execute live calls under a <=30-second process supervisor, including DNS.
"""
import hashlib
import ipaddress
import os
import socket
import stat
import time
import uuid
from datetime import datetime, timezone
from urllib.parse import urlsplit

from backend.automl.v6.stage2_governance.common import require
from backend.automl.v6.controlled_review.linux import open_beneath
from backend.automl.v6.controlled_review.staging import identity, directory_identity
from .notice_transport import ARCHIVE, HOST, PublisherConnection, MAX_HEADERS
from .zip_gate import MAX_ZIP, inspect_structure

AUTHORIZATION='STAGE-2-RICE-SEALED-ZIP-NOTICE-AUTH'
FILENAME='rice-distribution.zip'


def authorize(decision, dataset='uci:545', action='ZIP_NOTICE_REVIEW_ONLY'):
    require(type(decision) is str and decision==AUTHORIZATION and
            dataset=='uci:545' and action=='ZIP_NOTICE_REVIEW_ONLY', 'OWNER_ZIP_SCOPE_REQUIRED')


def whole_headers(decision, url, status, headers):
    authorize(decision)
    require(url==ARCHIVE, 'SOURCE_NOT_ALLOWLISTED')
    require(sum(len(k)+len(v)+4 for k,v in headers)<=MAX_HEADERS, 'HTTP_HEADER_LIMIT')
    keys=[k.lower() for k,v in headers]
    require(len(keys)==len(set(keys)), 'DUPLICATE_HTTP_HEADER')
    h={k.lower():v.strip() for k,v in headers}
    require(status==200 and 'content-range' not in h, 'WHOLE_ZIP_RESPONSE_REQUIRED')
    require(h.get('content-encoding','identity')=='identity', 'HTTP_ENCODING_REJECTED')
    require(h.get('transfer-encoding','chunked')=='chunked' and
            not ('transfer-encoding' in h and 'content-length' in h), 'HTTP_FRAMING_REJECTED')
    require(h.get('content-type','application/zip').split(';')[0].lower() in
            {'application/zip','application/octet-stream','application/x-zip-compressed'}, 'ZIP_CONTENT_TYPE_REJECTED')
    if 'content-length' in h:
        require(h['content-length'].isascii() and h['content-length'].isdigit() and
                22<=int(h['content-length'])<=MAX_ZIP, 'TRANSFER_SIZE_LIMIT')
    return h


def publish_stream(root_fd, response, headers, receipt):
    """FD-anchored no-replace publication, with bounds even without length."""
    st=os.fstat(root_fd)
    require(stat.S_ISDIR(st.st_mode) and st.st_uid==os.getuid() and
            stat.S_IMODE(st.st_mode)==0o700, 'PRIVATE_CUSTODY_REQUIRED')
    root_identity=directory_identity(root_fd)
    temporary='.pending-'+uuid.uuid4().hex
    fd=os.open(temporary,os.O_RDWR|os.O_CREAT|os.O_EXCL|os.O_NOFOLLOW|os.O_CLOEXEC,0o600,dir_fd=root_fd)
    total=0
    hasher=hashlib.sha256()
    start=time.monotonic()
    published=False
    try:
        while True:
            require(time.monotonic()-start<30, 'TRANSFER_TOTAL_TIMEOUT')
            chunk=response.read1(min(16384,MAX_ZIP+1-total))
            if not chunk:
                break
            total+=len(chunk)
            receipt['body_bytes_read']=total
            require(total<=MAX_ZIP, 'TRANSFER_SIZE_LIMIT')
            hasher.update(chunk)
            view=memoryview(chunk)
            while view:
                written=os.write(fd,view)
                require(written>0,'SHORT_CUSTODY_WRITE')
                view=view[written:]
        require('content-length' not in headers or total==int(headers['content-length']), 'TRANSFER_TRUNCATED')
        require(total>=22,'TRANSFER_TRUNCATED')
        os.lseek(fd,0,os.SEEK_SET)
        raw=os.read(fd,MAX_ZIP+1)
        require(len(raw)==total and hashlib.sha256(raw).hexdigest()==hasher.hexdigest(), 'CUSTODY_DIGEST_MISMATCH')
        members=inspect_structure(raw)  # Metadata only; never decompress either member.
        os.fsync(fd)
        os.fchmod(fd,0o400)
        os.link(temporary,FILENAME,src_dir_fd=root_fd,dst_dir_fd=root_fd,follow_symlinks=False)
        published=True
        os.unlink(temporary,dir_fd=root_fd)
        os.fsync(root_fd)
        rebound=open_beneath(root_fd,FILENAME)
        try:
            require(identity(os.fstat(rebound))==identity(os.fstat(fd)), 'CUSTODY_REPLACED')
        finally:
            os.close(rebound)
        receipt.update(size=total,sha256=hasher.hexdigest(),filename=FILENAME,
                       file_identity=identity(os.fstat(fd)),root_identity=root_identity,
                       inventory=[{'name':m.name,'size':m.size,'compressed_size':m.compressed,
                                   'method':m.method,'crc32':f'{m.crc:08x}'} for m in members],
                       status='SEALED_ZIP_CUSTODY_RETAINED',member_decompression_performed=False)
        return receipt
    except BaseException:
        if published:
            # Remove only this operation's published inode, not a raced replacement.
            try:
                current=os.stat(FILENAME,dir_fd=root_fd,follow_symlinks=False)
                own=os.fstat(fd)
                if (current.st_dev,current.st_ino)==(own.st_dev,own.st_ino):
                    os.unlink(FILENAME,dir_fd=root_fd)
            except FileNotFoundError:
                pass
        raise
    finally:
        os.close(fd)
        try:
            os.unlink(temporary,dir_fd=root_fd)
        except FileNotFoundError:
            pass


def acquire(decision, root_fd, receipt):
    authorize(decision)  # Must precede DNS, socket and body access.
    receipt.update(dataset_id='uci:545',doi='10.24432/C5MW4Z',url=ARCHIVE,resolved_url=ARCHIVE,
                   owner_decision=decision,action='ZIP_NOTICE_REVIEW_ONLY',body_bytes_read=0,
                   started_at=datetime.now(timezone.utc).isoformat(),redirects_followed=0,
                   tls_hostname_verified=True,ambient_proxies=False,authority_claim='LOCAL_REVIEW_RECEIPT_ONLY')
    conn=response=None
    try:
        addresses=sorted({r[4][0] for r in socket.getaddrinfo(HOST,443,type=socket.SOCK_STREAM)})
        require(addresses and all(ipaddress.ip_address(a).is_global for a in addresses), 'NONPUBLIC_PUBLISHER_ADDRESS')
        conn=PublisherConnection(addresses[0],5)
        receipt['peer_address']=addresses[0]
        conn.request('GET',urlsplit(ARCHIVE).path,headers={'Accept-Encoding':'identity',
                     'User-Agent':'Vixana-Rice-Notice-Review/1','Connection':'close'})
        response=conn.getresponse()
        h=whole_headers(decision,ARCHIVE,response.status,response.getheaders())
        receipt['http_status']=response.status
        receipt['http_metadata']={k:v for k,v in h.items() if k in
                                 {'date','server','content-type','content-length','etag','last-modified','transfer-encoding'}}
        return publish_stream(root_fd,response,h,receipt)
    finally:
        if response is not None: response.close()
        if conn is not None: conn.close()
        receipt['finished_at']=datetime.now(timezone.utc).isoformat()
