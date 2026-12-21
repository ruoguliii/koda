"""Apply a shared cloth state to the four render meshes in one MjModel."""
import json
from pathlib import Path
import numpy as np
if __package__:
    from .eye_cloth import EyeCloth, ClothMaterial
    from .eye_clearance import check_lids
    from .sclera_pair import pair_risk
else:
    from eye_cloth import EyeCloth, ClothMaterial
    from eye_clearance import check_lids
    from sclera_pair import pair_risk

MATERIAL = Path(__file__).resolve().parents[1] / 'cad' / 'cloth' / 'material.json'


class EyeSurface:
    """Create once per model. Call after mj_forward, then upload dirty mesh IDs.

    This only changes render meshes. No forces or reactions are injected into
    the CAD linkage and XML rest shapes remain unmodified.
    """
    def __init__(self,m,material=None):
        if material is None:
            material = ClothMaterial(**json.loads(MATERIAL.read_text(encoding="utf-8-sig")))
        self.model=m
        self.cloth=EyeCloth(m,material)
        self.geometry={}
        self.pending=set()
        for k in self.cloth.mesh_ids:
            def span(part):
                start=getattr(m,'mesh_'+part+'adr')[k]
                return slice(start,start+getattr(m,'mesh_'+part+'num')[k])
            v=m.mesh_vert[span('vert')]
            n=m.mesh_normal[span('normal')]
            f=span('face')
            self.geometry[k]=v,n,m.mesh_face[f],m.mesh_facenormal[f].ravel(),v.copy(),n.copy()
        self.risks=[]
        self.margins={}

    def apply(self,d,dt=None):
        for k,x in self.cloth.update(d,dt=dt).items():
            v,n,f,ni,home,oldnormals=self.geometry[k]
            if np.array_equal(v,x):
                continue
            if not np.isfinite(x).all():
                raise FloatingPointError('Non-finite surface')
            v[:]=x
            if np.array_equal(x,home):
                n[:]=oldnormals
            else:
                # Area-weighted normals, preserving split indices at CAD seams.
                a,b,c=v[f].transpose(1,0,2)
                face=np.cross(b-a,c-a)
                sums=np.stack([np.bincount(ni,weights=np.repeat(t,3),minlength=len(n))
                               for t in face.T],axis=1)
                mag=np.linalg.norm(sums,axis=1,keepdims=True)
                n[:]=np.divide(sums,mag,out=oldnormals.copy(),where=mag>1.e-14)
            self.pending.add(int(k))
        self.margins=check_lids(d)
        self.risks=[name for name,h in self.margins.items() if h<=0.]
        if pair_risk(d):
            self.risks.append('G10_pair')
        self.state=self.cloth.observation()
        self.valid=not self.risks and bool(np.all(self.state['valid']))
        return self.valid

    def upload(self,fn):
        # MuJoCo passive viewer updates take their own lock.
        for k in sorted(self.pending):
            fn(k)
        self.pending.clear()

    def reset(self,d):
        self.cloth.reset()
        self.apply(d)


def ramp(start, end, steps=30, hold=12):
    """One prescribed motion at fixed solver time. Wall clock depends on GPU."""
    for i in range(1,steps+hold+1):
        u=min(1.,i/steps)
        yield {name:(1-u)*start[name]+u*value for name,value in end.items()}

