"""Private reference resource assembly. Offsets in generated streams remain section-relative."""
import struct
from resource_packer import ResourcePacker

VIRTUAL = 0x50000000
PHYSICAL = 0x60000000


def append(section, payload, alignment=16):
    section.extend(bytes(-len(section) % alignment))
    start = len(section)
    section.extend(payload)
    return start


class FragmentView:
    def __init__(self, system, graphics):
        self.v = system
        self.p = graphics
        self.draw = self.ptr(24)

    def ptr(self, field):
        at = struct.unpack_from("<Q", self.v, field)[0] - VIRTUAL
        if not 0 <= at < len(self.v):
            raise ValueError(f"invalid system reference at {field}")
        return at


class ReferenceFragment(FragmentView):
    def __init__(self, path):
        data = path.read_bytes()
        v, p = (n & ~15 for n in struct.unpack_from("<II", data, 8))
        if data[:8] != b"RSC8\x62\x1f\0\0" or 16+v+p != len(data):
            raise ValueError("expected a stored vehicle fragment")
        super().__init__(bytearray(data[16:16+v]), bytearray(data[16+v:]))
        self.group = self.ptr(self.draw+16)

    def link(self, field, target):
        struct.pack_into("<Q", self.v, field, VIRTUAL+target)

    def clone(self, offset, size):
        if not 0 <= offset <= len(self.v)-size:
            raise ValueError("source allocation outside virtual section")
        return append(self.v,self.v[offset:offset+size])

    def rename_vehicle(self, original, model):
        from fragment_names import write_drawable_name, write_fragment_name
        for writer, size in ((write_fragment_name, len(model) + 1),
                             (write_drawable_name, len(model) + 5)):
            slot = append(self.v, bytes(size))
            self.v[:] = writer(self.v, original, model, string_offset=slot, reserved_size=size)

    def finish(self):
        append(self.p,b"",65536)
        # A stored reference uses a map of full 64-KiB pieces and a tail in each section.
        page_map = append(self.v,bytes(48))
        self.link(8,page_map)
        # Keep appended native objects contiguous even when their offsets span
        # the former boundary between the 64-KiB run and its short tail.
        append(self.v,b"",65536)
        for field,size in ((8,len(self.v)),(9,len(self.p))):
            self.v[page_map+field] = int(size>=65536)+int(size%65536!=0)
        return ResourcePacker.stored_vehicle_fragment(self.v,self.p)
