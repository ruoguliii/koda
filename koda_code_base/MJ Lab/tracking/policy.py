"""KODA gaze policy. X forward, Y left, Z up. Positions in m, angles in radians."""
from pathlib import Path
import math
import numpy as np
import torch
from torch import nn

HERE = Path(__file__).resolve().parent
JOINTS = ("neck_yaw", "neck_roll", "neck_pitch",
          "A_Gaze_Yaw", "A_Gaze_Pitch", "B_Gaze_Yaw", "B_Gaze_Pitch")
ORIGIN = (.058174, .000103, .489430)
DEG = math.pi / 180
LIMITS = (12, 6, 8, 13, 12, 13, 12)
MIN_R, MAX_R, HALF_AZ = .82, 1.85, 18.
FLOOR = .05
# Lens surface centres and PCB normals in A/B_Gaze_Pitch coordinates, from p175.
LENS = np.array([[.08277877, .04403053, .03197442], [.08281611, -.04396242, .03197252]])
OPTICAL = np.array([[.83653551, .44269659, .32284373], [.83751579, -.44083880, .32284432]])
PIVOTS = np.array([[.058124770, .044890818, .489430364], [.058223069, -.044685429, .489430371]])
# At neutral both virtual sightlines meet at the far central ball at eye level.
AXIS = np.array(ORIGIN) + [MAX_R, 0, 0] - (PIVOTS + LENS)
AXIS /= np.linalg.norm(AXIS, axis=-1, keepdims=True)


def workspace(u):
    """Map a unit cube to the visible sector."""
    r, az, el = u.unbind(-1)
    r = r * (MAX_R - MIN_R) + MIN_R
    az = (2*az-1) * (HALF_AZ*DEG)
    height = ORIGIN[2] + r * torch.tan((27*el-15)*DEG)
    return torch.stack((ORIGIN[0]+r*az.cos(), ORIGIN[1]+r*az.sin(),
                        height.clamp_min(FLOOR)), -1)


def sample(n, device, generator=None):
    u = torch.rand((n, 3), device=device, generator=generator)
    u[:n//10, 0] = .82 + .18*u[:n//10, 0]
    u[:n//10, 2] = 0
    return workspace(u)


def mlp(n, out):
    return nn.Sequential(nn.Linear(n, 64), nn.SiLU(), nn.Linear(64, 64),
                         nn.SiLU(), nn.Linear(64, out), nn.Tanh())


class Policy(nn.Module):
    def __init__(self):
        super().__init__()
        self.head = mlp(3, 3)
        self.eyes = mlp(6, 4)
        self.register_buffer("limits", torch.tensor(LIMITS)*DEG)
        self.register_buffer("origin", torch.tensor(ORIGIN))
        self.register_buffer("speeds", torch.tensor([70., 40., 55., 230., 200., 230., 200.])*DEG)

    def observe(self, target):
        x, y, z = (target-self.origin).unbind(-1)
        r = torch.sqrt(x*x + y*y)
        return torch.stack((3*y/x, 4*z/r, (1/r-.85)*3), -1)

    def gaze(self, obs, neck):
        return self.eyes(torch.cat((obs, neck/self.limits[:3]), -1))*self.limits[3:]

    def forward(self, target):
        obs = self.observe(target)
        neck = self.head(obs)*self.limits[:3]
        return torch.cat((neck, self.gaze(obs, neck)), -1)

    def guard(self, q):
        # Conservative paired G10 rim limit in degrees, validated with sclera_pair.
        a, ap, b, bp = (q[..., 3:]/DEG).unbind(-1)
        y, p = (a+b)*.5, torch.maximum(ap, bp)
        h = 4.90 - .13*p.clamp_max(0) - .27*p.clamp_min(0) + .73*y.abs()
        excess = ((b-a)*.5 - h).clamp_min(0)*DEG
        return q + excess.unsqueeze(-1)*q.new_tensor([0, 0, 0, 1, 0, -1, 0])

    @torch.no_grad()
    def step(self, q, target, dt):
        """Position servos. Eyes compensate as the slower neck catches up."""
        obs = self.observe(target)
        cap = self.speeds*dt
        def move(start, goal, rate, tau):
            return start + ((goal-start)*(1-math.exp(-dt/tau))).clamp(-rate, rate)
        neck = move(q[..., :3], self.head(obs)*self.limits[:3], cap[:3], .115)
        eyes = move(q[..., 3:], self.gaze(obs, neck), cap[3:], .023)
        return self.guard(torch.cat((neck, eyes), -1))


def load():
    model = Policy()
    model.load_state_dict(torch.load(HERE/"policy.pt", map_location="cpu", weights_only=True))
    return model.eval()
