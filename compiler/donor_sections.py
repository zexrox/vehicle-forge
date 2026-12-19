"""Pinned, resident window and lamp sections for the two fitted test shells."""
import struct
from native_palette import MASK_STRIDE
from vehicle_glass import geometry_slot, is_glass, read_windows
from reference_fragment import VIRTUAL, ReferenceFragment
from panels import read_groups, word

WINDOWS={
    "phoenix": {34:"windscreen",35:"windscreen_r",43:"window_lf",46:"window_rf"},
    "deviant": {33:"window_lr",34:"window_rr",35:"windscreen",36:"windscreen_r",
                44:"window_lf",47:"window_rf"},
}

def retain(f, donor, windows, skeleton):
    # The original section contains all panes, including both windings, the
    # shatter attributes and a multi-joint mask. Keep its actual allocation.
    by_child=WINDOWS[donor]
    groups=read_groups(f,skeleton)
    if windows.keys()!=by_child.keys() or any(groups[k]["children"][0]!=i for i,k in by_child.items()):
        raise ValueError("Unexpected donor window hierarchy")
    slots={geometry_slot(row) for row in windows.values()}
    if len(slots)!=1:
        raise ValueError("Unknown donor glass layout")
    # A native loader fixes up geometry pointers in place. Borrow the original
    # allocation for each level only once, even when the shader is identical.
    lamp=next(b["index"] for b in skeleton if b["name"]=="headlight_l")
    levels={lod:level_sections(f,lod,lamp) for lod in range(4) if word(f.v,f.draw+80+8*lod,"Q")}
    if 0 not in levels or len({len(rows) for rows in levels.values()})!=1:
        raise ValueError("Unexpected retained section counts across levels")
    model=f.ptr(f.ptr(f.ptr(f.draw+80)))
    slot=next(iter(slots))
    if (slot>=word(f.v,model+16) or
            word(f.v,f.ptr(model+8)+slot*8,"Q")!=levels[0][0][0]):
        raise ValueError("Donor window directory disagrees with the first level")
    return levels

def level_sections(f,lod,lamp):
    m=f.ptr(f.ptr(f.ptr(f.draw+80+lod*8)))
    count=word(f.v,m+16)
    def material(j):
        return word(f.v,f.ptr(m+32)+2*j)
    panes=[i for i in range(count) if is_glass(f.v,f.group,material(i))]
    if len(panes)!=1:
        raise ValueError(f"Expected one donor window section at LOD {lod}")
    selected=panes.copy()
    for i in range(count):
        shader=f.ptr(f.ptr(f.group+16)+8*material(i))
        kind=word(f.v,shader,"I")
        # The second medium level uses a generic shader for its lamp model.
        # The base tier combines lamps and the entire body. Exclude that mesh.
        mask=f.ptr(m+40)+i*MASK_STRIDE
        if kind in (0x03b27476,0x389206d1) or (
                lod==1 and kind==0x476ac73a and f.v[mask+lamp//8] & (1<<(lamp%8))):
            selected.append(i)
    result=[]
    for i in selected:
        geom=f.ptr(f.ptr(m+8)+8*i)
        a=f.ptr(m+24)+32*(i+1)
        box=tuple(struct.unpack_from("<3f",f.v,a+k) for k in (0,16))
        q=f.ptr(m+40)+i*MASK_STRIDE
        mask=bytes(f.v[q:q+MASK_STRIDE])
        result.append((VIRTUAL+geom,material(i),box,mask))
    return result

def check_reference(f, donor, tier, windows):
    from reference_data import reference
    from donor_profiles import pinned_reference
    path,ref=reference(donor+tier+".zft")
    pinned_reference(donor,tier,ref)
    stock=ReferenceFragment(path)
    original=read_windows(stock.v)
    if windows.keys()!=original.keys():
        raise ValueError("Incomplete donor glass directory")
    slots={geometry_slot(row) for row in windows.values()}
    if len(slots)!=1:
        raise ValueError("Inconsistent glass slot")
    for key,row in original.items():
        if row[:70]+row[72:]!=windows[key][:70]+windows[key][72:]:
            raise ValueError("Donor window record changed")
    sections=retain(stock,donor,original,ref["drawable"]["skeleton"])
    if f.p[:len(stock.p)]!=stock.p:
        raise ValueError("Reference vertex or index data changed")
    if set(sections)!={i for i in range(4) if word(f.v,f.draw+80+i*8,"Q")}:
        raise ValueError("Retained donor levels changed")
    for address,material,_,_ in (row for level in sections.values() for row in level):
        geom=address-VIRTUAL
        vb=stock.ptr(geom+8)
        holder=stock.ptr(geom+64)
        shader=stock.ptr(stock.ptr(stock.group+16)+8*material)
        if f.ptr(f.ptr(f.ptr(f.draw+16)+16)+8*material)!=shader:
            raise ValueError("Reference shader table changed")
        ib=stock.ptr(holder)
        for start,size in ((geom,80),(vb,80),(stock.ptr(vb+64),320),(stock.ptr(vb+40),32),
                           (holder,16),(ib,64),(stock.ptr(ib+40),32),(shader,64)):
            if f.v[start:start+size]!=stock.v[start:start+size]:
                raise ValueError("Retained donor geometry changed")
    return slots.pop(), sections, stock, ref["drawable"]["skeleton"]

def check_mask(ids,mask,count):
    import numpy as np
    expected=bytearray(MASK_STRIDE)
    expected[0]=1
    for joint in np.unique(ids).tolist():
        if joint>=count:
            raise ValueError("Invalid retained joint")
        expected[joint//8]|=1<<(joint%8)
    if mask!=expected:
        raise ValueError("Retained geometry joint mask mismatch")
