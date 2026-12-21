"""Fast inspection of the two single-piece G10 rims after mj_forward.

All geometry below is in mm. This is a conservative visual warning near
contact, not a solver constraint or a physical collision response. The
central camera mounts are outside the possible overlap zone of these eyes.
"""
import csv
from functools import lru_cache
from pathlib import Path

import mujoco as mj
import numpy as np

_ROOT = Path(__file__).resolve().parents[1]
_INNER, _OUTER = 99.10, 99.60
_MID = (_INNER + _OUTER) / 2
_ANGLES = np.deg2rad(np.arange(360))
_CIRCLE = np.column_stack((np.cos(_ANGLES), np.sin(_ANGLES)))
_FINE = np.deg2rad(np.linspace(-.5, .5, 11))
_RADII = np.linspace(_INNER, _OUTER, 5)


@lru_cache(maxsize=3)
def _layout(model):
    table = np.loadtxt(_ROOT / "cad/sclera/outline.tsv", skiprows=1, encoding="utf-8-sig")
    phi, rho = table[:, 0], table[:, 2]
    if (not np.array_equal(phi, np.arange(360)) or rho.min() < 57 or
            rho.max() > 79 or np.abs(np.diff(np.r_[rho, rho[0]])).max() > .48):
        raise ValueError("Unexpected G10 radial profile")
    with (_ROOT / "checks/assets.tsv").open(encoding="utf-8-sig") as f:
        centers = {r["asset"]: np.fromstring(r["center_m"], sep=" ")
                   for r in csv.DictReader(f, delimiter="\t")}
    eyes = []
    for prefix in ("p158_", "p184_"):
        key, = [k for k in centers if k.startswith(prefix)]
        i = model.mesh(key).id
        g, = np.flatnonzero(model.geom_dataid == i)
        # Undo both MuJoCo's principal axes and build.py's STL centering.
        rot = np.empty(9)
        mj.mju_quat2Mat(rot, model.mesh_quat[i])
        eyes.append((g, rot.reshape(3, 3).T, centers[key] + model.mesh_pos[i]))
    return eyes, np.r_[phi, 360.], np.r_[rho, rho[0]]


def pair_risk(d) -> bool:
    """Flag possible G10-to-G10 contact without changing angles or meshes."""
    eyes, phi, rho = _layout(d.model)

    def frame(g, inverse, shift):
        rot = d.geom_xmat[g].reshape(3, 3) @ inverse
        return rot, (d.geom_xpos[g] - rot @ shift) * 1000.

    (a, ca), (b, cb) = (frame(*eye) for eye in eyes)
    ab = cb - ca
    dist = np.linalg.norm(ab)
    if not 88. < dist < 91.:
        raise ValueError("Unexpected G10 sphere spacing. Call mj_forward first.")
    axis = ab / dist
    # Follow the head, not the world axes. The two caps point along local -Y.
    front = -(a[:, 1] + b[:, 1])
    up = np.cross(axis, front)
    up /= np.linalg.norm(up)
    basis = np.stack((np.cross(up, axis), up))

    def excess(points):
        # points are relative to ca. Both trims are extruded parallel to Y.
        def outside(q, sign):
            x, y, z = q.T
            az = np.rad2deg(np.arctan2(z, sign * x)) % 360.
            return np.maximum(y, np.hypot(x, z) - np.interp(az, phi, rho))
        return np.maximum(outside(points @ a, 1), outside((points - ab) @ b, -1))

    # Equal mid-radius spheres intersect in a circle. Any common point of
    # the 0.5 mm walls is within ~1 mm of a 1 degree sample. The CAD rim
    # slope is <28 mm/rad at radius >=57 mm, so keep a 1.3 mm guard.
    mid = ab / 2 + np.sqrt(_MID**2 - (dist / 2)**2) * (_CIRCLE @ basis)
    test = excess(mid)
    if test.min() > 1.3:
        return False
    if test.min() <= 0:
        return True

    # Refine near the rim only. Different layer radii shift the intersection
    # off the midplane. A 0.22 mm guard covers the remaining sampling error.
    t = (_ANGLES[test <= 1.3, None] + _FINE).ravel()
    radial = np.column_stack((np.cos(t), np.sin(t))) @ basis
    h = (dist**2 + _RADII[:, None]**2 - _RADII**2) / (2 * dist)
    r = np.sqrt(_RADII[:, None]**2 - h**2)
    pts = h.reshape(-1, 1, 1) * axis + r.reshape(-1, 1, 1) * radial
    return bool(excess(pts.reshape(-1, 3)).min() <= .22)
