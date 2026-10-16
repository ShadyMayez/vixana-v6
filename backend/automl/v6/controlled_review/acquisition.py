"""Offline policy validators only. This module contains no network client."""
from urllib.parse import urlsplit
import re
from backend.automl.v6.stage2_governance.common import GovernanceError, require


def validate_https_resource(url, approved_exact_url):
    require(type(url) is str and type(approved_exact_url) is str and len(url) <= 2048,
            'INVALID_SOURCE_URL')
    require(url == approved_exact_url, 'SOURCE_NOT_ALLOWLISTED')
    parsed = urlsplit(url)
    require(parsed.scheme == 'https' and parsed.hostname == 'archive.ics.uci.edu' and
            parsed.netloc == 'archive.ics.uci.edu' and parsed.username is None and
            not parsed.fragment and not parsed.query and '%' not in parsed.path and
            '\\' not in url and all(ord(c) > 32 for c in url), 'UNSAFE_SOURCE_URL')
    require(parsed.path.startswith('/') and all(p not in ('.','..') for p in parsed.path.split('/')),
            'UNSAFE_SOURCE_URL')
    return url


def validate_redirect(*args, **kwargs):
    raise GovernanceError('REDIRECT_NOT_AUTHORIZED')


def validate_archive_inventory(members):
    """Review descriptors, never extract. Actual future ZIP headers need binding."""
    require(type(members) is list and 0 < len(members) <= 4, 'ARCHIVE_MEMBER_LIMIT')
    seen = set()
    total = 0
    for item in members:
        require(type(item) is dict and set(item) == {'name','size','compressed_size','kind','encrypted'},
                'INVALID_ARCHIVE_MEMBER')
        name = item['name']
        require(type(name) is str and re.fullmatch(r'[A-Za-z0-9_-]{1,64}\.(arff|csv|txt)',name),
                'ARCHIVE_PATH_REJECTED')
        require(name.casefold() not in seen, 'DUPLICATE_ARCHIVE_MEMBER')
        seen.add(name.casefold())
        require(item['kind'] == 'regular' and item['encrypted'] is False, 'ARCHIVE_TYPE_REJECTED')
        require(type(item['size']) is int and type(item['compressed_size']) is int and
                0 < item['size'] <= 524288 and 0 < item['compressed_size'] <= 524288 and
                item['size'] <= item['compressed_size'] * 100, 'ARCHIVE_SIZE_REJECTED')
        if name.endswith('.txt'):
            require(item['size'] <= 8192, 'ARCHIVE_NOTICE_LIMIT')
        total += item['size']
    require(total <= 524288 + 8192, 'ARCHIVE_TOTAL_LIMIT')
    return {'status': 'LOCAL_INVENTORY_POLICY_ONLY', 'members': len(members), 'bytes': total, 'extraction_enabled': False}


def acquire_live_source(*args, **kwargs):
    raise GovernanceError('REAL_ACQUISITION_NOT_AUTHORIZED')
