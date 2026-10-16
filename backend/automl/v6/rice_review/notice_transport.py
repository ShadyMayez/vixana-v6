"""Bounded publisher metadata transport. Never follows redirects or fetches ARFF.

ZIP access is restricted to the 22-byte end-of-central-directory probe.
A full-body response is rejected before application body reads. No member
retrieval is implemented; this gate cannot retrieve the dataset or a notice.
"""
import hashlib
import http.client
import ipaddress
import re
import socket
import ssl
import time
from datetime import datetime, timezone
from urllib.parse import urlsplit

from backend.automl.v6.stage2_governance.common import GovernanceError, require

LANDING = 'https://archive.ics.uci.edu/dataset/545/rice'
ARCHIVE = 'https://archive.ics.uci.edu/static/public/545/rice+cammeo+and+osmancik.zip'
HOST = 'archive.ics.uci.edu'
MAX_ARCHIVE = 524288
MAX_HEADERS = 16384


def validate_request(url, kind, byte_range=None):
    require((kind == 'landing' and url == LANDING and byte_range is None) or
            (kind == 'zip_metadata' and url == ARCHIVE and
             byte_range == 'bytes=-22'),
            'SOURCE_OR_RANGE_NOT_ALLOWLISTED')


def validate_response(status, headers, kind, byte_range=None):
    """Pure header gate, called before the first response-body read."""
    require(sum(len(k)+len(v)+4 for k,v in headers) <= MAX_HEADERS, 'HTTP_HEADER_LIMIT')
    names = [k.lower() for k,v in headers]
    require(len(names) == len(set(names)), 'DUPLICATE_HTTP_HEADER')
    h = dict((k.lower(),v.strip()) for k,v in headers)
    require(not 300 <= status < 400, 'REDIRECT_NOT_ALLOWLISTED')
    require(h.get('content-encoding', 'identity') == 'identity', 'HTTP_ENCODING_REJECTED')
    if kind == 'landing':
        require(status == 200 and h.get('content-type','').startswith('text/html'),
                'LANDING_RESPONSE_REJECTED')
        limit = MAX_ARCHIVE
    else:
        require(status == 206, 'NOTICE_RANGE_UNSUPPORTED_BODY_NOT_READ')
        match = re.fullmatch(r'bytes ([0-9]+)-([0-9]+)/([0-9]+)', h.get('content-range',''))
        require(match is not None, 'INVALID_CONTENT_RANGE')
        start, end, total = map(int, match.groups())
        require(22 <= total <= MAX_ARCHIVE and 0 <= start <= end < total, 'ARCHIVE_RANGE_LIMIT')
        require(byte_range == 'bytes=-22', 'SOURCE_OR_RANGE_NOT_ALLOWLISTED')
        expected = (total-22,total-1)
        require((start,end) == expected, 'CONTENT_RANGE_MISMATCH')
        limit = end-start+1
        require('content-length' in h and h['content-length'].isdigit() and
                int(h['content-length']) == limit and 'transfer-encoding' not in h,
                'RANGE_LENGTH_MISMATCH')
    if 'content-length' in h:
        require(h['content-length'].isdigit() and 0 < int(h['content-length']) <= limit,
                'TRANSFER_SIZE_LIMIT')
    return limit, h


class PublisherConnection(http.client.HTTPSConnection):
    """Use a prevalidated public address while retaining publisher TLS identity."""
    def __init__(self, address, timeout):
        super().__init__(HOST, timeout=timeout, context=ssl.create_default_context())
        self.address = address

    def connect(self):
        raw = socket.create_connection((self.address, 443), self.timeout)
        try:
            self.sock = self._context.wrap_socket(raw, server_hostname=HOST)
        except BaseException:
            raw.close()
            raise


def retrieve(url, kind, byte_range=None, *, receipt=None):
    """Call in a supervisor with a <=30s wall deadline (DNS is blocking libc)."""
    validate_request(url, kind, byte_range)
    receipt = receipt if receipt is not None else {}
    receipt.update(url=url, resolved_url=url, kind=kind, requested_range=byte_range,
                   started_at=datetime.now(timezone.utc).isoformat(), body_bytes_read=0,
                   tls_hostname_verification=True, ambient_proxies=False, redirects_followed=0)
    start = time.monotonic()
    addresses = sorted({r[4][0] for r in socket.getaddrinfo(HOST,443,type=socket.SOCK_STREAM)})
    require(addresses and all(ipaddress.ip_address(a).is_global for a in addresses), 'NONPUBLIC_PUBLISHER_ADDRESS')
    # One connection; no unbounded fallback/retry or DNS re-resolution.
    conn = PublisherConnection(addresses[0], min(5, max(.01,30-(time.monotonic()-start))))
    receipt['peer_address'] = addresses[0]
    response = None
    try:
        headers = {'Accept-Encoding':'identity', 'User-Agent':'Vixana-Rice-Notice-Review/1', 'Connection':'close'}
        if byte_range:
            headers['Range'] = byte_range
        conn.request('GET', urlsplit(url).path, headers=headers)
        response = conn.getresponse()
        received_headers = response.getheaders()
        receipt['http_status'] = response.status
        receipt['http_metadata'] = {k.lower():v for k,v in received_headers
                                    if k.lower() in {'date','server','content-type','content-length',
                                                     'content-range','etag','last-modified','accept-ranges'}}
        limit,h = validate_response(response.status,received_headers,kind,byte_range)
        raw = bytearray()
        while True:
            require(time.monotonic()-start < 30, 'TRANSFER_TOTAL_TIMEOUT')
            data = response.read1(min(16384,limit+1-len(raw)))
            if not data:
                break
            raw.extend(data)
            receipt['body_bytes_read'] = len(raw)
            require(len(raw) <= limit, 'TRANSFER_SIZE_LIMIT')
        require('content-length' not in h or len(raw) == int(h['content-length']), 'TRANSFER_TRUNCATED')
        require(kind == 'landing' or len(raw) == limit, 'TRANSFER_TRUNCATED')
        receipt.update(sha256=hashlib.sha256(raw).hexdigest(),status='RETRIEVED')
        return bytes(raw)
    except GovernanceError as exc:
        receipt['status'] = exc.code
        raise
    finally:
        if response is not None:
            response.close()
        conn.close()
        receipt.update(finished_at=datetime.now(timezone.utc).isoformat(),wall_seconds=time.monotonic()-start)
