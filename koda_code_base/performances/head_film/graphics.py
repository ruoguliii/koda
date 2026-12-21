"""Screen-space typography, labels and reconstructed kinematic traces."""
from scenes import *
import hashlib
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

@lru_cache(None)
def title_logo(pixels):
    image=QImage(str(HERE/'KODA_Duck_Logo.png'))
    if image.isNull() or image.width()!=image.height():
        raise ValueError('Missing or invalid square KODA logo')
    return image.scaled(pixels,pixels,Qt.KeepAspectRatio,Qt.SmoothTransformation)

def title_mark(g,x,cy):
    # Use the visible letter contours for alignment, independent of font bearings.
    side=128
    rect=QRectF(x,cy-side/2,side,side)
    p=g.p
    p.save()
    mask=QPainterPath()
    mask.addRoundedRect(rect,26,26)
    p.setClipPath(mask,Qt.IntersectClip)
    p.setRenderHint(QPainter.SmoothPixmapTransform)
    p.drawImage(rect,title_logo(round(side*p.worldTransform().m11())))
    p.restore()
    letters=QPainterPath()
    letters.addText(QPointF(0,0),typeface(BRAND,148,False,3),'KODA')
    ink=letters.boundingRect()
    letters.translate(rect.right()+25-ink.left(),cy-ink.center().y())
    p.fillPath(letters,color(AU))

def hero(g,t,final=False):
    on=smooth(27.16,27.97,t) if final else 1.-smooth(1.45,2.08,t)
    dt=(t-27.21) if final else t+.09
    if on<=0:return
    with g.level(on):
        x=150
        a=smooth(-.1,.47,dt)
        with g.level(a):
            title_mark(g,x,445+31*(1-a))
        b=smooth(.1,.59,dt)
        with g.level(b):
            g.txt(x-(2 if final else 5),599+20*(1-b),'Head mechanisms' if not final else 'Coordinated motion',61 if not final else 55,W,True,space=0)
            g.txt(x-2,684+15*(1-b),'EXPLODED VIEW   /   MOTION STUDY' if not final else '32 eye axes     /     1 jaw axis     /     3 neck axes',23 if not final else 26,DIM,not final,font=LAT,space=2 if not final else 0)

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

def callout(g,p,x,y,code,c):
    end=V(x,y)
    g.trace([p,end],c,2.2)
    g.pin(p,c,7.4)
    g.box(x-33,y-22,66,44,INK,12,.97)
    g.txt(x,y,code,27,c,True,'mid',NUM)

def skin_graph(g,t,d):
    g.brand()
    g.line([(807,180),(807,907)],DIM,1,.24)
    front=1.-smooth(29.,29.46,t)
    side=smooth(29.59,30.27,t)
    with g.level(front):g.title(6,'Skin anchors','FRONT VIEW')
    with g.level(side):g.title(6,'Gear transmission','SIDE VIEW')
    with g.level(1-front-side):g.title(6,'Eye module','CUTAWAY')
    # The same channels are tagged in the face and both mechanism views.
    u=d.phase
    level=1.-pulse(u,2.37,2.65,2.73,3.01)
    selected=(2,3) if d.lower else (0,1)
    visible=pulse(u,0.,.21,5.37,SPAN)
    with g.level(front):
        for j,pt in enumerate(d.anchors):
            g.pin(pt,'#e0e9ef',4.35)
    for col,idx in enumerate(selected):
        code,a,_,_,_,_,c=CHANNELS[idx]
        _,pts,pinion,rack=d.gears[idx]
        with g.level(level*visible):
            x,y=((1513,332),(1709,348),(1575,730),(1718,705))[idx]
            callout(g,d.face[a],x,y,code,c)
            if not d.side:
                x,y=((212,232),(675,264),(295,843),(512,843))[idx]
                callout(g,d.anchors[a],x,y,code,c)
            x=91+356*col
            g.dot((x,933),7,c)
            g.txt(x+18,932,code+' pinion',26,W,True)
            g.txt(x+294,933,dms(pinion),31,AU,True,'right',NUM)
            g.txt(x+18,981,'Rack',26,DIM,True)
            g.txt(x+294,982,dms(rack),31,c,True,'right',NUM)
        if d.side:
            with g.level(smooth(.30,.90,d.focus)*level*visible):
                g.trace(pts,W,3.,.95)
                g.pin(pts[1],W,5.)
                x,y=((128,314),(666,643),(124,461),(677,236))[idx]
                callout(g,pts[0],x,y,code,c)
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
    def __init__(self,w=1920,ss=2,taps=24,verify_pairs=False):
        self.e=Engine(w,ss,taps)
        self.checks=[]
        self.closing_warnings=[]
        self.verify_pairs=verify_pairs
        self.front_panels={}
        self.matched=0

    def check_panel(self,im,t):
        # Compare the raw reference face and labels before dissolves and encoding.
        dt=t-(SIDE if t>=SIDE else FRONT)
        i=round(dt*60)
        if not 0<=i<round(SPAN*60):return
        panel=np.frombuffer(im.constBits(),dtype=np.uint8).reshape(im.height(),im.width(),4)
        checksum=hashlib.sha256(panel[:,round(im.width()*832/1920):].tobytes()).digest()
        if t<SIDE:self.front_panels[i]=checksum
        elif self.front_panels[i]==checksum:self.matched+=1
    def verify_panels(self):
        if self.verify_pairs:
            print(self.matched,'of',len(self.front_panels),'identical front and side reference panels')
            assert self.matched==len(self.front_panels)==round(SPAN*60)

    def compose(self,idx,t):
        e=self.e
        raw,coords=SHOTS[idx](e,t)
        if idx==6 and t>=37.9:
            if t>=38.29 and any(abs(e.angle(j)-v)>1e-6 for j,v in PLEADING.items()):
                raise ValueError('Closing pose does not match the Inspector')
            if e.risk:self.closing_warnings.append(round(t,6))
        self.checks.append((t,idx,e.err,float(np.max(np.abs(e.skin.state['anchor_error_mm'])))))
        im=QImage(raw,e.width,e.height,e.width*4,QImage.Format_RGBA8888)
        g=Plate(im)
        try:
            if idx==6:hero(g,t-EXTRA,True)
            else:
                with g.level(smooth(CUTS[idx]-.06,CUTS[idx]+.25,t)*(1-smooth(CUTS[idx+1]-.22,CUTS[idx+1]+.06,t)) if idx not in (0,5) else 1):
                    (exploded,neck_graph,gaze_graph,blink_graph,rack_graph,skin_graph)[idx](g,t,coords)
        finally:g.p.end()
        if idx==5 and self.verify_pairs:self.check_panel(im,t)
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
    for t in map(float,sys.argv[1:] or [.62,2.53,3.6,4.55,5.8,6.92,7.93,8.86,10.17,12.42,13.24,14.14,15.42,16.88,19.36,21.,24.48,25.70,28.03,29.58,31.48,32.70,33.09,35.03,38.48]):
        F.frame(t).save(str(out/f'{t:05.2f}.jpg'),'JPG',95)
