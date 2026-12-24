"""Private startup component linker for the pinned 1.0.2.1 donor family."""
import struct
from late_vehicle_package import u,system,directory
from component_catalog import identity

def prepare(info,table,name,add,weights_pool):
    b=info[16:]
    blocks=directory(b)
    shift=2 if len(blocks)==27 else 0
    def pool(i):
        i-=shift
        _,n,p=blocks[i-1]
        return bytearray(b[system(p):system(p)+n])
    if len(blocks)+shift!=29 or u("Q",pool(28),8)!=identity(name):
        raise ValueError("unexpected linked catalog")
    extra=[(0x3aace08d,weights_pool)]
    def new(tag,data):
        extra.append((tag,data))
        return len(table)+len(extra)
    def typed(i,tag=None):
        return new(blocks[i-1-shift][0] if tag is None else tag,pool(i))
    def link(row,field,value):
        struct.pack_into("<Q",row,field,value)
    lod=pool(19)
    link(lod,16,add(61,pool(18)))
    obj=pool(28)
    link(obj,24,new(0xa73568b2,lod))
    link(obj,40,add(11,pool(20)))
    groups=pool(24)
    raw=bytearray()
    for i in range(3):
        link(groups,i*16+8,(len(raw)<<20)|(len(table)+len(extra)+1))
        raw.extend(pool(21+i))
    new(1,raw)
    link(obj,56,add(71,groups))
    link(obj,120,typed(25))
    link(obj,168,typed(26,0x103))
    key=new(0x35113883,obj)
    return key,extra

def pool_fits(offset,size,limit):
    # The native relocator resolves the address even for a zero-length pool.
    return 0 <= offset < limit and 0 <= size <= limit-offset


def finish(out,stock,info,extra,pos,tail,end):
    b=info[16:]
    src=system(u("Q",stock,40))
    n=u("H",stock,72)
    schema=bytearray(stock[src:src+32*n])
    dst=(src+15)&~15
    k,size,p=directory(stock)[84]
    if size!=3072 or src+32*n>len(stock):raise ValueError("unexpected pool extent")
    out[dst:dst+size]=stock[system(p):system(p)+size]
    struct.pack_into("<Q",out,end+84*16+8,0x50000000+dst)
    dst+=size
    start=system(u("Q",b,40))
    last=u("H",b,72)-(0 if len(directory(b))==27 else 1)
    for j in range(last-6,last):
        row=bytearray(b[start+j*32:start+(j+1)*32])
        typ=u("I",row,0)
        if typ not in (0xfd51a102,0xf377e8c8,0x35113883,0xa73568b2,0x100,0x101):
            raise ValueError("unexpected component type")
        off=system(u("Q",row,16))
        fields=bytearray(b[off:off+16*u("H",row,30)])
        if typ in (0x100,0x101):
            struct.pack_into("<I",row,0,typ+2)
            if typ==0x101:
                if u("I",fields,44)!=0x100:raise ValueError("unexpected map element")
                struct.pack_into("<I",fields,44,0x102)
        if dst+len(fields)>src+32*n:raise ValueError("fields overflow")
        out[dst:dst+len(fields)]=fields
        struct.pack_into("<Q",row,16,0x50000000+dst)
        schema.extend(row)
        dst+=len(fields)
    count=u("H",stock,76)
    new_end=end-16*len(extra)
    out[new_end:new_end+16*count]=out[end:end+16*count]
    struct.pack_into("<Q",out,56,0x50000000+new_end)
    struct.pack_into("<H",out,76,count+len(extra))
    for i,(tag,data) in enumerate(extra,count):
        if pool_fits(tail,len(data),len(out)):
            place=tail
            tail=(tail+len(data)+15)&~15
        else:
            place=pos
            pos=(pos+len(data)+15)&~15
        if not pool_fits(place,len(data),len(out)):
            raise ValueError(f"Startup component pool {i+1} cannot be relocated in the allocated section")
        struct.pack_into("<IIQ",out,new_end+16*i,tag,len(data),0x50000000+place)
        out[place:place+len(data)]=data
    if pos+len(schema)>new_end:raise ValueError(("startup catalog overflow",pos+len(schema)-new_end,tail-len(out)))
    struct.pack_into("<Q",out,40,0x50000000+pos)
    struct.pack_into("<H",out,72,len(schema)//32)
    out[pos:pos+len(schema)]=schema
