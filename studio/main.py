import sys,struct
from pathlib import Path
_verify_offline = __name__ == "__main__" and sys.argv[1:] == ["--verify-offline"]
if _verify_offline:
    import os, tempfile
    _verification = tempfile.TemporaryDirectory(prefix="forge-check-")
    os.environ.update(LOCALAPPDATA=_verification.name, APPDATA=_verification.name)
from project import *

sys.path.insert(0,str(ROOT))
if __name__=="__main__" and sys.argv[1:2]==["--worker"]:
    from build_worker import run
    sys.exit(run(Path(sys.argv[2])))
if __name__=="__main__" and sys.argv[1:2] in (["--build"],["--startup"]):
    import traceback
    with open(sys.argv[3],"w",encoding="utf8",buffering=1) as log:
        sys.stdout=sys.stderr=log
        try:
            if sys.argv[1]=="--build":
                compile_project(load(sys.argv[2]))
            else:
                from vehicle_runtime import reference_host
                print("10  Checking installed packages and native profile",flush=True)
                backup=reference_host.stage()
                print("90  Private startup staged. Backup "+str(backup),flush=True)
                if sys.argv[2]=="launch":
                    print("100  Host started. PID "+str(reference_host.launch()),flush=True)
                else:print("100  Startup configuration ready",flush=True)
        except Exception:
            traceback.print_exc()
            sys.exit(1)
    sys.exit(0)

sys.path.insert(0,str(ROOT))
from vehicle_runtime import library,reference_host,runners
from viewport import View,scene
from automotive import ROLES
from PySide6.QtWidgets import *
from PySide6.QtCore import Qt,QTimer
from PySide6.QtGui import QColor,QSurfaceFormat,QFont,QShortcut,QKeySequence

from first_launch import setup
from workspace import Workspace, THEME as STYLE

def panel(vertical=True):
    w=QWidget()
    layout=(QVBoxLayout if vertical else QHBoxLayout)(w)
    layout.setContentsMargins(5,4,5,4)
    layout.setSpacing(8)
    return w,layout

def label(text,style="muted"):
    q=QLabel(text)
    q.setObjectName(style)
    q.setWordWrap(True)
    return q

def action(layout,text,fn,primary=False):
    b=QPushButton(text)
    if primary:b.setObjectName("primary")
    b.clicked.connect(lambda:fn())
    layout.addWidget(b)
    return b

from identity_editor import IdentityEditor,migrate

from build_console import BuildConsole

class Studio(BuildConsole,IdentityEditor,Workspace,QMainWindow):
    def prepare_references(self, *, choose_folder=False):
        from resource_dialog import Resources
        dialog = Resources(self)
        if choose_folder and dialog.controls.isEnabled():
            QTimer.singleShot(0, lambda: dialog.browse("directory"))
        dialog.exec()

    def __init__(self):
        super().__init__()
        self.setWindowTitle("Vehicle Forge")
        forge_menu = self.menuBar().addMenu("Vehicle Forge")
        forge_menu.addAction("Local setup...", lambda: setup(self))
        from support_report import preview
        forge_menu.addAction("Preview support report...", lambda: preview(self))
        forge_menu.addAction("Game Data && Resources...", self.prepare_references)
        self.resize(1500,930)
        self.p=self.path=self.proc=None
        if not _verify_offline:
            runners.detect()
        self.runner_key=runners.active()
        self.saved=None
        root,col=panel()
        self._test_settings=_verify_offline
        split=self.shell(root,col)
        center,c=panel()
        split.addWidget(center)
        title,t=panel(False)
        self.name=label("New vehicle","head")
        t.addWidget(self.name,1)
        self.lod=QComboBox()
        self.lod.addItems(["Source","High • fitted","Medium • fitted","Distant • fitted"])
        self.lod.activated.connect(self.preview)
        t.addWidget(self.lod)
        views=QComboBox()
        views.addItems(["Perspective","Front","Rear","Left","Top","Right"])
        views.activated.connect(self.camera)
        t.addWidget(views)
        action(t,"Reset view",self.reset)
        c.addWidget(title)
        from transform_view import TransformView
        self.view=TransformView()
        c.addWidget(self.view,1)
        self.stats=label("Import a GLB or glTF to begin")
        c.addWidget(self.stats)
        c.addWidget(label("Drag to orbit    /    Scroll to zoom    /    Double-click to frame     •     Approximate shading"))
        self.init_inspector()
        self.fields={}
        self.sections=[]
        for tab in ["Identity","Materials","Components","Profile","Handling & Physics"]:
            body=self.page(tab)
            if tab=="Identity":
                form=QFormLayout()
                body.addLayout(form)
                for k,s in zip("name manufacturer modelName modelYear variant model category author license version description".split(),
                    ["Display name","Manufacturer","Model","Model year","Variant / trim","Internal ID","Class label","Author","License","Version","Description"]):
                    self.fields[k]=v=QLineEdit()
                    form.addRow(s,v)
                    if k=="model":
                        self.hash=label("")
                        v.textChanged.connect(lambda val:self.hash.setText("0x"+model_hash(val)))
                        form.addRow("Model hash",self.hash)
                body.addWidget(label("Package metadata · Only the model ID determines native identity. Class labels do not change handling."))
                self.identity_tools(body)
                self.source=label("")
                body.addWidget(self.source)
            elif tab=="Materials":
                self.material=QComboBox()
                body.addWidget(self.material)
                self.material.activated.connect(self.show_material)
                self.props=label("")
                body.addWidget(self.props)
                self.override=QComboBox()
                self.override.addItems(["Automatic",*sorted(ROLES)])
                self.override.activated.connect(self.apply_role)
                body.addWidget(self.override)
                self.notes=label("")
                body.addWidget(self.notes)
            elif tab=="Components":
                from startup_family import ATTACHMENTS, PHOENIX_INDUCTION
                base=body
                def group(*pages):
                    widget,box=panel()
                    base.addWidget(widget)
                    self.sections.append((widget,pages))
                    return box
                body=group(5)
                action(body,"Auto Detect & Fit Wheels",lambda:self.configure_vehicle("wheels"))
                body=group(4)
                action(body,"Auto Fit All Seats",lambda:self.configure_vehicle("seats"))
                action(body,"Auto Fit Driver Seat · left",lambda:self.configure_vehicle("left"))
                action(body,"Auto Fit Passenger Seat · right",lambda:self.configure_vehicle("right"))
                action(body,"Reset to Detected Position",lambda:self.configure_vehicle("detected"))
                body=group(4,5)
                self.guides=QCheckBox("Source guides • axles, wheels, occupants")
                self.guides.toggled.connect(lambda _:self.preview() if self.p else None)
                body.addWidget(self.guides)
                import anchor_editor
                anchor_editor.install(self,body)
                body.addWidget(label("Drag XYZ or use arrows • Shift fine / Ctrl coarse • Ctrl+Z undo"))
                body=group(4)
                self.occupant=QComboBox()
                self.occupant.addItem("Template layout",None)
                self.occupant.addItem("Supercar layout · experimental","super_low")
                body.addWidget(self.occupant)
                self.apply_seats=QCheckBox("Compile seat bases · 1.0.2.1")
                body.addWidget(self.apply_seats)
                body.addWidget(label("XYZ adjusts the native seat base. Yaw is preview only. Entry points stay inherited. Passenger placement unverified."))
                body.addWidget(label("SEATS   /   X Y Z YAW°"))
                self.seat_fields={}
                for side in ("left","right"):
                    field=QLineEdit()
                    field.setPlaceholderText(side.title()+" · no estimate")
                    field.editingFinished.connect(self.preview)
                    self.seat_fields[side]=field
                    body.addWidget(field)
                action(body,"Reset seat preview",self.reset_seats)
                body=group(5)
                body.addWidget(label("NATIVE WHEEL ROOTS"))
                action(body,"Fit Brakes to Wheels",self.fit_brakes)
                self.brakes=QLabel()
                body.addWidget(self.brakes)
                self.wheels={}
                for corner,title in zip(["lf","rf","lr","rr"],["Front left","Front right","Rear left","Rear right"]):
                    body.addWidget(QLabel(title))
                    combo=QComboBox()
                    combo.setEditable(True)
                    point=QLineEdit()
                    body.addWidget(combo)
                    body.addWidget(point)
                    point.editingFinished.connect(self.preview)
                    self.wheels[corner]=(combo,point)
                body.addWidget(label("Anchor positions in local source coordinates · x, y, z"))
                self.orientation=QLineEdit()
                body.addWidget(QLabel("Orientation quaternion • x, y, z, w"))
                body.addWidget(self.orientation)
                self.import_mode=QComboBox()
                for label_text,key in (("Automatic","auto"),("Compatibility · native wheels","compatibility"),("Advanced manual","manual")):
                    self.import_mode.addItem(label_text,key)
                body.addWidget(QLabel("Import recovery mode"))
                body.addWidget(self.import_mode)
                body=group(3)
                self.clean_components=action(body,"Auto Clean Donor Components",self.clean_donor)
                body.addWidget(label("OPTIONAL DONOR DRAWABLES · CHECK TO RETAIN"))
                self.attachments={}
                for part in (*ATTACHMENTS, PHOENIX_INDUCTION):
                    self.attachments[part]=QCheckBox("Phoenix blower assemblies" if part==PHOENIX_INDUCTION else part)
                    body.addWidget(self.attachments[part])
                body=base
            elif tab=="Handling & Physics":
                self.handling=label("Open a vehicle project")
                body.addWidget(self.handling)
                action(body,"Inspect compiled dependencies",self.inspect_handling)
                self.phoenix_handling,controls=panel()
                body.addWidget(self.phoenix_handling)
                self.private_info=QCheckBox("Independent handling profile")
                self.private_info.setToolTip("Build 1.0.2.1. The local startup catalog keeps stock profiles unchanged.")
                controls.addWidget(self.private_info)
                from handling_catalog import FIELDS
                self.coefficients={}
                for field,(_,_,default,low,high) in FIELDS.items():
                    title={"fMass":"Vehicle mass","fSuspensionRaise":"Suspension raise (both axles)",
                           "fSteeringLock":"Steering lock","fBrakeForce":"Brake force",
                           "fEngineInertia":"Engine inertia"}.get(field,field)
                    controls.addWidget(label(f"{title}   /   Native coefficient   /   Template {default:g}"))
                    spin=QDoubleSpinBox()
                    spin.setToolTip(f"{field}   /   SDK trial range {low:g} to {high:g}")
                    spin.setDecimals(6)
                    spin.setRange(low,high)
                    spin.setSingleStep({"fMass":10,"fSuspensionRaise":0.001}.get(field,default/10))
                    spin.setValue(default)
                    spin.setEnabled(False)
                    self.private_info.toggled.connect(spin.setEnabled)
                    self.private_info.toggled.connect(lambda on,w=spin,d=default: None if on else w.setValue(d))
                    self.coefficients[field]=(spin,default)
                    controls.addWidget(spin)
                action(controls,"Reset to template",lambda:self.private_info.setChecked(False))
                action(controls,"Save metadata preset",lambda:self.handling_preset(True))
                action(controls,"Load metadata preset",lambda:self.handling_preset(False))
                self.profile_search=QLineEdit()
                self.profile_search.setPlaceholderText("Search inherited properties")
                body.addWidget(self.profile_search)
                self.profile_fields=[]
                for category,fields in [
                    ("Engine","Power and torque"),
                    ("Transmission","Gears, shifts, ratios"),
                    ("Drivetrain","Drive bias and torque split"),
                    ("Brakes","Bias, parking brake"),
                    ("Steering","Response curve"),
                    ("Traction","Grip and lateral curves"),
                    ("Suspension","Springs, damping, travel"),
                    ("Chassis","Inertia and center of mass"),
                    ("Aerodynamics","Drag and downforce"),
                    ("Damage","Deformation and durability")]:
                    block=label(category+"  /  Inherited\n"+fields)
                    self.profile_fields.append(block)
                    body.addWidget(block)
                self.profile_search.textChanged.connect(self.filter_handling)
                body.addWidget(label("Other coefficients inherit the template. Editable ranges are experimental SDK limits."))
            else:
                self.template=QComboBox()
                self.template.addItem("Phoenix   /   1.0.2.1")
                body.addWidget(self.template)
                from startup_family import VEHICLE_CLASSES
                self.vehicleClass=QComboBox()
                self.vehicleClass.addItem("Inherit from template",None)
                for symbol in VEHICLE_CLASSES:
                    self.vehicleClass.addItem(symbol.replace("_"," ").title(),symbol)
                body.addWidget(label("NATIVE CLASS   /   EXPERIMENTAL"))
                body.addWidget(self.vehicleClass)
                body.addWidget(label("COMPATIBLE INHERITED PROFILE"))
                for field in ["Primary skeleton","Wheel & tire assembly","Collision","Handling & engine","Drivetrain & steering","Mass, acceleration & speed","Brakes & suspension","Seating & camera"]:
                    body.addWidget(QLabel(field+"    ·    Inherited"))
                body.addWidget(label("Read only. No verified independent override for these fields. Wheel anchors and orientation control geometry fitting."))
            body.addStretch()
        self.complete_shell(col)
        self.timer=QTimer(self)
        self.timer.timeout.connect(self.poll)
        self.refresh()
        self.say("Ready   •   Private builds stay on this computer. Export contains source assets only.")

    def refresh(self):
        self.installed.clear()
        for row in library.discover(runners.directory(self.runner_key)):
            self.installed.addItem(row["modelId"]+"   /   "+row["identity"]["version"])
    def stage(self,launch):
        self.console.show()
        self.console.setCurrentIndex(0)
        if self.proc:raise ValueError("Build already running")
        if QMessageBox.question(self,"Runner adapter",f"Rebuild private startup for {runners.inspect(self.runner_key)['name']}? A backup will be kept.")!=QMessageBox.Yes:return
        self.start_job("launch" if launch else "stage")
    def uninstall(self):
        if self.proc:raise ValueError("Build already running")
        item=self.installed.currentItem()
        if not item:return
        model=item.text().split()[0]
        if QMessageBox.question(self,"Remove local package",model+" — uninstall from Vehicle Forge?")==QMessageBox.Yes:
            self.start_job("remove", model)
    def choose(self,title,mask):
        return QFileDialog.getOpenFileName(self,title,str(HOME/"Projects"),mask)[0]
    def open_file(self):
        name=self.choose("Open project","Vehicle (*.vehicle *.vadd *.json)")
        if name:self.open(Path(name))
    def import_file(self):
        name=self.choose("Import vehicle","glTF 2.0 (*.glb *.gltf)")
        if name:self.open(Path(name))
    def open(self,path):
        if self.p and not self.confirm_leave():return
        if path.suffix==".vadd":path=unpack(path)
        imported=path.suffix.lower() in (".glb",".gltf")
        p=new(path) if imported else load(path)
        src=Path(p["source"])
        if not src.is_absolute():
            src=(path.parent/src).resolve(strict=True)
            if not src.is_relative_to(path.parent.resolve()):
                raise ValueError("Project source must be inside the project directory")
            p["source"]=str(src)
        self.source_profile=False
        if imported and (HOME/"profiles.json").exists():
            match=load(HOME/"profiles.json").get(digest(src))
            if match:
                self.source_profile=True
                p.update(match)
                self.say("Applied local source profile by SHA-256")
        migrate(p)
        doc,data=read_geometry_source(src)
        if doc.get("_skipped_guides"):
            self.say(f"Skipped {doc['_skipped_guides']} point/line primitives without surfaces.","warning")
        cfg=p["config"]
        if imported and not cfg["wheels"]:
            from fit_scene import auto_fit
            cfg.update(auto_fit(doc,data,cfg) or detect_wheels(doc))
            if cfg["wheels"]:self.say("Detected four wheel pivots. Check the fitted preview before compiling.")
        if imported:
            extras=doc.get("asset",{}).get("extras",{})
            if isinstance(extras,dict):
                for key in ("author","license"):
                    if not p[key] and isinstance(extras.get(key),str):p[key]=extras[key]
        rows=plan(doc,cfg["material_overrides"])
        self.path=None if imported else path
        self.p,self.doc,self.data,self.view.rows=p,doc,data,rows
        self.saved=None if imported else json.dumps(p,sort_keys=True)
        if correct_axes(doc,data,cfg):
            self.say("Corrected reversed direction from wheel labels and measured axle positions. Save to keep the correction.")
        deviant=p["template"]=="deviant"
        self.template.setItemText(0,p["template"].title()+"   /   1.0.2.1")
        self.phoenix_handling.setVisible(not deviant)
        self.clean_components.setEnabled(not deviant)
        self.apply_seats.setEnabled(not deviant)
        self.occupant.setEnabled(not deviant)
        for key,box in self.attachments.items():
            box.setEnabled(not deviant)
            box.setChecked(key not in p["fit"].get("omit_visuals",[]))
        self.edits.clear()
        self.redos.clear()
        self.apply_seats.setChecked(cfg.get("apply_seat_anchors",False))
        self.occupant.setCurrentIndex(1 if p["fit"].get("occupant_layout")=="super_low" else 0)
        self.load_seats()
        self.private_info.setChecked(p["fit"].get("private_handling_info",False))
        for key,(spin,default) in self.coefficients.items():
            spin.setValue(p["fit"].get("handling_overrides",{}).get(key,default))
        self.handling.setText("Deviant · Experimental · Private handling with stock settings required"
                              if deviant else "Template: "+p["template"])
        self.brakes.setText("Brake scale: "+str(effective_fit(p).get("brake_scale","inherited")))
        choice=p["fit"].get("vehicle_class")
        index=self.vehicleClass.findData(choice) if choice else 0
        if index<0:raise ValueError("Unknown native vehicle class")
        self.vehicleClass.setCurrentIndex(index)
        for k,f in self.fields.items():f.setText(p[k])
        self.begin_identity()
        self.source.setText(src.name)
        self.name.setText(display_name(p))
        self.material.clear()
        self.material.addItems([str(i)+"   "+row["name"] for i,row in enumerate(rows)])
        self.hierarchy(doc,rows)
        nodes=sorted({n["name"] for n in doc["nodes"] if n.get("name")})
        for key,(combo,pt) in self.wheels.items():
            w=cfg["wheels"].get(key,{})
            combo.clear()
            combo.addItems(["",*nodes])
            combo.setCurrentText(w.get("node",""))
            pt.setText(", ".join(map(str,w.get("point",[0,0,0]))))
        self.orientation.setText(", ".join(map(str,cfg["orientation"])))
        self.import_mode.setCurrentIndex(self.import_mode.findData(cfg.get("import_mode","auto")))
        self.lod.setCurrentIndex(0)
        self.reset()
        self.preview()
        if rows:self.show_material(0)
        self.remember()
        self.say("Loaded "+src.name+"  /  "+str(len(rows))+" materials")
        return True
    def sync(self):
        if not self.p:raise ValueError("Open or import a project first")
        if self.occupant.currentData():self.p["fit"]["occupant_layout"]=self.occupant.currentData()
        else:self.p["fit"].pop("occupant_layout",None)
        if self.private_info.isChecked():self.p["fit"]["private_handling_info"]=True
        else:self.p["fit"].pop("private_handling_info",None)
        overrides={k:w.value() for k,(w,d) in self.coefficients.items() if w.value()!=d}
        if self.private_info.isChecked() and overrides:self.p["fit"]["handling_overrides"]=overrides
        else:self.p["fit"].pop("handling_overrides",None)
        choice=self.vehicleClass.currentData()
        if choice:self.p["fit"]["vehicle_class"]=choice
        else:self.p["fit"].pop("vehicle_class",None)
        self.p.update({k:v.text().strip() for k,v in self.fields.items()})
        cfg=self.p["config"]
        def coords(field,count):
            import math
            vals=[float(v) for v in field.text().split(",")]
            if len(vals)!=count or not all(map(math.isfinite,vals)):raise ValueError("Check component coordinates")
            return vals
        omit=[k for k,v in self.attachments.items() if not v.isChecked()]
        if omit:self.p["fit"]["omit_visuals"]=omit
        else:self.p["fit"].pop("omit_visuals",None)
        if self.apply_seats.isChecked():cfg["apply_seat_anchors"]=True
        else:cfg.pop("apply_seat_anchors",None)
        for side,field in self.seat_fields.items():
            if field.text().strip():
                x,y,z,yaw=coords(field,4)
                seat=cfg.setdefault("seat_preview",{}).setdefault(side,{})
                seat.update(position=[x,y,z],yaw=yaw)
            else:cfg.get("seat_preview",{}).pop(side,None)
        cfg["orientation"]=coords(self.orientation,4)
        cfg["import_mode"]=self.import_mode.currentData()
        for k,(combo,pt) in self.wheels.items():
            cfg["wheels"].setdefault(k,{}).update(node=combo.currentText(),point=coords(pt,3))
        self.name.setText(display_name(self.p))
    def camera(self,i):
        self.view.perspective=i==0
        self.view.pan[:]=0
        self.view.yaw,self.view.pitch=[(-32,16),(180,0),(0,0),(90,0),(0,90),(-90,0)][i]
        self.view.update()
    def filter_handling(self,query):
        for widget in self.profile_fields:
            widget.setVisible(query.casefold() in widget.text().casefold())

    def handling_preset(self,write):
        self.sync()
        choose=QFileDialog.getSaveFileName if write else QFileDialog.getOpenFileName
        path,_=choose(self,"Handling metadata preset",str(HOME/"Projects"),"Handling metadata (*.vhandling)")
        if not path:return
        base=dict(schema=1,template=self.p["template"],build="1.0.2.1")
        if write:
            save(Path(path),dict(base,privateHandlingInfo=self.private_info.isChecked(),handlingOverrides=self.p["fit"].get("handling_overrides",{})))
        else:
            preset=load(Path(path))
            values=preset.pop("handlingOverrides",{}) if isinstance(preset,dict) else {}
            if not isinstance(preset,dict) or type(preset.get("privateHandlingInfo")) is not bool or preset!=dict(base,privateHandlingInfo=preset["privateHandlingInfo"]):
                raise ValueError("Unsupported handling metadata preset")
            from handling_catalog import validate
            validate(values,preset["privateHandlingInfo"])
            self.private_info.setChecked(preset["privateHandlingInfo"])
            for key,(spin,default) in self.coefficients.items():
                spin.setValue(values.get(key,default))
            self.sync()
        self.say(("Saved " if write else "Loaded ")+path)

    def inspect_handling(self):
        self.sync()
        from late_vehicle_package import directory,model,u,address,hash32
        from vehicle_runtime.library import check_build
        root=self.package_library()/self.p["model"]
        if not root.is_dir():raise ValueError("Install this project first")
        row=check_build(root)
        from native_preflight import check_handling
        if row["modelId"]!=self.p["model"]:raise ValueError("Installed model identity mismatch")
        check_handling(root,row["modelId"])
        private=row.get("privateHandlingInfo",False)
        mode="Independent profile "+str(row.get("handlingOverrides") or "with template values") if private else "Inherited"
        if private!=self.private_info.isChecked() or row.get("handlingOverrides",{})!=self.p["fit"].get("handling_overrides",{}):
            mode+=" (project differs, rebuild to apply)"
        data=(root/"startup.body").read_bytes()
        table=directory(data)
        at,_=model(data,table,row["modelId"])
        _,pos=address(u("Q",data,at+72),table,12)
        dep=hash32(row["modelId"]+"_handlinginfo" if row.get("privateHandlingInfo") else row["donor"]+"/handlinginfo")
        if dep not in struct.unpack_from("<3I",data,pos):raise ValueError("Handling dependency missing")
        self.handling.setText(f"Installed • {row['modelId']}\n{mode}\nTemplate: {row['donor']}\nHandling ID: {u('I',data,at+172):08x}\nHandling dependency: {dep:08x}\nClass code: {data[at+568]}")
    def fit_brakes(self):
        if not self.p:return
        if self.p["config"].get("wheel_source")!="native" or self.p["template"] not in ("phoenix","deviant"):
            raise ValueError("Use the native wheels of a supported template")
        self.p["fit"].update(brake_scale=NATIVE_BRAKE_SCALE,orient_right_wheels=True)
        self.brakes.setText("Brake scale: 0.4 • native wheel profile")
    def clean_donor(self):
        if not self.p or self.p["template"]!="phoenix":return
        for box in self.attachments.values():box.setChecked(False)
        self.say("Excluded optional donor drawables. Primary skeleton, mechanical profile and collision retained.")
    def load_seats(self):
        for k,f in self.seat_fields.items():
            s=self.p["config"].get("seat_preview",{}).get(k)
            f.setText(", ".join(map(str,[*s["position"],s["yaw"]])) if s else "")
    def reset_seats(self):
        if not self.p:return
        self.apply_seats.setChecked(False)
        self.p["config"].pop("seat_preview",None)
        self.load_seats()
        self.preview()
    def configure_vehicle(self,mode,operations=None):
        if operations is None:operations={"wheels","seats","clean","brakes"}
        if not self.p:return
        from fit_scene import inspect_scene
        self.sync()
        cfg=self.p["config"]
        before=json.loads(json.dumps((cfg,self.p["fit"])))
        result=inspect_scene(self.doc,self.data,cfg)
        lo,hi=result["bounds"]
        self.say("Dimensions XYZ: "+", ".join(f"{h-l:.3f}" for l,h in zip(lo,hi)))
        if len(result["wheels"])==4:
            centers={k:w["center"] for k,w in result["wheels"].items()}
            wheelbase=sum(abs(centers[s+"f"][2]-centers[s+"r"][2]) for s in "lr")/2
            tracks=[abs(centers["l"+s][0]-centers["r"+s][0]) for s in "fr"]
            self.say(f"Wheelbase {wheelbase:.3f} • tracks F {tracks[0]:.3f} / R {tracks[1]:.3f} • source units")
        if mode=="wheels" or (mode=="all" and "wheels" in operations):
            wheels=result["wheels"]
            named=all(wheel_corner(v["node"])==k for k,v in wheels.items())
            reverse=reversed_axles(wheels) or (not named and len(wheels)==4 and result["backwards"])
            if reverse:
                candidate=json.loads(json.dumps(cfg))
                candidate["wheels"]=wheels
                turn_vehicle(candidate)
                fitted=inspect_scene(self.doc,self.data,candidate)
                wheels=fitted["wheels"]
                self.say("Wheel positions and labels indicate a reversed vehicle. Proposed rotation: 180 degrees.")
            if len(wheels)==4:
                summary="\n".join(f"{k}: {v['node']}   R {v['radius']:.3f}   W {v['width']:.3f}" for k,v in wheels.items())
                if reverse:summary="Rotate vehicle 180 degrees to match the front axle?\n"+summary
                self.say(summary)
                if QMessageBox.question(self,"Confirm wheel roots",summary+"\nUse these anchors? Check front and side orientation.")==QMessageBox.Yes:
                    if reverse:
                        result=fitted
                        cfg["orientation"]=candidate["orientation"]
                        self.orientation.setText(", ".join(map(str,cfg["orientation"])))
                        if "seat_preview" in candidate:
                            cfg["seat_preview"]=candidate["seat_preview"]
                            self.load_seats()
                    for k,v in wheels.items():
                        combo,pt=self.wheels[k]
                        combo.setCurrentText(v["node"])
                        pt.setText(", ".join(map(str,v["point"])))
                    cfg["wheel_measurements"]=wheels
                    cfg["anchor_only"]=[k for k,w in wheels.items() if w.get("anchor_only")]
                    cfg["ground_planes"]=result["ground_planes"]
                    cfg["recovery_method"]=result["method"]
                    if "wheel_meshes" in cfg or len({w["node"] for w in wheels.values()})<4:
                        cfg["wheel_meshes"]=result["wheel_meshes"]
            else:self.say("Wheel geometry ambiguous. Existing anchors retained. Check orientation and assign four roots.")
        if mode in ("seats","left","right","detected") or (mode=="all" and "seats" in operations):
            if not result["seats"]:self.say("No reliable seat segmentation. Place preview markers manually.")
            else:
                seats=cfg.setdefault("seat_preview",{})
                for k,s in result["seats"].items():
                    if mode in ("left","right") and k!=mode:continue
                    if k not in seats or mode in ("left","right","detected"):seats[k]=s
                    self.say(k+" seat: low confidence. Review before enabling seat base compilation.")
                self.load_seats()
        if mode=="all":
            if "clean" in operations:self.clean_donor()
            if "brakes" in operations:self.fit_brakes()
            self.say(self.p["template"].title()+" 1.0.2.1 • inherited skeleton, handling, collision, suspension and native wheels. Three LODs generated at compile time.")
        self.sync()
        self.lod.setCurrentIndex(0)
        self.guides.setChecked(True)
        self.preview()
        after=json.loads(json.dumps((cfg,self.p["fit"])))
        if before!=after:
            self.edits.append(("setup",before,after))
            self.redos.clear()
        if mode=="all":self.check()
    def restore_setup(self,state):
        cfg,fit=json.loads(json.dumps(state))
        self.orientation.setText(", ".join(map(str,cfg["orientation"])))
        self.import_mode.setCurrentIndex(self.import_mode.findData(cfg.get("import_mode","auto")))
        for key in ("orientation","wheels","seat_preview","wheel_measurements","wheel_meshes","anchor_only","uniform_fit","ground_planes","recovery_method","wheel_source","import_mode"):
            if key in cfg:self.p["config"][key]=cfg[key]
            else:self.p["config"].pop(key,None)
        for key in ("omit_visuals","brake_scale","orient_right_wheels"):
            if key in fit:self.p["fit"][key]=fit[key]
            else:self.p["fit"].pop(key,None)
        for k,(combo,pt) in self.wheels.items():
            w=cfg["wheels"].get(k,{})
            combo.setCurrentText(w.get("node",""))
            pt.setText(", ".join(map(str,w.get("point",[0,0,0]))))
        for k,box in self.attachments.items():box.setChecked(k not in fit.get("omit_visuals",[]))
        self.brakes.setText("Brake scale: "+str(effective_fit(self.p).get("brake_scale","inherited")))
        self.load_seats()
        self.preview()
    def reset(self):
        self.view.focus=None
        self.view.pan[:]=0
        self.view.reset()
    def preview(self,*_):
        self.sync()
        parts,dims=scene(self.doc,self.data,self.p["config"],self.lod.currentIndex())
        self.view.parts=parts
        self.view.lines=[]
        self.view.targets={}
        self.view.planes=[]
        if self.guides.isChecked() and self.lod.currentIndex()==0:
            import anchor_editor
            anchor_editor.update(self,True)
        self.view.update()
        self.stats.setText(f"{len(parts)} primitives     /     {sum(len(x[-1]) for x in parts)//3:,} triangles     /     "+" × ".join("%.2f"%x for x in dims)+"   •   "+("fitted grid preview" if self.lod.currentIndex() else "source units"))
        self.lod_info.setText(self.stats.text())
        self.resources.setPlainText("\n".join([self.p["source"],self.stats.text(),
            "Native template: "+self.p["template"],"Preview primitives by source mesh:",
            *[str(i)+"  "+str(m.get("name","unnamed"))+"  /  "+str(len(m["primitives"])) for i,m in enumerate(self.doc["meshes"])]]))
    def inspect(self,item,*_):
        if not item:return
        self.view.focus=key=item.data(0,Qt.UserRole)
        if key and key[0]=="anchor":
            self.navigate(4 if len(key[1])>2 else 5)
            self.lod.setCurrentIndex(0)
            self.guides.setChecked(True)
            self.preview()
            self.view.pick(key[1])
            self.view.setFocus()
            if key[1] not in self.view.targets:self.say("No position yet. Detect or enter this anchor first.")
        elif key and key[0]=="material":
            self.navigate(2)
            self.show_material(key[1])
        elif key and key[0]=="optional":self.navigate(3)
        elif key and key[0]=="profile":self.navigate(6)
        elif key and key[0]=="lod":
            self.navigate(8)
            self.set_lod(key[1])
        elif key:
            self.navigate(1)
            mesh=self.doc["meshes"][key[1]]
            self.say(mesh.get("name","Mesh")+"   /   Material slots "+str([p.get("material") for p in mesh["primitives"]]))
        self.view.update()
    def show_material(self,i):
        self.material.setCurrentIndex(i)
        row=self.view.rows[i]
        self.props.setText("Role   "+row["role"]+"\nRequested shader   "+row["shader"]+"\n\nLinear RGBA   "+", ".join("%.3f"%x for x in row["linear"])+"\nMetallic   %.3f\nRoughness   %.3f\nClearcoat   %.3f"%(row["metallic"],row["roughness"],row["coat"])+"\nTextures   "+str(len(row["textures"]))+"\nMesh uses   "+str(len(row["meshes"])))
        self.override.setCurrentText(self.p["config"]["material_overrides"].get(row["name"],"Automatic"))
        self.notes.setText("\n".join(row["notes"]) or "No material warnings")
    def apply_role(self,*_):
        i=self.material.currentIndex()
        values=self.p["config"]["material_overrides"].copy()
        name=self.view.rows[i]["name"]
        if self.override.currentIndex():values[name]=self.override.currentText()
        else:values.pop(name,None)
        self.view.rows=plan(self.doc,values)
        self.p["config"]["material_overrides"]=values
        self.show_material(i)
        self.view.update()
    def save_file(self,copy=False):
        self.sync()
        if not self.path or copy:
            path=QFileDialog.getSaveFileName(self,"Save project",str(HOME/"Projects"),"Vehicle (*.vehicle)")[0]
            if not path:return
            if copy and Path(path)==self.path:raise ValueError("Select a different file for the duplicate")
            self.path=Path(path)
            if copy:
                self.fields["model"].setText(self.p["model"]+"_copy")
                self.sync()
        save(self.path,self.p)
        self.saved=json.dumps(self.p,sort_keys=True)
        self.remember()
        self.say("Saved "+str(self.path))
    def check(self):
        self.sync()
        checked,rows,notes=preflight(self.p,source_only=True)
        if notes:
            self.restore_setup((checked["config"],checked["fit"]))
            self.sync()
            for note in notes:self.say(note)
        self.clean_state=json.dumps(self.p,sort_keys=True)
        self.validation="Validated"
        self.update_status()
        self.validation_log.setPlainText("Project inputs passed validation. Native checks require prepared resources.")
        self.say("Validated identity, material inputs and wheel roots. "+str(sum(bool(r["notes"]) for r in rows))+" material notices.")
    def export_file(self):
        self.check()
        if QMessageBox.question(self,"Source distribution","Confirm you have permission to share the source geometry and images.")!=QMessageBox.Yes:return
        name=QFileDialog.getSaveFileName(self,"Export source package",str(HOME/(self.p["model"]+".vadd")),"Add-on (*.vadd)")[0]
        if name:export(self.p,Path(name));self.say("Exported "+name)
    def confirm_leave(self):
        try:
            self.sync()
            if json.dumps(self.p,sort_keys=True)==self.saved:return True
        except ValueError:pass
        return QMessageBox.question(self,"Unsaved project","Discard unsaved changes?",QMessageBox.Yes|QMessageBox.No,QMessageBox.No)==QMessageBox.Yes
    def closeEvent(self,event):
        self.prefs.setValue("split",self.split.saveState())
        self.prefs.setValue("geometry",self.saveGeometry())
        if self.proc:
            event.ignore()
            self.say("Wait for the current build to finish.")
        elif self.p and not self.confirm_leave():event.ignore()

if __name__=="__main__":
    fmt=QSurfaceFormat()
    fmt.setVersion(2,1)
    fmt.setDepthBufferSize(24)
    fmt.setSamples(0)
    QSurfaceFormat.setDefaultFormat(fmt)
    app=QApplication(sys.argv)
    app.setStyle("Fusion")
    app.setStyleSheet(STYLE)
    app.setApplicationName("Vehicle Forge")
    app.setApplicationVersion("0.1.0-dev.1")
    ui=Studio()
    if _verify_offline:
        from PySide6.QtCore import Qt
        ui.setAttribute(Qt.WA_DontShowOnScreen)
        ui.show()
        example=Path(getattr(sys,"_MEIPASS",ROOT))/"examples/kestrel/kestrel.vehicle"
        ui.open(example)
        ui.check()
        for page in (0,2,3,7,9):
            ui.navigate(page)
            app.processEvents()
        ready=(ui.p["model"]=="forge_kestrel" and ui.validation=="Validated"
               and ui.view.isValid() and not ui.view.grabFramebuffer().isNull())
        ui.hide()
        ui.prefs.sync()
        sys.exit(0 if ready else 2)
    def error(kind,value,tb):
        import traceback
        traceback.print_exception(kind,value,tb)
        ui.console.show()
        ui.console.setCurrentWidget(ui.validation_log)
        ui.validation_log.appendPlainText(str(value))
        ui.say("Error   /   "+str(value))
        with (HOME/"error.log").open("a",encoding="utf8") as f:traceback.print_exception(kind,value,tb,file=f)
    sys.excepthook=error
    ui.show()
    if sys.argv[1:]==["--launch-active"]:
        QTimer.singleShot(100,lambda:ui.stage(True) if not runners.inspect(ui.runner_key)["error"] else ui.runner_dialog())
    elif len(sys.argv)>1:QTimer.singleShot(100,lambda:ui.open(Path(sys.argv[1])))
    elif not ui.prefs.value("setupCompleted",False,type=bool):
        QTimer.singleShot(100, lambda: setup(ui))
    sys.exit(app.exec())
