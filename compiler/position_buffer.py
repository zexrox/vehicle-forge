"""Encode the eight-byte position stream of a RAGE9 geometry, in target axes."""
import math
import struct

AXES = ((2, 1, 0), (2, 0, 1), (0, 1, 2))
MAXIMUM = (0xffffff, 0xffffff, 0xffff)


def float32(value):
    return struct.unpack("<f", struct.pack("<f", value))[0]


def decode_positions(data, offset, length, count):
    """Return vehicle-space positions in the original vertex order."""
    import numpy as np
    start = (struct.unpack_from("<I", data, offset)[0] >> 8)*2
    *origin, axis, dx, dy, dz, _ = struct.unpack_from("<3fI4f", data, offset+96)
    steps = (dx, dy, dz)
    if (not 128 <= start <= length-8*count or axis >= len(AXES)
            or not all(map(math.isfinite, (*origin, *steps))) or min(steps) <= 0):
        raise ValueError("Invalid panel position stream")
    a, b = np.frombuffer(data, "<u4", count*2, offset+start).reshape(-1,2).T
    packed = (a >> 8, ((b & 65535) << 8) | (a & 255), b >> 16)
    points = np.empty((count, 3))
    for i, values, base, step in zip(AXES[axis], packed, origin, steps):
        points[:, i] = base + values*step
    return points


def position_bounds(data, offset, length, count):
    """Read back the fitted AABB from the generated position stream."""
    points = decode_positions(data, offset, length, count)
    return points.min(axis=0).tolist(), points.max(axis=0).tolist()


def encode_positions(vertices):
    """Return the 32-byte quantisation record and the packed vertex positions."""
    points = [tuple(map(float32, p)) for p in vertices]
    if not points or any(len(p) != 3 or not all(map(math.isfinite, p)) for p in points):
        raise ValueError("positions must be finite triples")
    origin = tuple(map(min, zip(*points)))
    extent = [float32(m - o) for m, o in zip(map(max, zip(*points)), origin)]
    axis = min(range(3), key=extent.__getitem__)
    order = AXES[axis]
    lower = [origin[i] for i in order]
    steps = [float32(max(extent[i], 1e-12) * float32(1 / limit)) for i, limit in zip(order, MAXIMUM)]
    if not all(map(math.isfinite, steps)):
        raise ValueError("position extent exceeds format")
    record = struct.pack("<3fI4f", *lower, axis, *steps, 4)
    elements = bytearray()
    for point in points:
        a, b, c = [min(limit, max(0, math.floor((point[i] - o) / scale + 0.5)))
                   for i, o, scale, limit in zip(order, lower, steps, MAXIMUM)]
        elements.extend(struct.pack("<II", (a << 8) | (b & 255), (c << 16) | (b >> 8)))
    return record, bytes(elements)
