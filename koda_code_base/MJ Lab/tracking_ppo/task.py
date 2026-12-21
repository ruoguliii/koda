"""Single actor. No pose targets, timing labels, or baseline weights."""
import sys
from pathlib import Path
import numpy as np
import torch
import mujoco as mj
import dynamics as dyn

HERE = Path(__file__).resolve().parent
sys.path.append(str(HERE.parent / "tracking"))
from policy import ORIGIN, AXIS, LENS, OPTICAL, DEG, LIMITS, workspace

DT, SUBSTEPS = .02, 20
AXES = np.stack((AXIS, np.cross([0., 0., 1.], AXIS), np.zeros_like(AXIS)), axis=2)
AXES[:, :, 1] /= np.linalg.norm(AXES[:, :, 1], axis=1, keepdims=True)
AXES[:, :, 2] = np.cross(AXIS, AXES[:, :, 1])
# Columns of the matrix are the optical centre offset and calibrated sight basis.
LINES = np.concatenate((LENS[..., None], AXES, OPTICAL[..., None]), axis=2)


def neutral(model):
    # Initial holding current. This torque is applied by the actuators, never a free force.
    data = mj.MjData(model)
    mj.mj_forward(model, data)
    return data.qfrc_bias.copy() / dyn.KP


def lid_limit(q):
    """Stay inside the gaze/lid sweep from checks/sclera_clearance_final.json.
    For a closure c, q=(1-c)*q_open+c*q_closed, |q_open|<=15 degrees.
    """
    y = np.abs(q[[3,5]]/DEG).max()
    p = q[[4,6]]/DEG
    safe = min(1-y/15, (15-p.max())/22, (15+p.min())/8)
    # Near the closed pose both CAD guard margins exceed 3.8 mm.
    if y < .65 and np.abs(p+7).max() < .65:
        return 1.
    return max(0., safe)


class Task:
    def __init__(self, m, device):
        def t(x):
            return torch.as_tensor(x, device=device, dtype=torch.float32)
        self.limit = t(LIMITS)*DEG
        self.range = self.limit - .25*DEG
        self.delta = t(dyn.SPEED)*DT
        self.rest = t(neutral(m))
        self.origin = t(ORIGIN)
        self.lines = t(LINES)
        self.closed = t([0., -7., 0., -7.])*DEG
        self.eye_ids = [m.body(b).id for b in dyn.EYE_BODIES]
        self.head_id = m.body(dyn.HEAD_BODY).id

    def sights(self, rot, pos):
        lines = rot @ self.lines
        return pos+lines[..., 0], lines[..., 1:4], lines[..., 4]

    def observe(self, q, vel, cmd, xyz, last, blink, lens, basis):
        delta = xyz[:, None] - lens
        x, y, z = (delta.unsqueeze(-2) @ basis).squeeze(-2).unbind(-1)
        eye = torch.stack((torch.atan2(y,x), torch.atan2(z,torch.sqrt(x*x+y*y))), -1)
        # Speed is finite-differenced from the previous observation. Clip jump impulses.
        return torch.cat((xyz-self.origin, ((xyz-last)/DT).clamp(-1,1),
                          q/.2, vel/2, (cmd-q)/.08, eye.flatten(1)/.15, blink[:,None]), 1)

    def control(self, cmd, action, blink):
        goal = (cmd+action.clamp(-1,1)*self.delta).clamp(-self.range,self.range)
        # Programmed blink is exogenous. Slew limits apply even during retraction.
        gaze = torch.lerp(goal[:,3:], self.closed, blink[:,None])
        desired = torch.cat((goal[:,:3], gaze),1)
        return cmd + (desired-cmd).clamp(-self.delta,self.delta)

    def score(self, q, xyz, blink, lens, basis):
        d = xyz[:,None]-lens
        dist = torch.linalg.vector_norm(d,dim=-1)
        chord2 = (basis[...,0]-d/dist[...,None]).square().sum(-1)
        theta = 2*torch.asin(.5*chord2.sqrt().clamp_max(2.))/DEG
        score = .5*torch.exp(-(theta/10).square())+.5*torch.exp(-(theta/2).square())
        gaze = score.mean(1)+.5*score.amin(1)
        ratio = q.abs()/self.limit
        limit = ((ratio-.9).relu()*10).square().mean(1)
        # CAD rim guard in degrees. A proximity proxy, not a contact force.
        a, ap, b, bp = (q[:,3:]/DEG).unbind(1)
        p = torch.maximum(ap,bp)
        h = 4.90-.13*p.clamp_max(0)-.27*p.clamp_min(0)+.365*(a+b).abs()
        risk = ((b-a)*.5>h) | (ratio.amax(1)>1)
        reward = gaze*(blink<.95)-.2*limit-2*risk.float()
        hit = ((dist*torch.sin(theta*DEG)<=.05)&(theta<90)).all(1)
        return reward, theta, hit, risk, limit

