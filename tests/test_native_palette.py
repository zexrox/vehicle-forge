import unittest

import project
from native_palette import MASK_STRIDE, section_masks, validate_section_masks


def active_indices(storage, sections, count):
    # Independent replay of the native 36-dword stride and whole-word scan.
    words=(count+31)//32
    bits=0
    for i in range(sections):
        offset=36*4*i
        bits |= int.from_bytes(storage[offset:offset+words*4],"little")
    return [i for i in range(32*words) if bits>>i&1]


class NativePalette(unittest.TestCase):
    def test_legacy_neighbor_data_becomes_phantom_joint(self):
        old=bytearray(2*144)
        old[0]=1
        # An adjacent table could supply arbitrary padding bits when
        # the next section was read past the old 40-byte allocation.
        old[144+36]=128
        self.assertEqual(active_indices(old,2,295),[0,295])
        with self.assertRaises(ValueError):
            validate_section_masks(old,[0,0],295,0x31)
        with self.assertRaises(ValueError):
            validate_section_masks(old[:40],[0,0],295,0x31)
        fixed=section_masks([0,0],295,0x31)
        self.assertEqual(active_indices(fixed,2,295),[0])

    def test_different_joints_and_lods(self):
        for joints in ([0],[294,0,31,32,256],[3]*13,[0]*141,[1]*272):
            data=section_masks(joints,295,0x31)
            self.assertEqual(len(data),144*len(joints))
            self.assertEqual(active_indices(data,len(joints),295),sorted(set(joints)))
            for i,joint in enumerate(joints):
                self.assertEqual(int.from_bytes(data[i*144:(i+1)*144],"little"),1<<joint)
            validate_section_masks(data,joints,295,0x31)

    def test_reject_swapped_sections_even_with_same_joint_union(self):
        data = section_masks([0, 294], 295, 0x31)
        swapped = data[144:] + data[:144]
        self.assertEqual(active_indices(data, 2, 295), active_indices(swapped, 2, 295))
        with self.assertRaises(ValueError):
            validate_section_masks(swapped, [0, 294], 295, 0x31)

    def test_retained_panel_masks_include_chassis_and_the_visual_joint(self):
        joints=[0, 1, 51, 61, 60, 70, 294]
        raw=section_masks(joints,295,0x31,include_root=True)
        for i,joint in enumerate(joints):
            row=raw[i*MASK_STRIDE:(i+1)*MASK_STRIDE]
            self.assertEqual(int.from_bytes(row,"little"),1 | 1<<joint)
        validate_section_masks(raw,joints,295,0x31,include_root=True)
        for bit in (0,60):
            bad=bytearray(raw)
            bad[4*MASK_STRIDE+bit//8]^=1<<(bit%8)
            with self.assertRaisesRegex(ValueError,"masks disagree"):
                validate_section_masks(bad,joints,295,0x31,include_root=True)

    def test_reject_malformed_record_in_each_lod(self):
        for lod, joints in (("base", [1]), ("mid", [32, 294]), ("high", [12] * 13)):
            data = section_masks(joints, 295, 0x31)
            for defect, payload in (("short", data[:-1]), ("long", data + bytes(1)),
                                    ("padding", data[:-1] + bytes([1]))):
                with self.subTest(lod=lod, defect=defect), self.assertRaises(ValueError):
                    validate_section_masks(payload, joints, 295, 0x31)

    def test_empty_pool_still_requires_a_relocatable_address(self):
        from startup_component import pool_fits
        self.assertTrue(pool_fits(48,16,64))
        self.assertTrue(pool_fits(48,0,64))
        self.assertFalse(pool_fits(64,0,64))
        self.assertFalse(pool_fits(48,17,64))

    def test_index_and_flags(self):
        for index in (-1,295,319):
            with self.assertRaises(ValueError):section_masks([index],295,0x31)
        with self.assertRaises(ValueError):section_masks([0],295,0x11)
        with self.assertRaises(ValueError):section_masks([1],8*MASK_STRIDE+1,0x31)
