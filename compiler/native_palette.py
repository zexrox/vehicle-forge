"""1.0.2.1 rigid geometry. Each section owns a separate 36-word mask."""
MASK_STRIDE = 36 * 4


def section_masks(joints, count, flags, *, include_root=False):
    # Native 04e9d650 uses +0x90*i for these flags. Other variants may
    # require a leading word or a different palette representation.
    if flags & 0x30 != 0x30 or not 0 < count <= MASK_STRIDE*8:
        raise ValueError("Unsupported native section palette format")
    result=bytearray(len(joints)*MASK_STRIDE)
    for i,joint in enumerate(joints):
        if not 0 <= joint < count:
            raise ValueError(f"Section {i} references a joint outside the primary skeleton")
        result[i*MASK_STRIDE+joint//8] = 1 << (joint%8)
        # Retained donor drawables include chassis even in sections whose
        # vertex stream references only moving joints. Keep the vertex IDs.
        if include_root:
            result[i*MASK_STRIDE] |= 1
    return bytes(result)


def validate_section_masks(data,joints,count,flags, *, include_root=False):
    if len(data)!=len(joints)*MASK_STRIDE:
        raise ValueError("Incomplete per-section transform masks")
    if data!=section_masks(joints,count,flags,include_root=include_root):
        raise ValueError("Rigid geometry and per-section joint masks disagree. Recompile the vehicle.")
