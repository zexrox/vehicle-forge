"""Qt workspace layout, view management and project recovery."""
import json, os, time, sys
from pathlib import Path
from PySide6.QtWidgets import *
from PySide6.QtGui import QAction,QColor,QIcon,QPixmap,QPainter,QFont,QKeySequence,QShortcut
from PySide6.QtCore import Qt,QSize,QTimer,QSettings,QSignalBlocker
from project import HOME, BUILDS, LIB, load, save, model_hash, read_geometry_source
from vehicle_runtime import library, runners
from runner_status import format_status, unavailable_status

PAGES=["Overview","Model & Geometry","Materials","Components","Seats & Occupants",
       "Wheels & Suspension","Skeleton","Handling & Physics","LODs","Build & Install","Package Manager"]
GLYPHS=[0xe80f,0xf158,0xe790,0xe74c,0xe77b,0xe804,0xe8a9,0xe9d9,0xe81e,0xe90f,0xe7b8]

def icon(code,col="#c9d1db"):
    pix=QPixmap(48,48)
    pix.fill(Qt.transparent)
    paint=QPainter(pix)
    font=QFont("Segoe MDL2 Assets")
    font.setPixelSize(34)
    paint.setFont(font)
    paint.setPen(QColor(col))
    paint.drawText(pix.rect(),Qt.AlignCenter,chr(code))
    paint.end()
    return QIcon(pix)

def text(s):
    out=QLabel(s)
    out.setWordWrap(True)
    out.setTextFormat(Qt.PlainText)
    out.setObjectName("muted")
    return out

def button(layout,title,func,primary=False):
    b=QPushButton(title)
    if primary:b.setObjectName("primary")
    b.clicked.connect(lambda:func())
    layout.addWidget(b)
    return b

THEME="""
QMainWindow,QWidget{background:#1b1e23;color:#dce1e8;font:10pt 'Segoe UI'}
QMenuBar,QMenuBar::item,QMenu,QMenu::item,QToolBar{background:#202329}
QMenuBar::item{padding:5px 10px}
QMenu::item{padding:7px 26px}
QMenu::item:selected,QMenuBar::item:selected{background:#343e4a}
QToolBar{spacing:3px;padding:4px 8px;border:0;border-bottom:1px solid #373b43}
QToolBar::separator{background:#3a404a;width:1px;margin:6px}
QToolButton{padding:6px;border-radius:4px;background:transparent}
QToolButton:hover,QPushButton:hover{background:#39434e}
QToolButton:pressed,QPushButton:pressed{background:#405260}
QToolButton#install,QPushButton#primary{background:#67d8be;color:#102624;font-weight:600}
QToolButton#install:hover,QPushButton#primary:hover{background:#90ead7}
QPushButton{background:#2b3038;border:1px solid #3a4049;border-radius:5px;padding:7px 9px}
QWidget:disabled{color:#777f8d}
QLabel#brand{color:#71dfc6;font-weight:600;padding:5px 2px}
QLabel#muted{color:#a7b0be;font-size:9pt}
QLabel#head{font:600 12pt 'Segoe UI';color:#f3f5f8}
QLabel#hero{font:600 23pt 'Segoe UI';color:#f3f5f8}
QLineEdit,QComboBox,QSpinBox,QDoubleSpinBox,QPlainTextEdit{padding:6px;background:#14171c;border:1px solid #363b44;border-radius:4px;selection-background-color:#33685f}
QLineEdit:focus,QComboBox:focus,QPushButton:focus,QDoubleSpinBox:focus{border:1px solid #65cfbb}
QComboBox QAbstractItemView{background:#22262c;selection-background-color:#355952}
QTreeWidget,QListWidget{border:0;background:#191c21;outline:none}
QTreeWidget::item,QListWidget::item{padding:5px 3px;border-radius:4px}
QListWidget#nav::item{padding:6px 5px}
QListWidget::item:hover,QTreeWidget::item:hover{background:#2b3139}
QTreeWidget::item:selected,QListWidget::item:selected{background:#24433f;color:#92e9d8}
QScrollArea,QTabWidget::pane{border:0}
QSplitter::handle{background:#101216;width:3px}
QTabBar::tab{padding:6px 12px;color:#a8b2c1;background:#202329;border-bottom:2px solid transparent}
QTabBar::tab:selected{border-color:#67d8be;color:#f0f3f5}
QStatusBar{border-top:1px solid #353942}
QProgressBar{border:0;background:#252930}
QProgressBar::chunk{background:#67d8be}
QScrollBar:vertical{width:10px;background:#181b20}
QScrollBar::handle:vertical{background:#49505a;min-height:24px;border-radius:4px}
QScrollBar::add-line:vertical,QScrollBar::sub-line:vertical{height:0}
"""

class Workspace:
    def shell(self,root,col):
        self.prefs=(QSettings(str(HOME/"verify.ini"), QSettings.IniFormat)
                    if getattr(self,"_test_settings",False) else QSettings("VehicleForge","VehicleForge"))
        self.setWindowIcon(QIcon(str(Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parents[1]))/"assets/branding/app.ico")))
        self.stack=QStackedWidget()
        self.setCentralWidget(self.stack)
        self.stack.addWidget(root)
        self.welcome=QWidget()
        self.stack.addWidget(self.welcome)
        self.stack.setCurrentIndex(1)
        self.setStyleSheet(THEME)
        self.menus={s:self.menuBar().addMenu(s) for s in ("File","Edit","View","Vehicle","Tools","Build","Help")}
        self.tools=self.addToolBar("Vehicle tools")
        self.tools.setMovable(False)
        self.tools.setIconSize(QSize(21,21))
        self.tools.setToolButtonStyle(Qt.ToolButtonTextBesideIcon)
        self.requires=[]
        def cmd(menu,name,fn,code=None,key=None,project=True,short=None):
            a=QAction(icon(code) if code else QIcon(),name,self)
            a.triggered.connect(lambda:fn())
            if key:a.setShortcut(QKeySequence(key))
            a.setToolTip(name+("   "+key if key else ""))
            self.menus[menu].addAction(a)
            if code:
                self.tools.addAction(a)
                w=self.tools.widgetForAction(a)
                if short:w.setText(short)
                else:w.setToolButtonStyle(Qt.ToolButtonIconOnly)
            if project:self.requires.append(a)
            return a
        cmd("File","Welcome",self.home,0xe80f,project=False)
        cmd("File","New vehicle",self.wizard,0xe710,"Ctrl+N",False)
        cmd("File","Open project",self.open_file,0xe8e5,"Ctrl+O",False)
        cmd("File","Save project",self.save_file,0xe74e,"Ctrl+S")
        from import_dialog import auto_import, diagnostics
        cmd("File","Auto Import Vehicle",lambda:auto_import(self),0xe8b5,"Ctrl+Shift+I",False,"Auto Import Vehicle")
        cmd("File","Import model",self.import_file,None,"Ctrl+I",False)
        cmd("Vehicle","Import diagnostics",lambda:diagnostics(self),0xe9d9,"Ctrl+Shift+D",True,"Diagnostics")
        cmd("File","Duplicate project",lambda:self.save_file(True))
        cmd("File","Export source package",self.export_file)
        self.tools.addSeparator()
        cmd("Edit","Undo anchor edit",lambda:self.view.history(False),0xe7a7)
        cmd("Edit","Redo anchor edit",lambda:self.view.history(True),0xe7a6)
        cmd("Edit","Preferences",self.settings_dialog,project=False)
        self.tools.addSeparator()
        cmd("Vehicle","Auto Configure Vehicle",self.auto_dialog,0xe945,short="Auto configure")
        cmd("Vehicle","Inspect handling",lambda:self.navigate(7))
        cmd("Tools","Validate project",self.validate_async,0xe73e,"F7",short="Validate")
        cmd("Tools","Open build directory",lambda:os.startfile(BUILDS),project=False)
        cmd("View","Viewport only",self.full_view,None,"F11")
        cmd("View","Restore layout",self.restore_layout)
        cmd("View","Output panel",self.toggle_console,None,"Ctrl+J")
        cmd("Help","Vehicle Forge guide",self.guide,project=False)
        spacer=QWidget()
        spacer.setSizePolicy(QSizePolicy.Expanding,QSizePolicy.Preferred)
        self.tools.addWidget(spacer)
        cmd("Build","Compile vehicle",lambda:self.build(False),0xe90f,"F8",short="Compile")
        add=cmd("Build","Compile and install",lambda:self.build(True),0xe896,"Ctrl+F8",short="Compile & install")
        self.tools.widgetForAction(add).setObjectName("install")
        self.tools.widgetForAction(add).setIcon(icon(0xe896,"#132a26"))
        for a in self.requires:a.setEnabled(False)
        self.split=QSplitter()
        col.addWidget(self.split,1)
        self.left=QWidget()
        self.split.addWidget(self.left)
        l=QVBoxLayout(self.left)
        l.setContentsMargins(5,3,5,3)
        self.nav=QListWidget()
        self.nav.setObjectName("nav")
        self.nav.setIconSize(QSize(19,19))
        for i,s in enumerate(PAGES):
            item=QListWidgetItem(icon(GLYPHS[i]),"  "+s,self.nav)
            item.setToolTip(s)
        self.nav.setMaximumHeight(392)
        l.addWidget(self.nav,4)
        l.addWidget(text("VEHICLE HIERARCHY"))
        self.search=QLineEdit()
        self.search.setPlaceholderText("Filter meshes and materials")
        self.search.setClearButtonEnabled(True)
        self.search.textChanged.connect(self.filter_tree)
        l.addWidget(self.search)
        self.tree=QTreeWidget()
        self.tree.setHeaderHidden(True)
        self.tree.setIndentation(14)
        self.tree.currentItemChanged.connect(self.inspect)
        self.tree.itemChanged.connect(self.visibility)
        l.addWidget(self.tree,3)
        self.installed=QListWidget()
        self.installed.setMaximumHeight(145)
        self.installed.currentItemChanged.connect(self.package_details)
        self.panel_map={}
        self.clean_state=""
        self.validation="Unchecked"
        self.last_job=""
        return self.split

    def init_inspector(self):
        self.inspector=QWidget()
        layout=QVBoxLayout(self.inspector)
        layout.setContentsMargins(7,6,6,2)
        self.heading=QLabel("Overview")
        self.heading.setObjectName("head")
        layout.addWidget(self.heading)
        self.tabs=QTabWidget()
        self.tabs.tabBar().hide()
        layout.addWidget(self.tabs)
        self.split.addWidget(self.inspector)
        self.split.setCollapsible(1,False)
        self.split.setSizes([245,875,350])
        self.split.setStretchFactor(1,1)
        self.left.setMinimumWidth(196)
        self.inspector.setMinimumWidth(312)

    def page(self,tab):
        s=QScrollArea()
        s.setWidgetResizable(True)
        w=QWidget()
        layout=QVBoxLayout(w)
        layout.setContentsMargins(4,8,7,6)
        layout.setSpacing(9)
        s.setWidget(w)
        self.tabs.addTab(s,tab)
        self.panel_map[tab]=layout
        return layout

    def complete_shell(self,col):
        self.panel_map["Identity"].insertWidget(0,text("VEHICLE IDENTITY"))
        self.panel_map["Materials"].insertWidget(0,text("CLASSIFICATION   /   AUTO OR OVERRIDE"))
        self.panel_map["Materials"].insertWidget(2,text("Use the hierarchy to find and highlight materials. Swatches show source color without texture sampling."))
        for title in ("Model","LODs","Build","Packages"):
            box=self.page(title)
            if title=="Model":
                self.model_info=text("")
                box.addWidget(self.model_info)
                button(box,"Isolate selection",self.isolate)
                button(box,"Show all geometry",self.show_all)
                button(box,"Frame vehicle",self.reset)
                box.addWidget(text("Visibility changes affect the preview only. Use Components for compiled donor exclusions."))
            elif title=="LODs":
                self.lod_info=text("")
                box.addWidget(self.lod_info)
                for i,s in enumerate(("Source","High","Medium","Distant")):
                    button(box,s,lambda n=i:self.set_lod(n))
                box.addWidget(text("Fitted views estimate geometry after wheel alignment. The runtime selects the active native LOD. Compile to rebuild all three resources."))
                button(box,"Rebuild all resources",lambda:self.build(False))
            elif title=="Build":
                self.runner_label=text(self.runner_summary())
                self.runner_label.setWordWrap(True)
                box.addWidget(self.runner_label)
                button(box,"Runner profiles…",self.runner_dialog)
                button(box,"Install existing package…",self.copy_package)
                button(box,"Validate project",self.validate_async)
                button(box,"Compile vehicle",lambda:self.build(False))
                button(box,"Compile & install",lambda:self.build(True),True)
                button(box,"Export source package",self.export_file)
                button(box,"Open build directory",lambda:os.startfile(BUILDS))
                button(box,"Show output",lambda:self.console.setVisible(True))
                if (HOME/"multi-host.json").is_file():
                    box.addWidget(text("ISOLATED HOST   /   BETWEEN SESSIONS"))
                    button(box,"Build startup",lambda:self.stage(False))
                    button(box,"Build startup + launch",lambda:self.stage(True))
            else:
                box.addWidget(self.installed)
                self.package_info=text("Select an installed vehicle.")
                box.addWidget(self.package_info)
                button(box,"Inspect installed dependencies",self.package_details)
                button(box,"Open package directory",lambda:os.startfile(self.package_root()))
                button(box,"Open source package",self.open_file)
                button(box,"Compile & install current project",lambda:self.build(True))
                button(box,"Uninstall selected",self.uninstall)
            box.addStretch()
        self.status=QLabel()
        self.statusBar().addWidget(self.status,1)
        self.progress=QProgressBar()
        self.progress.setFixedSize(105,6)
        self.progress.setTextVisible(False)
        self.statusBar().addPermanentWidget(self.progress)
        self.console=QTabWidget()
        self.console.setMaximumHeight(226)
        self.log=QPlainTextEdit()
        self.validation_log=QPlainTextEdit()
        self.resources=QPlainTextEdit()
        for title,w in [("Build output",self.log),("Validation & diagnostics",self.validation_log),("Resources",self.resources)]:
            w.setReadOnly(True)
            self.console.addTab(self.output_panel() if w is self.log else w,title)
        col.addWidget(self.console)
        self.console.hide()
        b=QToolButton()
        b.setText("Output   Ctrl+J")
        b.clicked.connect(self.toggle_console)
        self.statusBar().addPermanentWidget(b)
        self.nav.currentRowChanged.connect(self.navigate)
        self.nav.setCurrentRow(0)
        self.dirty_tick=QTimer(self)
        self.dirty_tick.timeout.connect(self.update_status)
        self.dirty_tick.start(900)
        self.backup=QTimer(self)
        self.backup.timeout.connect(self.autosave)
        self.backup.start(int(self.prefs.value("autosave",120))*1000)
        self.welcome_layout=QVBoxLayout(self.welcome)
        self.welcome_layout.setContentsMargins(60,24,60,24)
        self.home()
        if self.prefs.contains("split"):self.split.restoreState(self.prefs.value("split"))
        if self.prefs.contains("geometry"):self.restoreGeometry(self.prefs.value("geometry"))

    def filter_tree(self,s):
        def match(node,all_nodes=False):
            keep=all_nodes or s.casefold() in node.text(0).casefold()
            child_hits=[match(node.child(i),keep) for i in range(node.childCount())]
            node.setHidden(not (keep or any(child_hits)))
            if s and any(child_hits):node.setExpanded(True)
            return keep or any(child_hits)
        for i in range(self.tree.topLevelItemCount()):match(self.tree.topLevelItem(i))

    def hierarchy(self,doc,rows):
        block=QSignalBlocker(self.tree)
        self.tree.clear()
        self.view.hidden=set()
        self.search.clear()
        root=QTreeWidgetItem(self.tree,[self.p["name"]])
        root.setExpanded(True)
        groups={s:QTreeWidgetItem(root,[s]) for s in ("Body","Interior","Lights","Materials","Seats","Wheels","Skeleton","Collision","Optional components","LODs")}
        for k in ("left","right","lf","rf","lr","rr"):
            s="Seats" if len(k)>2 else "Wheels"
            node=QTreeWidgetItem(groups[s],[{"left":"Driver · left","right":"Passenger · right","lf":"Front left","rf":"Front right","lr":"Rear left","rr":"Rear right"}[k]])
            node.setData(0,Qt.UserRole,("anchor",k))
        for i,m in enumerate(doc["meshes"]):
            title=m.get("name") or f"Mesh {i}"
            roles={rows[p["material"]]["role"] for p in m["primitives"] if "material" in p}
            key="Interior" if "interior" in roles else "Lights" if "light" in roles else "Wheels" if "rubber" in roles else "Body"
            item=QTreeWidgetItem(groups[key],[title])
            item.setData(0,Qt.UserRole,("mesh",i))
            item.setToolTip(0,title)
            item.setCheckState(0,Qt.Checked)
        for i,m in enumerate(rows):
            item=QTreeWidgetItem(groups["Materials"],[m["name"]])
            item.setData(0,Qt.UserRole,("material",i))
            pix=QPixmap(16,16)
            pix.fill(QColor.fromRgbF(*[max(0,min(1,x))**(1/2.2) for x in m["linear"][:3]]))
            item.setIcon(0,QIcon(pix))
            self.material.setItemIcon(i,QIcon(pix))
        self.attachment_nodes={}
        for k,box in self.attachments.items():
            item=QTreeWidgetItem(groups["Optional components"],[k])
            item.setData(0,Qt.UserRole,("optional",k))
            item.setToolTip(0,"Checked = included in compiled donor assembly")
            item.setCheckState(0,Qt.Checked if box.isChecked() else Qt.Unchecked)
            self.attachment_nodes[k]=item
        for i,s in enumerate(("Source","High","Medium","Distant")):
            item=QTreeWidgetItem(groups["LODs"],[s])
            item.setData(0,Qt.UserRole,("lod",i))
        for s in ("Skeleton","Collision"):
            QTreeWidgetItem(groups[s],["Inherited · "+self.p["template"]]).setData(0,Qt.UserRole,("profile",0))
        for s,g in groups.items():g.setText(0,f"{s}   {g.childCount()}")
        self.model_info.setText(f"{len(doc['meshes'])} meshes   /   {len(rows)} materials\n\n"+self.p["source"])

    def visibility(self,item,col):
        key=item.data(0,Qt.UserRole)
        if not key:return
        if key[0]=="optional":self.attachments[key[1]].setChecked(item.checkState(0)==Qt.Checked)
        if key[0]=="mesh":
            (self.view.hidden.discard if item.checkState(0)==Qt.Checked else self.view.hidden.add)(key[1])
            self.view.update()

    def isolate(self):
        key=self.view.focus
        if not key or key[0] not in ("mesh","material"):raise ValueError("Select a mesh or material in the hierarchy first.")
        self.show_all({p[0] for p in self.view.parts if p[0 if key[0]=="mesh" else 1]==key[1]})

    def show_all(self,only=None):
        it=QTreeWidgetItemIterator(self.tree)
        while it.value():
            item=it.value()
            key=item.data(0,Qt.UserRole)
            if key and key[0]=="mesh":item.setCheckState(0,Qt.Checked if only is None or key[1] in only else Qt.Unchecked)
            it+=1

    def navigate(self,i):
        if i<0:return
        if self.nav.currentRow()!=i:
            self.nav.setCurrentRow(i)
            return
        self.heading.setText(PAGES[i])
        self.tabs.setCurrentIndex([0,5,1,2,2,2,3,4,6,7,8][i])
        if i in (3,4,5):
            for widget,sections in self.sections:widget.setVisible(i in sections)
            if i in (4,5) and self.p:
                self.lod.setCurrentIndex(0)
                self.guides.setChecked(True)
                self.preview()
                self.view.pick("left" if i==4 else "lf")
        if i==9:self.console.show()
        if i==10 and self.installed.count() and self.installed.currentRow()<0:self.installed.setCurrentRow(0)

    def set_lod(self,i):
        self.lod.setCurrentIndex(i)
        self.preview()
    def toggle_console(self):self.console.setVisible(self.console.isHidden())
    def full_view(self):
        flag=self.left.isHidden()
        self.left.setVisible(flag)
        self.inspector.setVisible(flag)
        if not flag:self.console.hide()
    def restore_layout(self):
        self.left.show()
        self.inspector.show()
        self.split.setSizes([245,875,350])
        self.console.hide()
    def package_root(self):
        item=self.installed.currentItem()
        if not item:raise ValueError("Select an installed vehicle")
        return self.package_library()/item.text().split()[0]
    def package_details(self,*args):
        if not self.installed.currentItem():
            self.package_info.setText("Select an installed package.")
            return
        root=self.package_root()
        r=library.check_build(root)
        meta=r["identity"]
        size=sum(p.stat().st_size for p in root.iterdir() if p.is_file())
        self.package_info.setText("\n".join([library.display_name(meta),r["modelId"],"0x"+r["modelHash"],
            "Version "+meta["version"],meta["author"],meta["license"],"Local files verified • %.1f MiB"%(size/1048576),
            "Build "+r["build"]+" • "+r["donor"],time.strftime("%Y-%m-%d %H:%M",time.localtime((root/"package.json").stat().st_mtime)),*r["files"].keys()]))

    def update_status(self):
        if not self.p:
            self.status.setText("Vehicle Forge    /    Local workspace")
            return
        try:
            self.sync()
            state=json.dumps(self.p,sort_keys=True)
        except (ValueError,TypeError):
            state=None
        changed=state is None or state!=self.saved
        if state!=self.clean_state:self.validation="Unchecked"
        status="Installed" if (self.package_library()/self.p["model"]/"package.json").is_file() else "Local project"
        self.status.setText("    ·    ".join([self.p["model"],"Modified" if changed else "Saved",self.lod.currentText(),self.validation,status]))
        if hasattr(self,"attachment_nodes"):
            with QSignalBlocker(self.tree):
                for k,box in self.attachments.items():
                    self.attachment_nodes[k].setCheckState(0,Qt.Checked if box.isChecked() else Qt.Unchecked)
    def remember(self):
        self.stack.setCurrentIndex(0)
        for a in self.requires:a.setEnabled(True)
        if self.path:
            paths=[str(self.path),*[s for s in self.recent() if s!=str(self.path)]]
            self.prefs.setValue("recent",paths[:10])
        self.update_status()
    def recent(self):
        return [v for v in self.prefs.value("recent",[],type=list) if Path(v).is_file()]
    def autosave(self):
        if not self.p:return
        try:self.sync()
        except ValueError:return
        if json.dumps(self.p,sort_keys=True)==self.saved:return
        folder=HOME/"Recovery"
        folder.mkdir(exist_ok=True)
        dest=folder/(model_hash(self.p["model"]) + ".vehicle")
        temp=dest.with_suffix(".tmp")
        save(temp,self.p)
        temp.replace(dest)
    def home(self):
        self.stack.setCurrentIndex(1)
        if hasattr(self,"landing"):
            self.welcome_layout.removeWidget(self.landing)
            self.landing.deleteLater()
        self.landing=QWidget()
        self.welcome_layout.addWidget(self.landing)
        shell=QHBoxLayout(self.landing)
        a=QVBoxLayout()
        b=QVBoxLayout()
        shell.addLayout(a,2)
        shell.addSpacing(48)
        shell.addLayout(b,3)
        a.addStretch()
        title=QLabel("Vehicle Forge")
        title.setObjectName("hero")
        a.addWidget(title)
        a.addWidget(text("Build native vehicles from GLB and glTF sources."))
        a.addSpacing(20)
        if self.p:button(a,"Resume "+self.p["name"],lambda:self.stack.setCurrentIndex(0))
        button(a,"Create new vehicle",self.wizard,True)
        button(a,"Import GLB / glTF directly",self.import_file)
        button(a,"Open project or source package",self.open_file)
        button(a,"Settings",self.settings_dialog)
        button(a,"Vehicle Forge guide",self.guide)
        a.addStretch()
        b.addStretch()
        b.addWidget(text("RECENT PROJECTS   /   LOCAL LIBRARY"))
        recent=QListWidget()
        recent.setMaximumHeight(280)
        project_files=sorted((HOME/"Projects").glob("*.vehicle"),key=lambda f:f.stat().st_mtime,reverse=True)
        for f in dict.fromkeys(self.recent()+list(map(str,project_files))):
            item=QListWidgetItem(icon(0xe804),Path(f).stem,recent)
            item.setData(Qt.UserRole,f)
            item.setToolTip(f)
        recent.itemActivated.connect(lambda item:self.open(Path(item.data(Qt.UserRole))))
        b.addWidget(recent)
        b.addWidget(text("Double-click to open    •    Installed packages"))
        b.addWidget(text("   /   ".join(r["modelId"] for r in library.discover(runners.directory(self.runner_key))) or "No packages installed"))
        button(b,"Recover autosave…",self.recover)
        b.addStretch()
    def recover(self):
        path=QFileDialog.getOpenFileName(self,"Recover project",str(HOME/"Recovery"),"Autosaves (*.vehicle)")[0]
        if path:
            self.open(Path(path))
            if self.path==Path(path):self.path=self.saved=None
    def package_library(self):
        return runners.directory(self.runner_key)/"Installed"

    def runner_summary(self):
        try:
            return format_status(runners.inspect(self.runner_key, display=True))
        except (OSError,ValueError,KeyError) as exc:
            return unavailable_status("No local runner configured" if isinstance(exc, FileNotFoundError) else str(exc))

    def runner_dialog(self):
        if self.proc:
            raise ValueError("Wait for the current job before changing runners")
        d=QDialog(self)
        d.setWindowTitle("Runner profiles — LARP City / Vodka 0.7.2")
        d.setMinimumWidth(580)
        box=QVBoxLayout(d)
        combo=QComboBox()
        box.addWidget(combo)
        status=QLabel()
        status.setTextFormat(Qt.PlainText)
        status.setWordWrap(True)
        status.setTextInteractionFlags(Qt.TextSelectableByMouse)
        status.setAlignment(Qt.AlignTop)
        details=QScrollArea()
        details.setWidgetResizable(True)
        details.setWidget(status)
        details.setMinimumHeight(300)
        box.addWidget(details)
        d.resize(760,560)
        def select(key):
            with QSignalBlocker(combo):
                combo.clear()
                for k in runners.profiles():
                    try: name=runners.inspect(k, display=True)["name"]
                    except (OSError,KeyError,ValueError): name="Unavailable"
                    label=runners.label(k)
                    combo.addItem(name if name==label else name+" · "+label,k)
                combo.setCurrentIndex(combo.findData(key))
            show()
        def show():
            k=combo.currentData()
            if not k:return
            try:
                s=runners.inspect(k, display=True)
                try:
                    packages=", ".join(r["modelId"] for r in library.discover(runners.directory(k)))
                except (OSError,KeyError,ValueError) as exc:
                    packages="Unavailable · "+str(exc)
                status.setText("\n".join([s["path"],format_status(s),
                    "Vise Forge · "+s["vise"]+"    Runtime component · "+s["runtime"],
                    "Capabilities · "+(", ".join(s["capabilities"]) or "none"),
                    s["limitations"],
                    "Library · "+(packages or "empty")]))
            except FileNotFoundError:
                status.setText(unavailable_status("No local runner configured"))
            except (OSError,KeyError,ValueError) as exc:
                status.setText(unavailable_status(str(exc)))
        def add():
            path=QFileDialog.getOpenFileName(d,"Select runner executable","","Windows programs (*.exe)")[0]
            if path:
                try:select(runners.add(path))
                except (ValueError,OSError) as exc:QMessageBox.warning(d,"Cannot add profile",str(exc))
        def configure():
            path=QFileDialog.getOpenFileName(d,"Authorized isolated test copy only","","Game executable (*.exe)")[0]
            if path:
                try:
                    runners.configure(combo.currentData(),path)
                    show()
                except (KeyError,ValueError,OSError) as exc:
                    QMessageBox.warning(d,"Cannot configure runner",str(exc))
        def manage(action):
            key=combo.currentData()
            try:
                if action=="folder":
                    folder=QFileDialog.getExistingDirectory(d,"Choose runner directory")
                    if folder:select(runners.add(folder))
                elif action=="edit":
                    name,ok=QInputDialog.getText(d,"Edit profile","Profile name",text=runners.label(key))
                    if ok:
                        runners.rename(key,name)
                        select(key)
                elif action=="remove":
                    if QMessageBox.question(d,"Remove profile","Hide this profile? Files and packages will be retained. Add the executable again to restore it.")==QMessageBox.Yes:
                        runners.retire(key)
                        select(self.runner_key)
                elif action=="open":
                    os.startfile(runners.executable(key).parent)
                elif action=="check":
                    show()
                    QMessageBox.information(d,"Integration diagnostics",runners.diagnostics(key))
                elif action=="launch":
                    runners.require(key)
                    d.done(2)
                else:
                    from vehicle_runtime.integration import change
                    folder=runners.executable(key).parent
                    component_source=None
                    if action=="repair":
                        component_source=QFileDialog.getExistingDirectory(d,"Select the verified component set")
                        if not component_source:
                            return
                    prompt="Restore the previous components" if action=="restore" else "Install or replace VISE components and runtime"
                    if QMessageBox.question(d,"Confirm integration change",f"{prompt} in {folder}? Existing files will be backed up. This does not add a startup adapter to a stock runner.",QMessageBox.Yes|QMessageBox.No,QMessageBox.No)==QMessageBox.Yes:
                        result=change(key,restore=action=="restore",component_source=component_source)
                        show()
                        QMessageBox.information(d,"Integration",result)
            except (OSError,ValueError,KeyError) as exc:
                QMessageBox.warning(d,"Runner profiles",str(exc))
        combo.currentIndexChanged.connect(show)
        select(self.runner_key)
        for group in ((("Add directory…","folder"),("Edit profile","edit"),("Remove profile","remove"),("Open directory","open")),
                      (("Check integration / diagnostics","check"),("Install / repair Vise Forge","repair"),("Restore backup","restore"))):
            line=QHBoxLayout()
            box.addLayout(line)
            for title,action in group:
                button(line,title,lambda a=action:manage(a))
        line=QHBoxLayout()
        box.addLayout(line)
        button(line,"Add executable…",add)
        button(line,"Bind isolated game copy…",configure)
        button(line,"Launch runner",lambda:manage("launch"))
        button(line,"Set active runner",d.accept,True)
        if d.exec():
            key=combo.currentData()
            save(HOME/"active-runner.json",dict(profile=key))
            self.runner_key=key
            self.runner_label.setText(self.runner_summary())
            self.refresh()
            self.update_status()
            if d.result()==2:self.stage(True)

    def copy_package(self):
        choices={}
        for key in runners.profiles():
            if key==self.runner_key:continue
            for row in library.discover(runners.directory(key)):
                model=row["modelId"]
                choices[model+" · "+key[:8]]=dict(model=model, **{"from":key})
        if not choices:raise ValueError("No packages in other profiles")
        label,ok=QInputDialog.getItem(self,"Install existing package","Source package and profile",list(choices),0,False)
        if ok:
            record=choices[label]
            if (self.package_library()/record["model"]).exists() and QMessageBox.question(self,"Update package","Replace the installed version in this profile?")!=QMessageBox.Yes:return
            self.start_job("copy",record)

    def settings_dialog(self):
        d=QDialog(self)
        d.setWindowTitle("Vehicle Forge settings")
        layout=QFormLayout(d)
        seconds=QSpinBox()
        seconds.setRange(15,3600)
        seconds.setValue(int(self.prefs.value("autosave",120)))
        layout.addRow("Autosave interval (s)",seconds)
        layout.addRow("Project folder",text(str(HOME/"Projects")))
        layout.addRow("Reference library",text(str(LIB)))
        button(layout,"Game Data && Resources…",self.prepare_references)
        button(layout,"Runner profiles and compatibility…",self.runner_dialog)
        button(layout,"Restore panel layout",self.restore_layout)
        button(layout,"Save",d.accept,True)
        if d.exec():
            self.prefs.setValue("autosave",seconds.value())
            self.backup.start(seconds.value()*1000)
    def guide(self):
        QMessageBox.information(self,"Vehicle Forge guide","Import a source, confirm its identity and inspect the wheel roots. Check fitted geometry before enabling native seat bases. Validate, compile and install between sessions. Build startup before launching.\n\nOrbit with left drag, pan with right drag, zoom with the wheel. Select a seat or wheel and drag a colored handle. Ctrl snaps, Shift fine-tunes. F frames the anchor. F11 hides panels. Ctrl+J opens output.\n\nOnly export source assets you have permission to share.")
    def wizard(self):
        src=self.choose("Choose a model","glTF (*.glb *.gltf)")
        if not src:return
        d=QDialog(self)
        d.setWindowTitle("Create vehicle")
        f=QFormLayout(d)
        import project
        p=project.new(Path(src))
        name=QLineEdit(p["name"])
        model=QLineEdit(p["model"])
        make=QLineEdit(p['manufacturer'])
        f.addRow("Display name",name)
        f.addRow("Manufacturer",make)
        f.addRow("Model ID",model)
        f.addRow("Native template",QLabel("Phoenix · 1.0.2.1"))
        doc,_=read_geometry_source(Path(src))
        f.addRow(text(f"{len(doc['meshes'])} meshes · {len(doc.get('materials',[]))} materials"))
        button(f,"Review setup",d.accept,True)
        if not d.exec():return
        self.open(Path(src))
        if not self.p or Path(self.p["source"])!=Path(src):return
        self.change_identity({key:field.text() for key,field in [("model",model),("name",name),("manufacturer",make)] if field.isModified()})
        self.sync()
        self.auto_dialog()
    def auto_dialog(self):
        if not self.p:return
        d=QDialog(self)
        d.setWindowTitle("Configure vehicle")
        layout=QVBoxLayout(d)
        layout.addWidget(text("Select operations. Existing seats are retained. Wheel anchors require confirmation."))
        choices={}
        for key,label in [("wheels","Detect and fit wheel anchors"),("seats","Estimate missing seats"),("brakes","Apply native brake profile"),("clean","Exclude optional donor visuals")]:
            if key=="clean" and self.p["template"]!="phoenix":continue
            box=QCheckBox(label)
            box.setChecked(key in ("seats","wheels"))
            layout.addWidget(box)
            choices[key]=box
        button(layout,"Run selected",d.accept,True)
        if not d.exec():return
        start=self.log.blockCount()
        try:
            self.configure_vehicle("all",{k for k,b in choices.items() if b.isChecked()})
            verdict="Project validation passed"
        except ValueError as exc:
            verdict="Needs review: "+str(exc)
        self.say(verdict)
        QMessageBox.information(self,"Configuration results","\n".join(self.log.toPlainText().splitlines()[start:])+"\n\nUnsupported: independent physics, native wheel relocation, seat rotation. Review the fitted preview before building.")
