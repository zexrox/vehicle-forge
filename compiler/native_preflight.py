"""Private 1.0.2.1 structural readback. A passing result says nothing about runtime assembly."""
import struct
import numpy as np
from vehicle_glass import WINDOW_BONES, geometry_slot, is_glass, read_windows

REQUIRED = {"chassis", "steeringwheel", "seat_dside_f", "seat_pside_f",
            "wheel_turn_lf", "wheel_turn_rf"} | {
    part+"_"+corner for part in ("wheel","caliper","brakedisc") for corner in ("lf","rf","lr","rr")}


def check(condition, reason):
    if not condition:
        raise ValueError(reason)


def claim_buffers(owners, lod, section, geometry, ptr):
    """The engine relocates these descriptors in place on first use."""
    vb=ptr(geometry+8,80)
    decl=ptr(vb+64,320)
    holder=ptr(geometry+64,16)
    ib=ptr(holder,64)
    owner=f"LOD {lod} section {section}"
    for address in (geometry,vb,decl,ptr(vb+40,32),holder,ib,ptr(ib+40,32)):
        if address in owners:
            raise ValueError(f"Shared drawable allocation at {address:#x} in {owners[address]} and {owner}")
        owners[address]=owner
    return vb,decl


def verify_pose(parents, local, inverse):
    # The fourth column includes native tags. Only the 4x3 affine data are floats.
    check(len(parents)>0 and local.shape==inverse.shape==(len(parents),4,3),"Incomplete bind pose")
    check(np.isfinite(local).all() and np.isfinite(inverse).all(),"Non-finite bind pose")
    world=np.tile(np.eye(4),(len(parents),1,1))
    inv=world.copy()
    world[:,:,:3]=local
    inv[:,:,:3]=inverse
    for i,parent in enumerate(parents):
        if i==0:
            check(parent==65535,"Invalid chassis root")
        else:
            check(0<=parent<i,f"Missing or cyclic parent at joint {i}")
            world[i]=world[i]@world[parent]
    error=np.abs(world@inv-np.eye(4))
    check(np.isfinite(error).all() and error.max()<.001,
          f"Invalid parent or inverse bind at joint {error.max((1,2)).argmax()}")
    return world


def check_windows(v, group, windows, materials, joints, layout):
    for child,record in windows.items():
        slot=geometry_slot(record)
        check(slot<len(joints),
              f"Glass child {child} targets section {slot} of {len(joints)} sections (zero-based)")
        material=struct.unpack_from("<H",v,materials+2*slot)[0]
        check(is_glass(v,group,material),f"Glass child {child} targets non-glass section {slot}")
        check(layout[joints[slot]][0]==WINDOW_BONES.get(child),
              f"Glass child {child} targets the wrong joint in section {slot}")


def inspect_fragment(raw, *, panel_sections=None, donor="phoenix", retained_tier=None, lamp_levels=None):
    from panels import JOINTS, alignment, mapping, read_groups, section_owners
    from position_buffer import position_bounds
    from reference_fragment import FragmentView
    check(raw[:8]==b"RSC8\x62\x1f\0\0","Unsupported fragment header")
    size,gpu=(x&~15 for x in struct.unpack_from("<II",raw,8))
    check(size+gpu+16==len(raw),"Truncated fragment")
    v=memoryview(raw)[16:16+size]
    p=memoryview(raw)[16+size:]
    def word(at,fmt="H"):
        return struct.unpack_from("<"+fmt,v,at)[0]
    def ptr(at,length):
        start=word(at,"Q")-0x50000000
        check(0<=start<=size-length,f"Missing or invalid resource link at {at:#x}")
        return start
    draw=ptr(24,112)
    sk=ptr(draw+24,112)
    count=word(sk+108)
    check(count>0,"Missing primary skeleton")
    bones=ptr(sk+40,count*80)
    pose=[np.frombuffer(v,"<f4",count*16,ptr(sk+field,count*64)).reshape(count,4,4)[:,:,:3]
          for field in (56,48)]
    layout=[]
    for i in range(count):
        a=bones+80*i
        name=bytes(v[ptr(a+48,1):][:128]).split(b"\0")[0].decode("ascii")
        check(word(a+72)==i and word(a+76)==i,f"Invalid joint reference for {name}")
        layout.append((name,word(a+70),word(a+74)))
    # A valid inverse bind can coexist with a stale descriptor after retargeting.
    # Compare local XYZ only. The fourth lane contains native metadata.
    translations = np.ndarray((count, 3), dtype="<f4", buffer=v, offset=bones+16, strides=(80, 4))
    matches = np.isclose(translations, pose[0][:, 3, :], rtol=0, atol=3e-6).all(axis=1)
    if not matches.all():
        joint = int(np.flatnonzero(~matches)[0])
        raise ValueError(f"Descriptor and local bind translation disagree for {layout[joint][0]} (joint {joint})")
    missing=REQUIRED-{row[0] for row in layout}
    check(not missing,"Missing mechanical or occupant joints "+", ".join(sorted(missing)))
    world=verify_pose([row[1] for row in layout],*pose)
    if panel_sections is not None:
        skeleton=[dict(index=i,name=name,parent=parent if i else None,pivot=world[i,3,:3])
                  for i,(name,parent,_) in enumerate(layout)]
        links=mapping(skeleton,read_groups(FragmentView(v,p),skeleton),donor)
    visual=set(JOINTS.values())
    windows=read_windows(v)
    check(not windows or word(draw+80,"Q"),"Missing first drawable level for breakable glass")
    retained=None
    if retained_tier is not None:
        from donor_sections import check_reference, check_mask, WINDOWS
        from donor_deformation import bindings, records
        check(panel_sections is not None,"Missing retained panel declarations")
        first,retained,stock,stock_bones=check_reference(FragmentView(v,p),donor,retained_tier,windows)
        check([b["name"] for b in stock_bones]==[name for name,_,_ in layout],
              "Retained skeleton does not match the donor")
    levels=0
    owners={}
    for lod,field in enumerate(range(draw+80,draw+112,8)):
        if not word(field,"Q"):continue
        levels+=1
        level=ptr(field,16)
        check(word(level+8)==word(level+10)==1,"Unexpected drawable model count")
        m=ptr(ptr(level,8),64)
        n=word(m+16)
        check(n and n==word(m+18)==word(m+54),"Inconsistent geometry and material slot counts")
        table=ptr(m+8,n*8)
        materials=ptr(m+32,2*n)
        from native_palette import MASK_STRIDE, validate_section_masks
        mask=ptr(m+40,MASK_STRIDE*n)
        check(mask+n*MASK_STRIDE<=table,"Section masks overlap the geometry table. Recompile this legacy package")
        expected=section_owners(panel_sections,n) if panel_sections is not None else {}
        boxes={}
        if expected:
            bounds=ptr(m+24,32*(n+1))
        if retained:
            check(first+len(retained[lod])==n and not any(j>=first for j in expected),"Unexpected retained section range")
            samples=bindings(stock,lod,donor,stock_bones)
        joints=[]
        for j in range(n):
            g=ptr(table+8*j,80)
            check(word(g+44)==count,"Geometry palette does not match the primary skeleton")
            if retained:
                vb,decl=claim_buffers(owners,lod,j,g,ptr)
            else:
                vb=ptr(g+8,80)
                decl=ptr(vb+64,320)
            length=4*word(vb+8,"I")
            offset=word(vb+24,"Q")-0x60000000
            check(0<=offset<=gpu-length and length>=128,"Invalid vertex allocation")
            start=(struct.unpack_from("<I",p,offset+32)[0]>>8)*2
            widths=[v[decl+208+i] for i in range(52) if word(decl+4*i,"I")==start and v[decl+208+i]]
            check(widths in ([1],[2]),"Invalid rigid bone channel")
            width=widths[0]
            vertices=word(decl+312,"Q")>>10
            check(vertices and 128<=start<=length-vertices*width,"Truncated joint stream")
            ids=np.frombuffer(p,"<u"+str(width),vertices,offset+start)
            if retained and j>=first:
                address,material,box,expected_mask=retained[lod][j-first]
                check(g+0x50000000==address and word(materials+2*j)==material,
                      "Wrong retained geometry or material")
                actual=bytes(v[mask+j*MASK_STRIDE:mask+(j+1)*MASK_STRIDE])
                check(actual==expected_mask,"Retained mask changed")
                check_mask(ids,actual,count)
                if j==first:
                    check({layout[i][0] for i in np.unique(ids)}==set(WINDOWS[donor].values()),
                          "Wrong donor glass joints")
                continue
            bone=int(ids[0])
            check(bone<count and (ids==bone).all(),f"Section {j} has an invalid rigid joint")
            joints.append(bone)
            role=expected.get(j)
            name=layout[bone][0]
            if role:
                check(name==JOINTS[role],f"LOD {lod} section {j} for {role} uses {name}, expected {JOINTS[role]}")
                check(v[decl+228]==width and word(decl+80,"I")==start,
                      f"Invalid {role} joint stream in section {j}")
                box=position_bounds(p,offset,length,vertices)
                stored=np.frombuffer(v,"<f4",8,bounds+32*(j+1)).reshape(2,4)[:,:3]
                check(np.allclose(stored,box,rtol=0,atol=1e-5),f"Inconsistent bounds for {role} section {j}")
                boxes.setdefault(role,[]).append(box)
            else:
                check(name not in visual,f"Undeclared panel joint {name} in section {j}")
            if retained:
                values=records(v,p,decl,offset,length,vertices)
                check(bone in samples and np.isin(values,samples[bone][1]).all(),
                      f"Wrong deformation binding for {name} in section {j} at LOD {lod}")
        if lamp_levels is not None:
            from vehicle_lighting import check_lamp_sections
            lamp_levels.append(check_lamp_sections(v,ptr(draw+16,26),materials,joints,layout))
        validate_section_masks(v[mask:mask+len(joints)*MASK_STRIDE],joints,count,v[m+49],
                               include_root=retained is not None)
        for role,parts in boxes.items():
            alignment(role,links[JOINTS[role]]["pivot"],parts)
        if windows and not retained:
            check_windows(v,ptr(draw+16,26),windows,materials,joints,layout)
    check(levels,"No active drawable LOD")
    return layout,pose


def check_handling(path,model):
    import json
    from handling_info import validate_binding,inspect_private
    manifest=json.loads((path/"package.json").read_text(encoding="utf-8-sig"))
    from donor_profiles import package_profile
    donor=package_profile(manifest)
    private=manifest.get("privateHandlingInfo",False)
    import handling_catalog
    handling_catalog.validate(manifest.get("handlingOverrides",{}),private,donor=donor)
    resource=path/(model+"_handlinginfo.zmt")
    if type(private) is not bool or resource.is_file()!=private or (resource.name in manifest["files"])!=private:
        raise ValueError("Handling mode and local resource disagree for "+model)
    validate_binding((path/"startup.body").read_bytes(),model,private)
    if donor=="deviant":
        from startup_family import validate_deviant_spawn
        validate_deviant_spawn((path/"startup.body").read_bytes(),model)
    if private:
        inspect_private(resource.read_bytes(),model,donor)
        if manifest.get("handlingRevision")==2:
            from handling_info import validate_presets
            validate_presets((path/"startup.body").read_bytes(),model)
        elif "handlingRevision" in manifest or "handlingOverrides" in manifest:
            raise ValueError("Unsupported private handling revision")
    return manifest


def check_package(path,model):
    manifest=check_handling(path,model) if (path/"package.json").is_file() else {}
    names=[model+suffix+".zft" for suffix in ("","_mid","_hi")]
    panels=manifest.get("panelSections",{})
    if "panelSections" in manifest:
        check(isinstance(panels,dict) and panels.keys()==set(names)
              and all(isinstance(row,dict) and row for row in panels.values()),
              "Expected panel assignments for all three tiers")
        check(all(row.keys()==panels[names[0]].keys() for row in panels.values()),
              "Inconsistent panel roles across tiers")
    reference=None
    lamp_levels=[]
    for name in names:
        try:
            layout,pose=inspect_fragment((path/name).read_bytes(),panel_sections=panels.get(name),lamp_levels=lamp_levels,
                donor=manifest.get("donor","phoenix"),
                retained_tier=name[len(model):-4] if manifest.get("retainDonorWindows") else None)
            check(all(level==lamp_levels[0] for level in lamp_levels),
                  "Inconsistent lamp joints across native LODs")
            if reference is None:
                reference=layout,pose
            else:
                check(layout==reference[0] and all(np.array_equal(a,b) for a,b in zip(pose,reference[1])),
                      "Inconsistent skeleton or bind transforms across LODs")
        except (ValueError,struct.error,IndexError) as exc:
            raise ValueError(f"{name} — {exc}. Rebuild all three LODs from the same native profile.") from exc
