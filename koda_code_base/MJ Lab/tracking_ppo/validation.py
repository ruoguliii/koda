"""Deterministic motion probes, with independent trajectories and no policy updates."""
import numpy as np
import torch
from simulation import Plant
import metrics
from task import DEG, DT, workspace
from dynamics import TORQUE, JOINTS

JUMP, LENGTH = 50, 125


class Probe:
    def __init__(self, n=256, seed=9937):
        self.sim = Plant(2*n)
        self.n = n
        dev = self.sim.device
        gen = torch.Generator(device=dev).manual_seed(seed)
        u = torch.rand(2,n,3,generator=gen,device=dev)
        u[1,:n//10,0] = .83+.17*u[1,:n//10,0]
        u[1,:n//10,2] = 0
        point = workspace(u)
        self.target = point[0].expand(LENGTH,n,3).clone()
        self.target[JUMP:] = point[1]
        phase = torch.rand(n,3,generator=gen,device=dev)*6.28318
        t = torch.arange(LENGTH,device=dev)[:,None,None]*DT
        smooth = workspace(.5+.46*torch.sin(t*t.new_tensor([.69,1.10,1.17])+phase))
        self.target = torch.cat((self.target,smooth),1)
        self.zero = torch.zeros(2*n,device=dev)

    @torch.inference_mode()
    def measure(self, net, save=None):
        s,n = self.sim,self.n
        s.reset_all()
        rows, speeds, torques = [],[],[]
        last = self.target[0]
        for xyz in self.target:
            obs = s.observe(xyz,last,self.zero)
            a = net(obs)
            s.advance(a,self.zero)
            lens,r,physical = s.pose()
            head = s.data.xmat[:,s.task.head_id].flatten(1)
            reward, error, hit, risk, _ = s.task.score(s.q,xyz,self.zero,lens,r)
            desired = torch.nn.functional.normalize(xyz[:,None]-lens, dim=2)
            off = (physical-desired).norm(dim=2).mul(.5).clamp_max(1.).asin()*2/DEG
            rows.append(torch.cat((head,r[...,0].flatten(1),lens.flatten(1),xyz,s.q[:],s.vel[:],
                        s.force[:],s.cmd,a,error,off,hit[:,None],risk[:,None],reward[:,None]),1))
            speeds.append(s.omega.clone())
            torques.append(s.motor.clone())
            last = xyz
        data = torch.stack(rows,1).cpu().numpy()
        head,ray,lens,goal,q,qd,tau,cmd,actions,err,off,hit,risk,rew = np.split(
            data,np.cumsum([9,6,6,3,7,7,7,7,7,2,2,1,1]),axis=2)
        h = head[:n].reshape(n,LENGTH,3,3)
        g = ray[:n].reshape(n,LENGTH,2,3)
        l = lens[:n].reshape(n,LENGTH,2,3)
        logs = metrics.evaluate(h,g,l,goal[:n],q[:n],qd[:n],tau[:n],dt=DT,jump=JUMP)
        w = torch.stack(speeds,0).permute(2,0,1,3)
        m = torch.stack(torques,0).permute(2,0,1,3)
        # Use a fixed old origin for the angular jump filter.
        diff = goal[:n,[JUMP-1,JUMP]]-l[:,JUMP-1].mean(1)[:,None]
        d = diff/np.linalg.norm(diff,axis=-1,keepdims=True)
        eligible = hit[:n,JUMP-5:JUMP,0].all(1)&((d[:,0]*d[:,1]).sum(1)<np.cos(2*DEG))
        eligible &= ~metrics._hit(g[:,JUMP-1],goal[:n,JUMP,None]-l[:,JUMP-1])
        if hasattr(metrics,'timing'):
            logs.update(metrics.timing(cmd[:n],w[:n].cpu().numpy(),eligible,jump=JUMP,dt=DT))
        logs.update({'moving/mean_deg':err[n:,20:].mean(), 'moving/both_hit_pct':100*hit[n:,20:].mean(),
                     'moving/worst_eye_p95_deg':np.percentile(err[n:,20:].max(2),95),
                     'eval/risk_pct':100*risk.mean(),'eval/physical_axis_max_deg':off.max(),
                     'eval/physical_axis_mean_deg':off.mean(), 'eval/reward':rew.mean(),
                     'eval/roll_rms_deg':np.sqrt(np.mean(q[:,:,1]**2))/DEG,
                     'eval/floor_deg':err[:n//10,-15:].mean(),
                     'eval/command_delta_rms':np.sqrt(np.mean(np.diff(actions.clip(-1,1),axis=1)**2))})
        for i,name in enumerate(JOINTS):
            logs[f'action/{name}_mean'] = actions[...,i].clip(-1,1).mean()
            logs[f'action/{name}_std'] = actions[...,i].clip(-1,1).std()
            logs[f'action/{name}_clipped_pct'] = 100*(np.abs(actions[...,i])>=1).mean()
        ma = m.abs()
        stats = torch.stack((ma.amax((0,1,2)),ma.square().mean((0,1,2)).sqrt(),
                (ma>=ma.new_tensor(TORQUE)*.999).float().mean((0,1,2))*100,
                w.abs().amax((0,1,2))/DEG,(ma*w.abs()).mean((0,1,2)),
                (ma[:n,JUMP:]*w[:n,JUMP:].abs()).sum((1,2)).mean(0)*.001)).cpu().numpy()
        for field,arr in zip(('peak_nm','rms_nm','saturation_pct','peak_dps','abs_power_w','jump_work_j'),stats):
            for name,value in zip(JOINTS,arr):
                logs[f'motor_1khz/{name}_{field}'] = value
        if save:
            np.savez_compressed(save,goal=goal,angles=q,velocities=qd,commands=cmd,
                                torque=tau,actions=actions,err=err,hit=hit,risk=risk,
                                head=h,rays=g,lenses=l,omega=w[:n].cpu().numpy(),motor=m[:n].cpu().numpy())
        return {k:float(v) for k,v in logs.items()}

