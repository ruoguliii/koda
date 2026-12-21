"""Fit the A rim to expressive, smooth profiles with the inspector's actual membrane.
Run manually when revising the authored profiles. Produces candidate rack angles only.
"""
import json
from pathlib import Path

import mujoco as mj
import numpy as np
from scipy.ndimage import gaussian_filter1d
from scipy.optimize import least_squares

from pose_library import LIMITS
from skin_view import EyeSurface
from slider_kin import set_angles

ROOT = Path(__file__).resolve().parents[1]
# A mirrored rack convention. First 6 are upper, last 6 lower.
TARGETS = {
 '亮': [-4.5,0,-1.79,-1.88,0,5.8,6,1.7,1,-1,-1.8,-7],
 '圆': [-1.9,0,-.75,-.8,0,2.44,1.10,.3,.18,-.19,-.32,-1.26],
 '挑': [-10,-8.5,4.4,.35,-2.35,-.13,5,2.3,-.5,.5,-2.5,-5.8],
 '疑': [0,-10,14.6,16.6,15.4,6.8,5.6,10.8,-12.8,13.2,-11,-5.9],
 '瞪': [-15,-12.4,14,9,2,-2,4,6,-11,12,-13,-10],
 '哼': [-15,-12.4,15,10,3,-2,2,8,-13,13,-14,-11],
 '忍': [-3,-9,12,13,11,3,-1,8,-13,14,-10,1],
 '弧': [-12,-6,.3,.3,6,16,-3,4,-14,14,-4,2],
 '甜': [-14,-12,13,13,19,17,-5,3,-13,13,-1,3],
 '暖': [-6,-2,-.2,-.2,2,8,-.4,6,-12,12.4,-6.6,.5],
 '软': [6,-4,12,16,18,12,16,11,-8,7,-4,0],
 '困': [-4.7,-10.7,12.2,11.4,8.4,1.9,1,2.4,-3.7,4.9,-5.3,-7.4],
 '倦': [-3,-6.8,7.4,6.7,4.8,1,-.5,.36,-1.5,2.44,-2.7,-4.8],
}
axes = ['A_'+c+str(j) for c in 'UD' for j in range(1,7)]
lo, hi = np.array([LIMITS[a] for a in axes]).T


def fit():
    m = mj.MjModel.from_xml_path(str(ROOT/'Koda.xml'))
    d = mj.MjData(m)
    eye = EyeSurface(m).cloth.eyes[0]
    mesh = eye.membrane

    def run(q):
        set_angles(m, d, dict(zip(axes, q)))
        eye.update(d, None)
        return mesh.x[:56, [0,2]]

    def metric(p):
        vec = np.roll(p,-1,axis=0)-p
        length = np.linalg.norm(vec,axis=1)
        tan = vec/length[:,None]
        turn = np.roll(tan,1,axis=0)[:,0]*tan[:,1]-np.roll(tan,1,axis=0)[:,1]*tan[:,0]
        gap = p[1:28,1]-p[55:28:-1,1]
        strain = mesh._lengths(mesh.x)/mesh.length-1
        return turn, length, gap, strain

    home = run(np.zeros(12))
    _, l0, g0, _ = metric(home)
    result = {'静': [0.]*12}
    for name, raw in TARGETS.items():
        q = np.clip(raw, lo, hi)
        target = gaussian_filter1d(run(q), 1.05, axis=0, mode='wrap')
        # Soft shape constraints. Keep the two free margins separate, limit
        # abrupt changes of tangent and discourage concentrated edge stretch.
        def residual(x):
            p = run(x)
            turn, length, gap, strain = metric(p)
            smooth = turn - np.roll(turn,1)
            return np.concatenate([((p-target)*[.4,1]).ravel(), .26*(x-q),
                12*turn, 19*smooth, 155*np.maximum(0,abs(turn)-.30),
                18*np.minimum(0,length-.59*l0), 9*np.minimum(0,gap-np.minimum(.61*g0,13)),
                1.1*np.maximum(0,strain-1.3), 10*np.maximum(0,strain-1.86)])
        sol = least_squares(residual, q*.17, bounds=(lo, hi), ftol=.0004, max_nfev=20)
        best = sol.x.round(2)
        t, l, g, strain = metric(run(best))
        print(name, 'max turn %.1f, length %.2f, gap %.2f, center %.2f, strain %.2f' % (
            np.rad2deg(np.arcsin(abs(t).max())), l.min(), g.min(), g[13], strain.max()),flush=True)
        result[name] = best.tolist()
    return result


if __name__ == '__main__':
    print(json.dumps(fit(),ensure_ascii=False))
