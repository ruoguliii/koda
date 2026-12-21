"""Signed sclera-to-lid support envelope margins in mm, evaluated after mj_forward.

The Koda V10 frame is spanned by the upper hinge X and gaze yaw Z.
In that frame the lid hinge is exactly X, so the saddle fork and posts
stay in an X strip, above their first angular contact plane. Bounds are
rounded OUTWARD from the A and B CAD triangle bands at R98.595–100.105.
The smooth leaf lies outside that band. This is a conservative proximity
warning for the fork and posts, not a signed penetration depth.
"""
from functools import lru_cache
import math

import numpy as np

# lower envelope angles, X half-widths and 0.30 mm inspection allowance
_BOUNDS = (("Upper", 71.86, 40.60, 1), ("Lower", 56.49, 36.00, -1))
_ALLOWANCE = 0.30


@lru_cache(maxsize=3)
def _layout(model):
    eyes = []
    for eye, prefix in (("A", "p158_"), ("B", "p184_")):
        parent = model.body(eye + "_Gaze_Pitch").id
        ids = [
            g
            for g in np.flatnonzero(model.geom_bodyid == parent)
            if model.geom_dataid[g] >= 0
            and model.mesh(model.geom_dataid[g]).name.startswith(prefix)
        ]
        if len(ids) != 1:
            raise ValueError(f"{eye} sclera mesh {prefix} missing or duplicated")
        geom = int(ids[0])
        mesh = int(model.geom_dataid[geom])
        off = model.mesh_vertadr[mesh]
        points = (
            np.asarray(model.mesh_vert[off : off + model.mesh_vertnum[mesh]], dtype=np.float64)
            * 1000.0
        )
        x = model.joint(eye + "_Blink_Upper").axis.copy()
        z = model.joint(eye + "_Gaze_Yaw").axis
        y = np.cross(z, x)
        if abs(x @ z) > 1.0e-5:
            raise ValueError("Unexpected Koda blink/gaze basis")
        lids = []
        for label, degrees, width, sign in _BOUNDS:
            a = math.radians(degrees)
            normal = -math.sin(a) * y - sign * math.cos(a) * z
            lid = model.body(eye + "_Blink_" + label).id
            lids.append((eye + "_" + label, lid, normal, width))
        eyes.append((geom, points, x, lids))
    return eyes


def _separation(h, x, half_width):
    """Half-space certificate over the entire shell, including triangle interiors.

    The forbidden prism obeys h <= 0 and abs(x) <= half_width. A positive
    linear combination of those inequalities still bounds the prism. Seek
    the best separating plane near a side corner by intersecting supports.
    Each iterate is independently conservative, even if we stop early.
    """
    i = int(h.argmin())
    best = float(h[i])
    if abs(x[i]) > half_width and best < 2.0:
        side = x - half_width if x[i] > 0 else -x - half_width
        j = int(side.argmin())
        if side[j] >= 0:
            return max(best, float(side[j]))
        for _ in range(8):
            slope = (h[j] - h[i]) / (side[i] - side[j])
            support = h + max(slope, 0.0) * side
            k = int(support.argmin())
            best = max(best, float(support[k]) / math.hypot(1.0, slope))
            if k == i or k == j or best >= 2.0:
                break
            if side[k] > 0:
                i = k
            else:
                j = k
    return best


def check_lids(d):
    """Return A_Upper, A_Lower, B_Upper, B_Lower guard margins in mm.

    Zero or negative means a collision risk including a 0.30 mm allowance.
    Positive values are margins to the hinge support envelope, not distances
    to the smooth eyelid skin. Uses the actual solved pose, independent of
    head attitude. Does not clamp inputs, move the gaze or mutate the model.
    """
    out = {}
    for geom, points, axis, lids in _layout(d.model):
        # Both lid bodies rotate around the same axis through the same pivot.
        frame = np.empty((3, 3))
        pivot = lids[0][1]
        frame[:, 0] = d.xmat[pivot].reshape(3, 3) @ axis
        for col, (_, lid, normal, _) in enumerate(lids, 1):
            frame[:, col] = d.xmat[lid].reshape(3, 3) @ normal
        coords = points @ (d.geom_xmat[geom].reshape(3, 3).T @ frame)
        coords += ((d.geom_xpos[geom] - d.xpos[pivot]) * 1000.0) @ frame
        x, upper, lower = coords.T
        for (key, _, _, width), h in zip(lids, (upper, lower)):
            out[key] = _separation(h, x, width) - _ALLOWANCE
    return out
