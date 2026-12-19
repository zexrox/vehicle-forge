"""Transfer opaque slot 17 records for fitted 1.0.2.1 shells.

The first donor vertex can belong to a door. Its record is unsuitable as a
default for unrelated parts. Keep all eight bytes together and only sample
rigid vertices on the corresponding part of this donor level.
"""
import numpy as np
from panels import JOINTS, PANELS, word
from position_buffer import decode_positions
from reference_fragment import PHYSICAL


def records(v, p, decl, offset, length, count):
    header = word(p, offset + 17*4, "I")
    start = (header >> 8)*2
    if (header & 255 != 0x42 or v[decl+208+33] != 8 or v[decl+260+33] != 16
            or word(v, decl+33*4, "I") != start or not 128 <= start <= length-8*count):
        raise ValueError("Invalid deformation stream")
    return np.frombuffer(p, "<u8", count, offset+start)


def rigid_samples(f, lod):
    level = f.ptr(f.draw+80+8*lod)
    for model in range(word(f.v, level+8)):
        m = f.ptr(f.ptr(level)+8*model)
        for section in range(word(f.v, m+16)):
            geom = f.ptr(f.ptr(m+8)+8*section)
            vb = f.ptr(geom+8)
            decl = f.ptr(vb+64)
            width = f.v[decl+208+20]
            if width not in (1, 2):
                continue
            offset = word(f.v, vb+24, "Q") - PHYSICAL
            length = 4*word(f.v, vb+8, "I")
            count = word(f.v, decl+312, "Q") >> 10
            start = word(f.v, decl+20*4, "I")
            if (not 0 <= offset <= len(f.p)-length or not count
                    or not 128 <= start <= length-width*count):
                raise ValueError("Invalid donor joint stream")
            ids = np.frombuffer(f.p, "<u"+str(width), count, offset+start)
            xyz = decode_positions(f.p, offset, length, count)
            yield ids, xyz, records(f.v, f.p, decl, offset, length, count)


def bindings(f, lod, donor, skeleton):
    bones = {b["name"]: b["index"] for b in skeleton}
    samples = list(rigid_samples(f, lod))
    if not samples:
        raise ValueError(f"No rigid donor geometry at LOD {lod}")
    ids, points, values = (np.concatenate(rows) for rows in zip(*samples))
    result = {}
    for name in ("chassis", *JOINTS.values()):
        joint = bones[name]
        selected = ids == joint
        # The base Deviant stores its lids on bonnet and boot directly.
        if donor == "deviant" and name in ("bonnet_mesh", "boot_mesh") and not selected.any():
            selected = ids == bones[PANELS[name]]
        if not selected.any():
            raise ValueError(f"No donor deformation samples for {name} at LOD {lod}")
        result[joint] = points[selected], values[selected]
    return result


def transfer(samples, bone, points):
    if bone not in samples:
        raise ValueError(f"No deformation binding for joint {bone}")
    source, values = samples[bone]
    # Limit temporary distance arrays even for a large imported mesh.
    result = np.empty(len(points), dtype="<u8")
    for i in range(0, len(points), 64):
        batch = np.asarray(points[i:i+64], dtype=float)
        distance = (batch[:, None, 0] - source[:, 0])**2
        for axis in (1, 2):
            distance += (batch[:, None, axis] - source[:, axis])**2
        result[i:i+len(batch)] = values[distance.argmin(axis=1)]
    return result.tobytes()
