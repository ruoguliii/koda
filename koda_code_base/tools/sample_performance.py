"""Sample saved Koda timelines as kinematic examples, never hardware commands.

python -B tools/sample_performance.py user/timelines/clip.json --out samples --hz 100
One cycle includes both endpoints. The last interval can be shorter than 1/hz.
"""
import argparse
from bisect import bisect_right
import json
from pathlib import Path

import mujoco as mj
import numpy as np

from blink_motion import CLOSED, blink_pose
from pose_editor import path_times, sample_path
from pose_library import PoseLibrary
from skin_view import EyeSurface
from slider_kin import INPUT, LIMITS, set_angles

MODEL = Path(__file__).resolve().parents[1] / "Koda.xml"


def poses(clip, hz):
    """Use the inspector's interpolation, including its reverse-loop fallback."""
    times = path_times(clip.frames, clip.start_ms)
    starts = [event["start_ms"] for event in clip.blinks]
    end = clip.duration_ms
    reverse = bool(clip.loop and times and times[0] == 0 and times[-1] == end
                   and clip.frames[-1]["angles"] != clip.frames[0]["angles"])
    length = end * (2 if reverse else 1)
    # Integers avoid skipping a key or blink boundary because of float roundoff.
    ticks = np.r_[np.arange(0, length * hz, 1000, dtype=np.int64), length * hz]
    ms = ticks / hz
    cursor = np.minimum(ms, 2 * end - ms) if reverse else ms
    angles = np.empty((len(ms), len(INPUT)))
    mask = np.zeros(len(ms), dtype=bool)
    for i, pos in enumerate(cursor):
        pose = (sample_path(clip.frames, times, pos, end if clip.loop else None)
                if times else dict.fromkeys(INPUT, 0.))
        j = bisect_right(starts, pos) - 1
        if j >= 0:
            elapsed = pos - starts[j]
            duration = clip.blinks[j]["duration_ms"]
            mask[i] = elapsed < duration
            pose = blink_pose(pose, elapsed, duration)
        angles[i] = [pose[name] for name in INPUT]
    return ms / 1000, cursor / 1000, angles, mask, reverse


def windows(t, bad):
    """Inclusive first and last sample times in each contiguous flagged interval."""
    edges = np.flatnonzero(np.diff(np.r_[False, bad, False]))
    return [[float(t[a]), float(t[b - 1])] for a, b in edges.reshape(-1, 2)]


def velocity(t, qpos, loop):
    """All Koda joints are scalar hinges. Use actual times, including a short last step."""
    v = np.gradient(qpos, t, axis=0, edge_order=2 if len(t) > 2 else 1)
    if loop and len(t) > 2 and np.allclose(qpos[0], qpos[-1], rtol=0, atol=1e-12):
        # The first and last samples represent the same instant in adjacent cycles.
        dt0, dt1 = t[-1] - t[-2], t[1] - t[0]
        v[0] = v[-1] = (dt1 * (qpos[-1] - qpos[-2]) / dt0
                        + dt0 * (qpos[1] - qpos[0]) / dt1) / (dt0 + dt1)
    return v


def segment_clearance(xz):
    """Minimum XZ distance of non-neighboring edges on each closed polygon."""
    n = xz.shape[-2]
    i, j = np.triu_indices(n, 2)
    i, j = i[j - i < n - 1], j[j - i < n - 1]  # exclude last-to-first neighbors
    minima = np.empty(xz.shape[:2])
    pairs = np.empty(xz.shape[:2] + (2,), dtype=int)

    def cross(a, b):
        return a[..., 0] * b[..., 1] - a[..., 1] * b[..., 0]

    def distance2(p, edge):
        # Point measured from segment start. A collapsed segment is a point.
        dot = np.einsum("...i,...i->...", p, edge)
        length2 = np.einsum("...i,...i->...", edge, edge)
        u = np.clip(dot / np.maximum(length2, 1e-30), 0., 1.)
        d = p - u[..., None] * edge
        return np.einsum("...i,...i->...", d, d)

    # Chunk the pairwise work to keep memory independent of clip length.
    for start in range(0, len(xz), 32):
        s = slice(start, start + 32)
        p = xz[s]
        edges = np.roll(p, -1, axis=2) - p
        a, b, g = edges[:, :, i], edges[:, :, j], p[:, :, j] - p[:, :, i]
        area = cross(a, b)
        u, v = cross(g, b) * np.sign(area), cross(g, a) * np.sign(area)
        hit = (u > 0) & (u < abs(area)) & (v > 0) & (v < abs(area))
        d2 = np.minimum.reduce((distance2(g, a), distance2(g + b, a),
                                distance2(-g, b), distance2(a - g, b)))
        d2[hit] = 0.
        k = d2.argmin(axis=-1)
        minima[s] = np.sqrt(d2.min(axis=-1))
        pairs[s] = np.stack((i[k], j[k]), axis=-1)
    return minima, pairs


def export(path, out, hz):
    if not path.is_file():
        raise FileNotFoundError(path)
    clip = PoseLibrary(path)
    if not clip.frames and not clip.blinks:
        raise ValueError(f"{path}: empty timeline")
    t, cursor, deg, blink, reverse = poses(clip, hz)
    model = mj.MjModel.from_xml_path(str(MODEL))
    data, surface = mj.MjData(model), EyeSurface(model)
    names = [model.joint(i).name for i in np.argsort(model.jnt_qposadr)]
    qpos = np.empty((len(t), model.nq))
    residual = np.empty(len(t))
    valid = np.zeros(len(t), dtype=bool)
    pair = np.zeros_like(valid)
    margins = {}
    obs = {}
    for i, row in enumerate(deg):
        try:
            residual[i] = set_angles(model, data, dict(zip(INPUT, row)))
            qpos[i] = data.qpos
            # Initialize at the first static pose. Advance the same membrane for
            # every subsequent sample, using elapsed seconds, independent of GPU.
            dt = round(float(t[i] - t[i - 1]), 12) if i else None
            valid[i] = surface.apply(data, dt=dt)
        except (ValueError, FloatingPointError) as exc:
            raise ValueError(f"{path.name} at {t[i]:.6f} s: {exc}") from exc
        pair[i] = "G10_pair" in surface.risks
        for name, margin in surface.margins.items():
            margins.setdefault(name, []).append(margin)
        state = surface.state
        for key in ("rim_v10_mm", "rim_world_m", "valid", "rim_crossings",
                    "flipped_surface_faces", "min_pad_z_gap_mm", "weld_error_mm"):
            obs.setdefault(key, []).append(state[key])
        obs.setdefault("strain", []).append(state["strain"].max(axis=1))
        obs.setdefault("compression", []).append(-state["strain"].min(axis=1))
    obs = {k: np.asarray(v) for k, v in obs.items()}
    if not all(np.isfinite(a).all() for a in [deg, qpos, residual, *obs.values(), *margins.values()]):
        raise ValueError(f"{path.name}: non-finite observation")

    def peak(values, minimum=False, labels=None, *, point_offset=None, pairs=None):
        a = np.asarray(values)
        ix = np.unravel_index(np.argmin(a) if minimum else np.argmax(a), a.shape)
        result = {"value": float(a[ix]), "time_s": float(t[ix[0]])}
        if labels is not None:
            result["name"] = labels[ix[1]]
        if point_offset is not None:
            result["point"] = int(ix[2] + point_offset)
        if pairs is not None:
            result["segments"] = pairs[ix].tolist()
        return result

    lo, hi = np.array([LIMITS[n] for n in INPUT]).T
    allowance = np.minimum(deg - lo, hi - deg)
    risks = {name: np.asarray(values) <= 0 for name, values in margins.items()}
    risks["G10_pair"] = pair
    for j, eye in enumerate("AB"):
        risks[eye + "_skin"] = ~obs["valid"][:, j]
    risks["input_range"] = np.any(allowance < -1e-9, axis=1)
    valid &= ~risks["input_range"]
    rim_step = np.diff(obs["rim_v10_mm"], axis=0, prepend=obs["rim_v10_mm"][:1])
    xz = obs["rim_v10_mm"][..., [0, 2]]
    edge = np.roll(xz, -1, axis=2) - xz
    prev = np.roll(edge, 1, axis=2)
    cross = prev[..., 0] * edge[..., 1] - prev[..., 1] * edge[..., 0]
    turn = np.rad2deg(np.arctan2(abs(cross), np.sum(prev * edge, axis=-1)))
    gap = xz[:, :, 1:28, 1] - xz[:, :, 55:28:-1, 1]
    clearance, pairs = segment_clearance(xz)
    legs = [n for n in INPUT if n.startswith(("left_", "right_"))]
    active = abs(deg) > 1e-9
    qvel = velocity(t, qpos, clip.loop)
    lids = [[side + "_Blink_" + lid for lid in ("Upper", "Lower")] for side in "AB"]
    closed = np.column_stack([np.all([deg[:, INPUT.index(n)] >= .95 * CLOSED[n] for n in eye],
                                     axis=0) for eye in lids])
    report = {
        "source": path.name, "hz": hz, "samples": len(t), "duration_s": float(t[-1]),
        "loop": clip.loop, "ping_pong": reverse, "blink_events": len(clip.blinks),
        "label_type": "interpolated kinematics and simulated skin, no control targets",
        "sampling": "Inclusive endpoints. Blink mask uses [start,end). Eye order A,B. "
                    "Eye closed requires both lid angles >=95% of full travel. "
                    "qvel is finite-differenced with one-sided ends or a periodic seam. "
                    "Skin uses actual sample dt and estimated material. Margins are envelope guards.",
        "rim_metrics": "V10 XZ projection, 56 points numbered from 0. Segment i starts at i. "
                       "Gap is upper Z minus lower Z at i and 56-i, i=1..27, inner i=4..24.",
        "valid": bool(valid.all()), "invalid_samples": int((~valid).sum()),
        "risk_windows_s": {k: windows(t, v) for k, v in risks.items() if v.any()},
        "min_lid_margin_mm": {k: peak(v, True) for k, v in margins.items()},
        "min_input_margin_deg": peak(allowance, True, INPUT),
        "max_equality_residual_m_or_rad": peak(residual),
        "max_strain": peak(obs["strain"], labels="AB"),
        "max_compression": peak(obs["compression"], labels="AB"),
        "min_pad_gap_mm": peak(obs["min_pad_z_gap_mm"], True, "AB"),
        "max_weld_error_mm": peak(obs["weld_error_mm"], labels="AB"),
        "max_rim_crossings": peak(obs["rim_crossings"], labels="AB"),
        "max_flipped_faces": peak(obs["flipped_surface_faces"], labels="AB"),
        "max_input_step_deg": peak(abs(np.diff(deg, axis=0, prepend=deg[:1])), labels=INPUT),
        "active_input_count": int(active.any(axis=0).sum()),
        "max_simultaneous_inputs": peak(active.sum(axis=1)),
        "max_abs_neck_deg": {n: peak(abs(deg[:, INPUT.index(n)]))
                             for n in INPUT if n.startswith("neck_")},
        "max_abs_legs_deg": peak(abs(deg[:, [INPUT.index(n) for n in legs]]), labels=legs),
        "max_abs_jaw_deg": peak(abs(deg[:, INPUT.index("jaw")])),
        "max_rim_turn_deg": peak(turn, False, "AB", point_offset=0),
        "min_rim_segment_mm": peak(np.linalg.norm(edge, axis=-1), True, "AB", point_offset=0),
        "min_rim_gap_mm": peak(gap, True, "AB", point_offset=1),
        "min_inner_rim_gap_mm": peak(gap[:, :, 3:24], True, "AB", point_offset=4),
        "min_nonadjacent_segment_mm": peak(clearance, True, "AB", pairs=pairs),
        "max_rim_step_mm": peak(np.linalg.norm(rim_step, axis=-1), labels="AB"),
        "endpoint_delta_deg": float(abs(deg[-1] - deg[0]).max()),
        "endpoint_rim_delta_mm": float(np.linalg.norm(
            obs["rim_v10_mm"][-1] - obs["rim_v10_mm"][0], axis=-1).max()),
    }
    np.savez_compressed(out / (path.stem + ".npz"), time_s=t, cursor_s=cursor,
                        input_names=INPUT, input_deg=deg, input_rad=np.deg2rad(deg),
                        joint_names=names, qpos_rad=qpos, qvel_rad_s=qvel,
                        blink_mask=blink, eye_closed=closed, valid=valid,
                        rim_v10_mm=obs["rim_v10_mm"], rim_world_m=obs["rim_world_m"])
    (out / (path.stem + ".quality.json")).write_text(
        json.dumps(report, indent=2, ensure_ascii=False, allow_nan=False) + "\n", encoding="utf-8")
    print(f"{path.name}: {len(t)} samples, {report['invalid_samples']} flagged, "
          f"peak strain {report['max_strain']['value']:.3g}, risks {report['risk_windows_s']}",
          flush=True)
    return report["valid"]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("tracks", type=Path, nargs="+")
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--hz", type=int, default=100)
    args = parser.parse_args()
    if not 20 <= args.hz <= 1000:
        parser.error("Use 20–1000 Hz (skin dt <= 50 ms, timeline resolution 1 ms).")
    if len({p.stem.casefold() for p in args.tracks}) != len(args.tracks):
        parser.error("Snapshot filenames must have distinct stems.")
    sources = {p.resolve() for p in args.tracks}
    if any((args.out / (p.stem + suffix)).resolve() in sources
           for p in args.tracks for suffix in (".npz", ".quality.json")):
        parser.error("Select an output folder that cannot overwrite the source tracks.")
    args.out.mkdir(parents=True, exist_ok=True)
    results = [export(p, args.out, args.hz) for p in args.tracks]
    return 0 if all(results) else 1


if __name__ == "__main__":
    raise SystemExit(main())
