"""Small non-extracting ZIP reader. Structure first, notice before ARFF.

CRC agreement is checked structurally up front; actual member CRCs are checked
only when that member is decompressed. ARFF CRC cannot be measured before the
notice gate without violating notice-first access.
"""
import hashlib
import stat
import struct
import zlib
from dataclasses import dataclass

from backend.automl.v6.stage2_governance.common import require

NOTICE = 'Citation_Request.txt'
ARFF = 'Rice_Cammeo_Osmancik.arff'
MAX_ZIP = 524288
MAX_NOTICE = 8192


@dataclass(frozen=True)
class Member:
    name: str
    method: int
    crc: int
    compressed: int
    size: int
    start: int
    end: int


def _extras(raw):
    require(len(raw) <= 1024, 'ZIP_EXTRA_LIMIT')
    offset = 0
    seen = set()
    while offset < len(raw):
        require(offset+4 <= len(raw), 'ZIP_EXTRA_TRUNCATED')
        kind,size = struct.unpack_from('<HH',raw,offset)
        offset += 4
        require(kind in {0x5455,0x7875,0x000a} and kind not in seen,
                'ZIP_UNSUPPORTED_EXTRA')
        seen.add(kind)
        require(offset+size <= len(raw), 'ZIP_EXTRA_TRUNCATED')
        offset += size


def inspect_structure(raw):
    require(type(raw) is bytes and 22 <= len(raw) <= MAX_ZIP, 'ZIP_SIZE_LIMIT')
    end = raw.rfind(b'PK\x05\x06', max(0,len(raw)-8214))
    require(end >= 0 and end+22 <= len(raw), 'ZIP_EOCD_MISSING')
    sig,disk,cd_disk,on_disk,count,cd_size,cd_offset,comment = struct.unpack_from('<4s4H2IH',raw,end)
    require(disk == cd_disk == 0 and on_disk == count == 2 and comment <= 8192 and
            end+22+comment == len(raw) and cd_offset+cd_size == end, 'ZIP_EOCD_INVALID')
    require(0 < cd_offset < end and 0 < cd_size <= 4096, 'ZIP_DIRECTORY_LIMIT')
    entries=[]
    cursor=cd_offset
    names=set()
    for _ in range(count):
        require(cursor+46 <= end, 'ZIP_CENTRAL_TRUNCATED')
        fields=struct.unpack_from('<4s6H3I5H2I',raw,cursor)
        (sig,made,needed,flags,method,tm,dt,crc,compressed,size,nlen,xlen,clen,disk,internal,external,local)=fields
        require(sig == b'PK\x01\x02' and needed <= 20 and flags & ~0x808 == 0 and
                method in {0,8} and disk == 0 and internal in {0,1}, 'ZIP_UNSUPPORTED_FEATURE')
        require(0 < nlen <= 64 and xlen <= 1024 and clen <= 1024 and
                cursor+46+nlen+xlen+clen <= end, 'ZIP_CENTRAL_TRUNCATED')
        name_bytes=raw[cursor+46:cursor+46+nlen]
        require(name_bytes in {NOTICE.encode(),ARFF.encode()}, 'ZIP_UNEXPECTED_MEMBER')
        name=name_bytes.decode('ascii')
        require(name not in names, 'ZIP_DUPLICATE_MEMBER')
        names.add(name)
        mode=external >> 16
        require(stat.S_IFMT(mode) in {0,stat.S_IFREG} and not external & 0x10,
                'ZIP_UNSAFE_INODE')
        limit=MAX_NOTICE if name == NOTICE else MAX_ZIP
        require(0 < size <= limit and 0 < compressed <= MAX_ZIP and
                size <= compressed*100, 'ZIP_EXPANSION_LIMIT')
        _extras(raw[cursor+46+nlen:cursor+46+nlen+xlen])
        require(0 <= local < cd_offset and local+30 <= cd_offset, 'ZIP_LOCAL_OFFSET')
        lsig,ln,lf,lm,lt,ld,lc,lcs,ls,lnlen,lxlen=struct.unpack_from('<4s5H3I2H',raw,local)
        require(lsig == b'PK\x03\x04' and (ln,lf,lm,lt,ld)==(needed,flags,method,tm,dt)
                and lnlen==nlen and lxlen<=1024 and local+30+nlen+lxlen<=cd_offset,
                'ZIP_LOCAL_MISMATCH')
        require(raw[local+30:local+30+nlen] == name_bytes, 'ZIP_LOCAL_NAME_MISMATCH')
        _extras(raw[local+30+nlen:local+30+nlen+lxlen])
        require((lc,lcs,ls)==(crc,compressed,size) or
                (flags & 8 and (lc,lcs,ls)==(0,0,0)), 'ZIP_LOCAL_SIZE_CRC_MISMATCH')
        start=local+30+nlen+lxlen
        finish=start+compressed
        require(finish<=cd_offset, 'ZIP_MEMBER_OVERLAP')
        record_end=finish
        if flags & 8:
            if raw[record_end:record_end+4] == b'PK\x07\x08':
                record_end+=4
            require(record_end+12 <= cd_offset and
                    struct.unpack_from('<3I',raw,record_end)==(crc,compressed,size), 'ZIP_DESCRIPTOR_MISMATCH')
            record_end+=12
        entries.append((local,record_end,Member(name,method,crc,compressed,size,start,finish)))
        cursor+=46+nlen+xlen+clen
    require(cursor==end and names=={NOTICE,ARFF}, 'ZIP_DIRECTORY_MISMATCH')
    cursor=0
    for start,finish,_ in sorted(entries):
        require(start==cursor, 'ZIP_GAP_OR_OVERLAP')
        cursor=finish
    require(cursor==cd_offset, 'ZIP_GAP_OR_OVERLAP')
    require(sum(m.size for _,_,m in entries)<=MAX_ZIP+MAX_NOTICE, 'ZIP_TOTAL_EXPANSION_LIMIT')
    return tuple(m for _,_,m in entries)


def _member_bytes(raw, member):
    payload=raw[member.start:member.end]
    if member.method==0:
        content=payload
    else:
        decoder=zlib.decompressobj(-15)
        content=decoder.decompress(payload,member.size+1)
        require(decoder.eof and not decoder.unconsumed_tail and not decoder.unused_data,
                'ZIP_DEFLATE_INCONSISTENT')
    require(len(content)==member.size and zlib.crc32(content)==member.crc, 'ZIP_MEMBER_CRC_OR_SIZE')
    return content


class NoticeFirstZip:
    def __init__(self, raw):
        self._raw=raw
        self.members=inspect_structure(raw)
        self.archive_sha256=hashlib.sha256(raw).hexdigest()
        self._notice_digest=None
        self._approved=None
        self.access_order=[]

    def notice(self):
        self._approved=None
        member=next(m for m in self.members if m.name==NOTICE)
        value=_member_bytes(self._raw,member)
        self._notice_digest=hashlib.sha256(value).hexdigest()
        self.access_order.append('NOTICE_CRC_VERIFIED')
        return value

    def record_notice_review(self, archive_sha256, notice_sha256, finding):
        """Local review finding, never an independently signed rights certificate.

        The trusted operator must inspect the exact notice before supplying
        NO_MATERIAL_CONFLICT. Merely presenting a digest does not prove rights.
        """
        self._approved=None
        require(self._notice_digest is not None, 'NOTICE_NOT_INSPECTED')
        require(archive_sha256==self.archive_sha256 and notice_sha256==self._notice_digest,
                'NOTICE_REVIEW_BINDING_MISMATCH')
        require(finding=='NO_MATERIAL_CONFLICT', 'NOTICE_RIGHTS_GATE_BLOCKED')
        self._approved=(archive_sha256,notice_sha256)
        self.access_order.append('NOTICE_REVIEW_RECORDED')

    def arff(self):
        require(self._approved==(self.archive_sha256,self._notice_digest) and self._notice_digest is not None,
                'NOTICE_RIGHTS_GATE_BLOCKED')
        value=_member_bytes(self._raw,next(m for m in self.members if m.name==ARFF))
        self.access_order.append('ARFF_CRC_VERIFIED')
        return value

    def admit(self, *args, **kwargs):
        require(False, 'REVIEW_ONLY_ADMISSION_PROHIBITED')
