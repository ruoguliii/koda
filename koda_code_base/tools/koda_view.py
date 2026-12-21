"""A native OpenGL viewport rendered by MuJoCo. All coordinates are in metres."""
import math
from pathlib import Path
import numpy as np
import mujoco as mj
from PySide6 import QtCore as C, QtGui as G, QtOpenGL as GL
from PySide6.QtCore import Qt
from slider_kin import set_angles, INPUT
from skin_view import EyeSurface
from koda_i18n import t

BASE=Path(__file__).resolve().parents[1]
GL_CULL_FACE=0x0B44

def surface():
    fmt=G.QSurfaceFormat()
    fmt.setRenderableType(G.QSurfaceFormat.OpenGL)
    fmt.setVersion(2,1)
    fmt.setDepthBufferSize(24)
    fmt.setStencilBufferSize(8)
    fmt.setSamples(4)
    fmt.setSwapInterval(1)
    fmt.setSwapBehavior(G.QSurfaceFormat.DoubleBuffer)
    G.QSurfaceFormat.setDefaultFormat(fmt)


class ControlsGuide:
    """Paint over the native GL surface, which sits above ordinary Qt widgets."""
    key='viewport/gesturesSeen'
    height=52
    width=432
    duration_ms=4600

    def __init__(self,settings):
        self.settings=settings
        self.clock=C.QElapsedTimer()
        self.rect=C.QRectF()

    @staticmethod
    def gesture(p,index,motion):
        # Draw the mouse with the active button lit and a moving action glyph.
        r,pt=C.QRectF,C.QPointF
        teal=G.QColor('#008276')
        p.setPen(G.QPen(G.QColor('#476179'),1.5))
        p.setBrush(G.QColor('#f6f9fb'))
        p.drawRoundedRect(r(0,-13,18,26),8,8)
        p.drawLine(pt(0,-1),pt(18,-1))
        p.drawLine(pt(9,-13),pt(9,-1))
        p.setPen(Qt.NoPen)
        p.setBrush(teal)
        if index==2:
            p.drawRoundedRect(r(6.5,-10+1.5*motion,5,8),2.5,2.5)
        else:
            button=G.QPainterPath()
            button.addRoundedRect(r(1,-12,16,24),7,7)
            p.save()
            p.setClipRect(r(1 if not index else 10,-12,7,10))
            p.drawPath(button)
            p.restore()
        p.setPen(G.QPen(teal,1.7,Qt.SolidLine,Qt.RoundCap,Qt.RoundJoin))
        p.setBrush(Qt.NoBrush)
        p.translate(36,0)
        def arrowhead(x,y):
            p.drawPolyline(G.QPolygonF([pt(x-3,y+3),pt(x,y),pt(x+3,y+3)]))
        if index==0:
            p.rotate(36*motion)
            p.drawArc(r(-8,-8,16,16),45*16,270*16)
            p.rotate(45)
            arrowhead(8,0)
        elif index==1:
            p.translate(2*motion,0)
            for _ in range(4):
                p.drawLine(pt(0,0),pt(0,-9))
                arrowhead(0,-9)
                p.rotate(90)
        else:
            p.scale(1+.12*motion,1+.12*motion)
            p.drawEllipse(pt(-2,-2),6.5,6.5)
            p.drawLine(pt(3,3),pt(9,9))
            p.drawLine(pt(-5,-2),pt(1,-2))
            p.drawLine(pt(-2,-5),pt(-2,1))

    def paint(self,w,h,ratio):
        if not self.clock.isValid():self.clock.start()
        # Two gentle cycles, then keep the hint still until the first gesture.
        motion=math.sin(2*math.tau*min(1.,self.clock.elapsed()/self.duration_ms))
        scale=min(1.,max(.1,(w/ratio-20)/self.width))
        self.rect=C.QRectF((w/ratio-self.width*scale)/2,h/ratio-self.height*scale-12,
                           self.width*scale,self.height*scale)
        # Rasterize the small layer first to avoid stencil-dependent text
        # and clipping artifacts in the shared compatibility context.
        raster=G.QImage(round(self.width*scale*ratio),round((self.height+3)*scale*ratio),
                        G.QImage.Format_ARGB32_Premultiplied)
        raster.fill(Qt.transparent)
        p=G.QPainter(raster)
        p.setRenderHint(G.QPainter.Antialiasing)
        p.scale(scale*ratio,scale*ratio)
        p.setPen(Qt.NoPen)
        p.setBrush(G.QColor(22,47,71,27))
        p.drawRoundedRect(C.QRectF(0,2,self.width,self.height),12,12)
        p.setBrush(G.QColor(255,255,255,247))
        p.drawRoundedRect(C.QRectF(0,0,self.width,self.height),12,12)
        font=G.QFont('Microsoft YaHei UI')
        font.setPixelSize(14)
        p.setFont(font)
        p.translate(0,self.height/2)
        for i,title in enumerate(t(('左键旋转','右键平移','滚轮缩放'), ('Rotate','Pan','Zoom'))):
            if i:
                p.setPen(G.QColor('#dbe6ec'))
                p.drawLine(132*i,-11,132*i,11)
            p.save()
            p.translate(132*i+15,0)
            self.gesture(p,i,motion)
            p.restore()
            p.setPen(G.QColor('#193548'))
            p.drawText(C.QRectF(132*i+68,-14,62,28),Qt.AlignLeft|Qt.AlignVCenter,title)
        p.setPen(G.QPen(G.QColor('#617489'),1.7,Qt.SolidLine,Qt.RoundCap))
        p.drawLine(404,-4,412,4)
        p.drawLine(404,4,412,-4)
        p.end()
        # MuJoCo leaves face culling enabled. Qt draws its 2D quad reversed.
        gl=G.QOpenGLContext.currentContext().functions()
        cull=gl.glIsEnabled(GL_CULL_FACE)
        if cull:gl.glDisable(GL_CULL_FACE)
        device=GL.QOpenGLPaintDevice(w,h)
        p=G.QPainter(device)
        p.drawImage((self.rect.topLeft()*ratio).toPoint(),raster)
        p.end()
        if cull:gl.glEnable(GL_CULL_FACE)
        if self.settings is not None:
            self.settings.setValue(self.key,True)
            self.settings.sync()
            self.settings=None


# Pitch and roll are drawn as axes on the neutral frame of their parent.
class View(GL.QOpenGLWindow):
    cameraDragged=C.Signal()
    def __init__(self):
        super().__init__()
        self.xml_path=BASE/'Koda.xml'
        self.m=m=mj.MjModel.from_xml_path(str(self.xml_path))
        self.d=mj.MjData(m)
        set_angles(m,self.d,{})
        self.skin=EyeSurface(m)
        self.skin.apply(self.d)
        self.shutting_down=False
        self.context_mj=None
        self.scene=mj.MjvScene(m,maxgeom=1600)
        self.opt=mj.MjvOption()
        self.cam=mj.MjvCamera()
        mj.mjv_defaultFreeCamera(m,self.cam)
        self.selected=None
        self.axis=False
        self.highlight=False
        self.mode=0
        self.original=m.geom_rgba.copy()
        self.mesh_ids=np.array([int(m.mesh(i).name[1:4]) for i in m.geom_dataid])
        self.cover=np.isin(self.mesh_ids,[38,40,41,69,90,136,182,89,116,94,137,158,184])
        self.opaque_shell=np.isin(self.mesh_ids,[30,31,47,48,3,10,39])
        self.lid_caps=np.isin(self.mesh_ids,[61,62,178,179])
        self.parts={}
        for n in INPUT:
            linked={m.body(n).id}
            if n.endswith('_Gaze_Yaw'):
                linked.add(m.body(n[0]+'_Gaze_Pitch').id)
            for ext in ('_pinion','_crank','_coupler'):
                try:linked.add(m.body(n+ext).id)
                except KeyError:pass
            self.parts[n]=np.isin(m.geom_bodyid,list(linked))
        self.camtype='all'
        self.last=None
        self.frames=0
        self.guide=None
        self.guide_timer=C.QTimer(self)
        self.guide_timer.timeout.connect(self.requestUpdate)
        self.preset('all')
        self.setCursor(Qt.OpenHandCursor)

    def show_controls_once(self,settings=None):
        if settings is None:settings=C.QSettings('KodaDuck','KodaInspector')
        if self.guide is None and not settings.value(ControlsGuide.key,False,type=bool):
            self.guide=ControlsGuide(settings)
            self.guide_timer.start(40)
            self.requestUpdate()

    def dismiss_guide(self):
        if self.guide is not None:
            self.guide_timer.stop()
            self.guide=None
            self.requestUpdate()

    def event(self, event):
        # A pending layout change (e.g. last keyframe removed) can queue a
        # final paint after the embedded native window's context is released.
        if getattr(self, 'shutting_down', False) and event.type() in (
                C.QEvent.Paint, C.QEvent.Expose, C.QEvent.Resize, C.QEvent.UpdateRequest):
            return True
        return super().event(event)

    def initializeGL(self):
        self.context_mj=mj.MjrContext(self.m,mj.mjtFontScale.mjFONTSCALE_150)
        self.context().aboutToBeDestroyed.connect(self.release)
    def release(self):
        self.guide_timer.stop()
        if self.context_mj is not None:
            self.makeCurrent()
            self.context_mj.free()
            self.context_mj=None
            self.doneCurrent()

    def decor(self):
        m=self.m
        m.geom_rgba[:]=self.original
        if self.mode:
            m.geom_rgba[self.cover,3]=.115 if self.mode==1 else 0.
            m.geom_rgba[self.opaque_shell,3]=.28 if self.mode==1 else .075
            m.geom_rgba[self.lid_caps,3]=.55 if self.mode==1 else .085
        if self.highlight and self.selected:
            sel=self.parts[self.selected].copy()
            if self.mode:sel &= ~(self.cover|self.opaque_shell)
            m.geom_rgba[sel,:]=[.025,.81,.69,1.]
        self.requestUpdate()

    def arrow(self,w,h):
        # Draw the axis using the same frustum as MuJoCo. A projected marker
        # stays readable even when an opaque housing encloses the entire pin.
        if not self.axis or not self.selected:return
        j=self.m.joint(self.selected).id
        a=self.d.xaxis[j]
        c=self.d.xanchor[j]
        eye=self.selected.startswith(('A_','B_'))
        length=.079 if eye else (.159 if self.selected.startswith('neck') else .107)
        cam=mj.mjv_averageCamera(self.scene.camera[0],self.scene.camera[1])
        right=np.cross(cam.forward,cam.up)
        focal=h*cam.frustum_near/(cam.frustum_top-cam.frustum_bottom)
        def point(x):
            d=x-cam.pos
            scale=focal/max(cam.frustum_near,d@cam.forward)
            return C.QPointF(w*.5+scale*(d@right),h*.5-scale*(d@cam.up))
        if (c-cam.pos)@cam.forward<cam.frustum_near:return
        size=self.devicePixelRatio()
        start,mid,end=point(c-a*length),point(c),point(c+a*length)
        length2=C.QLineF(start,end).length()
        device=GL.QOpenGLPaintDevice(w,h)
        p=G.QPainter(device)
        p.setRenderHint(G.QPainter.Antialiasing)
        direction=(end-start)/max(1.,length2)
        normal=C.QPointF(-direction.y(),direction.x())
        for stroke,color in [(4.4,'#efffff'),(2.3,'#ee4327')]:
            p.setPen(G.QPen(G.QColor(color),size*stroke,Qt.SolidLine,Qt.RoundCap))
            p.drawLine(start,end)
            if length2>19*size:
                for sign in (1,-1):
                    p.drawLine(end,end-11*size*direction+sign*5.5*size*normal)
        p.setBrush(G.QColor('#ffffff'))
        p.drawEllipse(mid,4.3*size,4.3*size)
        p.end()

    def paintGL(self):
        ctx=self.context_mj
        if ctx is None:return
        ratio=self.devicePixelRatio()
        w,h=round(ratio*self.width()),round(ratio*self.height())
        if not w or not h:return
        mj.mjr_setBuffer(mj.mjtFramebuffer.mjFB_WINDOW,ctx)
        self.skin.upload(lambda k: mj.mjr_uploadMesh(self.m,ctx,k))
        mj.mjv_updateScene(self.m,self.d,self.opt,None,self.cam,mj.mjtCatBit.mjCAT_ALL,self.scene)
        mj.mjr_render(mj.MjrRect(0,0,w,h),self.scene,ctx)
        self.arrow(w,h)
        if self.guide is not None:
            self.guide.paint(w,h,ratio)
            if self.guide.clock.elapsed()>=self.guide.duration_ms:self.guide_timer.stop()
        self.frames+=1

    def preset(self,key):
        self.camtype=key
        self.cam.type=mj.mjtCamera.mjCAMERA_FREE
        loc=np.array([.06,0,.36])
        d=self.d
        def pos(name):return d.body(name).xpos.copy()
        def head(x):return pos('neck_pitch')+d.body('neck_pitch').xmat.reshape(3,3)@np.asarray(x)
        # MuJoCo azimuth describes the viewing direction, not the camera position.
        cam={
            'all': (loc,1.53,214,-14),
            'front': (loc,1.52,180,-3),
            'side': (loc,1.52,270,-5),
            'head': (head([.125,-.034,.099]),1.01,210,-9),
            'neck': (pos('neck_roll')+[.049,0,-.012],.447,307,8),
            'legs': (np.array([.021,0,.148]),.80,213,-13),
            'eyes': ((pos('A_Gaze_Yaw')+pos('B_Gaze_Yaw'))*.5+[0.,0.,.005],.552,180,-2),
            'eyeA': (pos('A_Gaze_Yaw'),.39,204,-6),
            'eyeB': (pos('B_Gaze_Yaw'),.39,156,-6),
        }
        if key=='focus' and self.selected:
            n=self.selected
            if n.startswith(('A_','B_')):
                ctr=pos(n[0]+'_Gaze_Yaw')
                if n[2:3] in 'UD':
                    ctr=.65*pos(n+'_pinion')+.35*ctr
                    data=(ctr,.316,296 if n[0]=='A' else 64,-34 if n[2]=='U' else 23)
                else:data=(ctr,.357,211 if n[0]=='A' else 149,-13)
            elif n.startswith('neck'):data=cam['neck']
            elif n=='jaw':data=(pos(n)+[.089,-.013,-.04],.71,234,-1)
            else:data=(pos(n),.387,244 if n.startswith('left') else 116,-10)
        else:data=cam.get(key,cam['all'])
        self.cam.lookat[:],dist,self.cam.azimuth,self.cam.elevation=data
        self.cam.distance=dist*max(1.,.94*self.height()/max(1,self.width())) if self.width()>10 else dist
        self.requestUpdate()
    def resizeGL(self,w,h):
        if self.camtype:self.preset(self.camtype)
    def mousePressEvent(self,e):
        if self.guide is not None:
            on_hint=self.guide.rect.contains(e.position())
            self.dismiss_guide()
            if on_hint:return
        self.last=e.position()
        self.setCursor(Qt.ClosedHandCursor if e.button()==Qt.LeftButton else Qt.SizeAllCursor)
    def mouseReleaseEvent(self,e):
        self.last=None
        self.setCursor(Qt.OpenHandCursor)
    def mouseDoubleClickEvent(self,e):
        self.dismiss_guide()
        self.preset('focus' if self.selected else 'all')
        self.cameraDragged.emit()
    def mouseMoveEvent(self,e):
        if self.last is None or not e.buttons():return
        dx=e.position().x()-self.last.x()
        dy=e.position().y()-self.last.y()
        self.last=e.position()
        pan=e.buttons() & (Qt.RightButton | Qt.MiddleButton) or e.modifiers() & Qt.ShiftModifier
        if pan:
            a,b=map(math.radians,(self.cam.azimuth,self.cam.elevation))
            right=np.array([math.sin(a),-math.cos(a),0.])
            up=np.array([-math.cos(a)*math.sin(b),-math.sin(a)*math.sin(b),math.cos(b)])
            factor=2*self.cam.distance*math.tan(math.radians(self.m.vis.global_.fovy)/2)/max(1,self.height())
            self.cam.lookat[:]+=factor*(dy*up-dx*right)
        else:
            self.cam.azimuth-=dx*195/max(1,self.height())
            self.cam.elevation=np.clip(self.cam.elevation-dy*155/max(1,self.height()),-89,89)
        self.camtype=None
        self.cameraDragged.emit()
        self.requestUpdate()
    def wheelEvent(self,e):
        self.dismiss_guide()
        self.cam.distance=np.clip(self.cam.distance*math.exp(-.0011*e.angleDelta().y()),.04,5.)
        self.camtype=None
        self.cameraDragged.emit()
        self.requestUpdate()

