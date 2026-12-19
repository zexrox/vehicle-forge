import reference_data
"""Interactive source preview. No game rendering or game process access."""
import numpy as np
from PySide6.QtOpenGLWidgets import QOpenGLWidget
from PySide6.QtCore import Qt
from OpenGL.GL import *
from OpenGL.GL.shaders import compileShader,compileProgram
from vehicle_scene import IDENTITY,affine,compose
from complex_drawable import scene_instances
from project import LOCAL,load

def array(doc,blob,key):
    a=doc["accessors"][key]
    view=doc["bufferViews"][a["bufferView"]]
    dt=np.dtype({5121:"u1",5123:"<u2",5125:"<u4",5126:"<f4"}[a["componentType"]])
    width={"VEC3":3,"SCALAR":1}[a["type"]]
    return np.ndarray((a["count"],width),dt,blob,view.get("byteOffset",0)+a.get("byteOffset",0),
                      strides=(view.get("byteStride",dt.itemsize*width),dt.itemsize))

def scene(doc,blob,cfg,tier):
    items=[]
    if tier:
        from donor_profiles import require
        ref=reference_data.reference(require(cfg.get("donor","phoenix"))+".zft")[1]
        items=scene_instances(doc,cfg,ref)
    else:
        def visit(i,parent,seen):
            if i in seen:raise ValueError("Cycle in scene graph")
            node=doc["nodes"][i]
            m=compose(parent,affine(node))
            if "mesh" in node:items.append((node["mesh"],m,None))
            for j in node.get("children",[]):visit(j,m,seen|{i})
        for i in doc["scenes"][doc.get("scene",0)]["nodes"]:visit(i,IDENTITY,set())
    parts=[]
    for idx,transform,wheel in items:
        if wheel and cfg["wheel_source"]=="native":continue
        matrix=np.array(transform)
        for primitive in doc["meshes"][idx]["primitives"]:
            attrs=primitive["attributes"]
            if primitive.get("mode",4)!=4:raise ValueError("Preview requires triangle primitives")
            pts=array(doc,blob,attrs["POSITION"])
            v=pts@matrix[:3,:3].T+matrix[:3,3]
            ix=(array(doc,blob,primitive["indices"]).reshape(-1) if "indices" in primitive else np.arange(len(v))).astype("u4")
            if len(ix)%3 or not len(ix) or ix.max()>=len(v) or not np.isfinite(v).all():
                raise ValueError("Invalid vertex or index buffer")
            if "NORMAL" in attrs:
                n=array(doc,blob,attrs["NORMAL"])@np.linalg.inv(matrix[:3,:3])
            else:
                n=np.zeros_like(v)
                faces=ix.reshape(-1,3)
                a,b,c=v[faces].transpose(1,0,2)
                for col in faces.T:np.add.at(n,col,np.cross(b-a,c-a))
            if tier>=2:
                grid=(.025,.08)[tier-2]
                _,first,remap=np.unique(np.rint(v/grid),axis=0,return_index=True,return_inverse=True)
                faces=first[remap.ravel()[ix]].reshape(-1,3)
                ix=faces[np.all(faces!=np.roll(faces,1,axis=1),axis=1)].astype("u4").ravel()
            if ix.size:parts.append((idx,primitive.get("material",-1),v.astype("f"),n.astype("f"),ix))
    if not parts:raise ValueError("No visible triangles")
    low=np.min([x[2].min(0) for x in parts],0)
    high=np.max([x[2].max(0) for x in parts],0)
    for _,_,v,n,_ in parts:
        v-=(high+low)*.5
        v*=3.1/max(max(high-low),1e-8)
    return parts,high-low

class View(QOpenGLWidget):
    def __init__(self):
        super().__init__()
        self.parts=[]
        self.lines=[]
        self.rows=[]
        self.focus=None
        self.reset()
        self.setMinimumSize(360,270)
        self.setCursor(Qt.OpenHandCursor)
    def reset(self):
        self.zoom=1.
        self.yaw=-32
        self.pitch=16
        self.update()
    def initializeGL(self):
        self.prog=compileProgram(compileShader("""#version 120
        varying vec3 N;
        void main(){ N=gl_NormalMatrix*gl_Normal;gl_Position=ftransform(); }""",GL_VERTEX_SHADER),
        compileShader("""#version 120
        varying vec3 N;uniform vec4 tint; uniform float rough;
        void main(){
            vec3 n=normalize(N);if(!gl_FrontFacing)n=-n;
            vec3 r=reflect(vec3(0,0,-1),n);
            float light=.27+.57*max(dot(n,normalize(vec3(.4,.8,.5))),0.)+.19*n.y;
            float band=pow(max(0.,1.-abs(r.y-.52)),mix(22.,4.,rough));
            float rim=pow(1.-abs(n.z),3.);
            vec3 c=tint.rgb*light+vec3(.69,.81,1.)*(.018+.12*rim+(.48*band+.07*max(0.,r.y))*(1.-rough));
            gl_FragColor=vec4(pow(max(c,vec3(0)),vec3(.4545)),tint.a);
        }""",GL_FRAGMENT_SHADER))
        glEnable(GL_DEPTH_TEST)
        glEnable(GL_BLEND)
        glBlendFunc(GL_SRC_ALPHA,GL_ONE_MINUS_SRC_ALPHA)
    def paintGL(self):
        glEnable(GL_DEPTH_TEST)
        glEnable(GL_BLEND)
        glBlendFunc(GL_SRC_ALPHA,GL_ONE_MINUS_SRC_ALPHA)
        glClearColor(.095,.111,.14,1)
        glClear(GL_COLOR_BUFFER_BIT|GL_DEPTH_BUFFER_BIT)
        a=self.width()/max(self.height(),1)
        glMatrixMode(GL_PROJECTION)
        glLoadIdentity()
        size=max(1.16,1.9/a)/self.zoom
        from PySide6.QtGui import QMatrix4x4
        self.span=size
        self.matrix=QMatrix4x4()
        if getattr(self,"perspective",False):
            self.matrix.frustum(-size*a/6,size*a/6,-size/6,size/6,1,55)
            self.matrix.translate(0,0,-6)
        else:self.matrix.ortho(-size*a,size*a,-size,size,-25,25)
        pan=getattr(self,"pan",(0,0))
        self.matrix.translate(*pan,0)
        glLoadMatrixf(self.matrix.data())
        self.matrix.rotate(self.pitch,1,0,0)
        self.matrix.rotate(self.yaw,0,1,0)
        glMatrixMode(GL_MODELVIEW)
        glLoadIdentity()
        glRotatef(self.pitch,1,0,0)
        glRotatef(self.yaw,0,1,0)
        if getattr(self,"wire",False):glPolygonMode(GL_FRONT_AND_BACK,GL_LINE)
        glBegin(GL_LINES)
        for i in range(-20,21):
            glColor3f(.17,.20,.24) if i%5==0 else glColor3f(.128,.15,.18)
            for x,z in [(i/4,-5),(i/4,5),(-5,i/4),(5,i/4)]:glVertex3f(x,-.56,z)
        glEnd()
        glUseProgram(self.prog)
        glEnableClientState(GL_VERTEX_ARRAY)
        glEnableClientState(GL_NORMAL_ARRAY)
        def mat(i):return self.rows[i] if 0<=i<len(self.rows) else dict(linear=[.45]*3+[1],roughness=.5,role="matte")
        for idx,i,v,n,ix in sorted(self.parts,key=lambda p:mat(p[1])["role"]=="glass"):
            if idx in getattr(self,"hidden",()):continue
            row=mat(i)
            colour=row["linear"][:3]
            glass=row["role"]=="glass"
            if self.focus in (("mesh",idx),("material",i)):colour=[.03,.68,.62]
            glDepthMask(not glass and not getattr(self,"xray",False))
            glUniform4f(glGetUniformLocation(self.prog,"tint"),*colour,.12 if getattr(self,"xray",False) else .32 if glass else 1.)
            glUniform1f(glGetUniformLocation(self.prog,"rough"),row["roughness"])
            glVertexPointerf(v)
            glNormalPointerf(n)
            glDrawElements(GL_TRIANGLES,ix.size,GL_UNSIGNED_INT,ix)
        glPolygonMode(GL_FRONT_AND_BACK,GL_FILL)
        glDepthMask(True)
        glDisableClientState(GL_VERTEX_ARRAY)
        glDisableClientState(GL_NORMAL_ARRAY)
        glUseProgram(0)
        if self.lines:
            glDisable(GL_DEPTH_TEST)
            glBegin(GL_LINES)
            for color,a,b in self.lines:
                glColor3f(*color)
                glVertex3f(*a)
                glVertex3f(*b)
            glEnd()
            glEnable(GL_DEPTH_TEST)
    def mousePressEvent(self,e):self.prev=e.position()
    def mouseMoveEvent(self,e):
        delta=e.position()-self.prev
        self.prev=e.position()
        self.yaw+=delta.x()*.55
        self.pitch=min(89,max(-89,self.pitch+delta.y()*.55))
        self.update()
    def wheelEvent(self,e):
        self.zoom=min(9,max(.4,self.zoom*1.001**e.angleDelta().y()))
        self.update()
    def mouseDoubleClickEvent(self,e):self.reset()
