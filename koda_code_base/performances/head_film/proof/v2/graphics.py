"""Screen-space typography, labels and reconstructed kinematic traces."""
from scenes import *
from PySide6.QtGui import (QImage,QPainter,QFont,QFontDatabase,QFontMetricsF,
                           QGuiApplication,QColor,QPen,QPainterPath,QPolygonF)
from PySide6.QtCore import Qt,QPointF,QRectF
from functools import lru_cache
from contextlib import contextmanager

W='#f3f7fc'
DIM='#a3bbd3'
AU='#ffcb46'
CY='#47e1d2'
SKY='#7bc6ff'
HOT='#ff9161'
INK='#0d1824'
FACE='Segoe UI'
LAT='Segoe UI'
NUM='Consolas'
BRAND='Lilita One'

def init():
    app=QGuiApplication.instance() or QGuiApplication([])
    QFontDatabase.addApplicationFont(str(BASE/'assets/fonts/lilitaone/LilitaOne-Regular.ttf'))
    return app

@lru_cache(None)
def typeface(font,px,bold,spacing):
    f=QFont(font)
    f.setPixelSize(px)
    f.setBold(bold)
    f.setHintingPreference(QFont.PreferNoHinting)
    if spacing:f.setLetterSpacing(QFont.AbsoluteSpacing,spacing)
    return f
def color(s,opacity=1.):
    c=QColor(s)
    c.setAlphaF(min(1.,max(0.,opacity)))
    return c
def vec(pt):return QPointF(float(pt[0]),float(pt[1]))
def dms(x):return f'{x if abs(x)>.05 else 0:.1f}°'

class Plate:
    def __init__(self,img):
        self.p=p=QPainter(img)
        p.setRenderHint(QPainter.Antialiasing,True)
        p.setRenderHint(QPainter.TextAntialiasing,True)
        p.scale(img.width()/1920,img.width()/1920)
    @contextmanager
    def level(self,a):
        self.p.save()
        self.p.setOpacity(self.p.opacity()*max(0,min(1,a)))
        try:yield
        finally:self.p.restore()
    def txt(self,x,y,text,size=28,c=W,bold=False,align='left',font=FACE,space=0):
        p=self.p
        f=typeface(font,size,bold,space)
        p.setFont(f)
        m=QFontMetricsF(f)
        w=m.horizontalAdvance(text)
        sx=x-{'left':0,'mid':.5,'right':1}[align]*w
        p.setPen(color(c))
        p.drawText(QPointF(sx,y+(m.ascent()-m.descent())*.5),text)
        return w
    def box(self,x,y,w,h,col,r=0,a=1):
        self.p.setPen(Qt.NoPen)
        self.p.setBrush(color(col,a))
        self.p.drawRoundedRect(QRectF(x,y,w,h),r,r)
    def line(self,pts,c=W,w=2,a=1,dash=False):
        pen=QPen(color(c,a),w,Qt.SolidLine,Qt.RoundCap,Qt.RoundJoin)
        if dash:pen.setDashPattern([5.,5.])
        self.p.setBrush(Qt.NoBrush)
        self.p.setPen(pen)
        self.p.drawPolyline(QPolygonF([vec(pt) for pt in pts]))
    def dot(self,pt,r,c,stroke=0,alpha=1):
        if stroke:
            self.p.setPen(QPen(color(c,alpha),stroke))
            self.p.setBrush(Qt.NoBrush)
        else:
            self.p.setBrush(color(c,alpha))
            self.p.setPen(Qt.NoPen)
        self.p.drawEllipse(vec(pt),r,r)
    def pin(self,pt,c=AU,r=5.5):
        self.dot(pt,r+2.8,INK,alpha=.94)
        self.dot(pt,r,c)
    def trace(self,pts,c=W,w=1.7,alpha=.88,dash=False):
        self.line(pts,INK,w+2.2,.62*alpha,dash)
        self.line(pts,c,w,alpha,dash)
    def label(self,pt,x,y,text,c=AU,size=27,side='mid',dy=0):
        # Each tip stays registered to the animated CAD, including the exploded view.
        m=QFontMetricsF(typeface(FACE,size,True,0))
        w=m.horizontalAdvance(text)
        if side=='mid':
            end=V(x,y+np.sign(pt[1]-y)*(size*.62+6))
            joint=V(x,(end[1]+pt[1])*.5)
        else:
            end=V(x+(w+15)*(1 if side=='left' else -1),y)
            joint=V((pt[0]+end[0])*.5,y+dy)
        self.trace([pt,joint,end],DIM,1.55)
        self.pin(pt,c,4.3)
        self.txt(x,y,text,size,W,True,side)
    def title(self,no,head,english,x=78):
        self.box(x,57,38,5,AU,2)
        self.txt(x+54,58,f'{no:02}   /   {english}',20,AU,True,font=LAT,space=2)
        self.txt(x-2,118,head,46,W,True)
    def brand(self):
        self.txt(1845,73,'KODA',44,AU,False,'right',BRAND,1)
    def meter(self,x,y,text,value,accent):
        self.dot((x+6,y),6,accent)
        w=self.txt(x+25,y,text,28,W,True)
        self.txt(x+45+w,y+1,value,34,accent,True,font=NUM)
    def lens(self,tag):
        center=V(1520,537)
        self.dot(center,324,'#536678',1.65)
        self.dot(center,334,'#657c92',1,.35)
        for j in range(36):
            a=j*pi/18
            direction=V(cos(a),sin(a))
            self.line([center+direction*334,center+direction*(347 if j%9==0 else 340)],AU if j%9==0 else DIM,2.3 if j%9==0 else 1.2,.85 if j%9==0 else .45)
        self.txt(1520,941,tag,30,W,True,'mid')
        self.line([(1135,170),(1135,913)],DIM,1,.24)

def hero(g,t,final=False):
    on=smooth(27.16,27.97,t) if final else 1.-smooth(1.45,2.08,t)
    dt=(t-27.21) if final else t+.09
    if on<=0:return
    with g.level(on):
        x=148
        a=smooth(-.1,.47,dt)
        with g.level(a):
            g.txt(x+3,333,'H6   /   R5',28,DIM,True,font=LAT,space=4)
            g.line([(x+221,334),(x+410,334)],DIM,1.6,.6)
            g.txt(x-9,465+31*(1-a),'KODA',196,AU,False,font=BRAND,space=3)
        b=smooth(.1,.59,dt)
        with g.level(b):
            g.txt(x,635+20*(1-b),'Head mechanisms' if not final else 'Coordinated motion',61 if not final else 55,W,True,space=0)
            g.txt(x+1,728+15*(1-b),'EXPLODED VIEW   /   MOTION STUDY' if not final else '32 eye axes     /     1 jaw axis     /     3 neck axes',23 if not final else 26,DIM,not final,font=LAT,space=2 if not final else 0)

def exploded(g,t,d):
    hero(g,t)
    with g.level(smooth(2.46,2.98,t)*(1-smooth(6.96,7.24,t))):
        g.title(1,'Head assembly','EXPLODED VIEW')
        g.brand()
        p=d.centers
        tags=[
            ('front',-7,-62,323,189,'Face shell'),
            ('back',94,-40,1746,295,'Rear shell'),
            ('crest',-39,23,1204,117,'Crest'),
            ('upper',-45,49,194,976,'Upper beak'),
            ('lower',52,0,649,998,'Lower beak'),
            ('right',104,-49,548,255,'Right eye'),
            ('left',-6,-86,1105,290,'Left eye'),
            ('bridge',-4,32,799,643,'Motor bridge'),
            ('cowl',30,-14,874,87,'Upper shroud'),
            ('cowlD',63,-39,932,982,'Lower shroud'),
            ('spine',84,-30,1307,380,'Head frame'),
            ('neck',0,0,1322,964,'Neck module'),
            ('hinge',-6,3,493,628,'Jaw mount'),
            ('keeper',-4,2,1316,247,'Crest retainer')]
        for i,(name,dx,dy,x,y,st) in enumerate(tags):
            a=smooth(4.03+i*.077,4.43+i*.077,t)
            if a>0:
                with g.level(a):
                    g.label(p[name]+V(dx,dy),x,y+9*(1-a),st,AU if i<5 else CY,28)

def neck_graph(g,t,d):
    g.title(2,'Three-axis neck','ORIENTATION')
    g.title(2,'Jaw drive','CUTAWAY',1020)
    g.brand()
    g.line([(950,71),(950,1002)],DIM,1,.26)
    for j,(name,c) in enumerate(zip(['Yaw','Roll','Pitch'],[AU,SKY,CY])):
        p,axis,anchor=d.axes[j]
        q=d.cam.project([p-(65 if j==0 else 91)*axis,p+91*axis])
        with g.level(pulse(t,7.28+j*.76,7.54+j*.76,8.24+j*.76,8.55+j*.76)):
            g.trace(q,c,2.8,.86,True)
            g.pin(d.cam.project(p),c,5)
        g.meter(94+267*j,984,name,dms(d.angles[j]),c)
    g.label(d.pivot,1260,239,'Jaw servo',AU,28)
    g.pin(d.pivot,AU)
    g.label(d.rock+V(-16,29),1793,757,'Rocker',CY,28)
    g.meter(1081,984,'Opening',dms(d.jaw),AU)
    g.txt(1857,984,'The rocker pivots the lower beak',26,DIM,False,'right')

def gaze_graph(g,t,d):
    g.title(3,'Two-axis gaze','CAMERA GIMBAL')
    g.brand()
    g.lens('Eye movement')
    a,b,c,f,_,_=d.pts
    g.label(a,76,803,'Pan servo',AU,28,'left')
    g.label(b,97,385,'Tilt servo',CY,28,'left')
    with g.level(smooth(11,48,d.delta)):
        g.trace([c,f],DIM,1.7,.74,True)
        g.label(c,411,262,'Camera',CY,27)
        g.label(f+V(-12,85),886,863,'One-piece sclera',W,27)
    g.meter(182,972,'Pan',dms(d.yaw),AU)
    g.meter(617,972,'Tilt',dms(d.pitch),CY)

def blink_graph(g,t,d):
    g.title(4,'Four-bar linkage','EYELID LINKAGE')
    g.brand()
    g.lens('Eyelid motion')
    for j,((o,m,p,q),angle,motor) in enumerate(d.forks):
        with g.level(pulse(t,15.19,15.58,18.21,18.49)):
            for a,b,c in [(o,q,CY),(m,p,HOT),(p,q,AU)]:
                g.trace([a,b],c,3.1,.93)
            for a,c in [(o,CY),(m,HOT),(p,AU),(q,CY)]:g.pin(a,c)
        g.meter(210+435*j,980,['Upper lid','Lower lid'][j],dms(angle),[AU,CY][j])
    (o,m,p,q),_,_=d.forks[0]
    with g.level(pulse(t,15.13,15.52,18.24,18.53)):
        g.label((m+p)/2,93,376,'Crank',HOT,27,'left')
        g.label((p+q)/2,93,241,'Link',AU,27,'left')
        g.label(o*.61+q*.39,93,495,'Rocker fork',CY,27,'left')
        g.label(o,93,618,'Lid pivot',CY,27,'left')

def rack_graph(g,t,d):
    g.title(5,'Eye contour drive','RACK  /  U4')
    g.brand()
    g.lens('28-tooth pinion and curved rack')
    pad,rack,motor,gear=d.pts
    g.label(pad,185,757,'Anchor pad',HOT,28)
    g.label(d.band,524,206,'Metal strip',W,28)
    g.label(motor,806,787,'Servo',AU,28)
    g.label(rack,871,249,'Curved rack',CY,28)
    g.trace(d.line,W,3.2,.85)
    g.pin(d.line[1],W,5)
    g.dot(d.contact,27,INK,5,.62)
    g.dot(d.contact,27,W,2.2,.92)
    g.meter(87,957,'Pinion',dms(d.drive),AU)
    g.meter(464,957,'Rack',dms(d.output),CY)
    g.txt(1036,957,'7.5 : 1',37,W,True,'right',NUM)
    g.txt(884,956,'Ratio',27,DIM,False,'right')

def skin_graph(g,t,d):
    g.title(6,'Flexible eye skin','EXPRESSION DRIVE')
    g.brand()
    g.line([(807,180),(807,907)],DIM,1,.24)
    wide=1.-smooth(24.55,24.92,t)*smooth(30.18,29.79,t)
    with g.level(wide):
        for j,c in enumerate((AU,CY)):
            for p in d.anchors[6*j:6*j+6]:
                if 10<p[0]<800 and 187<p[1]<906:g.pin(p,c,5.7)
        g.dot((104,973),7,AU)
        g.txt(128,973,'6 upper anchors',28,W,True)
        g.dot((429,973),7,CY)
        g.txt(452,973,'6 lower anchors',28,W,True)
    with g.level(pulse(t,24.74,25.12,25.88,26.36)):
        center=(d.gears[0][1][0]+d.gears[1][1][0])/2
        radius=d.cam.scale*38.5
        g.dot(center,radius,INK,5,.54)
        g.dot(center,radius,AU,2.6,.94)
        g.txt(408,973,'Lower drives   /   D3 + D4',29,AU,True,'mid',LAT)
    with g.level(smooth(.53,.96,d.focus)):
        for k,(label,pts,pinion,rack) in enumerate(d.gears):
            c=(CY,SKY)[k]
            o,tip=pts
            g.trace(pts,W,3.,.95)
            g.pin(tip,W,5.)
            g.label(o,119 if not k else 677,465 if not k else 236,label,c,29)
            x=91+356*k
            g.dot((x,930),7,c)
            g.txt(x+18,930,label+' pinion',26,W,True)
            g.txt(x+294,931,dms(pinion),31,AU,True,'right',NUM)
            g.txt(x+18,979,'Rack',26,DIM,True)
            g.txt(x+294,980,dms(rack),31,c,True,'right',NUM)
    for pad in (4,14):
        g.p.setPen(QPen(color('#657c92',.87 if pad==4 else .43),1.6 if pad==4 else 1.))
        g.p.setBrush(Qt.NoBrush)
        g.p.drawEllipse(QPointF(1360,537),500+pad,320+pad)
    for i in range(4):
        a=i*pi/2
        g.line([V(1360+514*cos(a),537+334*sin(a)),V(1360+527*cos(a),537+347*sin(a))],AU,2.5)
    for i,(label,w) in enumerate(zip(INSPECTOR,d.weights)):
        x=1114+i*246
        g.txt(x,949,label,31,DIM,True,'mid',LAT)
        if w>.001:
            with g.level(w):
                g.txt(x,949,label,31,AU,True,'mid',LAT)
                g.box(x-42*w,985,84*w,4.5,AU,2)

class Film:
    def __init__(self,w=1920,ss=2,taps=24):
        self.e=Engine(w,ss,taps)
        self.checks=[]
    def compose(self,idx,t):
        e=self.e
        raw,coords=SHOTS[idx](e,t)
        self.checks.append((t,idx,e.err,float(np.max(np.abs(e.skin.state['anchor_error_mm'])))))
        im=QImage(raw,e.width,e.height,e.width*4,QImage.Format_RGBA8888)
        g=Plate(im)
        try:
            if idx==6:hero(g,t-EXTRA,True)
            else:
                with g.level(smooth(CUTS[idx]-.06,CUTS[idx]+.25,t)*(1-smooth(CUTS[idx+1]-.22,CUTS[idx+1]+.06,t)) if idx else 1):
                    (exploded,neck_graph,gaze_graph,blink_graph,rack_graph,skin_graph)[idx](g,t,coords)
        finally:g.p.end()
        im._dataref=raw
        return im
    def frame(self,t):
        j=min(len(SHOTS)-1,np.searchsorted(CUTS,t,side='right')-1)
        for k,tc in enumerate(CUTS[1:-1]):
            w=.135 if k in (0,1,3,5) else .105
            if abs(t-tc)<w:
                pic=self.compose(k,t)
                add=self.compose(k+1,t)
                p=QPainter(pic)
                p.setOpacity(smooth(tc-w,tc+w,t))
                p.drawImage(0,0,add)
                p.end()
                return pic
        return self.compose(j,t)

if __name__=='__main__':
    app=init()
    out=HERE/'proof'
    out.mkdir(exist_ok=True)
    F=Film(1280,2,24)
    print('display font:',QFontDatabase.hasFamily(BRAND))
    for t in map(float,sys.argv[1:] or [.62,2.53,3.6,4.55,5.8,6.92,7.93,8.86,10.17,12.42,13.24,14.14,15.42,16.88,19.36,21.,23.9,24.43,25.6,26.8,27.93,28.78,29.48,30.1,31.3,32.8]):
        F.frame(t).save(str(out/f'{t:05.2f}.jpg'),'JPG',95)
