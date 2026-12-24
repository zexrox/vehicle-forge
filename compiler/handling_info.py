"""Private 1.0.2.1 handlinginfo dependency. No stock payload in exported projects."""
import hashlib
import struct
import zlib
from late_vehicle_package import hash32
from donor_profiles import PINS, require

def clone(archive, model, profile="phoenix"):
    offset,size={"phoenix":(190263312,2415),"deviant":(170303504,2406),
                 "schafter3":(193450000,2414),"italirsx":(176295952,2418)}[require(profile)]
    with archive.open("rb") as stream:
        stream.seek(offset)
        data=bytearray(zlib.decompress(stream.read(size)))
    if hashlib.sha256(data).hexdigest()!=PINS[profile][4]:
        raise ValueError("Unsupported local donor handlinginfo resource")
    key=hash32(model)
    if not key or key in {hash32(name) for name in PINS}:
        raise ValueError("Reserved handling ID")
    # Two 528-byte groups, 16 controls and sixteen 32-byte slots per group.
    # Single occupied slot. Preserve the linked 0x103 map and all value bytes.
    start=14976
    slot=start+528*((hash32(profile)>>7)&1)+16
    entry=data[slot:slot+32]
    if struct.unpack_from("<I",entry)[0]!=hash32(profile):
        raise ValueError("Unexpected donor handling ID")
    data[start:start+1056]=(bytes([128])*16+bytes(512))*2
    group=start+528*((key>>7)&1)
    data[group]=key&127
    struct.pack_into("<I",entry,0,key)
    data[group+16:group+48]=entry
    return struct.pack("<4s4BII",b"RSC8",3,31,0,0,len(data),3)+data



def inspect_private(resource, model, profile="phoenix"):
    """Prove an identity-only clone still has every donor link and secondary byte."""
    key=hash32(model)
    if not key or key in {hash32(name) for name in PINS}:
        raise ValueError("Reserved handling ID")
    data=bytearray(resource[16:])
    if len(data)!=17840 or resource[:16]!=struct.pack("<4s4BII",b"RSC8",3,31,0,0,len(data),3):
        raise ValueError("Invalid handling resource envelope")
    kind,length,ref=struct.unpack_from("<IIQ",data,16224)
    if (kind,length,ref)!=(0x101,1056,0x50000000+14976):
        raise ValueError("Unexpected handling map descriptor")
    start=ref-0x50000000
    group=start+528*((key>>7)&1)
    if data[group]!=key&127 or struct.unpack_from("<I",data,group+16)[0]!=key:
        raise ValueError("Incorrect handling map bucket, control or key")
    entry=data[group+16:group+48]
    data[group]=128
    data[group+16:group+48]=bytes(32)
    if data[start:start+1056]!=(bytes([128])*16+bytes(512))*2:
        raise ValueError("Unexpected additional handling entry")
    donor=hash32(require(profile))
    slot=start+528*((donor>>7)&1)
    data[slot]=donor&127
    struct.pack_into("<I",entry,0,donor)
    data[slot+16:slot+48]=entry
    if hashlib.sha256(data).hexdigest()!=PINS[profile][4]:
        raise ValueError("Handling clone differs from the verified linked donor data")
    return key


def binding(body, model_id):
    from late_vehicle_package import directory, address, model, u
    blocks=directory(body)
    at,_=model(body,blocks,model_id)
    _,deps=address(u("Q",body,at+72),blocks,12)
    return at+172,deps+8


def validate_presets(body,model_id):
    import mmh3
    from late_vehicle_package import directory,system,u
    tables=directory(body)
    ident=mmh3.hash64(model_id.encode(),signed=False)[0]
    def rows(kind,size):
        for schema,length,pointer in tables:
            if schema!=kind:continue
            if length%size:raise ValueError("Invalid preset pool")
            start=system(pointer)
            yield from range(start,start+length,size)
    groups=[u("I",body,i+8) for i in rows(0x78814510,208) if u("Q",body,i+24)==ident]
    if len(groups)!=1:raise ValueError("Missing or ambiguous private preset family")
    expected=hash32(model_id)
    for kind,size,parent,field in ((0x51019114,144,16,20),(0xfc1c7000,240,12,16)):
        found=[i for i in rows(kind,size) if u("I",body,i+parent)==groups[0]]
        if not found or any(u("I",body,i+field)!=expected for i in found):
            raise ValueError("Private handling preset mismatch: "+model_id)


def validate_binding(body, model_id, private):
    from late_vehicle_package import u
    field,resource=binding(body,model_id)
    if private:
        expected=(hash32(model_id),hash32(model_id+"_handlinginfo"))
    else:
        expected=(hash32("phoenix"),hash32("phoenix/handlinginfo"))
    if (u("I",body,field),u("I",body,resource))!=expected:
        raise ValueError("Handling definition and streaming dependency disagree for "+model_id)
    return field,resource
