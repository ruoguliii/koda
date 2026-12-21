"""Koda FK. Angles at the command line are degrees. No time integration."""
import argparse
from pathlib import Path
import numpy as np
import mujoco as mj
from check_motion import solve, table
ROOT=Path(__file__).resolve().parents[1]
JOINTS=table('joints',ROOT/'checks')
INPUT=[r['name'] for r in JOINTS if r['role']=='input']
FOLLOW=[r['name'] for r in JOINTS if r['role']!='input']

def set_pose(m,d,angles_deg,initial='home'):
    """Set a new pose and solve passive coordinates. Angles are absolute offsets from CAD home."""
    mj.mj_resetDataKeyframe(m,d,m.key(initial).id)
    for n,value in angles_deg.items():
        if n not in INPUT or not np.isfinite(value):raise ValueError(f'Invalid input: {n}')
        if n=='jaw' and not 0<=value<=15:raise ValueError('jaw must be between 0 and 15 degrees')
        d.joint(n).qpos[0]=np.deg2rad(value)
    ids=[m.joint(n).id for n in FOLLOW]
    _,err,ranks=solve(m,d,m.jnt_qposadr[ids],m.jnt_dofadr[ids])
    if not np.isfinite(err) or err>1e-8 or ranks!=[32,32]:
        raise ValueError('Could not close the mechanism at this pose. Try a smaller angle.')
    return d

def render(m,d,filename,cam='overview',width=1200,height=1200):
    from PIL import Image
    from skin_view import EyeSurface
    surface=EyeSurface(m)
    surface.apply(d)
    with mj.Renderer(m,height=height,width=width,max_geom=2000) as rnd:
        rnd.update_scene(d,camera=cam)
        Image.fromarray(rnd.render()).save(filename)
    # Restore the model for subsequent calls at other poses.
    for verts,normals,_,_,v0,n0 in surface.geometry.values():
        verts[:],normals[:]=v0,n0

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('angles',nargs='*',metavar='joint=degrees')
    parser.add_argument('--key',choices=['home','inspection'],default='home')
    parser.add_argument('--camera',choices=['overview','front','side','face'],default='overview')
    parser.add_argument('--png',type=Path)
    parser.add_argument('--list',action='store_true')
    opt=parser.parse_args()
    if opt.list:
        print('\n'.join(INPUT))
        return
    m=mj.MjModel.from_xml_path(str(ROOT/'Koda.xml'))
    d=mj.MjData(m)
    angles={k:float(x) for k,x in (s.split('=',1) for s in opt.angles)}
    set_pose(m,d,angles,opt.key)
    if opt.png:
        render(m,d,opt.png,opt.camera)
        print(opt.png.resolve())
    else:
        from native_koda import run
        run(m,d)
if __name__=='__main__':main()

