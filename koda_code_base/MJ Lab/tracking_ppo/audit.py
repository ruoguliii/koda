"""Independent CPU replay on the original CAD, including blind intervals and extremes."""
import itertools
import json
import numpy as np
import torch
import mujoco as mj
from inference import Controller
from task import HERE, DT, DEG, workspace, LIMITS
from policy import sample
from scene import Scene, Blink
from evaluate import Audit, metrics, feet, SEED
from tools.eye_clearance import check_lids
from tools.sclera_pair import pair_risk


def audit(path=None):
    ctl,s = Controller(path),Scene()
    check = Audit(s)
    results = dict(sole_z_m=feet(s.model,s.data),control_hz=round(1/DT))
    random = sample(512,'cpu',torch.Generator().manual_seed(SEED))
    corners = workspace(torch.tensor(list(itertools.product([0.,1.],repeat=3))))
    floor = workspace(torch.stack((torch.ones(9),torch.linspace(0,1,9),torch.zeros(9)),1))
    peaks_q = np.zeros(7)
    def pose(target):
        np.maximum(peaks_q,abs(ctl.q)/DEG,out=peaks_q)
        return check.track(torch.tensor(ctl.q),target)
    def track(target):
        ctl.step(target.numpy())
        return pose(target)
    for k,block in [('corners',corners),('floor',floor),('random',random)]:
        rows = []
        for x in block:
            ctl.reset()
            for _ in range(75):
                ctl.step(x.numpy())
            rows.append(pose(x))
        results[k] = metrics(rows)
        print(k,results[k],flush=True)
    ctl.reset()
    jumps = torch.cat((corners[[0,7,1,6,5,2,4,3]], random[::64]))
    settling = []
    for x in jumps:
        last_miss = 0
        for i in range(1,76):
            if not all(track(x)[2:4]):
                last_miss = i
        if last_miss <=70:
            settling.append((last_miss+1)*DT)
    results['jumps'] = dict(count=len(jumps),settled=len(settling),
                            median_s=float(np.median(settling)) if settling else None,
                            max_s=max(settling,default=None))
    t = torch.arange(600)[:,None]/600
    smooth = workspace(.5+.5*torch.sin(2*torch.pi*t*torch.tensor([1,2,3])))
    ctl.reset()
    for _ in range(50):
        ctl.step(smooth[0].numpy())
    results['moving_12s'] = metrics([track(x) for x in smooth])
    results['cad'] = dict(**check.stats,max_abs_deg=peaks_q.tolist())
    # Verify actual angles and the lid guard, including rapid target changes.
    ctl.reset()
    blink = Blink(SEED)
    closed,events,min_lid,pairs,limits,active = 0,0,1e6,0,0,False
    full,peaks,hits,uncovered = 0,[],[],[]
    for x in torch.cat((smooth,smooth.flip(0),random[:24].repeat_interleave(25,dim=0))):
        raw = blink.step(DT)
        q = ctl.step(x.numpy(),raw)
        s.set_pose(q,x.numpy(),ctl.lid)
        if raw:
            if not active:
                events += 1
                peaks.append(0.)
            peaks[-1] = max(peaks[-1],ctl.lid)
            closed += 1
            full += int(ctl.lid>=.999)
            s.data.qpos[s.indices] = q
            mj.mj_forward(s.model,s.data)
        else:
            hits.append(pose(x)[2])
        active = raw>0
        min_lid = min(min_lid,min(check_lids(s.data).values()))
        pairs += int(pair_risk(s.data))
        limits += int((np.abs(q)>np.deg2rad(LIMITS)+1e-7).any())
        uncovered.append(np.abs((s.data.qpos-s.model.qpos0)[check.locked]).max())
    results['blink_36s'] = dict(events=events,active_frames=closed,closed_frames=full,
        full_closures=sum(p>=.999 for p in peaks),mean_max_closure=float(np.mean(peaks)),
        min_lid_guard_mm=float(min_lid),pair_warnings=pairs,limit_violations=limits,
        locked_peak_rad=float(max(uncovered)),hit_outside_blink_pct=float(100*np.mean(hits)))
    # Cross-check CPU deployment versus one complete held-out GPU rollout.
    if (HERE/'test.npz').exists() and path is None:
        data = np.load(HERE/'test.npz')
        angles = data['angles']
        ratios = np.abs(angles)/np.deg2rad(LIMITS)
        results['test_limits'] = dict(max_abs_deg=np.rad2deg(abs(angles).max(axis=(0,1))).tolist(),
                over_frames=(ratios>1).sum(axis=(0,1)).tolist(),total_frames=len(angles)*angles.shape[1])
        diffs = []
        for j in [0,100,200,400,560,900]:
            ctl.reset()
            for x,q,tau in zip(data['goal'][j],data['angles'][j],data['torque'][j]):
                ctl.step(x)
                diffs.append([abs(ctl.q-q).max()/DEG,abs(ctl.tau-tau).max()])
        results['gpu_cpu_peak_diff_deg_nm'] = np.max(diffs,0).tolist()
    return results


if __name__=='__main__':
    import argparse
    cli = argparse.ArgumentParser()
    cli.add_argument('--policy')
    cli.add_argument('--out',default=HERE/'audit.json')
    args = cli.parse_args()
    text = json.dumps(audit(args.policy),indent=2,allow_nan=False)
    print(text)
    from pathlib import Path
    Path(args.out).write_text(text)
