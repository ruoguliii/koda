"""Koda single-part sclera CAD sweep QA, mm/deg. Writes checks/sclera_clearance_*.{tsv,json}.

Use --candidate DIR to read p158/184 from the CAD staging folder
before the viewer meshes are replaced. Omit the flag to also check actual
post-mj_forward margins against current Koda.xml and installed CAD tessella.
"""
import argparse
import csv
import json
from pathlib import Path
from time import perf_counter

import mujoco as mj
import numpy as np

from eye_clearance import _BOUNDS, _ALLOWANCE, _separation, check_lids
from sclera_clearance import fetch, ROOT, OUT, C, off, pose, inst, matrix, norm, band, mesh
from slider_kin import LIMITS, set_angles


def cad_pose(id_):
    return pose(next(k for k in inst if k["Id"] == id_))


def vertices(m, d, body, ref, origin):
    for g in np.flatnonzero(m.geom_bodyid == body):
        asset = m.mesh(m.geom_dataid[g])
        vo, fo = int(asset.vertadr[0]), int(asset.faceadr[0])
        points = m.mesh_vert[vo : vo + asset.vertnum[0]]
        faces = m.mesh_face[fo : fo + asset.facenum[0]]
        world = points @ d.geom_xmat[g].reshape(3, 3).T + d.geom_xpos[g] - origin
        yield (world @ ref.T) * 1000, asset.name, faces


def rack_bound(m, d, side, ref, pivot, direction):
    # Separate ALL independent rack positions from the white shell by one plane.
    # Radial throw of strip / shoe meshes is invariant about the orbit axis.
    depth, radius, pinion = -np.inf, np.inf, -np.inf
    for body in range(m.nbody):
        name = m.body(body).name
        if not name.startswith((side + "_U", side + "_D")):
            continue
        joint = d.joint(name)
        axis = ref @ joint.xaxis
        origin = ref @ (joint.xanchor - pivot) * 1000
        for v, label, faces in vertices(m, d, body, ref, pivot):
            if name.endswith("_pinion"):
                # Projection of the entire circle traversed by each point.
                center = origin + ((v - origin) @ axis)[:, None] * axis
                maximum = center @ direction + norm(v - center) * np.sqrt(
                    1 - (axis @ direction) ** 2
                )
                pinion = max(pinion, maximum.max())
                continue
            assert norm(np.cross(axis, origin)) < 1e-4
            if "Band" in label or "Pad" in label:
                tri = v[faces]
                d2 = norm(tri - np.roll(tri, 1, axis=1)).max(axis=1) ** 2
                r2 = norm(tri).min(axis=1) ** 2
                radius = min(radius, np.sqrt((r2 - d2 / 3.0).min()))
                continue
            # Bound interpolation error by max radius times step^2 / 8.
            samples = np.linspace(*LIMITS[name], 37)
            maximum = (v @ (direction @ matrix(axis, samples)).T).max()
            reserve = norm(v).max() * np.deg2rad(samples[1] - samples[0]) ** 2 / 8.0
            depth = max(depth, maximum + reserve)
    return radius, max(depth, pinion)


def linkage_radius(m, d, side, ref, pivot):
    """Upper/lower crank and coupler, including their pin hardware."""
    radius = 0.0
    for lid, limit in (("Upper", 30), ("Lower", 18)):
        key = side + "_Blink_" + lid
        bodies = []
        for suffix in ("_crank", "_coupler"):
            link = d.body(key + suffix)
            points = np.concatenate([v for v, _, _ in vertices(m, d, link.id, ref, pivot)])
            body_points = (points @ ref - (link.xpos - pivot) * 1000) @ link.xmat.reshape(3, 3)
            bodies.append((link, body_points))
        for q in np.linspace(0.0, limit, 61):
            set_angles(m, d, {key: q})
            for body, points in bodies:
                world = points @ body.xmat.reshape(3, 3).T + (body.xpos - pivot) * 1000
                radius = max(radius, norm(world).max())
        set_angles(m, d, {})
    return radius


def linked_sweep(moving, ref, yaw, pitch):
    """Bound the synchronized blend to pitch -7, yaw 0 throughout closure.

    The path is linear in blink fraction, with arbitrary initial yaw and pitch.
    Interpolate each signed plane distance before minimizing over vertices.
    For a rotating point, the second derivative is bounded by R*(sum speeds)^2.
    """
    result = {}
    n, steps = 13, 41
    grid = np.linspace(-15, 15, n)
    for label, alpha, _, sign in _BOUNDS:
        limit = 30 if sign > 0 else 18
        worst = np.inf
        for f in np.linspace(0.0, 1.0, steps):
            yaw_rot = matrix(yaw, grid * (1.0 - f))
            pitch_rot = matrix(pitch, grid * (1.0 - f) - 7.0 * f)
            sweep = ref @ (yaw_rot[:, None] @ pitch_rot).reshape(-1, 3, 3)
            beta = np.deg2rad(alpha - limit * f)
            n0 = -np.array([0.0, np.sin(beta), sign * np.cos(beta)])
            worst = min(worst, (moving @ (n0 @ sweep).T).min() - _ALLOWANCE)
        step = np.deg2rad(30.0 / (n - 1))
        delta = np.deg2rad((15.0 + 22.0 + limit) / (steps - 1))
        reserve = norm(moving).max() * (2 * step**2 + delta**2) / 8.0
        result[label] = {
            "samples": n * n * steps,
            "min_guard_mm": worst,
            "interpolation_reserve_mm": reserve,
            "lower_bound_mm": worst - reserve,
        }
    return result


def closed_overlap_witness(side, eye, shell):
    """At zero gaze and full closure, find a fork point inside the shell mesh.

    Test opposing rays against all shell triangles. Require one clear crossing
    in each direction, away from mesh vertices/edges. Coordinates are in the
    CAD eye part frame. Ray lengths are not penetration depths.
    """
    eye_r, eye_p = cad_pose(eye)
    pivot, axis = fetch(side, "Blink_Upper")
    fork = "p172" if side == "A" else "p189"
    r, p = cad_pose(fork)
    turned = (mesh(fork) @ r + p - pivot) @ matrix(axis, np.array([30.0]))[0].T
    v = band((turned + pivot - eye_p) @ eye_r.T, 99.34, 99.36, 0.4)
    mask = (
        (abs(v[:, 0]) < 40.6)
        & (np.degrees(np.arctan2(v[:, 2], -v[:, 1])) < 36.0)
        & (norm(v) > 99.32)
        & (norm(v) < 99.39)
    )

    a, b, c = shell.reshape(-1, 3, 3).transpose(1, 0, 2)
    e1, e2 = b - a, c - a
    direction = np.array([0.018268, 1.0, 0.023845])
    direction /= norm(direction)
    cross = np.cross(direction, e2)
    det = np.einsum("ij,ij->i", e1, cross)
    inverse = np.divide(1.0, det, out=np.zeros_like(det), where=abs(det) > 1e-12)
    # Include the lateral arms of the fork, not just its central span.
    candidates = v[mask]
    candidates = candidates[np.argsort(np.arctan2(candidates[:, 2], -candidates[:, 1]))]
    for point in candidates[:256]:
        offset = point - a
        u = np.einsum("ij,ij->i", offset, cross) * inverse
        q = np.cross(offset, e1)
        w = q @ direction * inverse
        t = np.einsum("ij,ij->i", q, e2) * inverse
        hit = np.sort(t[(u > 1.0e-8) & (w > 1.0e-8) & (u + w < 1.0 - 1.0e-8)])
        if len(hit) == 2 and hit[0] < -0.15 and hit[1] > 0.15:
            return dict(fork=fork, eye=eye, xyz_mm=point.tolist(), ray_mm=hit.tolist())
    return None


def check_side(m, d, side, source, grid):
    set_angles(m, d, {})
    eye, orbital = ("p158", "p069") if side == "A" else ("p184", "p182")

    def load(id_):
        return np.fromfile(source / (id_ + ".bin"), "<f4").reshape(-1, 3).astype(float) * 1000

    pivot = d.joint(side + "_Gaze_Yaw").xanchor.copy()
    r, p = cad_pose(orbital)
    ref = r @ C.T
    # Regenerating SW mates changed the stored centers by ~0.000015 mm.
    assert norm((C @ p + off) - pivot * 1000) < 1e-4
    r, p = cad_pose(eye)
    moving = (np.unique(load(eye), axis=0) @ r + p) @ C.T + off - pivot * 1000
    assert norm(moving).max() < 99.80
    yaw = d.joint(side + "_Gaze_Yaw").xaxis.copy()
    pitch = d.joint(side + "_Gaze_Pitch").xaxis.copy()
    assert norm(ref @ yaw - [0, 0, 1]) < 1e-5
    assert norm(ref @ d.joint(side + "_Blink_Upper").xaxis - [1, 0, 0]) < 1e-5

    # Signed guard in each lid's own frame. The slider intervals are monotone
    # closures, so it suffices to inspect the open and closed limits.
    angles = np.arange(-15.0, 15.01, 1.0)
    rot = (matrix(yaw, angles)[:, None] @ matrix(pitch, angles)).reshape(-1, 3, 3)
    sweep = ref @ rot
    direction = matrix([1.0, 0.0, 0.0], np.array([-8.0]))[0] @ [0.0, -1.0, 0.0]
    radius, depth = rack_bound(m, d, side, ref, pivot, direction)
    # 1° bilinear sample error for projection of the moving shell.
    reserve = norm(moving).max() * np.deg2rad(1.0) ** 2 / 4
    mobile_depth = (moving @ (direction @ sweep).T).min() - reserve
    for y, p, rmat in zip(np.repeat(angles, len(angles)), np.tile(angles, len(angles)), sweep):
        q = moving @ rmat.T
        for closed in (False, True):
            u, l = (30, 18) if closed else (0, 0)
            vals = []
            for (_, a, width, sign), blink in zip(_BOUNDS, (u, l)):
                b = np.deg2rad(a - blink)
                h = -np.sin(b) * q[:, 1] - sign * np.cos(b) * q[:, 2]
                vals.append(_separation(h, q[:, 0], width) - _ALLOWANCE)
            grid.append([side, y, p, u, l, *vals])
    return dict(
        zero_gaze_closed_overlap=closed_overlap_witness(side, eye, load(eye)),
        linked_sweep=linked_sweep(moving, ref, yaw, pitch),
        linkage_rmax_61_blink_samples_mm=linkage_radius(m, d, side, ref, pivot),
        moving_rmax_mm=norm(moving).max(),
        band_radial_gap_bound_mm=radius - norm(moving).max(),
        moving_rack_plane_gap_bound_mm=mobile_depth - depth,
    )


def check_runtime(model, data, grid):
    # Compare the actual MJCF result against CAD guard margins at a pose subset.
    peak = 0.0
    n = 0
    for side, y, p, u, l, up, down in grid:
        if y % 5 or (p % 5 and p != -7):
            continue
        set_angles(
            model,
            data,
            {
                side + "_Gaze_Yaw": y,
                side + "_Gaze_Pitch": p,
                side + "_Blink_Upper": u,
                side + "_Blink_Lower": l,
                "neck_yaw": 8.0,
                "neck_pitch": -6.0,
                "neck_roll": 5.0,
            },
        )
        val = check_lids(data)
        peak = max(peak, abs(val[side + "_Upper"] - up), abs(val[side + "_Lower"] - down))
        n += 1
    for side in "AB":
        for name, val in (
            ("Gaze_Yaw", 15.0),
            ("Gaze_Pitch", -7.0),
            ("Blink_Upper", 30.0),
            ("Blink_Lower", 18.0),
        ):
            data.joint(side + "_" + name).qpos[0] = np.deg2rad(val)
    mj.mj_forward(model, data)
    start = perf_counter()
    for _ in range(500):
        check_lids(data)
    return dict(
        poses=n, peak_margin_difference_mm=peak, mean_compute_us=(perf_counter() - start) * 2000.0
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--candidate", type=Path)
    args = parser.parse_args()
    m = mj.MjModel.from_xml_path(str(ROOT / "Koda.xml"))
    d = mj.MjData(m)
    grid = []
    source = args.candidate or ROOT / "cad/tess"
    report = dict(
        units="mm and degrees",
        gaze_increment_deg=1,
        allowance_mm=_ALLOWANCE,
        note="Positive values are conservative separation margins. Negative values flag risk, not penetration depth.",
    )
    for side in "AB":
        info = check_side(m, d, side, source, grid)
        rows = np.array([row[1:] for row in grid if row[0] == side])
        info["open_sample_min_margin_mm"] = rows[rows[:, 2] == 0, 4:].min()
        info["centered_closed_pitch_minus7_mm"] = rows[
            (rows[:, 0] == 0) & (rows[:, 1] == -7) & (rows[:, 2] == 30), 4:
        ][0].tolist()
        info["centered_closed_pitch_zero_mm"] = rows[
            (rows[:, 0] == 0) & (rows[:, 1] == 0) & (rows[:, 2] == 30), 4:
        ][0].tolist()
        report[side] = info
    if not args.candidate:
        report["viewer"] = check_runtime(m, d, grid)
    with (OUT / "sclera_clearance_grid.tsv").open("w", newline="") as f:
        w = csv.writer(f, delimiter="\t")
        w.writerow(
            [
                "side",
                "yaw_deg",
                "pitch_deg",
                "upper_deg",
                "lower_deg",
                "upper_guard_mm",
                "lower_guard_mm",
            ]
        )
        w.writerows(grid)
    text = json.dumps(report, indent=2)
    (OUT / "sclera_clearance_final.json").write_text(text + "\n", encoding="utf-8")
    print(text)
    for side in "AB":
        assert all(row["lower_bound_mm"] > 0 for row in report[side]["linked_sweep"].values())
        assert all(v > 0 for k, v in report[side].items() if "gap" in k)
        assert report[side]["open_sample_min_margin_mm"] > 0
        assert min(report[side]["centered_closed_pitch_minus7_mm"]) > 0
        assert min(report[side]["centered_closed_pitch_zero_mm"]) < 0
    if "viewer" in report:
        assert report["viewer"]["peak_margin_difference_mm"] < 0.05


if __name__ == "__main__":
    main()
