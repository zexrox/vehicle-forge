"""Explicit donor and moving panel selection for model imports and open projects."""
from copy import deepcopy

import numpy as np
from PySide6.QtCore import Qt
from PySide6.QtWidgets import (QComboBox, QDialog, QDialogButtonBox, QFormLayout,
                               QLabel, QLineEdit, QMessageBox, QProgressDialog)
import project
from complex_drawable import parts, scene_nodes
from donor_profiles import require
from panels import JOINTS, alignment


ROLES = {"door_left": "Left front door", "door_right": "Right front door",
         "hood": "Hood", "trunk": "Trunk"}


def donor_box():
    box = QComboBox()
    for key in ("phoenix", "deviant", "schafter3", "italirsx"):
        box.addItem({"italirsx":"Itali RSX","schafter3":"Schafter3"}.get(key,key.title()) + (" · Experimental" if key!="phoenix" else "") + "   /   1.0.2.1", key)
    return box


def choices(doc, config):
    """Keep selectors in source coordinates even when guides were filtered out."""
    result = []
    for i, _, wheel in scene_nodes(doc, config)[0]:
        if wheel:
            continue
        node = doc["nodes"][i]
        mesh = doc["meshes"][node["mesh"]]
        indices = mesh.get("_source_primitives", range(len(mesh["primitives"])))
        if not indices:
            continue
        name = node["name"]
        result.append((name, [{"node": name}]))
        if len(indices) > 1:
            for j in indices:
                result.append((f"{name} / primitive {j}", [{"node": name, "primitive": j}]))
    return sorted(result, key=lambda item: item[0].casefold())


def check_hinges(doc, data, cfg, donor):
    """Catch a wrong side, missed pivot or bad axle fit before accepting the selection."""
    from reference_data import reference
    _, ref = reference(donor + "_hi.zft")
    pivots = {b["name"]: b["pivot"] for b in ref["drawable"]["skeleton"]}
    owners = {}
    bounds = []
    for points, *_ in parts(doc, data, cfg, ref, 0, panel_sections=owners):
        vertices = np.asarray(points)
        bounds.append((vertices.min(0), vertices.max(0)))
    for role in cfg["panels"]:
        if not owners.get(role):
            raise ValueError("Missing geometry for " + role)
        alignment(role, pivots[JOINTS[role]], [bounds[i] for i in owners[role]])


def candidate(original, donor, panels, doc, data):
    """Validate on a copy. Never clear a conflicting override to force a fit."""
    require(donor)
    p = deepcopy(original)
    cfg, fit = p["config"], p["fit"]
    if donor != p["template"] or "donor" in cfg:
        cfg["donor"] = donor
    p["template"] = donor
    if donor in ("schafter3","italirsx"):
        fit["private_handling_info"]=True
    if donor == "deviant":
        missing = [title for role, title in ROLES.items() if not panels.get(role)]
        if missing:
            raise ValueError("Assign " + ", ".join(missing) +
                             ". A fused body needs separate surfaces or Phoenix.")
        cfg["panels"] = deepcopy(panels)
        cfg["retain_donor_windows"] = True
        fit["private_handling_info"] = True
    if donor == "deviant" or donor != original["template"]:
        project.validate(p, source_only=True)
        project.native_build_inputs(donor, retained=cfg.get("retain_donor_windows", False))
        if cfg.get("panels"):
            check_hinges(doc, data, cfg, donor)
    return p


class DonorDialog(QDialog):
    def __init__(self, owner, original, doc, data, *, initial=None, importing=False):
        super().__init__(owner)
        self.original, self.doc, self.data = original, doc, data
        self.setWindowTitle("Create vehicle" if importing else "Native donor")
        self.setMinimumWidth(490)
        form = QFormLayout(self)
        self.fields = {}
        if importing:
            for key, label in (("name", "Display name"), ("manufacturer", "Manufacturer"),
                               ("model", "Model ID")):
                self.fields[key] = QLineEdit(original[key])
                form.addRow(label, self.fields[key])
            form.addRow(QLabel(f"{len(doc['meshes'])} meshes · {len(doc.get('materials', []))} materials"))
        self.donor = donor_box()
        self.donor.setCurrentIndex(self.donor.findData(initial or original["template"]))
        form.addRow("Native donor", self.donor)
        self.hint = QLabel()
        self.hint.setWordWrap(True)
        form.addRow(self.hint)
        self.panel_boxes = {}
        options = choices(doc, original["config"])
        for role, label in ROLES.items():
            box = QComboBox()
            box.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
            box.addItem("Choose a surface…", None)
            for title, selection in options:
                box.addItem(title, selection)
            saved = original["config"].get("panels", {}).get(role)
            if saved:
                index = next((i for i in range(box.count()) if box.itemData(i) == saved), None)
                if index is None:
                    box.addItem("Saved selection · " + str(len(saved)) + " selectors", saved)
                    index = box.count() - 1
                box.setCurrentIndex(index)
            form.addRow(label, box)
            self.panel_boxes[role] = box
        buttons = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        form.addRow(buttons)
        self.donor.currentIndexChanged.connect(self.update_fields)
        self.update_fields()

    def update_fields(self):
        deviant = self.donor.currentData() == "deviant"
        self.hint.setText(
            "Deviant is experimental. Studio prepares its local resources as needed. It requires native wheels, retained glass and private "
            "handling with stock settings. Select four separate moving surfaces."
            if deviant else "Experimental fixed body. Requires native wheels and private handling."
            if self.donor.currentData() in ("schafter3","italirsx") else "Phoenix supports a fixed body. Existing panel assignments and handling settings are kept.")
        for box in self.panel_boxes.values():
            self.layout().setRowVisible(box, deviant)

    def accept(self):
        p = deepcopy(self.original)
        for key, field in self.fields.items():
            if field.isModified():
                p[key] = field.text().strip()
                p.setdefault("identityOrigins", {})[key] = "User"
        try:
            panels = {key: box.currentData() for key, box in self.panel_boxes.items()}
            donor=self.donor.currentData()
            if donor!="phoenix" and self.isVisible():
                from resource_dialog import Work
                progress=QProgressDialog("Checking the selected fit and preparing donor resources…",None,0,0,self)
                progress.setWindowTitle("Preparing "+self.donor.currentText())
                progress.setWindowModality(Qt.WindowModality.WindowModal)
                progress.setWindowFlag(Qt.WindowType.WindowCloseButtonHint,False)
                progress.setCancelButton(None)
                progress.setMinimumDuration(0)
                worker=Work(self,lambda:candidate(p,donor,panels,self.doc,self.data))
                worker.finished.connect(progress.accept)
                worker.start()
                progress.exec()
                worker.wait()
                if worker.error:
                    raise ValueError(worker.error)
                self.selection=worker.result
                worker.deleteLater()
            else:
                self.selection = candidate(p, donor, panels, self.doc, self.data)
        except (ValueError, OSError, KeyError, IndexError, TypeError) as exc:
            QMessageBox.warning(self, "Check the donor fit", str(exc))
            return
        super().accept()
