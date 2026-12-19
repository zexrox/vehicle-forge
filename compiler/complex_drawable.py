"""Compile a transformed scene with rigid wheel and optional panel bindings."""
import math
import struct
from glb_geometry import primitive_streams
from meshlet_buffer import encode_meshlets
from position_buffer import encode_positions
from reference_fragment import append, VIRTUAL, PHYSICAL
from vehicle_scene import IDENTITY, affine, compose, point, cross
from vertex_attributes import normal_word, tangent_word, encode_uv
from vehicle_glass import bind_windows, read_windows, write_windows


def scene_nodes(doc, config):
    nodes=doc["nodes"]
    wheelmap={}
    for corner,spec in config["wheels"].items():
        wheelmap.setdefault(spec["node"],[]).append((corner,spec["point"]))
    native=config.get("wheel_source")=="native"
    wheel_meshes=set(config.get("wheel_meshes",[])) if native else set()
    anchors={}
    instances=[]
    active=set()
    def visit(i,parent,corner=None):
        if i in active:
            raise ValueError("Cycle in scene graph")
        active.add(i)
        n=nodes[i]
        matrix=compose(parent,affine(n))
        if n.get("name") in wheelmap:
            roots=wheelmap[n["name"]]
            if len(roots)>1 and not native:
                raise ValueError("Merged wheel meshes require native wheels")
            for key,center in roots:
                anchors[key]=point(matrix,center)
                if key not in config.get("anchor_only",[]):corner=key
        if "mesh" in n and n.get("name") not in wheel_meshes and i not in config.get("ground_planes",[]):
            instances.append((i,matrix,corner))
        for child in n.get("children",[]):visit(child,matrix,corner)
        active.remove(i)
    orientation=affine({"rotation":config["orientation"]})
    for i in doc["scenes"][doc.get("scene",0)]["nodes"]:visit(i,orientation)
    return instances,anchors


def scene_instances(doc, config, reference, *, placement_only=False, with_nodes=False):
    instances,anchors=scene_nodes(doc,config)
    mounts={m["bone"][6:]:m["centre"] for m in reference["wheel_mounts"]}
    target={k:(x,z,-y) for k,(x,y,z) in mounts.items() if k in anchors}
    def delta(mapping,axis,left,right):
        return sum(mapping[k][axis] for k in left)-sum(mapping[k][axis] for k in right)
    sx=delta(target,0,("lf","lr"),("rf","rr"))/delta(anchors,0,("lf","lr"),("rf","rr"))
    sz=delta(target,2,("lf","rf"),("lr","rr"))/delta(anchors,2,("lf","rf"),("lr","rr"))
    if min(sx,sz)<=0 or not math.isfinite(sx+sz):
        raise ValueError("Check front and left wheel positions. Axles are reversed.")
    scale=(sz,sz,sz) if config.get("uniform_fit") else (sx,abs(sx),sz)
    translation=[sum(target[k][i]-anchors[k][i]*scale[i] for k in anchors)/4 for i in range(3)]
    placement=affine({"translation":translation,"scale":scale})
    if placement_only:return placement
    return [(i if with_nodes else doc["nodes"][i]["mesh"],compose(placement,m),corner)
            for i,m,corner in instances]


def compatible_samplers(material, row):
    """Keep the color UV contract; never sample a conflicting map at wrong coordinates."""
    pbr=material.get("pbrMetallicRoughness",{})
    def uv(ref):
        t=ref.get("extensions",{}).get("KHR_texture_transform",{})
        return (t.get("texCoord",ref.get("texCoord",0)),tuple(t.get("offset",(0,0))),
                tuple(t.get("scale",(1,1))),t.get("rotation",0))
    base=pbr.get("baseColorTexture")
    metal=pbr.get("metallicRoughnessTexture")
    light=material.get("emissiveTexture")
    result=dict(material)
    notes=[]
    if base and metal and uv(base)!=uv(metal):
        result["pbrMetallicRoughness"]=dict(pbr)
        del result["pbrMetallicRoughness"]["metallicRoughnessTexture"]
        notes.append("Independent metallic/roughness UVs: using source scalar factors")
    if light and row["shader"]!="5a693bbe":
        result.pop("emissiveTexture")
    primary=base or metal or result.get("emissiveTexture")
    normal=material.get("normalTexture")
    if normal and primary and uv(normal)!=uv(primary):
        # The verified native shader writer has no normal sampler binding.
        result.pop("normalTexture")
        notes.append("Unbound normal sampler excluded from primary UV selection")
    return result,notes


def material_uv(material, streams):
    """Bake a common glTF texture transform into the shader's primary channel."""
    pbr = material.get("pbrMetallicRoughness", {})
    transforms = set()
    for ref in (pbr.get("baseColorTexture"), pbr.get("metallicRoughnessTexture"),
                material.get("emissiveTexture"), material.get("normalTexture")):
        if not ref:
            continue
        ext = ref.get("extensions", {})
        if set(ext) - {"KHR_texture_transform"}:
            raise ValueError("Unsupported texture coordinate extension")
        t = ext.get("KHR_texture_transform", {})
        transforms.add((t.get("texCoord", ref.get("texCoord", 0)),
                        tuple(t.get("offset", (0, 0))), tuple(t.get("scale", (1, 1))),
                        t.get("rotation", 0)))
    if not transforms:
        return streams
    if len(transforms) != 1:
        raise ValueError("Separate sampler transforms require independent shader UV inputs")
    channel, (x, y), (sx, sy), angle = transforms.pop()
    key = f"TEXCOORD_{channel}"
    if key not in streams:
        raise ValueError(f"{material.get('name')}: missing {key}")
    c, s = math.cos(angle), math.sin(angle)
    return dict(streams, TEXCOORD_0=[(x+c*sx*u-s*sy*v, y+s*sx*u+c*sy*v)
                                     for u, v in streams[key]])


def parts(doc,data,config,reference,grid,*,panel_sections=None):
    from panels import assignments, JOINTS
    bones={b["name"]:b["index"] for b in reference["drawable"]["skeleton"]}
    wheel_source = config.get("wheel_source", "imported")
    if wheel_source not in ("native", "imported"):
        raise ValueError(f"unknown wheel_source {wheel_source!r}")
    instances=scene_instances(doc,config,reference,with_nodes=True)
    selected=assignments(doc,config,instances)
    section=0
    for node,m,corner in instances:
        if corner and wheel_source == "native":
            continue
        columns=list(zip(*(r[:3] for r in m[:3])))
        cof=[cross(columns[(i+1)%3],columns[(i+2)%3]) for i in range(3)]
        det=sum(x*y for x,y in zip(columns[0],cof[0]))
        if abs(det)<1e-12:raise ValueError("singular scene transform")
        mesh=doc["meshes"][doc["nodes"][node]["mesh"]]
        indices=mesh.get("_source_primitives",range(len(mesh["primitives"])))
        for index,prim in zip(indices,mesh["primitives"],strict=True):
            role=selected.get((node,index))
            positions,normals,_,uv,ix=primitive_streams(doc,data,prim)
            if "material" in prim:
                uv=material_uv(doc["materials"][prim["material"]],uv)
            pts=[]
            for x,y,z in positions:
                a,b,c=point(m,(x,z,-y))
                pts.append((a,-c,b))
            ns=[]
            for n in normals:
                a,b,c=(sum(cof[j][k]*n[j] for j in range(3))/det for k in range(3))
                length=math.hypot(a,b,c)
                ns.append((a/length,-c/length,b/length))
            if det<0:ix[1::3],ix[2::3]=ix[2::3],ix[1::3]
            if grid:
                representatives={}
                remap=[representatives.setdefault(tuple(round(a/grid) for a in p),i) for i,p in enumerate(pts)]
                ix=[v for j in range(0,len(ix),3) for face in [tuple(remap[k] for k in ix[j:j+3])]
                    if len(set(face))==3 for v in face]
            binding = "wheel_"+corner if corner else "chassis"
            if role:
                binding=JOINTS[role]
                if binding not in bones:
                    raise ValueError(f"{role} needs joint {binding}")
                if not ix:
                    raise ValueError(f"{role} primitive {index} disappeared at LOD grid {grid}")
            if corner:
                component = config["wheels"][corner].get("material_bones", {}).get(str(prim["material"]))
                if component is not None:
                    binding = component + "_" + corner
            for at in range(0,len(ix),65535):
                batch=ix[at:at+65535];used=list(dict.fromkeys(batch))
                local={old:new for new,old in enumerate(used)}
                if role and panel_sections is not None:
                    panel_sections.setdefault(role,[]).append(section)
                section+=1
                yield ([pts[i] for i in used],[ns[i] for i in used],
                       {k:[v[i] for i in used] for k,v in uv.items()},
                       [local[k] for k in batch],bones[binding],prim["material"])


class DrawableWriter:
    def __init__(self,f,slot_base):
        self.f=f;self.slot_base=slot_base
        self.deformation=None
        self.digests=set()
        self.level=f.ptr(f.draw+80)
        self.model=f.ptr(f.ptr(self.level))
        self.geom=f.ptr(f.ptr(self.model+8))
        self.vb=f.ptr(self.geom+8);self.holder=f.ptr(self.geom+64);self.ib=f.ptr(self.holder)
        self.decl=f.ptr(self.vb+64)
        self.start=struct.unpack_from("<Q",f.v,self.vb+24)[0]-PHYSICAL
        self.header=bytes(f.p[self.start:self.start+128])
        words=struct.unpack_from("<20I",self.header)
        self.channels={}
        for ch in range(52):
            width=f.v[self.decl+208+ch]
            if not width:continue
            offset=struct.unpack_from("<I",f.v,self.decl+4*ch)[0]
            slot,=[i for i,w in enumerate(words) if (w>>8)*2==offset]
            self.channels[slot]=(ch,width,words[slot]&255,bytes(f.p[self.start+offset:self.start+offset+width]))
        if self.channels[8][1] not in (1,2):raise ValueError("expected rigid bone stream")

    def buffer(self,template,data):
        f=self.f
        desc=f.clone(template,80)
        f.link(desc+40,f.clone(f.ptr(template+40),32))
        struct.pack_into("<I",f.v,desc+8,len(data)//4)
        struct.pack_into("<Q",f.v,desc+24,PHYSICAL+append(f.p,data,16))
        return desc

    def geometry(self,pts,ns,uv,ix,bone):
        f=self.f;count=len(pts)
        vertices=bytearray(self.header);quant,packed=encode_positions(pts);vertices[96:128]=quant
        normal=bytearray();tangent=bytearray()
        from surface_frame import tangents
        frames=tangents(pts,ns,uv.get("TEXCOORD_0"),ix)
        for (x,y,z),frame in zip(ns,frames,strict=True):
            normal.extend(struct.pack("<I",normal_word((x,y,z),0)))
            tangent.extend(struct.pack("<I",tangent_word(frame)))
        joint_width=max(self.channels[8][1],2 if bone>255 else 1)
        payload={0:packed,2:normal,11:tangent,8:bone.to_bytes(joint_width,"little")*count}
        if self.deformation is not None:
            from donor_deformation import transfer
            payload[17]=transfer(self.deformation,bone,pts)
        promoted_uv=set()
        for k,slot in enumerate((3,4,14,15)):
            if slot in self.channels:
                values=uv.get(f"TEXCOORD_{k}",[(0.,0.)]*count)
                fmt=self.channels[slot][2]
                if fmt==0x28 and any(not -32768<=round(x*8192)<=32767 for pair in values for x in pair):
                    fmt=0x42
                    promoted_uv.add(slot)
                payload[slot]=encode_uv(values,fmt)
            elif f"TEXCOORD_{k}" in uv:raise ValueError("reference cannot represent source UV channel")
        decl=f.clone(self.decl,320)
        for slot,(ch,width,fmt,default) in self.channels.items():
            if slot in promoted_uv:
                width,fmt=8,0x42
                f.v[decl+208+ch]=8
                f.v[decl+260+ch]=16
            if slot==8 and joint_width!=width:
                width=joint_width
                f.v[decl+208+ch]=2
                f.v[decl+260+ch]=57
            raw=payload.get(slot)
            if raw is None:raw=default*count
            if len(raw)!=width*count:raise ValueError("stream width disagreement")
            start=append(vertices,raw,4)
            struct.pack_into("<I",vertices,slot*4,(start//2)<<8|fmt)
            struct.pack_into("<I",f.v,decl+4*ch,start)
        append(vertices,b"",4)
        key=struct.unpack_from("<Q",f.v,decl+312)[0]
        struct.pack_into("<Q",f.v,decl+312,(count<<10)|((key&1023)+4*(joint_width-self.channels[8][1]+4*len(promoted_uv))))
        vb=self.buffer(self.vb,vertices);f.link(vb+64,decl)
        indices=encode_meshlets(pts,ix);ib=self.buffer(self.ib,indices)
        holder=f.clone(self.holder,16);f.link(holder,ib)
        groups,faces,entries=struct.unpack_from("<III",indices)
        struct.pack_into("<HHI",f.v,holder+8,groups&65535,faces,entries<<8|f.v[holder+12])
        geom=f.clone(self.geom,80);f.link(geom+8,vb);f.link(geom+64,holder)
        import mmh3
        digest=mmh3.hash64(bytes(vertices)+indices,signed=False)[0]
        while digest in self.digests:digest=(digest+1)&0xffffffffffffffff
        self.digests.add(digest)
        struct.pack_into("<Q",f.v,geom+48,digest)
        return geom,(tuple(map(min,zip(*pts))),tuple(map(max,zip(*pts))))

    def encode_section(self,item):
        pts,ns,uv,ix,bone,slot=item
        g,b=self.geometry(pts,ns,uv,ix,bone)
        return VIRTUAL+g,self.slot_base+slot,b,bone

    def level_data(self,sections, *, include_root=False):
        f=self.f
        count=len(sections)
        if not 0<count<65536:raise ValueError("invalid geometry count")
        geometry,materials,bounds,section_bones=zip(*sections)
        model=f.clone(self.model,64)
        from native_palette import section_masks
        palette_count=struct.unpack_from("<H",f.v,self.geom+44)[0]
        if palette_count != self.skeleton_count or palette_count % 256 != f.v[model+48]:
            raise ValueError("unsupported reference skeleton palette")
        masks=b"".join(j if isinstance(j,bytes) else
                       section_masks([j],palette_count,f.v[model+49],include_root=include_root)
                       for j in section_bones)
        f.link(model+40,append(f.v,masks))
        f.link(model+8,append(f.v,struct.pack("<"+"Q"*count,*geometry)))
        struct.pack_into("<HH",f.v,model+16,count,count)
        struct.pack_into("<H",f.v,model+54,count)
        f.link(model+32,append(f.v,struct.pack("<"+"H"*count,*materials)))
        lo=tuple(map(min,zip(*(b[0] for b in bounds))));hi=tuple(map(max,zip(*(b[1] for b in bounds))))
        raw=b"".join(struct.pack("<4f4f",*a,0,*b,0) for a,b in [(lo,hi),*bounds])
        f.link(model+24,append(f.v,raw))
        table=append(f.v,struct.pack("<Q",VIRTUAL+model))
        level=append(f.v,struct.pack("<QHHI",VIRTUAL+table,1,1,0))
        return level,lo,hi,bounds

    def replace(self,doc,data,config,reference,grid):
        f=self.f
        skeleton=reference["drawable"]["skeleton"]
        self.skeleton_count=len(skeleton)
        self.panel_sections={}
        self.hinges={}
        donor=config.get("donor","phoenix")
        preserve=config.get("retain_donor_windows",False)
        if donor=="deviant" and not preserve:
            raise ValueError("Deviant requires retained donor glass")
        if config.get("panels"):
            from panels import alignment, JOINTS, mapping, read_groups
            joints=mapping(skeleton,read_groups(f,skeleton),donor)
        bones={b["name"]:b["index"] for b in reference["drawable"]["skeleton"]}
        windows=read_windows(f.v)
        if preserve:
            from donor_sections import retain
            from donor_deformation import bindings
            if self.channels.get(17,())[:3]!=(33,8,0x42):
                raise ValueError("Unexpected donor deformation channel")
            extra=retain(f,donor,windows,skeleton)
        self.window_slots={}
        bounds_by_level=[]
        for lod in range(4):
            at=f.draw+80+8*lod
            if struct.unpack_from("<Q",f.v,at)[0]:
                # Each present native LOD owns its model list and buffer descriptors.
                items=parts(doc,data,config,reference,grid)
                if preserve:
                    self.deformation=bindings(f,lod,donor,skeleton)
                    encoded=[self.encode_section(item) for item in items]
                    slots=dict.fromkeys(windows,len(encoded))
                    encoded.extend(extra[lod])
                else:
                    encoded,slots=bind_windows(items,f,self.slot_base,bones,windows,self.encode_section)
                level,lo,hi,bounds=self.level_data(encoded,include_root=preserve)
                sections={}
                if config.get("panels"):
                    by_joint={bones[joint]:role for role,joint in JOINTS.items()}
                    for index,(_,_,_,joint) in enumerate(encoded):
                        if isinstance(joint,int) and joint in by_joint:
                            sections.setdefault(by_joint[joint],[]).append(index)
                    if sections.keys()!=config["panels"].keys():
                        raise ValueError("Missing or unselected moving panels")
                if bounds_by_level and (sections!=self.panel_sections or slots!=self.window_slots):
                    raise ValueError("Inconsistent panel or glass assignments across drawable LODs")
                self.panel_sections=sections
                self.window_slots=slots
                for role,ids in sections.items():
                    pivot=joints[JOINTS[role]]["pivot"]
                    self.hinges[role]=alignment(role,pivot,[bounds[i] for i in ids])
                f.link(at,level)
                bounds_by_level.append(bounds)
        if not bounds_by_level:
            raise ValueError("Missing drawable levels")
        write_windows(f.v,windows,self.window_slots)
        self.unmatched_windows=sorted(windows.keys()-self.window_slots.keys())
        self.streaming_rows(bounds_by_level)
        lo=tuple(map(min,zip(*(a for level in bounds_by_level for a,b in level))))
        hi=tuple(map(max,zip(*(b for level in bounds_by_level for a,b in level))))
        center=tuple((a+b)/2 for a,b in zip(lo,hi))
        struct.pack_into("<4f",f.v,f.draw+32,*center,math.dist(center,hi))
        struct.pack_into("<3f",f.v,f.draw+48,*lo);struct.pack_into("<3f",f.v,f.draw+64,*hi)
        return len(bounds)


    def streaming_rows(self,bounds_by_level):
        # Version 3: level -> model -> geometry -> spatial texture-streaming elements.
        # Layout follows OpenRage geometry/cut and geometry_replace.
        f=self.f
        table=f.ptr(f.draw+176)
        if f.v[f.draw+184]!=3:
            raise ValueError("unrecognized drawable streaming table")
        levels=len(bounds_by_level)
        count=len(bounds_by_level[0])
        if any(len(level)!=count for level in bounds_by_level):
            raise ValueError("Inconsistent section counts across streaming levels")
        density=bytes(f.v[f.ptr(table):f.ptr(table)+16])
        boxes=b"".join(struct.pack("<20f",*lo,0,*hi,0,1,0,0,0,0,1,0,0,0,0,1,0)
                       for bounds in bounds_by_level for lo,hi in bounds)
        def ranges(n,width):
            return b"".join(struct.pack("<HH",i*width,(i+1)*width) for i in range(n))
        n=count*levels
        for row,(raw,items) in enumerate(((density*n,4*n),(ranges(levels,1),levels),
                (ranges(levels,count),levels),(ranges(n,1),n),(boxes,n))):
            field=table+16*row
            f.link(field,append(f.v,raw))
            struct.pack_into("<HHI",f.v,field+8,items,items,0)
