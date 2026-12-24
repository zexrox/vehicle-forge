"""Private add-on component catalog for the measured 1.0.2.1 PSO layout."""
import struct
import mmh3
from build_startup_mount_fixtures import framed

DONOR_DIGESTS = {
    "italirsx": "8f69360fa21b4e824068da1f5a438c26d424a47aef5dfdc2113bdd62aeaa7613",
    "schafter3": "d384f8b494bb19c8c297a758d51f0e8265ac78ab32b92cfce3dccc21d202133b",
}

def donor_catalog(donor, archive, fallback):
    """Read bounded, aligned catalog streams from the same title as packs.rpf."""
    import hashlib, zlib
    if donor not in DONOR_DIGESTS:
        return fallback.read_bytes()
    pos,count={"schafter3":(73902698496,10),"italirsx":(74050953216,6)}[donor]
    result=bytearray()
    with archive.with_name("levels.rpf").open("rb") as stream:
        for _ in range(count):
            stream.seek(pos)
            decoder=zlib.decompressobj()
            chunk=decoder.decompress(stream.read(131072),65537)
            if not decoder.eof or len(chunk)>65536:
                raise ValueError("Invalid component stream for "+donor)
            result.extend(chunk)
            pos=(stream.tell()-len(decoder.unused_data)+15)&~15
    if hashlib.sha256(result).hexdigest()!=DONOR_DIGESTS[donor]:
        raise ValueError("Unexpected component catalog for "+donor)
    return bytes(result)


def identity(s):
    return mmh3.hash64(s.encode("ascii"), signed=False)[0]

def split(data):
    if data[:4]!=b"PSIN" or framed(bytearray(data))!=data:
        raise ValueError("invalid catalog checksum or magic")
    return _linker_pools(data)


def _linker_pools(data,small=False):
    end,=struct.unpack_from(">I",data,4)
    if end<240 or data[end:end+4]!=b"LSCH":
        raise ValueError("missing catalog schema")
    schema_size=struct.unpack_from(">I",data,end+4)[0]
    if schema_size<8 or end+schema_size>len(data):
        raise ValueError("truncated catalog schema")
    blocks={}
    pos=224 if small else 240
    for i in range(1,14 if small else 15):
        kind,n,tag=struct.unpack_from("<IIQ",data,8+16*(i-1))
        if tag!=0xaaaaaaaaaaaaaaaa or pos+n>end:
            raise ValueError("unsupported block")
        blocks[i]=bytearray(data[pos:pos+n])
        pos=(pos+n+15)&~15
    if pos!=end:raise ValueError("unexpected PSIN extent")
    return blocks,end

def _add_model(data, pools, model, donor):
    if not model.isascii() or not model.isidentifier() or model.lower()!=model:
        raise ValueError("invalid model")
    b=pools
    delta=int(donor=="italirsx")
    def ix(i):return i-delta if i>4 else i
    for i,t in {1:0x06b510a2,3:0xa73568b2,4:0x35113883,7:0x70a06c31,8:7,11:0x4f}.items():
        if struct.unpack_from("<I",data,8+16*(ix(i)-1))[0]!=t:raise ValueError("schema mismatch")
    count,cap,vec=struct.unpack_from("<IIQ",b[ix(7)],40)
    if count!=cap or vec!=ix(8) or count*8!=len(b[ix(8)]):raise ValueError("unexpected catalog root")
    refs=set(v for v, in struct.iter_unpack("<Q",b[ix(8)]))
    def clone(i,stride):
        matches=[]
        for off in range(0,len(b[i]),stride):
            key,=struct.unpack_from("<Q",b[i],off+8)
            if key==identity(model):raise ValueError("duplicate model")
            if key==identity(donor) and (off<<20|i) in refs:matches.append(off)
        off,=matches
        row=b[i][off:off+stride]
        struct.pack_into("<Q",row,8,identity(model))
        return row
    def add(i,row):
        if len(b[i])+len(row)>1<<20:raise ValueError("pool overflow")
        ref=len(b[i])<<20|i
        b[i].extend(row)
        return ref
    header=clone(1,56)
    body=clone(4,176)
    ref,=struct.unpack_from("<Q",body,24)
    if ref&0xfffff!=3:raise ValueError("unexpected LOD descriptor")
    entry=b[3][ref>>20:(ref>>20)+24]
    c,n,p=struct.unpack_from("<IIQ",entry,8)
    suffixes=("_hi","_mid","")
    if (c,n,p&0xfffff)!=(3,3,ix(11)) or struct.unpack_from("<3Q",b[ix(11)],p>>20)!=tuple(identity(donor+s) for s in suffixes):
        raise ValueError("unrecognized fragment sequence")
    struct.pack_into("<Q",entry,16,add(ix(11),struct.pack("<3Q",*(identity(model+s) for s in suffixes))))
    struct.pack_into("<Q",body,24,add(3,entry))
    add(ix(8),struct.pack("<QQ",add(1,header),add(4,body)))
    struct.pack_into("<II",b[ix(7)],40,count+2,count+2)
    return b


def extend_catalog(data, model, donor="phoenix"):
    pools,end=split(data)
    b=_add_model(data,pools,model,donor)
    result=bytearray(data[:240])
    for i,pool in b.items():
        struct.pack_into("<I",result,12+(i-1)*16,len(pool))
        result.extend(pool)
        result.extend(b"p"*(-len(result)%16))
    struct.pack_into(">I",result,4,len(result))
    result.extend(data[end:])
    return bytes(framed(result))

def link_info(resource, catalog, model):
    pools,_=split(catalog)
    return _link_info(resource,catalog,pools,model)


def link_donor_info(resource, catalog, model, donor="phoenix"):
    from hashlib import sha256
    from provider_inputs import PREFIX
    if donor=="italirsx":
        if sha256(catalog).hexdigest()!=DONOR_DIGESTS[donor]:
            raise ValueError("Unexpected RSX component catalog")
        pools,_=_linker_pools(catalog,True)
    elif donor=="schafter3":
        if sha256(catalog).hexdigest()!=DONOR_DIGESTS[donor]:
            raise ValueError("Unexpected Schafter component catalog")
        pools,_=_linker_pools(catalog)
    elif donor not in ("phoenix","deviant"):
        raise ValueError("Unknown component donor")
    elif len(catalog)==458752:
        if sha256(catalog).hexdigest()!=PREFIX:
            raise ValueError("Unexpected component catalog prefix for build 1.0.2.1")
        pools,_=_linker_pools(catalog)
    else:
        pools,_=split(catalog)
    return _link_info(resource,catalog,_add_model(catalog,pools,model,donor),model,donor)


def _link_info(resource, catalog, pools, model, donor="phoenix"):
    roots, parts, slots = {"phoenix": (34,22,22), "deviant": (47,18,17),
                           "schafter3": (13,135,27), "italirsx": (38,856,20)}[donor]
    rsx=donor=="italirsx"
    sedan=donor=="schafter3"
    refs_pool=4 if rsx else 5
    from late_vehicle_package import directory,system,u
    data=bytearray(resource[16:])
    table=directory(data)
    if len(table)!=(13 if rsx else 15) or table[refs_pool-1][:2]!=(7,roots*8) or table[7 if rsx else 8][0]!=0xd25ffb01:
        raise ValueError("unexpected vehicle info layout")
    root=system(table[7 if rsx else 8][2])
    if struct.unpack_from("<IIQ",data,root+40)!=(roots,roots,refs_pool):
        raise ValueError("unexpected vehicle info references")
    def append(kind,raw):
        data.extend(bytes(-len(data)%16))
        table.append((kind,len(raw),0x50000000+len(data)))
        data.extend(raw)
        return len(table)
    def take(row,field,i,n):
        if rsx and i>4:i-=1
        p,=struct.unpack_from("<Q",row,field)
        off=p>>20
        if p&0xfffff!=i or off+n>len(pools[i]):raise ValueError("bad catalog reference")
        return bytearray(pools[i][off:off+n])
    def redirect(row,field,i,n):
        kind=u("I",catalog,8+16*(i-1-int(rsx and i>4)))
        struct.pack_into("<Q",row,field,append(kind,take(row,field,i,n)))
    header=pools[1][-56:]
    body=pools[4][-176:]
    if any(u("Q",r,8)!=identity(model) for r in (header,body)):raise ValueError("wrong identity")
    if any(u("Q",r,off)!=n*0x100000001 for r,off,n in [(header,16,4),(header,32,4),(body,32,3),(body,48,3),(body,112,parts)]):
        raise ValueError("unsupported component counts")
    if any(body[64:80]+body[128:160]) or u("Q",body,160)!=((slots<<32)|2):
        raise ValueError("unexpected optional fields")
    redirect(header,24,12,112)
    redirect(header,40,10,8)
    lod=take(body,24,3,24)
    redirect(lod,16,11,24)
    struct.pack_into("<Q",body,24,append(0xa73568b2,lod))
    redirect(body,40,9,3)
    groups=take(body,56,6,48)
    for j in range(0,48,16):
        redirect(groups,j+8,2,u("I",groups,j))
    struct.pack_into("<Q",body,56,append(0x5c,groups))
    redirect(body,120,13,parts*16)
    redirect(body,168,14,544)
    refs=bytes(data[system(table[refs_pool-1][2]):system(table[refs_pool-1][2])+8*roots])
    refs+=struct.pack("<QQ",append(0x06b510a2,header),append(0x35113883,body))
    struct.pack_into("<IIQ",data,root+40,roots+2,roots+2,append(7,refs))
    data.extend(bytes(-len(data)%16))
    start=len(data)
    if any(system(p)+n>start for _,n,p in table):
        raise ValueError("directory overlaps pool")
    if sedan:struct.pack_into("<H",data,78,len(table))
    data.extend(bytes(16*u("H",data,78)))
    struct.pack_into("<Q",data,56,0x50000000+start)
    if len(table)>u("H",data,78):raise ValueError("directory capacity")
    struct.pack_into("<H",data,76,len(table))
    for i,row in enumerate(table):struct.pack_into("<IIQ",data,start+16*i,*row)
    # PSO LSCH and RSC8 schema rows share the field records. Replace the
    # serialized field markers with section-relative RSC8 pointers.
    sch=struct.unpack_from(">I",catalog,4)[0]
    end=sch+struct.unpack_from(">I",catalog,sch+4)[0]
    pos=sch+8
    while pos+32<=end and catalog[pos+16:pos+24]==b"\xaa"*8:
        pos+=32
    rows=bytearray(catalog[sch+8:pos])
    old=system(u("Q",data,40))
    n=u("H",data,72)
    known={u("I",data,old+i*32) for i in range(n)}
    for j in range(0,len(rows),32):
        size=16*u("H",rows,j+30)
        if pos+size>end or u("I",rows,j) in known:raise ValueError("schema conflict")
        struct.pack_into("<Q",rows,j+16,0x50000000+len(data))
        data.extend(catalog[pos:pos+size])
        pos+=size
    if pos!=end:raise ValueError("unaccounted schema fields")
    struct.pack_into("<Q",data,40,0x50000000+len(data))
    struct.pack_into("<H",data,72,n+len(rows)//32)
    data.extend(data[old:old+32*n])
    data.extend(rows)
    data.extend(bytes(-len(data)%65536))
    data[system(u("Q",data,8))+8]=1
    if directory(data)!=table:raise ValueError("directory mismatch")
    # Resolve the serialized references again, including both levels of LOD indirection.
    def follow(ref,kind,size):
        i=ref&0xfffff
        if not 1<=i<=len(table):raise ValueError("invalid component pool")
        tag,n,p=table[i-1]
        if tag!=kind or (ref>>20)+size>n:raise ValueError("component extent")
        return system(p)+(ref>>20)
    vec=follow(u("Q",data,root+48),7,(roots+2)*8)
    body_at=follow(u("Q",data,vec+(roots+1)*8),0x35113883,176)
    lod_at=follow(u("Q",data,body_at+24),0xa73568b2,24)
    hashes=follow(u("Q",data,lod_at+16),0x4f,24)
    if struct.unpack_from("<3Q",data,hashes)!=tuple(identity(model+s) for s in ("_hi","_mid","")):
        raise ValueError("component LOD identity mismatch")
    return resource[:8]+struct.pack("<I",len(data))+resource[12:16]+data
