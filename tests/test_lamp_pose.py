import unittest

import numpy as np
from lamp_pose import targets


class LampPoseTests(unittest.TestCase):
    def setUp(self):
        self.placement = np.array([[2,0,0,.1],[0,2,0,-1],[0,0,3,.5],[0,0,0,1]])
        self.lamps = {"2:0:1":{"position":[-.3,.6,-.9]}}
        self.regions = {"2:0:1":[1,2,3]}
        self.mapping = {(2,0):{1:"headlight_l"}}

    def resolve(self, manual=None):
        return targets(self.placement,self.lamps,self.regions,self.mapping,manual or {})

    def test_scale_offset_and_axis(self):
        np.testing.assert_allclose(self.resolve()["headlight_l"],[-.5,2.2,.2])

    def test_override_in_oriented_source_units(self):
        np.testing.assert_allclose(self.resolve({"2:0:1":[-.35,.6,-.9]})["headlight_l"],[-.6,2.2,.2])

    def test_no_guess_for_unbound_lamp(self):
        self.mapping.clear()
        self.assertEqual(self.resolve(),{})

    def test_cover_does_not_displace_emitter(self):
        self.mapping[2,0][4] = "headlight_l_glass"
        self.regions["2:0:4"] = [4,5,6]
        self.lamps["2:0:4"] = {"position":[-.4,.65,-.9]}
        np.testing.assert_allclose(self.resolve()["headlight_l"],[-.5,2.2,.2])

    def test_shared_optic_does_not_override_separate_or_ambiguous_beams(self):
        from lamp_pose import shared_beam_targets
        low = {"role":"low", "side":"left"}
        lamps = {"a":low}
        bones = [{"name":"headlight_hi_l"}]
        source = self.resolve()
        def fit():
            return shared_beam_targets(source, lamps, bones)
        np.testing.assert_allclose(fit()["headlight_hi_l"],source["headlight_l"])
        self.assertNotIn("headlight_hi_l",source)
        self.assertNotIn("headlight_hi_l",shared_beam_targets(source, lamps, []))
        lamps["b"] = low
        self.assertNotIn("headlight_hi_l",fit())
        lamps["b"] = dict(low, role="high")
        self.assertNotIn("headlight_hi_l",fit())
        source["headlight_hi_l"] = np.ones(3)
        np.testing.assert_array_equal(fit()["headlight_hi_l"],np.ones(3))

    def test_beam_basis_and_quaternion_agree(self):
        from lamp_pose import beam_rotation
        for yaw in (-25,25):
            basis,(x,y,z,w)=beam_rotation(yaw,-12.)
            forward=np.array([2*(x*y-z*w),1-2*(x*x+z*z),2*(y*z+x*w)])
            np.testing.assert_allclose(basis[1],forward)
            np.testing.assert_allclose(basis@basis.T,np.eye(3),atol=1e-12)
            self.assertAlmostEqual(np.degrees(np.arctan2(forward[0],forward[1])),yaw)
            self.assertAlmostEqual(np.degrees(np.arcsin(forward[2])),-12.)
        for args in ((np.nan,0),(0,91)):
            with self.assertRaises(ValueError):
                beam_rotation(*args)

    def test_invalid_manual_position(self):
        for vec in ([0,0],[1,2,float("nan")],[0,0,100]):
            with self.assertRaises(ValueError):
                self.resolve({"2:0:1":vec})

    def test_rotated_parent_and_cover_follow_translation(self):
        import struct
        from types import SimpleNamespace
        from lamp_pose import translate
        v = bytearray(2048)
        pointers = {124:200, 240:400, 248:700, 256:1000, 160:1300, 1332:1500}
        struct.pack_into("<Q",v,160,1300)
        struct.pack_into("<H",v,308,3)
        basis = np.eye(4)
        basis[:2,:2] = [[0,1],[-1,0]]
        bones = [dict(index=i, parent=i-1 if i else None, name=name,
                      translation=[0]*3, pivot=[0]*3, bind_matrix=basis)
                 for i,name in enumerate(("root","headlight_l","headlight_l_glass"))]
        translate(SimpleNamespace(v=v, draw=100, ptr=pointers.get),bones,
                  {"headlight_l":np.array([0.,.1,0.])})
        def xyz(i):
            return struct.unpack_from("<3f",v,i)
        for offset in (400+80+16,1000+64+48):
            np.testing.assert_allclose(xyz(offset),[.1,0,0])
        for i in (1,2):
            np.testing.assert_allclose(xyz(700+64*i+48),[-.1,0,0])
            np.testing.assert_allclose(xyz(1500+48*i+16),[0,.1,0])
        self.assertEqual(xyz(1000+128+48),(0,0,0))

    def test_nested_schafter_indicator_uses_absolute_target(self):
        import struct
        from types import SimpleNamespace
        from joint_pose import translate as generic
        from lamp_pose import translate
        v = bytearray(2048)
        pointers = {124:200, 240:400, 248:800, 256:1100, 160:1400, 1432:1500}
        struct.pack_into("<Q", v, 160, 1400)
        struct.pack_into("<H", v, 308, 4)
        fragment = SimpleNamespace(v=v, draw=100, ptr=pointers.get)
        basis = np.eye(4)
        basis[:2,:2] = [[0,1],[-1,0]]
        names = ("root", "headlight_hi_r", "indicator_rf", "indicator_rf_glass")
        bones = [dict(index=i, parent=i-1 if i else None, name=name,
                      translation=[0]*3, pivot=[0]*3, bind_matrix=basis)
                 for i,name in enumerate(names)]
        targets = {names[1]:np.array([0.,.2,0.]), names[2]:np.array([0.,.3,0.])}
        before = bytes(v)
        with self.assertRaisesRegex(ValueError, "hierarchy"):
            generic(fragment, bones, targets)
        self.assertEqual(v, before)
        translate(fragment, bones, targets)
        for i, (local, world) in enumerate(((.2,.2),(.1,.3),(0.,.3)), 1):
            for offset in (400+80*i+16, 1100+64*i+48):
                np.testing.assert_allclose(struct.unpack_from("<3f",v,offset), [local,0,0])
            np.testing.assert_allclose(struct.unpack_from("<3f",v,800+64*i+48), [-world,0,0])
            np.testing.assert_allclose(struct.unpack_from("<3f",v,1500+48*i+16), [0,world,0])
