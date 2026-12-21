"""Directed CAD shots, absolute time in seconds. Each shot returns tracked screen coordinates."""
from gpu import *
from types import SimpleNamespace
from expressions import load_clip, closing_pose

PLEADING=closing_pose()

EXTRA=9.8
CUTS=(0.,7.2,11.4,15.,19.,23.4,36.,38.8)
def ease(a,b,t):
    q=max(0.,min(1.,(t-a)/(b-a)))
    return q**3*(10+q*(6*q-15))

def keys(t,*kf):
    for (a,x),(b,y) in zip(kf,kf[1:]):
        if t<b:return x+(y-x)*smooth(a,b,t)
    return kf[-1][1]

def pulse(t,a,b,c,d):
    return smooth(a,b,t)*(1-smooth(c,d,t))

def check(e,angles):
    e.pose(angles)
    if e.err>1.e-8 or not e.skin.valid or e.risk:
        raise ValueError((angles,e.err,e.skin.valid,e.risk))

# Secondary display translations in the exploded plate. In the close-ups, only
# the camera and the white shell cutaway have an offset; linkages use CAD axes.
def spread():
    end=Cam((30,0,480),rot(46,17),1.195)
    shifts={
        'face':(233,399,949,519,2.56,4.55),
        'rear':(1668,531,1028,498,2.67,4.65),
        'crest':(1540,156,1116,271,2.64,4.21),
        'keeper':(1477,277,1073,342,2.89,4.52),
        'upper':(249,782,781,710,2.75,4.62),
        'hinge':(546,706,821,660,3.18,4.95),
        'lower':(553,905,805,745,2.65,4.88),
        'neck':(1312,786,1065,649,3.04,4.86),
        'spine':(1312,543,1055,509,3.55,5.32),
        'cowlU':(810,229,951,465,3.46,5.31),
        'cowlD':(894,819,936,584,3.59,5.33),
        'bridge':(810,512,966,531,3.48,5.41),
        'eyeB':(554,466,882,524,3.28,5.46),
        'eyeA':(1077,496,969,548,3.34,5.52),
        'base':(996,1500,996,940,2.74,3.95)}
    return {name:((end.x*(x-a)-end.y*(y-b))/end.scale,t0,t1)
            for name,(x,y,a,b,t0,t1) in shifts.items()}
SHIFTS=spread()

def full(e,t,end=False):
    if not end:
        blink=pulse(t,.78,.88,.95,1.105)
        yaw=keys(t,(0,-5),(.7,7),(1.2,7),(2.47,0))
        pitch=keys(t,(0,0),(.76,-3.8),(1.2,2.5),(2.45,0))
        jaw=keys(t,(0,0),(.63,7),(.9,2),(1.35,3),(2.32,0))
        pleading=0.
        st=t
        dolly=ease(.66,2.6,t)
        endcam=smooth(2.58,5.15,t)
        target=mix(mix(V(48,0,366),V(55,0,486),dolly),V(30,0,480),endcam)
        point=mix(V(1340,542),V(960,540),dolly)
        scale=1.244+.57*dolly-.619*smooth(2.55,4.28,t)
        view=rot(32-11*smooth(0,2.54,t)+25*endcam+2.25*smooth(5.15,7.5,t),9+8*endcam)
    else:
        st=5.54-3.05*smooth(26.15,27.79,t)
        dolly=ease(26.73,27.92,t)
        target=mix(V(30,0,480),V(60,0,487),dolly)
        point=mix(V(960,540),V(1260,542),dolly)
        scale=1.195+.682*dolly
        view=rot(46-26*dolly-4.5*smooth(27.75,29,t),17-6*dolly)
        blink=pulse(t,27.8,27.904,27.968,28.1)
        yaw=keys(t,(27.69,0),(28.29,10.5),(28.75,8.0))
        pitch=keys(t,(27.7,0),(28.05,4),(28.38,-4),(28.82,-2))
        jaw=keys(t,(27.9,0),(28.24,10.2),(28.65,4))
        pleading=smooth(28.1,28.49,t)
    vals={k:v*blink for k,v in CLOSED.items()}
    vals.update(neck_yaw=yaw,neck_pitch=pitch,jaw=jaw)
    if pleading:
        # Visual reproduction of the saved Inspector pose, after the blink.
        # Retain the screenshot's G10 rim warning in the render record.
        vals.update({k:v*pleading for k,v in PLEADING.items()})
        e.pose(vals)
        if (e.err>1.e-8 or not np.all(e.skin.state['valid']) or
                any(key!='G10_pair' for key in e.risk)):
            raise ValueError((vals,e.err,e.skin.state['valid'],e.risk))
    else:
        check(e,vals)
    for group,(offset,a,b) in SHIFTS.items():
        e.moves[[i.i for i in e.parts if i.group==group]]=offset*ease(a,b,st)
    cam=Cam(target,view,scale,point)
    info=SimpleNamespace(cam=cam,centers={g:cam.project(e.loc(n)) for g,n in {
        'front':100,'back':98,'crest':101,'upper':77,'lower':120,'neck':24,'spine':66,
        'cowl':408,'cowlD':271,'bridge':383,'left':450,'right':428,'hinge':75,'keeper':99}.items()})
    return e.render(cam),info

def neck(e,t):
    s=smooth(7,11.6,t)
    yaw=keys(t,(7.25,0),(7.98,12),(8.95,-12),(10.53,7),(11.6,0))
    roll=keys(t,(7.97,0),(8.72,6),(9.84,-6),(10.74,1),(11.5,0))
    pitch=keys(t,(8.23,0),(9.22,-7),(10.38,8),(11.47,0))
    jaw=keys(t,(7.32,0),(8.52,15),(8.96,15),(9.84,1),(10.54,12),(11.5,0))
    check(e,dict(neck_yaw=yaw,neck_roll=roll,neck_pitch=pitch))
    left=Cam((-75,0,378),rot(43+34*s,13),3.62,(473,534),(0,0,943,1080))
    data=SimpleNamespace(cam=left,angles=[yaw,roll,pitch],jaw=jaw,axes=[])
    for name,n in zip(['neck_yaw','neck_roll','neck_pitch'],[24,29,134]):
        p=e.joint(name);a=e.axis(name)
        data.axes.append((p,a,left.project(e.loc(n))))
    for a in e.parts:
        if a.n in (24,29,134) and a.piece=='case':
            e.colors[a.i]={24:GOLD,29:BLUE,134:TEAL}[a.n]
    e.begin()
    e.draw(left,lambda a:a.group=='neck')
    check(e,dict(jaw=jaw))
    right=Cam((243,0,375),rot(106-12*s,6-7*s),2.91,(1438,552),(946,0,974,1080))
    for a in e.parts:
        if a.n==118:e.colors[a.i]=GOLD
        if a.n in (75,77,73,74) or 119<=a.n<=133:e.colors[a.i]=(*a.color[:3],.256)
    right.clip=(V(150,9,400),V(.095,-1,0),.256)
    e.draw(right,lambda a:a.group in ('upper','lower','hinge'))
    data.right=right
    data.pivot=right.project(e.joint('jaw'))
    data.rock=right.project(e.loc(133))
    data.lower=right.project(e.loc(120))
    return e.end(),data

def eyevis(e,xy,scale,show=False):
    right=Cam((128,82,519),V(.834,.444,.328),scale*1.29,(1520,536),(1190,210,660,654))
    right.lens=True
    e.draw(right,lambda a:a.n in (100,251,272,164,165,450,549))
    return right
def gaze(e,t):
    s=smooth(11.23,15.2,t)
    yaw=keys(t,(11.53,0),(12.16,13),(13.18,-12),(13.83,-9),(14.86,0))
    pitch=keys(t,(11.62,0),(12.52,6),(13.41,-10),(14.28,9),(15.1,0))
    check(e,dict(A_Gaze_Yaw=yaw,A_Gaze_Pitch=pitch))
    left=Cam((111,72,507),rot(-60-42*s,8+8*s),4.2,(498,552),(0,0,1138,1080))
    delta=72*pulse(t,11.5,12.39,13.75,14.85)
    e.moves[e.ids[450]]=norm(e.loc(549)-e.joint('A_Gaze_Yaw'))*delta
    e.begin()
    e.draw(left,lambda a:a.body.startswith('A_Gaze') or a.n==482)
    data=SimpleNamespace(cam=left,yaw=yaw,pitch=pitch,
        pts=[left.project(e.loc(n)) for n in (482,471,549,450,504,503)],
        origin=left.project(e.joint('A_Gaze_Yaw')),delta=delta)
    e.moves[:]=0
    data.right=eyevis(e,(1535,542),4.15)
    return e.end(),data

def blink(e,t):
    s=smooth(14.87,19.2,t)
    q=pulse(t,15.47,16.74,17.08,18.25)+pulse(t,18.36,18.55,18.61,18.94)
    check(e,{k:q*v for k,v in CLOSED.items()})
    left=Cam((89,56,497),rot(-72-19*s,6-4*s),3.96,(571,541),(0,0,1138,1080))
    data=SimpleNamespace(cam=left,forks=[],q=q)
    for tag in ['Upper','Lower']:
        j='A_Blink_'+tag
        body=e.d.body(j)
        Q=1000*(body.xpos+body.xmat.reshape(3,3)@e.m.equality('closure_'+j).data[:3])
        points=left.project([e.joint(j),e.joint(j+'_crank'),e.joint(j+'_coupler'),Q])
        data.forks.append((points,e.angle(j),e.angle(j+'_crank')))
    e.begin()
    e.draw(left,lambda a:a.body.startswith(('A_Blink','A_Gaze')) or a.n in (482,493,497))
    data.right=eyevis(e,(1535,542),4.15)
    return e.end(),data

def rack(e,t):
    s=smooth(18.87,23.57,t)
    q=keys(t,(19.33,0),(20.98,16),(21.38,16),(23.23,0))
    check(e,{'A_U4':q})
    left=Cam((49,78,548),rot(132-28*s,19-15*s),5.55,(580,570),(0,0,1138,1080))
    center=V(9.14,63.45,552.96)
    axis=e.axis('A_U4_pinion')
    right=Cam((6.1,62.2,557.8),axis,17.7,(1515,531),(1190,210,660,654))
    right.lens=True
    r=norm(V(-.53935,-.25162,.80361))
    pa=e.angle('A_U4_pinion')
    witness=9.05*(r*cos(radians(pa))+np.cross(axis,r)*sin(radians(pa)))
    info=SimpleNamespace(cam=left,right=right,output=q,drive=pa,
        pts=left.project([e.loc(400),e.loc(401),e.loc(474)+V(3,4,-11),e.loc(244)]),
        contact=right.project(center+r*11.2),line=right.project([center,center+witness]))
    part=e.parts[e.ids[399][0]]
    m=e.m;k=part.k
    vertices=m.mesh_vert[m.mesh_vertadr[k]:m.mesh_vertadr[k]+m.mesh_vertnum[k]]
    # Witness on the metal strip, fixed in the strip's own coordinates.
    i=np.argmin(np.linalg.norm(vertices-V(-.00170562,.01627373,.00377807),axis=1))
    info.band=left.project(1000*(vertices[i]@e.d.geom_xmat[part.i].reshape(3,3).T+e.d.geom_xpos[part.i]))
    e.begin()
    for cam in [left,right]:
        e.draw(cam,lambda a:a.body.startswith('A_U4') or a.n==474)
    return e.end(),info

INSPECTOR=load_clip()
FRONT=23.4
SIDE=30.4
SPAN=5.6
EXPOSURES=((0.,.82,1.40,2.25),(1.40,2.25,3.13,4.36),(3.13,4.36,4.97,5.60))
# code, anchor index in the solver, pinion, rack, strip, fixed servo, highlight
CHANNELS=(('U2',1,242,395,393,472,'#ff8150'),('U6',5,246,407,405,476,'#c198ff'),
          ('D3',8,249,261,259,479,'#32d4bb'),('D4',9,239,264,262,480,'#60b3ff'))

def phase(t):
    # Round before evaluating the curve so the poses at corresponding
    # 60 Hz samples are bit-for-bit identical in the two views.
    return min(SPAN,max(0.,round(t-(SIDE if t>=SIDE else FRONT),8)))

def contour(t):
    u=phase(t)
    weights=[pulse(u,*interval) for interval in EXPOSURES]
    poses=list(INSPECTOR.values())
    values={k:sum(a*pose[k] for a,pose in zip(weights,poses)) for k in poses[0]}
    return values,weights

def textile(e,t):
    values,weights=contour(t)
    check(e,values)
    u=phase(t)
    # The front shot and its reference are locked. Orbit only after the
    # neutral pose, then travel from the upper pair to the lower pair
    # in the Curious hold, while all actuated body transforms stand still.
    swing=smooth(29.03,29.95,t)
    startZoom=ease(29.70,30.40,t)
    swap=smooth(2.25,3.13,u) if t>=SIDE else 0.
    lift=(1.-pulse(u,2.25,2.65,2.73,3.13)) if t>=SIDE else 1.
    zoom=startZoom*lift
    focus=smooth(.12,.94,zoom)
    detail=mix(V(13,63,552),V(22,54,415),swap)
    near=mix(V(124,80,515),V(64,70,492),smooth(29.,29.68,t))
    nearScale=4.81-1.48*smooth(29.,29.68,t)
    farScale=7.45+2.*swap
    scale=nearScale*(1-zoom)+farScale*zoom
    center=mix(near,detail,zoom*farScale/scale)
    view=rot(28.+68*swing+18*swap,19.-5*swing-4*swap)
    # Keep two independent views farther apart than the 44 px AO radius.
    left=Cam(center,view,scale,(407,540),(0,40,813,990))
    right=Cam((113,0,507),rot(0,12),3.27,(1360,540),(851,205,1020,667))
    right.oval=(1360,543,500,320)
    indicators=[]
    for code,anchor,n,rack,strip,servo,accent in CHANNELS:
        tag='A_'+code
        for geom in [rack,strip,strip+1]:
            e.colors[e.ids[geom][0]]=mat(accent,.37)
        c=e.loc(n)
        axis=e.axis(tag+'_pinion')
        pa=e.angle(tag+'_pinion')
        r=norm(np.cross(axis,V(0,0,1)))
        if axis[1]<0:r=-r
        witness=c+8.7*(r*cos(radians(pa))+np.cross(axis,r)*sin(radians(pa)))
        indicators.append((code,left.project([c,witness]),pa,e.angle(tag)))
    a=e.skin.state['anchors_world_m'][0]*1000
    data=SimpleNamespace(cam=left,right=right,weights=weights,gears=indicators,
                         focus=focus,anchors=left.project(a),face=right.project(a),
                         phase=u,swing=swing,side=t>=SIDE,lower=u>=2.69)
    exterior={251,272,450,164,165}
    isolate=swap>=.5
    pair=('A_D3','A_D4') if isolate else ('A_U2','A_U6')
    visible_motor=479 if isolate else 476
    raw=e.reveal(left,right,
        lambda a:a.n in exterior,
        lambda a:a.group=='eyeA' and a.n not in exterior and not (a.body=='neck_pitch' and ('M2x' in a.mesh or 'M3x' in a.mesh)),
        lambda a:a.group not in ('neck','base','crest','keeper'),
        lambda a:a.body.startswith(pair) or a.n==visible_motor,focus,
        1.-smooth(29.01,29.68,t))
    return raw,data

SHOTS=(full,neck,gaze,blink,rack,textile,lambda e,t:full(e,t-EXTRA,True))
if __name__=='__main__':
    from PIL import Image
    E=Engine(960,2,12)
    for j,t in enumerate([.4,5.7,8.8,13.21,16.12,20.98,25.42,28.6]):
        idx=np.searchsorted(CUTS,t,side='right')-1
        raw,info=SHOTS[idx](E,t)
        print(j, {k:np.round(p).astype(int) for k,p in info.centers.items()} if j==1 else getattr(info,'pts',''))
        Image.frombytes('RGBA',(E.width,E.height),bytes(raw)).save('check%d.png'%j)
