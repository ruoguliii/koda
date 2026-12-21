"""Koda sclera aperture design limits, mm and degrees, from CAD tessellation.

At each azimuth phi, limit the moving shell polar angle theta from local -Y.
Point = R * (side * cos(phi) sin(theta), -cos(theta), sin(phi) sin(theta))
where side = +1 for A or -1 for B. 0 temporal, 90 up, 180 nasal, 270 down.
We take the first crossing of any of the eyelid and mid-plane guards for
each sampled yaw/pitch. Open and blink limits assume independent gaze.
The final CAD and linked blink QA is in sclera_clearance_check.py.
"""
from pathlib import Path
import csv, json
import numpy as np
from scipy.spatial.transform import Rotation as Rot

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "checks"


def tab(n):
    with (ROOT / (n + ".tsv")).open(encoding="utf-8-sig") as stream:
        return list(csv.DictReader(stream, delimiter="\t"))


def pose(t):
    a = np.fromstring(t["Transform"], sep=",")
    return a[:9].reshape(3, 3), a[9:12] * 1000


inst = tab("cad/instances")


def mesh(id):
    return np.fromfile(ROOT / "cad/tess" / (id + ".bin"), "<f4").reshape(-1, 3).astype(float) * 1000


def norm(t):
    return np.linalg.norm(t, axis=-1)


def cone(t):
    return np.degrees(np.arctan2(norm(t[:, [0, 2]]), -t[:, 1]))


def az(t):
    return np.degrees(np.arctan2(t[:, 2], t[:, 0]))


C = np.eye(3)[[2, 0, 1]]
off = (
    np.asarray(json.loads((ROOT / "cad/frame.json").read_text(encoding="utf-8-sig"))["offset_m"])
    * 1000
)


def fetch(side, what):
    r = next(t for t in tab("checks/joints") if t["name"] == side + "_" + what)
    return C.T @ (np.fromstring(r["anchor_world_m"], sep=" ") * 1000 - off), C.T @ np.fromstring(
        r["axis_world"], sep=" "
    )


def matrix(axis, angles):
    return Rot.from_rotvec(np.deg2rad(angles)[:, None] * axis).as_matrix()


PHI = np.arange(360)


def roots(N, d, center, sign, phi=PHI):
    # Positive half-space excluded: n dot (P - pivot) + d >= 0.
    # P - pivot = R @ (r q - center), q = [cos phi sin theta, -cos theta, sin phi sin theta].
    # N are inverse-rotated normals, one per gaze state.
    N = N.reshape(-1, 3)
    a = N[:, 0, None] * np.cos(np.deg2rad(phi)) * sign + N[:, 2, None] * np.sin(np.deg2rad(phi))
    b = -N[:, 1, None]
    t0 = np.arctan2(b, a)
    assert np.all(b < 0.0)
    rhs = ((N @ center)[:, None] - d) / np.where(((N @ center)[:, None] - d) < 0, 99.1, 99.6)
    f = np.clip(rhs / np.hypot(a, b), -1, 1)
    first = np.degrees(np.arcsin(f) - t0)
    return np.minimum(55.0, first.min(0))


def band(t, lo, hi, eps=0.25):
    # A triangle of diameter d has squared radius >= min vertex norm² - d²/3.
    # Preserve triangles potentially intersecting a shell, then refine.
    out = []
    t = t.reshape(-1, 3, 3)
    while len(t):
        r = (t * t).sum(2)
        d = ((t - np.roll(t, 1, axis=1)) ** 2).sum(2).max(1)
        valid = (r.max(1) >= lo * lo) & (r.min(1) - d / 3 <= hi * hi)
        done = valid & (d < eps * eps)
        if done.any():
            out.append(t[done].reshape(-1, 3))
        t = t[valid & ~done]
        if not len(t):
            break
        a, b, c = t.transpose(1, 0, 2)
        ab, bc, ca = (a + b) / 2, (b + c) / 2, (c + a) / 2
        t = np.stack([a, ab, ca, b, ab, bc, c, bc, ca, ab, bc, ca], axis=1).reshape(-1, 3, 3)
    return np.concatenate(out) if out else np.empty((0, 3))


def setup(side):
    sign = 1 if side == "A" else -1
    sR, sp = pose(next(x for x in inst if x["Id"] == ("p158" if side == "A" else "p184")))
    pivot, yaw = fetch(side, "Gaze_Yaw")
    center = sR @ (pivot - sp)
    normal = sR @ (fetch("B" if side == "A" else "A", "Gaze_Yaw")[0] - pivot)
    dist = norm(normal)
    normal /= dist
    pitch = sR @ fetch(side, "Gaze_Pitch")[1]
    yaw = sR @ yaw
    yawM = matrix(yaw, np.arange(-15, 15.01, 1.0))
    pitM = matrix(pitch, np.arange(-15, 15.01, 1.0))
    M = (yawM[:, None] @ pitM).reshape(-1, 3, 3)
    septum = roots(normal @ M, -0.5 * dist + 0.35 + 0.02, center, sign)
    results = {"septum": septum}
    for label, sgn, ids, angle in [
        ("Upper", 1, ("p062", "p172") if side == "A" else ("p179", "p189"), 30),
        ("Lower", -1, ("p061", "p170") if side == "A" else ("p178", "p187"), 18),
    ]:
        axis = sR @ fetch(side, "Blink_" + label)[1]
        limits = []
        for id in ids:
            t = next(k for k in inst if k["Id"] == id)
            R, p = pose(t)
            Q = (mesh(id) @ R + (p - pivot)) @ sR.T
            X = band(Q, 99.1 - 0.205 - 0.3, 99.6 + 0.205 + 0.3)
            alpha = np.degrees(np.arctan2(X[:, 2] * sgn, -X[:, 1])).min()
            print(side, id, len(X), alpha, X[:, 0].min(), X[:, 0].max(), flush=True)
            limits.append(alpha)
        theta = np.deg2rad(min(limits))
        n = np.array([0, np.sin(theta), sgn * np.cos(theta)])
        # For P in either front cone half-space, the blink rotation makes the
        # obstacle normal approach P monotonically until crossing its boundary.
        for b in [0, angle]:
            nb = matrix(axis, np.array([b]))[0] @ n
            results[label + str(b)] = roots(nb @ M, 0.32, center, sign)
    results["open"] = np.minimum.reduce([results[k] for k in ["septum", "Upper0", "Lower0"]])
    results["blink"] = np.minimum.reduce([results[k] for k in ["septum", "Upper30", "Lower18"]])
    return results


def main():
    A = setup("A")
    B = setup("B")
    maps = {
        "phi_deg": PHI,
        "bilateral_open": np.minimum(A["open"], B["open"]),
        "bilateral_blink": np.minimum(A["blink"], B["blink"]),
    }
    maps.update({"A_" + k: v for k, v in A.items()})
    maps.update({"B_" + k: v for k, v in B.items()})
    np.savetxt(
        OUT / "sclera_clearance.tsv",
        np.array(list(maps.values())).T,
        fmt="%.5f",
        delimiter="\t",
        header="\t".join(maps),
        comments="",
    )
    for i in range(0, 360, 15):
        print(i, *(round(float(r[i]), 2) for r in list(maps.values())[1:8]))


if __name__ == "__main__":
    main()
