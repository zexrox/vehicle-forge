"""Import review integrated with the Vehicle Forge preview and existing undo stack."""
import json
from pathlib import Path
from copy import deepcopy
from PySide6.QtCore import Qt
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (QDialog,QVBoxLayout,QHBoxLayout,QLabel,QPushButton,QTreeWidget,
    QTreeWidgetItem,QFileDialog,QMessageBox,QHeaderView)
from project import HOME,preflight
from import_rules import analyze,apply_verified


def auto_import(ui):
    path=ui.choose("Auto Import Vehicle","glTF 2.0 (*.glb *.gltf)")
    if not path:return
    try:
        if ui.open(path) is not True:return
    except (OSError,ValueError,TypeError,KeyError,IndexError) as exc:
        ui.say("Import blocked: "+str(exc),"error")
        QMessageBox.warning(ui,"Import blocked",str(exc)+"\nCheck linked assets and export an uncompressed glTF 2.0 triangle mesh.")
        return
    diagnostics(ui, fresh=True)


def diagnostics(ui, fresh=False):
    ui.sync()
    original=deepcopy((ui.p["config"],ui.p["fit"]))
    report=analyze(ui.p,ui.doc,ui.data)
    window=QDialog(ui)
    window.setWindowTitle("Vehicle Forge   /   Import Diagnostics")
    window.resize(1020,610)
    layout=QVBoxLayout(window)
    data=report["measurements"]
    dims=data.get("fit",{})
    estimate=" × ".join("%.2f"%v for v in dims.get("estimated_dimensions",[]))
    layout.addWidget(QLabel(f'{ui.p["name"]}    /    {data.get("geometry",{}).get("triangles",0):,} triangles'
                            f'    /    {len(data.get("materials",[]))} materials    /    {len(data.get("wheels",{}))} hubs'))
    layout.addWidget(QLabel(ui.p["template"].title()+" axle fit  "+str(dims.get("score","unknown"))+
                            " / 100    ·    Estimated W × H × L  "+(estimate+" m" if estimate else "unavailable")))
    info=QLabel("Source inspection only. Native appearance, collisions and driving still require in-game checks.")
    info.setWordWrap(True)
    layout.addWidget(info)
    tree=QTreeWidget()
    tree.setHeaderLabels(["Severity","Component","Finding","Confidence","Native"])
    tree.setRootIsDecorated(False)
    tree.setAlternatingRowColors(True)
    tree.header().setSectionResizeMode(2,QHeaderView.Stretch)
    tree.setColumnWidth(1,205)
    layout.addWidget(tree,1)
    detail=QLabel()
    detail.setWordWrap(True)
    detail.setMinimumHeight(65)
    detail.setTextFormat(Qt.PlainText)
    layout.addWidget(detail)
    actions=QHBoxLayout()
    layout.addLayout(actions)
    def button(title,fn):
        b=QPushButton(title)
        b.setAutoDefault(False)
        b.clicked.connect(fn)
        actions.addWidget(b)
        return b

    def current():
        item=tree.currentItem()
        return item.data(0,Qt.UserRole) if item else None

    def highlight():
        issue=current()
        if not issue:return
        detail.setText(issue["cause"]+"\n"+issue["action"]+"   ·   "+issue["rule"])
        ignore.setEnabled(issue["severity"]=="Warning")
        ui.view.focus=tuple(issue["target"]) if issue["target"] else None
        ui.view.update()

    def populate():
        tree.clear()
        ranking=["Blocking","Error","Warning","Info"]
        for issue in sorted(report["issues"],key=lambda i:ranking.index(i["severity"])):
            item=QTreeWidgetItem([issue[k] for k in ("severity","component","cause","confidence","native")])
            item.setData(0,Qt.UserRole,issue)
            item.setForeground(0,QColor(["#ff748b","#ff9988","#f3c06b","#7edbcf"][ranking.index(issue["severity"])]))
            item.setToolTip(2,issue["cause"])
            tree.addTopLevelItem(item)
        tree.setCurrentItem(tree.topLevelItem(0))
        compile_button.setEnabled(not any(i["severity"]=="Blocking" for i in report["issues"]))
        install_button.setEnabled(compile_button.isEnabled())

    def review():
        i=current()
        if not i:return
        ui.navigate(i["page"])
        if i["target"] and i["target"][0]=="material":ui.material.setCurrentIndex(i["target"][1])
        window.accept()

    def apply(retry=False,compat=False):
        if retry and QMessageBox.question(window,"Retry wheel detection",
                "Replace wheel positions and orientation from source geometry? Other overrides will be kept.")!=QMessageBox.Yes:return
        if not retry and not fresh and QMessageBox.question(window,"Apply missing settings",
                "Add missing native brake settings, omit optional donor parts and estimate missing seat guides? Existing overrides are retained.")!=QMessageBox.Yes:return
        candidate=deepcopy(ui.p)
        if compat:
            candidate["config"]["import_mode"]="compatibility"
            candidate["config"]["wheel_source"]="native"
        try:
            candidate,_,notes=preflight(candidate,retry=retry,source_only=True)
        except (ValueError,OSError) as exc:
            info.setText("Review required: "+str(exc))
            return
        changes=notes+apply_verified(candidate,ui.doc,ui.data)
        if compat:changes.append("Compatibility configuration")
        if retry:changes.append("Remeasured wheel positions")
        if not changes:
            info.setText("No safe changes available. Existing settings retained.")
            return
        before=deepcopy((ui.p["config"],ui.p["fit"]))
        after=(candidate["config"],candidate["fit"])
        ui.restore_setup(after)
        ui.sync()
        ui.edits.append(("setup",before,deepcopy(after)))
        ui.redos.clear()
        report.update(analyze(ui.p,ui.doc,ui.data))
        report["applied"]=changes
        info.setText("Applied: "+", ".join(changes)+". Review estimated seats before using native offsets.")
        ui.say(info.text())
        undo.setEnabled(True)
        populate()

    def restore():
        ui.restore_setup(deepcopy(original))
        del ui.edits[initial_depth:]
        ui.redos.clear()
        ui.sync()
        report.clear()
        report.update(analyze(ui.p,ui.doc,ui.data))
        undo.setEnabled(False)
        info.setText("Restored settings from before the correction.")
        populate()

    def export_support():
        from support_report import preview
        preview(ui, report.get("issues", []))

    def export_details():
        path, _ = QFileDialog.getSaveFileName(
            window, "Save detailed diagnostics locally",
            str(HOME / (ui.p["model"] + "-diagnostics.json")), "JSON (*.json)",
            options=QFileDialog.Option.DontConfirmOverwrite)
        if not path:
            return
        try:
            target = Path(path)
            if target.suffix.lower() != ".json":
                raise ValueError("Choose a new .json filename.")
            detail = json.dumps(report, indent=2, ensure_ascii=False)
            with target.open("x", encoding="utf-8") as file:
                file.write(detail + "\n")
            info.setText("Detailed diagnostics saved locally. Review before sharing.")
        except (OSError, ValueError, TypeError) as exc:
            QMessageBox.warning(window, "Could not save detailed diagnostics", str(exc))

    def build(install=False):
        window.accept()
        ui.build(install)

    initial_depth=len(ui.edits)
    button("Auto Repair All",lambda:apply())
    button("Apply compatibility",lambda:apply(compat=True))
    button("Retry detection",lambda:apply(retry=True))
    undo=button("Restore original",restore)
    undo.setEnabled(False)
    button("Review manually",review)
    ignore=button("Hide warning",lambda:tree.currentItem().setHidden(True))
    button("Sanitized support report…", export_support)
    detailed = button("Save detailed diagnostics locally…", export_details)
    detailed.setToolTip("May contain project paths, model and material names. Review before sharing.")
    actions.addStretch()
    actions=QHBoxLayout()
    layout.addLayout(actions)
    actions.addStretch()
    compile_button=button("Compile package",lambda:build())
    install_button=button("Compile + install",lambda:build(True))
    button("Close",window.accept)
    tree.itemSelectionChanged.connect(highlight)
    tree.itemDoubleClicked.connect(lambda *_:review())
    populate()
    if fresh and not original[1] and compile_button.isEnabled() and not ui.source_profile:apply()
    window.exec()
