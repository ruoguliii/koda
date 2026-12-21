"""Offline binocular step-response diagnostics. Nothing here enters PPO."""

import numpy as np

_JOINTS = ("neck_yaw", "neck_roll", "neck_pitch", "A_yaw", "A_pitch", "B_yaw", "B_pitch")


def _unit(x):
    return x / np.maximum(np.linalg.norm(x, axis=-1, keepdims=True), 1e-12)


def _dot(a, b):
    return (a * b).sum(axis=-1)


def _angle(a, b):
    return np.rad2deg(np.arctan2(np.linalg.norm(np.cross(a, b), axis=-1), _dot(a, b)))


def _hit(ray, offset):
    """Intersection of both calibrated forward rays with the 5 cm radius sphere."""
    return ((_dot(ray, offset) > 0) &
            (np.linalg.norm(np.cross(ray, offset), axis=-1) <= .05)).all(axis=-1)


def _response(speed, p, dt, fraction=.1, first=1):
    """Sustained crossing above noise and a fraction of own peak. Times in ms."""
    before = speed[:, max(0, p - round(.2 / dt)):p]
    after = speed[:, p:]
    peak = after.max(axis=1)
    cutoff = np.maximum(3., fraction * peak)
    if before.size:
        center = np.median(before, axis=1)
        mad = np.median(np.abs(before - center[:, None]), axis=1)
        cutoff = np.maximum(cutoff, center + 4.45 * mad)
    above = after > cutoff[:, None]
    # Also accept an impulse lasting only one frame if well above the noise.
    crossing = after > 3 * cutoff[:, None]
    crossing[:, :-1] |= above[:, :-1] & above[:, 1:]
    onset = np.where(crossing.any(axis=1), (crossing.argmax(axis=1) + first) * dt * 1000, np.nan)
    first_peak = np.isclose(after, peak[:, None], rtol=1e-6).argmax(axis=1)
    return onset, peak, (first_peak + first) * dt * 1000


def timing(cmd, omega, ready, jump=50, dt=.02) -> dict[str, float]:
    """Compare joint motion onsets for blink-free steps selected by ready[B].

    cmd[B,T,7] is issued at the start of each control interval in radians.
    omega[B,T,S,7] is sampled before each physics substep in rad/s.
    Time zero is the first new command. The inherited velocity at zero goes
    into the noise baseline. The first possible physical response is at dt/S.

    Head speed is the norm of all three neck speeds. Eye speed is the RMS
    of the two eyes' speed norms, including vergence. These are joint-space
    metrics, distinct from the optical bisector metrics returned by evaluate.
    Counts and onset medians use trials with BOTH groups detected. Positive
    lead means eyes first. Ties use each source's own sampling interval.
    Thresholds thr05 and thr15 vary the nominal 10% peak fraction only.
    """
    cmd = np.asarray(cmd, dtype=np.float64)
    omega = np.asarray(omega, dtype=np.float64)
    ready = np.asarray(ready, dtype=bool)
    if cmd.ndim != 3 or cmd.shape[-1] != 7 or omega.ndim != 4:
        raise ValueError("Expected cmd[B,T,7] and omega[B,T,S,7]")
    b, t, _ = cmd.shape
    s = omega.shape[2]
    if (omega.shape != (b, t, s, 7) or ready.shape != (b,) or not b or not s
            or not 1 <= jump < t or (t - jump) * s <= 1 or not dt > 0
            or not np.isfinite(cmd).all() or not np.isfinite(omega).all()):
        raise ValueError("Invalid step, readiness mask or joint trajectories")

    out = {}
    matched = {}
    # For a pair of 2-D eyes, RMS(norm(A), norm(B)) = norm(A,B)/sqrt(2).
    for name, velocity, p, period, first in (
        ("command", np.diff(cmd, axis=1) / dt, jump - 1, dt, 0),
        ("physical", omega.reshape(b, -1, 7), jump * s + 1, dt / s, 1),
    ):
        head = np.rad2deg(np.linalg.norm(velocity[..., :3], axis=-1))
        eye = np.rad2deg(np.linalg.norm(velocity[..., 3:], axis=-1) / np.sqrt(2))
        out[f"{name}/ready_n"] = float(ready.sum())
        for pct in (10, 5, 15):
            prefix = f"{name}/" + ("" if pct == 10 else f"thr{pct:02d}_")
            h = _response(head, p, period, pct / 100, first)[0]
            e = _response(eye, p, period, pct / 100, first)[0]
            paired = ready & np.isfinite(h) & np.isfinite(e)
            out[prefix + "count"] = float(paired.sum())
            if pct == 10:
                matched[name] = (h, e, paired)
                out[prefix + "head_detected_n"] = float((ready & np.isfinite(h)).sum())
                out[prefix + "eye_detected_n"] = float((ready & np.isfinite(e)).sum())
            if paired.any():
                lead = (h - e)[paired]
                out[prefix + "head_first_pct"] = float(100 * (lead < 0).mean())
                out[prefix + "eye_first_pct"] = float(100 * (lead > 0).mean())
                out[prefix + "same_frame_pct"] = float(100 * (lead == 0).mean())
                out[prefix + "eye_lead_ms"] = float(np.median(lead))
                out[prefix + "head_onset_ms"] = float(np.median(h[paired]))
                out[prefix + "eye_onset_ms"] = float(np.median(e[paired]))

    ch, ce, cp = matched["command"]
    ph, pe, pp = matched["physical"]
    both = cp & pp
    out["physical/matched_command_n"] = float(both.sum())
    if both.any():
        out["physical/head_minus_command_ms"] = float(np.median((ph - ch)[both]))
        out["physical/eye_minus_command_ms"] = float(np.median((pe - ce)[both]))
        out["physical/lead_minus_command_ms"] = float(np.median(((ph - pe) - (ch - ce))[both]))
    return out


def evaluate(head_rot, eye_ray, lens, target, q, qd, tau, dt=.02, jump=50) -> dict[str, float]:
    """Score a batch of blink-free single jumps, with all inputs in SI units.

    Shapes [B,T,...] ending in (3,3) world-from-head, (2,3) world rays and
    lens origins, (3,) world target center, and (7,) position, velocity, torque.
    Frame jump is sampled dt after the new target appeared. Positive lead means
    eyes moved earlier. Empty cohorts have counts but no undefined scalars.
    """
    rot, rays, lens, target, q, qd, tau = (
        np.asarray(x, dtype=np.float64) for x in (head_rot, eye_ray, lens, target, q, qd, tau))
    b, t = target.shape[:2]
    if not (b and dt > 0 and 1 <= jump < t):
        raise ValueError("Expected nonempty trials and a step within the recording")
    for x, shape in ((rot, (3, 3)), (rays, (2, 3)), (lens, (2, 3)), (target, (3,)),
                     (q, (7,)), (qd, (7,)), (tau, (7,))):
        if x.shape != (b, t, *shape) or not np.isfinite(x).all():
            raise ValueError(f"Expected finite trajectory of shape {(b, t, *shape)}, got {x.shape}")
    p = jump - 1
    hold = int(np.ceil(.1 / dt))
    if min(jump, t - jump) < hold:
        raise ValueError("Need at least 100 ms on each side of the step")
    tail = slice(max(jump, t - max(1, round(.3 / dt))), t)
    rays = _unit(rays)
    offset = target[:, :, None] - lens
    hit = _hit(rays, offset)
    settled = hit[:, -hold:].all(axis=1)
    last_miss = np.where(hit[:, jump:], 0, np.arange(1, t - jump + 1)).max(axis=1)
    settle_ms = (last_miss + 1) * dt * 1000
    steady_err = _angle(rays[:, tail], offset[:, tail])
    err = steady_err.mean(axis=(1, 2))
    jitter = _angle(rays[:, tail], rays[:, tail].mean(axis=1, keepdims=True))

    # Freeze the reference origin before the step so head translation cannot
    # change a trial's difficulty bin or its angular demand.
    origin = lens[:, p].mean(axis=1)
    old = _unit(target[:, p] - origin)
    new = _unit(target[:, jump] - origin)
    amplitude = _angle(old, new)
    distance = np.linalg.norm(target[:, jump] - origin, axis=1)
    tangent = _unit(new - old * _dot(old, new)[:, None])
    ready = hit[:, jump - hold:jump].all(axis=1)
    already = _hit(rays[:, p], target[:, jump, None] - lens[:, p])
    eligible = ready & ~already & (amplitude >= 2)

    # The bisector removes symmetric vergence. Rotating the previous local
    # gaze by the next head pose isolates the head's effect, including roll.
    gaze = _unit(rays.sum(axis=2))
    local = np.einsum("btji,btj->bti", rot, gaze)
    frozen = np.einsum("btij,btj->bti", rot[:, 1:], local[:, :-1])
    h, hp, ht = _response(_angle(gaze[:, :-1], frozen) / dt, p, dt)
    e, ep, et = _response(_angle(local[:, :-1], local[:, 1:]) / dt, p, dt)
    paired = eligible & np.isfinite(h) & np.isfinite(e)
    vergence = _angle(rays[:, :, 0], rays[:, :, 1])

    # Signed endpoint decomposition in the plane of the requested turn.
    # Average head-first and eye-first decompositions of the same final pose
    # to split the rotation interaction symmetrically. Counter-rotation is kept.
    def phase(v):
        return np.rad2deg(np.arctan2(_dot(v, tangent[:, None]), _dot(v, old[:, None])))

    start = phase(gaze[:, p:p + 1])

    def change(v):
        return ((phase(v) - start + 180) % 360 - 180).mean(axis=1)

    net = change(gaze[:, tail])
    head_only = change(np.einsum("btij,bj->bti", rot[:, tail], local[:, p]))
    eye_only = change(np.einsum("bij,btj->bti", rot[:, p], local[:, tail]))
    head_turn = .5 * (head_only + net - eye_only)
    valid = eligible & settled & (net >= np.maximum(1., .5 * amplitude))
    share = np.divide(100 * head_turn, net, out=np.zeros_like(net), where=valid)

    out = {}

    def add(name, values, mask, fn=np.median):
        if mask.any():
            out[name] = float(fn(values[mask]))

    def group(prefix, mask, coord=None):
        c = coord or prefix
        out[prefix + "n"] = float(mask.sum())
        add(prefix + "settled_pct", 100 * settled, mask, np.mean)
        add(prefix + "settle_ms", settle_ms, mask & settled)
        add(prefix + "steady_error_deg", err, mask, np.mean)
        out[c + "eligible_n"] = float((mask & eligible).sum())
        out[c + "paired_n"] = float((mask & paired).sum())
        out[c + "share_n"] = float((mask & valid).sum())
        add(c + "eye_lead_ms", h - e, mask & paired)
        add(c + "eye_first_pct", 100 * (e < h), mask & paired, np.mean)
        add(c + "peak_lead_ms", ht - et, mask & paired)
        add(c + "eye_minus_head_peak_dps", ep - hp, mask & paired)
        add(c + "head_share_pct", share, mask & valid)

    group("step/", np.ones(b, dtype=bool), "coord/")
    out["step/pre_stable_pct"] = float(100 * ready.mean())
    out["step/steady_worst_eye_p95_deg"] = float(np.percentile(steady_err.max(axis=2), 95))
    out["steady/jitter_deg"] = float(np.sqrt(np.mean(jitter ** 2)))
    out["steady/joint_rms_dps"] = float(np.rad2deg(np.sqrt(np.mean(qd[:, tail] ** 2))))
    add("step/settle_p95_ms", settle_ms, settled, lambda x: np.percentile(x, 95))
    add("coord/head_first_pct", 100 * (h < e), paired, np.mean)
    add("coord/same_frame_pct", 100 * (h == e), paired, np.mean)
    add("coord/eye_share_pct", 100 - share, valid)
    add("coord/head_turn_deg", head_turn, valid)
    add("coord/eye_turn_deg", net - head_turn, valid)
    add("coord/vergence_change_deg", abs(vergence[:, tail].mean(axis=1) - vergence[:, p]), ready)
    for name, onset, peak, when in (("head", h, hp, ht), ("eye", e, ep, et)):
        out[f"coord/{name}_detected_n"] = float((eligible & np.isfinite(onset)).sum())
        add(f"coord/{name}_onset_ms", onset, paired)
        add(f"coord/{name}_peak_dps", peak, paired)
        add(f"coord/{name}_peak_ms", when, paired)

    # Dominant component of the angular jump. World +Z is up.
    left = _unit(np.cross([0., 0., 1.], old))
    dx, dy = _dot(new, left), _dot(new, np.cross(old, left))
    horizontal = abs(dx) >= abs(dy)
    for label, mask in (("left", horizontal & (dx > 0)), ("right", horizontal & (dx < 0)),
                        ("up", ~horizontal & (dy > 0)), ("down", ~horizontal & (dy < 0))):
        group(f"direction/{label}_", mask & (amplitude >= 2))
    group("amplitude/small_", amplitude < 10)
    group("amplitude/medium_", (amplitude >= 10) & (amplitude < 20))
    group("amplitude/large_", amplitude >= 20)
    group("distance/near_", distance < 1.2)
    group("distance/far_", distance >= 1.2)

    # Control-rate estimates of output shaft work, not battery consumption.
    torque = tau[:, jump:]
    work = torque * qd[:, jump:] * dt
    out["mechanics/abs_work_j"] = float(abs(work).sum(axis=(1, 2)).mean())
    out["mechanics/positive_work_j"] = float(np.maximum(work, 0).sum(axis=(1, 2)).mean())
    travel = np.rad2deg(abs(np.diff(q[:, p:], axis=1)).sum(axis=1))
    for i, joint in enumerate(_JOINTS):
        prefix = f"joints/{joint}_"
        out[prefix + "torque_rms_nm"] = float(np.sqrt(np.mean(torque[..., i] ** 2)))
        out[prefix + "torque_peak_nm"] = float(abs(torque[..., i]).max())
        out[prefix + "speed_peak_dps"] = float(np.rad2deg(abs(qd[:, jump:, i]).max()))
        out[prefix + "abs_work_j"] = float(abs(work[..., i]).sum(axis=1).mean())
        for pct in (10, 50, 95):
            out[prefix + f"travel_p{pct}_deg"] = float(np.percentile(travel[:, i], pct))
        for pct in (5, 95):
            out[prefix + f"position_p{pct}_deg"] = float(np.rad2deg(np.percentile(q[:, jump:, i], pct)))
    return out
