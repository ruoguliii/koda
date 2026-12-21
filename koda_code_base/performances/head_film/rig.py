from pathlib import Path
import sys, os, math, csv, json, time
HERE=Path(__file__).resolve().parent
BASE=HERE.parents[1]
sys.path[:0]=[str(HERE/'_vendor'),str(BASE/'tools')]
import numpy as np
import mujoco as mj
from slider_kin import set_angles, LIMITS
from skin_view import EyeSurface
V=lambda *args: np.array(args,dtype=float)
def norm(x):return x/np.linalg.norm(x)
def load():
    m=mj.MjModel.from_xml_path(str(BASE/'Koda.xml'))
    d=mj.MjData(m)
    set_angles(m,d,{})
    return m,d

if __name__=='__main__':
    m,d=load()
    print(m.ngeom,m.nmesh,m.nmeshface, sum(m.mesh_facenum[m.geom_dataid]))
    with (HERE/'list.txt').open('w',encoding='utf8') as f:
        for i in sorted(range(m.ngeom),key=lambda i:m.geom(i).name):
            g=m.geom(i); name=g.name
            k=m.geom_dataid[i]; b=m.body(m.geom_bodyid[i]).name
            v=m.mesh_vert[m.mesh_vertadr[k]:m.mesh_vertadr[k]+m.mesh_vertnum[k]]
            pts=(v@d.geom_xmat[i].reshape(3,3).T+d.geom_xpos[i])*1000
            center=(pts.min(0)+pts.max(0))*.5
            extent=np.ptp(pts,axis=0)
            fmt=lambda a:','.join(str(round(y)) for y in a)
            print(name,m.mesh(k).name,b,fmt(center),fmt(extent),fmt(m.geom_rgba[i,:3]*255),file=f)
