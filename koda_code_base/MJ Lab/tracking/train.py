"""Train on the GPU with MJLab and batched symmetric reward differences."""
import os
import sys
import site
import xml.etree.ElementTree as ET
from pathlib import Path

# Avoid leaking the Windows user installation of wandb into the koda environment.
if site.getusersitepackages() in sys.path:
    sys.path.remove(site.getusersitepackages())
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE/".mjlab"))  # Training ABI isolated from the Koda editor.
import numpy as np
import torch
import mujoco as mj
import mujoco_warp as mjw
import warp as wp
from mjlab.sim import Simulation, SimulationCfg
from policy import AXIS, DEG, JOINTS, LENS, Policy, sample


def tracking_model():
    """Copy the seven moving chains verbatim. Omit fixed branches, visuals and loops."""
    src = ET.parse(HERE.parents[1]/"Koda.xml")
    xml = ET.fromstring('<mujoco><compiler angle="radian"/><worldbody/></mujoco>')
    def copy(node, parent):
        if node.tag == 'body' and node.get('name') in ('torso', *JOINTS):
            body = ET.SubElement(parent, 'body', node.attrib)
            for child in node:
                if child.tag in ('inertial', 'joint'):
                    body.append(child)
                elif child.tag == 'body':
                    copy(child, body)
    copy(src.find(".//body[@name='torso']"), xml.find("worldbody"))
    m = mj.MjModel.from_xml_string(ET.tostring(xml, encoding="unicode"))
    assert tuple(m.joint(i).name for i in range(m.njnt)) == JOINTS
    return m


class GazeSim(Simulation):
    """Only forward kinematics is needed on this fixed-base, position-controlled model."""
    def create_graph(self):
        # Skip unused step/contact/reset graphs.
        self.use_cuda_graph = False

    def __init__(self, batch):
        cfg = SimulationCfg(nconmax=1, njmax=1)
        cfg.mujoco.gravity = (0., 0., 0.)
        super().__init__(batch, cfg, tracking_model(), device='cuda:0')
        self.ids = [self.mj_model.body(side+'_Gaze_Pitch').id for side in 'AB']
        self.stream = wp.stream_from_torch(torch.cuda.current_stream())
        self.lines = torch.as_tensor(np.stack((LENS, AXIS), axis=-1),
                                     dtype=torch.float32, device=self.device)

    def errors(self, q, target):
        self.data.qpos.copy_(q.reshape(-1, 7))
        with wp.ScopedStream(self.stream):
            mjw.kinematics(self.wp_model, self.wp_data)
        rot = self.data.xmat[:, self.ids].reshape(-1, 2, 3, 3)
        offset, ray = (rot @ self.lines).unbind(-1)
        pos = self.data.xpos[:, self.ids] + offset
        self.lenses = pos
        desired = torch.nn.functional.normalize(target.reshape(-1, 1, 3)-pos, dim=-1)
        return (ray-desired).norm(dim=-1).reshape(*q.shape[:-1], 2)


def train(steps=3000, batch=768, seed=47, online=True, out=HERE):
    import csv
    import math
    import time
    os.environ.setdefault("NO_PROXY", ".coreweave.com,.wandb.ai")
    import wandb
    out.mkdir(parents=True, exist_ok=True)
    device = "cuda:0"
    torch.manual_seed(seed)
    actor = Policy().to(device)
    opt = torch.optim.AdamW(actor.parameters(), lr=.003, weight_decay=1.e-5)
    # 14 symmetric perturbations + the unmodified action for each observation.
    eps = .003
    eye = torch.eye(7, device=device)
    offset = torch.cat([eye, -eye, eye[:1]*0])*eps
    sim = GazeSim(batch*len(offset))
    val = sample(batch*len(offset), device, torch.Generator(device=device).manual_seed(8531))
    gpu = torch.cuda.get_device_name()
    print(gpu, "worlds", sim.num_envs, flush=True)
    run = wandb.init(entity=os.getenv("WANDB_ENTITY"),
                     project="KODA-Ball-Tracking", name=f"lens-gaze-{seed}-{steps}",
                     mode=os.getenv("WANDB_MODE", "disabled") if online else "disabled", dir=str(HERE),
                     save_code=False, settings=wandb.Settings(disable_git=True, init_timeout=60),
                     config=dict(steps=steps, batch=batch, seed=seed, gpu=gpu,
                                 method="symmetric action-space policy gradient", worlds=sim.num_envs,
                                 observations="ball XYZ, current neck", mjcf="Koda.xml",
                                 axis="p175 virtual gaze at 1.85 m neutral fixation", training="from scratch"))
    print("W&B", run.url, flush=True)
    best = float("inf")
    t0 = time.perf_counter()
    with (out/"training.csv").open("w", newline="") as file:
        writer = None
        for i in range(steps+1):
            lr = .00003+.00297*(.5+.5*math.cos(math.pi*i/steps))
            opt.param_groups[0]["lr"] = lr
            target = sample(batch, device)
            obs = actor.observe(target)
            neck = actor.head(obs)*actor.limits[:3]
            # Train eye compensation both at convergence and mid-turn.
            n = batch*2//3
            frac = torch.rand_like(neck[n:, :1]).square()
            perturbed = (1-frac)*neck[n:].detach() + frac*(2*torch.rand_like(neck[n:])-1)*actor.limits[:3]
            state = torch.cat([neck[:n], perturbed])
            q = torch.cat([state, actor.gaze(obs, state)], -1)
            with torch.no_grad():
                probe = q.detach()[:, None, :] + offset
                err = sim.errors(probe, target[:, None, :].expand(-1, len(offset), -1))/DEG
                yaw, roll, pitch, a, ap, b, bp = (probe/DEG).unbind(-1)
                # Favour shared head/eye motion with a subtle tilt and low eye strain.
                posture = (.005*(yaw.square()+pitch.square()) + .022*(roll+.15*yaw).square()
                           + .006*(a.square()+ap.square()+b.square()+bp.square()))
                limit = (probe-actor.guard(probe))/DEG
                cost = err.square().mean(-1) + posture + 4*limit.square().sum(-1)
                grad = (cost[:, :7]-cost[:, 7:14])/(2*eps)
                # Don't let unachievable mid-turn targets dominate steady-state accuracy.
                grad[n:] = grad[n:].clamp(-120,120)*.20
            if i % 50 == 0 or i == steps:
                with torch.no_grad():
                    pose = actor.guard(actor(val))
                    e = 2*torch.asin(sim.errors(pose, val)*.5)/DEG
                    p95 = torch.quantile(e.max(1).values, .95).item()
                    avg = e.mean().item()
                    # True distance from each lens to the sphere centre.
                    dist = (val[:, None]-sim.lenses).norm(dim=-1)
                    hits = ((dist*torch.sin(e*DEG) <= .05) & (e<90)).all(-1).float().mean()
                    logs = {"iteration": i, "eval/mean_deg": avg, "eval/worse_eye_p95_deg": p95,
                            "eval/both_hit_pct": 100*hits.item(), "train/reward": -cost[:n,-1].mean().item(),
                            "train/lr": lr, "elapsed_s": round(time.perf_counter()-t0, 2)}
                    if writer is None:
                        writer = csv.DictWriter(file, fieldnames=logs.keys())
                        writer.writeheader()
                    writer.writerow(logs)
                    file.flush()
                    print(i, "mean %.4f  p95 %.4f  hit %.2f%%"%(avg, p95, 100*hits.item()), flush=True)
                    run.log(logs, step=i)
                    if avg + .25*p95 < best:
                        best = avg + .25*p95
                        torch.save(actor.state_dict(), out/"policy.tmp")
                        (out/"policy.tmp").replace(out/"policy.pt")
                        run.summary["best_iteration"] = i
            if i < steps:
                opt.zero_grad(set_to_none=True)
                q.backward(grad/batch)
                torch.nn.utils.clip_grad_norm_(actor.parameters(), 2.)
                opt.step()
    run.finish()


if __name__ == "__main__":
    import argparse
    cli = argparse.ArgumentParser()
    cli.add_argument("--steps", type=int, default=3000)
    cli.add_argument("--seed", type=int, default=47)
    cli.add_argument("--local", action="store_true", help="Skip W&B")
    cli.add_argument("--out", type=Path, default=HERE, help="Checkpoint and CSV directory")
    args = cli.parse_args()
    if args.steps < 1:
        cli.error("--steps must be positive")
    train(args.steps, seed=args.seed, online=not args.local, out=args.out)
