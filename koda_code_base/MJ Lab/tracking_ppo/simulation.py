"""MJLab Simulation with a 20-substep CUDA graph and 1 kHz motor telemetry."""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]/'tracking'/'.mjlab'))
import torch
import warp as wp
import mujoco_warp as mjw
from mjlab.sim import Simulation, SimulationCfg
import dynamics as dyn
from task import Task, SUBSTEPS, DT


class Plant(Simulation):
    def __init__(self, batch):
        cfg = SimulationCfg(nconmax=1, njmax=0)
        cfg.mujoco.timestep = DT/SUBSTEPS
        cfg.mujoco.integrator = "euler"
        cfg.mujoco.disableflags = ("constraint","contact")
        super().__init__(batch,cfg,dyn.build_model(),"cuda:0")
        self.task = Task(self.mj_model,self.device)
        self.q, self.vel = self.data.qpos, self.data.qvel
        self.cmd = torch.zeros_like(self.q)
        self.motor = torch.empty((SUBSTEPS,batch,7),device=self.device)
        self.omega = torch.empty_like(self.motor)
        self.stream = torch.cuda.Stream()
        self.wps = wp.stream_from_torch(self.stream)
        self.force = self.data.actuator_force
        self.stream.wait_stream(torch.cuda.current_stream())
        with torch.cuda.stream(self.stream), wp.ScopedStream(self.wps):
            self._substeps()
        torch.cuda.synchronize()
        with torch.cuda.stream(self.stream), wp.ScopedStream(self.wps), wp.ScopedCapture() as graph:
            self._substeps()
        self.graph = graph.graph
        self.run_stream = wp.stream_from_torch(torch.cuda.current_stream())
        self.reset_all()

    def _substeps(self):
        for j in range(SUBSTEPS):
            self.omega[j].copy_(self.vel)
            mjw.forward(self.wp_model,self.wp_data)
            # With no constraints M*qacc = qfrc_smooth. MJWarp 3.11 skips
            # filling this Euler damping workspace in the njmax=0 solver.
            wp.copy(self.wp_data.efc.Ma,self.wp_data.qfrc_smooth)
            mjw.euler(self.wp_model,self.wp_data)
            self.motor[j].copy_(self.force)
        # Refresh optical centres at q(t+dt), not the last pre-integration pose.
        mjw.kinematics(self.wp_model,self.wp_data)

    def reset_all(self):
        self.q.zero_()
        self.vel.zero_()
        self.cmd.zero_()
        self.data.ctrl.copy_(self.task.rest)
        self.data.time.zero_()
        with wp.ScopedStream(wp.stream_from_torch(torch.cuda.current_stream())):
            mjw.kinematics(self.wp_model,self.wp_data)

    def pose(self):
        a, b = self.task.eye_ids
        x = self.data.xpos
        r = self.data.xmat.reshape(self.num_envs,-1,3,3)
        return self.task.sights(torch.stack((r[:,a],r[:,b]),1),torch.stack((x[:,a],x[:,b]),1))

    def observe(self, target, prev, blink):
        lens, basis, _ = self.pose()
        return self.task.observe(self.q,self.vel,self.cmd,target,prev,blink,lens,basis)

    def advance(self, action, blink):
        self.cmd.copy_(self.task.control(self.cmd,action,blink))
        self.data.ctrl.copy_(self.cmd+self.task.rest)
        wp.capture_launch(self.graph,stream=self.run_stream)


if __name__ == '__main__':
    import numpy as np
    import mujoco as mj
    import time
    s = Plant(4096)
    m = s.mj_model
    d = mj.MjData(m)
    torch.manual_seed(8)
    actions = torch.randn(100,4096,7,device=s.device)
    blink = torch.zeros(4096,device=s.device)
    qerr = tauerr = 0.
    for a in actions:
        s.advance(a,blink)
        d.ctrl[:] = s.data.ctrl[0].cpu().numpy()
        mj.mj_step(m,d,nstep=20)
        qerr = max(qerr,abs(d.qpos-s.q[0].cpu().numpy()).max())
        tauerr = max(tauerr,abs(d.actuator_force-s.motor[-1,0].cpu().numpy()).max())
    print('CPU/GPU peak discrepancies (rad, Nm)',qerr,tauerr)
    assert qerr < 1e-4 and tauerr < 1e-3
    t = time.perf_counter()
    for a in actions:
        s.advance(a,blink)
    torch.cuda.synchronize()
    print('100 policy steps, s', time.perf_counter()-t)
