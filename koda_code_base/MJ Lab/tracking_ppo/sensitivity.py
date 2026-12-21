"""Closed-loop deployment checks at altered effective servo gains, with no retraining."""
import json
import numpy as np
import torch
import mujoco as mj
from inference import Controller
from task import HERE, DEG, DT, LENS, AXIS
from policy import sample
import metrics


def test():
    ctl = Controller()
    m,d = ctl.model,ctl.data
    gains, biases = m.actuator_gainprm.copy(), m.actuator_biasprm.copy()
    x = sample(64,'cpu',torch.Generator().manual_seed(2815)).numpy()
    results = {}
    for name,group,scale in [('nominal',slice(None),1.),('neck_80',slice(3),.8),
                    ('neck_120',slice(3),1.2),('eyes_80',slice(3,7),.8),('eyes_120',slice(3,7),1.2)]:
        # Kp and Kd varied together, original policy & feed-forward trim held fixed.
        m.actuator_gainprm[:], m.actuator_biasprm[:] = gains,biases
        m.actuator_gainprm[group,0] *= scale
        m.actuator_biasprm[group,1:3] *= scale
        body = ctl.task.eye_ids
        rows = []
        ctl.reset()
        for target in x:
            for _ in range(25):
                q = ctl.step(target)
                r = d.xmat[body].reshape(2,3,3)
                c = d.xpos[body]+np.einsum('ijk,ik->ij',r,LENS)
                rays = np.einsum('ijk,ik->ij',r,AXIS)
                err = metrics._angle(rays,target-c)
                hit = metrics._hit(rays,target-c)
                rows.append([*err,hit,*q])
        tr = np.array(rows).reshape(len(x),25,-1)
        end = tr[:,-5:]
        results[name] = dict(error_deg=float(end[:,:,:2].mean()),
             held_last_100ms_pct=float(end[:,:,2].all(1).mean()*100),
             peak_angle_deg=np.rad2deg(abs(tr[:,:,3:]).max(axis=(0,1))).tolist())
        print(name,results[name],flush=True)
    (HERE/'sensitivity.json').write_text(json.dumps(results,indent=2))


if __name__=='__main__':
    test()

