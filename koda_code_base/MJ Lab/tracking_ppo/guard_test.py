"""Replay identical target jumps with and without the optional CPU viewer guard."""
import itertools
import json
import mujoco as mj
import numpy as np
import torch
from inference import Controller
from task import HERE, AXIS, DEG, DT, LIMITS, LENS, SUBSTEPS, workspace
from policy import sample
from metrics import _hit


def run(targets,guard):
    ctl = Controller(guard=guard)
    m,d = ctl.model,ctl.data
    replay = mj.MjData(m)
    body = ctl.task.eye_ids
    settled,violations,peaks = [],0,np.zeros(7)
    for xyz in targets:
        last_miss = 0
        for k in range(1,76):
            replay.qpos[:] = d.qpos
            replay.qvel[:] = d.qvel
            ctl.step(xyz)
            replay.ctrl[:] = d.ctrl
            for _ in range(SUBSTEPS):
                mj.mj_step(m,replay)
                angle = np.abs(replay.qpos)/DEG
                np.maximum(peaks,angle,out=peaks)
                violations += int((angle>LIMITS).any())
            assert np.allclose(replay.qpos,d.qpos,atol=1e-10)
            r = d.xmat[body].reshape(2,3,3)
            origins = d.xpos[body]+np.einsum('ijk,ik->ij',r,LENS)
            rays = np.einsum('ijk,ik->ij',r,AXIS)
            if not _hit(rays,xyz-origins):
                last_miss = k
        if last_miss<=70:
            settled.append((last_miss+1)*DT)
    return dict(steps_1khz=len(targets)*75*SUBSTEPS,exceedances_1khz=violations,
        max_abs_deg=peaks.tolist(),pitch_peak_deg=peaks[2],edits_50hz=ctl.interventions,
        jumps=len(targets),settled=len(settled),median_s=float(np.median(settled)))


if __name__=='__main__':
    corners = workspace(torch.tensor(list(itertools.product([0.,1.],repeat=3))))
    random = sample(512,'cpu',torch.Generator().manual_seed(581637))
    a = torch.cat((corners[[0,7,1,6,5,2,4,3]],random[::64]))
    pairs = torch.tensor(list(itertools.combinations(range(8),2))).flatten()
    targets = torch.cat((a,corners[pairs],random[100:132])).numpy()
    report = {('guarded' if g else 'raw'):run(targets,g) for g in (False,True)}
    text = json.dumps(report,indent=2)
    print(text)
    (HERE/'guard.json').write_text(text)

