import json
import os
import struct
import unittest
from pathlib import Path
import handling_catalog as h


class HandlingCatalog(unittest.TestCase):
    def test_reject_invalid_overrides(self):
        for values,private in [({"fBrakeForce":0.3},False),({"unknown":1},True),
                ({"fBrakeForce":True},True),({"fBrakeForce":float("nan")},True),
                ({"fBrakeForce":0},True),({"fBrakeForce":100},True)]:
            with self.assertRaises(ValueError):
                h.validate(values,private)

    def test_separate_preset_bindings(self):
        import mmh3
        from unittest.mock import patch
        from handling_info import validate_presets
        name="private_trial"
        data=bytearray(208+144+480)
        tables=[(0x78814510,208,0x50000000),(0x51019114,144,0x50000000+208),
                (0xfc1c7000,480,0x50000000+352)]
        struct.pack_into("<I",data,8,42)
        struct.pack_into("<Q",data,24,mmh3.hash64(name.encode(),signed=False)[0])
        for offset in (224,364,604):
            struct.pack_into("<II",data,offset,42,h.hash32(name))
        with patch("late_vehicle_package.directory",return_value=tables):
            validate_presets(data,name)
            for offset in (228,368,608):
                bad=data.copy()
                struct.pack_into("<I",bad,offset,h.hash32("phoenix"))
                with self.assertRaisesRegex(ValueError,"preset mismatch"):
                    validate_presets(bad,name)

    def test_additional_private_profiles(self):
        if not os.environ.get("FORGE_TEST_DATA_ARCHIVE"):
            self.skipTest("set FORGE_TEST_DATA_ARCHIVE to an authorized data.rpf")
        stock=h.original(Path(os.environ["FORGE_TEST_DATA_ARCHIVE"]))
        donors={"test_sedan":"schafter3","test_sport":"italirsx"}
        values={"test_sedan":{"fMass":1830,"fSteeringLock":.56559,"fBrakeForce":.4134},
                "test_sport":{"fMass":1350}}
        data=h.extend(stock,list(donors),values,donors=donors)
        self.assertEqual(data,h.extend(stock,sorted(donors,reverse=True),values,donors=donors))
        blocks=h.split(data)
        for i,name in enumerate(sorted(donors),1097):
            n,used,ptr=struct.unpack_from("<IIQ",blocks[79],i*72+16)
            self.assertEqual((n,used),(7,7) if name=="test_sedan" else (8,8))
            refs=struct.unpack_from(f"<{n}Q",blocks[7],ptr>>20)
            mass,=[r>>20 for r in refs if r&0xfffff==65]
            self.assertEqual(struct.unpack_from("<f",blocks[65],mass+8)[0],values[name]["fMass"])
        with self.assertRaisesRegex(ValueError,"Unverified"):
            h.extend(stock,list(donors),{"test_sedan":{"fEngineInertia":.3}},donors=donors)

    def test_wrong_version(self):
        with self.assertRaises(ValueError):
            h.extend(b"unsupported", ["test_car"])

    def test_local_private_profiles(self):
        if not os.environ.get("FORGE_TEST_DATA_ARCHIVE"):
            self.skipTest("set FORGE_TEST_DATA_ARCHIVE to an authorized data.rpf")
        source = Path(os.environ["FORGE_TEST_DATA_ARCHIVE"]).resolve(strict=True)

        stock = h.original(source)
        self.assertEqual(h.extend(stock,[]),stock)
        with self.assertRaises(ValueError):
            h.extend(stock,["phoenix"])
        original = h.split(stock)
        donors={"test_one":"deviant","test_two":"phoenix"}
        mixed=h.split(h.extend(stock,reversed(donors),donors=donors))
        for i,(model,donor) in enumerate(donors.items(),1097):
            self.assertEqual(struct.unpack_from("<I",mixed[79],i*72+8)[0],h.hash32(model))
            source=next(j for j in range(1097) if
                        struct.unpack_from("<I",original[79],j*72+8)[0]==h.hash32(donor))
            def components(blocks,index):
                ptr=struct.unpack_from("<Q",blocks[79],index*72+24)[0]
                for ref in struct.unpack_from("<8Q",blocks[7],ptr>>20):
                    block,start=ref&0xfffff,ref>>20
                    data=blocks[block][start:start+h.STRIDES[block]]
                    if block==96:
                        axle=struct.unpack_from("<Q",data,8)[0]>>20
                        data=data[:8]+data[16:]+blocks[105][axle:axle+480]
                    yield block,data
            self.assertEqual(list(components(mixed,i)),list(components(original,source)))
        with self.assertRaisesRegex(ValueError,"stock handling"):
            h.extend(stock,donors,{"test_one":{"fMass":1600}},donors=donors)
        result = h.split(h.extend(stock,["test_one","test_two"],{"test_one":{"fMass":2100,"fSteeringLock":0.35},"test_two":{"fBrakeForce":0.1875,"fSuspensionRaise":0.05,"fEngineInertia":1.0}}))
        for index in (7,79,105,*h.STRIDES):
            self.assertTrue(result[index].startswith(original[index]))
        root,count,capacity = struct.unpack_from("<QHH",result[62])
        self.assertEqual((root & 0xfffff,count,capacity),(7,1099,1099))
        table = result[7][root>>20:]
        self.assertEqual(table[:1097*8],original[7][:1097*8])
        for i,name in enumerate(["test_one","test_two"],1097):
            pointer, = struct.unpack_from("<Q",table,i*8)
            self.assertEqual(pointer,79 | (72*i<<20))
            self.assertEqual(struct.unpack_from("<I",result[79],i*72+8)[0],h.hash32(name))
            array, = struct.unpack_from("<Q",result[79],i*72+24)
            for ptr in struct.unpack_from("<8Q",result[7],array>>20):
                block = ptr & 0xfffff
                if block==93:
                    self.assertAlmostEqual(struct.unpack_from("<f",result[block],(ptr>>20)+24)[0],
                                           1.0 if name=="test_two" else 0.165)
                if block==96:
                    axle,count,capacity=struct.unpack_from("<QHH",result[96],(ptr>>20)+8)
                    self.assertEqual((axle&0xfffff,count,capacity),(105,2,2))
                    self.assertEqual(axle>>20,len(original[105])+(i-1097)*480)
                    for offset in (156,396):
                        self.assertAlmostEqual(struct.unpack_from("<f",result[105],(axle>>20)+offset)[0],
                                               0.05 if name=="test_two" else 0.02)
                if block==65:
                    self.assertEqual(struct.unpack_from("<f",result[block],(ptr>>20)+8)[0],
                                     2100 if name=="test_one" else 1660)
                if block==86:
                    self.assertAlmostEqual(struct.unpack_from("<f",result[block],(ptr>>20)+8)[0],
                                           0.35 if name=="test_one" else 0.725)
                    self.assertEqual(struct.unpack_from("<f",result[block],(ptr>>20)+180)[0],
                                     0.1875 if name=="test_two" else 0.375)
                self.assertEqual(ptr>>20,len(original[block])+(i-1097)*h.STRIDES[block])
