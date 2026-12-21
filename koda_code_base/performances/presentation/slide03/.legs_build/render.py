import sys,types
from pathlib import Path
import numpy as np
import mujoco as mj
HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE.parents[2]/'head_film'))
# Only the mechanical base is rendered. No eyelid animation or Qt application.
sys.modules['blink_motion']=types.SimpleNamespace(CLOSED={})
import gpu
from gpu import Cam,rot,mat
gpu.LIGHT=gpu.LIGHT.replace('color=vec4(backdrop(uv),1.)','color=vec4(0.)')
gpu.LIGHT=gpu.LIGHT.replace('.79*sat(dot(n,L))','.65*sat(dot(n,L))').replace('vec3(.135,.165,.202)','vec3(.12,.128,.16)').replace('vec3(.52,.55,.60)','vec3(.58,.57,.62)').replace('pow(occ,1.22)','pow(occ,1.36)').replace('1.12*spec','1.4*spec').replace('vec3 outc=pow','if(c.r>0.95&&c.b<.7){lit.r*=1.09;lit.g*=.97;lit.b*=.91;}vec3 outc=pow')
gpu.FINAL="""#version 430
in vec2 uv;
uniform sampler2D rgb;
uniform int n;
layout(location=0) out vec4 color;
void main(){
  vec4 c=vec4(0.);
  ivec2 p=ivec2(gl_FragCoord.xy);
  p.y=textureSize(rgb,0).y/n-1-p.y;
  for(int a=0;a<n;a++)for(int b=0;b<n;b++)
    c+=texelFetch(rgb,p*n+ivec2(a,b),0);
  color=vec4(c.rgb/max(c.a,1.),c.a/float(n*n));
}"""
final='final' in sys.argv
e=gpu.Engine(2560 if final else 1280,3 if final else 2,112 if final else 40)
m,d=e.m,e.d
idx=[a for a in e.parts if a.group=='base']
for a in idx:
    e.colors[a.i]=mat('ffd780',.025) if 'foot' in a.mesh.lower() else mat('363539',.20) if a.piece=='case' else mat('b4afbc',.62) if a.piece=='out' else mat('dfd9e7',.45)
e.light['gain'].value=1.07
def pose(q):
    d.qpos[:10]=np.deg2rad(q)
    mj.mj_forward(m,d)
def vertices(a):
    k=a.k;i=a.i
    v=m.mesh_vert[m.mesh_vertadr[k]:m.mesh_vertadr[k]+m.mesh_vertnum[k]]
    return (v@d.geom_xmat[i].reshape(3,3).T+d.geom_xpos[i])*1000
poses=[
 [13,0,11,-18,7, -15,0,11,-18,7], 
 [-10,0,-43,67,-24, 10,0,-43,67,-24],
 [1,0,6,-12,6, -4,0,-69,74,-6],
]
cfg=[]
width=1224
for q in poses:
    pose(q)
    cam=Cam([0,0,136],rot(29,18),1,xy=(0,0),dist=2850)
    x,y=cam.project(np.vstack([vertices(a) for a in idx])).T
    cfg.append((cam,(x.min()+x.max())/2,y.max(),np.ptp(x),np.ptp(y)))
    print("w/h",np.round([np.ptp(x),np.ptp(y)],2),"sole Z", [round(vertices(a)[:,2].min(),2) for a in idx if 'foot' in a.mesh.lower()])
s=min((width-50)/max(k[3] for k in cfg),1010/max(k[4] for k in cfg))
for i,(cam,xmid,ymax,*_) in enumerate(cfg):
    pose(poses[i])
    cam.scale=s
    cam.xy=np.array([960-xmid*s,1045-ymax*s])
    e.begin();e.draw(cam,lambda a:a.group=='base');e.shade(e.passes)
    w=round(width*e.width/1920)
    buf=e.passes[-1][0].read(viewport=((e.width-w)//2,0,w,e.height),components=4,alignment=1)
    (HERE/f'{i}.rgba').write_bytes(buf)
print(w,e.height,s)

