"""Run the PPO actor on CPU with the same observation and 1 kHz PD model."""
from pathlib import Path

import mujoco as mj
import numpy as np
import torch
from torch import nn

import dynamics as dyn
from task import HERE, Task, SUBSTEPS, lid_limit


def load_actor(path=None):
    model = nn.Sequential(nn.Linear(32,256),nn.ELU(),nn.Linear(256,128),nn.ELU(),
                          nn.Linear(128,64),nn.ELU(),nn.Linear(64,7))
    data = torch.load(Path(path or HERE/'policy.pt'),map_location='cpu',weights_only=True)
    model.load_state_dict(data)
    return model.eval()


class Controller:
    def __init__(self,path=None,guard=False):
        torch.set_num_threads(1)
        self.actor = load_actor(path)
        self.model = dyn.build_model()
        self.data = mj.MjData(self.model)
        self.task = Task(self.model,'cpu')
        self.preview = mj.MjData(self.model) if guard else None
        self.interventions = 0
        self.reset()

    def reset(self):
        mj.mj_resetData(self.model,self.data)
        self.cmd = torch.zeros(1,7)
        self.last = None
        self.lid = 0.
        self.data.ctrl[:] = self.task.rest.numpy()
        mj.mj_forward(self.model,self.data)

    @property
    def q(self):
        return self.data.qpos.copy()

    @property
    def qd(self):
        return self.data.qvel.copy()

    @property
    def tau(self):
        return self.data.actuator_force.copy()

    def _guard(self, ref):
        """Preview a held command, limiting only joints predicted to cross a bound.
        This optional viewer safeguard is outside PPO. It never reads future targets.
        """
        t,sim = self.task,self.preview
        # Additional pitch reserve covers changes in coupled load while braking.
        limit = t.limit.numpy() - np.deg2rad(.04)
        limit[2] -= np.deg2rad(.8)*min(1.,max(self.data.qvel[2],0.)/2.)**2
        old, proposed = self.cmd[0].numpy(),ref[0].numpy()
        def overshoot(cmd):
            sim.qpos[:] = self.data.qpos
            sim.qvel[:] = self.data.qvel
            sim.ctrl[:] = cmd+t.rest.numpy()
            peak = np.zeros(7)
            for _ in range(28):
                mj.mj_step(self.model,sim,nstep=5)
                pick = np.abs(sim.qpos)>np.abs(peak)
                peak[pick] = sim.qpos[pick]
            return np.sign(peak)*(np.abs(peak)>limit)
        side = overshoot(proposed)
        if not side.any():
            return ref
        self.interventions += 1
        margin = t.range.numpy()
        braking = np.clip(old-side*t.delta.numpy(),-margin,margin)
        low = np.where(side!=0,braking,proposed)
        high = proposed.copy()
        for _ in range(6):
            mid = (low+high)*.5
            unsafe = (overshoot(mid)*side)>0
            high = np.where(unsafe,mid,high)
            low = np.where(unsafe,low,mid)
        return torch.as_tensor(low,dtype=ref.dtype)[None]

    @torch.inference_mode()
    def step(self,ball,blink=0.):
        d,t = self.data,self.task
        def tensor(x):
            return torch.as_tensor(x,dtype=torch.float32).unsqueeze(0)
        goal,c = tensor(np.asarray(ball)),tensor(float(blink))
        last = self.last if self.last is not None else goal
        lens,basis,_ = t.sights(tensor(d.xmat[t.eye_ids].reshape(2,3,3)),tensor(d.xpos[t.eye_ids]))
        self.observation = t.observe(tensor(d.qpos),tensor(d.qvel),self.cmd,goal,last,c,lens,basis)
        self.action = self.actor(self.observation)
        ref = t.control(self.cmd,self.action,c)
        self.cmd = self._guard(ref) if self.preview is not None else ref
        d.ctrl[:] = (self.cmd[0]+t.rest).numpy()
        mj.mj_step(self.model,d,nstep=SUBSTEPS)
        mj.mj_kinematics(self.model,d)
        self.last = goal.clone()
        self.lid = min(float(blink),lid_limit(d.qpos)) if blink>0 else 0.
        return self.q
