"""Held-out CPU rollout on the full Koda.xml, independent of the training FK."""
import itertools
import json
from pathlib import Path

import mujoco as mj
import numpy as np
import torch

from policy import AXIS, DEG, JOINTS, LENS, LIMITS, OPTICAL, load, sample, workspace
from scene import Blink, RADIUS, Scene
from tools.eye_clearance import check_lids
from tools.sclera_pair import pair_risk

HZ, SEED = 60, 581637


def feet(m, d):
    result = {}
    for name in ("p003_foot", "p010_Mirrorfoot"):
        mesh = m.mesh(name).id
        g, = np.flatnonzero(m.geom_dataid == mesh)
        start = m.mesh_vertadr[mesh]
        v = m.mesh_vert[start:start + m.mesh_vertnum[mesh]]
        result[name] = float((v @ d.geom_xmat[g, 6:] + d.geom_xpos[g, 2]).min())
    return result


class Audit:
    def __init__(self, scene):
        self.s = scene
        m = scene.model
        self.eyes = [m.body(side + "_Gaze_Pitch").id for side in "AB"]
        self.locked = [m.jnt_qposadr[i] for i in range(m.njnt)
                       if m.joint(i).name not in JOINTS and "_Blink_" not in m.joint(i).name]
        self.open_locked = np.setdiff1d(np.arange(m.nq), scene.indices)
        self.stats = dict(poses=0, pair_warnings=0, min_lid_margin_mm=1e6,
                          max_locked_motion_rad=0., max_equality_residual=0., limit_violations=0)

    def pose(self, q, target, blink=0.):
        s, a = self.s, self.stats
        s.set_pose(q.numpy(), target.numpy(), blink)
        m, d = s.model, s.data
        a["poses"] += 1
        a["pair_warnings"] += int(pair_risk(d))
        a["min_lid_margin_mm"] = min(a["min_lid_margin_mm"], float(min(check_lids(d).values())))
        motion = abs((d.qpos - m.qpos0)[self.locked if blink else self.open_locked]).max()
        a["max_locked_motion_rad"] = max(a["max_locked_motion_rad"], float(motion))
        a["limit_violations"] += int(np.any(abs(d.qpos[s.indices]) > np.deg2rad(LIMITS)+1e-7))
        eq = d.efc_type == mj.mjtConstraint.mjCNSTR_EQUALITY
        a["max_equality_residual"] = max(a["max_equality_residual"], float(abs(d.efc_pos[eq]).max()))

    def track(self, q, target):
        self.pose(q, target)
        s = self.s
        m, d = s.model, s.data
        eye = d.xpos[self.eyes]
        rot = d.xmat[self.eyes].reshape(2, 3, 3)
        axis = np.einsum("ijk,ik->ij", rot, AXIS)
        optical = np.einsum("ijk,ik->ij", rot, OPTICAL)
        lens = eye + np.einsum("ijk,ik->ij", rot, LENS)
        delta = d.geom_xpos[s.ball_id] - lens
        along = (axis*delta).sum(-1)
        miss = np.linalg.norm(delta-axis*along[:, None], axis=1)
        err = np.arctan2(miss, along)/DEG
        hit = np.all((along > 0) & (miss <= RADIUS))
        gid = np.empty(1, np.int32)
        visible = True
        for origin in lens + 2.e-5*optical:  # Avoid hitting the lens surface itself.
            ray = d.geom_xpos[s.ball_id]-origin
            mj.mj_ray(m, d, origin, ray / np.linalg.norm(ray), None, True, -1, gid)
            visible &= gid[0] == s.ball_id
        off_axis = np.arccos(((delta*optical).sum(-1)/np.linalg.norm(delta,axis=1)).clip(-1,1))/DEG
        return *err, hit, visible, max(off_axis)


def metrics(rows):
    a, b, hit, clear, optical = np.array(rows).T
    return dict(poses=len(rows), mean_eye_deg=float((a+b).mean()/2),
                p95_worse_eye_deg=float(np.percentile(np.maximum(a, b), 95)),
                max_eye_deg=float(max(a.max(), b.max())), both_hit_pct=float(100*hit.mean()),
                both_unobstructed_pct=float(100*clear.mean()), max_optical_offset_deg=float(max(optical)))


@torch.inference_mode()
def evaluate():
    torch.set_num_threads(1)
    pi, s = load(), Scene()
    audit = Audit(s)
    out = dict(hz=HZ, seed=SEED, radius_m=RADIUS, sole_z_m=feet(s.model, s.data))
    corners = workspace(torch.tensor(list(itertools.product([0., 1.], repeat=3))))
    floor = workspace(torch.stack((torch.ones(9), torch.linspace(0, 1, 9), torch.zeros(9)), -1))
    assert torch.allclose(floor[:, 2], torch.full((9,), RADIUS))
    random = sample(512, "cpu", torch.Generator().manual_seed(SEED))
    out["static_after_1_5s"] = {}
    for name, targets in (("random", random), ("corners", corners), ("floor", floor)):
        qs = torch.zeros(len(targets), 7)
        for _ in range(90):
            qs = pi.step(qs, targets, 1/HZ)
        out["static_after_1_5s"][name] = metrics([audit.track(q, t) for q, t in zip(qs, targets)])

    q, settled = torch.zeros(7), []
    jumps = torch.cat((corners[[0, 7, 1, 6, 5, 2, 4, 3]], random[::64]))
    for target in jumps:
        last_miss = 0
        for frame in range(1, 91):
            q = pi.step(q, target, 1/HZ)
            if not all(audit.track(q, target)[2:4]):
                last_miss = frame
        if last_miss <= 90-6:  # Both eyes stay on the ball through the final 100 ms.
            settled.append((last_miss+1)/HZ)
    out["jumps"] = dict(count=len(jumps), settled=len(settled),
                        median_s=float(np.median(settled)) if settled else None,
                        max_s=max(settled, default=None))

    t = torch.arange(12*HZ)[:, None]/(12*HZ)
    path = workspace(.5+.5*torch.sin(2*torch.pi*t*torch.tensor([1, 2, 3])))
    q = torch.zeros(7)
    for _ in range(HZ):
        q = pi.step(q, path[0], 1/HZ)
    blink, blinking = Blink(SEED), Audit(s)
    moving, closures = [], []
    for target in path:
        q = pi.step(q, target, 1/HZ)
        moving.append(audit.track(q, target))
        w = blink.step(1/HZ)
        if w:
            blinking.pose(q, target, w)
            strokes = [s.data.joint(side+"_Blink_"+lid).qpos[0]/(DEG*angle)
                       for side in "AB" for lid, angle in (("Upper", 30), ("Lower", 18))]
            assert np.allclose(strokes, w)
            closures.append(min(strokes))
        else:
            closures.append(0.)
    out["moving_12s"] = metrics(moving)
    out["tracking_checks"] = audit.stats
    out["blink_checks"] = dict(**blinking.stats, closed_frames=int(np.sum(np.isclose(closures, 1))),
                               events=int(np.sum(np.diff(np.sign(closures)) > 0)))
    return out


if __name__ == "__main__":
    report = json.dumps(evaluate(), indent=2, allow_nan=False)
    Path(__file__).with_name("evaluation.json").write_text(report+"\n", encoding="utf-8")
    print(report)
