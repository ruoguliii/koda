"""Check the moving G10 rim against the nominal open aperture on each side.

Angles in degrees, lengths in mm. The rim excludes the pupil and camera mount.
Each TSV row is yaw, pitch, old and new minimum projected radial coverage.
The JSON lists the worst rows. Coverage is distinct from mechanical clearance.
"""
import csv
import json
from pathlib import Path
import numpy as np
from scipy.spatial.transform import Rotation

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / 'checks'
CAD = ROOT / 'cad'
R = 99.6
RAD = np.deg2rad
DEG = np.rad2deg


def table(name):
    with (ROOT / name).open(encoding='utf-8-sig') as f:
        return list(csv.DictReader(f, delimiter='\t'))


def norm(a):
    return np.linalg.norm(a, axis=-1)


def sphere(x, z, r):
    return np.column_stack((x, -np.sqrt(r*r - x*x - z*z), z))


def intersection(p, v, r):
    """Near/front spherical intersection; v points from the shell to the viewer."""
    h = (p*v).sum(-1, keepdims=True)
    det = h*h + r*r - (p*p).sum(-1, keepdims=True)
    return p + v*(np.sqrt(np.maximum(det, 0)) - h)


def cad_transform(row):
    t = np.fromstring(row['Transform'], sep=',')
    return t[:9].reshape(3, 3).T, t[9:12]*1000


def throat(n=1440):
    # Lid-A4D/Orbit/design/rimE.py; ignore wall shading at grazing angles.
    t = np.linspace(0, 2*np.pi, n, endpoint=False)
    return sphere(50.6*np.cos(t), 12.5+34.3*np.sin(t), 103.7)


class Eye:
    def __init__(self, side):
        self.side = side
        self.sign = 1 if side == 'A' else -1
        self.orbit, self.part = ('p069', 'p158') if side == 'A' else ('p182', 'p184')
        instances = table('cad/instances.tsv')
        rows = {row['Id']: row for row in instances}
        self.frame, self.origin = cad_transform(rows[self.orbit])
        sm, st = cad_transform(rows[self.part])
        self.C = self.frame.T @ sm
        self.offset = self.frame.T @ (st-self.origin)
        self.world_off = np.asarray(json.loads((CAD/'frame.json').read_text())['offset_m'])*1000
        axes = {k['name']: k for k in table('checks/joints.tsv')}
        self.anchor_delta_mm = {}
        for axis in ('Yaw', 'Pitch'):
            t = axes[side+'_Gaze_'+axis]
            direction = np.fromstring(t['axis_world'], sep=' ')[[1, 2, 0]]
            anchor = (np.fromstring(t['anchor_world_m'], sep=' ')*1000-self.world_off)[[1, 2, 0]]
            # The exported axis and separately rebuilt CAD datum may differ by
            # a few tens of nanometres. Log this and reject offsets >= 0.1 um.
            self.anchor_delta_mm[axis] = norm(anchor-self.origin)
            if self.anchor_delta_mm[axis] >= .0001:
                raise ValueError(f'{side} {axis} CAD and MJCF eye datums differ by {self.anchor_delta_mm[axis]:.6g} mm')
            setattr(self, axis.lower(), self.frame.T @ direction)

    def rotation(self, yaw, pitch):
        return (Rotation.from_rotvec(RAD(yaw)*self.yaw).as_matrix() @
                Rotation.from_rotvec(RAD(pitch)*self.pitch).as_matrix())

    def invert(self, pts, v, yaw, pitch):
        m = self.rotation(yaw, pitch)
        return intersection(pts-m@self.offset, v, R) @ m @ self.C


def rim(which,sign):
    v=np.fromfile(which,'<f4').reshape(-1,3).astype(float)*1000
    outer=v[np.abs(norm(v)-R)<.0001]
    xz=outer[:,[0,2]]*[sign,1.]
    # Use silhouette section triangles at the outer radius, ignoring the central camera aperture.
    tri=v.reshape(-1,3,3)
    edge=tri[(np.max(np.abs(norm(tri)-R),axis=1)<.0001)]
    e=np.concatenate([edge[:,[0,1]],edge[:,[1,2]],edge[:,[2,0]]])
    vertices,ind=np.unique(e.reshape(-1,3),axis=0,return_inverse=True)
    keys,cnt=np.unique(np.sort(ind.reshape(-1,2),axis=1),axis=0,return_counts=True)
    border=vertices[np.unique(keys[cnt==1])]
    border=border[norm(border[:,[0,2]])>40][:,[0,2]]*[sign,1.]
    phi=np.arctan2(border[:,1],border[:,0])
    phi,rad=phi[np.argsort(phi)],norm(border)[np.argsort(phi)]
    print(which,len(border),DEG(np.diff(np.r_[phi,phi[0]+2*np.pi])).max(),xz.min(0),xz.max(0))
    # exact angular intersection with straight mesh chords
    def reach(a):
        i=np.searchsorted(phi,a)
        j=i%len(phi)
        p=phi[i-1]; q=phi[j]; u=rad[i-1]; v=rad[j]
        return u*v*np.sin(q-p)/(v*np.sin(q-a)+u*np.sin(a-p))
    return reach


def measure(side):
    e=Eye(side)
    part='p158' if side=='A' else 'p184'
    old=rim(CAD/'original'/f'{part}.bin',e.sign)
    new=rim(CAD/'tess'/f'{part}.bin',e.sign)
    pts=throat()
    a,b=Eye('A').frame,Eye('B').frame
    f=-(a[:,1]+b[:,1]);f/=norm(f)
    view=(a if side=='A' else b).T@f
    print('direction',view)
    out={}
    for name,d in [('socket',np.array([0.,-1.,0.])),('radial',pts/103.7),('head',view)]:
        records=[]
        for yaw in range(-15,16):
            for pitch in range(-15,16):
                hit=e.invert(pts,d,yaw,pitch)
                x,z=hit[:,0]*e.sign,hit[:,2]
                phi=np.arctan2(z,x)
                rho=np.hypot(x,z)
                records.append([yaw,pitch,(old(phi)-rho).min(),(new(phi)-rho).min()])
        r=np.array(records)
        out[name]=dict(min_original_xz_mm=r[r[:,2].argmin()].tolist(),min_new_xz_mm=r[r[:,3].argmin()].tolist(),failed_poses=int(np.sum(r[:,3]<0)),total_poses=len(r))
        print(side,name,out[name])
        np.savetxt(OUT/(side+'_'+name+'.tsv'),r,fmt='%.6f',delimiter='\t',header='yaw_deg\tpitch_deg\told_min_xz_mm\tnew_min_xz_mm',comments='')
    return out

if __name__ == '__main__':
    results = {side: measure(side) for side in 'AB'}
    (OUT/'sclera_coverage.json').write_text(json.dumps(results, indent=2)+'\n', encoding='utf8')
    if any(m['failed_poses'] for eye in results.values() for m in eye.values()):
        raise RuntimeError('Incomplete eye coverage')

