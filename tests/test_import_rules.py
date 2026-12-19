from types import SimpleNamespace
import unittest
from unittest.mock import patch
import numpy as np
import project
from glb_geometry import validate_links
from import_rules import Analysis,apply_verified,dimensions,parts,materials,geometry,fit


def sample():
    a=Analysis.__new__(Analysis)
    a.key="fit.axes"
    a.data={}
    a.rows=[]
    a.doc={"nodes":[],"meshes":[],"materials":[]}
    a.p={"fit":{},"identityOrigins":{},"template":"phoenix",
         "config":{"wheel_source":"native","orientation":[0,0,0,1],"material_overrides":{}}}
    a.scene={"seats":{},"wheels":{},"bounds":[[-1,0,-2],[1,1.5,2]],"matrices":{},"backwards":False}
    return a


class ImportRules(unittest.TestCase):
    def test_native_brake_default_without_optional_auto_import(self):
        p = sample().p
        for mode in ("auto", "compatibility", "manual"):
            p["config"]["import_mode"] = mode
            self.assertEqual(project.effective_fit(p)["brake_scale"], .4)
            self.assertTrue(project.effective_fit(p)["orient_right_wheels"])
            self.assertEqual(p["fit"], {})
        p["fit"]["brake_scale"] = .65
        self.assertEqual(project.effective_fit(p)["brake_scale"], .65)
        p["fit"].clear()
        p["fit"]["orient_right_wheels"] = False
        self.assertTrue(project.effective_fit(p)["orient_right_wheels"])
        p["fit"]["orient_right_wheels"] = True
        p["config"]["wheel_source"] = "imported"
        self.assertNotIn("orient_right_wheels", project.effective_fit(p))
        self.assertNotIn("brake_scale", project.effective_fit(p))
        del p["config"]["wheel_source"]
        self.assertNotIn("orient_right_wheels", project.effective_fit(p))

    def test_visual_cleanup_is_phoenix_only(self):
        from main import Studio
        from unittest.mock import Mock
        for donor in ("phoenix", "deviant"):
            a=sample()
            a.p["template"]=donor
            box=Mock()
            ui=SimpleNamespace(p=a.p, attachments={"part":box}, say=Mock())
            Studio.clean_donor(ui)
            parts(a)
            self.assertEqual(any(r["component"]=="Donor" for r in a.rows), donor=="phoenix")
            if donor=="phoenix":
                box.setChecked.assert_called_once_with(False)
            else:
                box.setChecked.assert_not_called()

    def test_fit_names_the_active_donor(self):
        a=sample()
        a.p["template"]="deviant"
        mounts=[{"bone":"wheel_"+k,"centre":[x,-z,0]}
                for k,x,z in (("lf",-1,-2),("rf",1,-2),("lr",-1,2),("rr",1,2))]
        a.scene["wheels"]={m["bone"][6:]:dict(center=[x,0,-y],radius=1,node=k)
                           for k,m in enumerate(mounts) for x,y,_ in [m["centre"]]}
        with patch("import_rules.reference_data.reference",return_value=(None,{"wheel_mounts":mounts})) as ref:
            fit(a)
        ref.assert_called_once_with("deviant.zft")
        self.assertTrue(any(r["component"].startswith("Deviant") for r in a.rows))

    def test_fit(self):
        a=sample()
        mounts={k:[x,0,z] for k,x,z in (("lf",-1,-2),("rf",1,-2),("lr",-1,2),("rr",1,2))}
        for units in (.01,1,100):
            a.scene["wheels"]={k:dict(center=np.array(v)*units) for k,v in mounts.items()}
            d=dimensions(a.scene,mounts)
            self.assertEqual(d["score"],100)
            self.assertAlmostEqual(d["estimated_scale"],1/units)
        a.scene["wheels"]["lf"]["center"][0]*=2
        self.assertLess(dimensions(a.scene,mounts)["score"],90)

    def test_parts(self):
        a=sample()
        a.key="scene.parts"
        a.doc["nodes"]=[{"name":"Interior","children":[1,2]},{"name":"Seat A"},{"name":"Seat B"}]
        a.scene["seats"]={"left":{},"right":{}}
        parts(a)
        self.assertEqual(a.data["components"]["seat"],[1,2])
        a.p["fit"]["brake_scale"]=.65
        a.p["config"]["seat_preview"]={"right":{"yaw":25}}
        apply_verified(a.p,a.doc,b"")
        self.assertEqual(a.p["fit"]["brake_scale"],.65)
        self.assertEqual(a.p["config"]["seat_preview"]["right"]["yaw"],25)
        self.assertFalse(apply_verified(a.p,a.doc,b""))

    def test_geometry(self):
        a=sample()
        a.key="mesh.integrity"
        a.doc["nodes"]=[{"mesh":-1}]
        with self.assertRaisesRegex(ValueError,"invalid meshes"):
            validate_links(a.doc)
        a.doc["materials"]=[{}]
        a.doc["meshes"]=[dict(primitives=[dict(attributes={"POSITION":0},material=0)])]
        a.blob=b""
        with patch("import_rules.array",return_value=np.zeros((3,3))):
            geometry(a)
        self.assertEqual(a.data["geometry"]["degenerate"],1)
        self.assertEqual(a.data["geometry"]["missing_normals"],1)

    def test_materials(self):
        a=sample()
        a.key="material.pbr"
        a.doc["materials"]=[{"name":"dark","pbrMetallicRoughness":{"baseColorFactor":[0,0,0,1]}}]
        materials(a)
        self.assertTrue(any("near-black" in i["cause"] for i in a.rows))
        self.assertEqual(a.doc["materials"][0]["pbrMetallicRoughness"]["baseColorFactor"],[0,0,0,1])
