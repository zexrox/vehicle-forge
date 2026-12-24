"""Exercise Studio import, cancellation and project persistence without native assets."""
from copy import deepcopy
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from PySide6.QtWidgets import QApplication
import main
import project
from donor_selection import candidate, DonorDialog


EXAMPLE = project.ROOT / "tests/fixtures/panel_vehicle/panel_vehicle.vehicle"
PANELS = {role: [{"node": node}] for role, node in (
    ("door_left", "DoorLeft"), ("door_right", "DoorRight"),
    ("hood", "Hood"), ("trunk", "Deck"))}


class DonorSelectionTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        self.original = project.load(EXAMPLE)
        self.path = EXAMPLE.with_suffix(".glb")
        self.original["source"] = str(self.path)
        self.doc, self.data = project.read_geometry_source(self.path)

    def select(self, p, panels=PANELS):
        return candidate(p, "deviant", panels, self.doc, self.data)

    def test_hidden_handling_fields_preserve_explicit_mass(self):
        with patch("main.runners.detect"):
            ui = main.Studio()
        self.addCleanup(ui.hide)
        ui.confirm_leave = lambda: True
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "mass.vehicle"
            for donor in ("schafter3", "italirsx"):
                original = deepcopy(self.original)
                original["fit"] = {}
                with patch.object(project, "native_build_inputs"):
                    p = candidate(original, donor, {}, self.doc, self.data)
                for mass in (1660, 1661, 2500):
                    with self.subTest(donor=donor, mass=mass):
                        p["fit"]["handling_overrides"] = {"fMass": mass}
                        project.save(path, p)
                        self.assertTrue(ui.open(path))
                        ui.sync()
                        self.assertEqual(ui.p["fit"]["handling_overrides"], {"fMass": mass})
                        if mass == 2500:
                            before = path.read_bytes()
                            with self.assertRaisesRegex(ValueError, "fMass"):
                                ui.save_file()
                            self.assertEqual(path.read_bytes(), before)
                            with self.assertRaisesRegex(ValueError, "fMass"):
                                project.validate(ui.p, source_only=True)
                        else:
                            ui.save_file()
                            self.assertTrue(ui.open(path))
                            self.assertEqual(ui.p["fit"]["handling_overrides"], {"fMass": mass})

    def test_experimental_fixed_body_profiles(self):
        for donor in ("schafter3","italirsx"):
            original=deepcopy(self.original)
            original["fit"]={}
            with patch.object(project,"native_build_inputs") as prepare:
                p=candidate(original,donor,{},self.doc,self.data)
                prepare.assert_called_once_with(donor,retained=False)
            self.assertEqual(p["config"]["donor"],donor)
            self.assertTrue(p["fit"]["private_handling_info"])
            self.assertEqual(original["template"],"phoenix")
            p["config"]["wheel_source"]="imported"
            with self.assertRaisesRegex(ValueError,"native wheels"):
                project.validate(p,source_only=True)

    def test_incompatible_handling_fails_before_reference_preparation(self):
        before = deepcopy(self.original)
        with patch.object(project, "native_build_inputs") as prepare:
            with self.assertRaisesRegex(ValueError, "schafter3.*fEngineInertia"):
                candidate(self.original, "schafter3", {}, self.doc, self.data)
            prepare.assert_not_called()
            result = candidate(self.original, "italirsx", {}, self.doc, self.data)
            self.assertEqual(result["fit"]["handling_overrides"], {"fEngineInertia": .3})
        self.assertEqual(self.original, before)

    def test_donor_controls_match_occupant_support(self):
        with patch("main.runners.detect"):
            ui = main.Studio()
        self.addCleanup(ui.hide)
        for donor in ("phoenix", "deviant", "schafter3", "italirsx"):
            with self.subTest(donor=donor):
                ui.p = deepcopy(self.original)
                ui.p["template"] = donor
                ui.p["config"]["donor"] = donor
                ui.p["fit"] = {"private_handling_info": True}
                ui.load_donor()
                self.assertEqual(ui.apply_seats.isEnabled(), donor in ("phoenix", "deviant"))
                self.assertEqual(ui.clean_components.isEnabled(), donor == "phoenix")
                self.assertEqual(ui.occupant.isEnabled(), donor != "deviant")

    def test_defaults_and_incompatible_overrides(self):
        before = deepcopy(self.original)
        self.assertEqual(candidate(self.original, "phoenix", {}, self.doc, self.data), before)
        with self.assertRaisesRegex(ValueError, "Unsupported Deviant fit"):
            self.select(self.original)
        with self.assertRaisesRegex(ValueError, "Assign"):
            self.select(self.original, {})
        with self.assertRaisesRegex(ValueError, "Unsupported native donor"):
            candidate(self.original, "unknown", {}, self.doc, self.data)
        self.assertEqual(self.original, before)

    def test_missing_resources_or_invalid_selectors_do_not_change_settings(self):
        self.original["fit"] = {}
        before = deepcopy(self.original)
        with patch("project.native_build_inputs", side_effect=ValueError("Missing donor input")) as check:
            with self.assertRaisesRegex(ValueError, "Missing donor input"):
                self.select(self.original)
            check.assert_called_once_with("deviant", retained=True)
            with self.assertRaisesRegex(ValueError, "Duplicate panel"):
                self.select(self.original, dict(PANELS, hood=PANELS["trunk"]))
            check.assert_called_once()
        self.assertEqual(self.original, before)

    def test_import_save_reopen_and_cancel_switch(self):
        with patch("main.runners.detect"):
            ui = main.Studio()
        ui.confirm_leave = lambda: True

        def choose(dialog):
            self.assertEqual(dialog.donor.currentData(), "phoenix")
            dialog.donor.setCurrentIndex(dialog.donor.findData("deviant"))
            for key, box in dialog.panel_boxes.items():
                box.setCurrentText(PANELS[key][0]["node"])
                self.assertEqual(box.currentData(), PANELS[key])
            dialog.accept()
            return dialog.result()

        with patch.object(DonorDialog, "exec", choose), patch("project.native_build_inputs"), \
                patch("donor_selection.check_hinges"), patch("donor_selection.QMessageBox.warning") as error:
            self.assertTrue(ui.open(self.path), error.call_args)
        with tempfile.TemporaryDirectory() as directory:
            ui.path = Path(directory) / "test.vehicle"
            ui.save_file()
            self.assertTrue(ui.open(ui.path))
            self.assertEqual(ui.template.currentData(), "deviant")
            self.assertEqual(ui.p["config"]["donor"], "deviant")
            self.assertEqual(ui.p["config"]["panels"], PANELS)
            self.assertTrue(ui.p["fit"]["private_handling_info"])
            self.assertFalse(ui.clean_components.isEnabled())
            before = deepcopy(ui.p)
            with patch.object(DonorDialog, "exec", return_value=0):
                ui.template.setCurrentIndex(ui.template.findData("phoenix"))
                ui.choose_donor()
                self.assertEqual(ui.template.currentData(), "deviant")
                self.assertEqual(ui.p, before)
                self.assertFalse(ui.open(self.path))
                self.assertEqual(ui.p, before)
            self.assertTrue(ui.open(EXAMPLE))
            self.assertEqual(ui.template.currentData(), "phoenix")
            self.assertTrue(ui.clean_components.isEnabled())
            self.assertEqual(ui.p["fit"]["handling_overrides"], self.original["fit"]["handling_overrides"])
        ui.hide()
